"""request-human-review's reader of a repository's `.github/REVIEWERS`, and its pick of whom
to ask about a PR's gated decisions. Pure: no GitHub, no files; handoff.py reads them.

REVIEWERS uses CODEOWNERS syntax in `## <domain>` blocks. The names belong to the domain, P1
first, then an optional P2 (a P3 counts as listed, never as covering): every pattern in a
domain lists the same people, and where they differ the domain takes them in file order. The last pattern that
matches a path wins. `## <domain> · pinned` names the domain `<domain>`. The `unowned` block
lists patterns that belong to no domain, such as an ADR, which belongs to the PR's main
change instead. A domain may list nobody.

The lines above the first domain hold the pick's settings, one `name: value` each:

    priority: 3 2 1          points for a domain's P1, P2 and P3; nobody else gets any
    open ask: 1              minus this for each review request they haven't started
    share: 10                minus this times their share of recent reviews
    reuse: 1                 plus this, in a PR's secondary areas, for someone already asked
    share since: 2026-12-01  review shares count from this date, at most 14 days back

    rule     = {'pattern': '/packages/billing/', 'domain': 'billing', 'names': ['alice', 'bob'], 'match': fullmatch}
    placed   = {**decision, 'domain': 'billing' | None}            None: no domain
    standing = {'asks': 1, 'share': 0.25, 'away': 'Busy' | None}  per login, lower-cased, from standing.py
    reviewer = {'login': 'alice', 'role': 'P1' | 'P2' | 'P3' | 'fallback', 'domains': ['billing']}
"""
from __future__ import annotations

import datetime as dt
import re

PATH = '.github/REVIEWERS'
UNOWNED = 'unowned'


def parse(text: str) -> list:
    """The file's rules in order, refused with every line it can't read named."""
    rules, problems, current = [], [], None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if line.startswith('## '):
            current = line[3:].split(' · ')[0].strip()
            continue
        # Lines above the first domain, such as comments or settings, aren't rules.
        if not line or line.startswith('#') or current is None:
            continue
        # A `#` after whitespace starts an inline comment, as in CODEOWNERS.
        # A backslash escapes a space in a pattern, as in gitignore.
        pattern, *names = re.findall(r'(?:\\.|\S)+', re.split(r'\s#', line, maxsplit=1)[0])
        pattern = pattern.replace('\\ ', ' ')
        if current == UNOWNED and names:
            problems.append(f'line {number}: the {UNOWNED} block names nobody, but {pattern} names {" ".join(names)}')
        elif bad := [name for name in names if not re.fullmatch(r'@[A-Za-z0-9-]+', name)]:
            problems.append(f'line {number}: {" ".join(bad)} is not an @login')
        else:
            rules.append({'pattern': pattern, 'domain': current, 'names': [name[1:] for name in names],
                          'match': _matcher(pattern)})
    if problems:
        raise ValueError('REVIEWERS: ' + '; '.join(problems))
    return rules


def settings(text: str) -> dict:
    """The pick's settings from the lines above the first domain:
    {'weights': {'P1', 'P2', 'P3', 'open ask', 'share'}, 'share_since': date}, refused with each
    line it can't read and each setting it lacks named."""
    found, problems = {}, []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if line.startswith('## '):
            break
        if not line or line.startswith('#'):
            continue
        name, colon, value = (part.strip() for part in line.partition(':'))
        try:
            if not colon or name not in SETTINGS:
                raise ValueError
            found[name] = SETTINGS[name](value)
        except ValueError:
            problems.append(f'line {number}: {line}')
    problems += [f'no `{name}:` line above the first domain' for name in SETTINGS if name not in found]
    if problems:
        raise ValueError('REVIEWERS settings: ' + '; '.join(problems))
    first, second, third = found['priority']
    return {'weights': {'P1': first, 'P2': second, 'P3': third, 'open ask': found['open ask'], 'share': found['share'],
                        'reuse': found['reuse']},
            'share_since': found['share since']}


def _priority(value: str) -> tuple:
    points = tuple(float(point) for point in value.split())
    if len(points) != 3:
        raise ValueError
    return points


SETTINGS = {'priority': _priority, 'open ask': float, 'share': float, 'reuse': float,
            'share since': dt.date.fromisoformat}


def _matcher(pattern: str):
    """CODEOWNERS' rules: a pattern with a slash before its end is anchored at the root, one
    without matches at any depth, a trailing slash matches only a directory's contents, `*` and
    `?` stay within one path segment, `**` crosses them, and a pattern ending `/*` matches only
    the files directly in that directory."""
    anchored = '/' in pattern.rstrip('/')
    body = pattern.strip('/')
    expression = ''
    for token in re.split(r'(/\*\*/|\*\*/|/\*\*|\*\*|\*|\?)', body):
        expression += {'/**/': '/(?:.*/)?', '**/': '(?:.*/)?', '/**': '/.*', '**': '.*', '*': '[^/]*',
                       '?': '[^/]'}.get(token, re.escape(token))
    tail = '/.*' if pattern.endswith('/') else '' if pattern.endswith('/*') else '(?:/.*)?'
    return re.compile(('' if anchored else '(?:.*/)?') + expression + tail).fullmatch


def domain(rules: list, *paths: str) -> str | None:
    """The domain of the last rule matching any of paths, or None when none matches or it's unowned."""
    found = next((rule['domain'] for rule in reversed(rules)
                  if any(rule['match'](path.lstrip('/')) for path in paths)), None)
    return None if found == UNOWNED else found


def names(rules: list, of: str) -> list:
    """A domain's logins in priority order, across all its patterns."""
    return unique(name for rule in rules if rule['domain'] == of for name in rule['names'])


def unique(logins) -> list:
    """Each login once, ignoring case, in its first spelling."""
    seen = {}
    for login in logins:
        seen.setdefault(login.lower(), login)
    return list(seen.values())


def file_of(code: str) -> str:
    """The file in a `path:line` or `path:start-end` anchor."""
    return re.sub(r':\d+(?:-\d+)?$', '', code or '')


def place(rules: list, decisions: list, changed: list) -> list:
    """Each decision with its domain: the last match for the path in its `code`; one in no
    domain or in `unowned`, or without a path, takes the PR's main change's, the domain with the
    most of the changed files; None when no changed file is in a domain either."""
    counts = {}
    for path in changed:
        if found := domain(rules, path):
            counts[found] = counts.get(found, 0) + 1
    main = min(counts, key=lambda name: (-counts[name], name)) if counts else None
    return [{**decision, 'domain': (file_of(decision.get('code', '')) and domain(rules, file_of(decision['code']))) or main}
            for decision in decisions]


def suggest(rules: list, area: str | None, author: str) -> str | None:
    """The reviewer to suggest for a decision in area: its first candidate, or its second when
    the first is the PR's author; None for no area or no other candidate."""
    raise NotImplementedError("not implemented")


def main_area(rules: list, placed: list, author: str) -> str | None:
    """The PR's main area, the one pick() serves first: the area with the most decisions among
    those listing a P1 or P2 other than the author, else the one with the most decisions, ties
    going by name; None with no placed decision in an area, or when decisions in no area come
    first: no area lists a P1 or P2 but the author, and they're at least as many as any area's."""
    return next(iter(_order(rules, placed, author)), None)


def _listed(rules: list, name: str | None, author: str) -> bool:
    """Whether the area lists a P1 or P2 other than the author."""
    return bool(name) and any(login.lower() != author.lower() for login in names(rules, name)[:2])


def _order(rules: list, placed: list, author: str) -> list:
    """The placed decisions' areas as pick() serves them, main_area() first: those listing a P1 or
    P2 other than the author, then the rest, each from most decisions to fewest, ties by name and
    None (no area) first among them."""
    counts = {}
    for decision in placed:
        counts[decision['domain']] = counts.get(decision['domain'], 0) + 1
    # Areas with a P1 or P2 to ask first, so a person picked for one can cover an area with nobody.
    return sorted(counts, key=lambda name: (not _listed(rules, name, author), -counts[name], name or ''))


def share(rules: list, decisions: list, engaged: list, main_reviewer: str | None) -> dict:
    """{decision key: [login]}: who walks each handoff decision. An area's engaged P1, else its
    engaged P2; a decision no engaged person owns goes to main_reviewer while they're engaged,
    else, or with no main_reviewer, as in a handoff written before `main`, to everyone engaged.
    A decision with no `code`, the second opinion, reviews the whole PR, so no area owns it.
    Logins are spelled as in engaged."""
    def spelled(login):
        return next((other for other in engaged if other.lower() == login.lower()), None)
    main, shared = main_reviewer and spelled(main_reviewer), {}
    for decision in decisions:
        owners = names(rules, decision['domain'])[:2] if decision.get('code') and decision.get('domain') else []
        owner = next((login for login in map(spelled, owners) if login), None)
        shared[decision['key']] = [owner or main] if owner or main else list(engaged)
    return shared


def has(logins, login: str) -> bool:
    """Whether login is among logins: GitHub logins ignore case, and REVIEWERS is typed by hand."""
    return login.lower() in {other.lower() for other in logins}


def available(rules: list, author: str, standing: dict) -> list:
    """Everyone REVIEWERS names but the author and anyone away: the people a pick may ask."""
    return [login for login in unique(name for rule in rules for name in rule['names'])
            if login.lower() != author.lower() and not standing[login.lower()]['away']]


def pick(rules: list, placed: list, author: str, engaged: list, standing: dict, weights: dict,
         held: dict) -> list:
    """Each area's winner, as reviewer records; one already engaged needs no new request, which
    the caller leaves out. The PR's main area, main_area(), comes first; then the rest, from
    most decisions to fewest. An area adds nobody when an engaged or already
    picked login is its P1 or P2, or when `held`, from earlier handoffs, names an engaged
    login for it, even one who is away now. Otherwise the highest score takes it: `weights`
    points for the area's P1, P2 or P3, less `open ask` per open ask and `share` times their
    share in standing (measuring it from the lowest share would move everyone alike and
    change no pick); ties go to fewer open asks, then by name, except that in a secondary
    area one of its owners wins a tie first. Nobody away is scored. For the main area that's
    among everyone the file names but the author and anyone engaged, or among those engaged
    when nobody else is free. For a secondary area someone engaged may win too, without a
    new request, and anyone engaged or picked gets `reuse` on top, so one person reviewing
    several areas is slightly preferred to asking another. An area that is None or lists
    nobody but the author gives nobody points, and anyone engaged or picked covers it."""
    order = _order(rules, placed, author)
    free = available(rules, author, standing)
    picked = []
    for index, name in enumerate(order):
        asked = list(engaged) + [reviewer['login'] for reviewer in picked]
        priority = names(rules, name)[:3] if name else []
        # An earlier handoff's winner still asked keeps the area before anyone picked now takes it.
        if has(engaged, held.get(name, '')):
            continue
        if covering := [reviewer for reviewer in picked if has(priority[:2], reviewer['login'])]:
            covering[0]['domains'].append(name)
            continue
        if any(has(priority[:2], login) for login in asked):
            continue
        if not _listed(rules, name, author) and asked:
            continue
        main = index == 0
        # The main area goes to someone not yet asked, unless everyone free is already asked: then
        # one of them keeps it, so an area goes untaken only when nobody but the author is free.
        candidates = [login for login in free if not (main and has(engaged, login))] or free
        if not candidates:
            continue
        def rank(login):
            return next((f'P{index + 1}' for index, other in enumerate(priority) if other.lower() == login.lower()), None)
        def score(login):
            known = standing[login.lower()]
            # In the main area the candidates are all unasked or all asked, so this never decides it.
            reused = weights['reuse'] * has(asked, login)
            # Rounded, so two equal scores tie and the tie rule decides, not float noise in the shares.
            return round(weights.get(rank(login), 0) - weights['open ask'] * known['asks']
                         - weights['share'] * known['share'] + reused, 9)
        # In a secondary area an owner wins a tie against someone reused, before open asks and name.
        login = min(candidates, key=lambda login: (-score(login), not main and rank(login) is None,
                                                   standing[login.lower()]['asks'], login.lower()))
        if earlier := next((reviewer for reviewer in picked if reviewer['login'] == login), None):
            earlier['domains'] += [name] if name else []
        else:
            picked.append({'login': login, 'role': rank(login) or 'fallback', 'domains': [name] if name else []})
    return picked
