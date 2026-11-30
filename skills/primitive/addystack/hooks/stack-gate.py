#!/usr/bin/env python3
"""PreToolUse on Bash: in a checkout whose policy has pushVia `gh-stack`, denies `gh pr create`
(or `gh pr new`) with a `--base` other than the repo's default branch that heads an open PR.
A base that heads none, such as `main` under a `develop` default, is a release, not a stack.
A stacked PR shows its base's diff, but GitHub has no stack for it, so the stack's UI and
`gh stack merge` miss it. The denial names the gh stack way to open it.
From Nov 14 to 28, 2026, agents in 12 sessions stacked a PR with `gh pr create --base <branch>`,
7 of them after running `gh stack init` or `add` earlier, typically for a layer built in
another worktree than the stack's, on a work repo and on this kit's own repo.
`gh stack link` builds or grows the GitHub stack from branch names or PR numbers, with no
local stack, so it covers that case. It takes the whole stack, bottom first, and puts the
bottom on the default branch unless `--base` names another, so the denial names that order,
not the base alone.
It reads the command as push-gate.py does, without the heredoc bodies, quoted strings,
redirections, and comments, and each create's checkout through shell_dirs.Walk. It passes
when it can't tell: a base or repo only the shell can expand, a checkout it can't place, or a
default branch or base PR gh can't read. `--dry-run '<command>'` prints the verdict."""
import json, os, re, subprocess, sys

DRY_RUN = sys.argv[1:2] == ["--dry-run"]
payload = {"tool_input": {"command": " ".join(sys.argv[2:])}} if DRY_RUN else json.load(sys.stdin)
command = (payload.get("tool_input") or {}).get("command", "")


def passes(why):
    if DRY_RUN:
        print(f"would pass: {why}")
    sys.exit(0)


if not re.search(r"\bgh\b.*\bpr\b.*\b(?:create|new)\b", command, re.S):  # most commands: no parse, no gh
    passes("no `gh pr create`")

from shell_dirs import ASSIGNMENT, Walk, code_of, gh_flag, gh_switch, unreadable

code = code_of(command)

walk = Walk(code, payload.get("cwd") or os.getcwd())
creates = []  # (base, -R repo or None, checkout)
for _, words, lead in walk:
    at = lead  # the walk's lead may already skip the piece's assignments
    while at < len(words) and (ASSIGNMENT.match(words[at]) or words[at] == "env"):
        at += 1
    if words[at:at + 1] != ["gh"]:  # gh run as a command, not text such as `echo gh pr create`
        continue
    # gh takes the repo (-R repo, -Rrepo, --repo=repo) before or between its command words.
    rest, globals_, names = words[at + 1:], [], []
    while rest and len(names) < 2:
        taken = 2 if rest[0] in ("-R", "--repo") else 1
        (globals_ if rest[0].startswith(("-R", "--repo")) else names).extend(rest[:taken])
        rest = rest[taken:]
    args = globals_ + rest
    if names not in (["pr", "create"], ["pr", "new"]) or gh_switch(args, "-h", "--help"):
        continue
    # -R wins over GH_REPO, as in gh; a GH_REPO the command sets any other way, or a GH_HOST,
    # which the hook's own `gh repo view` wouldn't see, it passes.
    inline = [word[len("GH_REPO="):] for word in words[:at] if word.startswith("GH_REPO=")]
    base, repo = gh_flag(args, "-B", "--base"), gh_flag(args, "-R", "--repo") or (inline[-1] if inline else None)
    if repo is None and "GH_REPO" in code or "GH_HOST" in code:
        continue
    if base and not unreadable(base) and not (repo and unreadable(repo)) and "dir" not in walk.unknown:
        creates.append((base, repo, walk.cwd))
if not creates:
    passes("no `gh pr create` with a `--base` the gate can read")

import resolved  # here, so a broken config module fails only a create with a base

for base, repo, where in creates:
    try:
        policy = resolved.policy(where)
        if policy.pushVia != "gh-stack" or "unresolved" in policy.matched:  # a fallback isn't the repo's policy
            continue
        view = subprocess.run(["gh", "repo", "view", *([repo] if repo else []), "--json", "defaultBranchRef",
                               "-q", ".defaultBranchRef.name"], cwd=where, capture_output=True, text=True, timeout=20)
        trunk = view.stdout.strip()
        if view.returncode or not trunk or base == trunk:
            continue
        heads = subprocess.run(["gh", "pr", "list", *(["-R", repo] if repo else []), "--head", base, "--state", "open",
                                "--json", "number", "-q", "length"], cwd=where, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):  # a checkout that isn't there yet, or a slow gh
        continue
    if heads.returncode or heads.stdout.strip() in ("", "0"):  # no open PR on the base: a release, not a stack
        continue
    reason = (f"Stack gate: `gh pr create --base {base}` opens a PR GitHub doesn't show in a stack. Open it with gh "
              f"stack instead. In the checkout that holds the stack: `gh stack add <branch>`, commit, then "
              f"`gh stack submit --auto`. For a branch built elsewhere, such as another worktree: push it, then "
              f"run `gh stack link` with the whole stack, bottom first. When {base}'s PR tops a GitHub stack: "
              f"`gh stack link <stack number> <branch>`. Otherwise list each PR by number, from the bottom one up to "
              f"{base}'s, with `--base` naming the bottom PR's base when it isn't {trunk}: `gh stack link [--base "
              f"<bottom's base>] <bottom PR> … <{base}'s PR> <branch>`. Listing {base} alone would move its PR onto "
              f"{trunk}. Either opens a draft PR on {base}; `gh pr edit` then sets its title and "
              f"body. A PR that belongs on {trunk} takes `--base {trunk}`.")
    if DRY_RUN:
        print(reason + "\nwould deny")
        sys.exit(1)
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}))
    sys.exit(0)
passes("every base is its repo's default branch or heads no open PR, or the repo doesn't stack with gh stack")
