# Copy of skills/primitive/addystack/hooks/gated_line.py, written by scripts/sync-copies.py: edit the source, then run the script.
"""A PR's Gated line: the author's verdict on each decision request-human-review's gates
mark as needing a person, written under the PR body's Decisions table. The PR body is the
line's one owner; this module is its only grammar, so request-human-review's scripts and
ready-gate.py read it alike. Pure: no GitHub, no files.

Two forms. A body has exactly one Gated line, at the start of a line with no indent or list
marker, and no other `**Gated:**` or `**Gated.**` anywhere, a fenced code block or an HTML
comment included: an example beside the real line is refused, never guessed hidden or shown. The
rule can't tell a lone example that starts its own line inside a fence or a comment from the
real line, so it reads that one as the PR's; a body or template carries no example of the line.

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
LINE = re.compile(r'^\*\*Gated([:.])\*\*[ \t]*(.*?)[ \t\r]*$', re.M)
# Any mention of the line, wherever it sits: there must be exactly one, and it must be LINE.
MENTION = re.compile(r'\*\*Gated[:.]\*\*')
ONE_LINE = "keep one Gated line; don't put examples of it in the body"

# A segment: its IDs (`D1`, `D1, D2`, `D1–D3`), then its text.
SEGMENT = re.compile(r'\s*(D\d+(?:\s*[–-]\s*D\d+)?(?:\s*,\s*D\d+(?:\s*[–-]\s*D\d+)?)*)\s*:?\s*(.*)', re.S | re.I)
LOGIN = r'`?@[A-Za-z0-9-]+`?'
# A verdict that sends its decisions to review starts with these words; .match anchors both.
ASKS = re.compile(r'\s*review requested\b', re.I)
REQUESTED = re.compile(rf'\s*review requested from\s+({LOGIN}(?:\s*(?:,\s*(?:and\s+)?|and\s+){LOGIN})*)', re.I)
TABLE_ROW = re.compile(r'^\s*\|\s*D\d+\s*\|')
SEPARATOR = ' · '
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
    """The body's one Gated line, or None when it mentions none. ValueError naming a segment it
    can't read, when the body mentions the line more than once, in a fence or a comment too, or
    when its one mention doesn't start a line, as `- **Gated:** none` or an indented one."""
    body = body or ''
    mentions = len(MENTION.findall(body))
    if mentions > 1:
        raise ValueError(f'the body mentions the Gated line {mentions} times: {ONE_LINE}')
    lines = LINE.findall(body)
    if mentions and not lines:
        raise ValueError('the Gated line must start its own line, with no indent or list marker')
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
    """body with its Gated line replaced, or added under the Decisions table when it has none, or
    at its end when it has no table either. Callers read() the body first, so it holds at most
    one line."""
    rendered, body = render(line), body or ''
    found = list(LINE.finditer(body))
    if found:
        return body[:found[-1].start()] + rendered + body[found[-1].end():]
    lines = body.split('\n')
    # The Decisions table is the first run of table lines holding a D row: an example table further
    # down, such as one in a fence, never is.
    first = next((index for index, text in enumerate(lines) if TABLE_ROW.match(text)), None)
    if first is None:
        text = body.rstrip('\n')
        return (text + '\n\n' if text else '') + rendered + '\n'
    # The table runs on through its other rows, such as one naming the decisions past its cap.
    end = first + 1
    while end < len(lines) and lines[end].lstrip().startswith('|'):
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
