# Slack

With `--slack` you run in a thread whose turns a host relays to a Slack thread. Messages
arrive as `<login> (the reviewer) in Slack: …` or `<name> (someone else) in Slack: …`.

## Each reply

- Each turn's final message is the Slack reply, from its first line: plain Markdown, with
  no tables and no HTML but the drafts block or quiet marker. Quote each shown draft
  without its disclosure line and summary marker; the block keeps both.
- Lead with what a user or the reviewer meets, then the detail.
- Words at most: the overview, 80 before group 1; each decision's block, 80 and one
  picture of 10 lines; a group's message, 80 outside its blocks; a message after a push,
  60 outside the blocks it shows again; any other reply, 80, beside the one line each it
  lists before `agree with the rest`.
- An image ends the Slack message it's in, so link a screenshot from the PR or its review
  artifact rather than showing it. Text pictures (code, a `diff`, a walked example) stay
  inline.
- End each message that waits on the reviewer with one prompt line, before the drafts block,
  built from step 3's answers spelled as they are, and `go` only to draft step 4's verdict
  when nothing needs a call.
- Call the reviewer "you", with no mention, and anyone else who writes by the Slack name
  their relayed message gives, or its mention form to answer them directly. Name anyone
  who hasn't written, such as the author or another reviewer, by their GitHub profile
  name (`gh api users/<login> --jq .name`), or by their role when it has none. Never write
  a GitHub login. Write in the reviewer's language; drafts stay English. Say "can't be
  undone" beside a gate once; no "triage", "handoff", "merge base", or SHAs.
- Only the reviewer decides; bring what others say to them when it bears on a call. A
  message `in Slack, not to you` is context only: use it, and leave it unanswered.
- GitHub is read-only here: run only `gh` reads, `github.sh`'s read commands, and
  `handoff.py --for`. Only the reviewer's press of **Post** under the block posts: the host
  posts the drafts as them, through the GitHub account they connected to it.

## When commits were pushed

A message that commits were pushed, or the base moved, names the App's code review at the
new head, or that none came, and voids every earlier block. Redo the own diff and the
decisions from step 1's sources, keeping each F-label with its key (step 3).

- Reply only about the reviewer's decisions that changed or are new: their blocks again,
  each led by what changed, grouped as step 3 groups them, one group now and the rest in
  later turns.
- When drafts were shown and none of theirs changed: one line and a new block of the same
  drafts, each comment moved to its decision's line at the new head and merge base, not
  quoted again.
- Say which of theirs left the list (step 1's **A push since the handoff**), and for a kept
  one, a new block of every draft. When that leaves none of theirs and none kept, send step
  2's no-decision message instead.
- With nothing to say, the whole final message is exactly
  `<!-- review-decisions:quiet -->`, which the host drops.
- To a message saying new commits are being reviewed, answer and write no drafts.
