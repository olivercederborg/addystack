#!/usr/bin/env python3
"""SessionStart, on `compact` only: brings a coordinator thread back to its project after
compaction. The coordinator skill says to read project.md and standing-rules.md after any
compaction, yet of 80 compactions in 23 coordinator sessions to Dec 17, 2026, 56 read
project.md again and 13 read standing-rules.md. Claude Code re-attaches the invoked
skill itself, so this loads the project's files, not the skill.

It loads only in a thread named on a project.md's `Coordinator:` line
(project_md.coordinated), the thread T3CODE_THREAD_ID names. Every other session, a
worker, a child, or a session T3 didn't start, gets nothing. It injects
standing-rules.md in full and points at project.md, which can pass 100,000 characters,
far over the 10,000-character hook limit. ADDYSTACK_ORCHESTRATE overrides the projects
folder."""
import json, os, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import project_md  # noqa: E402

LIMIT = 10_000


def context(thread, root=None):
    """The additionalContext for thread after compaction, or None when it coordinates nothing."""
    parts = []
    for path, _, _ in project_md.coordinated(thread, root):
        folder = path.parent
        part = (f"This thread is the coordinator of `{folder.name}`, and the conversation was just "
                f"compacted. Follow the coordinator skill. Read {path} before anything else.")
        try:
            rules = (folder / "standing-rules.md").read_text().strip()
        except (OSError, UnicodeError):
            rules = ""
        if rules:
            part += f"\n\nIts standing rules, from {folder / 'standing-rules.md'}:\n\n{rules}"
        parts.append(part)
    return "\n\n---\n\n".join(parts) or None


def main():
    try:
        event = json.loads(sys.stdin.read())
    except ValueError:
        return
    if not isinstance(event, dict) or event.get("source") != "compact":
        return
    thread = os.environ.get("T3CODE_THREAD_ID", "").strip()
    loaded = thread and context(thread)
    if not loaded:
        return
    result = {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": loaded}}
    if len(loaded) > LIMIT:
        result["systemMessage"] = (f"⚠️ The coordinator's standing rules are over the hook limit "
                                   f"({len(loaded):,} of {LIMIT:,} characters), so they load as a "
                                   "2,000-character preview.")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
