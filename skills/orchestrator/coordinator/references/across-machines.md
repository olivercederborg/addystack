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
  rules) and the `Mode:` line; reply with its link and stop. Otherwise start here. The
  other machine keeps its folder and reports under its own `~/.local/state/orchestrate/`.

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
- **Group**: keep a `delegate_task` worker there beside this thread in T3's sidebar. Take
  the group from this thread's row in `t3_thread_list`; when it has none, make one with a
  new UUID and the project's name and put this thread in it with `t3_thread_group`. Then
  group the worker's `remoteChild.threadId` with its `environmentId`. A
  `t3_thread_launch` worker joins this thread's group by itself, and a child on this
  machine gets none, since it's a sub-thread the sidebar doesn't list. When the tool says
  thread groups is off, go on without one.
