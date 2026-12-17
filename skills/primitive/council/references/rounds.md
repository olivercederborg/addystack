# Later rounds

Round N lives in `r<N>/` beside the earlier rounds, which stay as they are. It has round
1's files (`brief.md`, `bias-check.md`, `brief-<seat>.md`, `<seat>.md`, `<seat>/`,
`ledger.md`) and runs steps 3 to 7 the same way: a bias-checked brief, frozen before any
seat starts, the same seats, and a provider count before mapping. Round 1's answers stay
each seat's independent position; later rounds add to them.

Later rounds stop at the user's word, or after three rounds unless the user sets another
cap. At the cap, report what is agreed and each split still open, with who holds which
side.

## The user's feedback

The brief follows `references/kinds.md`'s Iteration: it points at the frozen artifact
and quotes the user's feedback. It ends the way round 1 did.

## Consensus

Only when the user asks the seats to agree. The brief is round 1's brief plus every
seat's answer from the round before, each named by its seat, and that round's ledger.
In the template, "You won't see the others' work" becomes "You'll see every seat's
answer from the last round, yours too", and the bias check treats those answers and
the ledger as the round's facts. Each seat answers every open split with accept, accept
with a change (stated), or object (with why), then gives its revised answer. Consensus is every seat accepting the same
position on every split with no change. The agreed result is the seats' own text; you
still merge nothing.

## Scores

Only when the user asks for scores. Each seat scores the artifact out of 10 and names
what cost it points. Report one row per seat and one column per round, with `no score`
where a seat gave none; never fill a score in. Scores alone end after one round.

**Score bar.** When the user names a bar ("until every seat gives 9"), rounds go on:
between rounds, fix what `references/kinds.md`'s Review allows, and point the next brief
at the artifact's new state, such as its commit. Stop when every seat meets the bar. A
seat that gives no score hasn't met it.
