# Gate examples

Borderline cases for each gate in request-human-review's **The gates**, sorted the way a
person would. Read the gate's heading when a decision could go either way, and match the
decision to the closest case by what it changes, not by the files it touches.

## One-way door

**Asks a person**

- A nightly job that permanently deletes records.
- Stripping a secret out of stored events, so the old values can't come back.
- Hard-deleting a duplicate account together with its personal data.
- A retry rule for a money transfer whose outcome is unknown, or one that can send a
  partner the same write twice.
- Writing a user's new email to a partner, in every company they belong to.
- Moving a payment's dispatch onto a new task runner while jobs the old runner queued can
  still run, and the new runner's key doesn't dedupe against them: a payment can go out twice.

**Doesn't ask**

- Moving payment-dispatch code onto a new task runner, with the same key, options and errors,
  when no job the old runner queued can still run, or both dedupe on that key: its
  money-movement entry says `keeps_behavior: true`, even though the task moves money.
- Removing an integration whose account is already closed.
- A confirmation link or code a user asks for, mailed to their own or new address.
- Retrying a failed email every 5 minutes, keyed by an idempotency key so it sends once.
- A rule for when an imported file becomes a draft bill: a draft moves no money and sets no
  amount, payee, or timing, so it isn't money movement, it's easy to change, and nothing
  leaves the system.

## Pattern

**Asks a person**

- A shared function becomes the only way to do something, enforced by a lint rule.
- A new default for every caller, such as no server action sending its input to error
  tracking unless it opts in.
- Agent instructions every agent will follow, such as "every PR closes its issue".
- CI runs only on ready PRs, a new required merge check, or the whole repo switches
  typechecker.

**Doesn't ask**

- A small hook or helper inside one feature.
- One job as the only writer of a feature's records, with no lint, doc or shared code
  making other code follow it.
- Retrying invalid input where the repo's convention is to fail at once: a review finding.
- One new color token for one button, or tuning one database query.
- A CI or scanner setting that's easy to change back and changes nobody's work, such as
  how a job runs a scanner.
- One tweak to an existing agent flow that adds no rule anyone must follow, or one more
  recipe in an existing list.
- The scope, exceptions, enforcement or shared helper of a rule another row already gates,
  such as which services a new request-logging rule covers: folded into that row, whose
  `decision` then spells each one out, such as "Log each request once, at the edge, in every
  service; health checks and file downloads log nothing; a test fails when a handler logs a
  request on its own".

## Interface

**Asks a person**

- A column that starts empty for every existing user and gates what they can do.
- A new stored event.
- A queued job's payload gains a required field, while jobs the old code queued can still
  be waiting.
- A public endpoint changes what it answers.
- A published API spec changes.

**Doesn't ask**

- A new internal package that two apps in the repo use.
- An RPC between the repo's own browser and server code that ships with both.
- A module's exports, or where a module lives for now.
- A nullable rate-limit column that only this PR's code reads and writes.
- A new queued job's payload that ships with its only consumer.

## Product

**Asks a person**

- Who may change a card's security code.
- A password reset signs users out everywhere.
- Onboarding counts as done only once a partner approves.
- Shipping a known regression in a main flow.
- Every email change needs a code.

**Doesn't ask**

- A column's sort order on one screen.
- Where a date sits, or which filters show.
- The wording of an error or loading message.
- Settings users never meet.
- Sending the email-change code to the new address, once a decision already says every
  email change needs a code.
- One background for every form input across the app.

## Feature flag

**Asks a person**

- A new flag for a feature still in internal testing.
- Moving a flag from internal testing to beta.
- Removing a flag, so every account gets the feature.
- Adding a flag to the flags every new account starts with.
- A new flag that a gated row on the same feature already mentions: the flag keeps its own
  row, never folded into the other, so the author gives it a verdict of its own.

**Doesn't ask**

- Rewording a flag's title or description.
- New code behind an existing flag that leaves its stage as it is.
- Whether the company's own account gets an internal flag automatically or only once it is
  stored on it: no customer gets it either way.

## Split

**Suggests a split**

- 16 decisions still needing a person, across writes to a partner and the rules for who
  can see or do what: split the partner writes apart from the access rules.
- One PR changing what billing, auth and exports do together.

**Doesn't**

- A 293-file rename touching every review area: one sweeping change, whatever its spread.
- 4 decisions needing a person, all in one area.
