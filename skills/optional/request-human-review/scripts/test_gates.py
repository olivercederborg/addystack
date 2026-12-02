"""gates.py: the GATES.json shape, its coverage of the PR's Decisions table, and the rule an
unattended reviewer follows."""
import io
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import gates  # noqa: E402
import verdicts  # noqa: E402

HEAD, BASE = 'a' * 40, 'b' * 40
BODY = """## Review guide

**Decisions.** D1–D2

| # | Decision | Decided by | Instead of | Assumes | Code |
|---|---|---|---|---|---|
| D1 | Store totals in cents | 🧑 human · plan | floats | — | `db/schema.ts:12` |
| D2 | Reuse the export query | 🤖 agent · build | a new query | — | `export.ts:4` |
"""


def verdict(*decisions, sensitive=()):
    return {'pr': 7, 'base': BASE, 'head': HEAD, 'decisions': list(decisions), 'sensitive': list(sensitive)}


def decision(id_, gate=None, code='a.ts:1'):
    return {'id': id_, 'decision': f'{id_ or "found"} call', 'code': code, 'gate': gate,
            'why': 'adds a column' if gate else 'follows export.ts:9', **({'ask': 'Keep the column?'} if gate else {})}


class Load(unittest.TestCase):
    def write(self, data):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = pathlib.Path(folder.name) / 'GATES.json'
        path.write_text(json.dumps(data))
        return path

    def test_a_well_formed_verdict_loads(self):
        data = verdict(decision('D1', 'interface'), decision(None), sensitive=[{'area': 'money-movement', 'code': 'pay.ts:3'}])
        self.assertEqual(gates.load(self.write(data)), data)

    def test_every_shape_problem_is_named(self):
        bad = verdict({'id': 'D1', 'decision': '', 'code': 'a.ts:1', 'gate': 'risky', 'why': 'x'},
                      sensitive=[{'area': 'payments', 'code': 'p.ts:1'},
                                 {'area': 'auth', 'code': 'a.ts:2', 'keeps_behavior': 'yes'}])
        bad['head'] = 'abc'
        with self.assertRaises(ValueError) as raised:
            gates.load(self.write(bad))
        for named in ('head is not a full commit SHA', "D1: gate 'risky'", 'D1: decision is empty', 'D1: ask is empty',
                      "'payments'", 'keeps_behavior is true or false'):
            self.assertIn(named, str(raised.exception))
        absent = verdict()
        del absent['sensitive']
        for unlisted in (absent, {**verdict(), 'sensitive': {}}, {**verdict(), 'sensitive': {'area': 'auth', 'code': 'a.ts:1'}}):
            with self.subTest(unlisted.get('sensitive')), self.assertRaises(ValueError) as raised:
                gates.load(self.write(unlisted))
            self.assertIn('sensitive is not a list; use [] for none', str(raised.exception))

    def test_split_is_text_of_one_or_two_lines_or_null(self):
        for split in (None, 'partner writes (D4, D5) apart from the access rules (D6, D21)', 'billing apart\nfrom auth'):
            with self.subTest(split):
                data = {**verdict(), 'split': split}
                self.assertEqual(gates.load(self.write(data)), data)
        self.assertEqual(gates.load(self.write(verdict())), verdict())
        for split in (['billing', 'auth'], 3, {'by': 'area'}, 'one\ntwo\nthree'):
            with self.subTest(split), self.assertRaises(ValueError) as raised:
                gates.load(self.write({**verdict(), 'split': split}))
            self.assertIn('split is one or two lines of text, or null', str(raised.exception))


class Check(unittest.TestCase):
    def test_every_table_row_needs_an_entry_and_the_head_must_be_current(self):
        self.assertEqual(gates.check(verdict(decision('D1', 'interface'), decision('D2')), BODY, HEAD), [])
        self.assertEqual(gates.check(verdict(decision('D1', 'interface'), decision(None)), BODY, BASE),
                         [f'the verdict judged {HEAD}, but the head is {BASE}', 'D2 from the Decisions table has no entry'])

    def test_current_adds_a_changed_diff_only_once_the_verdict_matches_the_pr(self):
        judged = verdict(decision('D1', 'interface'), decision('D2'))
        with patch.object(gates, 'same_diff', lambda judged_base, base, head: False):
            self.assertEqual(gates.current(judged, BODY, BASE, HEAD),
                             [f"the PR's diff against its base is not the one the gates judged from {BASE}; review it again"])
            self.assertEqual(gates.current(judged, BODY, BASE, BASE), [f'the verdict judged {HEAD}, but the head is {BASE}'])
        with patch.object(gates, 'same_diff', lambda judged_base, base, head: True), \
                patch.object(gates, 'lockfiles', lambda base, head, cwd='.': []):
            self.assertEqual(gates.current(judged, BODY, BASE, HEAD), [])
        # A lockfile the PR changes needs a dependencies area, so an empty list can't skip it.
        with patch.object(gates, 'same_diff', lambda judged_base, base, head: True), \
                patch.object(gates, 'lockfiles', lambda base, head, cwd='.': ['apps/web/bun.lock']):
            self.assertEqual(gates.current(judged, BODY, BASE, HEAD),
                             ['apps/web/bun.lock changes dependencies: sensitive needs a dependencies entry'])
            listed = verdict(decision('D1', 'interface'), decision('D2'),
                             sensitive=[{'area': 'dependencies', 'code': 'package.json:12'}])
            self.assertEqual(gates.current(listed, BODY, BASE, HEAD), [])
        # Once the verdict matches the PR, money movement needs its one-way door too.
        sensitive = verdict(decision('D1', 'interface'), decision('D2'), sensitive=[{'area': 'money-movement', 'code': 'pay.ts:3'}])
        with patch.object(gates, 'same_diff', lambda judged_base, base, head: True), \
                patch.object(gates, 'lockfiles', lambda base, head, cwd='.': []):
            self.assertEqual(len(gates.current(sensitive, BODY, BASE, HEAD)), 1)
            self.assertIn('money-movement at pay.ts:3 is a one-way door', gates.current(sensitive, BODY, BASE, HEAD)[0])

    def test_current_asks_a_crowded_verdict_for_a_split(self):
        crowded = verdict(*(decision(f'D{n}', 'interface') for n in range(1, 7)))
        with patch.object(gates, 'same_diff', lambda judged_base, base, head: True), \
                patch.object(gates, 'lockfiles', lambda base, head, cwd='.': []):
            self.assertEqual(gates.current(crowded, '', BASE, HEAD),
                             ['6 decisions need a person: name a direction to split the PR in split'])

    def test_a_pr_without_a_table_needs_only_what_the_diff_shows(self):
        self.assertEqual(gates.check(verdict(), '**Decisions.** N/A', HEAD), [])


class Decide(unittest.TestCase):
    def test_a_held_finding_requests_changes_whatever_else_holds(self):
        for gated in (verdict(), verdict(decision('D1', 'one-way-door'))):
            self.assertEqual(gates.decide(gated, True, 'ran'), 'request-changes')

    def test_a_gate_needs_a_human(self):
        self.assertEqual(gates.decide(verdict(decision('D1', 'product'), decision('D2')), False, 'ran'), 'needs-human')

    def test_with_no_gate_or_held_finding_it_approves(self):
        clear = verdict(decision('D2'), sensitive=[{'area': 'auth', 'code': 'auth.ts:1'}])
        self.assertEqual(gates.decide(clear, False, 'ran'), 'approve')

    def test_a_missing_second_opinion_needs_a_human_only_where_the_pr_is_sensitive_or_gated(self):
        clear = verdict(decision('D2'))
        self.assertEqual(gates.decide(clear, False, 'ran'), 'approve')
        self.assertEqual(gates.decide(clear, False, 'not-needed'), 'approve')
        self.assertEqual(gates.decide(clear, False, 'missing'), 'approve')
        self.assertEqual(gates.decide(clear, True, 'missing'), 'request-changes')
        sensitive = verdict(decision('D2'), sensitive=[{'area': 'dependencies', 'code': 'package.json:4'}])
        self.assertEqual(gates.decide(sensitive, False, 'ran'), 'approve')
        self.assertEqual(gates.decide(sensitive, False, 'missing'), 'needs-human')
        self.assertEqual(gates.decide(verdict(decision('D1', 'pattern')), False, 'missing'), 'needs-human')
        self.assertEqual([gates.second_opinion_needs_human(sensitive, status) for status in gates.SECOND_OPINION],
                         [False, False, True])
        self.assertFalse(gates.second_opinion_needs_human(clear, 'missing'))
        with self.assertRaises(ValueError):
            gates.decide(clear, False, 'skipped')
        text = gates.section(sensitive, 'Codex is not signed in')
        self.assertIn('**Needs a human.** A person approves this PR:', text)
        self.assertIn("- **Second opinion** · the other provider's review didn't run (Codex is not signed in)", text)

    def test_section_names_each_gated_decision_with_its_gate_and_code(self):
        text = gates.section(verdict(decision('D1', 'interface', 'db/schema.ts:12'), decision(None, 'pattern'), decision('D2'),
                                     decision('D3', 'feature-flag', 'flags.ts:9')))
        self.assertIn('- **D1** · architectural or interface decision: D1 call · `db/schema.ts:12` · adds a column', text)
        self.assertIn('- **Not in the Decisions table** · new or changed pattern: found call', text)
        self.assertIn('- **D3** · feature flag change: D3 call · `flags.ts:9`', text)
        self.assertNotIn('D2', text)

    def test_section_is_empty_with_nothing_gated_and_no_split(self):
        self.assertEqual(gates.section(verdict(decision('D2'))), '')
        self.assertEqual(gates.section({**verdict(decision('D2')), 'split': None}), '')

    def test_a_split_is_its_own_paragraph_after_any_needs_a_human_block(self):
        split = 'partner writes (D4, D5) apart from\n- the access rules (D6, D21)'
        self.assertEqual(gates.section({**verdict(decision('D2')), 'split': split}),
                         '**Consider splitting.** partner writes (D4, D5) apart from - the access rules (D6, D21)\n')
        text = gates.section({**verdict(decision('D1', 'interface')), 'split': split})
        block, paragraph = text.split('\n\n**Consider splitting.** ')
        self.assertTrue(block.startswith('**Needs a human.** These decisions'))
        self.assertTrue(block.endswith('- **D1** · architectural or interface decision: D1 call · `a.ts:1` · adds a column'))
        self.assertEqual(paragraph, 'partner writes (D4, D5) apart from - the access rules (D6, D21)\n')


class Crowded(unittest.TestCase):
    def test_more_than_split_over_gated_decisions_need_a_split(self):
        five = [decision(f'D{n}', 'pattern') for n in range(1, 6)]
        self.assertEqual(gates.crowded(verdict(*five, decision('D9'))), [])
        six = verdict(*five, decision('D6', 'product'))
        self.assertEqual(gates.crowded(six), ['6 decisions need a person: name a direction to split the PR in split'])
        self.assertEqual(gates.crowded({**six, 'split': '  '}), gates.crowded(six))
        self.assertEqual(gates.crowded({**six, 'split': 'D1-D3 apart from D4-D6'}), [])


def money_door(code):
    return (f'money-movement at {code} is a one-way door: it needs a one-way-door decision at that code, never '
            'folded into another; if the change there only moves the code and keeps what it does, with no job the old '
            'code queued left to run again or both dedupe on the same key, set keeps_behavior to true instead')


class MoneyMovement(unittest.TestCase):
    """Money movement whose change alters what that code does is a one-way door in every
    repository, even when it follows a pattern: no PR template or list of words decides it."""

    def test_money_movement_that_follows_a_pattern_needs_a_one_way_door(self):
        paying = verdict(decision(None, code='pay.ts:3'), sensitive=[{'area': 'money-movement', 'code': 'pay.ts:3'}])
        self.assertEqual(gates.doors(paying), [money_door('pay.ts:3')])
        # Only a one-way-door decision at that code covers it.
        for gate, code in (('pattern', 'pay.ts:3'), ('one-way-door', 'pay.ts:4')):
            with self.subTest(gate=gate, code=code):
                self.assertEqual(len(gates.doors(verdict(decision(None, gate, code), sensitive=paying['sensitive']))), 1)
        gated = verdict(decision(None, 'one-way-door', 'pay.ts:3'), sensitive=paying['sensitive'])
        self.assertEqual(gates.doors(gated), [])
        self.assertEqual(gates.decide(gated, False, 'ran'), 'needs-human')

    def test_a_change_that_keeps_its_behavior_needs_no_one_way_door_and_an_omitted_flag_is_false(self):
        moved = verdict(decision(None, code='pay.ts:3'), sensitive=[
            {'area': 'money-movement', 'code': 'pay.ts:3', 'keeps_behavior': True},
            {'area': 'money-movement', 'code': 'refund.ts:8', 'keeps_behavior': False},
            {'area': 'money-movement', 'code': 'payout.ts:2'}])
        self.assertEqual(gates.doors(moved), [money_door('refund.ts:8'), money_door('payout.ts:2')])

    def test_a_money_one_way_door_folded_into_another_row_fails_check(self):
        folded = {**decision('D2', code='pay.ts:3'), 'why': 'part of D1'}
        judged = verdict(decision('D1', 'one-way-door', 'transfer.ts:9'), folded,
                         sensitive=[{'area': 'money-movement', 'code': 'pay.ts:3'}])
        with patch.object(gates, 'same_diff', lambda judged_base, base, head: True), \
                patch.object(gates, 'lockfiles', lambda base, head, cwd='.': []):
            self.assertEqual(gates.current(judged, BODY, BASE, HEAD),
                             [money_door('pay.ts:3'),
                              'D2 is folded into another row at money-movement pay.ts:3: a money one-way door is never '
                              'folded, so give it its own one-way-door entry'])

    def test_a_money_decision_folded_into_a_one_way_door_at_the_same_code_fails_check(self):
        folded = {**decision('D2', code='pay.ts:3'), 'why': 'part of D1'}
        judged = verdict(decision('D1', 'one-way-door', 'pay.ts:3'), folded,
                         sensitive=[{'area': 'money-movement', 'code': 'pay.ts:3'}])
        self.assertEqual(gates.doors(judged), ['D2 is folded into another row at money-movement pay.ts:3: a money '
                                               'one-way door is never folded, so give it its own one-way-door entry'])
        # The same row with a precedent of its own, not folded, is left to the door at that code.
        self.assertEqual(gates.doors(verdict(decision('D1', 'one-way-door', 'pay.ts:3'), decision('D2', code='pay.ts:3'),
                                             sensitive=[{'area': 'money-movement', 'code': 'pay.ts:3'}])), [])

    def test_a_fold_away_from_changed_money_movement_passes(self):
        folded = {**decision('D2', code='rules.ts:9'), 'why': 'part of D1'}
        judged = verdict(decision('D1', 'pattern', 'rules.ts:3'), folded, decision('D3', 'one-way-door', 'pay.ts:3'),
                         sensitive=[{'area': 'money-movement', 'code': 'pay.ts:3'},
                                    {'area': 'money-movement', 'code': 'rules.ts:9', 'keeps_behavior': True}])
        self.assertEqual(gates.doors(judged), [])

    def test_a_one_way_door_on_code_that_keeps_its_behavior_fails_check(self):
        def current(sensitive, gate='one-way-door'):
            judged = verdict(decision('D1', gate, 'pay.ts:3'), decision('D2'), sensitive=sensitive)
            with patch.object(gates, 'same_diff', lambda judged_base, base, head: True), \
                    patch.object(gates, 'lockfiles', lambda base, head, cwd='.': []):
                return gates.current(judged, BODY, BASE, HEAD)
        moved = current([{'area': 'concurrency', 'code': 'pay.ts:3', 'keeps_behavior': True}])
        self.assertEqual(len(moved), 1)
        self.assertIn('D1 is a one-way door at pay.ts:3, but the change there keeps its behavior', moved[0])
        self.assertEqual(current([{'area': 'concurrency', 'code': 'pay.ts:3', 'keeps_behavior': False}]), [])
        # Only a one-way door is refused there: another gate at kept code stands.
        self.assertEqual(current([{'area': 'concurrency', 'code': 'pay.ts:3', 'keeps_behavior': True}], 'pattern'), [])
        # An entry there that changes what the code does leaves the door its due.
        self.assertEqual(current([{'area': 'concurrency', 'code': 'pay.ts:3', 'keeps_behavior': True},
                                  {'area': 'money-movement', 'code': 'pay.ts:3'}]), [])

    def test_other_sensitive_areas_get_the_deeper_review_only(self):
        touching = verdict(decision(None), sensitive=[{'area': area, 'code': 'a.ts:1'}
                                                      for area in gates.AREAS if area != 'money-movement'])
        self.assertEqual(gates.doors(touching), [])
        self.assertEqual(gates.decide(touching, False, 'ran'), 'approve')

    def test_a_draft_rule_upstream_of_money_movement_needs_no_one_way_door(self):
        # A rule for when an imported file becomes a draft bill: a draft moves no money, so the
        # review lists no money-movement area there, and the example and the check agree.
        draft = decision(None, code='handler.ts:143')
        untagged = verdict(draft)
        self.assertEqual(gates.doors(untagged), [])
        self.assertEqual(gates.decide(untagged, False, 'missing'), 'approve')
        # Tagged as money movement, it needs the one-way door the example says it isn't.
        tagged = verdict(draft, sensitive=[{'area': 'money-movement', 'code': 'handler.ts:143'}])
        self.assertIn('money-movement at handler.ts:143 is a one-way door', gates.doors(tagged)[0])


class Lockfiles(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = pathlib.Path(folder.name)
        subprocess.run(['git', 'init', '-q', '-b', 'main', str(self.repo)], check=True)

    def base(self, files):
        for path, text in files.items():
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(text)
        run = lambda *arguments: subprocess.run(['git', '-C', str(self.repo), '-c', 'user.name=t', '-c',
                                                 'user.email=t@example.com', *arguments], capture_output=True,
                                                text=True, check=True).stdout
        run('add', '-A')
        run('commit', '-q', '--allow-empty', '-m', 'base')
        return run('rev-parse', 'HEAD').strip()

    def test_lockfiles_are_the_lockfiles_the_pr_s_own_diff_changes(self):
        base = self.base({'package.json': '{}\n', 'apps/web/bun.lock': 'a\n', 'README.md': 'x\n'})
        head = self.base({'apps/web/bun.lock': 'b\n', 'README.md': 'y\n', 'go.sum': 'z\n', 'notes/yarn.lock.md': 'n\n',
                          'ios/App.xcworkspace/xcshareddata/swiftpm/Package.resolved': 'r\n'})
        self.assertEqual(gates.lockfiles(base, head, str(self.repo)),
                         ['apps/web/bun.lock', 'go.sum', 'ios/App.xcworkspace/xcshareddata/swiftpm/Package.resolved'])
        # The same lockfiles review-code leaves out of a review's size, so the two lists can't drift.
        self.assertEqual(gates.LOCKFILES, {pattern.removeprefix('*/') for why, patterns in verdicts.LEFT_OUT
                                           if why == 'lockfile' for pattern in patterns})
        self.assertEqual(gates.lockfiles(head, head, str(self.repo)), [])


class Areas(unittest.TestCase):
    setUp, base = Lockfiles.setUp, Lockfiles.base
    REVIEWERS = 'priority: 3 2 1\n\n## billing\n/billing/ @alice\n\n## auth\n/auth/ @bob\n\n## unowned\n/docs/adr/\n'

    def test_areas_map_the_pr_s_own_changed_files_by_reviewers_at_base(self):
        base = self.base({'.github/REVIEWERS': self.REVIEWERS, 'billing/a.ts': '1\n', 'auth/b.ts': '1\n'})
        head = self.base({'billing/a.ts': '2\n', 'billing/c.ts': '1\n', 'auth/b.ts': '2\n', 'docs/adr/1.md': 'x\n',
                          'README.md': 'x\n'})
        self.assertEqual(gates.areas(base, head, str(self.repo)),
                         {'billing': ['billing/a.ts', 'billing/c.ts'], 'auth': ['auth/b.ts']})
        self.assertEqual(gates.areas(head, head, str(self.repo)), {})

    def test_a_submodule_set_to_ignore_changes_still_counts(self):
        base = self.base({'.github/REVIEWERS': self.REVIEWERS + '\n## payments\n/payments/ @carol\n',
                          '.gitmodules': '[submodule "payments/sdk"]\n\tpath = payments/sdk\n\turl = ../sdk\n'
                                         '\tignore = all\n'})
        run = lambda *arguments: subprocess.run(['git', '-C', str(self.repo), '-c', 'user.name=t', '-c',
                                                 'user.email=t@example.com', *arguments], check=True)
        run('update-index', '--add', '--cacheinfo', f'160000,{base},payments/sdk')
        run('commit', '-q', '-m', 'pin')
        pinned = subprocess.run(['git', '-C', str(self.repo), 'rev-parse', 'HEAD'], capture_output=True, text=True,
                                check=True).stdout.strip()
        run('update-index', '--cacheinfo', f'160000,{pinned},payments/sdk')
        run('commit', '-q', '-m', 'move pin')
        head = subprocess.run(['git', '-C', str(self.repo), 'rev-parse', 'HEAD'], capture_output=True, text=True,
                              check=True).stdout.strip()
        self.assertEqual(gates.areas(pinned, head, str(self.repo)), {'payments': ['payments/sdk']})

    def test_a_submodule_at_an_area_s_root_counts_as_that_area(self):
        base = self.base({'.github/REVIEWERS': self.REVIEWERS + '\n## payments\n/payments/ @carol\n'})
        run = lambda *arguments: subprocess.run(['git', '-C', str(self.repo), '-c', 'user.name=t', '-c',
                                                 'user.email=t@example.com', *arguments], check=True)
        rev = lambda: subprocess.run(['git', '-C', str(self.repo), 'rev-parse', 'HEAD'], capture_output=True,
                                     text=True, check=True).stdout.strip()
        run('update-index', '--add', '--cacheinfo', f'160000,{base},payments')
        run('commit', '-q', '-m', 'pin')
        pinned = rev()
        run('update-index', '--cacheinfo', f'160000,{pinned},payments')
        run('commit', '-q', '-m', 'move pin')
        self.assertEqual(gates.areas(pinned, rev(), str(self.repo)), {'payments': ['payments']})

    def test_a_submodule_inside_a_folder_rule_with_a_star_still_counts(self):
        base = self.base({'.github/REVIEWERS': self.REVIEWERS + '\n## payments\n/payments/* @carol\n'})
        run = lambda *arguments: subprocess.run(['git', '-C', str(self.repo), '-c', 'user.name=t', '-c',
                                                 'user.email=t@example.com', *arguments], check=True)
        rev = lambda: subprocess.run(['git', '-C', str(self.repo), 'rev-parse', 'HEAD'], capture_output=True,
                                     text=True, check=True).stdout.strip()
        run('update-index', '--add', '--cacheinfo', f'160000,{base},payments/sdk')
        run('commit', '-q', '-m', 'pin')
        pinned = rev()
        run('update-index', '--cacheinfo', f'160000,{pinned},payments/sdk')
        run('commit', '-q', '-m', 'move pin')
        self.assertEqual(gates.areas(pinned, rev(), str(self.repo)), {'payments': ['payments/sdk']})

    def test_a_submodule_an_unowned_rule_excludes_stays_out(self):
        base = self.base({'.github/REVIEWERS': self.REVIEWERS + '\n## payments\n/payments/ @carol\n\n'
                                                                '## unowned\n/payments/vendor/\n'})
        run = lambda *arguments: subprocess.run(['git', '-C', str(self.repo), '-c', 'user.name=t', '-c',
                                                 'user.email=t@example.com', *arguments], check=True)
        rev = lambda: subprocess.run(['git', '-C', str(self.repo), 'rev-parse', 'HEAD'], capture_output=True,
                                     text=True, check=True).stdout.strip()
        run('update-index', '--add', '--cacheinfo', f'160000,{base},payments/vendor')
        run('commit', '-q', '-m', 'pin')
        pinned = rev()
        run('update-index', '--cacheinfo', f'160000,{pinned},payments/vendor')
        run('commit', '-q', '-m', 'move pin')
        self.assertEqual(gates.areas(pinned, rev(), str(self.repo)), {})

    def test_no_reviewers_at_base_is_no_areas(self):
        base = self.base({'billing/a.ts': '1\n'})
        head = self.base({'billing/a.ts': '2\n', '.github/REVIEWERS': self.REVIEWERS})
        self.assertEqual(gates.areas(base, head, str(self.repo)), {})


class OwnDiff(unittest.TestCase):
    """The PR's own diff after a rebase: unchanged when only the base moved, changed by a mode or
    by a binary file's bytes."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = pathlib.Path(folder.name)
        self.git('init', '-q', '-b', 'main')
        self.commit('base.txt', 'base\n')
        self.base = self.rev('HEAD')
        self.git('switch', '-q', '-c', 'pr')
        self.commit('feature.txt', 'feature\n')
        (self.repo / 'blob.bin').write_bytes(b'\x00\x01\x02')
        self.git('add', 'blob.bin')
        self.git('commit', '-q', '-m', 'binary')
        self.approved = self.rev('HEAD')

    def git(self, *arguments):
        return subprocess.run(['git', '-C', str(self.repo), '-c', 'user.name=t', '-c', 'user.email=t@example.com',
                               *arguments], capture_output=True, text=True, check=True).stdout

    def rev(self, name):
        return self.git('rev-parse', name).strip()

    def commit(self, path, text):
        (self.repo / path).write_text(text)
        self.git('add', path)
        self.git('commit', '-q', '-m', path)

    def rebased(self):
        """main moves on; the PR is rebased onto it."""
        self.git('switch', '-q', 'main')
        self.commit('other.txt', 'other\n')
        self.git('switch', '-q', 'pr')
        self.git('rebase', '-q', 'main')
        return self.rev('HEAD')

    def test_a_rebase_that_only_moves_the_base_keeps_the_fingerprint(self):
        before = gates.own_diff(self.base, self.approved, str(self.repo))
        head = self.rebased()
        self.assertNotEqual(head, self.approved)
        self.assertEqual(gates.own_diff(self.rev('main'), head, str(self.repo)), before)
        # The approved head reads the same against the moved base, since its merge base is still the old one.
        self.assertEqual(gates.own_diff(self.rev('main'), self.approved, str(self.repo)), before)

    def test_paths_that_differ_only_by_a_carriage_return_or_newline_differ(self):
        fingerprints = []
        for name, path in (('cr', 'one\rname'), ('lf', 'one\nname')):
            self.git('switch', '-q', '-c', name, self.base)
            self.commit(path, 'same\n')
            fingerprints.append(gates.own_diff(self.base, self.rev('HEAD'), str(self.repo)))
        self.assertNotEqual(*fingerprints)

    def test_a_submodule_set_to_ignore_changes_still_changes_it(self):
        fingerprints = []
        self.git('config', 'submodule.vendor.ignore', 'all')
        for name, link in (('two', '2' * 40), ('three', '3' * 40)):
            self.git('switch', '-q', '-c', name, self.base)
            (self.repo / '.gitmodules').write_text('[submodule "vendor"]\n\tpath = vendor\n\turl = ./vendor\n\tignore = all\n')
            self.git('add', '.gitmodules')
            self.git('update-index', '--add', '--cacheinfo', f'160000,{link},vendor')
            self.git('commit', '-q', '-m', name)
            fingerprints.append(gates.own_diff(self.base, self.rev('HEAD'), str(self.repo)))
        self.assertNotEqual(*fingerprints)

    def test_same_diff_holds_while_the_base_only_moves_on_and_not_against_another_base(self):
        self.git('switch', '-q', 'main')
        self.commit('other.txt', 'other\n')
        moved = self.rev('HEAD')
        self.git('switch', '-q', 'pr')
        self.assertTrue(gates.same_diff(self.base, moved, self.approved, str(self.repo)))
        # A base that already holds part of the PR, as a retarget can: the PR's own diff is less.
        partway = self.rev('pr~1')
        self.assertFalse(gates.same_diff(self.base, partway, self.approved, str(self.repo)))

    def test_a_mode_or_a_binary_byte_changes_it(self):
        before = gates.own_diff(self.base, self.approved, str(self.repo))
        self.git('update-index', '--chmod=+x', 'feature.txt')
        self.git('commit', '-q', '-m', 'mode')
        moded = self.rev('HEAD')
        self.assertNotEqual(gates.own_diff(self.base, moded, str(self.repo)), before)
        (self.repo / 'blob.bin').write_bytes(b'\x00\x01\x03')
        self.git('commit', '-q', '-am', 'byte')
        self.assertNotEqual(gates.own_diff(self.base, self.rev('HEAD'), str(self.repo)),
                            gates.own_diff(self.base, moded, str(self.repo)))


class Cli(unittest.TestCase):
    def test_decide_tells_an_author_what_an_unattended_reviewer_would_do(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = pathlib.Path(folder.name) / 'GATES.json'
        path.write_text(json.dumps(verdict(decision('D1', 'interface'))))
        script = pathlib.Path(gates.__file__)
        result = subprocess.run([sys.executable, str(script), 'decide', str(path)], capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stdout), (0, 'needs a human: D1\n'))

    def test_check_refuses_money_movement_until_it_is_gated(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = pathlib.Path(folder.name) / 'GATES.json'
        sensitive = [{'area': 'money-movement', 'code': 'pay.ts:3'}]
        pr = json.dumps({'body': '', 'headRefOid': HEAD, 'baseRefOid': BASE})
        gh = lambda *arguments, **options: subprocess.CompletedProcess(arguments, 0, stdout=pr)
        with patch.object(gates.subprocess, 'run', gh), patch.object(gates, 'same_diff', lambda *arguments: True), \
                patch('sys.stdout', new_callable=io.StringIO) as printed:
            path.write_text(json.dumps(verdict(decision(None, code='pay.ts:3'), sensitive=sensitive)))
            self.assertEqual(gates.main(['check', '7', str(path)]), 1)
            # Only a one-way-door gate covers it.
            path.write_text(json.dumps(verdict(decision(None, 'pattern', 'pay.ts:3'), sensitive=sensitive)))
            self.assertEqual(gates.main(['check', '7', str(path)]), 1)
            path.write_text(json.dumps(verdict(decision(None, 'one-way-door', 'pay.ts:3'), sensitive=sensitive)))
            self.assertEqual(gates.main(['check', '7', str(path)]), 0)
            # A gated verdict for an older head still fails.
            pr = json.dumps({'body': '', 'headRefOid': BASE, 'baseRefOid': BASE})
            self.assertEqual(gates.main(['check', '7', str(path)]), 1)
        self.assertIn('money-movement at pay.ts:3 is a one-way door: it needs a one-way-door decision', printed.getvalue())

    def test_check_hints_at_a_split_after_it_passes_when_three_or_more_areas_change(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = pathlib.Path(folder.name) / 'GATES.json'
        path.write_text(json.dumps(verdict()))
        pr = json.dumps({'body': '', 'headRefOid': HEAD, 'baseRefOid': BASE})
        gh = lambda *arguments, **options: subprocess.CompletedProcess(arguments, 0, stdout=pr)
        four = {'web': ['w.ts'], 'auth': ['a1.ts', 'a2.ts', 'a3.ts'], 'billing': [f'b{n}.ts' for n in range(12)],
                'exports': ['e1.ts', 'e2.ts']}
        for changed, hint in ((four, 'files changed in 4 review areas (billing 12, auth 3, exports 2, web 1): suggest a '
                                     'split in `split` if 3 or more change behavior and it isn\'t one rename\n'),
                              ({'billing': ['b.ts'], 'auth': ['a.ts'], 'web': ['w.ts']},
                               'files changed in 3 review areas (billing 1, auth 1, web 1): suggest a split in `split` if 3 '
                               'or more change behavior and it isn\'t one rename\n'),
                              ({'billing': ['b.ts'], 'auth': ['a.ts']}, ''),
                              (ValueError('REVIEWERS: line 4: x is not an @login'),
                               'no review-area hint: REVIEWERS: line 4: x is not an @login\n')):
            def areas(base, head, cwd='.'):
                if isinstance(changed, Exception):
                    raise changed
                return changed
            with self.subTest(hint), patch.object(gates.subprocess, 'run', gh), \
                    patch.object(gates, 'same_diff', lambda *arguments: True), \
                    patch.object(gates, 'lockfiles', lambda *arguments: []), patch.object(gates, 'areas', areas), \
                    patch('sys.stdout', new_callable=io.StringIO) as printed:
                self.assertEqual(gates.main(['check', '7', str(path)]), 0)
                self.assertEqual(printed.getvalue(), f'{path} covers the PR at {HEAD}\n' + hint)


if __name__ == '__main__':
    unittest.main()
