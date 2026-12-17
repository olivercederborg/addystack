# Configuring addystack

`addystack` below is short for `python3 ~/.agents/skills/addystack/bin/addystack`, or
`python3 ~/.claude/skills/addystack/bin/addystack` after a Claude-only install.

## Files

Your settings live in `~/.config/addystack/`, which you can keep in your dotfiles:

- `addystack.jsonc` is your config. Keys you leave out use the kit's defaults. Its
  `$schema` documents each key, and [`examples/addystack.jsonc`](examples/addystack.jsonc)
  shows them in use.
- `global.md` holds your own global instructions. The build adds them to the kit's only
  when your config sets `"instructions": "global.md"`. `install` sets it when it moves text
  there. If you create the file yourself, set it too.
- `notes/` holds steps you add to core skills.

## Applying an edit

Run `addystack build`. If you changed `hosts`, `hooks`, `replies`, or `coordinator.statusPage`, run
`addystack install` instead, since those decide what install sets up.

The build overwrites `~/.claude/CLAUDE.md` and `~/.codex/AGENTS.md`, so keep your own
instructions in the file `instructions` names. `addystack print-config` prints the merged config.

## Policy

`policy.defaults` sets how agents work everywhere, and `policy.repos` rules override it
for checkouts matched by `path` or `remote`. The first value listed is the default:

- `planning`: `gated` waits for your approval of the plan, `autonomous` doesn't.
- `trust`: `draft` stops at draft PRs, `gate` merges once the merge gate allows it, and
  `merge-on-go` merges when you say so.
- `mergeWhenApproved`: `false`, or `true` to merge a verified PR as soon as its head is
  approved, by the review App or a person who can push, and its checks pass, with no go
  from you, at `gate` or `merge-on-go`; `draft` ignores it. The merge gate's other checks
  still hold. Only your config sets it.
- `restackOn`: globs of the lint, typecheck, CI, and baseline config files that, changed
  on the base since a PR's Done, make the merge gate ask for a local restack and a fresh
  Done. The kit lists the common ones, such as `**/tsconfig*.json`, `**/oxlint.config.*`,
  `**/oxlint-suppressions.json`, and `.github/workflows/**`. A rule's list replaces the
  kit's, so add a repo's own rule packages there with the kit's globs you keep.
- `pushVia`: `git`, or `gh-stack` to push through `gh stack`.

A repo can commit `.agents/addystack.jsonc` to make these stricter, never looser. It can
also name the GitHub App that reviews its ready PRs, such as
`"review": { "app": "my-reviewer" }`, so every teammate's agents wait for that App's
approval instead of a person's; your config's own `review`, when set, wins, and a
`policy.repos` rule's `"review": null` turns the repo's App off. It can name the skill
that proves a change works in its app, such as `"verifySkill": "verify-app"`, which wins
over yours for that repo, so every teammate's verify-work drives the app the same way. A
key your kit doesn't take there is ignored, and `addystack policy` warns about it, so a
repo can adopt a key a newer kit adds without breaking older ones. To see why an
agent stopped, run `addystack policy --repo <checkout> --explain`.

## Check queue

On macOS and Linux, while its `agent-memory-guard-notice` hook is selected (`hooks.preset`
`all`, or `hooks.enable`), the agent memory guard runs at most `checkQueue.maxChecks` busy type
checks and lints (tsc, tsgo, tsgolint, oxlint, eslint) at once across every agent, and holds a
new one while running checks and test runs use `checkQueue.maxCores` cores or more. A held check waits,
stopped, and resumes when a check finishes or goes idle (under 0.1 cores for 30 seconds);
one that still waits after 15 minutes is killed, and the agent is told why. Test runs
(vitest, jest) count toward the cores only and are never held, since a stop fails their
timeouts; nor is a check that a vitest, jest, or `node --test` run started. On macOS a new
check also waits, up to 15 minutes, while agents' commands together use over 20 GB of memory. `"checkQueue": { "enabled": false }` turns it off. A change
applies after `addystack build`, without restarting the guard.

## Personal coordinator beta

Set `"coordinator": { "beta": true }` in your own `addystack.jsonc`, keeping any
`statusPage` setting. Run `addystack build` on each machine where you want it and
reload host instructions. Use the same coordinator thread. Its in-thread status
shows recorded outcomes alongside the queue. The coordinator identifies affected
workers, passes on feedback and checks the combined result. The CLI rejects a
mismatched brief ID but cannot check what a worker actually tested.

Set `beta` to false or remove it, rebuild and reload to turn it off. Existing
projects keep their decisions, holds, queues and optional Outcome column. The
ordinary workflow can edit waits. A displaced hold moves to Outcome and stays
in force. On return, recheck the original restriction and delivery evidence.
Use `brief --resume` only with evidence of release. The separate local status
page also shows displaced holds alongside current waits, even with the beta off.

## Status page

On macOS, `"coordinator": { "statusPage": true }` keeps a page of every coordinator
project on this machine at `http://localhost:47130/`, and the coordinator opens it as a tab
in T3 Code. `addystack install` starts it as a launchd agent, and stops it once the
setting is off. `addystack doctor` checks that it answers. The coordinator skill's
`references/status-page.md` describes the page.

## Coordinator hands-off gate

`"hooks": { "enable": ["coordinator-hands-off-gate"] }` turns on a hook that denies a
coordinator thread the worker's work: editing files in a git checkout, committing,
restacking, pushing without your go, and rewriting PR descriptions. Run `addystack
install` after adding it. [`hooks/README.md`](hooks/README.md) lists what still passes.

## Agent roles

In T3 Code, `roles` names the `delegate_task` target each agent role runs on: `project`
(the coordinator's project thread), `owner` (a PR owner), `writer` and `hardWriter`
(autopilot's writers for routine and hard layers), and `architect` (architect's third
sketcher). `reviewers.codex` gives a Claude session its second opinion, and
`reviewers.claude` a Codex session's, so the second opinion stays on the other provider
whichever model runs the session. Each target you set replaces the kit's for that role
only, and `addystack print-config` shows them all.

To opt in to GPT 6.3 Astra for project threads, owners and writers, add these roles
to your `addystack.jsonc`. Keep just the rows you want. Architect and reviewers
keep their current targets.

```jsonc
{
  "roles": {
    "project": { "driverKind": "codex", "model": "gpt-6.3-astra", "options": { "reasoningEffort": "high" } },
    "owner": { "driverKind": "codex", "model": "gpt-6.3-astra", "options": { "reasoningEffort": "high" } },
    "writer": { "driverKind": "codex", "model": "gpt-6.3-astra", "options": { "reasoningEffort": "medium" } },
    "hardWriter": { "driverKind": "codex", "model": "gpt-6.3-astra", "options": { "reasoningEffort": "xhigh" } }
  }
}
```

`orchestrator_capabilities` lists each provider's options. Set `reasoningEffort`
for `codex` and `effort` for `claudeAgent`. A model you name
in a request still wins for that task. Claude Code's default `child-fast-mode-off`
hook turns off fast mode on agent launches. With that hook enabled, omit
`fastMode` or set it to false on Claude targets, including project launches.

New project and owner threads use the role's model and options. For a role you
omit, they prefer the standard `claudeAgent` instance when eligible. A custom
Claude instance works too.

When you start a project in an existing chat without setting `roles.project`,
the coordinator applies the default model and effort only on the standard
`claudeAgent` instance with the matching driver. All other chats, including
custom Claude, keep their selection. Neither case prompts you.
If you set `roles.project`, even to the default, a mismatch in driver, model or
any option you specified prompts you to switch in T3 or keep the current selection.

`reviewers.fallback` reviews when the other provider's reviewer fails to start, fails,
or is cut off at a time cap you or the skill set, such as
`{ "driverKind": "antigravity", "model": "gemini-4-neon", "options": { "thought_level": "high" } }`.
It's `null` by default, and the round then goes on with one reviewer. The fallback never
runs beside a reviewer that finished.

## Notes

To add a step to a core skill, write `notes/<skill>.md`, such as `notes/verify-work.md`
containing "Also run `make lint`.", and run `addystack build`. A skill refuses a note that
drops one of its stops or approval gates. To remove a step, install your own skill under
another name.
