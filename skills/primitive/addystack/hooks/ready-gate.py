#!/usr/bin/env python3
"""PreToolUse on Bash: before `gh pr ready`, `gh stack submit --open`, or `gh pr create`
(or `gh pr new`) without `--draft`, check each PR the command would mark ready for
review, and deny it unless review-loop recorded a result for that PR's diff in
verify-work's store (verdicts.py `review`): the rounds it ran, or a skip with its reason.
A result matches on patch-id, as a verdict does, so a clean rebase keeps it and a new
commit needs another. A skip passes, and the user sees its reason.
In a checkout whose policy names a review App (resolved.py), a `gh pr ready` also needs the
PR body's Gated line (gated_line.py), the author's verdicts, or `**Gated:** none` when the
gates found nothing, whatever the body's Decisions rows. When the line
sends any decision to review, the author's last handoff comment must send each such decision
to the logins the line names, and each of its reviewers needs a live review request, or a
request they answered with a review, made after the handoff before the last one that changed
what they're asked, in the PR's timeline order. `gh stack submit --open` checks each open PR it readies the same way.
There, a PR that would open ready (`gh pr create` without `--draft`, or a stack submit's new
layer) is denied unless its `--body-file` holds a Gated line that sends nothing to review: it
opens as a draft, takes the mark-ready step, then `gh pr ready`. The author's agent writes the line and the requests
with request-human-review's mark-ready step, which the denial names.
In Nov 2026, R58 found no review-loop at all on three work-repo PRs a teammate later
caught bugs in, and on a doc stack it ran on one layer but not the ones the teammate
commented on. R59 found that review-loop's text catches those bugs when it runs at the
PR's real head.
The hook sees the command before any of it runs, so it denies a ready chained after a
command that can move a branch or a PR's base (a commit, push, rebase, `gh stack` sync,
`gh pr create`, or `gh pr edit --base`): run the ready on its own. It follows the shell's
directory through cd, pushd, and popd, and its GH_REPO, and denies a ready after one it
can't place: inside a subshell, pipeline, or block, after `||`, past the `&&` chain it ran
in, or to where only the shell knows (a variable, ~+, a dir-stack entry, CDPATH, a changed
HOME, zsh's AUTO_CD), and after a GH_REPO change it doesn't follow, such as `export -n`.
Fails closed: when a check can't run, or can't finish in time, it denies. Known limits, as
merge-gate.py's: a PR marked ready through `gh api` or GitHub's web page, `gh` run by its
path or through an alias from `gh alias set`, a command that runs only inside quotes or a
heredoc, a create or submit aimed at a repo other than `origin` (`-R`, `GH_REPO`, a fork's
`owner:branch` head, a push remote), and in Codex a command that reaches its repo only
through `workdir`, and a hook timeout, which Codex lets through. `gh stack submit` without
`--auto` in a terminal opens an editor whose new PRs default to ready; agents run it
without a terminal, which opens drafts."""
import json, os, pathlib, re, signal, subprocess, sys, urllib.parse

from shell_dirs import (ASSIGNMENT, BRANCH_MOVES, HEREDOC, LEADS, QUOTED, Walk, gh_flag, gh_options, gh_switch, joined,
                        origin, same_repo, unreadable)

HERE = os.path.dirname(os.path.realpath(__file__))
RECORD = os.path.join(HERE, "verdicts.py").replace(os.path.expanduser("~"), "~", 1)
# The block request-human-review's handoff.py ends its comment with: v2 JSON naming each reviewer.
HANDOFF = re.compile(r"<!-- addystack-handoff:v2\n(.*?)\n-->", re.S)
# What a reviewer is asked of a handoff decision, as request-human-review's handoff.py CONTENT names it.
THEIRS = ("key", "decision", "ask", "why", "code")
# What a denial says a PR body lacks: the line every PR there needs, the gates' finding or none.
NO_LINE = ("has no Gated line: write the author's verdict on each gated decision, or `**Gated:** none` when the "
           "gates found nothing")
# What the Gated check reads of an open PR, from `gh pr view`.
PR_FIELDS = "number,url,baseRefName,baseRefOid,headRefOid,body,reviewRequests,author"
# Under the manifest's 60 s, so a slow check still denies; tests shorten it.
SECONDS = int(os.environ.get("READY_GATE_SECONDS", "45"))

payload = json.load(sys.stdin)
command = (payload.get("tool_input") or {}).get("command", "")

# Heredoc bodies and quoted strings are data (PR bodies, grep patterns), not commands; a
# quoted single word ("12", 'feat/x') is an argument, so it keeps its value, unless it starts
# with #, which would then read as a comment.
code = HEREDOC.sub("", command)
code = re.sub(r"'((?!#)[^'\s;&|<>$]*)'|\"((?!#)[^\"\s;&|<>\\$`]*|\$\{?[A-Za-z_]\w*\}?)\"",
              lambda m: m.group(1) or m.group(2) or "''", code)  # a quoted "$n" stays a variable
code = QUOTED.sub("''", code)
# Comments aren't arguments: a # that starts a word, so not after an escaped space.
code = joined(re.sub(r"(?:(?<=[;&|(`])|(?<=(?<!\\)\s)|^)#[^\n]*", "", code, flags=re.M))  # then continuations
code = re.sub(r"\d*(?:>>?|<)(?:&\d+-?|\s*[^\s;&|]+)", " ", code)  # nor are redirections, once lines are joined
# gh commands that move a PR's head or base, or the branch a bare `gh pr ready` reads; co is
# checkout's built-in alias. Aliases from `gh alias set` aren't read.
SHIFTS = {("pr", "checkout"), ("pr", "co"), ("pr", "update-branch"), ("pr", "merge")}
WORDS = {("pr", "ready"): "ready", ("pr", "create"): "create", ("pr", "new"): "create", ("stack", "submit"): "submit"}
# Commands that print or search their arguments, so a gh among them is text, not a command.
TEXT = {"echo", "printf", "print", ":", "true", "false", "test", "[", "[[", "grep", "egrep", "fgrep", "rg", "ag",
        "man", "which", "type", "whatis", "apropos"}


# Where the shell is (shell_dirs.Walk, as merge-gate.py reads it too) and which repo GH_REPO
# names as it runs each command; the walk's unknown says why the gate can't tell from there on.
walk = Walk(code, payload.get("cwd") or os.getcwd())
repo, exported = os.environ.get("GH_REPO") or None, "GH_REPO" in os.environ  # the shell's, from this session's
allexport = False
moved, readies = False, []
loops = []  # (name, its words or None when the shell makes them, depth) for each `for` the command is in
quoted_strings = QUOTED.findall(command)
OPAQUE = {"eval", "source", ".", "let", "read", "printf", "declare", "typeset", "local", "readarray", "mapfile", "getopts"}
# A function, trap, or alias the command defines runs code the gate doesn't follow to its
# call, so no loop name in such a command is one the gate can read.
DEFINES = bool(re.search(r"\b[A-Za-z_][\w-]*\s*\(\s*\)|\b(?:function|trap|alias)\s", code))
if re.search(r"\$\{GH_REPO:?=", command):  # an expansion that assigns, even inside quotes
    walk.unknown["repo"] = "assigns GH_REPO in a `${GH_REPO:=…}` expansion"
pieces, unsure = walk.pieces, walk.unsure
for at, words, lead in walk:
    depth, cwd, unknown = walk.depth, walk.cwd, walk.unknown
    if lead and words[lead - 1] == "for" and lead < len(words):
        name = words[lead]
        listed = words[lead + 2:] if words[lead + 1:lead + 2] == ["in"] else None  # bare `for n` reads "$@"
        # A word the shell rewrites (an escape, a quote) isn't the value, and a name the command
        # sets anywhere but a for header (n=13, read n, ((n++))) may not hold it when the ready runs.
        if listed is not None and any(unreadable(word) or re.search(r"[\\'\"`]", word) for word in listed):
            listed = None
        loops.append([name, listed, depth, at])
    # A word that is a loop's name (read n, printf -v n, an inner for n) or sets it (n=13,
    # n+=1, n++, ${n:=13}) may change it before a ready in that loop, which then can't read it,
    # as may code the gate can't see into: quoted text naming it (let "n = 13"), or eval,
    # source, or a builtin that writes a variable by name, run inside the loop.
    for loop in loops:
        n = re.escape(loop[0])
        if DEFINES or words[lead:lead + 1] and words[lead] in OPAQUE or any(re.search(rf"(?<![\w$.{{/-]){n}(?!\w)", re.sub(rf"\$\{{?{n}\}}?", "", quoted))
                         for quoted in quoted_strings):
            loop[1] = None
        if any((re.fullmatch(rf"(?:\+\+|--)?{n}(?:\[.*|\+?=.*|\+\+|--)?", word) or re.search(rf"\$\{{{n}:?[=?+-]", word))
               and not (at == loop[3] and word == loop[0] and words.index(word) == lead) for word in words):
            loop[1] = None
    loops = [loop for loop in loops if loop[2] <= depth]
    command = words[lead] if lead < len(words) else None
    if command in TEXT:
        continue
    # gh sees GH_REPO only once it's exported: by export, declare -x, set -a, or the session.
    # Any other way a command touches GH_REPO (export -n, typeset +x, env -u) it doesn't follow.
    shell_options = [word for word in (words[lead + 1:] if command in ("export", "declare", "typeset", "unset") else [])
                     if word[:1] in "-+"]
    if command == "set":  # its options run up to `-`, `--`, or the first positional parameter
        given, turned = words[lead + 1:], None
        while given and given[0][:1] in "-+" and given[0] not in ("-", "--"):
            option = given.pop(0)
            if "a" in option[1:] or option.endswith("o") and given[:1] == ["allexport"]:
                turned = option[0] == "-"
            if option.endswith("o"):
                given = given[1:]
        if turned is not None and not unsure("repo", "runs `set`"):
            allexport = turned
    followed = (shell_options in ([], ["-x"]) and command in (None, "export", "declare", "typeset", "unset")
                or "gh" in words and all(ASSIGNMENT.match(word) or word in ("env", *LEADS)
                                         for word in words[:words.index("gh")]))
    if any("GH_REPO" in word for word in words) and not followed:
        unknown.setdefault("repo", f"runs `{' '.join(words[lead:lead + 2])}` on GH_REPO in a way it doesn't follow")
    exports = command == "export" or command in ("declare", "typeset") and shell_options == ["-x"] or allexport
    sets = words if command is None else words[lead + 1:] if command in ("export", "declare", "typeset") else []
    for word in sets:
        name, equals, value = word.partition("=")
        if name == "GH_REPO" and not unsure("repo", "sets GH_REPO"):
            repo, exported = (value or None) if equals else repo, exported or exports
    if command == "unset" and "GH_REPO" in words and not unsure("repo", "unsets GH_REPO"):
        repo, exported = None, False
    if "gh" in words:
        rest = words[words.index("gh") + 1:]
        named = [word[len("GH_REPO="):] for word in words[:words.index("gh")] if word.startswith("GH_REPO=")]
        # gh takes the repo (-R repo, -Rrepo, --repo=repo) before or between its command words.
        globals_, names, at_word = [], [], 0
        while at_word < len(rest) and len(names) < 2:
            word = rest[at_word]
            taken = 2 if word in ("-R", "--repo") else 1
            if word.startswith("-R") or word.startswith("--repo"):
                globals_ += rest[at_word:at_word + taken]
            else:
                names.append(word)
            at_word += taken
        kind, args = WORDS.get(tuple(names)), globals_ + rest[at_word:]
        moved = moved or tuple(names) in SHIFTS or bool(names == ["pr", "edit"] and gh_flag(args, "-B", "--base"))
        if kind and not (gh_switch(args, "-h", "--help") or (kind == "ready" and gh_switch(args, "--undo"))
                         or (kind == "create" and (gh_switch(args, "-d", "--draft") or gh_switch(args, "--dry-run")
                                                   or gh_switch(args, "-w", "--web")))
                         or (kind == "submit" and not gh_switch(args, "--open"))):
            reasons = [f"this command {unknown['dir']}, so the gate can't tell which checkout the ready runs in: "
                       "`cd <checkout> && gh pr ready <N>` on its own"] if "dir" in unknown else []
            # gh takes -R over GH_REPO, and GH_REPO before the command over the shell's.
            value = None
            if not gh_flag(args, "-R", "--repo"):
                value = named[-1] if named else repo if exported else None
                wrapped = [word for word in words[:words.index("gh")] if word[:1] == "-"]  # env -u, env -i
                said = (f"sets GH_REPO to `{value}`, which it can't read" if value and unreadable(value)
                        else f"runs gh after `{' '.join(wrapped)}`, which may change its GH_REPO" if wrapped
                        else None if named else unknown.get("repo"))
                if said:
                    reasons.append(f"this command {said}, so the gate can't tell which repo the ready reads: "
                                   "name it with `-R <owner>/<repo>`")
            # A literal loop's ready runs once per word, as `for n in 12 13; do gh pr ready $n; done`.
            runs, bound = [args], set()
            for name, listed, *_ in reversed(loops):  # the innermost loop's binding of a name wins
                if name in bound:
                    continue
                bound.add(name)
                here = re.compile(rf"\${name}\b|\${{{name}}}")
                if listed and any(here.search(arg) for arg in args):
                    runs = [[here.sub(lambda _, word=word: word, arg) for arg in one] for one in runs for word in listed]
            if kind == "ready" and any("$" in arg or arg == "''" for one in runs for arg in gh_options(one)[1]):
                reasons.append(f"its `gh pr ready {' '.join(gh_options(args)[1])}` reads a shell variable or quoted "
                               "text the gate can't expand: write each PR out, as `gh pr ready 12 && gh pr ready 13`")
            readies += [(kind, one, cwd, value, moved, reasons) for one in runs]
    # A create, even a draft or a dry run, may push its branch first, so it moves a later ready's head.
    moved = moved or bool(BRANCH_MOVES.search(pieces[at])) or "gh" in words and names in (["pr", "create"], ["pr", "new"])
if not readies:
    sys.exit(0)


def deny(*reasons, then=None):
    then = then or (f"Run review-loop on each to its end, which records it, or record a skip with its reason: "
                    f"`python3 {RECORD} review <base> <head> --skip '<reason>'`")
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": f"Ready gate: {'; '.join(reasons)}. {then}. Don't route around the gate with "
                                    "`gh api` or the web.",
    }}))
    sys.exit(0)


for *_, reasons in readies:
    if reasons:
        deny(*reasons)
if any(moved for *_, moved, _ in readies):
    deny("this command can move a branch before it marks a PR ready, and the gate checks the heads before "
         "anything runs: push first, then run the ready as its own command")


def out_of_time(*_):
    raise TimeoutError(f"took over {SECONDS} s")


def run(cwd, *cmd):
    result = subprocess.run(cmd, cwd=cwd, capture_output=True)
    if result.returncode:
        raise RuntimeError(f"`{' '.join(cmd[:4])}` failed: {result.stderr.decode(errors='replace').strip()[:200]}")
    return result.stdout.decode(errors="surrogateescape").strip()


def targets(kind, args, cwd):
    """The checkout to check in, and (label, base, head, pr) for each PR the command marks
    ready: base and head as refs or SHAs, and pr what the Gated check reads: for a `gh pr
    ready`, the PR as `gh pr view` reads PR_FIELDS; for a stack's open layer, {'number'}; for a
    PR the command opens, {'new': True, 'body'}, its `--body-file`'s text, or None when unknown."""
    repo = gh_flag(args, "-R", "--repo")
    if kind == "ready":
        positional = gh_options(args)[1]
        pr = json.loads(run(cwd, "gh", "pr", "view", *positional[:1], *(["-R", repo] if repo else []),
                            "--json", PR_FIELDS))
        # A PR another repo holds (-R, GH_REPO, its URL, or gh's pick in a fork's clone) is fetched from it.
        home = re.sub(r"/pull/\d+/?$", "", pr["url"])
        # A ready that names its repo (-R, GH_REPO) and runs outside any checkout, as `cd ~ && gh
        # pr ready 12 -R o/r`, is checked in the session's own checkout when that's a clone of
        # the PR's repo: the gate needs only its git objects and verdict store.
        session = payload.get("cwd") or os.getcwd()
        inside = lambda path: subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=path, capture_output=True,
                                             text=True).stdout.strip() == "true"  # a bare repo prints false
        named = bool(repo or os.environ.get("GH_REPO"))
        here = inside(cwd)
        if named and not here and cwd != session and inside(session) and same_repo(origin(session), home):
            cwd = session
        elif named and not here:
            raise RuntimeError(f"`{cwd}` isn't a checkout of {home}, so its verdicts can't be read: run it from one, "
                               f"as `cd <checkout of {home}> && gh pr ready {pr['number']}`")
        remote = origin(cwd)
        source = "origin" if remote.strip() and same_repo(remote, home) else home + ".git"
        run(cwd, "git", "fetch", "--quiet", "--no-tags", source, pr["baseRefName"], f"pull/{pr['number']}/head")
        return cwd, [(f"#{pr['number']}", pr["baseRefOid"], pr["headRefOid"], pr)]
    if kind == "create":
        # gh's own picks: --head names a pushed branch it won't push; the base is --base,
        # then the branch's gh-merge-base config, then the default branch.
        named = gh_flag(args, "-H", "--head")
        branch = named or run(cwd, "git", "branch", "--show-current")
        config = subprocess.run(["git", "config", f"branch.{branch}.gh-merge-base"], cwd=cwd, capture_output=True,
                                text=True).stdout.strip()
        base = gh_flag(args, "-B", "--base") or config or run(
            cwd, "gh", "repo", "view", *([repo] if repo else []), "--json", "defaultBranchRef",
            "--jq", ".defaultBranchRef.name")
        refs = [base] + ([branch] if named else [])
        run(cwd, "git", "fetch", "--quiet", "--no-tags", "origin",
            *(f"+refs/heads/{ref}:refs/remotes/origin/{ref}" for ref in refs))
        body, given = None, gh_flag(args, "-F", "--body-file")
        if given and given != "-":
            try:
                body = pathlib.Path(cwd, given).read_text()
            except (OSError, UnicodeDecodeError):
                pass
        return cwd, [(f"the new PR from {branch}", f"refs/remotes/origin/{base}",
                      f"refs/remotes/origin/{branch}" if named else branch, {"new": True, "body": body})]
    remote = gh_flag(args, "--remote") or "origin"
    stack = json.loads(run(cwd, "gh", "stack", "view", "--json"))
    trunk = stack["trunk"]
    run(cwd, "git", "fetch", "--quiet", "--no-tags", remote, f"+refs/heads/{trunk}:refs/remotes/{remote}/{trunk}")
    found, parent = [], f"refs/remotes/{remote}/{trunk}"
    for branch in stack["branches"]:  # bottom first; submit pushes each local branch first
        if branch.get("isMerged") or branch.get("isQueued"):
            continue
        pr = branch.get("pr") or {}
        found.append((f"#{pr['number']}" if pr.get("number") else branch["name"], parent, branch["name"],
                      {"number": pr["number"]} if pr.get("number") else {"new": True, "body": None}))
        parent = branch["name"]
    return cwd, found


def timeline(pr, cwd):
    """The PR's review requests, reviews and comments, oldest first: [{event, login, body}]."""
    url = pr["url"].rstrip("/")
    owner, name = url.split("/")[-4:-2]
    host = urllib.parse.urlparse(url).hostname
    events = run(cwd, "gh", "api", *(["--hostname", host] if host and host != "github.com" else []), "--paginate",
                 f"repos/{owner}/{name}/issues/{pr['number']}/timeline", "--jq",
                 '.[] | select(.event == "review_requested" or .event == "reviewed" or .event == "commented") '
                 '| {event, login: (if .event == "review_requested" then .requested_reviewer.login '
                 'else (.user.login // .actor.login) end), body: (if .event == "commented" then .body else null end)} '
                 '| tojson')
    return [json.loads(event) for event in events.splitlines() if event.strip()]


def handoffs(events, author):
    """[(index, decisions)] for each comment the PR's author wrote that ends in a v2 handoff
    block, in the timeline's order: its own index orders it against each request and review."""
    found = []
    for index, event in enumerate(events):
        if event["event"] == "commented" and (event.get("login") or "").lower() == author.lower():
            for block in HANDOFF.findall(event.get("body") or "")[-1:]:
                try:
                    decisions = json.loads(block)["decisions"]
                    found.append((index, [{**decision, "id": decision["id"], "reviewers": list(decision["reviewers"])}
                                          for decision in decisions]))
                except (ValueError, KeyError, TypeError):
                    pass
    return found


def theirs(decisions, login):
    """What a handoff asks login: the THEIRS fields of each decision sent to them, sorted. Who
    else reviews a decision isn't theirs, as in handoff.py's theirs()."""
    return sorted(tuple(str(decision.get(field)) for field in THEIRS) for decision in decisions
                  if any(name.lower() == login.lower() for name in decision["reviewers"]))


def cutoff(posted, login):
    """The timeline index login's request must come after: the handoff before the last one that
    changed what login is asked, as its request is made just before that comment posts; -1
    when that one is the first. A handoff that changed only others' decisions moves nothing."""
    since, before = -1, []
    for at, (_, decisions) in enumerate(posted):
        asked = theirs(decisions, login)
        if asked != before:
            since = posted[at - 1][0] if at else -1
        before = asked
    return since


def asked_for(events, login, since):
    """Whether login's latest review request comes after index since, and a review of theirs
    after it: a request made for what the author's handoffs last asked them, which they answered."""
    requests = [index for index, event in enumerate(events) if event["event"] == "review_requested"
                and (event.get("login") or "").lower() == login.lower()]
    return bool(requests) and requests[-1] > since and any(
        event["event"] == "reviewed" and (event.get("login") or "").lower() == login.lower()
        for event in events[requests[-1] + 1:])


def ungated(label, pr, cwd):
    """Why a PR can't go ready yet in a checkout whose policy names a review App: its body needs
    the Gated line, `**Gated:** none` when the gates found nothing. When the line sends any
    decision to review, the author's last handoff must hold each such decision, with the
    logins the line names; and each reviewer it names needs a live request, or a request they
    answered with a review, made after the handoff before the last one that changed what
    they're asked. The timeline's order, not its times, says what came after what."""
    if not resolved.policy(cwd).review:
        return []
    try:
        line = gated_line.read(pr.get("body") or "")
    except ValueError as error:
        return [f"{label}'s Gated line can't be read ({error})"]
    if line is None:
        return [f"{label} {NO_LINE}"]
    asking = review_asks(line)
    if not asking:
        return []
    events = timeline(pr, cwd)
    posted = handoffs(events, (pr.get("author") or {}).get("login") or "")
    if not posted:
        return [f"{label}'s Gated line sends decisions to review, but the author's handoff, which names each reviewer, "
                "hasn't posted"]
    sent = {decision["id"]: decision["reviewers"] for decision in posted[-1][1]}
    if None in asking:
        # The colon form sends every decision the handoff holds, each to whom it names.
        if not sent:
            return [f"{label}'s last handoff sends no decision to review, though the Gated line does: run the handoff "
                    "again"]
        wanted, lines = dict(sent), {decision: asking[None] for decision in sent}
    else:
        wanted, lines = {decision: sent.get(decision) or [] for decision in asking}, asking
        lacking = [decision for decision, logins in wanted.items() if not logins]
        if lacking:
            return [f"{label}'s last handoff doesn't send {', '.join(lacking)} to anyone, though the Gated line sends "
                    f"{'them' if len(lacking) > 1 else 'it'} to review: run the handoff again"]
    named = lambda logins: sorted(login.lower() for login in logins)
    differing = [f"{decision} to {', '.join(logins)}, where the Gated line names {', '.join(lines[decision])}"
                 for decision, logins in wanted.items() if lines[decision] and named(logins) != named(lines[decision])]
    if differing:
        return [f"{label}'s last handoff sends {'; '.join(differing)}: run the handoff again"]
    once = {}
    for logins in wanted.values():
        for login in logins:
            once.setdefault(login.lower(), login)
    live = {(request.get("login") or "").lower() for request in pr.get("reviewRequests") or []}
    waiting = [login for login in once.values()
               if login.lower() not in live and not asked_for(events, login, cutoff(posted, login))]
    return [f"{label}'s handoff sends decisions to {', '.join(waiting)}, with no live review request, nor a review "
            "after a request made for it"] if waiting else []


def review_asks(line):
    """{decision: logins the line names} for each verdict on line that asks for review; None
    stands for every decision the handoff holds, as the colon form sends them all."""
    if line.everything is not None:
        return {None: gated_line.reviewers(line)} if gated_line.ASKS.match(line.everything) else {}
    return {decision: list(verdict.reviewers) for decision, verdict in line.verdicts.items()
            if gated_line.ASKS.match(verdict.text)}


def unready(label, pr, cwd):
    """Why a PR the command marks ready, or opens ready, can't be yet: ungated's reasons for an
    open PR, read first when only its number is known; and, in a checkout whose policy names a
    review App, a new PR whose known body lacks a Gated line that sends nothing to review: one
    that sends something needs the handoff, which can't post before the PR exists, so it opens
    as a draft instead."""
    if pr.get("new"):
        if not resolved.policy(cwd).review:
            return []
        try:
            line = gated_line.read(pr["body"]) if pr["body"] is not None else None
        except ValueError:
            line = None
        if line is not None and not review_asks(line):
            return []
        return [f"{label} would open ready for review in a checkout whose policy names a review App: open it as a "
                "draft, run the mark-ready step, then `gh pr ready`"]
    if "body" not in pr:
        if not resolved.policy(cwd).review:
            return []
        pr = json.loads(run(cwd, "gh", "pr", "view", str(pr["number"]), "--json", PR_FIELDS))
    return ungated(label, pr, cwd)


def mark_ready_step():
    """Where the mark-ready step that writes the Gated line is: request-human-review's
    SKILL.md beside the kit, or how to install it."""
    skill = os.path.normpath(os.path.join(str(resolved.kit()), "..", "request-human-review", "SKILL.md"))
    if os.path.isfile(skill):
        return (f"Read `{skill.replace(os.path.expanduser('~'), '~', 1)}` and follow its mark-ready step, which gets "
                "the author's verdicts onto the Gated line and, on their go, requests whom it names")
    return ("Install request-human-review with `npx skills add olivercederborg/addystack -g --skill "
            "request-human-review`, then read its SKILL.md and follow its mark-ready step, which gets the author's "
            "verdicts onto the Gated line and, on their go, requests whom it names")


missing, skips, held, step = [], [], [], None
signal.signal(signal.SIGALRM, out_of_time)
signal.alarm(SECONDS)
try:
    # Here, so a broken module blocks only readying, and denies.
    import gated_line, resolved, verdicts
    for kind, args, cwd, repo, *_ in readies:
        # The gate's gh calls see the GH_REPO this ready's gh would; -R in args still wins.
        os.environ.pop("GH_REPO", None)
        os.environ.update({"GH_REPO": repo} if repo else {})
        cwd, found = targets(kind, args, cwd)
        for label, base, head, pr in found:
            base, head = (run(cwd, "git", "rev-parse", "--verify", f"{ref}^{{commit}}") for ref in (base, head))
            review = verdicts.find_review(cwd, verdicts.diff(cwd, base, head))
            if not review:
                missing.append(f"{label} has no review-loop result for its diff at head {head[:12]} "
                               f"(base {base[:12]})")
            elif review.skipped:
                skips.append(f"{label} skipped review-loop: {review.skipped}")
            held += unready(label, pr, cwd)
    step = mark_ready_step() if held else None
except Exception as error:
    signal.alarm(0)
    deny(f"couldn't check the PRs this marks ready ({error})")
signal.alarm(0)
if missing:
    deny(*missing)
if held:
    deny(*held, then=step)
if skips:
    said = "Ready gate: " + "; ".join(skips)  # the user sees systemMessage; the agent, additionalContext
    print(json.dumps({"systemMessage": said, "hookSpecificOutput": {
        "hookEventName": "PreToolUse", "additionalContext": f"{said}. Name the skip in the PR's checks line."}}))
