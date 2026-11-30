---
description: Show this coordinator project's status overview
allowed-tools: Bash(python3 ~/.claude/skills/coordinator/scripts/project.py:*)
disable-model-invocation: true
---
!`python3 ~/.claude/skills/coordinator/scripts/project.py ~/.local/state/orchestrate status --html --this-thread`

Above is this project's status page, built by the coordinator's status script. Show it as the
coordinator skill's status reference says: pass it to html_render as `html`, exactly as
printed, never by path, with a `height` of about 160 px per open card plus 300. Then end on
the top item of the queue in its `status-data` element. Change nothing else.

If the script printed an error instead of a page, say so in one line and stop.
