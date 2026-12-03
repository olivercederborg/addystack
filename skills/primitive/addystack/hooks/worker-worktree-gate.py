#!/usr/bin/env python3
"""PreToolUse on T3's `delegate_task`: denies a coordinator thread's `implementation` or
`test` child that would share the coordinator's checkout, so each code-writing worker gets
its own. A coordinator thread is one a project.md's `Coordinator:` line links to
(project_md.coordinated), read from T3CODE_THREAD_ID. The call passes with
`isolation: "worktree"`; a missing isolation is T3's default, "shared". On Nov 27, 2026 a
coordinator started 9 of its 19 implementation workers with `isolation: "shared"`,
although its skill said "worktree": one worker edited files in another's checkout, and
one switched the coordinator's own checkout to its branch.

A child whose `target.environmentId` names another machine than the coordinator's (its
link's environment) passes, since T3 rejects worktree isolation there (coordinator's
t3-delegation.md, "On another machine"). Other roles, a thread no project.md names, such
as autopilot's writers, which share a checkout by design, and a session T3 didn't start
pass too. Any error leaves the call alone: a crash would block every delegation.

When a worktree call fails, the denial says to fix what its error names and keep the
worktree, since a shared fallback brings the same collisions back. On Nov 28, 2026 a
coordinator's worktree call failed on its `target.projectId`, and the retry dropped the
isolation with the projectId; the same day five worktree workers failed at provisioning
until a main checkout's wrongly set `core.bare` was reset."""
import json, os, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import project_md, t3_child  # noqa: E402

WRITERS = ("implementation", "test")
# What JavaScript's String.prototype.trim removes, as node lists it: T3 trims an environmentId with
# it before routing the child. Python's str.strip keeps U+FEFF and removes U+001C-U+001F and U+0085.
JS_TRIMMED = "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"


def reason(tool_input, thread):
    """Why the call is denied, or None when it passes."""
    role, isolation = tool_input.get("role"), tool_input.get("isolation")
    if role not in WRITERS or isolation == "worktree" or not thread:
        return None
    environments = {environment for _, environment, _ in project_md.coordinated(thread)}
    target = tool_input.get("target")
    elsewhere = target.get("environmentId") if isinstance(target, dict) else None
    elsewhere = elsewhere.strip(JS_TRIMMED) if isinstance(elsewhere, str) else elsewhere
    if not environments or (elsewhere and elsewhere not in environments):
        return None
    given = f'`isolation: "{isolation}"`' if isolation else 'no `isolation`, which T3 runs as "shared"'
    return (f"Worker worktree gate: this coordinator thread starts a child with `role: \"{role}\"` and {given}, so it "
            "would edit and switch branches in the coordinator's own checkout, beside the other workers. "
            'Add `isolation: "worktree"` and call again. If a worktree call fails, fix what its error '
            "names, such as dropping `target.projectId` or a repository's wrongly set `core.bare`, and keep "
            "the worktree; don't fall back to shared. A child on another machine, which rejects worktrees, "
            "passes with its `target.environmentId`.")


def main():
    if not t3_child.in_t3():
        return
    payload = json.load(sys.stdin)
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return
    why = reason(tool_input, os.environ.get("T3CODE_THREAD_ID", ""))
    if why:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": why,
        }}))


try:
    main()
except Exception:  # noqa: BLE001 — a crash would show a hook error on every delegation; leave the call alone
    pass
