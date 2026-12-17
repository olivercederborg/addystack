# Kinds of council

One protocol. Each kind adds the rules below to the brief's access line and deliverable,
and to the ledger. Seats are read-only apart from their answer file and their own
scratch folder, `<folder>/<seat>/`, so the record keeps any file an answer cites,
unless the kind says otherwise; none commits, pushes, posts, or messages anyone.

## Research and advice

Seats may use the web. Ask for sources with URL and date, and a label on each claim. In
the ledger, a fact two seats state differently is a split to check against its source,
not a vote.

## Visual directions

Each seat makes its own direction from the same content, at the same viewport sizes and
states. Show them side by side on one page at the same size, each named by its seat.
Blend nothing: the user picks one, or asks for an iteration.

## Iteration

Freeze the artifact first: copy it into the folder, or name its path and commit. The
next round's brief points at that frozen artifact and quotes the user's feedback
verbatim. Every seat starts from the same artifact, whichever seat made it.

## API and architecture

Each seat gives its shape, the tradeoffs, and what it would cost to reverse. The ledger
compares the shapes against the user's constraints, one row per constraint.

## Review and second opinion

Seats review read-only. As each answer arrives, verify its findings against the code;
edit nothing until every seat finishes the round. Fix real defects only: no tests or
helpers added to answer a nit. When the fixes start to grow the change, stop and ask the
user. Ask for a score out of 10 only when the user asks for scores; then report one row
per seat and round, and write `no score` where a seat gave none.

## Implementation

Each seat builds in its own checkout at the same commit (in T3 Code,
`isolation: "worktree"`), runs the same tests and checks, and reports their output with
its diff. The ledger compares the results the tests and checks show. After the user
picks one, it goes through the project's usual workflow; seats' code is never combined.
