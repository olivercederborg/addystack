# Machines

- **Placement**: a coordinator runs where its units build, since worktrees, wakes, and
  PR watches don't cross machines. Pick by what the units need, not by where this
  thread runs: a macOS machine when any unit needs macOS (Xcode, simulators,
  macOS-only checks); otherwise a machine whose `t3_project_list` has the repo and
  whose agent cap fits the units' memory, preferring one other than the laptop the
  user works on.
- **Starting**: on the wrong machine, recommend starting it there before Start. On
  that pick, `t3_thread_launch` there with its `environmentId` and `projectId`, and a
  `message` that runs this skill with all this chat agreed (goal, plan, decisions,
  rules) and the `Mode:` line; reply with its link and stop. Otherwise start here.
- **Moving**: `t3_thread_handoff` only proposes moving this thread, so leave Heartbeat on
  here: a declined or failed move keeps the thread here. Once it lands, set up the other
  machine's folder under its own `~/.local/state/orchestrate/` first: Coordinator and
  Checkout lines naming the moved thread and its checkout, Heartbeat `tick` with that
  machine's timer running (`project.py <folder> tick` warns when it isn't), and each
  Watches PR watched again, since watches don't cross machines. Only then set the old
  copy's Heartbeat to `none` with `listen` on the old machine, through ssh or a worker
  there. Until then its timer stops by itself once T3 refuses one send as moved.

## A worker on the other machine

Beyond [t3-delegation's On another machine](t3-delegation.md#on-another-machine):

- **Report-only**: read-only, like a device check or an audit: no PR, no branch.
- **Brief**: ask for its proof's evidence in its final message.
- **Queue**: a worker waiting for that machine's root checkout gets `Waits on: <machine>
  checkout` in the Workers table.
- **Its state**: record its thread's link, which names that machine's environment, and
  its `remoteChild.threadId` and `environmentId` in Workers. The tick can't read it, so on
  its hourly reminder read its status, `itemCount`, and `pendingRequestCount` with
  `t3_thread_read` and that `environmentId`, since `task_status` lags there and its
  question wakes no one here.
