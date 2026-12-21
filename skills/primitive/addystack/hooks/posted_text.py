"""Which text a tool call is about to post, and where, for named-links-check.py. Owns every
rule about it: the routes (gh pr create but not its --dry-run, edit, and comment in Bash;
T3's pull_request_create, pull_request_update, pull_request_respond, pull_request_review,
and comment_on_issue; Linear's writes, directly or through Executor's `call`: the
save_issue, save_comment, and save_project of its older server and the Create, Update, Post,
Edit, and Submit tools, such as UpdateIssue and PostComment, of its current one), gh's body
flags, a heredoc the same command writes to its body file, a body file's bounds, and Linear's
fields and patch operations. Titles and relation fields are never posted text here.

A body it can't place, such as stdin, a FIFO, a device, an oversized or unreadable file, or
a file the command writes some other way than a heredoc, yields no Post, so the check
passes it.

It reads a command as the gates do (shell_dirs): heredoc bodies and quoted strings are
data, kept aside by placeholder so the words and pieces around them read as the shell splits
them, and `Walk` says where each piece runs, which places a relative --body-file.

Known limits, each a missed or extra reminder, never a lost post:
- A Linear patch's inserted fragments are read joined in operation order, not where Linear
  places them, so a code fence one fragment opens can hide an id in the next. A v4a patch's
  kept lines aren't read either, so a fence they open can hide or show an id, and an id they
  already name gets one reminder when an added line cites it bare.
- A T3 review's body and line comments, which GitHub renders apart, are read joined too, so
  a code fence one leaves open can hide an id in the next, or show one in its code block.
- A gh post's target names the repo only when -R or --repo gives it, so an identical
  comment to the same PR number in another checkout, in one session, passes as a retry.
- gh's -R or --repo before the pr subcommand (`gh -R o/r pr comment`) isn't read as a post.
- A heredoc written to the body file inside an if, a loop, or after `||` is read as if it
  ran.
- A variable set in an && chain (`cd repo && S=/tmp/x`) is read as set after the chain
  ends, as agents write it before a later gh line; had it not run, gh would read another
  path."""
import os, re, stat
from typing import Callable, Dict, List, NamedTuple, Optional, Tuple


# The tool names whose calls may post text, as one regex both runtimes' manifest entries
# carry; test_named_links checks the manifest against it.
MATCHER = ("Bash|mcp__t3-code__(pull_request_(create|update|respond|review)|comment_on_issue)"
           "|mcp__.*[Ll]inear.*__(save_(issue|comment|project)|(Create|Update|Post|Edit|Submit)[A-Z]\\w*)"
           "|mcp__executor(-.+)?__call")


class Post(NamedTuple):
    target: str  # where it posts, as the call names it: "gh pr comment 12", "UpdateIssue DEV-4"
    text: str    # the Markdown it posts there


# A body file past this is no PR body or comment gh would send (GitHub caps a body at 65,536
# characters), so it isn't read.
_MOST_BYTES = 512 * 1024
_SUBCOMMANDS = {"create", "new", "edit", "comment"}
# Commands that only read the files they name, so naming the body file before gh changes
# nothing; a redirect into it still does.
_READS = {"cat", "grep", "rg", "wc", "head", "tail", "diff", "cmp", "ls", "stat", "file", "test", "[", "less",
          "shasum", "sha256sum", "md5"}
# Builtins that may change a variable they name, so its earlier value can't be trusted after.
_SETS_VARIABLES = {"read", "unset", "declare", "typeset", "local", "readonly", "printf", "mapfile", "readarray",
                   "getopts"}
# Placeholders for a heredoc body (H) and a quoted string (Q): no character Walk splits on.
_HOLD = re.compile(r"\x01([HQ])(\d+)\x01")
# A write to a file: `> f`, `>| f`, `1>f`, or an append, `>> f`, whose result it can't place.
_WRITE = re.compile(r"(?<![<>&])\d*(>>|>\|?)\s*([^\s<>&]+)")
# A quoted command substitution that only prints a heredoc, gh's usual --body form.
_CAT = re.compile(r"\$\(\s*cat\s*<<\x01H(\d+)\x01\s*\)")
# What the shell expands in a double-quoted string, an unquoted word, or an unquoted
# heredoc: a $ or a backtick after an even run of backslashes, which escape each other.
_EXPANDS = re.compile(r"(?<!\\)(?:\\\\)*[$`]")
# A plain variable, $NAME or ${NAME}, that a body file's path may hold.
_VARIABLE = re.compile(r"(?<!\\)((?:\\\\)*)\$(?:\{([A-Za-z_]\w*)\}|([A-Za-z_]\w*))")
_COMMENT = re.compile(r"(?:(?<=[;&|(`])|(?<=(?<!\\)\s)|^)#[^\n]*", re.M)


def posts(tool_name: object, tool_input: object, cwd: Optional[str]) -> List[Post]:
    """Each text this call would post that can be placed, in the order the call posts them;
    [] for any other call or a shape it doesn't expect."""
    if not isinstance(tool_name, str) or not isinstance(tool_input, dict):
        return []
    for pattern, read in _ROUTES:
        found = re.fullmatch(pattern, tool_name)
        if found:
            return read(found, tool_input, cwd)
    return []


def _bash(found: "re.Match", tool_input: dict, cwd: Optional[str]) -> List[Post]:
    """One Post per gh pr create, new, edit, or comment in the command that has a body."""
    command = tool_input.get("command")
    if not isinstance(command, str) or not re.search(r"\bgh\b", command):
        return []
    from shell_dirs import ASSIGNMENT, HEREDOC, OPAQUE, QUOTED, Walk, gh_options, gh_switch  # only a gh command pays for shutil
    # A heredoc's body, None when the shell expands it (an unquoted delimiter and a $ or `),
    # so what it posts can't be known here.
    bodies: List[Optional[str]] = []
    quoted: List[Tuple[str, bool]] = []  # each quoted string's text as written, and whether it's in double quotes

    def hold_heredoc(match: "re.Match") -> str:
        whole, delimiter = match.group(0), match.group(1)
        opener = re.match(r"<<(-?)\s*(['\"]?)\w+['\"]?", whole)
        line_end = whole.index("\n")
        body = whole[line_end + 1:-len(delimiter) - 1]
        if opener.group(1):  # <<- drops each line's leading tabs
            body = re.sub(r"^\t+", "", body, flags=re.M)
        bodies.append(None if not opener.group(2) and _EXPANDS.search(body) else body)
        return f"<<\x01H{len(bodies) - 1}\x01{whole[opener.end():line_end]}\n"

    def hold_quoted(match: "re.Match") -> str:
        text = match.group(0)
        quoted.append((text[1:-1], text[0] == '"'))
        return f"\x01Q{len(quoted) - 1}\x01"

    code = _COMMENT.sub("", QUOTED.sub(hold_quoted, HEREDOC.sub(hold_heredoc, command)))

    def value(word: str, env: Optional[Dict[str, Optional[str]]] = None) -> Optional[str]:
        """A word's text with its quoted strings and heredoc bodies put back, and each $NAME
        or ${NAME} that `env` holds filled in; a quoted `"$(cat <<EOF … EOF)"` is the
        heredoc's body. None when the shell expands any other part of it, such as `"see
        $LINK"` with no LINK set earlier in the command."""
        unknown = []

        def fill(text: str) -> str:
            def variable(match: "re.Match") -> str:
                known = (env or {}).get(match.group(2) or match.group(3))
                unknown.extend([True] if known is None else [])
                return match.group(1) + (known or "")
            text = _VARIABLE.sub(variable, text)
            unknown.extend([True] if _EXPANDS.search(text) else [])
            return text

        def put_back(held: "re.Match") -> str:
            if held.group(1) == "H":
                body = bodies[int(held.group(2))]
            else:
                text, double = quoted[int(held.group(2))]
                cat = _CAT.fullmatch(text)
                if not cat:
                    # In double quotes the shell expands first, then drops the backslashes
                    # that escape \\, ", $, and `.
                    return _HOLD.sub(put_back, re.sub(r'\\([\\"$`])', r"\1", fill(text)) if double else text)
                body = bodies[int(cat.group(1))]
            unknown.extend([True] if body is None else [])
            return body or ""
        found = "".join(put_back(part) if part.group(1) else fill(part.group(0))
                        for part in re.finditer(r"\x01([HQ])(\d+)\x01|[^\x01]+", word))
        return None if unknown else found

    def place(word: str, where: Tuple[Optional[str], Dict[str, Optional[str]]]) -> Optional[str]:
        """The absolute path a word names in a piece that runs from `where`'s directory with
        its variables, or None."""
        at, env = where
        path = value(word, env)
        if not path or re.search(r"[*?\[{]", path):
            return None
        path = os.path.expanduser(path)
        if os.path.isabs(path):
            return os.path.normpath(path)
        return os.path.normpath(os.path.join(at, path)) if at else None

    walk = Walk(code, cwd or "")
    # Variables the command sets before each piece, as agents keep a body file's folder in
    # one (S=/tmp/x && gh pr edit 5 --body-file $S/body.md); None for one it can't read, one
    # set where it may not hold (inside an if, a subshell, or after ||), and one a later
    # command may change (read, unset, a for loop, eval).
    env: Dict[str, Optional[str]] = {}
    pieces = []  # (words, lead, the piece's text, (its cwd or None, the variables set before it))
    for at, words, lead in walk:
        known = bool(cwd) and "dir" not in walk.unknown
        pieces.append((words, lead, walk.pieces[at], (walk.cwd if known else None, dict(env))))
        command_word = words[lead] if lead < len(words) else None
        if command_word in OPAQUE:
            env = dict.fromkeys(env)
        elif command_word in _SETS_VARIABLES or words[:1] in (["for"], ["select"]):
            for word in words:
                if word.partition("=")[0] in env:
                    env[word.partition("=")[0]] = None
        for word in words[:lead + 1]:  # S+=/b appends, so S's value is no longer the one it holds
            if re.match(r"[A-Za-z_]\w*\+=", word) and word.partition("+=")[0] in env:
                env[word.partition("+=")[0]] = None
        sets = words[:lead] if lead == len(words) else words[lead + 1:] if command_word == "export" else []
        for word in sets:
            if ASSIGNMENT.match(word):
                name, _, given = word.partition("=")
                env[name] = None if walk.may_not_run() else value(given, env)

    found_posts = []
    for index, (words, lead, text, at) in enumerate(pieces):
        if words[lead:lead + 2] != ["gh", "pr"] or len(words) < lead + 3 or words[lead + 2] not in _SUBCOMMANDS:
            continue
        flags, positional = gh_options(words[lead + 3:])
        # A word the shell expands that it can't fill in stays as written and counts as on.
        given_words = [value(word, at[1]) or word for word in words[lead + 3:]]
        if words[lead + 2] in ("create", "new") and gh_switch(given_words, "--dry-run"):
            continue  # prints the PR and posts nothing, so a denial would pass the real create
        body_flags = [(name, given) for name, given in flags if name in ("-b", "--body", "-F", "--body-file")]
        if not body_flags:
            continue
        name, given = body_flags[-1]  # pflag keeps a string flag's last value
        if given is None:
            continue
        if name in ("-b", "--body"):
            body = value(given, at[1])
        elif value(given, at[1]) == "-":  # stdin: only a heredoc on this gh command places it
            held = re.findall(r"<<\x01H(\d+)\x01", text)
            body = bodies[int(held[-1])] if held else None
        else:
            body = _file_body(place(given, at), index, pieces, bodies, place)
        if body is None:
            continue
        repo = [given for flag, given in flags if flag in ("-R", "--repo")][-1:]
        where = [value(word, at[1]) for word in positional[:1] + repo]
        if None in where:  # a PR or repo it can't read would key this denial on the wrong post
            continue
        found_posts.append(Post(" ".join(["gh", "pr", words[lead + 2], *where]), body))
    return found_posts


def _file_body(path: Optional[str], index: int, pieces: list, bodies: List[Optional[str]],
               place: Callable[[str, tuple], Optional[str]]) -> Optional[str]:
    """The text a --body-file at `path` holds when the gh command at `index` reads it: the
    heredoc a `cat > path <<EOF` in the same command wrote last before it, else the file on
    disk. None when the command names the path any other way before it, so it may write it;
    a piece after the gh command, such as `&& rm body.md`, runs once gh has read it."""
    if path is None:
        return None
    written: Optional[str] = None
    wrote = False
    for words, lead, text, at in pieces[:index]:
        writes = [(mode, place(target, at)) for mode, target in _WRITE.findall(text)]
        named = [place(re.sub(r"^\d*[<>|]+", "", word), at) for word in words]
        if path not in named and path not in [target for _, target in writes]:
            continue
        if path not in [target for _, target in writes] and _reads_only(words, lead):
            continue
        held = re.findall(r"<<\x01H(\d+)\x01", text)
        if (words[lead:lead + 1] == ["cat"] and held
                and [target for mode, target in writes if mode != ">>"] == [path] and len(writes) == 1):
            written, wrote = bodies[int(held[-1])], True
        else:
            return None
    return written if wrote else _file(path)


def _reads_only(words: List[str], lead: int) -> bool:
    """Whether a piece's command only reads the files it names, such as open-pr's
    check-body.mjs run before every --body-file post, or cat, grep, and wc."""
    command = words[lead:lead + 1]
    if command == ["node"]:
        return words[lead + 1:lead + 2] != [] and words[lead + 1].endswith("check-body.mjs")
    return bool(command) and command[0] in _READS


def _file(path: str) -> Optional[str]:
    """A regular file's text, at most _MOST_BYTES, else None. It opens without blocking, so
    a FIFO's writer is never awaited."""
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        status = os.fstat(handle)
        if not stat.S_ISREG(status.st_mode) or status.st_size > _MOST_BYTES:
            return None
        with os.fdopen(handle, "rb") as stream:
            handle = None
            return stream.read(_MOST_BYTES + 1).decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    finally:
        if handle is not None:
            os.close(handle)


def _t3(found: "re.Match", tool_input: dict, cwd: Optional[str]) -> List[Post]:
    """The text a T3 pull_request_create, pull_request_update, pull_request_respond,
    pull_request_review, or comment_on_issue posts, as one Post: its body, and each of a
    review's line comments. Where: the PR's number, or the issue's url or key."""
    comments = tool_input.get("comments")
    lines = [comment.get("body") for comment in comments if isinstance(comment, dict)] if isinstance(comments, list) else []
    parts = [part for part in [tool_input.get("body"), *lines] if isinstance(part, str)]
    if not parts:
        return []
    where = [str(tool_input[key]) for key in ("number", "url", "key") if isinstance(tool_input.get(key), (str, int))]
    return [Post(" ".join([found.group(1), *where]), "\n\n".join(parts))]


# A Linear tool that writes: the older server's save tools, or the current server's verbs.
_LINEAR_WRITE = r"save_(?:issue|comment|project)|(?:Create|Update|Post|Edit|Submit)[A-Z]\w*"


def _linear(tool: str, fields: object) -> List[Post]:
    """A Linear write's posted text as one Post: its description, body, or content, and each
    operation's inserted text. Titles, a patch's anchor, old_string, and kept lines, and
    relation fields such as relatedTo, blocks, and parentId cite ids on purpose, so they
    aren't read."""
    if not isinstance(fields, dict):
        return []
    parts: List[str] = []
    for name in ("description", "body", "content"):
        parts += _inserted(fields.get(name))
    patch = fields.get("patch")
    for op in patch if isinstance(patch, list) else []:
        if isinstance(op, dict):
            parts += [op[name] for name in ("new_string", "text") if isinstance(op.get(name), str)]
    if not parts:
        return []
    # Where it posts: the item it writes, or a new one's parent, team, or name, each named by
    # its field and sorted, so a denial on one never lets the same text through on another,
    # and a retry with its fields in another order still matches.
    where = sorted(found for key, value in fields.items() for found in _where(key, value))
    if tool.startswith("Create") or (tool in ("save_issue", "save_project") and "id" not in fields):
        where = ["new", *where]
    return [Post(" ".join([tool, *where]), "\n\n".join(parts))]


def _inserted(value: object) -> List[str]:
    """The text a Linear field writes: a string whole, or from a list of {type, value}
    operations, a replace's value and the lines a v4a patch adds, each without its +."""
    if isinstance(value, str):
        return [value]
    found: List[str] = []
    for op in value if isinstance(value, list) else []:
        if not isinstance(op, dict) or not isinstance(op.get("value"), str):
            continue
        if op.get("type") == "replace":
            found.append(op["value"])
        elif op.get("type") == "patch":
            added = [line[1:] for line in op["value"].splitlines() if line.startswith("+")]
            found += ["\n".join(added)] if added else []
    return found


# The fields that hold text a write posts or quotes, not where it goes.
_QUOTED = {"body", "description", "content", "patch", "text", "title", "value", "anchor"}


def _where(key: str, value: object) -> List[str]:
    """What a field says about the write's place, as `field=value` parts: each reference's
    (a dict with an id, key, or type) id or key and its other plain fields, alone or in a
    list, such as issue, parentDocument with its type, teams, or a review finding's target;
    a flag set to true, such as personal or workspace; and an id, team, or name given as
    text, such as the older server's id, issueId, or team."""
    if key in _QUOTED:
        return []
    if isinstance(value, list):
        return [found for item in value if isinstance(item, dict) for found in _where(key, item)]
    if isinstance(value, dict):
        if not {"id", "key", "type"} & set(value):
            return []  # not a reference, such as a relation or a date
        return [f"{key if part in ('id', 'key') else f'{key}.{part}'}={given}"
                for part, given in value.items() if part not in _QUOTED and isinstance(given, (str, int))]
    if value is True:
        return [key]
    textual = key in ("id", "team", "name") or key.endswith("Id")
    return [f"{key}={value}"] if textual and isinstance(value, (str, int)) else []


def _direct(found: "re.Match", tool_input: dict, cwd: Optional[str]) -> List[Post]:
    return _linear(found.group(1), tool_input)


# An Executor call's path to a Linear write: tools["linear-mcp"].UpdateIssue or
# tools.linear-mcp.save_issue, any app slug that names Linear.
_EXECUTOR_PATH = re.compile(r"tools\s*(?:\[\s*[\"']([^\"']+)[\"']\s*\]|\.([\w-]+))\s*\.\s*(" + _LINEAR_WRITE + ")")


def _executor(found: "re.Match", tool_input: dict, cwd: Optional[str]) -> List[Post]:
    """Executor's `call`: `calls` is one {path, input} or a list of them, and a Linear
    write's fields sit in input["input"], beside the accountId."""
    calls = tool_input.get("calls")
    found_posts: List[Post] = []
    for call in calls if isinstance(calls, list) else [calls]:
        if not isinstance(call, dict) or not isinstance(call.get("path"), str):
            continue
        path = _EXECUTOR_PATH.fullmatch(call["path"].strip())
        given = call.get("input")
        if path and "linear" in (path.group(1) or path.group(2)).lower() and isinstance(given, dict):
            found_posts += _linear(path.group(3), given.get("input"))
    return found_posts


_ROUTES: List[Tuple[str, Callable[["re.Match", dict, Optional[str]], List[Post]]]] = [
    ("Bash", _bash),
    (r"mcp__t3-code__(pull_request_(create|update|respond|review)|comment_on_issue)", _t3),
    (r"mcp__.*[Ll]inear.*__(" + _LINEAR_WRITE + ")", _direct),
    (r"mcp__executor(-.+)?__call", _executor),
]
