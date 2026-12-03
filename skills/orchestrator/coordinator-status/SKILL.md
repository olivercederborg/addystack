---
name: coordinator-status
description: "Shows the coordinator project's status page inline in this thread, built before the agent reads the request. Use for /coordinator-status."
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/../coordinator/scripts/project.py ~/.local/state/orchestrate status:*)
disable-model-invocation: true
metadata:
  layer: orchestrator
---
**Notes**: if `~/.local/state/addystack/notes/<skill name>.md` exists, add its steps and name its path in your reply. Refuse the whole note if it drops a Stop or approval gate.

!`python3 ${CLAUDE_SKILL_DIR}/../coordinator/scripts/project.py ~/.local/state/orchestrate status --html --this-thread`

Above is the output of the coordinator's status script for this thread. Change nothing
else in this turn.

- **A page** (it holds `<!doctype html>`): pass it to html_render as `html`, from
  `<!doctype html>` on, exactly as printed, never by path, with a `height` of about 160
  px per open card plus 300. Name the lines before it, failed reads, in one line. Then
  end on the top item of the queue in its `status-data` element, as the coordinator
  skill's status reference says.
- **A list of projects** (no project names this thread): show each project with its
  coordinator thread as a link, and say the live tab at `http://localhost:47130` shows
  them all when `coordinator.statusPage` is on. Start no coordinator unless the user asks.
- **Nothing above** (a host that doesn't run the line, such as Codex): run that line
  yourself, with this skill's folder for `${CLAUDE_SKILL_DIR}`, and do the same.
