"""The record of what a reminder hook denied, such as named-links-check.py's posts, so it
denies each thing at most once per session and the retry passes. Owns each hook's file
($ADDYSTACK_STATE/<hook>-denied.json, by default under ~/.local/state/addystack), its key (a
hash, so no posted text reaches disk), its bound, its lock, and its atomic write. Any doubt
passes: a record it can't read or write never denies."""
import fcntl, hashlib, json, os, pathlib, tempfile, time
from typing import List, Tuple

# Denials kept per hook, newest last; a retry comes seconds after its denial, so 200 covers any
# session's backlog many times over.
KEEP = 200


def first(hook: str, session_id: object, *what: str) -> bool:
    """True when hook hasn't denied what in this session, and the denial is now on record;
    False for a repeat, and when it can't tell or can't record."""
    return bool(unseen(hook, session_id, [what]))


def unseen(hook: str, session_id: object, things: List[Tuple]) -> List[Tuple]:
    """Those of things hook hasn't denied in this session, all now on record together, however
    many there are; none when it can't tell or can't record."""
    if not isinstance(session_id, str) or not session_id:
        return []
    keys = {hashlib.sha256(json.dumps([session_id, *what]).encode()).hexdigest(): what for what in things}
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
                return []
            new = [what for key, what in keys.items() if key not in denied]
            if not new:
                return []
            batch = {key: denied.pop(key, time.time()) for key in keys}
            kept = dict([*denied.items(), *batch.items()][-max(KEEP, len(batch)):])
            handle, temporary = tempfile.mkstemp(dir=folder, prefix=f".{hook}-denied.")
            try:
                with os.fdopen(handle, "w") as stream:
                    json.dump(kept, stream)
                os.replace(temporary, record)
            except BaseException:
                os.unlink(temporary)
                raise
        return new
    except (OSError, ValueError):
        return []
