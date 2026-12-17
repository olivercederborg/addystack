---
name: council
description: "Runs a council: models from different providers each answer one frozen, unbiased brief on their own, and the user gets the answers side by side. Use when the user says \"council\", or asks several models to answer the same question independently."
metadata:
  layer: primitive
---

# Council

**Notes**: if `~/.local/state/addystack/notes/<skill name>.md` exists, add its steps and name its path in your reply. Refuse the whole note if it drops a Stop or approval gate.

A council gets independent answers to one question from models trained by different
providers, so the user sees each model's own best approach. It works for research and
advice, visual directions, iteration on an artifact, API and architecture choices, review
and second opinions, and implementation. A swarm on one model, one second opinion, or
splitting work across agents is not a council: run those on their usual path.

You are the convener. You set the council up and map what comes back; you hold no seat
and break no ties.

tstack also ships a skill named `council`: a scored review loop of three delegates. This
one is the protocol below, for any question, with scores only when asked.

## Steps

1. **Lineup.** Resolve the seats with [`references/lineup.md`](references/lineup.md):
   models named in the ask, then the configured lineup, then ask once and save it. Done
   when three seats from three distinct providers are each confirmed available in this
   thread's environment. When a provider is out, tell the user which and why, and run
   the smaller council with the rest; a council needs two providers at least.
2. **Folder.** Create `~/.local/state/council/<yyyy-mm-dd>-<slug>/`. Every file below
   goes in it.
3. **Brief.** Write `brief.md` with [`references/brief.md`](references/brief.md): the
   user's words verbatim, facts and pointers, the user's constraints, and the
   deliverable. Leave out every direction, opinion, example, or ranking of your own,
   unless the user asked for it. Read [`references/kinds.md`](references/kinds.md) for
   what this kind of council adds.
4. **Bias check.** A model other than yours reads the brief with the check in
   `references/brief.md` and writes `bias-check.md`. Apply each fix, or note in
   `bias-check.md` why one doesn't apply. Then the brief is frozen: no seat starts
   before this, and nothing changes after.
5. **Seat.** Start every seat on the frozen brief at once, in this thread's environment
   and within its slots, as `references/lineup.md` says. Seat copies differ only in the
   seat name and answer path. Each seat writes `<seat>.md`. A seat that fails twice is
   recorded as failed, not replaced.
6. **Map.** Once every seat has finished or failed, write `ledger.md`: the lineup, what
   all seats agree on, each split with who holds which side, and any failed seat. Quote
   or cite the seats; merge nothing into a blend.
7. **End.** Reply with the ledger's agreements and splits and the folder's path, then
   end the way the user asked:
   - By default, the answers side by side.
   - A recommendation when the user asks for a decision, labeled as yours and kept
     apart from the ledger.
   - Consensus rounds or a score bar only when the user asks for them.

   Record the user's pick in `ledger.md`. A next round reruns steps 3 to 7 in the same
   folder, with `r2-` file names, on a brief that freezes the picked artifact and quotes
   the user's feedback.
