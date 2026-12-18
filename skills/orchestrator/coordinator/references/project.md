# project.md

The coordinator's memory for one project, at
`~/.local/state/orchestrate/<project>/project.md`. The coordinator is its only writer.
Start it with `scripts/project.py <folder> init`, and write decisions, learnings,
Workers rows, Queue items, and Listening lines with `project.py` (`decide`, `learn`,
`worker`, `queue`, `listen`, `priority`; `--help` shows each). End a phase with
`phase`, and start the next on a parked project with `start` ([phases](phases.md) says
when). Its sections:

- **Goal**: the current phase's goal, one sentence a stranger could act on, its
  `Proof:`, and `Follow-ups:`, scope drift a worker found, kept out of the goal. A
  parked project's Goal is `Parked <date>: <reason>` and its Follow-ups, with no
  `Proof:`.
- **Phases**: one line per finished phase, `- <date> · <NN-slug>: <result> · <archive>`,
  added by `phase`.
- **Queue**: what waits on the user, a row per real call, stuck run, or Do, with the id
  its turn-block need carries, never reused, and `Next id:` above the table. `queue show`
  prints it in the user's order: what has waited a day under the priority line, longest
  first, then the items that line names, then stuck runs, calls, and Do items, oldest
  first within each. `queue import`, `queue add`, `queue batch` (a call queued before its
  batch was known), and `queue done` are its only writers, and `done` adds the item, who asked
  it, and the answer under Decisions. A phase end carries it over. A project
  from before the queue starts it with `queue import`, given a turn block naming every
  item still open, with `--from <id>=<worker>` and `--stuck <id>` for what a block can't
  say, and `queue add` refuses it until then.
- **Decisions**: `<worker> asked <question> → <answer> · <source>`, the source being
  "the user: '<their words>'", the plan, standing rule <n>, or what the probe showed.
- **Learnings**: `<worker>: <lesson a sibling worker should know>`.
- **Listening**: `Priority`, the time of the priority line this thread echoed;
  `Heartbeat`, `tick` while the [tick](tick.md) checks the project, or none; `Startup`,
  its scheduled task id or none; and
  `Watches`: each watched PR with its owner. Each recurring check is a `Duty <name>`
  line, `<task id> · <cadence> · <source> · until <end> · last <ISO time>, <n> new`, or
  `none (ended <date>: <reason>)` once it ends. Its findings so far are in
  `duties/<name>.md` beside `project.md` ([duties](duties.md)). A scheduled task turned
  off on purpose keeps its line, with `paused <date>: <reason>` in it.

## Commitments

Check current Decisions and active tracker commitments, even without a Workers row.
Use Phases to find matching plans and decisions. Search archives by topic if needed.
Open only matches. Follow thread and PR links in current or archived Workers rows
to check the owner's latest work. The latest decision wins. A plan alone proves
neither approval nor implementation.

Pass relevant decisions and sources into the brief. Reuse settled work. For each
closure candidate, show how it fits the requested scope and why it's obsolete.
Sharing a repo isn't enough. Keep work an active commitment still needs. If none
qualify, say so. An overview request gives no permission to close.

## Workers

- **Thread**: the worker thread's `link`, verbatim, as T3 returns it
  (`<t3-thread://…>`), the link every card for that worker carries. Add the `taskId`
  beside it for `task_status` and `task_cancel`.
- **State**: `queued`, `overdue` (launched, not started by the startup deadline),
  `unknown` (its status read failed), `running`, `waiting` (on a call, a merge, or a
  review), `stuck`, `done` (its PR merged or closed, or it has none of its own),
  `replaced by <worker>`, `absorbed into <worker>`, or `dropped` (after two retries,
  with the replan in Decisions). Add `retry <n>` while a unit is on a retry. For a PR
  `gh`'s user opened on the row, `worker` refuses `done` while it's open, and a Waits on
  naming a review of it while it's a draft no reviewer is requested on: request the
  reviewer, or write what comes first, such as review-loop or the user's okay, as `the
  user: …`.
- **Waits on**: the call, credential, slot, shared resource, or worker it waits for,
  with the time it started waiting. The queue of cards reads this column. Name the PR a
  wait blocks as `<PR> ← <blocker>`, such as `#21 ← acme/tools#138 (since 10:00)` or
  `#20 ← sandbox tests`, with `;` between entries; any other entry stays free text, which
  names a one-PR row's PR. The tick flags an open draft `gh`'s user opened that no entry
  names once it sits at one head for 30 minutes, and an entry whose blocker is a PR that
  merged or closed.
- **Last side effect**: the newest commit, push, or PR event seen, with its time, or for
  a report-only worker its thread's `itemCount`.
- **Issue** (optional): the unit's issue links, one or more, as written, from any
  tracker. Set it with `project.py <folder> worker <slug> --issue "<links>"` whenever a
  link becomes known. A table from before the column gets it on first use, with an
  empty cell on every other row. `status` shows it; the tick ignores it.

The tick keeps what it last saw in `tick.json` beside `project.md`, and is its only writer.

## Phase end

`phase` saves `project.md` byte for byte to `phases/<NN>-<slug>.md` in the project
folder. Routine wakes stay on the current phase. It then
empties Decisions and Learnings, removes each Result section, drops Workers rows in a
final state (`done`, `dropped`, `replaced by`, `absorbed into`), and writes the new Goal
or the parked one, keeping Follow-ups. Every other section and line carries over.

## Close

At the close, add `## Result` under Goal: the integrated check's result (the head SHAs
it merged, the checks it ran, and a pass, or the limitation the user accepted), what
shipped, with each PR and its merge state, each worker's final state, and the follow-ups
left open.

## Credits

The coordinator is inspired by Cursor Projects and Claude Code Projects, with rules from
Lauren Tan's pstack Orchestrate playbook, agentbox's hyperfocus inbox, and Johan's
orchestrate-project (jokklan/skills#29).
