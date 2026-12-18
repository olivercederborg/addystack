"""The merge a PreToolUse call asks for, read from either caller merge-gate.py gates: a Bash
command (`gh pr merge`, `gh stack merge`) or T3 Code's `pull_request_merge` tool. Each
becomes one Merge, and every check merge-gate.py runs reads only that, never the payload's
shape. A call the gate can't read raises Refused, which merge-gate.py turns into a denial."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Optional

from shell_dirs import HEREDOC, MERGE, NOT_A_MERGE, QUOTED, Walk, gh_options

# pr: one PR. stack: `gh stack merge`, read from the checkout's stack.
Kind = Literal["pr", "stack"]


@dataclass(frozen=True)
class Merge:
    """One merge the gate checks."""
    kind: Kind
    # What `gh pr view` takes, such as a number or a branch; None is the checkout's branch's PR.
    target: Optional[str]
    # [host/]owner/repo when the call names one, as `-R` or T3's `repository`.
    repo: Optional[str]
    # Where the merge runs: the checkout the gate reads verdicts and policy in.
    cwd: str
    # Whether the call can merge only what the checks below read, so a `gate` checkout with
    # no CI merges with no go (merge-gate.py BOUND).
    bound: bool
    # The head SHA the caller pinned, T3's `expectedHeadSha`; None from a shell.
    head: Optional[str]
    # The merge as a `gh` line, for deny reasons.
    line: str


class Refused(Exception):
    """A merge call the gate can't read, so it's denied with reason. locate adds the
    `stack.sh where` hint for target."""

    def __init__(self, reason: str, target: Optional[str] = None, locate: bool = False):
        super().__init__(reason)
        self.reason, self.target, self.locate = reason, target, locate


# The merge lines a `gate` checkout's no-go merge trusts, as `stack.sh where` prints them: the
# whole command is at most one cd, an optional `gh pr ready N`, and one merge of a PR by number,
# or of this checkout's stack, with no flag that can name another repo. Any other shell, such as
# a subshell or -R, could merge something the checks never saw, so it needs the go.
BOUND = re.compile(r"\s*(?:cd\s+[^\s;&|()<>`$'\"]+\s*&&\s*)?(?:gh\s+pr\s+ready\s+\d+\s*&&\s*)?"
                   r"gh\s+(?:pr\s+merge\s+\d+|stack\s+merge(?:\s+\d+)?)"
                   r"(?:\s+(?:--merge|--squash|--rebase|--delete-branch|--auto|--yes|-[msrd]))*\s*")
# gh merge flags that take a value, so the word after one isn't the PR.
VALUE_FLAGS = {"-R", "--repo", "-b", "--body", "-F", "--body-file", "-t", "--subject",
               "-A", "--author-email", "--match-head-commit", "--method"}
# T3's pull_request_merge input, by key, and the type each must have. A key outside it could
# change what T3 merges unseen, so it's refused.
T3_KEYS: Dict[str, type] = {"expectedHeadSha": str, "number": int, "repository": str, "stack": bool, "auto": bool,
                            "method": str, "environmentId": str}
T3_METHODS = {"merge", "squash", "rebase", "fast-forward"}
KIND_NAMES = {str: "a string", int: "an integer", bool: "true or false"}
# A full commit SHA: T3 expands a shorter one to whatever head then has that prefix.
SHA = re.compile(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}")
REPO = re.compile(r"(?:[\w.-]+/)?[\w.-]+/[\w.-]+")
# A PR's URL, which names its own repo whatever -R or gh's default says.
PR_URL = re.compile(r"https?://([^/\s]+)/([\w.-]+/[\w.-]+)/pull/(\d+)/?")


def from_command(command: str, cwd: str) -> Optional[Merge]:
    """The merge a Bash command runs, or None when it runs none; Refused for more than one,
    or for one whose checkout a `cd` leaves unknown."""
    # Heredoc bodies and quoted strings are data (PR bodies, grep patterns), not commands.
    code = QUOTED.sub("''", HEREDOC.sub("", command))
    # Redirections aren't arguments: `gh stack merge --yes 2>&1` merges the current stack.
    code = re.sub(r"\d*(?:>>?|<)(?:&\d+-?|\s*[^\s;&|]+)", " ", code)
    merges = [found for found in MERGE.finditer(code) if not NOT_A_MERGE & set(found.group(2).split())]
    if not merges:
        return None
    match = merges[0]
    kind, args = match.group(1), match.group(2).split()
    repo, target = _arguments(args)
    line = match.group(0).strip()
    url = PR_URL.fullmatch(target or "")
    if url:
        repo, target = f"{url.group(1)}/{url.group(2)}", url.group(3)
    # gh takes GH_REPO, set in the command or exported before the merge, over gh's default,
    # and the gate doesn't follow the shell's variables, so it can't tell which repo that is.
    if re.search(r"\bGH_REPO\b", code[:match.end()]) or re.search(r"\$\{GH_REPO:?=", command):
        raise Refused(f"this command sets GH_REPO before its merge, which the gate doesn't follow, so it can't tell "
                      f"which repo `{line}` merges in: name the repo with -R instead")
    # The checks read one merge, so a second would merge on the first one's go and verdict.
    if len(merges) > 1:
        raise Refused(f"this command runs {len(merges)} merges and the gate checks one: run each merge as its own "
                      "command")
    # Where the merge runs, read as ready-gate.py reads it (shell_dirs.Walk): a cd that may not
    # run before the merge, or whose directory the gate can't read, leaves the checkout unknown.
    # A command substitution, as in `d=$(ls -d …); cd $d`, runs in its own shell and moves nothing.
    walk = Walk(re.sub(r"\$\([^()`]*\)", "''", code[:match.start()]), cwd)
    for _ in walk:
        pass
    if "dir" in walk.unknown:
        raise Refused(f"this command {walk.unknown['dir']}, so the gate can't tell which checkout the merge runs "
                      f"in: run `cd <checkout> && {line}` on its own", target, locate=True)
    bound = bool(BOUND.fullmatch(command)) and not os.environ.get("GH_REPO")
    return Merge(kind=kind, target=target, repo=repo, cwd=walk.cwd, bound=bound, head=None, line=line)


def _arguments(args: List[str]) -> "tuple[Optional[str], Optional[str]]":
    """The repo the last `-R` names, in any form gh reads (`-R x`, `-Rx`, `--repo x`,
    `--repo=x`), and the first positional argument, the PR, from gh's merge args."""
    flags, positional = gh_options(args, VALUE_FLAGS)
    repo = next((value for name, value in reversed(flags) if name in ("-R", "--repo")), None)
    return repo or None, (positional[0] if positional else None)


def from_t3(tool_input: Any, cwd: str) -> Merge:
    """The merge T3's `pull_request_merge` asks for; Refused for an input the gate can't
    check here: another machine's `environmentId`, no `number` (T3 then merges the PR its
    thread links, which the gate can't read), no `repository` (T3 then merges in its
    project's repo, which the gate can't tie to the checkout), `stack: true` (T3 reads the
    lower layers' heads after the gate passes, so one pushed in between would merge
    unchecked), no full `expectedHeadSha`, or a key this module doesn't know. A merge T3 runs
    now merges only the head the SHA names, so the gate's checks hold for it once
    merge-gate.py finds that SHA is the head it checked. `auto: true` passes too, as `gh pr
    merge --auto` does, though GitHub may then merge a later push no check saw: a known limit
    the user chose on Dec 15, 2026, over denying auto-merge."""
    if not isinstance(tool_input, dict):
        raise Refused("pull_request_merge's input isn't an object the gate can read")
    unknown = sorted(key for key in tool_input if key not in T3_KEYS)
    if unknown:
        raise Refused(f"pull_request_merge has {', '.join(unknown)}, which the gate doesn't know, so it can't "
                      "tell what the merge reaches: merge with `gh pr merge` instead")
    for key, kind in T3_KEYS.items():
        value = tool_input.get(key)
        if value is not None and (not isinstance(value, kind) or (kind is int and isinstance(value, bool))):
            raise Refused(f"pull_request_merge's {key} isn't {KIND_NAMES[kind]}")
    if tool_input.get("environmentId"):
        raise Refused("pull_request_merge names environmentId, another machine, whose checkout and verdicts the gate "
                      "can't read from here: merge from a session on that machine, or leave environmentId out to "
                      "merge from this one")
    if tool_input.get("number") is None:
        raise Refused("pull_request_merge names no number, so T3 merges the PR its thread links, which the gate "
                      "can't read: pass the PR's number")
    if tool_input.get("stack"):
        raise Refused("pull_request_merge with stack: true pins only the top PR's head, and T3 reads the lower "
                      "layers' heads after the gate passes, so a layer pushed in between would merge unchecked: merge "
                      "each layer from the bottom with its own number and expectedHeadSha, or run `gh stack merge`")
    head = tool_input.get("expectedHeadSha")
    if not head or not SHA.fullmatch(head):
        raise Refused("pull_request_merge needs expectedHeadSha, the PR's full head SHA from pull_request_read, so "
                      "the gate checks the head T3 merges")
    repo = tool_input.get("repository")
    if repo is None:
        raise Refused("pull_request_merge names no repository, so T3 merges in its project's repo, which the gate "
                      "can't tie to this checkout: pass repository, this checkout's origin as owner/repo")
    if not REPO.fullmatch(repo):
        raise Refused(f"pull_request_merge's repository {repo!r} isn't [host/]owner/repo")
    method = tool_input.get("method")
    if method is not None and method not in T3_METHODS:
        raise Refused(f"pull_request_merge's method {method!r} isn't one of {', '.join(sorted(T3_METHODS))}")
    number = tool_input["number"]
    # Bound as BOUND binds a Bash line: a PR by number, in this checkout's repo, since
    # merge-gate.py denies a repository that isn't the checkout's origin.
    return Merge(kind="pr", target=str(number), repo=repo, cwd=cwd, bound=True, head=head.lower(),
                 line=f"pull_request_merge (number: {number}, repository: {repo})")


def pins(expected: str, head: str) -> bool:
    """Whether a pinned SHA is head, in full: T3 would expand a prefix to whatever head then
    has it."""
    return bool(SHA.fullmatch(expected)) and head.lower() == expected.lower()
