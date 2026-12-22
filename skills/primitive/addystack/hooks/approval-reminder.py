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
looks up the open PRs of each branch the push changes on GitHub, a fork's included, and
counts one when:

- a person's latest review of it, comments aside, approves it. A GitHub App's approval
  doesn't count, since the App reviews the new head on its own;
- a ruleset or branch protection on the PR's base branch dismisses stale approvals on a
  push. A stacked PR's base is another open PR's branch, which has no rule of its own, and
  GitHub still dismisses its approval, so there the default branch's rule counts too.

It stops the push once per session for each approval (denied_once.py), so a new approval of
the same PR gets its own reminder. Empty commits and a reworded last commit pass, since
GitHub keeps an approval while the PR's diff stays the same. It replaced push-gate, which
denied each such push until the user's own words matched its grammar.

Limits: a PR's diff also changes when its base branch moves into its history, and it doesn't
look for that. So a lower stack branch can shrink the diff of the PR above it with no
reminder, when the upper branch isn't in the push or gets only empty commits or a reworded
tip. A commit pushed with its revert gets a reminder it doesn't need. `--no-verify` skips it,
and so does a git too old to run hooks from config. A remote behind an ssh host alias isn't
read as GitHub. Classic branch protection shows only to a repo's admins, so for anyone else a
repo that uses it instead of a ruleset gets no reminder. A `git push --dry-run` runs the hook too, and uses up the reminder
it prints."""
import json, os, pathlib, re, subprocess, sys
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

# The session id Claude Code and Codex give each command they run; a person's shell has neither.
SESSIONS = ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID")
# A GitHub repo's URL, as `https://github.com/…` or scp-style `git@github.com:…`. With neither
# a scheme nor a colon, git reads `github.com/…` as a path on this machine.
GITHUB = re.compile(r"^(?:[a-z+]+://(?:[^@/\s]+@)?(?:ssh\.)?github\.com(?::\d+)?/|(?:[^@/\s]+@)?(?:ssh\.)?github\.com:)"
                    r"/*([^/\s]+)/([^/\s]+?)(?:\.git)?/*$", re.I)
# Seconds for the lookup; git waits on the hook, so a stuck one would hold the push.
TIMEOUT = 20
DISMISSES = """branchProtectionRule { dismissesStaleReviews }
  rules(first: 100) { nodes { parameters { ... on PullRequestParameters { dismissStaleReviewsOnPush } } } }"""
FIELDS = f"""associatedPullRequests(states: OPEN, first: 20) {{ nodes {{
  url
  baseRef {{ {DISMISSES} associatedPullRequests(states: OPEN, first: 1) {{ totalCount }} }}
  baseRepository {{ defaultBranchRef {{ {DISMISSES} }} }}
  latestOpinionatedReviews(first: 100) {{ nodes {{ state submittedAt author {{ __typename login }} }} }}
}} }}"""


def moved(lines: str) -> List[str]:
    """Each branch ref on the remote that git's pre-push lines change. A new branch has no PR
    yet, and a deletion closes its PR rather than dismissing an approval."""
    found = []
    for line in lines.split("\n"):
        # From the right, since the local ref is what the refspec named, which may hold spaces.
        fields = line.rsplit(" ", 3)
        if len(fields) == 4 and fields[2].startswith("refs/heads/") and fields[1].strip("0") and fields[3].strip("0") \
                and not same_diff(fields[1], fields[3]):
            found.append(fields[2])
    return found


def same_diff(new: str, old: str) -> bool:
    """Whether new only adds empty commits to old, or to old reworded, so a PR's diff can't
    change unless its base moves too (the docstring's Limits). The same files at the tip don't show that: a merge of the base, or a rebase onto
    it, can keep them and still shrink the diff, so every added commit has to hold old's
    files, in a straight line. False when this repository lacks either commit."""
    log = "log", "--topo-order", "--no-show-signature", "--format=%T %P"
    held = git(*log, "-1", old)
    if not held:
        return False
    files, *parents = held[0]
    *line, first = git(*log, f"{old}..{new}") or [[]]
    return all(len(commit) == 2 and commit[0] == files for commit in line) and first in ([files, old], [files, *parents])


def git(*args: str) -> List[List[str]]:
    """Each line git prints, split at spaces; none when it fails."""
    done = subprocess.run(["git", *args], capture_output=True, stdin=subprocess.DEVNULL, universal_newlines=True)
    return [] if done.returncode else [line.split() for line in done.stdout.splitlines()]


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
    base = pr["baseRef"]
    stacked = base and base["associatedPullRequests"]["totalCount"]
    if not (dismisses(base) or stacked and dismisses(pr["baseRepository"]["defaultBranchRef"])):
        return []
    # An author is null once their account is deleted.
    return [(review["author"]["login"], review["submittedAt"]) for review in pr["latestOpinionatedReviews"]["nodes"]
            if review["state"] == "APPROVED" and (review["author"] or {}).get("__typename") == "User"]


def reminder(approved: Dict[str, List[Tuple[str, str]]]) -> str:
    """What the agent reads: each PR's URL with who approved it and when, then what to do. The
    time tells an approval given after the user's go from the one the go was about."""
    return "\n".join([
        "approval-reminder: stopped this push once, because it would dismiss a person's approval:",
        *(f"- {url}, approved by {' and '.join(f'{login} at {at}' for login, at in given)}" for url, given in approved.items()),
        "If the user already agreed to dismiss every approval named here, push again and it goes through. If not, "
        "ask them first; a delegated child asks the thread that started it."])


def main() -> int:
    """0 lets the push through; 1 stops it."""
    session = next(filter(None, map(os.environ.get, SESSIONS)), None)
    repo = GITHUB.match(sys.argv[3]) if sys.argv[1:2] == ["pre-push"] and len(sys.argv) > 3 else None
    if not session or not repo:
        return 0
    refs = moved(sys.stdin.buffer.read().decode(errors="surrogateescape"))
    if not refs:
        return 0
    # Read every PR before recording one, so an answer it can't read uses up no reminder.
    approved = {pr["url"]: approvals(pr) for pr in pull_requests(*repo.groups(), refs)}
    import denied_once
    if not denied_once.unseen("approval-reminder", session,
                              [(url, *approval) for url, given in approved.items() for approval in given]):
        return 0
    # Name every approval the push dismisses, the ones named before included, so a yes covers them all.
    print(reminder({url: given for url, given in approved.items() if given}), file=sys.stderr)
    return 1


if __name__ == "__main__":
    try:
        status = main()
    except Exception:
        status = 0
    sys.exit(status)
