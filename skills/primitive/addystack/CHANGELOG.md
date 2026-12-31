<!-- Copy of CHANGELOG.md, written by scripts/sync-copies.py: edit the source, then run the script. -->
# Changelog

Each release, newest first. `/addystack update` summarizes the entries above the version
you had.

## Unreleased

- **A coordinator can't do a worker's work in a checkout**: the coordinator skill sends
  every build, test, commit, and PR edit to a worker, yet a coordinator answering review
  findings edited test files, committed, restacked, and pushed in workers' checkouts, and
  went on after the user corrected it. The new `coordinator-hands-off-gate` hook denies
  those calls in a coordinator thread and says to send the work to the PR's owner, or a
  fresh worktree worker. Reads, the project folder, `gh pr comment`, `gh pr ready`, and
  merges still pass. A push goes to the worker too, which pushes on your go. It's opt-in: add
  `"hooks": { "enable": ["coordinator-hands-off-gate"] }` to your `addystack.jsonc` and
  run `addystack install`.
- **merge-gate skips the restack for a current PR, and asks for one when lint or CI
  config moved**: a file overlap between a PR and its moved base asked for a restack and
  a fresh Done, and the push after it cost an approval: on one 3-PR stack, 14 of 31
  pushes only restacked unchanged code. Yet in 6 weeks of that repo, 10 of the 19 merges
  that broke its default branch were a new lint, typecheck, CI, or baseline rule landing
  beside code written without it, and 9 of the 19 shared no file at all. Now an overlap
  needs no restack when the PR is approved, its checks passed, its Done holds for its
  diff as it stands, and GitHub reports it `CLEAN`. A base change since its Done to a
  file in the new policy field `restackOn` asks for the restack whatever the PR changes.
  It lists lint, typecheck, CI, and baseline config by default, such as tsconfig,
  oxlint, ESLint, and Biome files, suppression baselines, and `.github/workflows/`. A
  merge queue would make both rules redundant. After updating, run `addystack build`.
- **`mergeWhenApproved` merges an approved PR with no go**: a policy setting, off by
  default. When on, an approval of a verified PR's head, by the review App or by a person
  who can push, with no request for changes, stands in for the user's merge go once its
  checks pass: at `merge-on-go`, which then marks a verified stack ready with no go, and
  in merge-gate for a PR with no checks, which used to wait for a typed go even after its
  reviewer approved. `draft` ignores it, and merge-gate's other checks still hold.
  At `merge-on-go`, a coordinator merges on the approval too, and a child's `Mode:`
  line adds `, merge on approval`. Set it per repo in your config's `policy.repos`; a repo's own file can't turn it
  on. After updating, run `addystack build`.
- **A push that dismisses only an App's approval goes out with no card**: the rules already
  said a GitHub App's approval needs no go, yet on Dec 28 and 30, 2026 a coordinator held
  "push (dismisses frankie-reviewer's approvals)" for the user twice, 24.5 hours of a
  50-hour stack. Now card-check sends back a `stop:push` option whose text names only
  Apps, in one shape only, "push #12 (dismisses X's approval)", where every name ends in
  `[bot]` or is the checkout's review App's slug; any other card stays. The push is made with no card, by a worker for
  its own branch, and the reply is written again.
- **A compacted coordinator reloads its project before it acts**: after a compaction, a
  hook reminded the coordinator to read `project.md` and `standing-rules.md`, and on Dec
  30, 2026 one skipped the reminder: its second call pushed a worker's stack, and it went
  on doing workers' fixes, restacks, and pushes itself. Now the compaction also records
  what the thread owes, and until a Skill call has loaded the coordinator skill and the
  Read tool has read both files of each project it coordinates, its calls other than
  reading are denied, each denial naming what's left. Workers, subagents, and threads that
  coordinate nothing are unaffected. In Claude Code only. After updating, run
  `addystack install`.
- **scope-grill lists every place a cross-cutting rule applies**: a plan decision such as
  "every query reads only the authorized tenant's rows" named the rule but not where it
  holds, so the build kept finding new places mid-run, and the final review found three
  more. Now scope-grill searches the code for each place, lists it as `file:line` in the
  fold as the rule's audit list, has the checks cover each one, and hands the list to
  the cross-review.
- **Autopilot reviews a layer before its heavy checks**: a writer ran the full suites,
  and only then did autopilot review its diff, so any finding sent the layer through a
  second round of heavy checks, once for each layer of a stack. In one run, three review
  findings cost a second check round across a three-PR stack, about 15 to 20 minutes.
  Now the writer runs only focused checks, and autopilot reviews the diff against the
  plan and the lenses, fixes what it finds, and then runs the layer's full suites and
  timing or benchmark runs once. A coordinator's worker brief says the same. A fix after
  that, in autopilot's step 4 or `babysit`, reruns the full suites once before
  `verify-work`. `review-loop` and `verify-work` still run after, as before.
- **Test runs no longer fill the check queue**: Vitest and Jest runs counted toward
  `checkQueue.maxChecks` (4), so a few idle ones held every type check and lint: on
  Dec 23, 2026 ten of them kept one-second type checks stopped for minutes on a Mac 63% idle.
  Now they count toward `checkQueue.maxCores` only, and type checks and lints share
  `maxChecks` among themselves. A type check or lint that a `node --test` run started is
  no longer held either, since the stop can time out its test. On macOS a new type check
  or lint also waits while agents' commands together use over 20 GB, 8 GB under the
  guard's total, for up to 15 minutes. After updating, run
  `addystack install`, which restarts the guard.
- **push-gate is gone, and a one-time reminder takes its place**: push-gate denied every
  push that would dismiss an approval until the user's latest message matched its grammar.
  On one user's two machines it denied 133 pushes from Nov 25 to Dec 13, 2026: 55 because
  it couldn't read the command, 20 on a failed GitHub lookup, 17 over a GitHub App's
  approval alone, and 41 over a person's, 26 of them after the user had already agreed.
  Now `approval-reminder`, a git pre-push hook, stops an agent's push once when a person's
  approval would go, names the PR and who approved it, and lets the next push through. It
  reads no command and none of your words, so any yes counts, one a coordinator passes on
  included. Your own pushes, a GitHub App's approval, a repo that keeps approvals on a
  push, empty commits, and a failed lookup all pass. An agent could push again without
  asking, so the rule that such a push waits for you still stands in the instructions. Turn
  it off with `hooks.disable`; it needs a git that runs hooks from config, as
  `git-identity` does.
  card-check no longer checks a push option's wording. After updating, run
  `addystack install`. In Codex, hooks after push-gate can move up a place, so trust
  each one `addystack doctor` names again in `/hooks`. `push-gate.py` stays for
  one release as a file that does nothing, so settings from before the install don't block
  every command.
- **named-links-check reads Linear's current write tools**: Linear's hosted MCP server
  renamed its tools in December 2026, so `save_issue`, `save_comment`, and `save_project`
  became tools such as `CreateIssue`, `UpdateIssue`, `PostComment`, `EditComment`, and
  `UpdateProject`, and the hook stopped seeing Linear posts. It now reads the Create,
  Update, Post, Edit, and Submit tools too, directly or through Executor's `call`: their
  `description`, `body`, and `content`, whether a string, a `replace` operation, or the
  added lines of a `patch` operation. The older names still work. In Codex, the update
  changes the hook's matcher where it sits, so only `named-links-check` needs trusting
  again in `/hooks`, and `addystack doctor` names it until you do. The hooks after it keep
  their places and their trust: a hook alone in its group now takes a changed matcher in
  place, where it used to move to the end and shift every hook after it.
- **A local restack and a fresh Done clear merge-gate's base check, with no push**: the
  gate denied a merge whenever the base branch gained commits since the PR branched that
  touch its files, and said to restack and push. In a repo that dismisses stale approvals,
  that push cost the reviewer's approval, three times in four days on one project, though
  the worker had already restacked locally and recorded a fresh Done on the new base. The
  gate now counts only base commits after the base the PR's Done was recorded on, when
  that base descends from the PR's fork point, the fetched base branch, the Done's head,
  and the Done head of every stack layer merged above it contain it, and merging the PR
  onto it gives the tree the Done checked. Its denial says to restack locally, rerun
  checks and verify-work, and push only when the restack changed the diff, or GitHub
  reports a conflict or wants the branch up to date.
- **Agents follow a repo's issue-tracker doc**: scope-grill saves plans to the issue
  tracker, build loads the linked issue, and open-pr links it, yet nothing told agents
  where a repo writes down how its tracker works. So they skipped steps it asks for when
  work starts, such as assigning the issue and moving it to In Progress. The global
  instructions now say to read and follow the repo's issue-tracker doc, such as
  `docs/agents/issue-tracker.md`, before creating an issue, starting to plan or build
  one, or closing one. Repos without such a doc are unaffected.
- **merge-gate checks T3's merge tool too**: an agent in T3 Code could merge with
  `pull_request_merge`, which no hook read, so an unverified PR merged without a check. It
  now runs merge-gate's checks on the PR it names by number, and passes only when its
  `expectedHeadSha` is the full head SHA the checks read. One with no number or no `repository`,
  with `stack: true` (T3 reads the lower layers' heads after the gate passes), or naming
  `environmentId`, another machine, is denied: merge a stack layer by layer from the
  bottom, or with `gh stack merge`. Every merge, by `gh` or T3, now passes only when the
  repo it lands in, the one it names (`-R` in any form gh reads, such as `-Rowner/repo` or
  `--repo=owner/repo`, a PR's URL, or `repository`) or else gh's default there, is the
  origin of the checkout it runs from, whose policy and verdicts the gate reads; one after
  the command sets `GH_REPO` is denied, as is any merge whose checks take over 45 s, before
  Codex's timeout would let it through. The new hook row comes
  after every other hook, so Codex keeps trusting the ones before it, yours included; trust
  the new one in Codex's `/hooks`, which `addystack doctor` names until you do.
- **The merge gates can't be turned off by config, and doctor says when they can't run**:
  `hooks.disable` no longer removes `merge-gate`, `verdict-stamp`, or `ready-gate`, the
  hooks that stop an unverified merge or ready; `addystack doctor` notes a disable it
  ignored. `git-identity` keeps your choice. Doctor now fails when
  Claude Code's `~/.claude/settings.json` sets `disableAllHooks`, as it already did for
  kit hooks Codex won't run, and warns when `claude` or `codex` is on PATH while `hosts`
  turns it off, since an agent run there gets no gates. In Codex, which trusts a hook by
  its place, a gate that comes back goes after the other hooks, so every hook Codex
  trusts, yours included, keeps its place, and doctor notes that order instead of failing.
- **A repo names its own verify skill, and a key it sets that the kit doesn't take no
  longer throws out its file**: a repo's `.agents/addystack.jsonc` can set `verifySkill`,
  such as `"verify-app"`, which wins over the user's for that repo, so verify-work's UI
  evidence step drives every teammate's app with that skill and falls back to
  `capture-ui-artifacts` only when it's `null`. A top-level key the kit doesn't take
  there, such as one a later kit adds, is ignored and named in `warnings` from
  `addystack policy`; before, the whole file was dropped and the checkout got the strictest
  policy, its review App gone with it. A known key with a bad value still fails closed.
  Kits from before this release still reject `verifySkill`, so a team updates every
  machine before its repo file sets it.
- **A coordinator forwards a review wake as a babysit run**: on a PR watch wake, the
  coordinator sent the PR's owner its own steps, such as "push your fixes, then re-run
  verify-work", and the owner followed them instead of loading babysit. On #209 that
  pushed before verify-work, which then found a bug in the pushed head, so the fix
  needed a second push. The coordinator now sends the
  wake's text and one line, `Run the babysit skill on this wake.`, so babysit's own
  order, verifying before the push, decides the run.
- **Pick each agent role's model in your config**: `roles` names the T3 target for the
  coordinator's project thread, PR owners, writers, and architect's third sketcher, and
  `reviewers.codex` and `reviewers.claude` name each provider's reviewer, beside
  `fallback`. Skills read them through `addystack print-config`, so you can run project
  threads on GPT 6.3 Astra while owners, writers, and reviewers keep their own models.
  Without a setting, every role keeps today's model. CONFIG.md's Agent roles shows how.
- **A key picks the line the user sees, not the hidden turn block**: merge-gate and
  unwatch-gate took a key as a go only when the reply's turn block listed that option, in
  the right class, with the text its Next line showed, and when no raw HTML anywhere in the
  reply could hide the block. From Dec 2 to 9, 2026 they and the since removed push-gate
  refused the user's key 26 times; 12 of those keys meant a go the card's line showed, half
  over a block that was missing, broken, or listed no options. A key now
  picks the text of the one Next line the user sees offering it: outside code, folds, and
  quotes, and below no raw HTML other than a fold's tags or plain formatting tags. A
  second line for the key in any shape or container outside fenced code, as "- a. do not
  merge #12", gives no pick. A key may carry the start of its line, as "a merge #202"
  or "`a` → merge #205". card-check reads whether a key can pick a card's option from the
  same lines.
  **Breaking for code that imports `turn_block`**: `picked`, `shows`, `certain`,
  `key_line`, `as_shown`, `echoes`, `prompt_key`, `echo_pattern`, `ECHO`, `PICK`,
  `QUESTIONS`, `AROUND`, `UNSAFE`, `FOLD_LINE`, `BLOCK_NAMES`, `ATTRIBUTE`, `HTML_START`,
  `LEADS`, `TAG`, `SPACE`, `plain`, `tags`, `closed`, and `tag_end` are gone, `PLAIN` is a
  pattern string, and `scan` now says only whether every fence line can be placed; use
  `option_line(reply, key)`, `offers(reply)`, `HIDES`, and `KEYED`, card-check's key-line
  grammar, now shared. `user_turn.pick` and
  `letter_miss` give way to `user_turn.picked_text`, and `push_go` is gone with push-gate.
- **request-human-review and review-decisions removed**: their only users now ask the
  people a PR needs for input with a skill of their own, outside the kit. An installed
  copy stays until you remove it.
- **`addystack doctor` names kit skills stuck on another branch**: `skills update` fetches
  each skill at the ref it was added from, so skills added from a branch to test it, as
  `npx skills add <kit repo>#<branch>` does, stayed on that branch after every update,
  and nothing said so. Doctor's new `skill refs` line lists each skill from the kit's
  repo pinned to a branch or tag, the `addystack` skill included, with the `npx skills
  add` that puts it back on the default branch. It's a note, not a failure: a branch test
  may be deliberate, and doctor never changes a ref.
- **Updating the memory guard restarts it** (macOS): when an update changed the agent
  memory guard, `addystack install` stopped the old guard, then failed with "launchctl
  couldn't stop addystack.agent-memory-guard, or couldn't say" and started nothing, since
  launchd still lists an agent for a moment after `launchctl bootout` returns. Install
  now waits about 10 seconds at most for the old guard, or the coordinator status page, to exit,
  then starts the new one. A stop that still fails says whether the agent is loaded and
  that its plist stayed, and `addystack install` and `update` exit 1; run `addystack
  install` again.
- **The tick reports a worker that waits without progress**: a worker whose turn ended on
  a background task reads `waiting` in T3, which the tick never timed. It now reports one
  with no new thread item for half an hour, naming the task. A running worker keeps the
  hour. The coordinator's Stuck step sends such a worker what to stop and its next step.
  The tick also stops holding its news while the coordinator's finished turn waits on its
  workers.
- **The check queue runs on Linux**: `addystack install` now sets up the agent memory
  guard on Linux too, as a systemd user service
  (`~/.config/systemd/user/addystack.agent-memory-guard.service`, enabled and started with
  `systemctl --user`), while the `agent-memory-guard-notice` hook is selected, and stops,
  disables, and removes it once the hook is off. There it runs only the check queue, the
  same `checkQueue.maxChecks` and `checkQueue.maxCores` as on macOS, reading processes
  from `/proc`; the memory and CPU kill rules stay macOS's, since a cgroup bounds agents'
  memory on Linux. Its log is `~/.local/state/addystack/agent-memory-guard.log`, which the
  notice hook reads. `addystack doctor` fails while the unit is missing, stale, or not
  running. A sandbox gets no service.
- **A coordinator's next card says it's about another item**: after you answer a card,
  the reply opens on a short confirmation of it, `✅ **<item>**: <one sentence>`, then the
  next card, its headline that item's question alone and a strip naming only that item, as
  in `multi-currency export scope 🟡 · 1 of 3 need you · R13`. `project.py queue done`
  prints both. `queue show` and a card shown again with no answer in between are
  unchanged.
- **A placeholder git identity stops at `git commit` and at the push**: a `git-identity`
  hook, on with the `recommended` preset, refuses a `git commit` whose author or committer
  would carry an email no mail reaches, such as `v@x`, `t@example.com`, or the `.local`
  address git builds from the hostname when no email is set, and a push that sends a
  commit carrying one. A repository that pushes nowhere but this machine, such as a test's
  fixture or a scratch clone, isn't checked. It runs as git's own `pre-commit` and
  `pre-push` hooks, beside each repository's hooks, from
  `hook.addystack-git-identity-<event>` sections `addystack install` writes to your
  global git config and removes once the hook is off. It needs a git that runs hooks from
  config; on an older git, `addystack doctor` passes and says the hook is off until you
  upgrade git. The refusal names the identity, the config file or variable it comes from,
  and each commit. Where git builds your address from the hostname, set `user.email`.
  `--no-verify` skips it, and a merge, `git am`, rebase, or cherry-pick makes commits
  without `pre-commit`, so the push is what stops those. verify-work's parity and mutants
  evidence now build their base in a `git clone --shared`, which has its own config, so an
  identity a verifier sets there stays out of the reviewed repo, whose linked worktrees
  all share one config.
- **Verified drafts get marked ready at `gate`**: babysit's Done step runs
  `unwatch-gate.py --dry-run '<PR url>' --session none` on each draft of yours, and when
  its current diff has a Done verdict in a `gate` repo, marks it ready with `gh pr ready`
  (after review-loop, if it has no result from it) and keeps it watched until checks,
  instead of unwatching it and offering the ready. The unwatch gate denies dropping such
  a draft's watch. In a repo another person owns, it waits until the default branch
  requires an approving review; in the kit's own repo it then requests the owner's review
  too, and elsewhere offers you that request. A draft that isn't due is unwatched as
  before, and the report offers the ready only when the trust value (`draft` or
  `merge-on-go`) is why it isn't due, not when it lacks a Done, is a fork's, waits on its
  owner's repo, or the check failed.
- **Fallback reviewer** (T3 Code): `"reviewers": { "fallback": <target> }` names a
  `delegate_task` target, such as `{ "driverKind": "antigravity", "model":
  "gemini-4-neon", "options": { "thought_level": "high" } }`, that reviews in place of
  the other provider's reviewer when it fails to start, fails, or is cut off at a time
  cap. review-loop, review-code, and scope-grill run it with the same prompt and
  label the round **fallback: <model>** with the reason. It's `null` by default, and a
  round then goes on with one reviewer, as before.
- **Money movement is a one-way door in every repo**: request-human-review's
  `gates.py check` fails on a money-movement change that alters what its code does until
  it has a one-way-door decision, whatever the repo's PR template says. A template can no
  longer make another sensitive area a one-way door.
- **`/project-status` is now `/coordinator-status`**: the skill that shows a coordinator
  project's status page in its thread is named for the coordinator. `addystack update`
  installs it under the new name where the old one was installed.
- **post-in-the-matrix removed**: its Slack channel, `#plug-into-the-matrix`, is archived.
  An installed copy stays until you remove it. Its `review_thread.py`, which finds the T3
  thread that holds a PR's review, moved to `review-code/scripts/`: point a caller that
  starts or nudges reviews there.
- **`/cleanest` is a skill**: the optional `cleanest` skill asks "is this the cleanest,
  best and most idiomatic long-term solution?" when you type `/cleanest`, in any thread,
  and only then: Claude Code and Codex never run it on their own. It replaces the command
  `addystack install` linked into `~/.claude/commands/` while a `cleanest-ask` hook was
  on, and install removes that link. A fresh install has it; to add it to an earlier one,
  run `npx skills add <the addystack repo> -g -y -a claude-code codex --skill cleanest`, or link it from your
  checkout. While a `cleanest-ask` hook is on, install reports it when it's missing.
- **Check queue** (macOS, in the agent memory guard): at most `checkQueue.maxChecks` (4)
  heavy checks, such as tsc, eslint, oxlint, and vitest, run at once across every Claude
  and Codex agent, and a new one also waits while running checks use
  `checkQueue.maxCores` (10) cores or more. A waiting check is stopped at its start and
  resumed oldest first; one still waiting after 15 minutes is killed, and the agent is
  told why. A check idle for 30 seconds stops counting, so a watcher can't hold a slot.
  Test runs (vitest, jest) count but are never held, since a stop fails their timeouts.
  Agents also get a note before a Bash call while checks wait.
  `"checkQueue": { "enabled": false }` turns it off. The note and Codex's notice are new
  hook entries: in a git checkout you pull yourself, run `addystack install` to add them;
  `addystack update` does it for you.
- **Memory guard off removes its shell limit** (macOS): once the
  `agent-memory-guard-notice` hook is deselected, `addystack install` also removes the
  `ulimit -Su 3000` block it appended to `.zshenv`, and any exact copy of it, whoever
  added it. Any other or edited limit stays.

## v0.1.0

The first release.

- **Skills**, in three layers. Primitive: `scope-grill`, `architect`, `build`,
  `review-loop`, `verify-work`, `open-pr`, `address-review`, `review-teammate-pr`,
  `grounding`, `tidy`, `blast-radius`, `show-me-your-work`, `orchestrate`, `unslop`,
  `correct`, `reflect`, and `addystack`. Orchestrator: `autopilot`, `babysit`, and
  `coordinator`. Optional: `reply-shape`, `review-artifact`, `use-lakebed`, `ketchup`,
  `bro`, and `in-your-own-words`.
- **The `addystack` tool**, inside the `addystack` skill: `install`, `update`, `init`,
  `build`, `doctor`, `print-config`, and `policy`.
- **One config**, `~/.config/addystack/addystack.jsonc`, checked against
  `schema/v1.json`, over the kit's defaults.
- **Policy per checkout**: `planning`, `trust`, and `pushVia`, set by your defaults and
  `policy.repos` rules, and made stricter by a repo's own `.agents/addystack.jsonc`.
  `policy --explain` shows which rule set each field.
- **Notes**: `~/.config/addystack/notes/<skill>.md` adds steps to a core skill.
- **Hooks**, picked by tag and by your reply settings, merged into Claude Code's and
  Codex's settings beside your own.
- **The `/addystack` skill**: set up, change a setting, add a note, explain a stop,
  update, or send a kit change upstream.
- **`turn_block.py`** (`hooks/turn_block.py`) is a public module: code outside the kit
  can import it through `resolved.kit()`, and it changes only under semver.
