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
far over the 10,000-character hook limit. When the rules don't fit under that limit,
where Claude Code shows the model only a 2,000-character preview, it names both files
of every project to read instead. ADDYSTACK_ORCHESTRATE overrides the projects folder.

The reminder alone didn't hold: on Dec 30, 2026 a coordinator's second call after a
compaction was a `gh stack push` of a worker's stack, and it went on doing workers' work.
So the compaction also records what the thread owes ($ADDYSTACK_STATE/coordinator-compact/,
by default under ~/.local/state/addystack): the coordinator skill and each project's
project.md and standing-rules.md. Run with --gate as PreToolUse on every tool, it denies
the session's calls other than reading (READERS) until a Skill call has loaded the
coordinator skill and the Read tool has read each file, at any offset; a file moved or
deleted since the compaction is owed no more, so a thread can't stay stuck on it, and each
denial names the record. With --paid as
PostToolUse on Skill and Read, it strikes each from the record once its call succeeded,
so a call still running or one that failed pays nothing, and removes the record when
nothing is left. A subagent's call (`agent_id` in its input) passes, since a verifier started before
the compaction isn't the coordinator. Any error or doubt passes."""
import fcntl, hashlib, json, os, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import project_md  # noqa: E402

LIMIT = 10_000


def context(thread, root=None):
    """The additionalContext for thread after compaction, or None when it coordinates nothing."""
    folders = [path.parent for path, _, _ in project_md.coordinated(thread, root)]
    parts = []
    for folder in folders:
        part = (f"This thread is the coordinator of `{folder.name}`, and the conversation was just "
                f"compacted. Follow the coordinator skill. Read {folder / 'project.md'} before anything else.")
        try:
            rules = (folder / "standing-rules.md").read_text().strip()
        except (OSError, UnicodeError):
            rules = ""
        if rules:
            part += f"\n\nIts standing rules, from {folder / 'standing-rules.md'}:\n\n{rules}"
        parts.append(part)
    loaded = "\n\n---\n\n".join(parts)
    if len(loaded) <= LIMIT:
        return loaded or None
    files = "\n".join(f"- {folder / name}" for folder in folders for name in ("project.md", "standing-rules.md"))
    return ("This thread is a coordinator, and the conversation was just compacted. Follow the "
            f"coordinator skill. Read each of these files before anything else:\n\n{files}")


# The tools a coordinator may call before it has reloaded its project: they only read.
READERS = {"Read", "Grep", "Glob", "LS", "Skill", "ToolSearch"}
SKILL = "the coordinator skill"


def record(session):
    """The file that holds what session owes after its compaction."""
    folder = pathlib.Path(os.environ.get("ADDYSTACK_STATE", "~/.local/state/addystack")).expanduser()
    return folder / "coordinator-compact" / f"{hashlib.sha256(session.encode()).hexdigest()[:32]}.json"


def owe(session, thread, root=None):
    """Records that session owes the coordinator skill and each project file of thread."""
    files = [str(path.parent / name) for path, _, _ in project_md.coordinated(thread, root)
             for name in ("project.md", "standing-rules.md") if (path.parent / name).is_file()]
    if files:
        path = record(session)
        path.parent.mkdir(parents=True, exist_ok=True)
        publish(path, [SKILL, *files])


def publish(path, owed):
    """Replaces the record whole, so the gate, which reads it without the lock, never sees it half-written."""
    temporary = path.with_suffix(f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(owed))
    os.replace(temporary, path)


def paid(tool, args):
    """What a call loads of what a compacted coordinator owes: the coordinator skill, or a file it reads."""
    if tool == "Skill" and str(args.get("skill", "")).split(":")[-1] == "coordinator":
        return SKILL
    if tool == "Read" and isinstance(args.get("file_path"), str):
        return os.path.realpath(args["file_path"])
    return None


def owed_record(event):
    """The record of what this call's session owes, or None: none recorded, or a subagent's call."""
    session = event.get("session_id")
    if not isinstance(session, str) or not session or event.get("agent_id"):
        return None
    path = record(session)
    return path if path.exists() else None


def pay(event):
    """Strikes what a succeeded call loaded from its session's record."""
    path = owed_record(event)
    loaded = path and paid(event.get("tool_name"), event.get("tool_input") or {})
    if not loaded:
        return
    with open(f"{path}.lock", "a") as lock:  # parallel reads each pay their own part
        fcntl.flock(lock, fcntl.LOCK_EX)
        owed = json.loads(path.read_text())
        left = [item for item in owed if item != loaded and os.path.realpath(item) != loaded]
        if not left:
            path.unlink()
        elif left != owed:
            publish(path, left)


def gate(event):
    """The deny reason for this call while its session still owes part of its project, else None."""
    path = owed_record(event)
    if not path or event.get("tool_name") in READERS:
        return None
    owed = json.loads(path.read_text())
    # A file moved or deleted since the compaction can't be read, so it's owed no more; the
    # skill, which a Skill call always loads, and the files still there are.
    left = [item for item in owed if item == SKILL or os.path.isfile(item)]
    if not left:
        path.unlink(missing_ok=True)
        return None
    steps = [("load the coordinator skill with the Skill tool" if item == SKILL
              else f"read {item} with the Read tool, in parts if it's long") for item in left]
    return ("This coordinator thread was compacted, so until it has reloaded its project only reading runs. "
            f"Still to do: {'; '.join(steps)}. Then make this call again, and leave workers' work to their threads. "
            f"The record of what's owed is {path}.")


def main():
    try:
        event = json.loads(sys.stdin.read())
    except ValueError:
        return
    if not isinstance(event, dict):
        return
    if sys.argv[1:2] == ["--paid"]:
        pay(event)
        return
    if sys.argv[1:2] == ["--gate"]:
        reason = gate(event)
        if reason:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                     "permissionDecisionReason": reason}}))
        return
    if event.get("source") != "compact":
        return
    thread = os.environ.get("T3CODE_THREAD_ID", "").strip()
    loaded = thread and context(thread)
    if loaded:
        if isinstance(event.get("session_id"), str) and event["session_id"]:
            owe(event["session_id"], thread)
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": loaded}}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
