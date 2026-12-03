"""reviewers.py on a REVIEWERS file shaped like a real one: which domain a path is in, where a
decision in no domain goes, and whom it suggests for a decision sent to review."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import reviewers  # noqa: E402

FILE = """# Who reviews each part of the repo: the first candidate, then an optional second.
# CODEOWNERS syntax: the last pattern that matches a path wins.

## web
/apps/web/

## billing
/packages/billing/ @alice @bob
/apps/web/src/features/billing/ @alice @bob

## billing-invoices
/apps/web/src/features/billing/(invoices)/ @carol


## auth · pinned
# The second is drafted each refresh; only the first name is pinned.
/packages/auth/ @dave @Erin

## conventions
/.agents/ @bob
AGENTS.md @bob

## unowned
# An ADR or a CONTEXT.md belongs to the domain of the PR's main change.
CONTEXT.md
**/docs/adr/
"""
RULES = reviewers.parse(FILE)


def decision(code, id_='D1'):
    return {'id': id_, 'gate': 'interface', 'code': code}


class Parse(unittest.TestCase):
    def test_every_line_it_cannot_read_is_named(self):
        bad = '## unowned\nCONTEXT.md @alice\n## web\n/apps/web/ alice @team/web\n'
        with self.assertRaises(ValueError) as raised:
            reviewers.parse(bad)
        for named in ('line 2: the unowned block names nobody', 'line 4: alice @team/web'):
            self.assertIn(named, str(raised.exception))

    def test_lines_above_the_first_domain_are_not_rules(self):
        rules = reviewers.parse('# settings\npriority: 3 2 1\n/early/ @alice\n\n## web\n/apps/web/ @bob\n')
        self.assertEqual([(rule['pattern'], rule['domain'], rule['names']) for rule in rules],
                         [('/apps/web/', 'web', ['bob'])])

    def test_a_file_with_or_without_the_old_settings_block_reads_the_same(self):
        settings = 'priority: 3 2 1\nopen ask: 1\nshare: 10\nreuse: 2\nshare since: 2026-12-01\n\n'
        strip = lambda rules: [(rule['pattern'], rule['domain'], rule['names']) for rule in rules]
        self.assertEqual(strip(reviewers.parse(settings + FILE)), strip(RULES))

    def test_a_pinned_heading_names_its_domain_and_comments_are_skipped(self):
        self.assertEqual([(rule['domain'], rule['names']) for rule in RULES if rule['domain'] == 'auth'],
                         [('auth', ['dave', 'Erin'])])


class Domain(unittest.TestCase):
    def test_the_last_matching_pattern_wins(self):
        cases = {'apps/web/src/features/billing/(invoices)/list.ts': 'billing-invoices',
                 'apps/web/src/features/billing/pay.ts': 'billing',
                 'apps/web/src/app/page.tsx': 'web',
                 'packages/billing/src/total.ts': 'billing'}
        for path, expected in cases.items():
            self.assertEqual(reviewers.domain(RULES, path), expected, path)

    def test_a_slash_anchors_a_pattern_and_a_bare_name_matches_at_any_depth(self):
        self.assertEqual(reviewers.domain(RULES, 'AGENTS.md'), 'conventions')
        self.assertEqual(reviewers.domain(RULES, 'packages/billing/AGENTS.md'), 'conventions')
        self.assertEqual(reviewers.domain(RULES, '.agents/skills/a.md'), 'conventions')
        self.assertIsNone(reviewers.domain(RULES, 'docs/.agents/a.md'))

    def test_codeowners_globs_and_inline_comments(self):
        rules = reviewers.parse('## docs\ndocs/* @alice  # only the files directly in docs\n'
                                '## adr\ndocs/**/adr/ @bob\t# tab before the comment\n'
                                '## notes\ndocs/Release\\ Notes/ @carol\n')
        self.assertEqual(reviewers.domain(rules, 'docs/Release Notes/1.0.md'), 'notes')
        self.assertEqual(reviewers.domain(rules, 'docs/intro.md'), 'docs')
        self.assertIsNone(reviewers.domain(rules, 'docs/guides/intro.md'))
        self.assertEqual(reviewers.domain(rules, 'docs/adr/0001.md'), 'adr')
        self.assertEqual(reviewers.domain(rules, 'docs/x/adr/0001.md'), 'adr')
        self.assertEqual(rules[0]['names'], ['alice'])

    def test_unowned_and_unmatched_paths_have_no_domain(self):
        for path in ('docs/adr/0001-totals.md', 'packages/billing/docs/adr/0002.md', 'packages/billing/CONTEXT.md',
                     'README.md', 'package.json'):
            self.assertIsNone(reviewers.domain(RULES, path), path)


class Place(unittest.TestCase):
    def test_a_decision_in_no_domain_takes_the_main_changes(self):
        changed = ['packages/billing/a.ts', 'packages/billing/b.ts', 'packages/auth/c.ts', 'docs/adr/0001.md', 'README.md']
        placed = reviewers.place(RULES, [decision('docs/adr/0001.md:3'), decision('README.md:1', 'D2'),
                                         decision('packages/auth/c.ts:9', 'D3'), decision('', None)], changed)
        self.assertEqual([entry['domain'] for entry in placed], ['billing', 'billing', 'auth', 'billing'])

    def test_a_tie_for_the_main_change_goes_to_the_first_name_and_no_domain_leaves_none(self):
        tie = reviewers.place(RULES, [decision('README.md:1')], ['packages/billing/a.ts', 'packages/auth/b.ts'])
        self.assertEqual(tie[0]['domain'], 'auth')
        self.assertIsNone(reviewers.place(RULES, [decision('README.md:1')], ['README.md'])[0]['domain'])


class Suggest(unittest.TestCase):
    def test_the_first_candidate_or_the_second_when_the_first_wrote_the_pr(self):
        self.assertEqual(reviewers.suggest(RULES, 'billing', 'zed'), 'alice')
        self.assertEqual(reviewers.suggest(RULES, 'billing', 'Alice'), 'bob')
        self.assertEqual(reviewers.suggest(RULES, 'auth', 'DAVE'), 'Erin')

    def test_nobody_without_an_area_or_another_candidate(self):
        self.assertIsNone(reviewers.suggest(RULES, None, 'zed'))
        self.assertIsNone(reviewers.suggest(RULES, 'web', 'zed'))
        self.assertIsNone(reviewers.suggest(RULES, 'billing-invoices', 'carol'))
        self.assertIsNone(reviewers.suggest(RULES, 'no-such-area', 'zed'))


if __name__ == '__main__':
    unittest.main()
