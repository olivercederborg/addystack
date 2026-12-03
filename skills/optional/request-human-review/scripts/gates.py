#!/usr/bin/env python3
"""request-human-review's gate verdict: which of a PR's decisions need a human, and whether
the PR's author gave each one a verdict on the Gated line (gated_line.py's grammar).

GATES.json, written by the agent from the whole PR (base...head), never a re-review's delta:

    {"pr": 412, "base": "<sha>", "head": "<sha>",
     "decisions": [{"id": "D2" | null, "decision": "one line", "code": "path:line",
                    "gate": "one-way-door" | "pattern" | "interface" | "product" | "feature-flag" | null,
                    "why": "what makes it a gate, the precedent it follows as path:line, or part of <D<n>>",
                    "ask": "the question the human answers; a gated decision only"}],
     "sensitive": [{"area": "money-movement" | "auth" | "tenancy" | "concurrency" | "dependencies",
                    "code": "path:line", "keeps_behavior": true | false}],
     "split": "one or two lines naming a direction to split the PR in" | null}

Every row of the PR's Decisions table has an entry under its `D<n>` id, and a decision found
in the diff that the table lacks gets the next free `D<n>` and a row of its own, so every
gated decision has one; check names a gated entry with `"id": null`, or whose `D<n>` has no
row, whatever the Gated line says. A decision whose gate
is null follows an established pattern, or is folded into a gated one (`why: part of
<D<n>>`), so it needs no human of its own, unless the repository's own one-way doors name its
kind, or it is money movement or a feature-flag change, which never fold. A sensitive area gets a deeper review, and money movement also needs
a one-way-door decision at its code, in every repository, when the change there alters what that
code does: `keeps_behavior` (default false) marks a move or refactor that doesn't, and a
one-way-door decision at code whose entries all keep their behavior fails check. `split`
(absent is null) is the review's suggestion to split the PR, by topic or area: check fails
when more than SPLIT_OVER decisions are gated and it is empty. Each gated decision needs the
author's verdict on the Gated line, whatever it says.

    gates.py check N GATES.json   exit 1 naming each problem, read against the PR's body and head;
                                  once it passes, the review areas when 3 or more change, as a hint
    gates.py settle N [--log LOG] SEGMENT...
                                  write the author's verdicts into the PR's Gated line: LOG's
                                  `gated` rows, then the body's own line, then each SEGMENT, such as
                                  'D4 review requested from `@leo`' or 'skipped by author'; prints the line.
                                  LOG's every `gated` row is folded, so pass only a log that holds
                                  this PR's rows alone; a run's log shared by a stack holds others'
    gates.py line N               the PR's Gated line as JSON; exit 1 without one
    gates.py own-diff BASE HEAD   the PR's own-diff fingerprint, run in the repository's checkout
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Sequence

import gated_line
import reviewers
import verdicts

GATES = {'one-way-door': 'one-way door', 'pattern': 'new or changed pattern',
         'interface': 'architectural or interface decision', 'product': 'important product decision',
         'feature-flag': 'feature flag change'}
AREAS = ('money-movement', 'auth', 'tenancy', 'concurrency', 'dependencies')
SHA = re.compile(r'[0-9a-f]{40}')
TABLE_ROW = re.compile(r'^\s*\|\s*(D\d+)\s*\|', re.M)
# The one sensitive area a script can see in a diff: a changed lockfile is a dependency change.
LOCKFILES = frozenset(pattern.removeprefix('*/') for pattern in dict(verdicts.LEFT_OUT)['lockfile'])


def load(path) -> dict:
    """GATES.json, refused with every shape problem named."""
    verdict = json.loads(Path(path).read_text())
    problems = [f'{field} is not a list; use [] for none' for field in ('decisions', 'sensitive')
                if type(verdict.get(field)) is not list]
    if type(verdict.get('pr')) is not int:
        problems.append('pr is not a PR number')
    for field in ('base', 'head'):
        if not SHA.fullmatch(str(verdict.get(field))):
            problems.append(f'{field} is not a full commit SHA')
    listed = lambda field: verdict[field] if type(verdict.get(field)) is list else []
    for index, decision in enumerate(listed('decisions')):
        name = decision.get('id') or f'decision {index + 1}'
        if decision.get('gate') not in (*GATES, None):
            problems.append(f'{name}: gate {decision.get("gate")!r} is not one of {", ".join(GATES)}, or null')
        for field in ('decision', 'code', 'why') + (('ask',) if decision.get('gate') else ()):
            if not str(decision.get(field) or '').strip():
                problems.append(f'{name}: {field} is empty')
    for entry in listed('sensitive'):
        if entry.get('area') not in AREAS or not str(entry.get('code') or '').strip():
            problems.append(f'sensitive entry {entry} needs an area from {", ".join(AREAS)} and its code')
        if type(entry.get('keeps_behavior', False)) is not bool:
            problems.append(f'sensitive entry {entry}: keeps_behavior is true or false')
    split = verdict.get('split')
    if split is not None and (type(split) is not str or len(split.strip().splitlines()) > 2):
        problems.append('split is one or two lines of text, or null')
    if problems:
        raise ValueError('GATES.json: ' + '; '.join(problems))
    return verdict


def check(verdict: dict, pr_body: str, head: str, number: int | None = None) -> list:
    """Problems with a loaded verdict against the PR now: another PR's verdict, a moved head, a
    Decisions-table row with no entry of its own, or a gated entry whose `D<n>` has no row, which
    the Gated line's verdict on it would name."""
    problems = [] if number is None or verdict['pr'] == number else [f'the verdict is for #{verdict["pr"]}, not #{number}']
    problems += [] if verdict['head'] == head else [f'the verdict judged {verdict["head"]}, but the head is {head}']
    covered = {decision['id'] for decision in verdict['decisions']}
    rows = list(dict.fromkeys(TABLE_ROW.findall(pr_body)))
    problems += [f'{row} from the Decisions table has no entry' for row in rows if row not in covered]
    problems += [f'{decision["id"]} needs a person but has no row in the Decisions table: add its row'
                 for decision in gated(verdict) if decision['id'] and decision['id'] not in rows]
    return problems


def doors(verdict: dict) -> list:
    """Problems with a verdict's money movement: a money-movement area whose change alters what
    that code does is a one-way door in every repository, even when it follows a pattern, so it
    needs a one-way-door decision at its code. A move or refactor that keeps its behavior gets the
    deeper review only. Which code moves money is the agent's tag, never a list of words. A
    decision there folded into another row (`why: part of <D<n>>`) is refused, even when the row it
    joins is a one-way door at the same code."""
    covered = {decision['code'] for decision in verdict['decisions'] if decision['gate'] == 'one-way-door'}
    changed = [entry['code'] for entry in verdict['sensitive']
               if entry['area'] == 'money-movement' and not entry.get('keeps_behavior')]
    folded = [decision for decision in verdict['decisions']
              if not decision['gate'] and str(decision.get('why') or '').startswith('part of ')
              and decision['code'] in changed]
    return [f'money-movement at {code} is a one-way door: it needs a one-way-door decision at that code, '
            'never folded into another; if the change there only moves the code and keeps what it does, with no '
            'job the old code queued left to run again or both dedupe on the same key, set keeps_behavior to true '
            'instead' for code in dict.fromkeys(changed) if code not in covered] + \
        [f'{decision["id"] or decision["decision"]} is folded into another row at money-movement {decision["code"]}: '
         'a money one-way door is never folded, so give it its own one-way-door entry' for decision in folded]


def _kept_doors(verdict: dict) -> list:
    """Problems with a one-way door at code whose sensitive entries all say the change there keeps
    its behavior: a move or refactor that keeps what the code does can't be one."""
    changed = {entry['code'] for entry in verdict['sensitive'] if not entry.get('keeps_behavior')}
    kept = {entry['code'] for entry in verdict['sensitive'] if entry.get('keeps_behavior')} - changed
    return [f'{decision["id"] or decision["decision"]} is a one-way door at {decision["code"]}, but the change there '
            'keeps its behavior: if it alters what that code does, set keeps_behavior to false; else drop the gate'
            for decision in verdict['decisions'] if decision['gate'] == 'one-way-door' and decision['code'] in kept]


def current(verdict: dict, pr_body: str, base: str, head: str, number: int | None = None) -> list:
    """Every problem with acting on a loaded verdict now: check's, then, once those pass, a PR
    whose diff against its current base isn't the one judged from the verdict's base, as after
    a move to another base, then money movement with no one-way door, a one-way door on code that
    keeps its behavior, a lockfile the verdict lists no dependencies for, too many gated
    decisions with no split named, and each gated decision the body's Gated line doesn't
    settle. Each caller that acts on a verdict asks this, so they stay in step."""
    problems = check(verdict, pr_body, head, number)
    if not problems and not same_diff(verdict['base'], base, head):
        problems.append(f"the PR's diff against its base is not the one the gates judged from {verdict['base']}; "
                        'review it again')
    if problems:
        return problems
    try:
        missing = unsettled(verdict, gated_line.read(pr_body))
    except ValueError as error:
        missing = [str(error)]
    return doors(verdict) + _kept_doors(verdict) + dependencies(verdict, base, head) + crowded(verdict) + missing


def dependencies(verdict: dict, base: str, head: str, cwd: str = '.') -> list:
    """Problems with a verdict whose PR changes a lockfile but lists no dependencies area: an
    empty sensitive list there would let a missing second opinion approve a dependency change."""
    if any(entry['area'] == 'dependencies' for entry in verdict['sensitive']):
        return []
    return [f'{path} changes dependencies: sensitive needs a dependencies entry' for path in lockfiles(base, head, cwd)]


def lockfiles(base: str, head: str, cwd: str = '.') -> list:
    """The lockfiles the PR's own diff, from the merge base of base and head, changes."""
    return [path for path in _changed(base, head, cwd) if path.rsplit('/', 1)[-1] in LOCKFILES]


def _git(cwd: str, *arguments, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(['git', '-C', cwd, *arguments], capture_output=True, text=True, check=check, timeout=120)


def _changed(base: str, head: str, cwd: str) -> dict:
    """{path: whether it's a submodule} for the PR's own diff, from the merge base of base and head."""
    fork = _git(cwd, 'merge-base', base, head).stdout.strip()
    # A submodule set to ignore changes would otherwise drop out of the diff, as in own_diff.
    fields = _git(cwd, 'diff', '--raw', '--no-renames', '--ignore-submodules=none', '-z', fork, head).stdout.split('\0')
    # -z --raw gives ':<old mode> <new mode> <old id> <new id> <status>', then the path; 160000 is a submodule.
    return {path: '160000' in meta.lstrip(':').split()[:2] for meta, path in zip(fields[::2], fields[1::2]) if path}

def same_diff(judged_base: str, base: str, head: str, cwd: str = '.') -> bool:
    """Whether head's own diff against base is the one judged against judged_base: a PR moved to
    another base can change its diff with the same head, while a base that only moved on leaves
    it. Fetches the commits it compares when it can; one still missing fails in the diff."""
    subprocess.run(['git', '-C', cwd, 'fetch', '--quiet', 'origin', judged_base, base, head],
                   capture_output=True, timeout=600)
    return own_diff(judged_base, head, cwd) == own_diff(base, head, cwd)


def own_diff(base: str, head: str, cwd: str = '.') -> str:
    """A fingerprint of the PR's own diff, from the merge base of base and head to head: equal
    fingerprints mean byte-identical diffs, file modes and binary files included. It hashes git's
    raw tree diff, where each changed path carries both modes and both blob ids, and a blob id is
    the hash of the file's bytes, so no file needs reading."""
    def git(*arguments):
        # Bytes: text mode would turn a path's carriage return into a newline before hashing.
        return subprocess.run(['git', '-C', cwd, *arguments], capture_output=True, check=True, timeout=120).stdout
    fork = git('merge-base', base, head).decode().strip()
    # A submodule set to ignore changes would otherwise drop out of the diff.
    raw = git('diff-tree', '-r', '--no-renames', '--no-abbrev', '--full-index', '--ignore-submodules=none', '-z', fork, head)
    return hashlib.sha256(raw).hexdigest()


def gated(verdict: dict) -> list:
    """The decisions that need a human."""
    return [decision for decision in verdict['decisions'] if decision['gate']]


def unsettled(verdict: dict, line: gated_line.GatedLine | None) -> list[str]:
    """One problem per gated decision the PR's Gated line gives no verdict, per gated decision
    with no `D<n>` (give it a Decisions row), and for `none` while something is gated. Never
    what a verdict says: any author verdict settles its decision, `skipped by author` all."""
    needing = gated(verdict)
    # Whatever the line's form: a decision the Gated line can't name can't be settled.
    problems = [f'"{decision["decision"]}" at {decision["code"]} ({GATES[decision["gate"]]}) needs a person but has '
                'no Decisions row: give it the next free D<n> and a row, then ask the author for its verdict'
                for decision in needing if not decision['id']]
    named = [decision for decision in needing if decision['id']]
    if line is not None and line.everything is not None:
        if line.everything.strip().lower() != 'none' or not needing:
            return problems
        return problems + [f"the Gated line says none, but {len(needing)} decision{'s' * (len(needing) != 1)} need "
                           'a person: ' + ', '.join(decision['id'] or decision['decision'] for decision in needing)]
    given = line.verdicts if line is not None else {}
    return problems + [f'{decision["id"]} ({GATES[decision["gate"]]}) has no verdict on the Gated line: ask the author'
                       for decision in named if decision['id'] not in given]


def settle(number: int, segments: Sequence[str], log: Path | None = None) -> str:
    """Writes the author's verdicts into PR number's body, its Gated line's only writer: the
    log's `gated` rows, then the body's own line, then segments, folded in that order so the
    body wins over the log. Returns the line as written. Every `gated` row in log is folded,
    whatever PR it's about, so pass only a log that holds this PR's rows alone: a run's log,
    shared by every PR in its stack, would write other PRs' verdicts here."""
    body = json.loads(_gh('pr', 'view', str(number), '--json', 'body'))['body'] or ''
    own = gated_line.read(body)
    line = gated_line.fold(None, [*_logged(log), *([gated_line.render(own)] if own else []), *segments])
    written = gated_line.put(body, line)
    if written != body:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'body.md'
            path.write_text(written)
            _gh('pr', 'edit', str(number), '--body-file', str(path))
    return gated_line.render(line)


def _logged(log: Path | None) -> list[str]:
    """The decision cell of each row of a show-me-your-work log whose phase is `gated`, in order."""
    if log is None:
        return []
    rows = [row.split('\t') for row in Path(log).read_text().splitlines()[1:]]
    return [row[2] for row in rows if len(row) > 2 and row[1] == 'gated' and row[2].strip()]


def _gh(*arguments) -> str:
    return subprocess.run(['gh', *arguments], capture_output=True, text=True, check=True, timeout=60).stdout


# More gated decisions than this, and the review suggests a split.
SPLIT_OVER = 5


def crowded(verdict: dict) -> list:
    """Problems with a verdict that gates more than SPLIT_OVER decisions and names no direction
    in its `split`, the one or two lines the review suggests splitting the PR along."""
    count = len(gated(verdict))
    if count <= SPLIT_OVER or str(verdict.get('split') or '').strip():
        return []
    return [f'{count} decisions need a person: name a direction to split the PR in split']


def areas(base: str, head: str, cwd: str = '.') -> dict:
    """{review area: changed files} for the PR's own diff, from REVIEWERS at base; {} without it.
    A hint for the split rule's 3+ areas, never a problem: paths can't tell a behavior change
    from a rename, a test or a doc."""
    found = _git(cwd, 'show', f'{base}:{reviewers.PATH}', check=False)
    if found.returncode:
        return {}
    rules, changed = reviewers.parse(found.stdout), {}
    for path, submodule in _changed(base, head, cwd).items():
        # A submodule is a folder too: one at an area's root, such as `payments`, is in `/payments/`.
        if area := reviewers.domain(rules, *([path, path + '/'] if submodule else [path])):
            changed.setdefault(area, []).append(path)
    return changed


def _area_hint(base: str, head: str):
    """Prints the PR's review areas when 3 or more change, as a hint for the split rule; never a failure."""
    try:
        changed = areas(base, head)
    except (ValueError, subprocess.SubprocessError) as error:
        print(f'no review-area hint: {error}')
        return
    if len(changed) >= 3:
        counts = ', '.join(f'{area} {len(files)}' for area, files in sorted(changed.items(), key=lambda item: -len(item[1])))
        print(f'files changed in {len(changed)} review areas ({counts}): suggest a split in `split` if 3 or more change '
              "behavior and it isn't one rename")


def main(arguments):
    if len(arguments) == 3 and arguments[0] == 'check':
        verdict = load(arguments[2])
        pr = json.loads(_gh('pr', 'view', arguments[1], '--json', 'body,headRefOid,baseRefOid'))
        problems = current(verdict, pr['body'], pr['baseRefOid'], pr['headRefOid'], int(arguments[1]))
        print('\n'.join(problems) or f'{arguments[2]} covers the PR at {verdict["head"]}')
        if not problems:
            _area_hint(pr['baseRefOid'], pr['headRefOid'])
        return 1 if problems else 0
    if len(arguments) == 3 and arguments[0] == 'own-diff':
        print(own_diff(arguments[1], arguments[2]))
        return 0
    if len(arguments) >= 2 and arguments[0] == 'settle' and arguments[1].isdigit():
        log, segments = None, arguments[2:]
        if segments[:1] == ['--log'] and len(segments) >= 2:
            log, segments = Path(segments[1]), segments[2:]
        # An option it doesn't know, or --log without its file, is a usage error, never a verdict.
        if not any(segment.startswith('--') for segment in segments):
            print(settle(int(arguments[1]), segments, log))
            return 0
    if len(arguments) == 2 and arguments[0] == 'line':
        found = gated_line.read(json.loads(_gh('pr', 'view', arguments[1], '--json', 'body'))['body'])
        if found is None:
            print(f'#{arguments[1]} has no Gated line', file=sys.stderr)
            return 1
        print(json.dumps({'everything': found.everything, 'verdicts': {decision: verdict._asdict() for decision, verdict
                                                                        in found.verdicts.items()}}, indent=1))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
