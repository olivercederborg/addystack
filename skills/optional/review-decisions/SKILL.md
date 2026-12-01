---
name: review-decisions
description: Walks one requested reviewer through a PR's decisions that need a human, drafts their review, and posts it as them after their go. With --slack it runs in a thread relayed to Slack, never writes to GitHub, and ends each agreed reply with the drafts for a Post button.
compatibility: Requires AddyStack's request-human-review, whose gates it reads, git, gh (authenticated), jq, and python3.
disable-model-invocation: true
metadata:
  layer: optional
---

# Review decisions

A human reviews decisions, not code: code that follows the repo's patterns needs no
person unless one of `request-human-review`'s gates names it. You guide one reviewer through the PR's gated decisions, with its artifacts and
code as support, then draft what they decided. Their call is the review; you make each
call quick and well informed.

**The reviewer** is the one person whose calls count. In a chat it's the developer at the
keyboard (`scripts/github.sh viewer`). With `--slack` it's the login a message names as
the reviewer.

## Surfaces

- **By hand**, the default: a chat with the reviewer. Their explicit go on the drafts as
  shown posts them as the reviewer, in step 5.
- **`--slack`**: you run in a thread whose turns a host relays to a Slack thread.
  Messages arrive as `<login> (the reviewer) in Slack: …` or `<name> (someone else) in
  Slack: …`.
  - Each turn's final message is the Slack reply: plain Markdown, with no tables and no
    HTML but the drafts block or quiet marker. Quote each shown draft without its
    disclosure line and summary marker; the block keeps both.
  - Words at most: an overview, 80 outside its decision lines, each 25; a decision's
    turn, 150 and one code excerpt of 10 lines, keeping what each answer commits the team
    to; any other reply, 80. Offer only step 3's answers and `go` (start, or draft the
    approval when nothing needs a call), spelled as they are, in one prompt line ending
    each message that waits on the reviewer, before any block.
  - Call the reviewer "you", with no mention, and anyone else who writes by the Slack name
    their relayed message gives, or its mention form to answer them directly. Name anyone
    who hasn't written, such as the author or another reviewer, by their GitHub profile
    name (`gh api users/<login> --jq .name`), or by their role when it has none. Never
    write a GitHub login. Write in the reviewer's language; drafts stay English. Say
    "can't be undone" beside a gate once; no "triage", "handoff", "merge base", or SHAs.
  - Only the reviewer decides; bring what others say to them when it bears on a call. A
    message `in Slack, not to you` is context only: use it, and leave it unanswered.
  - GitHub is read-only here: run only `gh` reads and `github.sh`'s read commands. Only
    the reviewer's press of **Post** under the block posts: the host posts the drafts as
    them, through the GitHub account they connected to it.
  - A message that commits were pushed, or the base moved, names the App's review at the
    new head, or that none came, and voids every earlier block. Redo the own diff and the
    decisions from that review (step 1). Reply, in 60 words at most, only about the
    reviewer's decisions that changed or are new; when drafts were shown and none of
    theirs changed, in one line and a new block of the same drafts, each comment moved to
    its decision's line at the new head and merge base, not quoted again. Say which of
    theirs left the list (step 1's **After a push**), and for a kept one, a new block of
    every draft; when that leaves none of theirs and none kept, send step 2's no-decision
    message instead. With nothing to say, the whole final message is exactly
    `<!-- review-decisions:quiet -->`, which the host drops. To a message saying new
    commits are being reviewed, answer and write no drafts.

## 1. Load the PR

- Fetch the PR's title, body, author, base and head SHAs, linked issue, and changed
  files, its review threads (`scripts/github.sh threads <PR>`), and the diff (`git fetch
  origin <base> pull/<PR>/head`, since a fork's head isn't in a plain fetch, then `git diff
  <base>...<head>`).
- **The decisions**, from the first source that has them, unless an App reviewed at the
  head or a push kept its approval (**Gated only** below):
  1. **The handoff**: a PR comment ending in an `addystack-handoff:v1` block, which an
     App's needs-human review posts. When there are several, take the App's last one
     (its `app` field) and anyone else's last one, and walk the union of their decisions:
     for an `id` both have, the App's entry; every entry without an `id`, from either
     block, except an exact repeat (same `gate`, `code`, and `ask`), which is walked once.
     Another person's handoff adds decisions; it never drops or rewords the App's. Read
     them, and their fields, with the [handoff query](references/handoff.md).
  2. **The App's review**: the latest review by an App whose body lists **Needs a
     human**; each item there is a decision, **Second opinion** below included.
  3. **Neither**: find them yourself with `request-human-review`'s five gates (its **The
     gates** section, whose definitions and examples are the only source). Read the
     Decisions table first, then the diff and the issue.
- **The PR's artifacts**: the body's **Decisions** table (each row's alternative and
  assumption), and a linked review artifact, whose `/llms.md` you read.
- **The reviewer's decisions**: those in the domains a handoff's entry names for their
  login, the App's first, and any whose domain no requested reviewer's entry names; with
  no such entry, every decision.
- **Gated only**: once an App reviewed at the head, or a push kept its approval, its
  latest review's **Needs a human** list is the list, even when empty. Take each item's
  decision and `code` from the review and word its ask from them, since the App's handoff
  can lag it under the same ID; the handoff entry with the item's ID gives only its
  domain, and an item no entry matches is the reviewer's. Another person's handoff still
  adds its decisions. Take no Decisions-table rows and run no gates yourself. Drop a
  decision a person agreed to in an earlier review by this skill only on a sure match: its
  summary names the ID as agreed, the ask is the same, and its code is untouched since.
  Any doubt keeps it.
- **After a push**: a decision of the reviewer's that the App's review at the new head no
  longer lists needs no call now. Keep a `change` or `question` they gave on it unless they
  drop it, as a comment at its line mapped to the new head, or in the summary when it
  doesn't map. With no App review at the new head, the decisions stay as they were.
- **A current code review**: a submitted review at the head, never one this skill posted
  (its summary ends with `<!-- review-decisions -->`), that is the reviewer's own APPROVED
  one (a clean `review-code` pass approves with no body), or one whose body or first new
  inline comment opens with the agent disclosure, as `review-code`'s and the App's do.
  Another bot's review isn't one. A review made only of replies, the author's answers or
  this skill's, isn't a code review. Read them with the
  [reviews query](references/handoff.md).

  A review at the head covers the PR's own diff only when it was judged at the same merge
  base: a handoff's `base` tells which; a review alone doesn't, so when the base may have
  moved since (step 1's last bullet), its coverage is unknown: with no App review at the
  head or approval a push kept, the decisions come from source 3 on the current diff as
  well. A **Second opinion** item (in an App's **Needs a human** list, or a handoff
  decision with no `code`) says the other provider's pass didn't run. Walk it as a
  decision whose ask is to review the whole PR in its place: is anything here wrong or
  risky? By hand, the reviewer may answer it by running `review-code`.

  By hand, with none, ask before step 2: stop and run `review-code` on the PR first
  (recommended), or review the decisions without a code review. Go on only on the second.

  With `--slack`, the host starts you once the App's review at the head is in, the App's
  approval a push kept (its last APPROVED review), or its wait ran out, and names it;
  without that line, look it up as above. That review is the code review, and its
  **Second opinion** item, if any, is walked as above; with none, go to step 2 without one.
- **The PR's own diff** is its merge base with the base branch, and its head: `git fetch
  origin <base SHA> <head>`, then `git merge-base <base SHA> <head>`. Fetch every commit
  you compare, each handoff's too, and stop and say so when one can't be fetched. A
  retarget, or a base branch that took in part of a stack, moves the merge base with the
  same head and base name. With no App review at the head or approval a push kept, when a
  handoff's decisions were judged at another own diff (its `base` and `head`), read the
  delta, find the decisions in it as in source 3, walk each new or changed one, and mark
  each decision it touched.

**Done when:** the head, every decision with its `code` if it has one, the artifacts, and
the code review's state are known.

## 2. Overview

One turn shows only these, in order, opening with the first: no line before it, such as
one about loading the PR, and none after the reply line.

- What the PR does for a user or caller, not its title, in 1–2 sentences naming its
  author; by hand, with its size and head.
- The code review at the head in one line: outcome and link; with none, the code-review
  question by hand, or that none came.
- One line per decision of the reviewer's, `D2 · interface · Should totals be a public
  RPC? · src/totals.ts:40`, and one line naming the rest and whom they went to; with
  none, no line.
- By hand, a time estimate as a range, from the decision count and the reading each
  needs; with `--slack`, one reply line.

With no decision left, send one short message offering `go` to draft the approval.

**Done when:** the reviewer has seen every decision, and by hand the estimate.

## 3. Walk the decisions

One of the reviewer's decisions per turn, in overview order; others' only if asked:

- The decision and its ask, as the one question the reviewer answers.
- Why a person decides it: its gate and `why`.
- What the artifacts say: its Decisions-table row and the review artifact's part on it.
- The code anchors: a few lines at its `code`, plus one call site for an interface.
  They support the call; a code finding you notice goes in a line for the reviewer, never
  in place of the decision. Say what code does only with a cited line. For whether it's
  safe or correct, or a claim holds, link the code review or say none covers it; argue
  for no answer from your own reading.
- What each answer commits the team to, and the risk the evidence shows. The call is the
  reviewer's.

The reviewer answers `agree`, `change` and what, or `question` and what, and may `skip` a
decision or settle the rest at once with `agree with the rest`.

**Done when:** every decision of the reviewer's has their call, or their skip.

## 4. Draft

Draft from the reviewer's calls, following the [comment style](references/comment-writing.md):

- A **change** or **question** on a decision becomes an inline comment at its `code`
  line, or a reply when a thread on that decision exists (its `replyTo`). One with no
  `code`, such as **Second opinion**, goes in the summary.
- The **summary** names each decision and its call, so the author knows what's settled:
  `D1, D3: agreed. D2: see the comment.` It ends with `<!-- review-decisions -->`, which
  tells a later run this review isn't a code review.
- Every body opens with the [agent disclosure](references/disclosure.md); with `--slack`,
  its form without a name.
- The **verdict** is one event: **approve** when the reviewer agreed to all of their decisions and
  there's no comment or reply, with the summary as its body; **comment** otherwise, a
  summary alone included, as when a pushback's line can't take an inline comment. A pushback
  is never an approval.

Write the drafts in a `mktemp -d` folder:

- **By hand**: the verdict, `summary.md`, and `drafts.json` in `github.sh`'s shape, one
  `{"path", "line", "side", "body_file"}` per comment.
- **`--slack`**: the JSON `scripts/drafts.py` documents, with the verdict, and the head
  and merge base the drafts were written at, then `scripts/drafts.py check <file>`. Fix
  what it names.

Run `scripts/github.sh anchors <PR> <list>` on the comments as a JSON list
(`drafts.json`, or the `--slack` file's `comments`). A comment outside the diff can't
post: move its call to the summary.

Show each draft in full as a blockquote with its target (`path:line`, or the thread
link). When a draft changes, show it whole again: what the reviewer agrees to is what
posts. With `--slack`, once the reviewer agrees, end the reply with one line asking them
to press **Post** under it, saying what its verdict does: approves the PR, or posts their
comment review. Then the block, exactly as `check` printed it. A
change after that is a new block; the last one wins.

**Done when:** the reviewer agrees to the drafts as shown, and with `--slack` the reply
ends with their block.

## 5. Post

By hand only; with `--slack` the run ends at step 4.

- Re-check the PR's own diff: `gh pr view <PR> --json headRefOid,baseRefOid`, then fetch
  and compute its merge base as in step 1. When the head or the merge base differs from the
  one the drafts were shown at, find the decisions in the delta, walk each new or changed
  one as in step 3, apply step 1's **After a push**, redo the drafts, and post only after
  the reviewer agrees to them again.
- After the reviewer's explicit go on the drafts as shown, post its verdict's event only,
  with the [posting commands](references/posting.md).
- Requesting changes and merging stay with the reviewer.

**Done when:** each draft is visible at its target, and the links are shared.
