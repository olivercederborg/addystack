---
name: review-decisions
description: Walks one requested reviewer through a PR's decisions that need a human, drafts their review, and posts it as them after their go. With --slack it runs in a thread relayed to Slack, never writes to GitHub, and ends each agreed reply with the drafts for a Post button.
compatibility: Requires AddyStack's request-human-review, whose gates it reads, git, gh (authenticated), jq, and python3.
disable-model-invocation: true
metadata:
  layer: optional
---

# Review decisions

A human reviews decisions, not code: only what `request-human-review` names needs a
person. You guide one reviewer through the PR's gated decisions, with its artifacts and
code as support, then draft what they decided. Their call is the review; you make each
call quick and well informed.

**The reviewer** is the one person whose calls count. In a chat it's the developer at the
keyboard (`scripts/github.sh viewer`). With `--slack` it's the login a message names as
the reviewer.

## Surfaces

- **By hand**, the default: a chat with the reviewer. Their explicit go on the drafts as
  shown posts them as the reviewer, in step 5.
- **`--slack`**: you run in a thread a host relays to a Slack thread, and GitHub is
  read-only. Read the [Slack rules](references/slack.md) before your first reply, and
  again on a message that commits were pushed: they set each reply's form, words, naming,
  and what a push changes.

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
- **The reviewer's decisions**: of the App's handoff decisions, those
  `request-human-review`'s `scripts/handoff.py <PR> --for <login>` prints; one the
  handoff lacks is theirs too.
- **Gated only**: once an App reviewed at the head, or a push kept its approval, its
  latest review's **Needs a human** list is the list, even when empty. Take each item's
  decision and `code` from the review and word its ask from them, since the App's handoff
  can lag it under the same ID; `--for` says, by ID or key, whether an item is theirs;
  one the handoff lacks is. Another person's handoff still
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
  decision whose ask is to review the whole PR in its place: did you find nothing here
  wrong or risky? By hand, the reviewer may answer it by running `review-code`.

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
one about loading the PR.

- A count of the reviewer's decisions, marked by the worst gate: `5 decisions need you ·
  1 can't be undone`.
- What the PR does for a user or caller, not its title, in 1–2 sentences naming its
  author; by hand, with its size and head.
- The code review at the head in one line: outcome and link; with none, the code-review
  question by hand, or that none came.
- One line per group (step 3), `1 · admin access · D11, D16`, and one line naming the
  rest and whom they went to; with none, no line.
- By hand, a time estimate as a range, from the decision count and the reading each
  needs.
- Group 1 in full, as step 3 shows a group, ending with its prompt.

With none of theirs left, say in one short message who holds the rest; `go` drafts
step 4's verdict.

**Done when:** the reviewer has seen every group's name and group 1, and by hand the
estimate.

## 3. Walk the decisions

Group the reviewer's decisions, one to three related ones each (one topic or code area),
groups holding a one-way door first. Show one group per turn, in overview order; others'
decisions only if asked. Each decision is a block, one sentence for each part but the
picture:

- **Label and question**: its `D<n>`, or its F-label when it has no `id`, and its ask
  from step 1's source, worded so yes accepts what the PR does, as the one question the
  reviewer answers.
- **What the PR does there**, in plain words, each term the reviewer may not know
  explained in a few words.
- **Why a person decides it**: its gate and `why`.
- **The PR's choice**: `The PR chose X over Y`, Y from its Decisions-table row's
  alternative, or `no other option written down`; never an option of your own. Then who
  chose it, from the row's "Decided by": a person, the agent, or a person and the agent.
  With no row of its own, leave out who chose it; never borrow another row's. A **Second
  opinion** block has no choice, code, or picture.
- **What `agree` commits the team to**: yes to the question, and whom it reaches (every
  customer, a flagged group, test systems), from cited lines or the artifacts.
- **A picture**, only when words aren't enough, 10 lines at most: the shape (types,
  payload, schema) and one call site for an interface, before and after for a changed
  behaviour, one real example walked through for a product rule, the rule's `diff` for a
  pattern.
- **A link** to its entry in the handoff or review, and to its code line when it has one.

Say what code does only with a cited line. For whether it's safe or correct, or a claim
holds, link the code review or say none covers it; argue for no answer from your own
reading. A code finding you notice goes in a line for the reviewer, never in place of the
decision.

**F-labels**: a decision with no `id` gets `F1`, `F2`…, in order of first appearance, each
tied to its key, `<file>:<gate>` from its `code` and gate, as the handoff builds it;
**Second opinion** gets none. After a push the same key keeps its label, since a review
rewords asks and moves lines. A new key takes the next unused number, a removed one's
number is never reused, and when two decisions share a key, a label carries over only to
the one with the same ask; otherwise both are new and no earlier answer carries over.

End each group with a progress line, `D11 ✅ · D16 ⬜ · next D45, D46, D47`, then the
prompt. The reviewer answers each decision `agree`, `change` and what, `question` and what
(a question for the author, drafted in step 4), or `skip`, as in `D11 agree, D16 change:
…`. `agree with both` or `agree with all three` covers the group shown; `agree with the
rest` covers every decision left once each was read: first list any not shown yet, its
label and question on one line each, and take it when the reviewer says it again. A
question to you, such as what a term
means, gets its answer and no draft. With part of a group answered, answer what was asked
and repeat the prompt for what's open; show the next group once each decision in this one
has a call or a skip.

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
- The **verdict** is one event: **approve** when the reviewer agreed to all of their
  decisions, `--for` gives no other requested reviewer one, and there's no comment or
  reply, the summary as its body; **comment** otherwise, a summary alone included,
  as when a pushback's line can't take an inline comment. A pushback is never an approval.

Write the drafts in a `mktemp -d` folder:

- **By hand**: the verdict, `summary.md`, and `drafts.json` in `github.sh`'s shape, one
  `{"path", "line", "side", "body_file"}` per comment.
- **`--slack`**: the JSON `scripts/drafts.py` documents, with the verdict, and the head
  and merge base the drafts were written at, then `scripts/drafts.py check <file>`. Fix
  what it names.

Run `scripts/github.sh anchors <PR> <list>` on the comments as a JSON list
(`drafts.json`, or the `--slack` file's `comments`). A comment outside the diff can't
post: move its call to the summary.

Show one line per decision with its call (`D11 agreed · D16 change · F1 skipped`), then
each draft in full as a blockquote with its target (`path:line`, or the thread link). When
a draft changes, show it whole again: what the reviewer agrees to is what posts. With
`--slack`, once the reviewer agrees, end the reply with one line asking them to press
**Post** under it, saying what its verdict does: posts their comment review, or approves
the PR and with it what they accept, in a few words. Then the block, exactly as `check`
printed it. A change after that is a new block; the last one wins.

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
