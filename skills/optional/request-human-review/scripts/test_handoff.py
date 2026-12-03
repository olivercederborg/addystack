"""handoff.py against GitHub as `_facts` would read it: when a handoff posts, whom it asks,
what the reviewing agent reads in it, and that the comment goes out before the request."""
from contextlib import redirect_stdout
import io
import json
import pathlib
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import handoff  # noqa: E402
import reviewers  # noqa: E402

HEAD, BASE = 'a' * 40, 'b' * 40
RULES = reviewers.parse('## billing\n/packages/billing/ @alice @bob\n\n## auth\n/packages/auth/ @dave\n')
DISCLOSURE = '<sub>`AGENT`</sub><br>'
SETTINGS = {'weights': {'P1': 3, 'P2': 2, 'P3': 1, 'open ask': 1, 'share': 10, 'reuse': 2}, 'share_since': None}


def standing(away=(), **asks):
    return {login: {'asks': asks.get(login, 0), 'share': 0.0, 'away': 'no activity since 17 Nov' if login in away else None}
            for login in ('alice', 'bob', 'dave')}


def decision(id_, code, gate='interface', text='Add a totals RPC'):
    return {'id': id_, 'decision': text, 'code': code, 'gate': gate, 'why': 'a new public RPC shape',
            'ask': 'Should totals be a public RPC?'}


def verdict(*decisions):
    return {'pr': 7, 'base': BASE, 'head': HEAD, 'decisions': list(decisions), 'sensitive': []}


class Plan(unittest.TestCase):
    def facts(self, **changes):
        return {'viewer': 'reviewer-app[bot]', 'author': 'carol', 'body': '**Gated:** skipped by author', 'base': BASE, 'head': HEAD,
                'rules': RULES, 'changed': ['packages/billing/a.ts', 'packages/billing/rpc.ts', 'packages/auth/b.ts', 'docs/adr/1.md'],
                'settings': SETTINGS, 'standing': standing(), 'engaged': [], 'handoffs': [], **changes}

    def plan(self, judged, facts=None, same_diff=True, **options):
        with patch.object(handoff, '_facts', lambda number: facts or self.facts()), \
                patch.object(handoff.gates, 'same_diff', lambda judged_base, base, head: same_diff), \
                patch.object(handoff.gates, 'lockfiles', lambda base, head, cwd='.': []):
            return handoff.plan(7, judged, DISCLOSURE, **options)

    def test_a_first_handoff_asks_the_p1_and_gives_the_agent_every_decision_in_full(self):
        drafted = self.plan(verdict(decision('D1', 'packages/billing/rpc.ts:12'), decision(None, 'docs/adr/1.md:1', 'pattern')))
        self.assertEqual((drafted['post'], drafted['why']), (True, 'first handoff'))
        self.assertEqual(drafted['request'], [{'login': 'alice', 'role': 'P1', 'domains': ['billing']}])
        comment = drafted['comment']
        self.assertTrue(comment.startswith(DISCLOSURE + '\n**Needs a human** · 2 decisions at `aaaaaaa` · asking: `alice`\n'))
        self.assertNotIn('@alice', comment)
        for line in ('### D1 · architectural or interface decision', '- **Decide:** Should totals be a public RPC?',
                     '- **Why a human:** a new public RPC shape', '- **Code:** `packages/billing/rpc.ts:12`',
                     '- **Domain:** `billing` · alice (P1), bob (P2)', '### Not in the Decisions table · new or changed pattern',
                     '- `alice` · P1 · billing'):
            self.assertIn(line, comment)
        block = handoff.read(comment)
        self.assertEqual((block['head'], block['by'], block['chosen_by']), (HEAD, 'reviewer-app[bot]', 'rule'))
        self.assertEqual([(entry['key'], entry['domain']) for entry in block['decisions']],
                         [('D1:interface', 'billing'), ('docs/adr/1.md:pattern', 'billing')])

    def test_its_own_handoff_of_the_same_decisions_is_not_posted_again(self):
        first = handoff.read(self.plan(verdict(decision('D1', 'packages/billing/rpc.ts:12')))['comment'])
        # Reworded at a new line: still the same decision.
        again = verdict(decision('D1', 'packages/billing/rpc.ts:40', text='Expose totals over RPC'))
        asked = self.plan(again, self.facts(handoffs=[first], engaged=['alice']))
        self.assertEqual((asked['post'], asked['why'], asked['request']), (False, 'nothing new', []))
        # The request failed after the comment posted: the retry asks again and posts nothing.
        retried = self.plan(again, self.facts(handoffs=[first]))
        self.assertEqual((retried['post'], [reviewer['login'] for reviewer in retried['request']]), (False, ['alice']))
        # Meanwhile the P2 reviewed: the domain is covered, so nobody is asked.
        covered = self.plan(again, self.facts(handoffs=[first], engaged=['bob']))
        self.assertEqual((covered['post'], covered['request']), (False, []))

    def test_a_re_review_leaves_a_domain_with_whom_it_picked_even_if_reviewers_does_not_list_them(self):
        busy = standing(alice=4, bob=4)
        first = self.plan(verdict(decision('D1', 'packages/billing/rpc.ts:12')), self.facts(standing=busy))
        self.assertEqual(first['request'], [{'login': 'dave', 'role': 'fallback', 'domains': ['billing']}])
        again = self.plan(verdict(decision('D1', 'packages/billing/rpc.ts:12')),
                          self.facts(standing=busy, handoffs=[handoff.read(first['comment'])], engaged=['dave']))
        self.assertEqual((again['post'], again['request']), (False, []))
        self.assertIn('- `dave` · no priority here, least loaded · billing', first['comment'])
        # A later handoff named alice, but the request to alice failed: dave, still asked, keeps billing.
        later = {**handoff.read(first['comment']), 'reviewers': [{'login': 'alice', 'role': 'chosen', 'domains': ['billing']}]}
        kept = self.plan(verdict(decision('D1', 'packages/billing/rpc.ts:12')),
                         self.facts(standing=busy, handoffs=[handoff.read(first['comment']), later], engaged=['dave']))
        self.assertEqual(kept['request'], [])

    def test_someone_already_asked_who_wins_an_area_keeps_it_on_a_re_review(self):
        rules = reviewers.parse('## ops\n/packages/ops/ @bob\n## pay\n/packages/pay/ @zoe\n## else\n/packages/else/ @amy\n')
        known = {login: {'asks': asks, 'share': 0.0, 'away': None} for login, asks in (('amy', 0), ('bob', 0), ('zoe', 2))}
        judged = verdict(decision('D1', 'packages/ops/a.ts:1'), decision('D2', 'packages/ops/b.ts:1'),
                         decision('D3', 'packages/pay/c.ts:1'))
        facts = self.facts(rules=rules, standing=known, engaged=['amy'], changed=['packages/ops/a.ts', 'packages/pay/c.ts'])
        first = self.plan(judged, facts)
        # amy, already asked, takes pay (0 + 2 reuse beats zoe's 3 - 2): only bob is requested.
        self.assertEqual(first['request'], [{'login': 'bob', 'role': 'P1', 'domains': ['ops']}])
        self.assertIn('- `amy` · already asked, keeps these areas · pay', first['comment'])
        self.assertIn('asking: `bob`\n', first['comment'])
        # zoe is free now, but amy, still asked, keeps pay: nobody new is requested.
        again = self.plan(judged, {**facts, 'engaged': ['amy', 'bob'], 'handoffs': [handoff.read(first['comment'])],
                                   'standing': {**known, 'zoe': {'asks': 0, 'share': 0.0, 'away': None}}})
        self.assertEqual((again['post'], again['request']), (False, []))

    def test_areas_the_authors_pick_wins_too_are_kept_on_their_record(self):
        rules = reviewers.parse('## ops\n/packages/ops/ @amy\n## pay\n/packages/pay/ @zoe\n')
        known = {'amy': {'asks': 0, 'share': 0.0, 'away': None}, 'zoe': {'asks': 2, 'share': 0.0, 'away': None}}
        judged = verdict(decision('D1', 'packages/ops/a.ts:1'), decision('D2', 'packages/ops/b.ts:1'),
                         decision('D3', 'packages/pay/c.ts:1'))
        facts = self.facts(rules=rules, standing=known, changed=['packages/ops/a.ts', 'packages/pay/c.ts'], viewer='carol')
        first = self.plan(judged, facts, chosen=('amy',), with_suggested=True)
        self.assertEqual(handoff.read(first['comment'])['reviewers'], [{'login': 'amy', 'role': 'chosen', 'domains': ['ops', 'pay']}])
        again = self.plan(judged, {**facts, 'engaged': ['amy'], 'handoffs': [handoff.read(first['comment'])],
                                   'standing': {**known, 'zoe': {'asks': 0, 'share': 0.0, 'away': None}}})
        self.assertEqual(again['request'], [])

    def test_a_re_review_posts_when_someone_already_asked_newly_keeps_an_area(self):
        rules = reviewers.parse('## ops\n/packages/ops/ @bob\n## pay\n/packages/pay/ @zoe\n## else\n/packages/else/ @amy\n')
        known = {login: {'asks': asks, 'share': 0.0, 'away': None} for login, asks in (('amy', 0), ('bob', 0), ('zoe', 2))}
        judged = verdict(decision('D1', 'packages/ops/a.ts:1'), decision('D2', 'packages/ops/b.ts:1'),
                         decision('D3', 'packages/pay/c.ts:1'))
        facts = self.facts(rules=rules, standing=known, changed=['packages/ops/a.ts', 'packages/pay/c.ts'],
                           engaged=['amy', 'bob', 'zoe'])
        initial = handoff.read(self.plan(judged, facts)['comment'])
        # zoe's request ended; amy, still asked, now takes pay: that's posted, so it's remembered.
        second = self.plan(judged, {**facts, 'engaged': ['amy', 'bob'], 'handoffs': [initial]})
        self.assertEqual((second['post'], second['why'], second['request']), (True, 'areas changed', []))
        third = self.plan(judged, {**facts, 'engaged': ['amy', 'bob'], 'handoffs': [initial, handoff.read(second['comment'])],
                                   'standing': {**known, 'zoe': {'asks': 0, 'share': 0.0, 'away': None}}})
        self.assertEqual((third['post'], third['request']), (False, []))

    def test_someone_already_named_who_now_holds_more_areas_is_posted(self):
        rules = reviewers.parse('## ops\n/packages/ops/ @bob\n## pay\n/packages/pay/ @zoe\n## else\n/packages/else/ @amy\n')
        known = {login: {'asks': asks, 'share': 0.0, 'away': None} for login, asks in (('amy', 0), ('bob', 0), ('zoe', 2))}
        judged = verdict(decision('D1', 'packages/ops/a.ts:1'), decision('D2', 'packages/ops/b.ts:1'),
                         decision('D3', 'packages/pay/c.ts:1'))
        facts = self.facts(rules=rules, standing=known, engaged=['amy'], changed=['packages/ops/a.ts', 'packages/pay/c.ts'])
        block = handoff.read(self.plan(judged, facts)['comment'])
        # Both requests ended and bob is busier: amy, named before for pay, now takes ops too.
        busy = {**known, 'bob': {'asks': 4, 'share': 0.0, 'away': None}}
        second = self.plan(judged, {**facts, 'engaged': [], 'handoffs': [block], 'standing': busy})
        self.assertEqual((second['post'], second['why']), (True, 'new reviewer'))
        third = self.plan(judged, {**facts, 'engaged': ['amy'], 'handoffs': [block, handoff.read(second['comment'])],
                                   'standing': busy})
        self.assertEqual(third['request'], [])

    def test_requesting_someone_who_was_only_kept_before_is_posted(self):
        rules = reviewers.parse('## ops\n/packages/ops/ @bob\n## pay\n/packages/pay/ @zoe\n## else\n/packages/else/ @amy\n')
        known = {login: {'asks': asks, 'share': 0.0, 'away': None} for login, asks in (('amy', 0), ('bob', 0), ('zoe', 2))}
        judged = verdict(decision('D1', 'packages/ops/a.ts:1'), decision('D2', 'packages/ops/b.ts:1'),
                         decision('D3', 'packages/pay/c.ts:1'))
        facts = self.facts(rules=rules, standing=known, engaged=['amy'], changed=['packages/ops/a.ts', 'packages/pay/c.ts'])
        block = handoff.read(self.plan(judged, facts)['comment'])
        # amy's request, made by the author, ended unreviewed; with bob and zoe busy amy now
        # wins pay outright, and is newly requested.
        busy = {**known, 'bob': {'asks': 4, 'share': 0.0, 'away': None}, 'zoe': {'asks': 4, 'share': 0.0, 'away': None}}
        again = self.plan(judged, {**facts, 'engaged': ['bob'], 'handoffs': [block], 'standing': busy})
        self.assertEqual((again['post'], again['why'], [r['login'] for r in again['request']]), (True, 'new reviewer', ['amy']))

    def test_with_suggested_keeps_an_area_someone_already_asked_wins(self):
        rules = reviewers.parse('## ops\n/packages/ops/ @bob\n## pay\n/packages/pay/ @zoe\n## else\n/packages/else/ @amy\n')
        known = {login: {'asks': asks, 'share': 0.0, 'away': None} for login, asks in (('amy', 0), ('bob', 0), ('zoe', 2))}
        judged = verdict(decision('D1', 'packages/ops/a.ts:1'), decision('D2', 'packages/ops/b.ts:1'),
                         decision('D3', 'packages/pay/c.ts:1'))
        facts = self.facts(rules=rules, standing=known, engaged=['amy'], viewer='carol',
                           changed=['packages/ops/a.ts', 'packages/pay/c.ts'])
        first = self.plan(judged, facts, chosen=('bob',), with_suggested=True)
        self.assertIn('asking: `bob` · reviewer chosen by the author\n', first['comment'])
        self.assertIn({'login': 'amy', 'role': 'kept', 'domains': ['pay']}, handoff.read(first['comment'])['reviewers'])
        # zoe is free later, but amy, still asked, keeps pay.
        later = self.plan(judged, {**facts, 'engaged': ['amy', 'bob'], 'handoffs': [handoff.read(first['comment'])],
                                   'standing': {**known, 'zoe': {'asks': 0, 'share': 0.0, 'away': None}}}, chosen=('bob',), with_suggested=True)
        self.assertEqual(later['request'], [])

    def test_the_main_area_falls_to_someone_already_asked_when_nobody_else_is_free(self):
        # auth is the main area (a tie on count, then by name); its owner dave and billing's alice
        # are away, so bob, already asked, is the only one free: bob keeps auth, with no new request.
        drafted = self.plan(verdict(decision('D1', 'packages/billing/rpc.ts:12'), decision('D2', 'packages/auth/b.ts:3')),
                            self.facts(engaged=['bob'], standing=standing(away={'alice', 'dave'})))
        self.assertEqual(drafted['request'], [])
        self.assertIn({'login': 'bob', 'role': 'kept', 'domains': ['auth', 'billing']}, handoff.read(drafted['comment'])['reviewers'])
        self.assertIn('- Nobody new: the people already asked cover these decisions', drafted['comment'])
        # With bob away too, nobody is free and auth goes untaken, so the comment says so.
        untaken = self.plan(verdict(decision('D1', 'packages/billing/rpc.ts:12'), decision('D2', 'packages/auth/b.ts:3')),
                            self.facts(engaged=['bob'], standing=standing(away={'alice', 'bob', 'dave'})))
        self.assertEqual(untaken['request'], [])
        self.assertIn("- Nobody available: everyone REVIEWERS names but the PR's author is away", untaken['comment'])
        self.assertNotIn('Nobody new', untaken['comment'])

    def test_people_who_are_away_are_skipped_and_named_with_why(self):
        drafted = self.plan(verdict(decision('D1', 'packages/billing/rpc.ts:12')), self.facts(standing=standing(away={'alice'})))
        self.assertEqual(drafted['request'], [{'login': 'bob', 'role': 'P2', 'domains': ['billing']}])
        self.assertIn('- Not asked: `alice` (no activity since 17 Nov)', drafted['comment'])
        self.assertEqual(handoff.read(drafted['comment'])['away'], [{'login': 'alice', 'reason': 'no activity since 17 Nov'}])
        nobody = self.plan(verdict(decision('D1', 'packages/billing/rpc.ts:12')),
                           self.facts(standing=standing(away={'alice', 'bob', 'dave'})))
        self.assertEqual((nobody['why'], nobody['request']), ('nobody to ask', []))
        self.assertIn("- Nobody available: everyone REVIEWERS names but the PR's author is away or had their request", nobody['comment'])
        # The author's own pick is requested, so it isn't listed as away and not asked.
        chosen = self.plan(verdict(decision('D1', 'packages/billing/rpc.ts:12')),
                           self.facts(viewer='carol', standing=standing(away={'alice'})), chosen=('alice',))
        self.assertNotIn('Not asked', chosen['comment'])
        # Someone already asked who is away still covers their area and isn't listed as not asked.
        asked = self.plan(verdict(decision('D1', 'packages/billing/rpc.ts:12')),
                          self.facts(engaged=['alice'], standing=standing(away={'alice'})))
        self.assertEqual(asked['request'], [])
        self.assertNotIn('Not asked', asked['comment'])
        # The PR's author is never listed as away, even when they are.
        own = self.plan(verdict(decision('D1', 'packages/billing/rpc.ts:12')),
                        self.facts(author='dave', standing=standing(away={'dave'})))
        self.assertEqual(handoff.read(own['comment'])['away'], [])

    def test_changed_decisions_post_a_new_handoff_and_ask_only_whom_they_need(self):
        first = handoff.read(self.plan(verdict(decision('D1', 'packages/billing/rpc.ts:12')))['comment'])
        changed = self.plan(verdict(decision('D1', 'packages/billing/rpc.ts:12'), decision('D2', 'packages/auth/b.ts:3')),
                            self.facts(handoffs=[first], engaged=['alice']))
        self.assertEqual((changed['post'], changed['why']), (True, 'decisions changed'))
        self.assertEqual([reviewer['login'] for reviewer in changed['request']], ['dave'])
        self.assertIn('- Already asked: `alice`', changed['comment'])

    def test_the_authors_pick_is_requested_and_names_what_it_leaves_uncovered(self):
        judged = verdict(decision('D1', 'packages/billing/rpc.ts:12'), decision('D2', 'packages/auth/b.ts:3'))
        facts = self.facts(viewer='carol')
        drafted = self.plan(judged, facts, chosen=('bob',))
        self.assertEqual(drafted['request'], [{'login': 'bob', 'role': 'chosen', 'domains': ['billing']}])
        self.assertEqual((drafted['uncovered'], [reviewer['login'] for reviewer in drafted['suggested']]),
                         (['auth'], ['dave', 'alice']))
        self.assertIn('· reviewer chosen by the author', drafted['comment'].splitlines()[1])
        self.assertEqual(handoff.read(drafted['comment'])['chosen_by'], 'author')
        both = self.plan(judged, facts, chosen=('bob',), with_suggested=True)
        self.assertEqual([reviewer['login'] for reviewer in both['request']], ['bob', 'dave'])
        with self.assertRaisesRegex(ValueError, 'carol wrote the PR'):
            self.plan(judged, facts, chosen=('carol',))

    def test_the_authors_new_pick_replaces_an_earlier_one_and_nobody_is_asked_twice(self):
        judged = verdict(decision('D1', 'packages/billing/rpc.ts:12'))
        earlier = handoff.read(self.plan(judged, self.facts(viewer='carol'), chosen=('alice',))['comment'])
        switched = self.plan(judged, self.facts(viewer='carol', handoffs=[earlier]), chosen=('bob',))
        self.assertEqual([reviewer['login'] for reviewer in switched['request']], ['bob'])
        reviewed = self.plan(judged, self.facts(viewer='carol', handoffs=[earlier], engaged=['alice']), chosen=('alice',))
        self.assertEqual((reviewed['post'], reviewed['request']), (False, []))
        back = self.plan(judged, self.facts(viewer='carol', handoffs=[earlier]))
        self.assertEqual([reviewer['login'] for reviewer in back['request']], ['alice'])
        bob_first = handoff.read(self.plan(judged, self.facts(viewer='carol'), chosen=('bob',))['comment'])
        to_rule = self.plan(judged, self.facts(viewer='carol', handoffs=[bob_first]))
        self.assertEqual([reviewer['login'] for reviewer in to_rule['request']], ['alice'])

    def test_the_authors_pick_covers_only_its_own_domains(self):
        judged = verdict(decision('D1', 'packages/billing/rpc.ts:12'))
        drafted = self.plan(judged, self.facts(viewer='carol', engaged=['alice']), chosen=('dave',), with_suggested=True)
        self.assertEqual((drafted['uncovered'], drafted['request']),
                         (['billing'], [{'login': 'dave', 'role': 'chosen', 'domains': []}]))

    def test_when_reviewers_names_only_the_author_the_handoff_says_nobody_was_asked(self):
        lonely = self.plan(verdict(decision('D1', 'packages/auth/a.ts:1')), self.facts(author='dave', rules=reviewers.parse(
            '## auth\n/packages/auth/ @dave\n')))
        self.assertEqual((lonely['post'], lonely['why'], lonely['request']), (True, 'nobody to ask', []))
        self.assertIn("- Nobody to ask: REVIEWERS names no one here but the PR's author", lonely['comment'])
        self.assertIn('· asking: nobody\n', lonely['comment'])
        # Someone else is named, but they're already asked and away: nobody is available, which
        # isn't the same as REVIEWERS naming nobody.
        gone = self.plan(verdict(decision('D1', 'packages/auth/a.ts:1')), self.facts(
            author='dave', engaged=['bob'], standing=standing(away={'bob'}),
            rules=reviewers.parse('## auth\n/packages/auth/ @dave @bob\n')))
        self.assertIn("- Nobody available: everyone REVIEWERS names but the PR's author is away", gone['comment'])
        self.assertNotIn('Nobody to ask', gone['comment'])

    def test_a_base_without_reviewers_or_a_moved_head_or_base_hands_off_nothing(self):
        judged = verdict(decision('D1', 'packages/billing/rpc.ts:12'))
        self.assertEqual(self.plan(judged, self.facts(rules=None))['post'], False)
        with self.assertRaisesRegex(ValueError, 'but the head is'):
            self.plan(judged, self.facts(head='c' * 40))
        with self.assertRaisesRegex(ValueError, 'not the one the gates judged'):
            self.plan(judged, same_diff=False)

    def test_the_block_names_who_holds_the_main_area(self):
        def main(judged, facts=None, **options):
            return handoff.read(self.plan(judged, facts, **options)['comment'])['main']
        billing = verdict(decision('D1', 'packages/billing/rpc.ts:12'), decision('D2', 'packages/billing/a.ts:3'),
                          decision('D3', 'packages/auth/b.ts:3'))
        # The winner requested for it, or its P2 already asked, which the pick keeps.
        self.assertEqual(main(billing), 'alice')
        self.assertEqual(main(billing, self.facts(engaged=['bob'])), 'bob')
        # Someone already asked who wins it, as a kept record.
        self.assertEqual(main(verdict(decision('D1', 'packages/billing/rpc.ts:12'), decision('D2', 'packages/auth/b.ts:3')),
                              self.facts(engaged=['bob'], standing=standing(away={'alice', 'dave'}))), 'bob')
        # An earlier handoff's pick for it, still asked.
        first = handoff.read(self.plan(billing, self.facts(standing=standing(alice=4, bob=4)))['comment'])
        self.assertEqual(main(billing, self.facts(standing=standing(alice=4, bob=4), handoffs=[first], engaged=['dave'])), 'dave')
        # The author's pick when it covers it, and nobody when it doesn't.
        self.assertEqual(main(billing, self.facts(viewer='carol'), chosen=('bob',)), 'bob')
        self.assertIsNone(main(billing, self.facts(viewer='carol'), chosen=('dave',)))
        # No decision in an area: no main area.
        self.assertIsNone(main(verdict(decision('D1', 'docs/adr/1.md:1')), self.facts(changed=['docs/adr/1.md'])))

    def test_a_second_opinion_that_did_not_run_asks_so_that_agree_means_nothing_is_wrong(self):
        block = handoff.read(self.plan(verdict(decision('D1', 'packages/billing/rpc.ts:12')),
                                       no_second_opinion='timed out')['comment'])
        self.assertEqual(block['decisions'][-1]['ask'],
                         'Review the whole PR in its place: did you find nothing here wrong or risky?')

    def test_no_text_in_a_decision_can_close_the_block(self):
        drafted = self.plan(verdict(decision('D1', 'packages/billing/rpc.ts:12', text='Stop at --> and <!-- here')))
        self.assertEqual(handoff.read(drafted['comment'])['decisions'][0]['decision'], 'Stop at --> and <!-- here')
        self.assertIsNone(handoff.read(drafted['comment'].replace('addystack-handoff:v1', 'addystack-handoff:v2')))


class Send(unittest.TestCase):
    def test_the_comment_goes_out_before_the_request_and_nothing_new_writes_nothing(self):
        writes = []
        def github(command, number, *arguments):
            writes.append((command, [pathlib.Path(argument).read_text() if command == 'comment' else argument
                                     for argument in arguments]))
            return 'https://github.com/o/r/pull/7#issuecomment-1\n'
        request = [{'login': 'alice', 'role': 'P1', 'domains': ['billing']}]
        self.assertEqual(handoff.send(7, {'post': True, 'comment': 'hand off', 'request': request}, github),
                         {'comment': 'https://github.com/o/r/pull/7#issuecomment-1', 'requested': ['alice']})
        self.assertEqual(writes, [('comment', ['hand off']), ('request', ['alice'])])
        writes.clear()
        self.assertEqual(handoff.send(7, {'post': False, 'comment': '', 'request': []}, github),
                         {'comment': None, 'requested': []})
        self.assertEqual(writes, [])


class Facts(unittest.TestCase):
    def test_only_its_own_handoffs_count_and_people_already_asked_exclude_the_author(self):
        unreadable = 'A comment without a handoff block.'
        block = '<!-- addystack-handoff:v1\n' + json.dumps({'decisions': [], 'reviewers': []}) + '\n-->'
        answers = {
            'contents': None,
            'requested_reviewers': 'alice\n',
            'reviews': '\n'.join(json.dumps(review) for review in (
                {'type': 'User', 'login': 'carol', 'state': 'APPROVED', 'commit_id': HEAD},
                {'type': 'User', 'login': 'bob', 'state': 'COMMENTED', 'commit_id': HEAD},
                # A review of an earlier head, one dismissed at this head, and an App's: none counts.
                {'type': 'User', 'login': 'dave', 'state': 'APPROVED', 'commit_id': BASE},
                {'type': 'User', 'login': 'erin', 'state': 'DISMISSED', 'commit_id': HEAD},
                {'type': 'Bot', 'login': 'reviewer-app[bot]', 'state': 'COMMENTED', 'commit_id': HEAD})),
            'comments': '\n'.join(json.dumps({'login': login, 'app': login.endswith('[bot]'), 'body': body}) for login, body in
                                  (('carol', block), ('reviewer-app[bot]', block), ('reviewer-app[bot]', unreadable))),
            'files': 'packages/billing/a.ts\n',
            # Last: every other path of this PR starts with it.
            'pulls/7': json.dumps({'user': {'login': 'carol'}, 'body': None, 'base': {'sha': BASE}, 'head': {'sha': HEAD}})}
        def gh(*arguments, missing_ok=False):
            path = next(argument for argument in arguments if argument.startswith('repos/'))
            return next(answer for name, answer in answers.items() if name in path.split('/', 3)[-1])
        with patch.object(handoff, '_gh', gh), patch.object(handoff, 'github', lambda command: 'reviewer-app[bot]\n'):
            facts = handoff._facts(7)
        self.assertEqual((facts['author'], facts['rules'], facts['standing'], facts['engaged']),
                         ('carol', None, None, ['alice', 'bob']))
        self.assertEqual(len(facts['handoffs']), 1, "the author's handoff doesn't stand in for the App's own")

    def test_the_load_read_leaves_out_this_prs_own_asks(self):
        answers = {
            'contents': 'priority: 3 2 1\nopen ask: 1\nshare: 10\nreuse: 1\nshare since: 2026-12-01\n\n'
                        '## billing\n/packages/billing/ @alice @bob\n',
            'requested_reviewers': '', 'reviews': '', 'comments': '', 'files': '', 'timeline': '',
            'pulls/7': json.dumps({'user': {'login': 'carol'}, 'body': None, 'base': {'sha': BASE}, 'head': {'sha': HEAD}})}
        def gh(*arguments, missing_ok=False):
            path = next(argument for argument in arguments if argument.startswith('repos/'))
            return next(answer for name, answer in answers.items() if name in path.split('/', 3)[-1])
        reads = []
        def read(logins, share_since, now, gh, pr):
            reads.append(pr)
            return {}
        with patch.object(handoff, '_gh', gh), patch.object(handoff, 'github', lambda command: 'reviewer-app[bot]\n'), \
             patch.object(handoff.standing, 'read', read):
            handoff._facts(7)
        self.assertEqual(reads, [7], 'the PR being handed off is the one whose asks are left out')


    def test_someone_whose_request_was_removed_is_left_out_until_requested_again(self):
        events = [{'event': 'review_requested', 'login': 'alice'}, {'event': 'review_requested', 'login': 'Bob'},
                  {'event': 'review_request_removed', 'login': 'bob'},
                  {'event': 'review_request_removed', 'login': 'dave'}, {'event': 'review_requested', 'login': 'dave'}]
        self.assertEqual(handoff._removed(events), {'bob'})
        self.assertEqual(handoff._removed([]), set())
        reviewers_file = 'priority: 3 2 1\nopen ask: 1\nshare: 10\nreuse: 2\nshare since: 2026-12-01\n## billing\n/packages/billing/ @alice @bob\n## auth\n/packages/auth/ @dave\n'
        answers = {
            'contents': reviewers_file,
            'requested_reviewers': 'dave\n',
            'reviews': '',
            'timeline': '\n'.join(json.dumps(event) for event in events),
            'comments': '',
            'files': 'packages/billing/a.ts\n',
            'pulls/7': json.dumps({'user': {'login': 'carol'}, 'body': None, 'base': {'sha': BASE}, 'head': {'sha': HEAD}})}
        def gh(*arguments, missing_ok=False):
            path = next(argument for argument in arguments if argument.startswith('repos/'))
            return next(answer for name, answer in answers.items() if name in path.split('/', 3)[-1])
        fresh = lambda logins, *rest: {login.lower(): {'asks': 0, 'share': 0.0, 'away': None} for login in logins}
        with patch.object(handoff, '_gh', gh), patch.object(handoff, 'github', lambda command: 'reviewer-app[bot]\n'), \
                patch.object(handoff.standing, 'read', fresh):
            facts = handoff._facts(7)
        # bob's request was removed: left out, with why. dave was removed, then requested again: back in.
        self.assertEqual({login: entry['away'] for login, entry in facts['standing'].items()},
                         {'alice': None, 'bob': 'request removed from this PR', 'dave': None})
        drafted = Plan().plan(verdict(decision('D1', 'packages/billing/rpc.ts:12')),
                              {**facts, 'engaged': [], 'body': '**Gated:** skipped by author'})
        self.assertEqual([reviewer['login'] for reviewer in drafted['request']], ['alice'])
        self.assertIn('- Not asked: `bob` (request removed from this PR)', drafted['comment'])
        # A removed request for someone REVIEWERS doesn't name changes nothing.
        answers['timeline'] += '\n' + json.dumps({'event': 'review_request_removed', 'login': 'zed'})
        with patch.object(handoff, '_gh', gh), patch.object(handoff, 'github', lambda command: 'reviewer-app[bot]\n'), \
                patch.object(handoff.standing, 'read', fresh):
            self.assertNotIn('zed', handoff._facts(7)['standing'])


class Mine(unittest.TestCase):
    """mine() reads the App's last handoff, REVIEWERS at that handoff's base, and who is requested now."""
    OLD_BASE = 'c' * 40

    def handoff_comment(self, main, *decisions):
        block = {'pr': 7, 'base': self.OLD_BASE, 'head': HEAD, 'main': main, 'decisions': list(decisions),
                 'reviewers': [], 'engaged': []}
        return 'Needs a human\n<!-- addystack-handoff:v1\n' + json.dumps(block) + '\n-->\n'

    def mine(self, login, comments):
        answers = {
            'comments': '\n'.join(json.dumps({'login': by, 'app': by.endswith('[bot]'), 'body': body}) for by, body in comments),
            'contents': '## billing\n/packages/billing/ @alice @bob\n\n## auth\n/packages/auth/ @Dave\n',
            'requested_reviewers': 'alice\ndave\ncarol\n',
            'reviews': '\n'.join(json.dumps(review) for review in (
                {'type': 'User', 'login': 'bob', 'state': 'COMMENTED', 'commit_id': HEAD},
                {'type': 'User', 'login': 'erin', 'state': 'DISMISSED', 'commit_id': HEAD})),
            'pulls/7': json.dumps({'user': {'login': 'carol'}, 'body': None, 'base': {'sha': BASE}, 'head': {'sha': HEAD}})}
        def gh(*arguments, missing_ok=False):
            path = next(argument for argument in arguments if argument.startswith('repos/'))
            # REVIEWERS as the handoff judged it, at its base, not the PR's base now.
            if 'contents' in path and not path.endswith(f'ref={self.OLD_BASE}'):
                raise AssertionError(f'REVIEWERS read at the wrong commit: {path}')
            return next(answer for name, answer in answers.items() if name in path.split('/', 3)[-1])
        def write(*arguments):
            raise AssertionError(f'mine() only reads, but ran github.sh {arguments}')
        with patch.object(handoff, '_gh', gh), patch.object(handoff, 'github', write):
            return [entry['key'] for entry in handoff.mine(7, login)]

    def entry(self, key, domain, code):
        return {'key': key, 'id': key.split(':')[0], 'gate': 'interface', 'decision': 'd', 'ask': 'a', 'why': 'w',
                'code': code, 'domain': domain}

    def test_each_engaged_reviewer_gets_their_own_decisions_from_the_apps_last_handoff(self):
        decisions = (self.entry('D1:interface', 'billing', 'packages/billing/rpc.ts:12'),
                     self.entry('D2:interface', 'auth', 'packages/auth/b.ts:3'),
                     {**self.entry('second-opinion', 'billing', ''), 'id': None, 'gate': None})
        comments = [('reviewer-app[bot]', self.handoff_comment('dave', decisions[0])),
                    ('carol', self.handoff_comment('carol', *decisions)),
                    ('reviewer-app[bot]', self.handoff_comment('alice', *decisions))]
        # alice is billing's P1 and holds the main area, so alice takes billing and the second opinion.
        self.assertEqual(self.mine('alice', comments), ['D1:interface', 'second-opinion'])
        self.assertEqual(self.mine('DAVE', comments), ['D2:interface'])
        # Only a live request counts: bob's earlier comment review prompts nobody to answer, so bob
        # isn't requested and gets every decision, as does erin, whose review was dismissed.
        self.assertEqual(self.mine('bob', comments), ['D1:interface', 'D2:interface', 'second-opinion'])
        self.assertEqual(self.mine('erin', comments), ['D1:interface', 'D2:interface', 'second-opinion'])

    def test_two_entries_with_one_key_are_shared_each_on_its_own(self):
        billing = self.entry('D1:interface', 'billing', 'packages/billing/rpc.ts:12')
        auth = self.entry('D1:interface', 'auth', 'packages/auth/b.ts:3')
        comments = [('reviewer-app[bot]', self.handoff_comment('alice', billing, auth))]
        self.assertEqual([entry for entry in self.mine('alice', comments)], ['D1:interface'])
        self.assertEqual([entry for entry in self.mine('dave', comments)], ['D1:interface'])

    def test_without_an_app_handoff_it_gives_nothing(self):
        self.assertEqual(self.mine('alice', [('carol', self.handoff_comment('alice', self.entry(
            'D1:interface', 'billing', 'packages/billing/rpc.ts:12')))]), [])
        self.assertEqual(self.mine('alice', []), [])

    def test_the_cli_prints_them_as_one_json_array(self):
        printed = io.StringIO()
        with patch.object(handoff, 'mine', lambda number, login: [{'key': f'D1:{login}:{number}'}]), redirect_stdout(printed):
            self.assertEqual(handoff.main(['7', '--for', 'alice']), 0)
        self.assertEqual(json.loads(printed.getvalue()), [{'key': 'D1:alice:7'}])


if __name__ == '__main__':
    unittest.main()
