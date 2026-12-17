#!/usr/bin/env python3
"""PreToolUse on `Bash`, `Edit`, `Write`, `NotebookEdit`, and T3's `pull_request_create` and
`pull_request_update`: denies a coordinator thread the
worker's work in a checkout, since its skill says "Every build, test, verification, probe,
commit, and PR edit goes to a worker or a subthread" (coordinator/SKILL.md, before step 1).
A coordinator thread is one a project.md's `Coordinator:` line links to
(project_md.coordinated), read from T3CODE_THREAD_ID, as worker-worktree-gate.py reads it.
On Dec 16 and 17, 2026 a coordinator thread answering review findings made 8 commits, 2
restacks, and 6 pushes of its own changes in workers' checkouts, and edited their test
files 4 times; the prose rule didn't stop it, and it did it again after the user
corrected it.

It denies an `Edit`, `Write`, or `NotebookEdit` of a file inside a git work tree, and a
command that moves a branch (shell_dirs.BRANCH_MOVES, as ready-gate.py and push-gate.py read
it: `git commit`, `push`, `pull`, `rebase`, `reset`, `merge`, `cherry-pick`, `am`, `revert`,
`checkout`, `switch`, `update-ref`, or `branch` with a force, delete, move, or copy flag,
`gh stack push`, `submit`, `rebase`, `sync`, `add`, `modify`, or a stack switch, and `gh pr
update-branch`) or switches one (shell_dirs.SWITCHES, as push-gate.py reads it, such as
`gh pr checkout` or `gh stack init`), `gh pr create`, and `gh pr edit` with a body, title, or attachment, and their T3
tools: `pull_request_create`, which pushes the branch before it opens the PR, and
`pull_request_update` with a body or title. Commands are read
outside quotes and heredocs (shell_dirs.code_of), piece by piece (shell_dirs.Walk).

What stays the coordinator's passes: reads (`git log`, `git diff`, `git fetch`, `gh pr
view`), its project folder (ADDYSTACK_ORCHESTRATE, else ~/.local/state/orchestrate) even
inside a git work tree, files outside any work tree, `gh pr comment`, `gh pr ready` and the
merges (`gh pr merge`, `gh stack merge`), which step 6 has it run and merge-gate.py and
ready-gate.py govern. So does a push the user's latest prompt in this thread asks for,
typed or as the option its key picks (push_go.literal_go or plain_go), since
references/push.md has the coordinator run a push a worker stopped at, on that go:
push-gate.py, which a relayed go can't pass, then checks it names each dismissal.

It installs only when `hooks.enable` names it (its `trial` tag). Claude Code only: Codex
gives a hook no T3CODE_THREAD_ID (t3_child.in_t3). Known limits: a file a command writes
itself, such as `sed -i` or a script, a PR write through `gh api`, and a git write through an
alias, a script, `bash -c '…'`, or a valued global option other than `-C` and `-c` given
apart from its value (`git --git-dir X commit`), which shell_dirs.BRANCH_MOVES doesn't read. Any error, and every thread no project.md names, passes."""
import json, os, pathlib, re, subprocess, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import project_md, t3_child  # noqa: E402
from shell_dirs import ASSIGNMENT, BRANCH_MOVES, SWITCHES, Walk, code_of, gh_options  # noqa: E402

EDITS = ("Edit", "Write", "NotebookEdit")
T3_PR_CREATE, T3_PR_UPDATE = "mcp__t3-code__pull_request_create", "mcp__t3-code__pull_request_update"
RUNS = {"env", "nohup", "exec"}  # words that run the command after them, as push-gate.py reads them
ENV_VALUED = {"-u", "--unset", "-C", "--chdir"}  # env's options that take the next word
PUSHES = re.compile(r"\bgit\b.*\bpush$|\bgh\s+stack\s+(?:push|submit|sync)$")
MERGES = re.compile(r"\bgh\s+stack\s+merge$")
# A command that only prints its help, and a push that only prints; `git commit -n` commits.
HELP, DRY_RUN = {"-h", "--help"}, {"-n", "--dry-run"}
PR_TEXT = {"-b", "--body", "-F", "--body-file", "-t", "--title", "--attach"}  # an attachment joins the body
NO_GO = "the user's latest prompt in this thread asks for the push"


def work_tree(path):
    """The top of the git work tree that holds path, or None: a folder not made yet counts by
    the nearest one that is."""
    folder = os.path.abspath(path)
    while not os.path.isdir(folder):
        parent = os.path.dirname(folder)
        if parent == folder:
            return None
        folder = parent
    clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}  # a caller's GIT_DIR would answer instead
    found = subprocess.run(["git", "-C", folder, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                           timeout=5, env=clean)
    return (found.stdout.strip() or None) if found.returncode == 0 else None


def edit_reason(tool, tool_input, cwd):
    path = tool_input.get("notebook_path" if tool == "NotebookEdit" else "file_path")
    if not isinstance(path, str) or not path:
        return None
    path = os.path.realpath(os.path.join(cwd, os.path.expanduser(path)))
    state = os.path.realpath(os.path.expanduser(os.environ.get("ADDYSTACK_ORCHESTRATE", "~/.local/state/orchestrate")))
    if path == state or path.startswith(state + os.sep):
        return None
    top = work_tree(path)
    return f"`{tool}` on a file in the git checkout {top}" if top else None


def named(move):
    """A move's command as a denial names it: `git -c x commit` as `git commit`, `git branch -f
    x` as `git branch`, and a gh command as it is."""
    if move[0] != "git":
        return " ".join(move)
    at = 1
    while at < len(move) and move[at].startswith("-"):
        at += 2 if move[at] in ("-C", "-c") else 1
    return f"git {move[at]}" if at < len(move) else "git"


def writes(command, cwd):
    """(the git and PR writes the command runs other than pushes, its pushes), each as
    `<command>` text: pushes apart, since the user's go passes them."""
    walk, found, pushes = Walk(code_of(command), cwd), [], []
    for at, words, lead in walk:
        words = words[lead:]
        while words and (words[0] in RUNS or ASSIGNMENT.match(words[0])):
            first, words = words[0], words[1:]
            while first == "env" and words and words[0].startswith("-"):
                words = words[2:] if words[0] in ENV_VALUED else words[1:]
        if any(word in HELP and not words[i - 1].startswith("-") for i, word in enumerate(words) if i):
            continue  # a help flag, not an option's value as in `git commit -m --help`
        move = BRANCH_MOVES.search(walk.pieces[at]) or SWITCHES.search(walk.pieces[at])
        move = move and move.group(0).split()
        push = bool(move and PUSHES.search(" ".join(move)))
        if move and not MERGES.search(" ".join(move)) and not (DRY_RUN if push else set()) & set(words):
            (pushes if push else found).append(f"`{named(move)}`")
        # gh's flags read as ready-gate.py reads them, so `gh -R o/r pr edit` and `gh pr -R o/r
        # edit` are `gh pr edit`.
        pairs, verb = gh_options(words[1:]) if words[:1] == ["gh"] else ([], [])
        if verb[:1] == ["pr"] and verb[1:2] in (["create"], ["new"], ["checkout"], ["co"], ["update-branch"]):
            found.append(f"`gh pr {verb[1]}`")
        elif verb[:2] == ["pr", "edit"] and PR_TEXT & {name for name, _ in pairs}:
            found.append("`gh pr edit` with a body, title, or attachment")
    return found, pushes


def user_asked_to_push(payload):
    """Whether the user's latest prompt in this thread is a push request, typed or the option
    line its key picks (user_turn.picked_text), as push-gate.py reads one."""
    try:
        import push_go, user_turn
        found = user_turn.exchanges(payload)
        if not found:
            return False
        is_go = lambda text: bool(text and (push_go.literal_go(text) or push_go.plain_go(text)))
        return is_go(found[-1].prompt) or is_go(user_turn.picked_text(found)[0])
    except Exception:  # noqa: BLE001 — no readable go is no go
        return False


def reason(payload, thread):
    """Why the call is denied, or None when it passes."""
    tool, tool_input = payload.get("tool_name"), payload.get("tool_input")
    if not thread or not isinstance(tool_input, dict) or not any(project_md.coordinated(thread)):
        return None
    cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else os.getcwd()
    if tool in EDITS:
        what = edit_reason(tool, tool_input, cwd)
    elif tool == "Bash" and isinstance(tool_input.get("command"), str):
        found, pushes = writes(tool_input["command"], cwd)
        if pushes and not found and user_asked_to_push(payload):
            return None
        what = " and ".join(dict.fromkeys(found + pushes)) or None
        if what and pushes and not found:
            what += f", which passes here only when {NO_GO}, as references/push.md runs it"
    elif tool == T3_PR_CREATE:
        what = "T3's `pull_request_create`, which pushes the branch and opens its PR"
    elif tool == T3_PR_UPDATE and ({"body", "title"} & set(tool_input)):
        what = "T3's `pull_request_update` with a body or title"
    else:
        return None
    if not what:
        return None
    return (f"Coordinator hands-off gate: this coordinator thread runs {what}. That's the worker's work: the coordinator "
            "skill says \"Every build, test, verification, probe, commit, and PR edit goes to a worker or a subthread\" "
            "(coordinator/SKILL.md, before step 1). Send it to the PR's owner thread with `t3_thread_send`; for a PR "
            "watch wake, send its text with \"Run the babysit skill on this wake.\" (step 4). When that thread is gone, "
            'start a fresh owner with `delegate_task` with `isolation: "worktree"`. Reads, `project.py` and the '
            "project folder, files outside a git checkout, `gh pr comment`, `gh pr ready`, and merges pass.")


def main():
    if not t3_child.in_t3():
        return
    payload = json.load(sys.stdin)
    if not isinstance(payload, dict):
        return
    why = reason(payload, os.environ.get("T3CODE_THREAD_ID", ""))
    if why:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": why,
        }}))


try:
    main()
except Exception:  # noqa: BLE001 — a crash would show a hook error on every call; leave the call alone
    pass
