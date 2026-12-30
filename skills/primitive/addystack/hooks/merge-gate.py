#!/usr/bin/env python3
"""PreToolUse on Bash, and with --t3 on T3 Code's `pull_request_merge` tool: before `gh pr
merge`, `gh stack merge`, or a T3 merge, check every open PR it would merge, and deny it
unless
- the PR's own checks ran and passed, or, in a repo with no workflows in
  `.github/workflows`, or whose workflows' path and branch filters skip the PR
  (workflow_triggers.py), the user's latest prompt asks for the merge (`merge on go` in
  shared/workflow.md); a checkout whose trust is `gate` (resolved.py) needs no go for a
  merge line of the form `stack.sh where` prints (merge_call.BOUND) when no workflow exists at the
  PR's base, head, or default branch, since the fresh Done below is enough; and a checkout
  whose policy sets `mergeWhenApproved`, at a trust other than `draft`, needs no go for a PR
  whose head is approved, by the review App or by a person who can push, with no request
  for changes from either,
- the repo's default branch is green: its latest checks passed, or it has none,
- a fresh work-verifier's latest verdict for that exact diff is Done (verdicts.py),
- the PR's base branch gained no commits that touch files the PR changes since the newest
  base its verdict checked: the base its Done was recorded on, when that descends from
  the PR's fork point, the fetched base tip, the head the Done checked, and the head of
  each Done above it in the same merge contain it, and git's merge of the PR's head onto
  it is that head's tree, else the fork point. Its
  checks and verdict would otherwise have run against the older base, GitHub can't
  require up-to-date branches here, and owner threads build and merge PRs in parallel.
  A clean local restack and a fresh Done on the new base pass with no push, which a
  repo that dismisses stale approvals would charge an approval for. The overlap needs no
  restack when the PR is current: its head approved as `mergeWhenApproved` reads it, its checks
  passed, its Done for its diff as it stands, and GitHub reports it CLEAN. But a base
  change since that newest base to a lint, typecheck, CI, or baseline config file, a glob
  of the policy's `restackOn`, always asks for the restack and a fresh Done, whatever the
  PR changes: in 6 weeks of a work repo, 10 of 19 merges that broke its default branch
  were such a rule landing beside code written without it, and 9 of the 19 shared no file
  with it. A merge queue would make both rules redundant,
- the repo the merge lands in, the one it names (`-R` in any form gh reads, a PR's URL,
  T3's `repository`) or else gh's default there, is the origin of the checkout it runs
  from, whose policy and verdicts the checks read; a command that sets GH_REPO before its
  merge is denied, since the gate doesn't follow the shell's variables,
- for a T3 merge, it names its PR by number and its repository, and its `expectedHeadSha`
  is that PR's full head SHA, as read for the checks above, since T3 merges only that head
  (and would expand a shorter one to whatever head then starts with it); one with
  no number or repository (T3 then picks its thread's PR or its project's repo, which the
  gate can't tie to the checkout), `stack: true`, or an `environmentId`, another machine,
  is denied,
- in a checkout whose policy names a review App (resolved.py), the PR's head is approved
  by that App or by a person who can push to the repo, neither has an active request for
  changes, every person whose review was requested approved since their latest request
  and didn't request changes after (an approval a later dismissal undid still counts,
  until they're requested again), and no team's requested review is pending: a base that
  keeps stale approvals would otherwise merge a head the App hasn't reviewed, and GitHub
  drops a request once its reviewer leaves any review, so one approval would pass a
  handoff that named several people.
GitHub can't require checks on these private repos on a free plan (branch protection and
rulesets return HTTP 403), so nothing on GitHub's side stops a red merge. On Oct 11, 2026
a Strict stack merged 11 minutes after main went red, and a noyer PR merged with no CI,
no review, and no verify-work run on its final commit. The go never stands in for the
verdict or for failing checks. A command that writes out more than one merge is denied, since the
checks read one. A go is a short literal merge request (merge_go.py), or a
key that picks the reply's line offering it (user_turn.picked_text), whose text is itself
one; either names the PR or none. A T3 delegated child, a question, or a "don't merge" gives none. A pick answers
the last reply before it, past messages T3 says another agent sent that landed in the same
turn, such as a worker's result that arrived as they typed, whose own turn blocks never
count; a denial says what a key picked and why it isn't a go. Messages another thread sent
are dropped (transcripts.py); in T3, a state database it can't read, or a session no T3
thread owns, gives no go.
The user merging from their own terminal isn't affected. Fails closed: when a check can't
run, or the checks take over 45 s (MERGE_GATE_SECONDS), the merge is denied. Codex runs it
too, but a crash or timeout there lets the merge through, since Codex has no
`onFailure: "block"`. Known limits: merges through `gh api` or a push to the base branch,
`gh` run by its path, a command that runs only inside quotes or a heredoc, one merge a tool
such as `xargs` repeats, in Codex a merge reached only through `workdir`, which is checked
against the session's cwd, and a T3 merge from a session that left its thread's checkout
for a clone of a same-named repo on another host, since T3 resolves `repository` on its
project's host, which the gate can't read. An auto-merge, `gh pr merge --auto` or T3's
`auto: true`, passes on the head checked now, and GitHub may merge a later push that no
check saw.

merge_call.py reads either caller's input into one Merge, and every check reads only that.
A T3 merge needs a checkout here as its session's cwd, as a Bash merge does.

`merge-gate.py --dry-run '<merge command>' [--transcript PATH] [--session ID]` runs the same
checks from the current directory and prints the PRs it resolves, then each reason or
`would pass` (exit 1 or 0). It reads the latest prompt from this session's transcript
(CLAUDE_CODE_SESSION_ID in Claude Code, CODEX_THREAD_ID in Codex), so ask it in the turn
that would merge."""
import fnmatch, json, os, re, signal, subprocess, sys

import merge_call
from shell_dirs import origin, same_repo

DRY_RUN = sys.argv[1:2] == ["--dry-run"]
# T3 Code's pull_request_merge tool, which its own manifest row runs with --t3.
T3 = sys.argv[1:2] == ["--t3"]
# Where the deny reasons send an agent that merged from the wrong checkout.
STACK_SH = os.path.normpath(os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "scripts",
                                         "stack.sh")).replace(os.path.expanduser("~"), "~", 1)

if DRY_RUN:
    import user_turn  # here, as below: a broken module then blocks only merges
    payload = user_turn.dry_run_payload(sys.argv[2:], "merge-gate.py")
else:
    payload = json.load(sys.stdin)
session = payload.get("cwd") or os.getcwd()

def deny(*reasons):
    if DRY_RUN:
        print("".join(f"- {reason}\n" for reason in reasons) + "would deny")
        sys.exit(1)
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": f"Merge gate: {'; '.join(reasons)}. Fix what's listed and merge again, "
                                    "or ask the user to merge it themselves. Don't route around "
                                    "the gate with `gh api` or a push to the base branch.",
    }}))
    sys.exit(0)

def where(target):
    """The hint for a merge the gate can't place in its checkout: the locator to run."""
    return (f"`{STACK_SH} where {'#' + target if target and target.isdigit() else '<branch|#PR>'}`, run in a "
            "checkout of the repo, prints the checkout to merge from and the merge line to run there")

# Under the manifest's 60 s, so a slow check denies in time: Codex lets a hook that times out
# through. The handler denies itself, since helpers below that fail closed catch Exception.
SECONDS = int(os.environ.get("MERGE_GATE_SECONDS", "45"))
signal.signal(signal.SIGALRM, lambda *_: deny(f"its checks didn't finish in {SECONDS} s, so it couldn't check the "
                                               "merge: try again"))
signal.alarm(SECONDS)

# Every check below reads this one Merge, whichever tool asked for it.
try:
    tool_input = payload.get("tool_input")
    if T3:
        # T3 merges in its project's repo whatever GH_REPO says, so the gate's gh reads the
        # checkout's repo too.
        os.environ.pop("GH_REPO", None)
        merge = merge_call.from_t3(tool_input, session)
    else:
        merge = merge_call.from_command((tool_input or {}).get("command", ""), session)
except merge_call.Refused as refused:
    deny(refused.reason, *([where(refused.target)] if refused.locate else []))
if merge is None:
    if DRY_RUN:
        print("would pass: no `gh pr merge` or `gh stack merge` outside quotes for the gate to check")
    sys.exit(0)
kind, target, repo, cwd, bound = merge.kind, merge.target, merge.repo, merge.cwd, merge.bound

def run(*cmd):
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=40)
    if result.returncode:
        raise RuntimeError(f"`{' '.join(cmd[:4])}` failed: {result.stderr.decode(errors='replace').strip()[:200]}")
    return result.stdout.decode(errors="surrogateescape")

def user_go(numbers, owner, repo):
    """(go, note): whether the user's latest prompt in this session asks to merge the last
    of numbers, pr, and, for a prompt that doesn't, why: what a key picked, or that a typed
    prompt is neither a key nor a go. A
    go is a literal go (merge_go.py), or a key that picks a line of the reply it answered
    (user_turn.picked_text) whose text is itself a literal go, so "mark #17 ready, but don't
    merge" isn't one; either names pr or no PR, and no PR of numbers in another repo
    (merge_go.names). An earlier reply's line, or one in a message another agent sent, gives
    no go."""
    pr = numbers[-1]
    try:
        import user_turn
        from merge_go import literal_go, names
        found = user_turn.exchanges(payload)
        if found is None:
            return False, None
        # The latest prompt itself: when the user didn't type it, an earlier go doesn't count.
        prompt = found[-1].prompt if found else ""
        said = user_turn.said(prompt)
        if literal_go(prompt):
            # A typed go is held to the PRs it names, as a pick is: "merge #12, #13 and #14"
            # is no go for #15, "merge dotfiles#12" none for #12 here, and a word before " #N"
            # may be a step or a refusal NOT_REPO misses ("skippy #12").
            if names(prompt, pr, owner, repo, numbers):
                return True, None
            return False, f"{said} isn't a merge of #{pr}"
        text, why = user_turn.picked_text(found)
        if text is None:
            # Say why, so the agent doesn't guess: on Nov 27, 2026 one blamed a missing turn
            # block for "A merge #139", which the gate then read as neither a pick nor a go.
            if why:
                return False, f"{said} picks nothing: {why}"
            return False, (f"{said} is neither a key nor a plain request to merge, so it gives no go"
                           if prompt.strip() else None)
        if not literal_go(text):
            return False, f'{said} picks "{text}" from your reply before it, which isn\'t a merge go'
        if not names(text, pr, owner, repo, numbers):
            return False, (f'{said} picks "{text}" from your reply before it, not a merge of #{pr}; '
                           "a line in a message you didn't write, such as a worker's result, never counts")
        return True, None
    except Exception:
        return False, None

def counted_reviews(pull, app):
    """Each latest review that counts: the review App's (a Bot GitHub names by its slug), or a
    person's who can push to the repo, since on a public repo anyone can approve."""
    return [review for review in pull["latestOpinionatedReviews"]["nodes"] if review["author"]
            and (review["author"]["__typename"] == "User" and review["authorCanPushToRepository"]
                 or review["author"]["__typename"] == "Bot" and review["author"]["login"] == app)]

def approved(pull, app):
    """Whether pull's head is approved by a counted reviewer, with no request for changes from one."""
    counted = counted_reviews(pull, app)
    return (not any(review["state"] == "CHANGES_REQUESTED" for review in counted)
            and any(review["state"] == "APPROVED" and (review["commit"] or {}).get("oid") == pull["headRefOid"]
                    for review in counted))

def review_reasons(n, pull, app):
    """Why PR n can't merge yet in a checkout whose policy names the review App app: each
    reviewer's latest approval or request for changes counts when it's the App's (a Bot
    GitHub names by its slug here, since a User can hold the same login) or that of a
    person who can push to the repo, since on a public repo anyone can approve, and one of
    them must approve the head. Each person whose review was requested, and not withdrawn,
    must also have approved since their latest request, with no request for changes after,
    as the timeline records it: as the user decided for requested reviews, an approval a
    later push dismissed still counts until that person is requested again."""
    head = pull["headRefOid"]
    counted = counted_reviews(pull, app)
    timeline = pull["timelineItems"]["nodes"]
    was_approval = {event["review"]["id"] for event in timeline if event["__typename"] == "ReviewDismissedEvent"
                    and event["review"] and event["previousReviewState"] == "APPROVED"}
    # Whether each requested person still owes an approval. One clears their own request even
    # without push access; the check below still needs the App or a writer.
    waiting = {}
    for event in timeline:
        kind = event["__typename"]
        if kind == "PullRequestReview":
            login = (event["author"] or {}).get("login")
            if login in waiting and (event["state"] == "APPROVED" or event["id"] in was_approval):
                waiting[login] = False
            elif login in waiting and event["state"] == "CHANGES_REQUESTED":
                waiting[login] = True  # a later request for changes takes their approval back
        elif kind in ("ReviewRequestedEvent", "ReviewRequestRemovedEvent"):
            login = (event["requestedReviewer"] or {}).get("login")
            if login and kind == "ReviewRequestedEvent":
                waiting[login] = True
            elif login:
                waiting.pop(login, None)  # a withdrawn request owes nothing
    missing = sorted(login for login, waits in waiting.items() if waits)
    reasons = []
    pending = pull["reviewRequests"]["totalCount"]
    if missing:
        reasons.append(f"#{n} waits on an approval from each requested reviewer since their latest request: "
                       f"{', '.join(missing)}")
    elif pending:  # a team's request names no person
        reasons.append(f"#{n} waits on {pending} requested review{'s' if pending > 1 else ''}: wait for each")
    if any(review["state"] == "CHANGES_REQUESTED" for review in counted):
        reasons.append(f"#{n} has a request for changes from {app}[bot] or a person: address it and wait for "
                       "their review of the new head")
    if not any(review["state"] == "APPROVED" and (review["commit"] or {}).get("oid") == head for review in counted):
        reasons.append(f"#{n} has no approval of its head {head[:8]} from {app}[bot] or a person: wait for the "
                       "review App's review (shared/workflow.md, Review App)")
    return reasons

def base_overlap(pull, done, above):
    """(paths, stale, configs, stack_configs): the paths both the PR and its base branch changed, the PR since its
    fork point and the base since the newest base its Done verdict `done` checked, against
    the fetched base tip: GitHub's baseRefOid stays where the PR last synced. The verdict's
    base counts only when it descends from the fork point, the tip and the head the Done
    checked contain it, git's merge of the PR's head onto it is that head's tree, as after
    a clean local restack, and each Done in `above`, (number, Done) for the layers this
    merge lands on top of the PR, has a head that contains it too, so re-verifying only the
    bottom layer can't clear base commits an upper layer's Done never saw; `stale` names
    those layers when they alone kept the PR's own verified base from counting. `configs`
    are the `restackOn` paths any base commit changed since the PR's own verified base, and
    `stack_configs` those since the fork point when a layer is stale. A matching
    patch-id alone isn't enough: a Done on a baseRefOid the head never merged didn't run
    with its commits, and a rebase can land a hunk on another of two equal blocks than the
    merge does. Any other base, or one git can't read, leaves the fork point, so it never
    widens the check. Known limit: the merge is this checkout's, so a merge driver its
    config defines can differ from GitHub's."""
    tip = run("git", "rev-parse", "--verify", f"refs/remotes/origin/{pull['baseRefName']}^{{commit}}").strip()
    fork = run("git", "merge-base", tip, pull["headRefOid"]).strip()
    git = lambda *args: subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                                       errors="surrogateescape", timeout=40)
    contains = lambda older, newer: git("merge-base", "--is-ancestor", older, newer).returncode == 0

    def merges_to_checked(base):
        merged, checked = git("merge-tree", "--write-tree", base, pull["headRefOid"]), git(
            "rev-parse", "--verify", f"{done.reviewed.head}^{{tree}}")
        return (not merged.returncode and not checked.returncode
                and merged.stdout.split("\n")[0] == checked.stdout.strip())

    verified = done.reviewed.base if done else ""
    since = (verified if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", verified)
             and contains(fork, verified) and contains(verified, tip) and contains(verified, done.reviewed.head)
             and merges_to_checked(verified) else fork)
    stale = [m for m, upper in above if since != fork and not (upper and contains(verified, upper.reviewed.head))]
    own, since = since, fork if stale else since
    changed = lambda old, new: set(filter(None, run("git", "diff", "-z", "--name-only", "--no-renames", old,
                                                    new).split("\0")))
    # Config is read commit by commit, so a change the base later reverted still counts: code
    # verified while it held may not hold without it.
    touched = lambda old: sorted(filter(restacks, set(filter(None, run(
        "git", "log", "-z", "--format=", "--name-only", "--no-renames", f"{old}..{tip}").split("\0")))))
    paths = sorted(changed(fork, pull["headRefOid"]) & changed(since, tip)) if since != tip else []
    return paths, stale, touched(own), touched(since) if stale else []

def restacks(path):
    """Whether a base change to path asks for a restack: it matches a `restackOn` glob, where `*`
    crosses folders and a leading `**/` matches at the top level too."""
    return any(fnmatch.fnmatchcase(path, glob) or glob.startswith("**/") and fnmatch.fnmatchcase(path, glob[3:])
               for glob in policy.restackOn)

def current(n, pull, state):
    """Whether PR n needs no restack for a file overlap: its checks passed, its Done holds for
    its diff as it stands (found by its patch-id), GitHub reports it CLEAN, and its head is
    approved (approved)."""
    return (state == "SUCCESS" and bool(done[n]) and pull.get("mergeStateStatus") == "CLEAN"
            and approved(pull, policy.review.app if policy.review else None))

def ci_skips(n, pull, default):
    """Whether every workflow at the PR's base, head, merge commit, and the default branch
    skips it by its path or branch filters. Any failure, such as a conflicting PR's missing
    merge commit, or a workflow it can't read, counts as CI."""
    try:
        import workflow_triggers
        merge_oid = pull["potentialMergeCommit"]["oid"]  # null while conflicting or being made
        run("git", "fetch", "--quiet", "--no-tags", "origin", f"pull/{n}/merge", default["name"])
        return workflow_triggers.skipped(cwd, pull["baseRefName"], pull["baseRefOid"], pull["headRefOid"],
                                         merge_oid, default["target"]["oid"])
    except Exception:
        return False

repo_args = ["-R", repo] if repo else []
# gh api reads GH_HOST, not -R, so a repo named on another host sends its host to every query.
HOST = ["--hostname", repo.split("/")[0]] if repo and repo.count("/") == 2 else []
WHERE = where(target)

def checkout(path):
    try:
        return subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=path, capture_output=True, text=True,
                              timeout=20).stdout.strip() == "true"  # a bare repo prints false
    except (OSError, subprocess.SubprocessError):
        return False

# A merge named with -R from outside any checkout, as `cd /tmp && gh pr merge 12 -R o/r`, is
# checked in the session's own checkout when that's a clone of the same repo: the checks need
# only its git objects and verdict store. The clone is matched to the repo below.
borrowed = bool(repo) and cwd != session and not checkout(cwd) and checkout(session)
if borrowed:
    cwd = session

def github_stack(n, whole=False):
    """The open PRs `gh stack merge n` merges, read from GitHub's stack of PR n, bottom
    first up to n, or the whole stack when whole, or [n] when n is in no stack."""
    owner, name = run("gh", "repo", "view", *([repo] if repo else []), "--json", "owner,name",
                      "--jq", '"\\(.owner.login) \\(.name)"').split()
    query = (f"query {{ repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) {{ "
             f"stackOf: pullRequest(number: {n}) {{ stack {{ entries(first: 100) {{ nodes {{ position "
             "pullRequest { number state } } } } } } }")
    stack = json.loads(run("gh", "api", "graphql", *HOST, "-f", f"query={query}"))["data"]["repository"]["stackOf"]["stack"]
    if not stack:
        return [n]
    entries = [entry["pullRequest"] for entry in sorted(stack["entries"]["nodes"], key=lambda entry: entry["position"])]
    below = entries if whole else entries[:[entry["number"] for entry in entries].index(n) + 1]  # a ValueError fails closed
    return [entry["number"] for entry in below if entry["state"] == "OPEN"]

numbers, top = None, None
try:
    if kind == "pr":
        top = int(run("gh", "pr", "view", *([target] if target else []), *repo_args,
                      "--json", "number", "--jq", ".number"))
        numbers = [top]
    else:
        try:
            stack = json.loads(run("gh", "stack", "view", "--json"))
        except RuntimeError as error:
            # `gh stack merge N` merges GitHub's stack of N from any checkout of the repo,
            # even one on no branch or on a branch in no local stack.
            if not (target and target.isdigit() and re.search(r"not part of a stack|not on any branch", str(error))):
                raise
            stack = None
        if stack is None:
            numbers = github_stack(int(target))
        else:
            local = [b["pr"]["number"] for b in stack["branches"]
                     if b.get("pr") and not b.get("isMerged") and b["pr"].get("state") == "OPEN"]
            # gh stack merges GitHub's stack, which also holds layers `gh stack link` added from
            # another checkout, so the local stack alone would miss them.
            numbers = github_stack(local[0], whole=True) if local else []
            numbers += [n for n in local if n not in numbers]
        if target and stack is not None:
            if not target.isdigit() or int(target) not in numbers:
                deny(f"can't tell which PRs `gh stack merge {target}` merges from this checkout's "
                     f"stack (open PRs: {numbers}); pass one of those PR numbers", WHERE)
            numbers = numbers[:numbers.index(int(target)) + 1]
        if not numbers:
            deny("this checkout's stack has no open PRs to check", WHERE)
    if DRY_RUN:
        print(f"PRs: {', '.join(f'#{n}' for n in numbers)} (from {cwd})")

    owner, name = run("gh", "repo", "view", *([repo] if repo else []), "--json", "owner,name",
                      "--jq", '"\\(.owner.login) \\(.name)"').split()
    # The repo the merge lands in, the one it names or else gh's default here (which can be
    # another remote, or GH_REPO's), must be the checkout's origin, on the same host, since
    # the policy (resolved.py), verdicts, and fetches below are the checkout's. Outside any
    # checkout, git below fails and says so.
    if borrowed or checkout(cwd):
        lands = run("gh", "repo", "view", *([repo] if repo else []), "--json", "url", "--jq", ".url").strip()
        if not same_repo(origin(cwd), lands):
            if repo:
                how = ("from a session whose working folder is one" if merge.head is not None
                       else f"from one, as `cd <checkout of {owner}/{name}> && {merge.line}`")
                deny(f"this merge runs outside a checkout of {owner}/{name}, so the gate can't read its verdicts: "
                     f"run it {how}", WHERE)
            deny(f"`{merge.line}` merges in {owner}/{name}, gh's default repo here, but this checkout's origin is "
                 "another repo, whose policy and verdicts the gate would read: merge from a checkout of "
                 f"{owner}/{name}, or point gh at origin's repo with `gh repo set-default`", WHERE)
    prs = " ".join(f"p{n}: pullRequest(number: {n}) {{ number state baseRefName baseRefOid headRefOid mergeStateStatus "
                   "potentialMergeCommit { oid } stack { number } "
                   "reviewRequests { totalCount } "
                   "latestOpinionatedReviews(first: 100) { nodes { state authorCanPushToRepository "
                   "author { __typename login } commit { oid } } } "
                   "timelineItems(itemTypes: [REVIEW_REQUESTED_EVENT, REVIEW_REQUEST_REMOVED_EVENT, PULL_REQUEST_REVIEW, "
                   "REVIEW_DISMISSED_EVENT], last: 100) { nodes { __typename "
                   "... on ReviewRequestedEvent { requestedReviewer { ... on User { login } } } "
                   "... on ReviewRequestRemovedEvent { requestedReviewer { ... on User { login } } } "
                   "... on PullRequestReview { id state author { login } } "
                   "... on ReviewDismissedEvent { review { id } previousReviewState } } } "
                   "commits(last: 1) { nodes { commit { oid statusCheckRollup { state } } } } }"
                   for n in numbers)
    query = (f"query {{ repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) {{ "
             "defaultBranchRef { name target { ... on Commit { oid statusCheckRollup { state } } } } "
             f"{prs} }} }}")
    data = json.loads(run("gh", "api", "graphql", *HOST, "-f", f"query={query}"))["data"]["repository"]

    import resolved, verdicts  # here, so a broken module blocks only merges
    # An unresolved policy can still read gate, when every rule is gate, so it never counts.
    policy = resolved.policy(cwd)
    gate = bound and policy.trust == "gate" and "unresolved" not in policy.matched
    default = data["defaultBranchRef"]
    # Diff locally, as the recorder does: `gh pr diff` shortens blob ids its own way and fails
    # past 300 files or 20,000 lines.
    pulls = [data[f"p{n}"] for n in numbers]
    # Each base into its remote-tracking ref, even where the clone's fetch refspec doesn't map it,
    # and in a gate repo the default branch too, for no_ci.
    branches = {p["baseRefName"] for p in pulls} | ({default["name"]} if gate else set())
    run("git", "fetch", "--quiet", "--no-tags", "origin",
        *(f"+refs/heads/{branch}:refs/remotes/origin/{branch}" for branch in branches),
        *(f"pull/{n}/head" for n in numbers))
    done = {n: verdicts.find_done(cwd, verdicts.diff(cwd, p["baseRefOid"], p["headRefOid"]))
            for n, p in zip(numbers, pulls)}
    workflows = lambda oid: bool(run("git", "ls-tree", "-r", "--name-only", oid, "--", ".github/workflows").strip())
    # No checks in a repo with workflows means CI hasn't registered on the head yet, unless
    # every workflow's path and branch filters skip the PR.
    has_ci = {n: workflows(p["baseRefOid"]) for n, p in zip(numbers, pulls)}
    # A gate repo skips the go only where no workflow can run on the PR: none at its base, its
    # head, or the default branch, whose pull_request_target workflows run on every PR. A PR
    # its workflows skip still needs the go, since workflow_triggers reads no push triggers.
    no_ci = {n: gate and not has_ci[n] and not workflows(p["headRefOid"]) and not workflows(default["target"]["oid"])
             for n, p in zip(numbers, pulls)}
    skipped = {n: has_ci[n] and ci_skips(n, p, data["defaultBranchRef"]) for n, p in zip(numbers, pulls)}
    overlap = {n: base_overlap(p, done[n], [(m, done[m]) for m in numbers[i + 1:]])
               for i, (n, p) in enumerate(zip(numbers, pulls))}
except Exception as error:
    misplaced = numbers is None or isinstance(error, OSError) or "not a git repository" in str(error)
    deny(f"couldn't check the merge ({error})", *([WHERE] if misplaced else []))

reasons, go = [], None
base = data["defaultBranchRef"]
base_state = ((base["target"] or {}).get("statusCheckRollup") or {}).get("state")
if base_state in ("FAILURE", "ERROR"):
    reasons.append(f"`{base['name']}` is red at {base['target']['oid'][:8]}: get it green first")
elif base_state in ("PENDING", "EXPECTED"):
    reasons.append(f"`{base['name']}` checks are still running at {base['target']['oid'][:8]}")
for n in numbers:
    pr = data[f"p{n}"]
    # GitHub links a stack only once it has two PRs, and gh stack merge refuses a lone one.
    if kind == "stack" and "stack" in pr and pr["stack"] is None:
        reasons.append(f"#{n} is in no stack on GitHub, so `gh stack merge` can't merge it: "
                       f"use `gh pr merge {n}`")
    commit = pr["commits"]["nodes"][0]["commit"]
    state = (commit.get("statusCheckRollup") or {}).get("state")
    if state is None and has_ci[n] and not skipped[n]:
        reasons.append(f"#{n} has no checks yet at {commit['oid'][:8]}: wait for CI to register")
    elif state is None and not no_ci[n] and not (
            # An approval of the head stands in for the go, outside a draft repo, which never merges itself.
            policy.mergeWhenApproved and policy.trust != "draft" and "unresolved" not in policy.matched
            and approved(pr, policy.review.app if policy.review else None)):
        if go is None:
            go, note = user_go(numbers, owner, name)
        if not go:
            why = ("this repo's CI skips it by its path or branch filters" if skipped[n]
                   else "this repo runs no CI on PRs")
            reasons.append(f"#{n} has no checks: {why}, so it merges only when the user's latest prompt "
                           "asks for the merge")
    elif state not in (None, "SUCCESS"):
        reasons.append(f"#{n} checks are {state.lower()} at {commit['oid'][:8]}")
    if not done[n]:
        reasons.append(f"#{n} has no Done verdict from a fresh work-verifier for its current "
                       "diff: run /verify-work")
    if policy.review:
        reasons.extend(review_reasons(n, pr, policy.review.app))
    paths_hit, stale, configs, stack_configs = overlap[n]
    paths = ", ".join(f"`{path}`" for path in paths_hit[:3])
    more = f", and {len(paths_hit) - 3} more" if len(paths_hit) > 3 else ""
    listed = lambda found: ", ".join(f"`{path}`" for path in found[:3]) + (
        f", and {len(found) - 3} more" if len(found) > 3 else "")
    named = listed(configs)
    # The PR's own unchecked config comes first, since restacking it moves every layer above. Then a
    # stale upper layer: its Done never saw the new base, and a current lower PR says nothing about it.
    if (paths_hit or stack_configs) and stale and not configs:
        layers = ", ".join(f"#{m}" for m in stale)
        what = (f"that touch files it changes ({paths}{more})" if paths_hit
                else f"that change lint, typecheck, CI, or baseline config ({listed(stack_configs)})")
        reasons.append(f"#{n}'s Done checked the new commits on `{pr['baseRefName']}` {what}, but the Done of "
                       f"{layers}, merged on top of it, didn't: restack "
                       f"{layers} locally onto #{n}'s restacked head with `{STACK_SH} restack`, rerun their checks "
                       "and /verify-work there, and push only when the restack changed a diff or GitHub reports a "
                       "conflict or wants a branch up to date, since a push can dismiss approvals")
    elif configs:
        reasons.append(f"#{n}'s base `{pr['baseRefName']}` changed lint, typecheck, CI, or baseline config since its "
                       f"verdict ({named}), which can fail code written without it: restack it locally onto "
                       f"`origin/{pr['baseRefName']}` with `{STACK_SH} restack`, rerun its checks and /verify-work there, "
                       "and push only when the restack changed its diff or GitHub reports a conflict or wants the "
                       "branch up to date, since a push can dismiss approvals")
    elif paths_hit and current(n, pr, state):
        pass  # approved, green, verified as it stands, and CLEAN: the overlap needs no restack
    elif paths_hit:
        reasons.append(f"#{n}'s base `{pr['baseRefName']}` gained commits its verdict didn't check that touch files "
                       f"it changes ({paths}{more}): restack it locally onto `origin/{pr['baseRefName']}` with "
                       f"`{STACK_SH} restack`, rerun its checks and /verify-work there, and push only when the "
                       "restack changed its diff or GitHub reports a conflict or wants the branch up to date, "
                       "since a push can dismiss approvals")
# T3 merges only the head expectedHeadSha names, so the checks above hold for its merge only
# when that's the head they read.
if merge.head is not None:
    pinned = data[f"p{top}"]
    if not merge_call.pins(merge.head, pinned["headRefOid"]):
        reasons.append(f"expectedHeadSha {merge.head[:8]} isn't #{top}'s head {pinned['headRefOid'][:8]}, which the "
                       "gate checked: read the PR again with pull_request_read and pass its headSha")
if go is not None and DRY_RUN:
    print(f"go: {'yes' if go else 'no'}, from {payload['transcript_path'] or 'no transcript; pass --transcript'}")
if go is False:
    from merge_go import literal_go
    refs = [f"#{n}" for n in numbers]
    ask = "merge " + " and ".join([", ".join(refs[:-1]), refs[-1]] if len(refs) > 1 else refs)
    reasons.extend([note] if note else [])
    reasons.append(f'ask the user for "{ask if literal_go(ask) else "merge the stack"}"')
if reasons:
    deny(*reasons)
if DRY_RUN:
    print("would pass")
