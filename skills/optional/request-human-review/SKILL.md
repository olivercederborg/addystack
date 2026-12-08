---
name: request-human-review
description: Finds which of a PR's decisions need a human, writes the author's verdict on each, and requests the people those verdicts name. Run by the author's agent at mark-ready in a repo whose policy names a review App, and when an author asks whether their PR needs a human.
compatibility: Requires git, gh (authenticated), jq, and python3.
disable-model-invocation: true
metadata:
  layer: optional
---

# Request human review

A human reviews decisions, not code. Code that follows the repo's established patterns
needs a person only when it is a one-way door or a feature-flag change; a decision that
benefits from other people's input does. This skill holds that rule for a PR's author:
their agent finds the gated decisions, the author gives each a verdict on the PR's Gated
line, and a verdict that asks for review requests that person. The author's call is final.

## The gates

A decision needs a human when it is one of these, wherever it was made (the linked issue,
the code, or both):

- **one-way-door**: can't be undone once shipped: data deleted or overwritten for good,
  emails or money sent to customers or partners, or what a partner's system receives. A
  kind of change the repo itself calls a one-way door is one when the change alters what
  that code does; a move or refactor that keeps its behavior gets the deeper review below
  instead, and `gates.py check` refuses a one-way door at code whose sensitive entries all
  keep their behavior. An email a user asks for, sent to their own or new address (a confirmation
  link or a code), isn't one. Neither is when or how often an existing send that moves no
  money retries, which is concurrency, for `blast-radius`, unless a retry can send a partner
  the same write twice: that one is a one-way door. Both hold even where the repo's own list
  names sent emails; money movement keeps its own rule below. For a borderline case, read
  [its examples](references/gate-examples.md#one-way-door).
- **pattern**: a new rule or convention that other code, agents, or people must follow, or
  a change to how everyone works, such as CI, merging, reviewing, or the typechecker. Docs
  and agent instructions count the same way. A choice inside one feature or file, a
  wording fix, one more item in an existing list that adds no rule anyone must follow, or
  a tool setting that's easy to change back and changes nobody's work follows the repo's
  patterns. A rule inside one feature that no lint, doc or shared code makes others follow
  is a choice inside one feature. Code that breaks an existing convention is a review
  finding for the author to fix or justify, not a pattern decision. For a borderline case,
  read [its examples](references/gate-examples.md#pattern).
- **interface**: a contract that outlives one deploy or reaches beyond the repo: a public
  API or webhook, a published spec, a database column or table, a stored event, or a
  queued job's payload. Code that ships together with all its callers, such as a new
  package, export, or internal RPC, is the author's call, and so is a new nullable column
  or table that only this PR's code reads and writes. A column that changes what existing
  rows mean, such as one that starts empty for everyone and gates a feature, still asks,
  as does a new stored event. A queued job's payload asks only when jobs queued by the old
  code can still be waiting when the new code runs. For a borderline case, read [its
  examples](references/gate-examples.md#interface).
- **product**: a decision users meet that is important enough to need other people's
  input: critical for customers (their money or data, who can see or do what, or a known
  regression in a main flow), wide (a main flow for many customers), hard to take back
  once customers have seen or relied on it, or setting direction that later product work
  builds on or that reaches another team's area. A choice inside one screen or an
  app-wide look that's easy to change next week, a tightening that follows a decision
  already made in this PR or a merged one, or the wording of an error or loading message,
  is the author's to take. The author's verdict on the Gated line settles a product
  decision, as it settles every gate, and their call is final.
  For a borderline case, read [its examples](references/gate-examples.md#product).
- **feature-flag**: a feature flag created, even one that starts out reaching nobody, moved
  to a wider stage (such as internal to beta), added to the flags every new account starts
  with, or removed, which gives every account the feature or drops it. Each one asks a
  person, however small, even when it follows the repo's pattern for flags; it takes no
  judgment of importance, as product does. A wording change to a flag's title or
  description, or code behind an existing flag that leaves its stage as it is, doesn't take
  this gate, though another gate may still apply. For a borderline case, read [its
  examples](references/gate-examples.md#feature-flag).

A sensitive area is not a gate. Money movement (code that sends, moves, or books money, or
sets its amount, payee, or timing; a rule that runs before any of that and sets none of
it, such as when an imported file becomes a draft, isn't), authentication or
authorization, tenancy, concurrency (retries, idempotency, races), and dependencies get a
deeper review with `blast-radius`, and its verified findings join the review's. They need
a human only through a decision above, such as a kind the repo's own one-way doors name.
Money movement whose change alters what its code does is always one: in every repo,
`gates.py check` fails on a money-movement area with no one-way-door decision at its code,
unless the area's entry says its change keeps its behavior. It also fails when the PR
changes a lockfile and lists no `dependencies` area, the one sensitive area a script can
see in the diff.

## 1. Read the decisions

- Fetch the PR's body, base and head SHAs, linked issue, and the whole diff
  (`git diff <base>...<head>`), even after a push: a gate judges the PR, not a delta.
- Read the repo's own list of one-way doors at the base, in its PR template and its docs
  on PRs or reviews, when it has one: each change of a listed kind that alters what that
  code does gets a one-way-door entry, except the emails and retries the gate exempts. In
  every repo, so does a money-movement change that alters what its code does.
- Read the Review guide's **Decisions** table first, when there is one. Every row gets an
  entry under its `D<n>`, and a person makes each call once: a row that only scopes,
  enforces, helps or repeats another gated row gets `gate: null` with `why: part of
  <D<n>>`, naming that row. That row's `decision` then carries each folded row's substance as the table
  words it: its reach, every exception and limit, and how it's enforced. The review never
  prints a folded row, and the person answers only what the gated row's `decision` says,
  so a label alone, such as "with D3", drops the row. A one-way door on money
  movement and a feature-flag change are never folded: each keeps its own ask and its own
  verdict. `gates.py check` refuses any folded row at changed money movement's
  `code`, so anchor a folded helper there at its own line.
- Then read the diff and the issue for decisions the table lacks. Give each the next free
  `D<n>`, add its row to the table, and give it an entry under that id, so every gated
  decision has a row the Gated line can name, however many rows the table already holds.
- For each entry, name its gate, or `null` with the precedent it follows as `path:line`
  at the base, or `part of <D<n>>` for a row folded into another. A gate's `why` says
  what makes it one, and its `ask` is the question the person answers, such as "Should
  totals be a public RPC?". When unsure, look for a sibling at the base, then the gate's
  examples; still unsure is a gate.
- List each sensitive area the diff touches with its `path:line`, and `"keeps_behavior":
  true` when the change there is a move or refactor that keeps what that code does. Code
  moved onto a new runner or wrapper with the same key, options, payload and errors keeps
  its behavior, even when what it starts moves money or emails customers: tag it, and give
  it no gate. When it moves money or writes to a partner, it doesn't keep its behavior
  while a job the old runner queued can still run, unless both runners dedupe it on the
  same key: the new runner could send it again, so it stays a one-way door. A `why` that
  says nothing changes there is that tag, not a one-way door.
- Suggest a **split** when more than 5 decisions still need a person, or the PR changes
  behavior in 3 or more review areas and isn't one sweeping rename or codemod: write
  `split` as one or two lines naming a direction by topic or area, in the review's own
  labels, such as "partner writes (D4, D5, D40) apart from the access rules (D6, D21, D26,
  D31, D34, D41)". `gates.py check` fails on the first with no `split`, and once it passes
  it names the review areas the diff touches when there are 3 or more. A split is a
  suggestion for the author. For a borderline case, read [its
  examples](references/gate-examples.md#split).

Write `GATES.json` in a folder of its own (`mktemp -d`), so reviews that run side by side
in one checkout keep their files apart, in the shape `scripts/gates.py` documents, then run
`scripts/gates.py check <PR> GATES.json` and fix what it names.

**Done when:** `gates.py check` names nothing on the PR's current head but gated decisions
with no verdict, which step 3 settles.

## 2. Look deeper where it's sensitive

For each sensitive area, run `blast-radius` on that part of the change, read-only. Verify
its findings, and show the author the ones that hold beside the gated decisions.

**Done when:** every sensitive area has a blast-radius pass, or there is none.

## 3. Mark ready

This is the mark-ready step ready-gate names: run it while the PR is still a draft, before
`gh pr ready`.

- Show the author each gated decision with its label, gate, ask, and code, and who made it
  from its Decisions row: "decided by the agent during build" for a call the agent made
  alone. Name the split when there is one.
- The author gives each one a verdict, in any words: agreed with someone in person, within
  their expertise, not a gate in their view, `review requested from @login` to send it to
  that person, or `review requested` for the person REVIEWERS suggests; or one verdict for
  the whole PR, such as `skipped by author`, or `none` when nothing is gated. An answer they
  gave earlier, such as a `gated` row in the run's decision log about one of this PR's
  D-numbers, can stand as its verdict. When they skipped human review for the whole PR at
  planning, the log holds a `gated` row `skipped by author` covering it: write `skipped by
  author` and ask nothing, even about gated decisions the build found. A skip of some
  decisions, or no answer at planning, leaves the rest to ask. You may state one
  disagreement with a verdict, once; then write it as given.
- Write this PR's verdicts with `scripts/gates.py settle <PR> 'D<n>[, D<m>] <verdict>'…`,
  the Gated line's only writer: it folds the body's own line, then the given segments, and
  writes the line under the Decisions table. Pass only this PR's verdicts, taken from the
  log's rows for its D-numbers yourself: a run's log holds every PR of its stack. When the
  gates found nothing to gate, write `none` (`gates.py settle <PR> none`): in a repo whose
  policy names a review App, ready-gate needs a Gated line on every PR it marks ready. The
  body holds exactly one Gated line, starting its own line: any other `**Gated:**` or
  `**Gated.**`, even an example in a code fence or a comment, is refused. Then rerun
  `gates.py check <PR> GATES.json` until it passes.
- When a verdict asks for review, or the author posted a handoff before, draft the handoff
  with `scripts/handoff.py <PR> GATES.json` and show whom it asks for which decisions, and
  whose request it removes: a verdict that no longer asks for review, such as `skipped by
  author`, removes the requests the last handoff made and posts an empty one. `review
  requested` alone asks the first candidate `.github/REVIEWERS` lists for the decision's
  area, or its second when the first wrote the PR. Stop for the author's go. After it, rerun it with `--disclosure` set
  to the disclosure line and `--send`, while the PR is still a draft, then run `gh pr ready
  <PR>`. The handoff requests each named person, then posts one comment that gives the agent
  running their review each decision sent to them in full; a send that stops partway posts
  nothing, and rerunning it finishes. It refuses a verdict naming the author, and only the
  author can send it.
- After a push, rerun steps 1 and 2 and `gates.py check`: a new gated decision needs its
  verdict, and when a verdict asks for review or the author posted a handoff before, the
  handoff runs again, on the author's go. A handoff rerun asks nobody twice; one whose
  decisions changed posts again and requests again each person whose own decisions changed. To ask the same person again with nothing changed,
  re-request them on GitHub (`scripts/github.sh request <PR> <login>`) on the author's go.

**Done when:** `gates.py check` passes, the Gated line holds the author's verdict on every
gated decision, and each person a verdict sends a decision to has the handoff and a review
request before the PR is marked ready.
