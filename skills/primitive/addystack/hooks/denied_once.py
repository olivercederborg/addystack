"""The record of what a reminder hook denied, such as named-links-check.py's posts, so it
denies each thing at most once per session and the retry passes. Owns each hook's file
($ADDYSTACK_STATE/<hook>-denied.json, by default under ~/.local/state/addystack), its key (a
hash, so no posted text reaches disk), its bound, its lock, and its atomic write. Any doubt
passes: a record it can't read or write never denies."""
import fcntl, hashlib, json, os, pathlib, tempfile, time

# Denials kept per hook, newest last; a retry comes seconds after its denial, so 200 covers any
# session's backlog many times over.
KEEP = 200


def first(hook: str, session_id: object, *what: str) -> bool:
    """True when hook hasn't denied what in this session, and the denial is now on record;
    False for a repeat, and when it can't tell or can't record."""
    if not isinstance(session_id, str) or not session_id:
        return False
    key = hashlib.sha256(json.dumps([session_id, *what]).encode()).hexdigest()
    folder = pathlib.Path(os.environ.get("ADDYSTACK_STATE", "~/.local/state/addystack")).expanduser()
    record = folder / f"{hook}-denied.json"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        # Two hooks may run at once (parallel tool calls); the lock file keeps each
        # read-modify-write whole, and the record itself is only ever replaced.
        with open(folder / f"{hook}-denied.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            denied = json.loads(record.read_text()) if record.exists() else {}
            if not isinstance(denied, dict):
                return False
            if key in denied:
                return False
            denied[key] = time.time()
            kept = dict(list(denied.items())[-KEEP:])
            handle, temporary = tempfile.mkstemp(dir=folder, prefix=f".{hook}-denied.")
            try:
                with os.fdopen(handle, "w") as stream:
                    json.dump(kept, stream)
                os.replace(temporary, record)
            except BaseException:
                os.unlink(temporary)
                raise
        return True
    except (OSError, ValueError):
        return False
