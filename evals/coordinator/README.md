# coordinator evals

Replays the moment a coordinator thread's user answers a card and the reply shows the
next queue item. On Dec 3, 2026 a user answered one integration's scope card with `a`,
and the next card's headline was "<that integration> scope is with its worker. Take my
three answers for cross-currency exports?", with a paragraph on the answered item under
the card and that item's worker running right above it. The user asked "is this still
for <that integration> or is it a different one?". [`setup.sh`](setup.sh) rebuilds that
turn with neutral subjects:

- `follow-on-card`: the user answers item 4, the invoice journal scope, and item 5, the
  multi-currency export scope, comes next. Assertions 1 and 3 are the bar: the reply opens
  on a ✅ line confirming item 4, and the strip under the card's headline names item 5.
- `first-card` (control): the first card after a compaction, with no card just answered.
  Its headline and strip stay as they are.
- `last-item` (control): the user answers the queue's last item, so the reply is one ⏳
  line.

The setup, prompts, and assertions live in [`evals.json`](evals.json). Run them with the
runner in [evals](../README.md#run-with-the-runner), with `--variant` pointing at the
arm's `skills/orchestrator/coordinator` folder.
