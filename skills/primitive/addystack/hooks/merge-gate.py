#!/usr/bin/env python3
"""PreToolUse on Bash: before `gh pr merge` or `gh stack merge`, check every open PR the
command would merge, and deny it unless
- the PR's own checks ran and passed, or, in a repo with no workflows in
  `.github/workflows`, or whose workflows' path and branch filters skip the PR
  (workflow_triggers.py), the user's latest prompt asks for the merge (`merge on go` in
  shared/workflow.md); a checkout whose trust is `gate` (resolved.py) needs no go for a
  merge line of the form `stack.sh where` prints (BOUND) when no workflow exists at the
  PR's base, head, or default branch, since the fresh Done below is enough,
- the repo's default branch is green: its latest checks passed, or it has none,
- a fresh work-verifier's latest verdict for that exact diff is Done (verdicts.py),
- the PR's base branch gained no commits since the PR branched that touch files the PR
  changes: its checks and verdict ran against the older base, GitHub can't require
  up-to-date branches here, and owner threads build and merge PRs in parallel,
- in a checkout whose policy names a review App (resolved.py), the PR's head is approved
  by that App or by a person who can push to the repo, neither has an active request for
  changes, every person whose review was requested approved since their latest request
  and didn't request changes after (an approval a later dismissal undid still counts,
  until they're requested again), and no team's requested review is pending: a base that
  keeps stale approvals would otherwise merge a head the App hasn't reviewed, and GitHub
  drops a request once its reviewer leaves any review, so one approval would pass a
  handoff that named several people; and a PR body with Decisions-table rows holds the
  author's Gated line (gated_line.py), their verdict on each gated decision.
GitHub can't require checks on these private repos on a free plan (branch protection and
rulesets return HTTP 403), so nothing on GitHub's side stops a red merge. On Oct 11, 2026
a Strict stack merged 11 minutes after main went red, and a noyer PR merged with no CI,
no review, and no verify-work run on its final commit. The go never stands in for the
verdict or for failing checks. A command that writes out more than one merge is denied, since the
checks read one. A go is a short literal merge request (merge_go.py), or a
pick of the reply's stop:merge option whose text is itself one (turn_block.py); either names
the PR or none. A T3 delegated child, a question, or a "don't merge" gives none. A pick answers
the last reply before it, past messages T3 says another agent sent that landed in the same
turn, such as a worker's result that arrived as they typed, whose own turn blocks never
count; a denial says what a pick picked and why it isn't a go. Messages another thread sent
are dropped (transcripts.py); in T3, a state database it can't read, or a session no T3
thread owns, gives no go.
The user merging from their own terminal isn't affected. Fails closed: when a check can't
run, the merge is denied. Codex runs it too, but a crash or timeout there lets the merge
through, since Codex has no `onFailure: "block"`. Known limits: merges through `gh api`
or a push to the base branch, `gh` run by its path, a command that runs only inside
quotes or a heredoc, one merge a tool such as `xargs` repeats, and in Codex a merge
reached only through `workdir`, which is checked against the session's cwd.

`merge-gate.py --dry-run '<merge command>' [--transcript PATH] [--session ID]` runs the same
checks from the current directory and prints the PRs it resolves, then each reason or
`would pass` (exit 1 or 0). It reads the latest prompt from this session's transcript
(CLAUDE_CODE_SESSION_ID in Claude Code, CODEX_THREAD_ID in Codex), so ask it in the turn
that would merge."""
import json, os, re, subprocess, sys

from shell_dirs import HEREDOC, MERGE, NOT_A_MERGE, QUOTED, Walk

DRY_RUN = sys.argv[1:2] == ["--dry-run"]
# Where the deny reasons send an agent that merged from the wrong checkout.
STACK_SH = os.path.normpath(os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "scripts",
                                         "stack.sh")).replace(os.path.expanduser("~"), "~", 1)

if DRY_RUN:
    import user_turn  # here, as below: a broken module then blocks only merges
    payload = user_turn.dry_run_payload(sys.argv[2:], "merge-gate.py")
else:
    payload = json.load(sys.stdin)
command = (payload.get("tool_input") or {}).get("command", "")
cwd = payload.get("cwd") or os.getcwd()

# Heredoc bodies and quoted strings are data (PR bodies, grep patterns), not commands.
code = QUOTED.sub("''", HEREDOC.sub("", command))
# Redirections aren't arguments: `gh stack merge --yes 2>&1` merges the current stack.
code = re.sub(r"\d*(?:>>?|<)(?:&\d+-?|\s*[^\s;&|]+)", " ", code)
# Every merge the command would run.
merges = [found for found in MERGE.finditer(code) if not NOT_A_MERGE & set(found.group(2).split())]
match = merges[0] if merges else None
kind, args = (match.group(1), match.group(2).split()) if match else (None, [])
if not match:
    if DRY_RUN:
        print("would pass: no `gh pr merge` or `gh stack merge` outside quotes for the gate to check")
    sys.exit(0)

# Where the merge runs, read as ready-gate.py reads it (shell_dirs.Walk): a cd that may not run
# before the merge, or whose directory the gate can't read, leaves the checkout unknown, and
# the gate denies, naming the command that passes. A command substitution, as in
# `d=$(ls -d …); cd $d`, runs in its own shell and moves nothing.
walk = Walk(re.sub(r"\$\([^()`]*\)", "''", code[:match.start()]), cwd)
for _ in walk:
    pass
cwd = walk.cwd
# The merge lines gate's no-go merge trusts, as `stack.sh where` prints them: the whole command
# is at most one cd, an optional `gh pr ready N`, and one merge of a PR by number, or of this
# checkout's stack, with no flag that can name another repo. Any other shell, such as a
# subshell or -R, could merge something the checks below never saw, so it needs the go.
BOUND = re.compile(r"\s*(?:cd\s+[^\s;&|()<>`$'\"]+\s*&&\s*)?(?:gh\s+pr\s+ready\s+\d+\s*&&\s*)?"
                   r"gh\s+(?:pr\s+merge\s+\d+|stack\s+merge(?:\s+\d+)?)"
                   r"(?:\s+(?:--merge|--squash|--rebase|--delete-branch|--auto|--yes|-[msrd]))*\s*")
bound = bool(BOUND.fullmatch(command)) and not os.environ.get("GH_REPO")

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

# The checks below read one merge, so a second would merge on the first one's go and verdict.
if len(merges) > 1:
    deny(f"this command runs {len(merges)} merges and the gate checks one: run each merge as its own command")

def run(*cmd):
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=40)
    if result.returncode:
        raise RuntimeError(f"`{' '.join(cmd[:4])}` failed: {result.stderr.decode(errors='replace').strip()[:200]}")
    return result.stdout.decode(errors="surrogateescape")

def user_go(numbers, owner, repo):
    """(go, note): whether the user's latest prompt in this session asks to merge the last
    of numbers, pr, and, for a prompt that doesn't, why: what a key picked, or that a typed
    prompt is neither a key nor a go. A
    go is a literal go (merge_go.py), or a key that picks an option of the reply it answered
    (user_turn.answered, turn_block.picked) that is a stop:merge and is itself a literal go;
    either names pr or no PR, and no PR of numbers in another repo (merge_go.names).
    stop:merge also covers marking ready, so "mark #17 ready, but don't merge" isn't one. A
    pick needs that reply's turn block, so an earlier reply's option, a reply without one,
    or a block in a message another agent sent gives no go."""
    pr = numbers[-1]
    try:
        import turn_block, user_turn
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
        key = turn_block.PICK.fullmatch(prompt)
        if not key:
            # Say why, so the agent doesn't guess: on Nov 27, 2026 one blamed a missing turn
            # block for "A merge #139", which the gate then read as neither a pick nor a go.
            return False, (f"{said} is neither a key nor a plain request to merge, so it gives no go"
                           if prompt.strip() else None)
        reply = user_turn.answered(found)
        option = turn_block.picked(reply, prompt)
        if option is None:
            return False, f"{said} picks nothing: {user_turn.letter_miss(reply, key.group(1).lower())}"
        if option.cls != "stop:merge" or not literal_go(option.text):
            return False, f'{said} picks "{option.text}" from your reply before it, which isn\'t a merge go'
        if not names(option.text, pr, owner, repo, numbers):
            return False, (f'{said} picks "{option.text}" from your reply before it, not a merge of #{pr}; '
                           "a turn block in a message you didn't write, such as a worker's result, never counts")
        return True, None
    except Exception:
        return False, None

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
    counted = [review for review in pull["latestOpinionatedReviews"]["nodes"] if review["author"]
               and (review["author"]["__typename"] == "User" and review["authorCanPushToRepository"]
                    or review["author"]["__typename"] == "Bot" and review["author"]["login"] == app)]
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

def gated_reasons(n, body):
    """Why PR n can't merge yet in a checkout whose policy names a review App: a body with
    Decisions-table rows holds the author's Gated line, which request-human-review's
    mark-ready step writes."""
    if not any(gated_line.TABLE_ROW.match(row) for row in body.splitlines()):
        return []
    try:
        found = gated_line.read(body)
    except ValueError as error:
        return [f"#{n}'s Gated line can't be read ({error}): fix it with request-human-review's mark-ready step"]
    return [] if found else [f"#{n} has Decisions rows but no Gated line, the author's verdict on each gated "
                             "decision: get it with request-human-review's mark-ready step"]

def base_overlap(pull):
    """Paths both the PR and its base branch changed since the PR branched, against the
    fetched base tip: GitHub's baseRefOid stays where the PR last synced."""
    tip = run("git", "rev-parse", "--verify", f"refs/remotes/origin/{pull['baseRefName']}^{{commit}}").strip()
    fork = run("git", "merge-base", tip, pull["headRefOid"]).strip()
    if fork == tip:
        return []
    changed = lambda oid: set(filter(None, run("git", "diff", "-z", "--name-only", "--no-renames", fork, oid).split("\0")))
    return sorted(changed(pull["headRefOid"]) & changed(tip))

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

VALUE_FLAGS = {"-R", "--repo", "-b", "--body", "-F", "--body-file", "-t", "--subject",
               "-A", "--author-email", "--match-head-commit", "--method"}
repo, positional, skip = None, [], False
for i, arg in enumerate(args):
    if skip:
        skip = False
    elif arg in ("-R", "--repo"):
        repo, skip = (args[i + 1] if i + 1 < len(args) else None), True
    elif arg in VALUE_FLAGS:
        skip = True
    elif not arg.startswith("-"):
        positional.append(arg)
target = positional[0] if positional else None
repo_args = ["-R", repo] if repo else []
# gh api reads GH_HOST, not -R, so a repo named on another host sends its host to every query.
HOST = ["--hostname", repo.split("/")[0]] if repo and repo.count("/") == 2 else []

def checkout(path):
    try:
        return subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=path, capture_output=True, text=True,
                              timeout=20).stdout.strip() == "true"  # a bare repo prints false
    except (OSError, subprocess.SubprocessError):
        return False

# A merge the gate can't place in its checkout gets pointed at the locator.
WHERE = (f"`{STACK_SH} where {'#' + target if target and target.isdigit() else '<branch|#PR>'}`, run in a "
         "checkout of the repo, prints the checkout to merge from and the merge line to run there")
if "dir" in walk.unknown:
    deny(f"this command {walk.unknown['dir']}, so the gate can't tell which checkout the merge runs in: run "
         f"`cd <checkout> && {match.group(0).strip()}` on its own", WHERE)

# A merge named with -R from outside any checkout, as `cd /tmp && gh pr merge 12 -R o/r`, is
# checked in the session's own checkout when that's a clone of the same repo: the checks need
# only its git objects and verdict store. The clone is matched to the repo below.
session = payload.get("cwd") or os.getcwd()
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

numbers = None
try:
    if kind == "pr":
        numbers = [int(run("gh", "pr", "view", *([target] if target else []), *repo_args,
                           "--json", "number", "--jq", ".number"))]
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
    if borrowed:  # the same repo on the same host: -R can name one on another host
        url = lambda *named: subprocess.run(["gh", "repo", "view", *named, "--json", "url", "--jq", ".url"], cwd=cwd,
                                            capture_output=True, text=True, timeout=40,
                                            env={k: v for k, v in os.environ.items() if k != "GH_REPO"}).stdout.strip()
        clone = url()
        if not clone or clone.lower() != url(repo).lower():
            deny(f"this merge runs outside a checkout of {owner}/{name}, so the gate can't read its verdicts: run "
                 f"it from one, as `cd <checkout of {owner}/{name}> && gh {kind} merge {' '.join(args)}`", WHERE)
    prs = " ".join(f"p{n}: pullRequest(number: {n}) {{ number state body baseRefName baseRefOid headRefOid "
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

    import gated_line, resolved, verdicts  # here, so a broken module blocks only merges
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
    overlap = {n: base_overlap(p) for n, p in zip(numbers, pulls)}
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
    elif state is None and not no_ci[n]:  # a gate repo with no CI needs only the Done checked below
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
        reasons.extend(gated_reasons(n, pr.get("body") or ""))
    if overlap[n]:
        paths = ", ".join(f"`{path}`" for path in overlap[n][:3])
        more = f", and {len(overlap[n]) - 3} more" if len(overlap[n]) > 3 else ""
        reasons.append(f"#{n}'s base `{pr['baseRefName']}` gained commits since it branched that touch "
                       f"files it changes ({paths}{more}): restack it onto `{pr['baseRefName']}` with "
                       f"`{STACK_SH} restack`, push, and wait for green")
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
