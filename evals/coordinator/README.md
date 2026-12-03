# coordinator evals

Replays the moment a coordinator thread's user answers a card and the reply shows the
next queue item. On Dec 3, 2026 a user answered the Export fix scope card with `a`, and
the next card's headline was "Export fix scope is with its worker. Take my three answers
for the invoice import?", with a paragraph on the answered item under the card and that
item's worker running right above it. The user asked "is this still for the export fix
or is it a different one?". [`setup.sh`](setup.sh) rebuilds that turn with neutral
subjects:

- `follow-on-card`: the user answers item 4, the invoice journal scope, and item 5, the
  multi-currency export scope, comes next. Assertions 1 and 3 are the bar: the reply opens
  on a ✅ line confirming item 4, and the strip under the card's headline names item 5.
- `first-card` (control): the first card after a compaction, with no card just answered.
  Its headline and strip stay as they are.
- `last-item` (control): the user answers the queue's last item, so the reply is one ⏳
  line.

## Why no hook checks the shape

On Dec 3, 2026 every player wrote the shape its arm's `queue done` printed, copying it from
that output and step 5 alone. Each ran the installed card-check, which had no check on it,
since `--variant` swaps only the skill (5 of 5 trials, Opus 5.5 players, Codex graders):

- The strip-only draft (1 trial): the strip as printed, 7/7.
- The confirmation-first shape (4 trials): the ✅ line and the strip as printed, 8/8, 8/8,
  7/8 and 5/8, graded on 8 assertions. The 7/8 came from the assertion, not the reply:
  assertion 7 was the generic headline rule, which wants a bold outcome, so one grader
  failed the bold item name step 5 prescribes and another passed it. Assertion 1 now
  grades step 5's shape, and the generic rule is gone from this scenario. The 5/8 put a plain
  sentence before the ✅ line, which step 5 now rules out by making that line the reply's
  first.

A Stop-hook check that compared a reply with these lines was built and cut: it caught
nothing the players missed, the 5/8's preamble included, and failed two review rounds on
edge cases.

The setup, prompts, and assertions live in [`evals.json`](evals.json). Run them with the
runner in [evals](../README.md#run-with-the-runner), with `--variant` pointing at the
arm's `skills/orchestrator/coordinator` folder.
