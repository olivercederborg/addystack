# Tick

A timer on each machine runs `scripts/tick.sh` every 10 minutes. For every project folder
under `~/.local/state/orchestrate/` whose Listening Heartbeat is `tick`, it runs
`scripts/project.py <folder> tick --send`, which reads `project.md`, checks the live rows'
threads with `t3 thread show` and their PRs with `gh pr view`, and sends the coordinator's
thread a `<coordinator-tick>` message with `t3 thread send` only when there is news.
Nothing changed, nothing is sent, and no model runs. T3's scheduler can't run a script
without starting a model turn, which is why this is an OS timer and not a `schedule_task`.

## What counts as news

T3 already wakes the coordinator for a `delegate_task` child that completes, a pending
question, and a watched PR's checks, comments, reviews, and conflicts. The tick covers
the rest:

- **Stopped**: a row says `running`, `overdue`, or `unknown`, and its thread stopped and
  stayed stopped through a whole tick: a failed or interrupted run T3 didn't deliver, a
  `t3_thread_launch` worker that finished, or a completion whose row nobody updated.
- **Asked**: the same, for a thread holding a pending question.
- **Stuck**: a thread with no new item for an hour while it runs, or for half an hour
  while it waits on a background task, which the line names: one that can't end, such as
  a loop that matches its own shell or a command a restart killed, never wakes it.
- **Elsewhere**: a live row whose link names another machine's environment, which
  `t3 thread show` can't read: an hourly reminder to read it.
- **PR**: a PR on an open row (`running`, `waiting`, `overdue`, `unknown`, or `stuck`) or
  under Watches merged, closed, reopened, or turned ready or draft since the tick last
  saw it. The first look at a PR only records it.
- **Watch left on**: a PR under Watches that's merged or closed, even at the first look,
  since its watch should go.
- **Unwatched worker PR**: a PR a worker's thread lists, in a repo project.md names, open on
  GitHub, and neither under Watches nor on a row: a worker can't watch it, so its reviews
  wake no one. Sent each tick, not hourly, until it's watched and listed under Watches.
- **Idle draft**: an open draft `gh`'s user opened, on an open row, at one head for 30
  minutes, that no Waits on entry on any row names as `<PR> ← <blocker>`; a one-PR row's
  Waits on names its PR whatever it says, unless it's empty or `none`. Mark it ready, or
  name what it waits on. A push, or leaving draft, restarts its clock.
- **Blocker done**: an open PR whose `<PR> ← <blocker PR>` entry names a PR that merged
  or closed. Clear the entry, then ready or rebase the PR.
- **Owner**: a `#N` or `repo#N` the tick can't resolve, since the checkout is gone or has
  no GitHub origin. With an origin, `#N`, `repo#N`, a range `#20–#22`, and a URL all
  resolve to one `owner/repo#N`, which needs no checkout.
- **Unreadable**: a row with a cell that starts with a live state but whose cells don't
  match the Workers header, or a live row with no thread link.

Each finding except a PR change repeats while it holds, hourly, or each tick for an
unwatched worker PR, so fixing the row or Watches stops it.
While the coordinator's own thread runs, the tick still times its workers but sends
nothing and leaves PRs for later, so its turn settles first. `tick.json` beside
`project.md` holds what it last saw, and when it last read each thread and PR (the
status page dates its card by the oldest); a failed send leaves it unchanged, so the next tick
sends again. A thread or PR it can't read is named on stderr, in the timer's log, with the time
and the CLI's reason. A copy of a project whose coordinator is on another machine's
environment is skipped: T3 here can't read that thread, and that machine's timer ticks it.
So is a copy whose send T3 refused because the thread moved: `tick.json` records the move,
and the copy stays quiet until its Coordinator line links another thread.

## Install

Once per machine, from the coordinator skill's folder. Check that it runs with
`project.py <folder> tick`, which warns while the timer hasn't run in 20 minutes.

macOS:

```sh
python3 -c 'import plistlib, sys
sys.stdout.buffer.write(plistlib.dumps({"Label": "addystack.coordinator-tick",
  "ProgramArguments": ["/bin/sh", sys.argv[1] + "/scripts/tick.sh"], "StartInterval": 600,
  "RunAtLoad": True, "StandardErrorPath": sys.argv[2] + "/Library/Logs/coordinator-tick.log"}))' \
  "$(pwd -P)" "$HOME" > ~/Library/LaunchAgents/addystack.coordinator-tick.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/addystack.coordinator-tick.plist
```

Linux, with lingering on (`loginctl enable-linger`) so it runs without a login:

```sh
mkdir -p ~/.config/systemd/user
printf '[Service]\nType=oneshot\nExecStart=/bin/sh %s/scripts/tick.sh\n' "$(pwd -P)" \
  > ~/.config/systemd/user/coordinator-tick.service
printf '[Timer]\nOnBootSec=2min\nOnUnitActiveSec=10min\n\n[Install]\nWantedBy=timers.target\n' \
  > ~/.config/systemd/user/coordinator-tick.timer
systemctl --user daemon-reload && systemctl --user enable --now coordinator-tick.timer
```

Errors go to `~/Library/Logs/coordinator-tick.log` on macOS and to
`journalctl --user -u coordinator-tick` on Linux.
