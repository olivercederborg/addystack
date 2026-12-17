# Lineup and seating

## Who sits

Take the first of these that gives a lineup:

1. **Models named in the ask.** They hold for this council only.
2. **The configured lineup.**
   - When `addy` (Addystack V2) is on the PATH, run `addy models council --all`. A JSON
     list of models is the lineup. A usage line or an error means V2 keeps no council
     lineup; go on.
   - Otherwise, a line that starts with `Council members:` in the user's instructions:
     the project's `CLAUDE.md` or `AGENTS.md`, then the global `~/.claude/CLAUDE.md` or
     `~/.codex/AGENTS.md`, in this form:
     `Council members: <model>, <model>, <model> (<effort> effort)`.
3. **Nothing configured.** List the providers and models available here, ask the user
   once to pick one model per provider, and save the answer as a `Council members:` line
   in their global instructions file. When a tool builds that file, save the line in the
   tool's source instead and rebuild. For Addystack (its tool is
   `python3 <addystack skill folder>/bin/addystack`), that's the file `print-config`
   names under `instructions`; when it names none, add `global.md` as its CONFIG.md
   says. Then run `build`, and check the built file has the line. Save it through
   `addy` instead when `addy --help` lists a command that sets the council lineup. Say
   where you saved it.
   When you run as a delegated task, ask the thread that started you, and leave saving
   to it.

Effort is what the lineup names, or the model's high setting when it names none. Leave
fast or low-latency modes off.

## Distinct providers

A provider is the lab that trains the model: Anthropic, OpenAI, Google. The app that
hosts it doesn't count, so an Anthropic model served through another lab's app is
still Anthropic. Two seats from one provider aren't distinct, even on different models.

When a seat's provider is out (disabled here, its CLI missing, a usage limit), tell the
user which seat and why, and run the smaller council. Fill an empty seat only with a
model from a provider no other seat has. With fewer than two providers, stop and ask
the user how to go on.

## Where seats run

Seats run in the environment of the thread that starts the council: the same machine,
whether that is a laptop, a dev box, or a cloud host. Start them all at once unless that
environment caps how many agents run in parallel; then start the next seat as one
finishes, with the same frozen brief.

- **T3 Code.** Call `orchestrator_capabilities` once; a provider is available when
  its instance is enabled and can run a child task. Its model list is short: before
  calling a named model missing, look for it with `search`. Start each seat with
  `delegate_task`: `task` holds the policy header your instructions require on a child
  task's brief, if any, such as a `Mode:` line, then a line pointing the seat at its
  `brief-<seat>.md`, the same for every seat and nothing else. `target` holds
  `driverKind`, `model`, and `options` (effort is `effort` on `claudeAgent`,
  `reasoningEffort` on `codex`, `thought_level` on `antigravity`). Leave `environmentId` unset, so the seat runs where this thread runs.
  Use `isolation: "worktree"` for implementation seats only. Wait for each completion
  wake; don't poll.
- **Claude Code or Codex alone.** Your own provider's seat runs on your subagent tool
  with its model set. Another provider's seat runs through its CLI in non-interactive
  mode, such as `codex exec`, `claude -p`, or `gemini -p`, with the brief file as the
  prompt and the model and effort flags its `--help` names. Run them in parallel and
  wait for every one to exit.

A seat that fails (an API error, an empty answer, no file) gets one retry on the same
model. A usage limit means the provider is out for this council.
