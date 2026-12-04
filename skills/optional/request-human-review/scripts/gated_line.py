# Copy of skills/primitive/addystack/hooks/gated_line.py, written by scripts/sync-copies.py: edit the source, then run the script.
"""A PR's Gated line: the author's verdict on each decision request-human-review's gates
mark as needing a person, written under the PR body's Decisions table. The PR body is the
line's one owner; this module is its only grammar, so request-human-review's scripts and
ready-gate.py read it alike. Pure: no GitHub, no files.

Two forms, one line a body shows (a second one is refused, so a hidden example the scan
misses can't win silently):

    **Gated:** skipped by author        one verdict for the whole PR; `none` when nothing is gated
    **Gated.** D1, D2 agreed with Casper in person · D3 within my expertise · D4 review requested from `@leo`

A per-decision segment is `D<n>(, D<n>)* <text>`, where `D<n>–D<m>` (an en dash or a
hyphen) names a range. Any text settles its decisions: the author's call is final, so
nothing here judges what a verdict says. A verdict sends its decisions to review only when
its text starts with `review requested` (ASKS), any case, so `no review requested from
@leo` sends nobody. Its reviewers are the logins after a leading `review requested from`,
written `@leo` or `` `@leo` ``, several joined by `,` or `and` (backticks keep saving the
body from notifying them before the author's go); `review requested` alone names nobody.
The colon form's text sends every decision to the logins it names that way.
"""
from __future__ import annotations

import re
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


# A carriage return stays outside the match, so a body GitHub saved with CRLF keeps it.
LINE = re.compile(r'^[ \t]*\*\*Gated([:.])\*\*[ \t]*(.*?)[ \t\r]*$', re.M)
# A segment: its IDs (`D1`, `D1, D2`, `D1–D3`), then its text.
SEGMENT = re.compile(r'\s*(D\d+(?:\s*[–-]\s*D\d+)?(?:\s*,\s*D\d+(?:\s*[–-]\s*D\d+)?)*)\s*:?\s*(.*)', re.S | re.I)
LOGIN = r'`?@[A-Za-z0-9-]+`?'
# A verdict that sends its decisions to review starts with these words; .match anchors both.
ASKS = re.compile(r'\s*review requested\b', re.I)
REQUESTED = re.compile(rf'\s*review requested from\s+({LOGIN}(?:\s*(?:,\s*(?:and\s+)?|and\s+){LOGIN})*)', re.I)
TABLE_ROW = re.compile(r'^\s*\|\s*D\d+\s*\|')
SEPARATOR = ' · '
# The blocks GitHub doesn't render, by CommonMark's block rules: a fenced code block, opened by
# ``` or ~~~ and closed by a fence of the same character at least as long, and an HTML comment
# block, a line that starts `<!--` running to the line holding `-->`. Either runs to the body's
# end when it isn't closed. Only a block hides a line: an inline `<!--` never does.
FENCE = re.compile(r' {0,3}(([`~])\2{2,})')
COMMENT = re.compile(r' {0,3}<!--')


def _shown(body: str) -> str:
    """body with the blocks a reader doesn't see blanked to spaces, keeping its newlines and
    length, so a match in it has the same offsets in body: a Gated line inside a fence or a
    comment block, such as a template's example, is never the PR's."""
    shown, fence, comment = [], None, False
    for line in body.split('\n'):
        hidden = fence is not None or comment
        if fence is not None:
            close = FENCE.match(line)
            if close and close[2] == fence[0] and len(close[1]) >= len(fence) and not line[close.end():].strip():
                fence = None
        elif comment:
            comment = '-->' not in line
        elif opened := FENCE.match(line):
            fence, hidden = opened[1], True
        elif COMMENT.match(line):
            comment, hidden = '-->' not in line[line.index('<!--') + 4:], True
        shown.append(re.sub(r'[^\n]', ' ', line) if hidden else line)
    return '\n'.join(shown)


def _once(logins) -> list[str]:
    """Each login once, ignoring case, in its first spelling."""
    seen = {}
    for login in logins:
        seen.setdefault(login.lower(), login)
    return list(seen.values())


def _logins(text: str) -> tuple[str, ...]:
    """The logins text sends its decisions to: those after the `review requested from` it
    starts with, so `no review requested from @leo` sends nobody."""
    found = REQUESTED.match(text)
    return tuple(_once(re.findall(r'@([A-Za-z0-9-]+)', found[1]))) if found else ()


def _ids(text: str) -> list[str]:
    """`D1, D3–D5` as ['D1', 'D3', 'D4', 'D5']; ValueError for a range that runs backwards."""
    ids = []
    for part in re.split(r'\s*,\s*', text.strip()):
        numbers = [int(number) for number in re.findall(r'\d+', part)]
        if numbers[-1] < numbers[0]:
            raise ValueError(f'the Gated line names the range {part} backwards')
        ids += [f'D{number}' for number in range(numbers[0], numbers[-1] + 1)]
    return ids


def _segments(text: str) -> dict[str, Verdict]:
    """The period form's text as {D<n>: Verdict}, a later segment winning per D-number."""
    verdicts = {}
    for segment in text.split(SEPARATOR.strip()):
        if not segment.strip():
            continue
        found = SEGMENT.fullmatch(segment)
        if not found or not found[2].strip():
            raise ValueError(f"the Gated line's segment {segment.strip()!r} isn't `D<n>(, D<n>)* <verdict>`")
        words = found[2].strip()
        for decision in _ids(found[1]):
            verdicts.pop(decision, None)
            verdicts[decision] = Verdict(words, _logins(words))
    return verdicts


def _parse(form: str, text: str) -> GatedLine:
    if not text.strip():
        raise ValueError(f'the Gated line `**Gated{form}**` has no verdict')
    return GatedLine(text.strip(), {}) if form == ':' else GatedLine(None, _segments(text))


def read(body: str) -> GatedLine | None:
    """The body's Gated line a reader sees, or None without one. ValueError naming a segment it
    can't read, or when the body shows more than one line: an example _shown() doesn't recognize
    as hidden, such as one in an indented code block, then denies with a reason instead of
    winning."""
    lines = LINE.findall(_shown(body or ''))
    if len(lines) > 1:
        raise ValueError(f'the body shows {len(lines)} Gated lines; keep one, and put an example of it '
                         'in a fenced code block or an HTML comment')
    return _parse(*lines[0]) if lines else None


def fold(line: GatedLine | None, segments: Sequence[str]) -> GatedLine:
    """line with segments applied in order: a later segment wins per D-number, and a colon-form
    segment replaces the whole line. A segment starting `D<n>` is per decision, and may hold
    several joined by ` · `; one written as a whole line, `**Gated:** …` or `**Gated.** …`, is
    read as that line; any other text is the colon form's. A per-decision segment on a
    colon-form line starts the period form afresh, so the whole-PR verdict no longer covers
    the rest. ValueError for an empty segment, or for nothing to write."""
    for segment in segments:
        if not segment.strip():
            raise ValueError('a Gated segment is empty')
        whole = LINE.fullmatch(segment.strip())
        if whole:
            given = _parse(*whole.groups())
        elif re.match(r'\s*D\d', segment, re.I):
            given = GatedLine(None, _segments(segment))
        else:
            given = GatedLine(segment.strip(), {})
        if given.everything is not None or line is None or line.everything is not None:
            line = given
        else:
            kept = {decision: verdict for decision, verdict in line.verdicts.items() if decision not in given.verdicts}
            line = GatedLine(None, {**kept, **given.verdicts})
    if line is None:
        raise ValueError('no Gated verdict to write')
    return line


def _number(decision: str) -> int:
    return int(decision[1:])


def _ticked(text: str) -> str:
    """text with each login its leading `review requested from` names in backticks."""
    found = REQUESTED.match(text)
    if not found:
        return text
    return text[:found.start(1)] + re.sub(r'`?@([A-Za-z0-9-]+)`?', r'`@\1`', found[1]) + text[found.end(1):]


def render(line: GatedLine) -> str:
    """The line as the body writes it, reviewers in backticks: decisions with one verdict share
    a segment, in D-number order."""
    if line.everything is not None:
        return f'**Gated:** {_ticked(line.everything)}'
    groups = {}
    for decision in sorted(line.verdicts, key=_number):
        groups.setdefault(line.verdicts[decision], []).append(decision)
    return '**Gated.** ' + SEPARATOR.join(f'{", ".join(decisions)} {_ticked(verdict.text)}'
                                          for verdict, decisions in groups.items())


def put(body: str, line: GatedLine) -> str:
    """body with its shown Gated line replaced, or added under the shown Decisions table when it
    has none, or at its end when it has no table either. A hidden line stays as it is."""
    rendered, body = render(line), body or ''
    shown = _shown(body)
    found = list(LINE.finditer(shown))
    if found:
        return body[:found[-1].start()] + rendered + body[found[-1].end():]
    lines, seen = body.split('\n'), shown.split('\n')
    rows = [index for index, text in enumerate(seen) if TABLE_ROW.match(text)]
    if not rows:
        text = body.rstrip('\n')
        return (text + '\n\n' if text else '') + rendered + '\n'
    end = rows[-1] + 1
    # The table can run on past its last D row, such as a row naming the decisions past its cap.
    while end < len(seen) and seen[end].lstrip().startswith('|'):
        end += 1
    after = [''] if end < len(lines) and lines[end].strip() else []
    return '\n'.join(lines[:end] + ['', rendered] + after + lines[end:])


def reviewers(line: GatedLine | None) -> list[str]:
    """Each login a verdict sends a decision to, once, in order."""
    if line is None:
        return []
    if line.everything is not None:
        return list(_logins(line.everything))
    return _once(login for decision in sorted(line.verdicts, key=_number)
                 for login in line.verdicts[decision].reviewers)
