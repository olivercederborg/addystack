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
- **Moving**: before `t3_thread_handoff`, copy the whole project folder to the other
  machine's `~/.local/state/orchestrate/`, through ssh or a worker there, since it lives
  outside the checkout. The handoff only proposes the move, so leave Heartbeat on here:
  a declined or failed move keeps the thread here. Once it lands, refresh that copy from
  the old machine's folder where you can reach it, since this thread may have written it
  while the move was proposed. Point its Coordinator and Checkout lines at the moved
  thread and its checkout, and set Heartbeat as SKILL.md step 4's tick rule says. Watch
  each Watches PR again, since watches don't cross machines, and handle each one's
  reviews and comments since the handoff, which a new watch never reports. Once
  `project.py <folder> tick` there prints no timer warning and its stderr names no read
  it couldn't make, set the old copy's Heartbeat to `none` with `listen` on the old
  machine, through ssh or a worker there. Its timer already stops by itself once T3
  refuses one send as moved.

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
