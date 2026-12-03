"""handoff.py against GitHub as `_facts` would read it: which decisions the author's Gated line
sends to whom, when a handoff posts, whom it requests or removes, what the reviewing agent
reads in it, and which decisions `--for` gives a reviewer."""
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

HEAD, BASE, OLD_HEAD = 'a' * 40, 'b' * 40, 'c' * 40
RULES = reviewers.parse('## billing\n/packages/billing/ @alice @bob\n\n## auth\n/packages/auth/ @dave\n')
DISCLOSURE = '<sub>`AGENT`</sub><br>'


def decision(id_, code, gate='interface', text='Add a totals RPC'):
    return {'id': id_, 'decision': text, 'code': code, 'gate': gate, 'why': 'a new public RPC shape',
            'ask': 'Should totals be a public RPC?'}


def verdict(*decisions):
    return {'pr': 7, 'base': BASE, 'head': HEAD, 'decisions': list(decisions), 'sensitive': []}


D1 = decision('D1', 'packages/billing/a.ts:3', 'pattern', 'Round totals half-up')
D4 = decision('D4', 'packages/billing/rpc.ts:12')
D5 = decision('D5', 'packages/auth/b.ts:9', 'one-way-door', 'Drop the legacy token table')
SENT = '**Gated.** D1 mine · D4 review requested from `@leo` · D5 review requested from @casper'
# The PR body's Decisions table, which every gated decision needs a row in.
TABLE = '| # | Decision |\n|---|---|\n| D1 | Round totals |\n| D4 | Totals RPC |\n| D5 | Drop the token table |\n\n'


class Plan(unittest.TestCase):
    def facts(self, body=SENT, **changes):
        return {'viewer': 'carol', 'author': 'carol', 'body': TABLE + body, 'base': BASE, 'head': HEAD, 'rules': RULES,
                'changed': ['packages/billing/a.ts', 'packages/billing/rpc.ts', 'packages/auth/b.ts'],
                'requested': [], 'handoffs': [], **changes}

    def plan(self, judged=None, facts=None):
        with patch.object(handoff, '_facts', lambda number: facts or self.facts()), \
                patch.object(handoff.gates, 'same_diff', lambda judged_base, base, head: True), \
                patch.object(handoff.gates, 'lockfiles', lambda base, head, cwd='.': []):
            return handoff.plan(7, judged or verdict(D1, D4, D5), DISCLOSURE)

    def earlier(self, body=SENT, head=HEAD, judged=None):
        """The author's last handoff block, as _facts reads it."""
        return handoff.read(self.plan(judged, self.facts(body, head=head))['comment'])

    def test_a_first_handoff_sends_each_decision_to_whom_the_gated_line_names(self):
        drafted = self.plan()
        self.assertEqual((drafted['post'], drafted['why'], drafted['request'], drafted['remove']),
                         (True, 'first handoff', ['leo', 'casper'], []))
        comment = drafted['comment']
        self.assertTrue(comment.startswith(DISCLOSURE + '\n**Needs a human** · 2 decisions at `aaaaaaa` · '
                                                        'asking: `leo`, `casper`\n'))
        self.assertNotIn('@leo', comment)
        for line in ('### D4 · architectural or interface decision', '- **Decide:** Should totals be a public RPC?',
                     '- **Why a human:** a new public RPC shape', '- **Code:** `packages/billing/rpc.ts:12`',
                     '- **Domain:** `billing` · alice, bob', '- **Reviewer:** `leo`', '### D5 · one-way door',
                     '- **Reviewer:** `casper`'):
            self.assertIn(line, comment)
        # D1's verdict asks for no review, so it isn't sent.
        self.assertNotIn('### D1', comment)
        block = handoff.read(comment)
        self.assertEqual((block['pr'], block['head'], block['base'], block['by']), (7, HEAD, BASE, 'carol'))
        self.assertEqual([(entry['key'], entry['domain'], entry['reviewers']) for entry in block['decisions']],
                         [('D4:interface', 'billing', ['leo']), ('D5:one-way-door', 'auth', ['casper'])])
        self.assertEqual(set(block), {'pr', 'base', 'head', 'by', 'decisions'})

    def test_review_requested_without_a_login_goes_to_the_areas_suggestion(self):
        body = '**Gated.** D1 mine · D4 review requested · D5 review requested from @casper'
        self.assertEqual(self.plan(facts=self.facts(body))['decisions'][0]['reviewers'], ['alice'])
        self.assertEqual(self.plan(facts=self.facts(body, author='alice', viewer='alice'))['decisions'][0]['reviewers'],
                         ['bob'])
        # The colon form sends every gated decision.
        everything = self.plan(facts=self.facts('**Gated:** review requested from @leo'))
        self.assertEqual([entry['reviewers'] for entry in everything['decisions']], [['leo'], ['leo'], ['leo']])

    def test_a_verdict_sends_an_ungated_decision_it_names_with_its_decision_as_its_ask(self):
        # DEV-4326 verify-work: a range over a folded row asked for review on D2, which the handoff
        # never sent, so ready-gate waited on it forever. The author's call is final.
        folded = {'id': 'D2', 'decision': 'Round the export the same way', 'code': 'packages/billing/b.ts:2',
                  'gate': None, 'why': 'part of D1'}
        ranged = self.plan(verdict(D1, folded, D4, D5), self.facts('**Gated.** D1–D2 review requested from @leo · D4, D5 mine'))
        self.assertEqual([(entry['id'], entry['reviewers'], entry['ask']) for entry in ranged['decisions']],
                         [('D1', ['leo'], 'Should totals be a public RPC?'), ('D2', ['leo'], 'Round the export the same way')])
        self.assertIn("### D2 · no gate; the author's verdict sends it", ranged['comment'])
        self.assertEqual(ranged['request'], ['leo'])
        lone = {'id': 'D3', 'decision': 'Reuse the export query', 'code': 'packages/billing/q.ts:4', 'gate': None,
                'why': 'follows packages/billing/r.ts:9'}
        alone = self.plan(verdict(D1, lone, D4, D5), self.facts('**Gated.** D1, D4, D5 mine · D3 review requested from @leo'))
        self.assertEqual([(entry['id'], entry['reviewers']) for entry in alone['decisions']], [('D3', ['leo'])])
        # A colon-form verdict still sends the gated decisions only.
        everything = self.plan(verdict(D1, lone, D4, D5), self.facts('**Gated:** review requested from @leo'))
        self.assertEqual([entry['id'] for entry in everything['decisions']], ['D1', 'D4', 'D5'])

    def test_a_verdict_on_a_d_number_the_gates_never_listed_is_refused(self):
        with self.assertRaisesRegex(ValueError, "D7 isn't in the gates' list; add its entry"):
            self.plan(facts=self.facts(SENT + ' · D7 review requested from @leo'))
        with self.assertRaisesRegex(ValueError, "D7, D8 aren't in the gates' list; add their entries"):
            self.plan(facts=self.facts(SENT + ' · D7, D8 mine'))

    def test_nobody_to_suggest_is_refused_naming_the_decision(self):
        body = '**Gated.** D1 mine · D4 mine · D5 review requested'
        with self.assertRaisesRegex(ValueError, 'D5 asks for review, but names nobody'):
            self.plan(facts=self.facts(body, author='dave', viewer='dave'))
        with self.assertRaisesRegex(ValueError, 'D5 asks for review, but names nobody'):
            self.plan(facts=self.facts(body, rules=None))

    def test_a_verdict_naming_the_author_or_a_missing_verdict_is_refused(self):
        with self.assertRaisesRegex(ValueError, "carol wrote the PR, so can't review it"):
            self.plan(facts=self.facts('**Gated.** D1 mine · D4, D5 review requested from @Carol'))
        with self.assertRaisesRegex(ValueError, 'D5 \\(one-way door\\) has no verdict on the Gated line'):
            self.plan(facts=self.facts('**Gated.** D1 mine · D4 review requested from @leo'))
        # The head the gates judged moved: nothing goes out on an old verdict.
        with self.assertRaisesRegex(ValueError, f'the verdict judged {HEAD}'):
            self.plan(facts=self.facts(head=OLD_HEAD))

    def test_nothing_sent_to_review_hands_off_nothing(self):
        drafted = self.plan(facts=self.facts('**Gated:** skipped by author'))
        self.assertEqual((drafted['post'], drafted['why'], drafted['request'], drafted['comment']),
                         (False, 'no verdict asks for review', [], ''))

    def test_a_verdict_that_only_mentions_a_review_request_sends_nothing(self):
        body = '**Gated.** D1 mine · D4 no review requested from @leo · D5 review requested from @casper'
        drafted = self.plan(facts=self.facts(body))
        self.assertEqual([(entry['id'], entry['reviewers']) for entry in drafted['decisions']], [('D5', ['casper'])])
        self.assertEqual(drafted['request'], ['casper'])

    def test_a_pick_who_reviewed_before_this_ask_is_requested_again(self):
        # Whatever leo's earlier reviews, a first handoff asks each person it names.
        self.assertEqual(self.plan()['request'], ['leo', 'casper'])
        # Also when an earlier handoff sent D4 to someone else: leo's own decisions changed.
        reassigned = self.earlier(SENT.replace('`@leo`', '@ann'))
        drafted = self.plan(facts=self.facts(handoffs=[reassigned], requested=['casper']))
        self.assertEqual((drafted['post'], drafted['request']), (True, ['leo']))

    def test_someone_whose_decisions_are_unchanged_is_never_asked_again(self):
        # DEV-4326 review: a request timed in the same second as the comment, or a review since,
        # was read as no request. Only the decisions now decide: unchanged, nobody is asked.
        last = self.earlier()
        for requested in ([], ['leo', 'casper'], ['leo'], ['casper']):
            with self.subTest(requested=requested):
                rerun = self.plan(facts=self.facts(handoffs=[last], requested=requested))
                self.assertEqual((rerun['post'], rerun['why'], rerun['request'], rerun['remove']),
                                 (False, 'nothing new', [], []))

    def test_a_reworded_decision_with_the_same_id_posts_and_asks_its_reviewer_again(self):
        last = self.earlier()
        reworded = verdict(D1, {**D4, 'decision': 'Expose totals over RPC'}, D5)
        drafted = self.plan(reworded, self.facts(handoffs=[last]))
        self.assertEqual((drafted['post'], drafted['why'], drafted['request']), (True, 'decisions changed', ['leo']))
        self.assertIn('- **Decision:** Expose totals over RPC', drafted['comment'])
        asked = self.plan({**reworded, 'decisions': [D1, {**D4, 'ask': 'Is a public RPC right?'}, D5]},
                          self.facts(handoffs=[last]))
        self.assertEqual((asked['post'], asked['request']), (True, ['leo']))
        # A corrected code anchor or why is a change too: the reviewer walks what the author sent.
        for corrected in ({**D4, 'code': 'packages/billing/rpc.ts:40'}, {**D4, 'why': 'a corrected rationale'}):
            with self.subTest(corrected=corrected):
                fixed = self.plan(verdict(D1, corrected, D5), self.facts(handoffs=[last]))
                self.assertEqual((fixed['post'], fixed['request']), (True, ['leo']))

    def test_adding_a_co_reviewer_asks_only_them(self):
        # DEV-4326 review: a reviewer list that changed counted as a change to everyone on it, so
        # adding ann to leo's unchanged D4 removed and requested leo again.
        last = self.earlier()
        both = '**Gated.** D1 mine · D4 review requested from @leo and @ann · D5 review requested from @casper'
        drafted = self.plan(facts=self.facts(both, handoffs=[last], requested=['leo', 'casper']))
        self.assertEqual((drafted['post'], drafted['request'], drafted['remove']), (True, ['ann'], []))
        self.assertEqual(handoff.read(drafted['comment'])['decisions'][0]['reviewers'], ['leo', 'ann'])
        # A change to the decision itself still asks both again.
        changed = self.plan(verdict(D1, {**D4, 'ask': 'Is a public RPC right?'}, D5),
                            self.facts(both, handoffs=[last], requested=['leo', 'casper']))
        self.assertEqual((changed['request'], changed['remove']), (['leo', 'ann'], ['leo']))

    def test_a_live_reviewer_whose_decisions_changed_is_removed_and_requested_again_at_any_head(self):
        both = '**Gated.** D1 mine · D4, D5 review requested from `@leo`'
        last = self.earlier(both)
        drafted = self.plan(facts=self.facts(SENT, handoffs=[last], requested=['leo']))
        self.assertEqual((drafted['post'], drafted['remove'], drafted['request']), (True, ['leo'], ['leo', 'casper']))
        # After a push too: the walk their live request opened still holds the old decisions.
        pushed = self.plan(facts=self.facts(SENT, handoffs=[self.earlier(both, OLD_HEAD, verdict(D1, D4, D5) | {'head': OLD_HEAD})],
                                            requested=['leo']))
        self.assertEqual((pushed['remove'], pushed['request']), (['leo'], ['leo', 'casper']))

    def test_someone_the_last_handoff_sent_decisions_to_and_this_one_does_not_loses_their_request(self):
        last = self.earlier()
        moved = '**Gated.** D1 mine · D4, D5 review requested from @casper'
        drafted = self.plan(facts=self.facts(moved, handoffs=[last], requested=['leo', 'casper']))
        self.assertEqual((drafted['post'], drafted['remove'], drafted['request']), (True, ['casper', 'leo'], ['casper']))
        # leo's request is already gone: nothing to remove.
        gone = self.plan(facts=self.facts(moved, handoffs=[last], requested=['casper']))
        self.assertEqual((gone['remove'], gone['request']), (['casper'], ['casper']))

    def test_skipped_by_author_after_a_handoff_removes_both_requests_and_posts(self):
        # DEV-4326 review: once no verdict asked for review, the handoff never ran again, so the
        # requests it made kept holding the merge.
        last = self.earlier()
        skipped = self.plan(facts=self.facts('**Gated:** skipped by author', handoffs=[last], requested=['leo', 'casper']))
        self.assertEqual((skipped['post'], skipped['why'], skipped['remove'], skipped['request']),
                         (True, 'decisions changed', ['leo', 'casper'], []))
        self.assertEqual(handoff.read(skipped['comment'])['decisions'], [])
        self.assertIn('**Needs a human** · 0 decisions at `aaaaaaa` · asking: nobody', skipped['comment'])

    def test_a_send_that_stops_partway_is_finished_by_the_next_plan(self):
        # The comment posts last, so until it does the author's last handoff is the old one.
        last = self.earlier('**Gated.** D1 mine · D4, D5 review requested from `@leo`')
        planned = self.plan(facts=self.facts(SENT, handoffs=[last], requested=['leo']))
        self.assertEqual((planned['post'], planned['remove'], planned['request']), (True, ['leo'], ['leo', 'casper']))
        # Stopped after the removal: nobody is requested, and the plan asks both.
        unrequested = self.plan(facts=self.facts(SENT, handoffs=[last]))
        self.assertEqual((unrequested['post'], unrequested['remove'], unrequested['request']),
                         (True, [], ['leo', 'casper']))
        # Stopped after the requests, or at the comment: both are live, so each is asked afresh.
        requested = self.plan(facts=self.facts(SENT, handoffs=[last], requested=['leo', 'casper']))
        self.assertEqual((requested['post'], requested['remove'], requested['request']),
                         (True, ['leo', 'casper'], ['leo', 'casper']))
        # Once the comment posts, nothing is left to send.
        done = self.plan(facts=self.facts(SENT, handoffs=[last, handoff.read(planned['comment'])],
                                          requested=['leo', 'casper']))
        self.assertEqual((done['post'], done['remove'], done['request']), (False, [], []))

    def test_no_text_in_a_decision_can_close_the_block_and_a_v1_block_is_not_read(self):
        drafted = self.plan(verdict(D1, {**D4, 'decision': 'Stop at --> and <!-- here'}, D5))
        self.assertEqual(handoff.read(drafted['comment'])['decisions'][0]['decision'], 'Stop at --> and <!-- here')
        self.assertIsNone(handoff.read(drafted['comment'].replace('addystack-handoff:v2', 'addystack-handoff:v1')))
        self.assertIsNone(handoff.read('<!-- addystack-handoff:v1\n{"decisions": [], "reviewers": []}\n-->'))


class Send(unittest.TestCase):
    def send(self, plan, viewer='carol'):
        writes = []
        def github(command, *arguments):
            if command == 'viewer':
                return viewer + '\n'
            writes.append((command, [pathlib.Path(argument).read_text() if command == 'comment' else argument
                                     for argument in arguments[1:]]))
            return 'https://github.com/o/r/pull/7#issuecomment-1\n'
        pr = json.dumps({'user': {'login': 'carol'}})
        with patch.object(handoff, '_gh', lambda *arguments, **options: pr):
            return handoff.send(7, plan, github), writes

    def test_removals_go_out_then_requests_then_the_comment(self):
        sent, writes = self.send({'post': True, 'comment': 'hand off', 'remove': ['leo'], 'request': ['leo', 'casper']})
        self.assertEqual(sent, {'comment': 'https://github.com/o/r/pull/7#issuecomment-1', 'requested': ['leo', 'casper'],
                                'removed': ['leo']})
        self.assertEqual(writes, [('unrequest', ['leo']), ('request', ['leo', 'casper']), ('comment', ['hand off'])])
        sent, writes = self.send({'post': False, 'comment': '', 'remove': [], 'request': []}, viewer='Carol')
        self.assertEqual((sent, writes), ({'comment': None, 'requested': [], 'removed': []}, []))

    def test_only_the_prs_author_sends_it(self):
        with self.assertRaisesRegex(ValueError, "only the PR's author, carol, sends its handoff; this is frankie\\[bot\\]"):
            self.send({'post': True, 'comment': 'hand off', 'remove': [], 'request': ['leo']}, viewer='frankie[bot]')


def gh_answering(answers):
    """A `_gh` that answers each read by the first name in answers its path holds."""
    def gh(*arguments, missing_ok=False):
        path = next(argument for argument in arguments if argument.startswith('repos/'))
        return next(answer for name, answer in answers.items() if name in path.split('/', 3)[-1])
    return gh


def comment(by, block, version=2):
    return json.dumps({'login': by, 'body': f'Needs a human\n<!-- addystack-handoff:v{version}\n'
                                            + json.dumps(block) + '\n-->\n'})


class Facts(unittest.TestCase):
    def test_only_the_prs_authors_handoffs_count(self):
        mine = {'pr': 7, 'base': BASE, 'head': HEAD, 'by': 'carol', 'decisions': []}
        answers = {
            'contents': None,
            'requested_reviewers': 'leo\n',
            'comments': '\n'.join((comment('carol', mine), comment('frankie[bot]', {**mine, 'by': 'carol'}),
                                   comment('carol', {**mine, 'head': OLD_HEAD}, version=1),
                                   json.dumps({'login': 'carol', 'body': 'No block here.'}))),
            'files': 'packages/billing/a.ts\n',
            # Last: every other path of this PR starts with it.
            'pulls/7': json.dumps({'user': {'login': 'carol'}, 'body': None, 'base': {'sha': BASE}, 'head': {'sha': HEAD}})}
        with patch.object(handoff, '_gh', gh_answering(answers)), patch.object(handoff, 'github', lambda command: 'carol\n'):
            facts = handoff._facts(7)
        self.assertEqual((facts['author'], facts['viewer'], facts['rules'], facts['requested'], facts['changed']),
                         ('carol', 'carol', None, ['leo'], ['packages/billing/a.ts']))
        # The App's comment says `by: carol`, but only a comment the author wrote counts; a v1 block isn't read.
        self.assertEqual(facts['handoffs'], [mine])


class Mine(unittest.TestCase):
    """mine() reads the PR author's last v2 handoff, and gives a login only what it sends them."""
    OLD_BASE = 'd' * 40

    def entry(self, key, domain, *logins):
        return {'key': key, 'id': key.split(':')[0], 'gate': 'interface', 'decision': 'd', 'ask': 'a', 'why': 'w',
                'code': 'x.ts:1', 'domain': domain, 'reviewers': list(logins)}

    def mine(self, login, comments):
        answers = {'comments': '\n'.join(comments), 'pulls/7': json.dumps({'user': {'login': 'carol'}})}
        gh = gh_answering(answers)
        def write(*arguments):
            raise AssertionError(f'mine() only reads, but ran github.sh {arguments}')
        with patch.object(handoff, '_gh', gh), patch.object(handoff, 'github', write):
            found = handoff.mine(7, login)
        return found if found is None else [entry['key'] for entry in found]

    def block(self, *decisions):
        return {'pr': 7, 'base': self.OLD_BASE, 'head': HEAD, 'by': 'carol', 'decisions': list(decisions)}

    def test_each_reviewer_gets_only_the_decisions_sent_to_them(self):
        d4, d5 = self.entry('D4:interface', 'billing', 'leo'), self.entry('D5:interface', 'auth', 'casper')
        comments = [comment('carol', self.block(self.entry('D4:interface', 'billing', 'casper'))),
                    comment('carol', self.block(d4, d5))]
        self.assertEqual(self.mine('leo', comments), ['D4:interface'])
        self.assertEqual(self.mine('CASPER', comments), ['D5:interface'])

    def test_someone_named_on_none_gets_nothing_even_in_their_area(self):
        comments = [comment('carol', self.block(self.entry('D4:interface', 'billing', 'leo'),
                                                self.entry('D5:interface', 'auth', 'casper')))]
        self.assertEqual(self.mine('dave', comments), [])
        # Reassigned from leo to casper: the old block named leo, the last one doesn't.
        moved = comments + [comment('carol', self.block(self.entry('D4:interface', 'billing', 'casper')))]
        self.assertEqual(self.mine('leo', moved), [])
        self.assertEqual(self.mine('casper', moved), ['D4:interface'])

    def test_without_an_author_handoff_it_gives_none(self):
        sent = self.block(self.entry('D4:interface', 'billing', 'leo'))
        self.assertIsNone(self.mine('leo', []))
        self.assertIsNone(self.mine('leo', [comment('frankie[bot]', sent), comment('leo', sent),
                                            comment('carol', sent, version=1)]))

    def test_the_cli_prints_them_as_json_and_none_as_null(self):
        for found, printed in (([{'key': 'D4:interface'}], [{'key': 'D4:interface'}]), (None, None)):
            output = io.StringIO()
            with patch.object(handoff, 'mine', lambda number, login: found), redirect_stdout(output):
                self.assertEqual(handoff.main(['7', '--for', 'leo']), 0)
            self.assertEqual(json.loads(output.getvalue()), printed)


if __name__ == '__main__':
    unittest.main()
