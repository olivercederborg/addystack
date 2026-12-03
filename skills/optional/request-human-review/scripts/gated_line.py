# Copy of skills/primitive/addystack/hooks/gated_line.py, written by scripts/sync-copies.py: edit the source, then run the script.
"""A PR's Gated line: the author's verdict on each decision request-human-review's gates
mark as needing a person, written under the PR body's Decisions table. The PR body is the
line's one owner; this module is its only grammar, so request-human-review's scripts,
ready-gate.py and merge-gate.py read it alike. Pure: no GitHub, no files.

Two forms, the last line in a body winning:

    **Gated:** skipped by author        one verdict for the whole PR; `none` when nothing is gated
    **Gated.** D1, D2 agreed with Casper in person · D3 within my expertise · D4 review requested from `@leo`

A per-decision segment is `D<n>(, D<n>)* <text>`. Any text settles its decisions: the
author's call is final, so nothing here judges what a verdict says. A login counts as a
reviewer only after `review requested from`, written `@leo` or `` `@leo` `` (backticks keep
saving the body from notifying them before the author's go).
"""
from __future__ import annotations

from typing import NamedTuple, Sequence


class Verdict(NamedTuple):
    """One decision's verdict: the author's words, and whom it sends the decision to."""
    text: str
    reviewers: tuple[str, ...]


class GatedLine(NamedTuple):
    """A parsed line: `everything` holds the colon form's text, such as `skipped by author` or
    `none`, with no per-decision verdicts; the period form has `everything` None."""
    everything: str | None
    verdicts: dict[str, Verdict]


def read(body: str) -> GatedLine | None:
    """The body's last Gated line, or None without one. ValueError naming a segment it can't read."""
    raise NotImplementedError("not implemented")


def fold(line: GatedLine | None, segments: Sequence[str]) -> GatedLine:
    """line with segments applied in order: a later segment wins per D-number, and a colon-form
    segment replaces the whole line."""
    raise NotImplementedError("not implemented")


def render(line: GatedLine) -> str:
    """The line as the body writes it, reviewers in backticks."""
    raise NotImplementedError("not implemented")


def put(body: str, line: GatedLine) -> str:
    """body with its Gated line replaced, or added under the Decisions table when it has none."""
    raise NotImplementedError("not implemented")


def reviewers(line: GatedLine | None) -> list[str]:
    """Each login a verdict sends a decision to, once, in order."""
    raise NotImplementedError("not implemented")
