#!/usr/bin/env python3
"""Git's pre-push hook: stops an agent's push once when it would dismiss a person's
approval, naming each PR and who approved it, so the agent asks the user unless they
already agreed. The next push goes through. A reminder, not a guardrail: any error or
doubt passes.

Git runs it from its global config (lib/githooks.py) as `approval-reminder.py pre-push
<remote> <url>`, beside a repository's own hooks, with one `<local ref> <local sha> <remote
ref> <remote sha>` line on stdin per ref the push would update. So `gh stack push`, a
script, and an alias all reach it, and it reads no command and none of the user's words.
`gh stack push` sends the stack in one push, so a stack gets one reminder.

Only an agent's push is checked, one whose environment holds a session id (SESSIONS). It
looks up the open PRs of each branch the push moves on GitHub, a fork's included, and
counts one when:

- a person's latest review of it, comments aside, approves it. A GitHub App's approval
  doesn't count, since the App reviews the new head on its own;
- a ruleset or branch protection says a push dismisses stale approvals, on the PR's base
  branch or on its repo's default branch: a stacked PR's base is another PR's branch, which
  has no rule of its own, and GitHub still dismisses its approval.

It stops the push once per session for each approval (denied_once.py), so a new approval of
the same PR gets its own reminder. It replaced push-gate, which denied each such push until
the user's own words matched its grammar.

Limits: `--no-verify` skips it, and so does a git too old to run hooks from config. A
remote behind an ssh host alias isn't read as GitHub. Classic branch protection shows only
to a repo's admins, so for anyone else a repo that uses it instead of a ruleset gets no
reminder. A `git push --dry-run` runs the hook too, and uses up the reminder it prints."""
import json, os, pathlib, re, subprocess, sys
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

# The session id Claude Code and Codex give each command they run; a person's shell has neither.
SESSIONS = ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID")
# A GitHub repo's https, ssh, or scp-style URL, and never a path on this machine that names one.
GITHUB = re.compile(r"^(?:[a-z+]+://)?(?:[^@/\s]+@)?(?:ssh\.)?github\.com(?::\d+/|[:/])/*([^/\s]+)/([^/\s]+?)(?:\.git)?/*$",
                    re.I)
# Seconds for the lookup; git waits on the hook, so a stuck one would hold the push.
TIMEOUT = 20
DISMISSES = """branchProtectionRule { dismissesStaleReviews }
  rules(first: 100) { nodes { parameters { ... on PullRequestParameters { dismissStaleReviewsOnPush } } } }"""
FIELDS = f"""associatedPullRequests(states: OPEN, first: 20) {{ nodes {{
  url
  baseRef {{ {DISMISSES} }}
  baseRepository {{ defaultBranchRef {{ {DISMISSES} }} }}
  latestOpinionatedReviews(first: 100) {{ nodes {{ state submittedAt author {{ __typename login }} }} }}
}} }}"""


def moved(lines: str) -> List[str]:
    """Each branch ref on the remote that git's pre-push lines update. A new branch has no PR
    yet, and a deletion closes its PR rather than dismissing an approval."""
    found = []
    for line in lines.split("\n"):
        # From the right, since the local ref is what the refspec named, which may hold spaces.
        fields = line.rsplit(" ", 3)
        if len(fields) == 4 and fields[2].startswith("refs/heads/") and fields[1].strip("0") and fields[3].strip("0"):
            found.append(fields[2])
    return found


def pull_requests(owner: str, name: str, refs: List[str]) -> List[dict]:
    """The open PRs whose head is one of refs in the repo, in one query."""
    asked = "\n".join(f"r{at}: ref(qualifiedName: $r{at}) {{ {FIELDS} }}" for at in range(len(refs)))
    variables = "".join(f", $r{at}: String!" for at in range(len(refs)))
    query = f"query($owner: String!, $name: String!{variables}) {{ repository(owner: $owner, name: $name) {{ {asked} }} }}"
    values = {"owner": owner, "name": name, **{f"r{at}": ref for at, ref in enumerate(refs)}}
    done = subprocess.run(["gh", "api", "graphql", "--hostname", "github.com", "-f", f"query={query}",
                           *(word for key, value in values.items() for word in ("-f", f"{key}={value}"))],
                          capture_output=True, text=True, timeout=TIMEOUT, stdin=subprocess.DEVNULL, check=True)
    found = json.loads(done.stdout)["data"]["repository"]
    return [pr for ref in found.values() if ref for pr in ref["associatedPullRequests"]["nodes"]]


def dismisses(branch: Optional[dict]) -> bool:
    """Whether a rule on branch dismisses stale approvals on a push."""
    if not branch:
        return False
    return bool((branch["branchProtectionRule"] or {}).get("dismissesStaleReviews")
                or any((rule["parameters"] or {}).get("dismissStaleReviewsOnPush") for rule in branch["rules"]["nodes"]))


def approvals(pr: dict) -> List[Tuple[str, str]]:
    """(login, submittedAt) of each person's approval that a push to pr dismisses."""
    if not (dismisses(pr["baseRef"]) or dismisses(pr["baseRepository"]["defaultBranchRef"])):
        return []
    # An author is null once their account is deleted.
    return [(review["author"]["login"], review["submittedAt"]) for review in pr["latestOpinionatedReviews"]["nodes"]
            if review["state"] == "APPROVED" and (review["author"] or {}).get("__typename") == "User"]


def reminder(found: Dict[str, List[str]]) -> str:
    """What the agent reads: each PR's URL with who approved it, then what to do."""
    return "\n".join([
        "approval-reminder: stopped this push once, because it would dismiss a person's approval:",
        *(f"- {url}, approved by {' and '.join(logins)}" for url, logins in found.items()),
        "If the user already agreed to that, push again and it goes through. If not, ask them first; a delegated "
        "child asks the thread that started it."])


def main() -> int:
    """0 lets the push through; 1 stops it."""
    session = next(filter(None, map(os.environ.get, SESSIONS)), None)
    repo = GITHUB.match(sys.argv[3]) if sys.argv[1:2] == ["pre-push"] and len(sys.argv) > 3 else None
    if not session or not repo:
        return 0
    refs = moved(sys.stdin.buffer.read().decode(errors="surrogateescape"))
    if not refs:
        return 0
    import denied_once
    found: Dict[str, List[str]] = {}
    for pr in pull_requests(*repo.groups(), refs):
        for login, submitted in approvals(pr):
            if denied_once.first("approval-reminder", session, pr["url"], login, submitted):
                found.setdefault(pr["url"], []).append(login)
    if not found:
        return 0
    print(reminder(found), file=sys.stderr)
    return 1


if __name__ == "__main__":
    try:
        status = main()
    except Exception:
        status = 0
    sys.exit(status)
