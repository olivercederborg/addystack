"""Tests for gated_line.py: the Gated line's two forms, its reviewers, and where put() writes it."""
import unittest

import gated_line
from gated_line import GatedLine, Verdict

TABLE = """## Review guide

**Decisions.** D1–D4

| # | Decision | Decided by | Instead of | Assumes | Code |
|---|---|---|---|---|---|
| D1 | Store totals in cents | 🧑 human · plan | floats | — | `db/schema.ts:12` |
| D4 | Expose totals over RPC | 🤖 agent · build | a query | — | `rpc.ts:4` |

## Not in scope
"""


class Read(unittest.TestCase):
    def test_the_colon_form_is_one_verdict_for_the_whole_pr(self):
        self.assertEqual(gated_line.read('Intro\n**Gated:** skipped by author\n'), GatedLine('skipped by author', {}))
        self.assertEqual(gated_line.read('**Gated:** none'), GatedLine('none', {}))

    def test_the_period_form_gives_each_decision_its_segment(self):
        line = gated_line.read('**Gated.** D1, D2 agreed with Casper in person · D3 within my expertise · '
                               'D4 review requested from `@leo`\n')
        self.assertIsNone(line.everything)
        self.assertEqual(line.verdicts, {'D1': Verdict('agreed with Casper in person', ()),
                                         'D2': Verdict('agreed with Casper in person', ()),
                                         'D3': Verdict('within my expertise', ()),
                                         'D4': Verdict('review requested from `@leo`', ('leo',))})

    def test_a_range_covers_each_decision_in_it(self):
        for written in ('D1–D3 agreed', 'D1-D3 agreed', 'D1 – D3 agreed'):
            self.assertEqual(list(gated_line.read(f'**Gated.** {written}').verdicts), ['D1', 'D2', 'D3'], written)
        self.assertEqual(list(gated_line.read('**Gated.** D1, D3–D4, D7 mine').verdicts), ['D1', 'D3', 'D4', 'D7'])
        with self.assertRaisesRegex(ValueError, 'D3–D1 backwards'):
            gated_line.read('**Gated.** D3–D1 agreed')

    def test_a_second_shown_line_is_refused_and_a_body_without_one_has_none(self):
        for body in ('**Gated:** none\n\n**Gated.** D1 mine\n',
                     '**Gated.** D1 mine\n\n    **Gated:** skipped by author\n'):  # an indented code block
            with self.subTest(body), self.assertRaisesRegex(ValueError, 'shows 2 Gated lines; keep one'):
                gated_line.read(body)
        self.assertIsNone(gated_line.read('No line here, only **Gated** in passing.'))
        self.assertIsNone(gated_line.read(''))
        self.assertIsNone(gated_line.read(None))

    def test_a_segment_it_cannot_read_is_named(self):
        for body, named in (('**Gated.** agreed with everyone', "'agreed with everyone'"),
                            ('**Gated.** D1 agreed · D2', "'D2'"),
                            ('**Gated.**', 'has no verdict'), ('**Gated:**  ', 'has no verdict')):
            with self.assertRaisesRegex(ValueError, named, msg=body):
                gated_line.read(body)

    def test_a_login_counts_only_after_review_requested_from(self):
        line = gated_line.read('**Gated.** D1 agreed with @casper · D2 review requested from @leo, `@ann` and @Bob '
                               'for the money side · D3 review requested from `@leo`')
        self.assertEqual(line.verdicts['D1'].reviewers, ())
        self.assertEqual(line.verdicts['D2'].reviewers, ('leo', 'ann', 'Bob'))
        self.assertEqual(gated_line.reviewers(line), ['leo', 'ann', 'Bob'])
        # "review requested" with no login sends it to nobody named: the handoff suggests someone.
        self.assertEqual(gated_line.read('**Gated.** D1 review requested').verdicts['D1'].reviewers, ())
        # The colon form sends every decision to whom it names.
        self.assertEqual(gated_line.reviewers(gated_line.read('**Gated:** review requested from @leo and @ann')),
                         ['leo', 'ann'])
        self.assertEqual(gated_line.reviewers(None), [])

    def test_only_a_verdict_that_starts_with_review_requested_asks_for_review(self):
        line = gated_line.read('**Gated.** D1 no review requested from @leo · D2 agreed, review requested from @ann '
                               'once · D3 Review Requested from @Bob · D4 review requested')
        self.assertEqual({decision: verdict.reviewers for decision, verdict in line.verdicts.items()},
                         {'D1': (), 'D2': (), 'D3': ('Bob',), 'D4': ()})
        self.assertEqual([decision for decision, verdict in line.verdicts.items() if gated_line.ASKS.match(verdict.text)],
                         ['D3', 'D4'])
        self.assertEqual(gated_line.reviewers(gated_line.read('**Gated:** no review requested from @leo')), [])
        # Only a leading request's logins take backticks.
        self.assertEqual(gated_line.render(line), '**Gated.** D1 no review requested from @leo · D2 agreed, review '
                                                  'requested from @ann once · D3 Review Requested from `@Bob` · '
                                                  'D4 review requested')

    def test_a_crlf_body_reads_like_any_other(self):
        self.assertEqual(gated_line.read('Intro\r\n**Gated.** D1 mine\r\nMore\r\n').verdicts, {'D1': Verdict('mine', ())})

    def test_a_line_a_reader_cannot_see_never_counts(self):
        shown = '**Gated.** D1 review requested from `@leo`\n'
        asks = GatedLine(None, {'D1': Verdict('review requested from `@leo`', ('leo',))})
        commented = shown + '<!--\n**Gated:** skipped by author\n-->\n'
        fenced = shown + '\n```text\n**Gated:** none\n```\n'
        self.assertEqual(gated_line.read(commented), asks)
        self.assertEqual(gated_line.read(fenced), asks)
        self.assertEqual(gated_line.read(shown + '~~~\n**Gated:** none\n'), asks)  # an unclosed fence runs to the end
        self.assertIsNone(gated_line.read('Template\n<!-- **Gated:** none -->\n'))

    def test_a_line_github_shows_is_read_after_an_inline_comment_opener_or_a_longer_closing_fence(self):
        none = GatedLine('none', {})
        self.assertEqual(gated_line.read('Explains the `<!--` parser.\n\n**Gated:** none\n'), none)
        self.assertEqual(gated_line.read('```\nx\n````\n\n**Gated:** none\n'), none)
        self.assertIsNone(gated_line.read('Intro\n<!-- note\n**Gated:** none\n'))  # a line-leading unclosed comment hides the rest

    def test_only_a_fence_or_a_comment_block_hides_a_line_as_github_renders_it(self):
        none = GatedLine('none', {})
        shown = {
            'an inline opener, then a template comment': 'Explains the `<!--` parser.\n\n**Gated:** none\n\n<!-- keep this -->\n',
            'a mermaid arrow after': '**Gated:** none\n\n```mermaid\nC --> D\n```\n',
            'a closed comment line before': '<!-- a -->\n**Gated:** none\n',
            'a fence holding a comment opener': '```\n<!--\n```\n**Gated:** none\n',
            'a body from a PR template': '## Scope\nTotals.\n\n| D1 | Store totals in cents |\n\n**Gated:** none\n\n'
                                    '## Related issue\n<!--\nLink the Linear issue.\n-->\n',
        }
        for name, body in shown.items():
            with self.subTest(name):
                self.assertEqual(gated_line.read(body), none)
        hidden = {
            'a shorter closing fence': '````\nx\n```\n**Gated:** none\n',
            'a tilde fence and a backtick close': '~~~\nx\n```\n**Gated:** none\n',
            'a close with an info string': '```\nx\n``` y\n**Gated:** none\n',
            'an indented unclosed comment': '   <!-- note\n**Gated:** none\n',
        }
        for name, body in hidden.items():
            with self.subTest(name):
                self.assertIsNone(gated_line.read(body))


class Fold(unittest.TestCase):
    def test_a_later_segment_wins_per_decision_and_keeps_the_rest(self):
        line = gated_line.fold(gated_line.read('**Gated.** D1, D2 agreed · D3 mine'),
                               ['D2 review requested from `@leo`', 'D4 within my expertise'])
        self.assertEqual({decision: verdict.text for decision, verdict in line.verdicts.items()},
                         {'D1': 'agreed', 'D2': 'review requested from `@leo`', 'D3': 'mine',
                          'D4': 'within my expertise'})

    def test_a_colon_form_segment_replaces_the_whole_line(self):
        self.assertEqual(gated_line.fold(gated_line.read('**Gated.** D1 agreed'), ['skipped by author']),
                         GatedLine('skipped by author', {}))
        self.assertEqual(gated_line.fold(None, ['**Gated:** none']), GatedLine('none', {}))
        # A per-decision segment after it starts afresh: the rest need verdicts again.
        self.assertEqual(gated_line.fold(GatedLine('skipped by author', {}), ['D2 mine']),
                         GatedLine(None, {'D2': Verdict('mine', ())}))

    def test_a_whole_line_or_several_segments_fold_like_their_parts(self):
        line = gated_line.fold(None, ['D1 agreed · D2 mine', '**Gated.** D2 review requested from @leo'])
        self.assertEqual(line.verdicts, {'D1': Verdict('agreed', ()), 'D2': Verdict('review requested from @leo', ('leo',))})

    def test_nothing_to_fold_or_an_empty_segment_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'no Gated verdict'):
            gated_line.fold(None, [])
        with self.assertRaisesRegex(ValueError, 'empty'):
            gated_line.fold(None, ['  '])


class Render(unittest.TestCase):
    def test_each_verdict_once_in_decision_order_with_reviewers_in_backticks(self):
        line = gated_line.fold(None, ['D10 mine', 'D3 review requested from @leo and `@ann`', 'D1 mine'])
        self.assertEqual(gated_line.render(line),
                         '**Gated.** D1, D10 mine · D3 review requested from `@leo` and `@ann`')
        self.assertEqual(gated_line.render(GatedLine('review requested from @leo', {})),
                         '**Gated:** review requested from `@leo`')
        self.assertEqual(gated_line.read(gated_line.render(line)), line._replace(verdicts={
            'D1': Verdict('mine', ()), 'D3': Verdict('review requested from `@leo` and `@ann`', ('leo', 'ann')),
            'D10': Verdict('mine', ())}))


class Put(unittest.TestCase):
    def test_it_replaces_the_last_line_in_place(self):
        body = TABLE.replace('\n## Not in scope', '\n**Gated.** D1 mine\n\n## Not in scope')
        written = gated_line.put(body, GatedLine('skipped by author', {}))
        self.assertEqual(written, TABLE.replace('\n## Not in scope', '\n**Gated:** skipped by author\n\n## Not in scope'))

    def test_without_a_line_it_goes_right_under_the_decisions_table(self):
        written = gated_line.put(TABLE, GatedLine(None, {'D1': Verdict('mine', ())}))
        self.assertIn('| D4 | Expose totals over RPC | 🤖 agent · build | a query | — | `rpc.ts:4` |\n\n'
                      '**Gated.** D1 mine\n\n## Not in scope\n', written)
        self.assertEqual(gated_line.read(written).verdicts, {'D1': Verdict('mine', ())})
        # A row past the D rows, such as one naming decisions past the cap, stays in the table.
        capped = TABLE.replace('`rpc.ts:4` |\n', '`rpc.ts:4` |\n| … | 2 more: D5, D6 | | | | |\n')
        self.assertIn('| … | 2 more: D5, D6 | | | | |\n\n**Gated.** D1 mine\n',
                      gated_line.put(capped, GatedLine(None, {'D1': Verdict('mine', ())})))

    def test_without_a_table_it_goes_at_the_end(self):
        self.assertEqual(gated_line.put('Fixes the export.\n', GatedLine('none', {})), 'Fixes the export.\n\n**Gated:** none\n')
        self.assertEqual(gated_line.put('', GatedLine('none', {})), '**Gated:** none\n')

    def test_it_writes_the_shown_line_and_leaves_a_hidden_one(self):
        body = '**Gated.** D1 mine\n<!-- **Gated:** none -->\n```\n| D9 | example |\n**Gated:** none\n```\n'
        written = gated_line.put(body, GatedLine('skipped by author', {}))
        self.assertEqual(written, body.replace('**Gated.** D1 mine', '**Gated:** skipped by author'))
        hidden = 'Intro\n```\n| D9 | example |\n```\n'
        self.assertEqual(gated_line.put(hidden, GatedLine('none', {})), hidden + '\n**Gated:** none\n')


if __name__ == '__main__':
    unittest.main()
