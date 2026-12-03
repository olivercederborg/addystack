#!/usr/bin/env python3
"""request-human-review's handoff: once the PR's author sends gated decisions to review on
the Gated line (gated_line.py), one PR comment that hands each to its reviewer, then a review
request to each. The comment is written for the agent that runs the human's review: a
one-line header for people glancing at the PR, every decision in full, and a versioned block
that `read` parses. It names whom it asks without an @mention, since the request notifies
them, and says asking, not requested, since it posts before the request, which GitHub may
refuse.

The PR's author runs it at mark-ready, after their go, while the PR is still a draft:

    handoff.py N GATES.json                                   print the draft
    handoff.py N GATES.json --disclosure LINE --send          post it, then request

A decision whose verdict starts with `review requested from` goes to the logins it names; one
that starts with `review requested` and names nobody goes to REVIEWERS' suggestion for its
area (reviewers.suggest). A decision with any other verdict, `no review requested` included,
isn't sent. A verdict naming the PR's
author is refused, and so is a verdict gates.current() has a problem with.

It posts when the author has no handoff yet, or when any decision's key, wording, ask, why,
code or reviewers differ from the author's last one. It requests a named login with no live
request when their own decisions changed against that handoff, or when no review request for
them follows the author's last handoff comment. So a pick whose review came before this ask
is asked again, a run that commented and then failed to request finishes on a retry, a rerun
asks nobody twice, and a request the author removed stays removed while the decisions don't
change. A login the last handoff sent decisions to and this one sends none is removed while
their request is live. A login whose own decisions changed while their request is live is
removed, then requested again, at any head, so the Slack walk their request opened starts afresh. `--send`
removes first, then comments, then requests, so a retry after any partial send finishes it;
it refuses unless the signed-in login wrote the PR.

review-decisions reads which of the author's last handoff's decisions a reviewer walks:

    handoff.py N --for LOGIN   print them as one JSON array, [] when it sends LOGIN none;
                               null without an author handoff

The block, the comment's last lines; a field added later keeps v2, a renamed or removed one
is v3, and a reader takes the last block it trusts:

    <!-- addystack-handoff:v2
    {"pr", "base", "head", "by",
     "decisions": [{"key", "id", "gate", "decision", "ask", "why", "code", "domain", "reviewers": [login]}]}
    -->
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gated_line  # noqa: E402
import gates  # noqa: E402
import reviewers  # noqa: E402

GITHUB = Path(__file__).resolve().parent / 'github.sh'
MARK, VERSION = 'addystack-handoff', 2
BLOCK = re.compile(rf'<!-- {MARK}:v(\d+)\n(.*?)\n-->', re.S)
FIELDS = ('key', 'id', 'gate', 'decision', 'ask', 'why', 'code', 'domain')


def _error(output: str) -> str:
    """A failed command's error for a review's body: without the hint block gh prints after
    some commands, such as `gh pr view`'s about `gh event listen`, whose indented lines follow it."""
    lines, hint = [], False
    for line in output.splitlines():
        hint = line.startswith('hint:') or (hint and line.startswith(' '))
        if not hint and line.strip():
            lines.append(line)
    return '\n'.join(lines)[-400:]


def github(*arguments) -> str:
    """github.sh with these arguments, its stdout, or ValueError with its error."""
    result = subprocess.run([str(GITHUB), *map(str, arguments)], capture_output=True, text=True, timeout=600)
    if result.returncode:
        raise ValueError(f'github.sh {arguments[0]} failed: {_error(result.stderr or result.stdout)}')
    return result.stdout


def key(decision: dict) -> str:
    """A decision's identity across reviews: its Decisions-table id, or the path in its `code`
    when it has none, with its gate. Wording and line numbers change between reviews."""
    return f'{decision.get("id") or reviewers.file_of(decision["code"])}:{decision["gate"]}'


def mine(number: int, login: str) -> list | None:
    """The decisions login walks, from reads only: in the last handoff block a comment by the
    PR's author holds, those whose `reviewers` hold login, [] when it sends them none. None
    when the author has posted no handoff."""
    repo = 'repos/{owner}/{repo}'
    author = _author(repo, number)
    blocks = [handoff['block'] for handoff in _handoffs(repo, number) if handoff['login'].lower() == author.lower()]
    if not blocks:
        return None
    return [decision for decision in blocks[-1]['decisions'] if reviewers.has(decision['reviewers'], login)]


def plan(number: int, verdict: dict, disclosure: str) -> dict:
    """What a handoff would do, from reads only:
    {'post': bool, 'why', 'head', 'decisions': [sent], 'request': [login], 'remove': [login],
     'comment': Markdown}, each sent decision as the block holds it. ValueError when a verdict
    names the PR's author, a decision asks for review with nobody to suggest, or the verdict
    has a problem against the PR now (gates.current)."""
    facts = _facts(number)
    author = facts['author']
    line = gated_line.read(facts['body'])
    if reviewers.has(gated_line.reviewers(line), author):
        raise ValueError(f"{author} wrote the PR, so can't review it")
    problems = gates.current(verdict, facts['body'], facts['base'], facts['head'], number)
    if problems:
        raise ValueError('; '.join(problems))
    rules = facts['rules'] or []
    sent = []
    for decision in reviewers.place(rules, [{**decision, 'key': key(decision)} for decision in gates.gated(verdict)],
                                    facts['changed']):
        text, logins = _verdict(line, decision['id'])
        if not gated_line.ASKS.match(text):
            continue
        suggested = reviewers.suggest(rules, decision['domain'], author)
        logins = list(logins) or ([suggested] if suggested else [])
        if not logins:
            raise ValueError(f'{decision["id"] or decision["key"]} asks for review, but names nobody and '
                             f'{reviewers.PATH} suggests nobody for its area: name a reviewer on the Gated line')
        sent.append({**{field: decision.get(field) for field in FIELDS}, 'reviewers': logins})
    last = facts['handoffs'][-1] if facts['handoffs'] else None
    if not sent and last is None:
        return {'post': False, 'why': 'no verdict asks for review', 'head': facts['head'], 'decisions': [],
                'request': [], 'remove': [], 'comment': ''}
    earlier = last['block']['decisions'] if last else []
    changed = _shape(sent) != _shape(earlier)
    request, remove = [], []
    for login in reviewers.unique(login for decision in sent for login in decision['reviewers']):
        theirs = _shape(sent, login) != _shape(earlier, login)
        if reviewers.has(facts['requested'], login):
            # Their walk opened on the old decisions: removing and requesting again starts a new one.
            if theirs:
                remove.append(login)
                request.append(login)
        elif theirs or last is None or not any(at >= last['at'] for at in facts['asked'].get(login.lower(), [])):
            request.append(login)
    # Someone the last handoff sent decisions to, and this one sends none, still holds a walk of
    # them while requested: their request goes, so it neither holds the merge nor asks again.
    remove += [login for login in reviewers.unique(login for decision in earlier for login in decision['reviewers'])
               if reviewers.has(facts['requested'], login)
               and not any(reviewers.has(decision['reviewers'], login) for decision in sent)]
    why = ('decisions changed' if last else 'first handoff') if changed else \
        'requesting again' if request else 'nothing new'
    block = {'pr': number, 'base': facts['base'], 'head': facts['head'], 'by': facts['viewer'], 'decisions': sent}
    return {'post': changed, 'why': why, 'head': facts['head'], 'decisions': sent, 'request': request,
            'remove': remove, 'comment': _render(disclosure, block, rules) if changed else ''}


def _verdict(line: gated_line.GatedLine | None, decision: str | None) -> tuple[str, tuple]:
    """The author's verdict on a decision as (text, logins): the colon form's for every decision,
    else its own; ('', ()) for none."""
    if line is None:
        return '', ()
    if line.everything is not None:
        return line.everything, tuple(gated_line.reviewers(line))
    found = line.verdicts.get(decision or '')
    return (found.text, found.reviewers) if found else ('', ())


def _shape(decisions: list, login: str | None = None) -> list:
    """What the post and request rules compare: each decision's key, wording, ask, why, code
    and reviewers, sorted; only login's own when given."""
    return sorted((decision['key'], decision['decision'], decision['ask'], decision['why'], decision['code'],
                   tuple(sorted(name.lower() for name in decision['reviewers'])))
                  for decision in decisions if login is None or reviewers.has(decision['reviewers'], login))


def send(number: int, plan: dict, github=github) -> dict:
    """The plan's removals, then its comment when it posts, then its requests:
    {'comment': url | None, 'requested': [login], 'removed': [login]}. In that order, a send
    that stops partway leaves a state the next plan finishes: a removed login has no live
    request, and a posted comment with no request after it asks again. ValueError, before any
    write, unless the signed-in login wrote the PR."""
    viewer, author = github('viewer').strip(), _author('repos/{owner}/{repo}', number)
    if viewer.lower() != author.lower():
        raise ValueError(f"only the PR's author, {author}, sends its handoff; this is {viewer}")
    removed = reviewers.unique(plan['remove'])
    if removed:
        github('unrequest', number, *removed)
    url = None
    with tempfile.TemporaryDirectory() as folder:
        if plan['post']:
            path = Path(folder) / 'handoff.md'
            path.write_text(plan['comment'])
            url = github('comment', number, path).strip().splitlines()[-1]
    requested = reviewers.unique(plan['request'])
    if requested:
        github('request', number, *requested)
    return {'comment': url, 'requested': requested, 'removed': removed}


def read(body: str) -> dict | None:
    """A comment's last handoff block, or None without one or for a version it doesn't know."""
    blocks = BLOCK.findall(body or '')
    if not blocks or int(blocks[-1][0]) != VERSION:
        return None
    try:
        return json.loads(blocks[-1][1])
    except json.JSONDecodeError:
        return None


def _render(disclosure: str, block: dict, rules: list) -> str:
    """The comment: a header line for people naming whom it asks, each decision in full for the
    reviewing agent, the block."""
    asked = ', '.join(f'`{login}`' for login in
                      reviewers.unique(login for decision in block['decisions'] for login in decision['reviewers']))
    count = len(block['decisions'])
    lines = [disclosure,
             f'**Needs a human** · {count} decision{"s" * (count != 1)} at `{block["head"][:7]}` · '
             f'asking: {asked or "nobody"}', '',
             '<details><summary>Handoff for the reviewing agent</summary>', '',
             f'This hands PR #{block["pr"]} to a human at head `{block["head"]}` (base `{block["base"]}`). '
             "The PR's author sent these decisions to review, each to its reviewer. "
             "Check the PR's head before acting: a newer push may change them.", '']
    for decision in block['decisions']:
        owners = ', '.join(reviewers.names(rules, decision['domain'])[:2]) if decision['domain'] else ''
        lines += [f'### {decision["id"] or "Not in the Decisions table"} · {gates.GATES[decision["gate"]]}', '',
                  f'- **Decide:** {decision["ask"]}',
                  f'- **Decision:** {decision["decision"]}',
                  f'- **Why a human:** {decision["why"]}',
                  f'- **Code:** `{decision["code"]}`',
                  '- **Domain:** ' + (f'`{decision["domain"]}`' + (f' · {owners}' if owners else ' · nobody listed')
                                      if decision['domain'] else 'none in REVIEWERS'),
                  '- **Reviewer:** ' + ', '.join(f'`{login}`' for login in decision['reviewers']), '']
    # Escaped, so no text in the JSON can close the HTML comment.
    payload = json.dumps(block, ensure_ascii=False).replace('<', '\\u003c').replace('>', '\\u003e')
    return '\n'.join(lines + ['</details>', '', f'<!-- {MARK}:v{VERSION}', payload, '-->']) + '\n'


def _gh(*arguments, missing_ok: bool = False) -> str | None:
    """gh's stdout; None for a 404 when missing_ok; ValueError for any other failure."""
    result = subprocess.run(['gh', *arguments], capture_output=True, text=True, timeout=300)
    if result.returncode:
        if missing_ok and 'HTTP 404' in result.stderr:
            return None
        raise ValueError(f'gh {arguments[0]} {arguments[1] if len(arguments) > 1 else ""} failed: {_error(result.stderr)}')
    return result.stdout


def _lines(output: str) -> list:
    return [line for line in output.splitlines() if line.strip()]


def _author(repo: str, number: int) -> str:
    return json.loads(_gh('api', f'{repo}/pulls/{number}'))['user']['login']


def _facts(number: int) -> dict:
    """Every read a plan needs: {'viewer', 'author', 'body', 'base', 'head', 'rules': list | None,
    'changed': [path], 'requested': [login], 'asked': {login: [when]}, 'handoffs': [{'block',
    'at'}]}, where requested holds each live review request, asked each review_requested
    event's time by lower-cased login, and handoffs the PR author's own, oldest first."""
    repo = 'repos/{owner}/{repo}'
    pr = json.loads(_gh('api', f'{repo}/pulls/{number}'))
    author = pr['user']['login']
    text = _reviewers_at(repo, pr['base']['sha'])
    asked = {}
    for event in map(json.loads, _lines(_gh('api', '--paginate', f'{repo}/issues/{number}/timeline?per_page=100', '--jq',
                                            '.[] | select(.event == "review_requested")'
                                            ' | {login: .requested_reviewer.login, at: .created_at} | tojson'))):
        if event.get('login'):
            asked.setdefault(event['login'].lower(), []).append(event['at'])
    return {'viewer': github('viewer').strip(), 'author': author, 'body': pr['body'] or '', 'base': pr['base']['sha'],
            'head': pr['head']['sha'], 'rules': None if text is None else reviewers.parse(text),
            'changed': _lines(_gh('api', '--paginate', f'{repo}/pulls/{number}/files?per_page=100', '--jq', '.[].filename')),
            'requested': _requested(repo, number), 'asked': asked,
            'handoffs': [{'block': handoff['block'], 'at': handoff['at']} for handoff in _handoffs(repo, number)
                         if handoff['login'].lower() == author.lower()]}


def _reviewers_at(repo: str, ref: str) -> str | None:
    """REVIEWERS' text at ref, or None when it has none."""
    return _gh('api', f'{repo}/contents/{reviewers.PATH}?ref={ref}', '-H', 'Accept: application/vnd.github.raw',
               missing_ok=True)


def _requested(repo: str, number: int) -> list:
    """Each login with a live review request on the PR."""
    return _lines(_gh('api', f'{repo}/pulls/{number}/requested_reviewers', '--jq', '.users[].login'))


def _handoffs(repo: str, number: int) -> list:
    """Each PR comment's handoff block that `read` takes, oldest first: [{'login', 'at', 'block'}],
    login being the comment's GitHub author, never the block's `by`."""
    comments = map(json.loads, _lines(_gh('api', '--paginate', f'{repo}/issues/{number}/comments?per_page=100', '--jq',
                                          '.[] | {login: .user.login, at: .created_at, body} | tojson')))
    return [{'login': comment['login'], 'at': comment['at'], 'block': block}
            for comment in comments if (block := read(comment['body']))]


def main(arguments) -> int:
    parser = argparse.ArgumentParser(description="Hand the gated decisions a PR's author sent to review to their "
                                                 'reviewers, then request them.')
    parser.add_argument('number', type=int)
    parser.add_argument('gates', type=Path, nargs='?')
    parser.add_argument('--disclosure', help="the comment's first line, required with --send")
    parser.add_argument('--send', action='store_true', help="post the comment and request, after the author's go")
    parser.add_argument('--for', dest='login', metavar='LOGIN',
                        help="print the author's last handoff's decisions LOGIN walks, as JSON, null without one; "
                             'reads only')
    args = parser.parse_args(arguments)
    if args.login:
        if args.gates or args.send:
            parser.error('--for reads only, so it takes no GATES.json or --send')
        print(json.dumps(mine(args.number, args.login), indent=1))
        return 0
    if args.gates is None:
        parser.error('needs GATES.json, or --for LOGIN')
    if args.send and not args.disclosure:
        parser.error('--send needs --disclosure')
    drafted = plan(args.number, gates.load(args.gates), args.disclosure or '<disclosure>')
    if args.send:
        print(json.dumps({**send(args.number, drafted), 'why': drafted['why']}))
    else:
        print(json.dumps({field: drafted[field] for field in ('post', 'why', 'request', 'remove')}, indent=1))
        print(drafted['comment'])
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError, KeyError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        print(f'handoff.py: {error}', file=sys.stderr)
        sys.exit(1)
