---
name: request-human-review
description: Decides whether a PR needs a human's approval, so its author learns which decisions need a human and can request one. Use when an author asks whether their PR needs a human reviewer.
compatibility: Requires git, gh (authenticated), jq, and python3.
disable-model-invocation: true
metadata:
  layer: optional
---

# Request human review

A human reviews decisions, not code. Code that follows the repo's established patterns
needs a person only when it is a one-way door or a feature-flag change; a decision that
benefits from other people's input does. This skill holds that rule once, for both sides of
a PR: the unattended reviewer that approves what needs no human, and the author who wants
to know whether a person must look.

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
  is the author's to take. Only someone other than the PR's author settles a product
  decision: their earlier review of this PR, or a spec, ADR, or design already merged; an
  issue or plan doesn't.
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
  (`git diff <base>...<head>`), even on a re-review: a gate judges the PR, not a delta.
- Read the repo's own list of one-way doors at the base, in its PR template and its docs
  on PRs or reviews, when it has one: each change of a listed kind that alters what that
  code does gets a one-way-door entry, except the emails and retries the gate exempts. In
  every repo, so does a money-movement change that alters what its code does.
- Read the Review guide's **Decisions** table first, when there is one. Every row gets an
  entry under its `D<n>`, and a person makes each call once: a row that only scopes,
  enforces, helps or repeats another gated row gets `gate: null` with `why: part of
  <label>`, the label being that row's `D<n>`, or the review's own label for a decision the
  table lacks. That row's `decision` then carries each folded row's substance as the table
  words it: its reach, every exception and limit, and how it's enforced. The review never
  prints a folded row, and the person answers only what the gated row's `decision` says,
  so a label alone, such as "with D3", drops the row. A one-way door on money
  movement and a feature-flag change are never folded: each keeps its own ask and its own
  area's reviewer. `gates.py check` refuses any folded row at changed money movement's
  `code`, so anchor a folded helper there at its own line.
- Then read the diff and the issue for decisions the table lacks, and give each an entry
  with `"id": null`.
- For each entry, name its gate, or `null` with the precedent it follows as `path:line`
  at the base, or `part of <label>` for a row folded into another. A gate's `why` says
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
  suggestion: an unattended reviewer acts the same with or without it. For a borderline
  case, read [its examples](references/gate-examples.md#split).

Write `GATES.json` in a folder of its own (`mktemp -d`), so reviews that run side by side
in one checkout keep their files apart, in the shape `scripts/gates.py` documents, then run
`scripts/gates.py check <PR> GATES.json` and fix what it names.

**Done when:** `gates.py check` passes on the PR's current head.

## 2. Look deeper where it's sensitive

For each sensitive area, run `blast-radius` on that part of the change, read-only. Verify
its findings as the review verifies its own, and add the ones that hold to the review's
findings, with `holds` set by the review's rule.

**Done when:** every sensitive area has a blast-radius pass, or there is none.

## 3. Act

The **handoff** follows a needs-human review, through `scripts/handoff.py`: a PR comment
that gives the agent running the human's review every gated decision in full, then a review
request. It reads `.github/REVIEWERS` at the PR's base: each decision's domain is the one
its code is in, or the PR's main change's when its file is in no domain, such as an ADR. For
the PR's main area (the domain with the most decisions among those listing a P1 or P2 other
than the author, else the one with the most decisions, ties going by name), it asks whoever
scores highest among everyone the file names but the author and anyone already asked, or,
when everyone free is already asked, keeps one of them on it without a new request: the
domain's P1, P2 or P3 points from the settings above REVIEWERS' first domain, less their
open review asks and their share of recent reviews, as `scripts/standing.py` counts them
(`scripts/reviewers.py` names the settings). Each other domain the people picked so far
aren't P1 or P2 of is scored the same way, except that someone already asked may take it
without a new request, and anyone already asked or picked gets the `reuse` points: one
person reviewing several areas is slightly preferred to asking another, though an owner of
the area wins a tie. Nobody away is asked: a public Busy status on GitHub (the App can't see
one shown only to the organization), or no PR, review, comment or authored commit in the
last 3 working days. Nor is someone whose review request was removed from the PR, until
anyone requests them again. The comment names each person skipped and why, or says nobody
could be asked. A domain with nobody listed gives nobody points, and someone already
requested, who has reviewed this head, or who is picked for another domain covers it.
Someone already requested, or whose review of this head stands, covers the domains they're
P1 or P2 of, and whomever its own earlier handoff picked for a domain keeps it while they're
requested or their review of this head stands. A re-review with the same decisions as its
own last handoff posts no new one, unless it asks someone new or someone now holds an area
they didn't. A base without REVIEWERS hands off nothing, and one without the settings stops
the handoff with the missing line named.

Report each gated decision to the author with its gate and code, the split when there is
one, and `scripts/gates.py decide GATES.json`'s line: what an unattended reviewer will do.
Add a decision the table lacks to it. When a decision needs a human, draft the handoff with
`scripts/handoff.py <PR> GATES.json` and show its suggested reviewer and why. The author
may name the reviewer instead (`--reviewer LOGIN`), anyone with write access but
themselves; when the draft's `uncovered` lists domains, say in one line that their pick
isn't P1 or P2 there and offer to request those domains' picks too (`--with-suggested`),
with only their pick as the default. After their go, rerun it with `--disclosure` set to the
disclosure line and `--send`. An unattended review still hands off on its own later, and
may still request a domain's P1 the author's pick doesn't cover.

An App's unattended review runs the gates and steps 1 and 2 through its own skill, which
posts its outcome with its own writer and hands off with `scripts/handoff.py`, so these
steps and the scripts' usage are its contract too.

**Done when:** the author has the gated decisions and, after their go, the handoff's comment
and request.
