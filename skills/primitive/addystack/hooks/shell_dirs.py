"""Where a shell command's working directory stands as bash runs it, piece by piece, for the
gates that check what a command reaches from where it runs (ready-gate.py, merge-gate.py,
push-gate.py), and the parts of a command that are data, which those gates and
watch-reminder.py take out the same way, gh's flags as ready-gate.py and posted_text.py
read them, and whether a checkout's origin is a PR's repo (`same_repo`), as ready-gate.py and
unwatch-gate.py check it.
`Walk` follows cd, pushd, and popd, and records in `unknown` why it can't tell once a change
it can't read may have run: inside a subshell, pipeline, or block, after `||`, in an `&&`
chain past its end, to where only the shell knows (a variable, ~+, a dir-stack entry, CDPATH,
a changed HOME, zsh's AUTO_CD), an escaped `\\cd`, or eval or source. Its `unsure` gives a caller the same
reading for another setting, such as GH_REPO."""
import os
import re
import shutil
import subprocess

# Shell words that lead a command. A block opens at the first set and closes at CLOSES, and a
# cd or GH_REPO inside one may not run.
OPENS, CLOSES = {"if", "while", "until", "for", "select", "case", "{"}, {"fi", "done", "esac", "}"}
# builtin cd is cd, as is zsh's noglob cd or nocorrect cd.
LEADS = OPENS | {"then", "else", "elif", "do", "!", "time", "builtin", "command", "noglob", "nocorrect"}
ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
MOVES = ("cd", "pushd", "popd")
OPAQUE = ("eval", "source", ".")  # run code in this shell that the gate doesn't read, which may cd
# Heredoc bodies and quoted strings are data (PR bodies, grep patterns), not commands: a hook
# drops HEREDOC and puts '' for QUOTED, which reads as unreadable().
HEREDOC = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?.*?\n.*?\n\1\b", re.S)
QUOTED = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")


def joined(code):
    """code with each line continuation removed, as bash does: a backslash-newline goes, with no
    space, unless the backslash is itself escaped. Run it after comments are stripped, since a
    backslash that ends a comment is the comment's, so the next line still runs."""
    return re.sub(r"(?<!\\)((?:\\\\)*)\\\n", r"\1", code)


def code_of(command):
    """The command without heredoc bodies, quoted strings, redirections, comments, and line
    continuations. A quoted single word ('feat/x') is an argument, so it keeps its value,
    unless it starts with #, which would then read as a comment."""
    code = HEREDOC.sub("", command)
    code = re.sub(r"'((?!#)[^'\s;&|<>]*)'|\"((?!#)[^\"\s;&|<>\\$`]*)\"", lambda m: m.group(1) or m.group(2) or "''", code)
    code = QUOTED.sub("''", code)
    code = joined(re.sub(r"(?:(?<=[;&|(`])|(?<=(?<!\\)\s)|^)#[^\n]*", "", code, flags=re.M))  # comments aren't arguments
    return re.sub(r"\d*(?:>>?|<)(?:&\d+-?|\s*[^\s;&|]+)", " ", code)  # nor are redirections, once lines are joined

# Each merge a command runs, its arguments in group 2, except with NOT_A_MERGE's flags: --help
# only prints, and --disable-auto only turns auto-merge off.
MERGE = re.compile(r"\bgh\s+(pr|stack)\s+merge\b([^;&|\n]*)")
NOT_A_MERGE = {"-h", "--help", "--disable-auto"}
# A piece that may move a branch or a PR's head, so a gate that read the heads before the
# command ran can't trust them past it (ready-gate.py, push-gate.py, coordinator-hands-off-gate.py).
# A subcommand ends at a word's end, so `git merge-base` or `git checkout-index` isn't one,
# here and in SWITCHES and push-gate.py's FETCHES. `git branch` moves one only with a force,
# delete, move, or copy flag, read in a cluster of its own short flags (acdfilmqrtuvCDM), so a
# valued option's value such as `--sort -committerdate` isn't one; `gh pr update-branch`
# moves a PR's head on GitHub.
BRANCH_MOVES = re.compile(r"\bgit(?:\s+-[Cc]\s+\S+|\s+--?[\w-]+(?:=\S+)?)*\s+(?:commit|push|pull|rebase|reset|merge|cherry-pick|am|revert|checkout|switch|update-ref"
                   r"|branch(?:\s+\S+)*?\s+(?:-[acdfilmqrtuvCDM]*[DdMmCcf][acdfilmqrtuvCDM]*|--(?:force|delete|move|copy)))(?![\w-])"
                   r"|\bgh\s+stack\s+(?:push|submit|rebase|sync|add|modify|checkout|switch|up|down|top|bottom|merge)(?![\w-])"
                   r"|\bgh\s+pr\s+update-branch(?![\w-])")
# A piece that switches the checkout's branch or stack, so what a later command reads there
# changes (push-gate.py), and a coordinator's switch in a worker's checkout moves the worker's
# branch (coordinator-hands-off-gate.py).
SWITCHES = re.compile(r"\bgit(?:\s+-[Cc]\s+\S+|\s+--?[\w-]+(?:=\S+)?)*\s+(?:checkout|switch)(?![\w-])"
                      r"|\bgh\s+(?:pr\s+(?:checkout|co)|stack\s+(?:checkout|switch|up|down|top|bottom|add|init))(?![\w-])")


def unreadable(word):
    """Whether a path or value holds what only the shell can expand: a variable, a glob, or a
    quoted string with spaces, which reads as ''."""
    return word == "''" or bool(re.search(r"[$*?\[{]", word))


class Walk:
    """Iterating yields each piece of `code` (split at `&&`, `||`, `;`, `|`, `&`, a new line,
    parentheses, and backticks) as (at, words, lead), once the piece's block depth and any
    cd, pushd, or popd in it are applied; `lead` indexes its command word. `cwd` is where the
    shell stands after it, `before` and `after` the separators around it, `depth` its block
    depth, and `unknown` why the directory can't be told from there on."""

    def __init__(self, code, cwd):
        self.cwd, self.previous, self.pushed = cwd, None, []
        self.unknown, self.pending = {}, {}
        self.depth, self.cases, self.tick, self.ors = 0, 0, False, False
        self.before = self.after = ""
        self.pieces = re.split(r"(&&|\|\||[;|&\n()`])", code)  # `$(…)` and backticks run their command
        self.cdpath = bool(os.environ.get("CDPATH") or re.search(r"(?<![\w$])CDPATH=", code))  # session or command
        self.home_set = bool(re.search(r"(?<![\w$])HOME=", code))  # a cd home or to ~ goes where the command says

    def resolve(self, command, args):
        """Where cd, pushd, or popd leaves the shell, or None when the gate can't read it. cd
        -P resolves symlinks first, as `..` then leaves the link's target."""
        physical = False
        while command == "cd" and args[:1] and re.fullmatch(r"-[LPe@]+", args[0]):
            for letter in args.pop(0)[1:]:
                physical = {"L": False, "P": True}.get(letter, physical)
        if command == "cd" and args == ["-"]:
            return self.previous
        if command == "popd":
            return self.pushed.pop() if self.pushed and not args else None
        path = args[0] if args else "~"
        # A dir-stack entry (+1, -2), a ~ form other than a home (~+, ~-), or a name CDPATH may
        # find elsewhere is where only the shell knows.
        if (len(args) > 1 or (command == "pushd" and not args) or unreadable(path) or path[:1] in "+-"
                or path.startswith("~") and (self.home_set or os.path.expanduser(path) == path)
                or self.cdpath and not re.match(r"(?:/|~|\.\.?(?:/|$))", path)):
            return None
        if command == "pushd":
            self.pushed.append(self.cwd)
        target = os.path.join(self.cwd, os.path.expanduser(path))
        return os.path.realpath(target) if physical else os.path.normpath(target)

    def may_not_run(self):
        """Whether the current piece may not run in this shell before what follows."""
        return bool(self.depth or self.ors or "|" in (self.before, self.after) or self.after == "&")

    def unsure(self, key, said):
        """Whether a setting the current piece changes may not hold for what follows, noting
        why in unknown; one that holds only while an && chain does goes to pending."""
        if self.may_not_run():
            self.unknown.setdefault(key, f"{said} inside a subshell, pipeline, or block, or after `||`")
            return True
        if self.before == "&&":
            self.pending[key] = f"{said} only if the command before it succeeds"
        return False

    def __iter__(self):
        pieces = self.pieces
        for at in range(0, len(pieces), 2):
            self.before, self.after = pieces[at - 1] if at else "", pieces[at + 1] if at + 1 < len(pieces) else ""
            if self.before in (";", "\n", "&", "||"):
                self.unknown, self.pending = {**self.pending, **self.unknown}, {}
                self.ors = self.before == "||"
            # Inside a case block, a pattern's ) closes no subshell; the block itself keeps depth up.
            self.depth += {"(": 0 if self.cases else 1, ")": 0 if self.cases else -1,
                           "`": -1 if self.tick else 1}.get(self.before, 0)
            self.tick ^= self.before == "`"
            words = pieces[at].split()
            lead = 0
            while lead < len(words) and (words[lead] in LEADS or ASSIGNMENT.match(words[lead])):
                self.depth, self.cases = self.depth + (words[lead] in OPENS), self.cases + (words[lead] == "case")
                lead += 1
            self.depth -= bool(words[:1] and words[0] in CLOSES)
            self.cases -= words[:1] == ["esac"]
            self.follow(words, lead)
            yield at, words, lead

    def follow(self, words, lead):
        command = words[lead] if lead < len(words) else None
        if command in OPAQUE:
            self.unknown.setdefault("dir", f"runs `{command}`, whose code it can't read")
        elif command and command.lstrip("\\") in MOVES and command not in MOVES:
            self.unknown.setdefault("dir", f"runs `{' '.join(words[lead:])}`, an escaped `{command[1:]}` it can't read")
        elif command and command not in MOVES and not shutil.which(command) and os.path.isdir(
                os.path.join(self.cwd, os.path.expanduser(command))):
            self.unknown.setdefault("dir", f"names the directory `{command}`, which zsh's AUTO_CD enters")
        elif command in MOVES:
            said = f"runs `{command}`"
            # A cd that may not run matters only when it would move the shell.
            if self.may_not_run() and command == "cd" and self.resolve(command, words[lead + 1:]) == self.cwd:
                if self.previous != self.cwd:
                    self.previous = None  # it may set OLDPWD to here, so a later `cd -` can't be read
                return
            if self.unsure("dir", said):
                return
            target = self.resolve(command, words[lead + 1:])
            if target is None:
                self.unknown.setdefault("dir", f"runs `{' '.join(words[lead:])}`, whose directory it can't read")
            else:
                self.previous, self.cwd = self.cwd, target


# The gh options that take a value, which is never a flag, in the commands the gates read: gh
# pr create, new, edit, comment, and ready, and gh stack submit, from gh 2.105's --help. Their
# short forms don't clash: each is valued in all of them or in none.
GH_VALUED = {"-R", "--repo", "-t", "--title", "-b", "--body", "-F", "--body-file", "-B", "--base", "-H", "--head",
             "-a", "--assignee", "-l", "--label", "-m", "--milestone", "-p", "--project", "-r", "--reviewer",
             "-T", "--template", "--recover", "--remote", "--attach",
             *(f"--{change}-{what}" for change in ("add", "remove")
               for what in ("assignee", "label", "project", "reviewer"))}


def gh_options(args, valued=GH_VALUED):
    """gh's flags in args as (name, value) pairs, value None for a bare switch, and its
    positional arguments, read as gh's pflag does: `-df` is `-d -f`, `-Bmain` and `-dB main`
    give -B its value, a valued flag (one of valued) takes the next word even when it starts
    with -, and `--` ends the flags."""
    pairs, positional, at = [], [], 0
    while at < len(args):
        arg, at = args[at], at + 1
        if arg == "--":
            return pairs, positional + args[at:]
        if arg.startswith("--"):
            name, equals, value = arg.partition("=")
            if not equals and name in valued and at < len(args):
                value, at, equals = args[at], at + 1, True
            pairs.append((name, value if equals else None))
        elif arg.startswith("-") and len(arg) > 1:
            letters = arg[1:]
            while letters:
                name, letters = "-" + letters[0], letters[1:]
                if letters.startswith("="):
                    pairs.append((name, letters[1:]))
                    break
                if name in valued:
                    if not letters and at < len(args):
                        letters, at = args[at], at + 1
                    pairs.append((name, letters))
                    break
                pairs.append((name, None))
        else:
            positional.append(arg)
    return pairs, positional


def gh_switch(args, *names):
    """Whether a boolean gh flag, under any of its names, is on: `--open`, `--open=true`, `-d`,
    or `-df`. gh reads a value with Go's strconv.ParseBool, so f, F, false, False, FALSE,
    and 0 are off."""
    value = next((value or "true" for name, value in reversed(gh_options(args)[0]) if name in names), "false")
    return value.lower() not in ("false", "f", "0")


def gh_flag(args, *names):
    """The value of the last of names in args (`-R x`, `--repo x`, `--repo=x`, `-Rx`), or None."""
    return next((value for name, value in reversed(gh_options(args)[0]) if name in names), None)


def same_repo(one, other):
    """Whether two remote URLs or paths name the same repo: the same host, port, and path, so
    `git@github.com:o/r.git` and `https://github.com/o/r` match, or the same local path. A
    default port (22, 80, 443) counts as none."""
    def place(url):
        url = url.strip().rstrip("/").removesuffix(".git")
        found = re.fullmatch(r"(?:[a-z][\w+.-]*://)?(?:[^@/]+@)?([^/:]+)(?::(\d+))?[:/](.+)", url)
        if not found:
            return None, None, os.path.normpath(url)
        host, port, path = found.groups()
        return host.lower(), None if port in (None, "22", "80", "443") else port, path.lower()
    return place(one) == place(other)


def origin(cwd):
    """The checkout's origin URL, or "" outside a checkout or without one."""
    return subprocess.run(["git", "remote", "get-url", "origin"], cwd=cwd, capture_output=True, text=True).stdout
