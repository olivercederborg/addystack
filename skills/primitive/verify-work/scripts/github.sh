#!/usr/bin/env bash
# Copy of shared/scripts/github.sh, written by scripts/sync-copies.py: edit the source, then run the script.
# GitHub commands for PR reviews. Run inside the repo; github.md says when to use each.
#
#   github.sh threads N                   every review thread, one JSON object per line
#   github.sh feedback N                  review bodies, conversation comments, CI checks
#   github.sh required N                  each check the base branch requires, with its state
#   github.sh mergeable N                 GitHub's merge verdict for the head; exit 0 only when it can merge
#   github.sh head N                      the PR's head commit SHA
#   github.sh target [N]                  the diff the merge gate checks, its verdict, and the branch's last one
#   github.sh target --branch B [--parent P]  the same for a branch with no PR, against P or the default branch
#   github.sh reply N COMMENT_ID FILE [SHA]  reply to a thread (its first comment's replyTo id)
#   github.sh comment N FILE [SHA]        a PR comment
#   github.sh request N LOGIN...          request each login's review of the PR
#   github.sh resolve THREAD_ID           resolve a review thread
#   github.sh anchors N DRAFTS.json       label each draft's lines changed, context only, or outside the diff
#   github.sh review N SHA DRAFTS.json [EVENT BODY]  post inline comments as one review; EVENT is
#                                         COMMENT or REQUEST_CHANGES, with BODY as the review's body
#   github.sh approve N SHA [DRAFTS.json [BODY]]  approve the head, with any inline comments and a body
#   github.sh submit N REVIEW_ID          post a pending review this script created, at its own commit
#   github.sh discard N REVIEW_ID         delete a pending review, which nobody else sees
#   github.sh dismiss N REVIEW_ID FILE    dismiss a review, with FILE as the message
#   github.sh viewer                      the login gh posts as, such as an App's <slug>[bot]
#   github.sh reviewed N [LOGIN]          the viewer's, or LOGIN's, latest review but a bare thread reply:
#                                         {id, state, commit_id, active, approved}: active, their approval or
#                                         request for changes that counts; approved, their latest, even dismissed
#   github.sh landed N REVIEW_ID          read back the comments a review posted
#
# DRAFTS.json: [{"path": "src/a.ts", "line": 42, "side": "RIGHT", "body_file": "d1.md"}],
# with optional "start_line" and "start_side" for a range. DRY_RUN=1 prints each write
# instead of sending it. review, approve, and a reply or comment given a SHA send nothing
# unless the PR's head is still that SHA, and submit nothing unless it's still the pending
# review's commit; each exits 3 when the head reads differently, or not at all, after it
# sent. Keep each reply or comment in its own draft file with its hidden retry record.
# Retry with the same file. Use a new file to repeat a message after someone else comments.
set -euo pipefail

usage() { grep -v '^# Copy of ' "$0" | sed -n '2,34p' | sed 's/^# \{0,1\}//' >&2; exit 2; }
repo() { gh repo view --json owner,name --jq '.owner.login + "/" + .name'; }
send() {
  if [ "${DRY_RUN:-}" = 1 ]; then printf 'DRY_RUN:'; printf ' %q' "$@"; echo; else "$@"; fi
}

# Right before a write that rests on code reviewed at $2: exit 1, sending nothing, unless
# PR $1's head is still $2. A head it can't read counts as moved.
at_head() {
  local head
  if ! head=$("$0" head "$1") || [ -z "$head" ]; then
    echo "couldn't read #$1's head, so nothing was sent" >&2; exit 1
  fi
  if [ "$head" != "$2" ]; then
    echo "the head moved from $2 to $head, so nothing was sent; re-check against it first" >&2; exit 1
  fi
}

# Right after that write: no check closes the gap between the last read and GitHub storing
# the write, so read the head again, and exit 3 when it moved or can't be read: what went
# out needs a re-check against the head, and resending it would be refused or skipped anyway.
sent_at() {
  [ "${DRY_RUN:-}" = 1 ] && return 0
  local head
  if ! head=$("$0" head "$1" 2>/dev/null) || [ -z "$head" ]; then
    echo "sent after checking $2, but couldn't re-read #$1's head; re-check what went out" >&2; exit 3
  fi
  [ "$head" = "$2" ] && return 0
  echo "sent after checking $2, but the head now reads $head; re-check what went out against it" >&2
  exit 3
}

# Both comment lists arrive in ascending ID order. A fresh draft looks back to the
# last other author. On retry, keep looking past later comments to the saved ID.
posted() {
  python3 -c '
import hashlib, json, os, sys
from pathlib import Path
viewer, target, file = sys.argv[1:]
draft = Path(file)
same = lambda text: (text or "").replace("\r\n", "\n").rstrip()
body = same(draft.read_text())
key = hashlib.sha256(json.dumps([draft.name, viewer, target, body]).encode()).hexdigest()
record = draft.with_name(f".github-{key}.after")
comments = [json.loads(line) for line in sys.stdin if line.strip()]

try:
    after = int(record.read_text())
except FileNotFoundError:
    after = comments[-1]["id"] if comments else 0
    for c in reversed(comments):
        if c["login"] != viewer:
            break
        if same(c["body"]) == body:
            # Include an existing match on later retries of this draft too.
            after = c["id"] - 1
            break
    if os.environ.get("DRY_RUN") != "1":
        with record.open("x") as f:
            print(after, file=f)
for c in comments:
    if c["id"] > after and c["login"] == viewer and same(c["body"]) == body:
        if not c["html_url"]:
            sys.exit("matching comment has no URL. Check what landed before retrying")
        print(c["html_url"])
        break' "$@"
}

# The review body: the draft comments (none without DRAFTS.json), `event` when given, and
# the review's own body when BODY is; without an event, GitHub creates a pending review.
review_payload() {
  python3 - "$@" <<'PY'
import json, os, sys
sha, drafts_path, event, body_path = (sys.argv[1:] + ["", "", ""])[:4]
comments = []
for draft in json.load(open(drafts_path)) if drafts_path else []:
    comment = {key: draft[key] for key in ("path", "line", "side", "start_line", "start_side") if key in draft}
    comment.setdefault("side", "RIGHT")
    comment["body"] = open(os.path.join(os.path.dirname(os.path.abspath(drafts_path)), draft["body_file"])).read()
    comments.append(comment)
json.dump({"commit_id": sha, "comments": comments, **({"event": event} if event else {}),
           **({"body": open(body_path).read()} if body_path else {})}, sys.stdout)
PY
}

cmd=${1:-}; [ -n "$cmd" ] || usage; shift
case "$cmd" in
  threads)
    [ $# = 1 ] || usage
    slug=$(repo)
    # A thread's first comment is the reply target; `truncated` means more than 100
    # comments, so fetch the rest before judging whether it's answered.
    gh api graphql --paginate -f owner="${slug%/*}" -f repo="${slug#*/}" -F number="$1" -f query='
query($owner:String!,$repo:String!,$number:Int!,$endCursor:String){repository(owner:$owner,name:$repo){pullRequest(number:$number){
  reviewThreads(first:50, after:$endCursor){pageInfo{hasNextPage endCursor} nodes{id isResolved isOutdated path line originalLine
    comments(first:100){totalCount nodes{fullDatabaseId author{login} body url createdAt}}}}}}}' \
      --jq '.data.repository.pullRequest.reviewThreads.nodes[] | {id, isResolved, isOutdated, path, line, originalLine,
        replyTo: .comments.nodes[0].fullDatabaseId, lastAuthor: .comments.nodes[-1].author.login,
        truncated: (.comments.totalCount > (.comments.nodes | length)),
        comments: [.comments.nodes[] | {author: .author.login, body, url, createdAt}]}'
    ;;
  feedback)
    [ $# = 1 ] || usage
    gh pr view "$1" --json reviews,comments \
      --jq '{reviews: [.reviews[] | {author: .author.login, state, body}], comments: [.comments[] | {author: .author.login, body, url}]}'
    # gh pr checks exits 1 when checks fail and 8 while pending; that's their state, not an error.
    status=0; gh pr checks "$1" || status=$?
    echo "checks exit $status (0 passing, 1 failing, 8 pending)"
    # A host can report a build it skipped as passing, such as Vercel's "Canceled by Ignored Build Step".
    gh pr checks "$1" --json name,bucket,description --jq '.[] | select(.bucket == "pass" and
      ((.description // "") | test("^(cancell?ed|skipped)\\b"; "i"))) | "not run: \(.name) (\(.description))"' || true
    "$0" required "$1"
    ;;
  required)
    [ $# = 1 ] || usage
    slug=$(repo)
    read -r base draft <<< "$(gh pr view "$1" --json baseRefName,isDraft --jq '"\(.baseRefName) \(.isDraft)"')"
    # `gh pr checks --required` leaves out required checks that haven't reported yet, so
    # read the contexts from the base branch's rulesets and classic branch protection, each
    # with the app it must come from, when the rule names one.
    # A private repo without GitHub Pro can't read rulesets and answers 403 with an
    # upgrade message, which means no required checks from them. Any other 403, such as
    # a rate limit, is an error.
    err=$(mktemp)
    if ! rules=$(gh api "repos/$slug/rules/branches/$base" 2>"$err" \
      --jq '.[] | select(.type == "required_status_checks") | .parameters.required_status_checks[]
        | "\(.context)\t\(.integration_id // "")"'); then
      if ! grep -q 'Upgrade to GitHub Pro.*(HTTP 403)' "$err"; then
        cat "$err" >&2; rm -f "$err"; exit 1
      fi
      rules=""
    fi
    rm -f "$err"
    # Classic protection's required contexts, from the branch itself: its protection
    # endpoint needs administration read, which an App reviewer lacks, so a 403 there would
    # read as no required checks. An unprotected branch's enforcement level is off.
    classic=$(gh api "repos/$slug/branches/$base" --jq '.protection.required_status_checks // empty
      | select(.enforcement_level != "off")
      | if (.checks // []) != [] then .checks[] | "\(.context)\t\(.app_id // "")" else (.contexts // [])[] end') || exit 1
    contexts=$(printf '%s\n%s\n' "$rules" "$classic" | sed '/^$/d' | sort -u)
    # The head's checks and statuses, bucketed as gh pr checks does (its aggregate.go), which
    # keeps only each check's newest run, by name and app: an older pass never hides a re-run
    # that is pending or failed. Read here rather than through gh pr checks, so an App's token can
    # read them: a run's workflow needs the App's Actions: read permission, and without it the runs
    # of one check can't be told apart, so that is an error. Checks it can't read are an error, never none.
    err=$(mktemp)
    if ! checks=$(gh api graphql --paginate -f owner="${slug%/*}" -f repo="${slug#*/}" -F number="$1" -f query='
query($owner:String!,$repo:String!,$number:Int!,$endCursor:String){repository(owner:$owner,name:$repo){pullRequest(number:$number){
  commits(last:1){nodes{commit{statusCheckRollup{contexts(first:100, after:$endCursor){pageInfo{hasNextPage endCursor}
    nodes{__typename ... on CheckRun{name status conclusion databaseId checkSuite{app{databaseId} workflowRun{event workflow{id}}}} ... on StatusContext{context state}}}}}}}}}}' \
        --jq 'def bucket: if . == "SUCCESS" then "pass" elif . == "SKIPPED" or . == "NEUTRAL" then "skipping"
          elif . == "ERROR" or . == "FAILURE" or . == "TIMED_OUT" or . == "ACTION_REQUIRED" then "fail"
          elif . == "CANCELLED" then "cancel" else "pending" end;
          .data.repository.pullRequest.commits.nodes[0].commit.statusCheckRollup.contexts.nodes[]?
          | if .__typename == "CheckRun"
            then ["check", .name, (.checkSuite.app.databaseId // "" | tostring),
                  (if .checkSuite.workflowRun then "\(.checkSuite.workflowRun.workflow.id)/\(.checkSuite.workflowRun.event)" else "" end),
                  (.databaseId | tostring), ((if .status == "COMPLETED" then .conclusion else .status end) | bucket)] | join("\t")
            else ["status", .context, "", "", "0", (.state | bucket)] | join("\t") end' 2>"$err"); then
      if grep -q 'Resource not accessible by integration' "$err"; then
        echo "github.sh required: this token can't read the checks' workflow runs; a GitHub App needs the Actions: read permission" >&2
      else cat "$err" >&2; fi
      rm -f "$err"; exit 1
    fi
    rm -f "$err"
    # Each check counts by its newest run, by creation order, which a missing or equal start time
    # can't settle. Runs of one check share a type, a name, an app, and a workflow and event, as
    # gh pr checks groups them (aggregate.go's eliminateDuplicates), so an older pass never hides
    # a re-run that is pending or failed. Workflows count by id: two workflows may share a name.
    # Rows are type, name, app id, workflow and event, creation order and bucket; checks keep
    # name, app id and bucket.
    checks=$(printf '%s\n' "$checks" | awk -F'\t' 'NF { key = $1 FS $2 FS $3 FS $4
      if (!(key in at) || $5 + 0 > at[key]) { at[key] = $5 + 0; row[key] = $2 FS $3 FS $6 } }
      END { for (key in row) print row[key] }')
    # Checks of one name from two workflows or apps, or a check and a status, all count,
    # so the worst of them does. The required contexts count, or every reported check when the
    # base requires none; one that failed, was cancelled, or is running shows CI ran. A context
    # that must come from one app counts only that app's checks: a commit status doesn't say
    # which app set it, so it never counts there.
    pending=0 ran=0
    counted=${contexts:-$(printf '%s\n' "$checks" | cut -f1 | sort -u)}
    while IFS=$'\t' read -r context app; do
      [ -n "$context" ] || continue
      state=$(printf '%s\n' "$checks" | awk -F'\t' -v name="$context" -v app="$app" \
        '$1 == name && (app == "" || $2 == app) { seen[$3] = 1 }
        END { split("fail cancel pending skipping pass", order, " ")
              for (i = 1; i <= 5; i++) if (order[i] in seen) { print order[i]; exit }
              print "not reported" }')
      case $state in pending|fail|cancel) ran=1 ;; esac
      [ -n "$contexts" ] || continue
      printf '%s\t%s\n' "$context" "$state"
      case $state in pass|skipping) ;; *) pending=1 ;; esac
    done <<< "$counted"
    [ -n "$contexts" ] || echo "no required checks on $base"
    # A workflow that reads `pull_request.draft` usually skips its jobs on a draft while
    # their aggregate checks pass, so green there can mean no CI ran. A skipped check on
    # the head shows it did skip: a draft whose CI ran before it went back to draft has
    # none. The workflows come from the base tip on GitHub, so any checkout works unfetched.
    skips=""
    if [ "$draft" = true ] && printf '%s\n' "$checks" | cut -f3 | grep -qx skipping; then
      skips=$(gh api graphql -f owner="${slug%/*}" -f repo="${slug#*/}" -f expression="$base:.github/workflows" -f query='
query($owner:String!,$repo:String!,$expression:String!){repository(owner:$owner,name:$repo){
  object(expression:$expression){... on Tree{entries{name object{... on Blob{text}}}}}}}' \
        --jq '(.data.repository.object.entries // [])[] | select((.object.text // "") | contains("pull_request.draft")) | .name' \
        | paste -sd ' ' -)
    fi
    if [ -n "$skips" ]; then echo "workflows that skip drafts: $skips"; fi
    if [ -n "$skips" ] && [ "$ran" = 0 ]; then
      echo "required: not run (draft; CI skips drafts here)"
    else
      echo "required: $([ "$pending" = 0 ] && echo "all passed" || echo "not all passed")"
    fi
    ;;
  mergeable)
    [ $# = 1 ] || usage
    # GitHub's own verdict, not one rebuilt from check states: a label event can re-run CI
    # with skipped required jobs and block the merge while every check looks green.
    # UNKNOWN means GitHub is still computing it; read it again.
    read -r state draft merge_state head <<< "$(gh pr view "$1" --json state,isDraft,mergeStateStatus,headRefOid \
      --jq '"\(.state) \(.isDraft) \(.mergeStateStatus) \(.headRefOid)"')"
    echo "head $head"
    echo "state $state · draft $draft · merge state $merge_state"
    "$0" required "$1" || true
    if [ "$state" != OPEN ]; then echo "mergeable: no ($(printf %s "$state" | tr "[:upper:]" "[:lower:]"))"; exit 1; fi
    if [ "$draft" = true ]; then echo "mergeable: no (draft; merge state once ready: $merge_state)"; exit 1; fi
    case $merge_state in
      CLEAN|HAS_HOOKS) echo "mergeable: yes" ;;
      UNKNOWN) echo "mergeable: unknown (GitHub is still computing it)"; exit 8 ;;
      DRAFT) echo "mergeable: no (draft)"; exit 1 ;;
      BLOCKED) echo "mergeable: no (blocked: a required check, review, or rule)"; exit 1 ;;
      BEHIND) echo "mergeable: no (behind its base)"; exit 1 ;;
      DIRTY) echo "mergeable: no (conflicts)"; exit 1 ;;
      UNSTABLE) echo "mergeable: no (a non-required check fails)"; exit 1 ;;
      *) echo "mergeable: no ($merge_state)"; exit 1 ;;
    esac
    ;;
  head)
    [ $# = 1 ] || usage
    gh pr view "$1" --json headRefOid --jq .headRefOid
    ;;
  target)
    if [ "${1:-}" = --branch ]; then
      [ $# = 2 ] || { [ $# = 4 ] && [ "$3" = --parent ]; } || usage
      n=none branch=$2 base=${4:-}
      [ -n "$base" ] || base=$(gh repo view --json defaultBranchRef --jq .defaultBranchRef.name)
      # A branch's tip: origin's when the local branch is behind it or missing, else the
      # local one, which a stack's unpushed layers and a diverged branch keep.
      tip() {
        git fetch --quiet --no-tags origin "$1" 2>/dev/null || true
        local mine theirs
        mine=$(git rev-parse --verify --quiet "refs/heads/$1^{commit}") || true
        theirs=$(git rev-parse --verify --quiet "refs/remotes/origin/$1^{commit}") || true
        if [ -n "$mine" ] && { [ -z "$theirs" ] || ! git merge-base --is-ancestor "$mine" "$theirs"; }; then
          echo "$mine"
        elif [ -n "$theirs" ]; then
          echo "$theirs"
        else
          echo "no branch $1 here or on origin" >&2; return 1
        fi
      }
      base_sha=$(tip "$base")
      head_sha=$(tip "$branch")
    else
      [ $# -le 1 ] || usage
      pr=$(gh pr view ${1:+"$1"} --json number,baseRefName,baseRefOid,headRefOid,headRefName \
        --jq '"\(.number) \(.baseRefName) \(.baseRefOid) \(.headRefOid) \(.headRefName)"')
      read -r n base base_sha head_sha branch <<< "$pr"
      # Fetch as merge-gate.py does, so both SHAs exist locally and the diff matches its own.
      git fetch --quiet --no-tags origin "$base" "pull/$n/head"
    fi
    local_head=$(git rev-parse HEAD)
    [ "$local_head" = "$head_sha" ] && match=matches || match=differs
    [ -z "$(git status --porcelain --untracked-files=no)" ] && clean=yes || clean=no
    printf 'pr: %s\nbranch: %s\nbase: %s\nbase_sha: %s\nhead_sha: %s\nlocal_head: %s (%s)\nclean: %s\n' \
      "$n" "$branch" "$base" "$base_sha" "$head_sha" "$match" "$local_head" "$clean"
    # A skill bundles verdicts.py beside this script; the repo keeps it in hooks/.
    verdicts="$(dirname "$0")/verdicts.py"
    [ -f "$verdicts" ] || verdicts="$(dirname "$(realpath "$0")")/../../skills/primitive/addystack/hooks/verdicts.py"
    python3 "$verdicts" status "$base_sha" "$head_sha"
    # The branch's last verdict, for verify-work's quick re-check, and whether a re-check can
    # change it, read only in a clean checkout at head_sha, untracked files included: a
    # checkout past it holds commits no verdict saw, and other files would be what its checks run.
    if [ "$match" = matches ] && [ -z "$(git status --porcelain)" ]; then
      python3 "$verdicts" last "$branch" "$base_sha" "$head_sha"
    else
      python3 "$verdicts" last "$branch"
    fi
    ;;
  reply|comment)
    [ $# -ge 2 ] || usage
    pr=$1; shift
    if [ "$cmd" = reply ]; then
      { [ $# = 2 ] || [ $# = 3 ]; } && [[ $1 =~ ^[0-9]+$ ]] || usage
      slug=$(repo)
      list="repos/$slug/pulls/$pr/comments"
      target="$list/$1/replies"
      filter="select(.id == $1 or .in_reply_to_id == $1)"
      shift
      write=(gh api --method POST "$target" -F body=@"$1" --jq .html_url)
    else
      [ $# = 1 ] || [ $# = 2 ] || usage
      slug=$(repo)
      list="repos/$slug/issues/$pr/comments"
      target=$list
      filter=.
      write=(gh pr comment "$pr" --body-file "$1")
    fi
    viewer=$("$0" viewer)
    comments=$(gh api --paginate "$list" --jq ".[] | $filter | {id, login: .user.login, body, html_url}")
    url=$(printf '%s\n' "$comments" | posted "$viewer" "$target" "$1")
    if [ -n "$url" ]; then
      echo "already posted: $url"
    else
      [ $# = 1 ] || at_head "$pr" "$2"
      send "${write[@]}"
    fi
    [ $# = 1 ] || sent_at "$pr" "$2"
    ;;
  request)
    [ $# -ge 2 ] || usage
    n=$1; shift
    fields=()
    for login in "$@"; do fields+=(-f "reviewers[]=$login"); done
    send gh api --method POST "repos/$(repo)/pulls/$n/requested_reviewers" "${fields[@]}" \
      --jq '[.requested_reviewers[].login] | join(" ")'
    ;;
  resolve)
    [ $# = 1 ] || usage
    send gh api graphql -f threadId="$1" \
      -f query='mutation($threadId:ID!){resolveReviewThread(input:{threadId:$threadId}){thread{isResolved}}}'
    ;;
  anchors)
    [ $# = 2 ] || usage
    files=$(mktemp)
    gh api --paginate "repos/$(repo)/pulls/$1/files" --jq '.[] | {filename, patch}' > "$files"
    # GitHub accepts a comment on any line a hunk shows, context lines included, so "in the
    # diff" doesn't mean "written by this PR". Exits 1 when a line is outside the diff.
    python3 - "$files" "$2" <<'PY'
import json, re, sys
files_path, drafts_path = sys.argv[1:]
labels = {}
for raw in open(files_path):
    file = json.loads(raw)
    right, left, old, new = {}, {}, 0, 0
    for row in (file.get("patch") or "").split("\n"):
        hunk = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", row)
        if hunk:
            old, new = int(hunk[1]), int(hunk[2])
        elif row.startswith("+"):
            right[new] = "added"; new += 1
        elif row.startswith("-"):
            left[old] = "deleted"; old += 1
        elif not row.startswith("\\"):
            right[new] = left[old] = "context"; old += 1; new += 1
    labels[file["filename"], "RIGHT"], labels[file["filename"], "LEFT"] = right, left
outside = False
for draft in json.load(open(drafts_path)):
    side, end = draft.get("side", "RIGHT"), draft["line"]
    start, start_side = draft.get("start_line", end), draft.get("start_side", side)
    span = range(start, end + 1) if start_side == side else [start, end]
    sides = [side] * len(span) if start_side == side else [start_side, side]
    found = [labels.get((draft["path"], s), {}).get(n) for n, s in zip(span, sides)]
    missing = [n for n, label in zip(span, found) if label is None]
    if missing:
        outside = True
        verdict = f"outside the diff at line {missing[0]}"
    elif all(label == "context" for label in found):
        verdict = "context only: the PR didn't write these lines"
    else:
        verdict = "changed"
    print(f"{draft['path']}:{start}-{end} {side}\t{verdict}")
sys.exit(1 if outside else 0)
PY
    ;;
  review)
    [ $# = 3 ] || { [ $# = 5 ] && { [ "$4" = COMMENT ] || [ "$4" = REQUEST_CHANGES ]; }; } || usage
    event=${4:-COMMENT}
    "$0" anchors "$1" "$3"
    slug=$(repo); payload=$(mktemp)
    # With an event and a body the review posts in one request, as approve does, so a failed
    # post leaves no pending review to block the next one.
    if [ $# = 5 ]; then
      review_payload "$2" "$3" "$event" "$5" > "$payload"
      at_head "$1" "$2"
      if [ "${DRY_RUN:-}" = 1 ]; then
        echo "DRY_RUN: post a review on $slug#$1 with event=$event and the body in $5:"; cat "$payload"; echo; exit 0
      fi
      gh api --method POST "repos/$slug/pulls/$1/reviews" --input "$payload" --jq .html_url
      sent_at "$1" "$2"
      exit
    fi
    review_payload "$2" "$3" > "$payload"
    at_head "$1" "$2"
    if [ "${DRY_RUN:-}" = 1 ]; then
      echo "DRY_RUN: create a pending review on $slug#$1, then submit it with event=COMMENT:"
      cat "$payload"; echo; exit 0
    fi
    # Leaving out `event` creates a pending review; submitting it with COMMENT and no
    # body posts only the inline comments.
    if ! id=$(gh api --method POST "repos/$slug/pulls/$1/reviews" --input "$payload" --jq .id); then
      echo "creating the review failed; an existing pending review blocks a new one:" >&2
      gh api --paginate "repos/$slug/pulls/$1/reviews" --jq '.[] | select(.state == "PENDING") | {id, user: .user.login, commit_id}' >&2
      echo "submit or discard one this script reported creating; show any other to the user, who decides" >&2
      exit 1
    fi
    echo "pending review $id holds the drafts unsent" >&2
    # The head can move between the two writes; then the review stays pending for a re-check.
    "$0" submit "$1" "$id"
    ;;
  submit)
    [ $# = 2 ] && [[ $2 =~ ^[0-9]+$ ]] || usage
    slug=$(repo)
    review=$(gh api "repos/$slug/pulls/$1/reviews/$2" --jq '"\(.state) \(.commit_id) \(.html_url)"')
    read -r state sha url <<< "$review"
    # A submit whose response was lost may have gone out: say so, and check it as a send.
    if [ "$state" != PENDING ]; then echo "review $2 is already $state: $url"; sent_at "$1" "$sha"; exit 0; fi
    if ! (at_head "$1" "$sha"); then
      echo "pending review $2 stays unsent at $sha; re-check its drafts, then post them again" \
        "after github.sh discard $1 $2" >&2
      exit 1
    fi
    # Submitting with COMMENT and no body posts only the inline comments.
    send gh api --method POST "repos/$slug/pulls/$1/reviews/$2/events" -f event=COMMENT --jq .html_url
    sent_at "$1" "$sha"
    ;;
  discard)
    [ $# = 2 ] && [[ $2 =~ ^[0-9]+$ ]] || usage
    send gh api --method DELETE "repos/$(repo)/pulls/$1/reviews/$2" --jq .state
    ;;
  approve)
    [ $# -ge 2 ] && [ $# -le 4 ] || usage
    [ -z "${3:-}" ] || "$0" anchors "$1" "$3"
    slug=$(repo); payload=$(mktemp)
    review_payload "$2" "${3:-}" APPROVE "${4:-}" > "$payload"
    at_head "$1" "$2"
    if [ "${DRY_RUN:-}" = 1 ]; then
      echo "DRY_RUN: approve $slug#$1 at $2:"; cat "$payload"; echo; exit 0
    fi
    gh api --method POST "repos/$slug/pulls/$1/reviews" --input "$payload" --jq .html_url
    sent_at "$1" "$2"
    ;;
  dismiss)
    [ $# = 3 ] || usage
    send gh api --method PUT "repos/$(repo)/pulls/$1/reviews/$2/dismissals" -f event=DISMISS -F message=@"$3" --jq .state
    ;;
  viewer)
    [ $# = 0 ] || usage
    gh api graphql -f query='{viewer{login}}' --jq .data.viewer.login
    ;;
  reviewed)
    [ $# = 1 ] || [ $# = 2 ] || usage
    # A pending review isn't submitted, so it isn't the last word on any head. A reviewer's
    # latest approval, request for changes or dismissal is what counts; a comment changes nothing.
    # A dismissed review reads DISMISSED; the timeline's dismissal says what it was. A reply in a
    # thread is stored as a comment review with no body, so it isn't the latest review either.
    # One assignment per line: in a combined one, set -e sees only the last substitution's status.
    if [ $# = 2 ]; then login=$2; else login=$("$0" viewer); fi
    # The login goes into a jq filter, so only a plain login or an App's <slug>[bot] passes.
    [[ $login =~ ^[A-Za-z0-9][A-Za-z0-9-]*(\[bot\])?$ ]] || { echo "not a GitHub login: $login" >&2; exit 2; }
    slug=$(repo)
    dismissed=$(mktemp)
    gh api --paginate "repos/$slug/issues/$1/timeline" \
      --jq '.[] | select(.event == "review_dismissed") | .dismissed_review | {review_id, state} | tojson' > "$dismissed"
    gh api --paginate "repos/$slug/pulls/$1/reviews" \
      --jq ".[] | select(.user.login == \"$login\" and .state != \"PENDING\") | {id, state, commit_id, bare: (.state == \"COMMENTED\" and (.body // \"\") == \"\")} | tojson" \
      | python3 -c '
import json, sys
reviews = [review for review in (json.loads(line) for line in sys.stdin if line.strip()) if not review.pop("bare")]
# GitHub documents a dismissal'"'"'s review_id as a string and a review'"'"'s id as a number.
was = {str(entry["review_id"]): entry["state"] for entry in map(json.loads, filter(str.strip, open(sys.argv[1])))}
decisive = [review for review in reviews if review["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED")]
active = decisive[-1] if decisive and decisive[-1]["state"] != "DISMISSED" else None
approvals = [review for review in reviews if review["state"] == "APPROVED"
             or review["state"] == "DISMISSED" and was.get(str(review["id"])) == "approved"]
if reviews:
    print(json.dumps({**reviews[-1], "active": active, "approved": approvals[-1] if approvals else None}))' "$dismissed"
    rm -f "$dismissed"
    ;;
  landed)
    [ $# = 2 ] || usage
    # The review's own comments endpoint returns line: null; the PR's comments carry the anchor.
    gh api --paginate "repos/$(repo)/pulls/$1/comments" \
      --jq ".[] | select(.pull_request_review_id == $2) | {path, start_line, line, side, commit_id, original_start_line, original_line, original_commit_id, body, html_url}"
    ;;
  *) usage ;;
esac
