"""The merge a PreToolUse call asks for, read from either caller merge-gate.py gates: a Bash
command (`gh pr merge`, `gh stack merge`) or T3 Code's `pull_request_merge` tool. Each
becomes one Merge, and every check merge-gate.py runs reads only that, never the payload's
shape. A call the gate can't read raises Refused, which merge-gate.py turns into a denial."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Optional

# pr: one PR. stack: `gh stack merge`, read from the checkout's stack. layers: T3's
# `stack: true`, the PR and each open layer below it in GitHub's stack.
Kind = Literal["pr", "stack", "layers"]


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


def from_command(command: str, cwd: str) -> Optional[Merge]:
    """The merge a Bash command runs, or None when it runs none; Refused for more than one,
    or for one whose checkout a `cd` leaves unknown."""
    raise NotImplementedError


def from_t3(tool_input: Any, cwd: str) -> Merge:
    """The merge T3's `pull_request_merge` asks for; Refused for an input the gate can't
    check here, such as another machine's `environmentId`, no `expectedHeadSha`, or a key
    this module doesn't know."""
    raise NotImplementedError


def pins(expected: str, head: str) -> bool:
    """Whether a pinned SHA names head: equal, or a prefix of 7 or more hex digits."""
    raise NotImplementedError
