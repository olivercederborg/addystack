<!-- Copy of shared/t3-delegation.md, written by scripts/sync-copies.py: edit the source, then run the script. -->
# Delegating in T3 Code

T3 Code's `t3-code` MCP server runs a task on any provider as a child thread of this
one.

## Once per session

- Load `orchestrator_capabilities`, `delegate_task`, `task_status`, and `task_cancel`
  together. In Claude Code that is one `ToolSearch` with `select:`. Call
  `orchestrator_capabilities` once per thread, before the first `delegate_task`.
- Read the `roles` and `reviewers` targets from `<kit>/bin/addystack print-config`
  (`<kit>` is addystack's folder). A missing user config already gives the defaults.
  If the command fails, report the error and pause delegation until it succeeds.
- Use the Roles and Reviewers tables for the targets they cover. For other tasks,
  follow the calling skill or, for Codex's model, `~/.codex/config.toml`.
  Check the model's options in `orchestrator_capabilities`. Effort is `effort` on
  `claudeAgent` and `reasoningEffort` on `codex`. An unsupported model or option
  fails before the child starts.
- After `delegate_task` returns a failure for an optional review, say so. When it was
  the other provider's reviewer, run the Reviewers **Fallback** in its place for the
  rest of the session, or without one, continue without the second model, as the skill
  says.

## Roles

Each role's `target` is its key under `roles`, unless the user names another model for
the task:

| Role | `roles` key |
|---|---|
| Project thread: runs a multi-PR project | `project` |
| PR owner: a project worker or an owner thread | `owner` |
| Writer: a routine layer | `writer` |
| Writer: a layer marked hard | `hardWriter` |
| Third sketcher: architect | `architect` |

By default, Fable 5.2 sketches architect's third design and writes a layer only when the
user names it for the task. It has its own weekly allowance, which a thread that runs for
hours, such as a project thread, a PR owner, or a reviewer, drains in one evening.

Run a worker, writer, or sketcher through `delegate_task`, even when the model matches
yours, so the model and effort are set. Report a failed layer or sketch and leave it
undone. Verifiers keep the models their own skills name.

For project and owner threads, treat a model the user names as explicit.
Otherwise, after `print-config` succeeds, read
`<kit>/bin/addystack print-config --layers`. A role is inherited if the `user`
layer is missing or omits its key under `data.roles`.

**New thread.** Pass the target as `modelSelection` to `t3_thread_launch`. Keep
`model` and the `options` object. For `instanceId`, use a `providerInstanceId` from
the destination's `orchestrator_capabilities` with matching `driverKind`. Check
provider constraints and skip disabled instances. For an inherited role, prefer
`claudeAgent` when eligible. Otherwise prefer the parent's instance, then the
first eligible match. If none matches, report it and stop the launch.

**Starting a project in an existing chat.** Keep a model the user named for
this thread. Otherwise call `t3_thread_configure` without arguments. Match
`modelSelection.instanceId` to `providerInstanceId` in `orchestrator_capabilities`
to get the chat's `driverKind`. Compare the driver, model and only the project
target's specified options (by `id` and `value`). On a match, continue. On a
mismatch, stay on the same instance while the turn is active.

- **Inherited project role.** Only if both `instanceId` and `driverKind` are
  `claudeAgent`, call `t3_thread_configure` with the same `instanceId` and the
  default project model and options in `modelSelection`. On every other instance,
  including custom Claude, keep the current selection. Continue without asking.
- **Explicit `data.roles.project`, even the default.** Name the selection to
  pick in T3 and wait for the user to switch or keep the current one.

## Reviewers

A child on the other provider that reviews work, such as a PR, a plan, a transcript, or
another child's diff, runs on that provider's row, its key under `reviewers`, unless its
skill or the user names another model:

| Reviewer | `reviewers` key |
|---|---|
| Codex | `codex` |
| Claude | `claude` |

Give a reviewer `role: "review"` and the title `◎ <PR #N or unit> r<round> · <reviewer
model>`, such as `◎ #312 r1 · gpt-6.1-terra`. Graders and sketchers take another role.

**Fallback.** When the other provider's reviewer fails to start, fails, or is cut off
at a time cap the user or the calling skill set, read `reviewers.fallback`. At the cap,
first call `task_cancel` with the `taskId`. On `cancel_requested`, wait for the run to
end with `t3_thread_wait` on `childThreadId` (on another machine, use
`remoteChild.threadId` and its `environmentId`). If either returns `completed`, skip
fallback and [use that review](#reading-a-child-or-thread).

Run a configured fallback with the same `task`, `role` and `interactionMode` and its
own model in the title. Label the round or pass
**fallback: <model>** with the reason, as in **fallback: gemini-4-neon**, Codex cut off
at 15 minutes. When it's `null`, or the fallback fails too, go on as the calling skill
says for a failed reviewer. The fallback stands in only for the other provider's reviewer that didn't
finish: it never runs beside one that did, and never in place of this provider's own
review.

## The call

- **`task`** carries everything the child needs. The child sees only this text, never
  this conversation, so pass files by absolute path. When the user's instructions give
  the target repo a mode, start `task` with its `Mode:` line. End it with the report
  block below.
- **`target`** names `driverKind` (`codex`, `claudeAgent`) and `model`. Always name the
  model: switching provider without one takes that provider's first listed model. Set
  `options`, such as effort, from the values in Once per session.
- **`clientRequestId`** is a stable key per task, so a retry returns the same task.
- Use the default `async`, or `mode: "wait"` when this turn needs the result.
  Keep the `taskId`. A question or approval can end the wait. Route it to whoever
  can answer. `waitTimedOut: true` leaves the child running.
- **While work remains**, including `waiting_for_children`, follow `next` and let
  completion wake you. Never poll a running delegate or start a replacement on a
  wait timeout.
- If `t3_thread_wait` times out and returns `next`, end the turn. Otherwise on
  timeout, call it again.

## On another machine

`t3_environment_links` lists the user's other machines, such as `buildbox`, and whether
each answers now. Send a child there when it would load the laptop for long, as a Codex
review, verify-work, or a browser run does, and everything it reads is pushed. When the
machine isn't `reachable`, run the child here and say so in your report.

- **Target**: add `environmentId` to `target`, and take `projectId` from
  `t3_project_list` with that `environmentId`, since this machine's project ids don't
  exist there.
- **Checkout**: the child runs in that project's root checkout, on whatever branch it
  holds, and has none of this machine's commits until it fetches them, pushed ones
  included. `isolation: "worktree"` is rejected there. So a `delegate_task` child there
  reads a branch without checking it out: `git fetch origin <base> <branch>`, then
  `git diff origin/<base>...origin/<branch>`. A child that checks out, builds, tests, or
  writes is a `t3_thread_launch` with `environmentId` and a `worktree`
  `workspaceStrategy` on the pushed branch.
- **One at a time**: every `delegate_task` child there shares that project's root
  checkout, so run one per project at a time and queue the rest. A `t3_thread_launch`
  worktree child has its own checkout and doesn't wait its turn.
- **Waiting**: start with `mode: "async"`. Follow `next` when present. Otherwise,
  if still running, wait directly since local status and wakes can lag. Use
  `t3_thread_wait` with `remoteChild.threadId`, its `environmentId` and
  `untilDelegatedWorkSettled: true`. [Read the result](#reading-a-child-or-thread)
  on that machine.
- **Report**: write the report path with that machine's home, such as `/home/<user>` on
  Linux, and open it with `ssh <machine> cat <path>`.
- **Settle**: the child is a top-level thread on that machine, so it shows in its
  sidebar. Once you've read its result, settle it with `t3_thread_organize`, passing its
  `environmentId`.

## The report

Keep the child's last message short. Put the evidence in a file.
End `task` with this block, filling in the path:

```text
Report. Write your full report to <path>: every check with its output, the tests you
added, grounding, evidence, and anything else worth keeping. Then end with a message to
the parent agent holding only these, one line per entry, and leaving out an empty item:
1. Status: done, partial, blocked, or failed, the verdict, and what works now.
2. Branch and head SHA, then each commit as `<sha> <subject>`.
3. Each new or changed interface a later step builds on, such as a type, route, file,
   or prompt, as its signature.
4. Each finding the task asked for, with its `file:line`.
5. Each check you ran, with its result.
6. The calls you made that a reviewer would ask about, as show-me-your-work's
   `scripts/decisions-table.sh --calls <log>` prints them from the log your task names,
   then each deviation and what you didn't verify.
7. Any Decision or Deviation card, in full.
8. Full report: <path>.
9. With a `Project:` line in this brief, a turn block whose `project` is that name
   (the Turn block section of the user's reply rules: the `replies.rules` file
   `<kit>/bin/addystack print-config` names, or their instructions when it's null, or
   `<kit>/references/turn-block.md` when neither has one).
```

- **`<path>`** is `<home>/.local/state/orchestrate/reports/<clientRequestId>-<six random
  hex characters>.md`, with the home directory spelled out. The suffix keeps tasks that
  reuse a `clientRequestId` apart.
- **A read-only child**, such as a reviewer or a sketcher in `interactionMode: "plan"`,
  gets no block: it can't write the file, and its findings or sketch are the result
  itself.
- **An eval player** keeps the brief `evals.py` writes, since its reply is under test.
- **Open the file** when a step needs the detail: a PR's checks and evidence, a
  verify-work packet, a decision log's evidence, or a claim to check.

## Reading a child or thread

Use one result per task. Reading a summary or final message marks it delivered,
even on a status read. Finish truncated text and ignore duplicate notices.

- Use the result in the wake or the `summary` when `workState` is `result_available`.
- On a completion wake without a result you still need, call `task_status` once.
- When `task_cancel` or `t3_thread_wait` reports a finished run and you still need
  its result, read its final message with `t3_thread_read` without waiting for a wake.
  Match the run (`resultRun` when supplied). If it has no result, report that gap.

`t3_thread_read` returns the newest page by default. Keep the same thread, environment
and view (`messages` by default, `activity` for commands) across reads.

- **Status**: use `limit: 1` and `maxCharsPerItem: 200`. Read status, branch and
  pull requests from `thread`.
- **Older pages**: pass `beforePosition: earlierPosition` while that cursor exists.
- **From the start**: use `afterPosition: -1`. Page forward with
  `afterPosition: nextPosition` while `hasMore` is true. Save the newest page's
  `nextPosition` for new items.
- **Cut-off text**: while `textTruncated` is true, append chunks using the same
  `itemId` and `textOffset: nextTextOffset`. Keep the page cursor separate.

Use reads for inspection. Sending to an idle thread starts a new run.
