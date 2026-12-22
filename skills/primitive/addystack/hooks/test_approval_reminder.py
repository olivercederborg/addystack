"""Tests for approval-reminder.py, through real pushes from a scratch clone with the script
wired as git runs it from config. The clone's origin is `git@github.com:acme/app.git`,
which GIT_SSH_COMMAND serves from a bare repository here, so the script reads the URL it
reads in use, and a stub `gh` on PATH answers from a file and logs each call."""
import importlib.util, json, os, pathlib, shlex, subprocess, sys, tempfile, unittest

HOOKS = pathlib.Path(__file__).resolve().parent
SCRIPT = HOOKS / "approval-reminder.py"
# Whether this git runs hooks from config; see test_git_identity.py.
CONFIG_HOOKS = "hook.<friendly-name>.command" in subprocess.run(
    ["git", "help", "--config"], capture_output=True, text=True).stdout.split("\n")
spec = importlib.util.spec_from_file_location("approval_reminder", SCRIPT)
approval_reminder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(approval_reminder)

NO_RULE = {"branchProtectionRule": None, "rules": {"nodes": []}}
# Another open PR's branch, as a stacked PR's base is.
LAYER = {**NO_RULE, "associatedPullRequests": {"totalCount": 1}}
# As GitHub answers for a ruleset: rules of other types have null or empty parameters.
RULESET = {"branchProtectionRule": None, "rules": {"nodes": [
    {"parameters": None}, {"parameters": {}}, {"parameters": {"dismissStaleReviewsOnPush": True}}]}}
KEEPS = {"branchProtectionRule": {"dismissesStaleReviews": False},
         "rules": {"nodes": [{"parameters": {"dismissStaleReviewsOnPush": False}}]}}
CLASSIC = {"branchProtectionRule": {"dismissesStaleReviews": True}, "rules": {"nodes": []}}


def review(login, state="APPROVED", kind="User", at="2026-12-20T10:00:00Z"):
    return {"state": state, "submittedAt": at, "author": {"__typename": kind, "login": login}}


def pr(number, *reviews, base=RULESET, default=RULESET):
    return {"url": f"https://github.com/acme/app/pull/{number}",
            "baseRef": base and {"associatedPullRequests": {"totalCount": 0}, **base},
            "baseRepository": {"defaultBranchRef": default}, "latestOpinionatedReviews": {"nodes": list(reviews)}}


class Push(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = pathlib.Path(folder.name).resolve()
        self.repo, self.answer, self.log = self.dir / "repo", self.dir / "gh.json", self.dir / "gh.log"
        bin = self.dir / "bin"
        self.program(bin / "gh", f'printf "%s\\n" "$@" >> {self.log}; echo call >> {self.log}; cat {self.answer}')
        # Git calls it with the host and the command, `git-receive-pack 'acme/app.git'`.
        self.program(self.dir / "ssh", f'cd {self.dir}/remote && eval "$2"')
        # No GIT_* from the caller, and no session of the agent running this suite.
        keep = {key: value for key, value in os.environ.items()
                if not key.startswith("GIT_") and key not in approval_reminder.SESSIONS}
        self.env = {**keep, "PATH": f"{bin}{os.pathsep}{os.environ['PATH']}", "ADDYSTACK_STATE": str(self.dir / "state"),
                    "GIT_CONFIG_GLOBAL": str(self.dir / "gitconfig"), "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_SSH_COMMAND": str(self.dir / "ssh"), "GIT_SSH_VARIANT": "simple",
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@acme.com",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@acme.com"}
        self.git("init", "-q", "--bare", "-b", "main", str(self.dir / "remote/acme/app.git"), cwd=self.dir)
        self.git("init", "-q", "-b", "main", str(self.repo), cwd=self.dir)
        self.git("remote", "add", "origin", "git@github.com:acme/app.git")
        for branch in ("main", "one", "two"):
            self.git("checkout", "-q", "-B", branch)
            self.commit()
        self.git("push", "-q", "origin", "main", "one", "two")
        if CONFIG_HOOKS:
            self.git("config", "--global", "hook.reminder.event", "pre-push")
            self.git("config", "--global", "hook.reminder.command", f"{shlex.quote(str(SCRIPT))} pre-push")
        else:
            self.program(self.dir / "hooks/pre-push", f'exec {shlex.quote(str(SCRIPT))} pre-push "$@"')
            self.git("config", "--global", "core.hooksPath", str(self.dir / "hooks"))
        self.agent = {"CLAUDE_CODE_SESSION_ID": "s1"}

    def program(self, path, script):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"#!/bin/sh\n{script}\n")
        path.chmod(0o755)

    def git(self, *args, cwd=None):
        done = subprocess.run(["git", *args], cwd=cwd or self.repo, capture_output=True, text=True, env=self.env,
                              stdin=subprocess.DEVNULL)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def commit(self, *branches):
        """A new commit on each of branches, or on the current one."""
        for branch in branches or [None]:
            if branch:
                self.git("checkout", "-q", branch)
            with open(self.repo / "f", "a") as file:
                file.write("a step\n")
            self.git("add", "f")
            self.git("commit", "-q", "-m", "a step")

    def github(self, *refs):
        """GitHub's answer: for each ref the push moves, in order, its open PRs, or None for a
        ref it doesn't have."""
        self.answer.write_text(json.dumps({"data": {"repository": {
            f"r{at}": prs and {"associatedPullRequests": {"nodes": prs}} for at, prs in enumerate(refs)}}}))

    def push(self, *args, **env):
        return subprocess.run(["git", "push", "-q", *(args or ("origin", "one"))], cwd=self.repo, capture_output=True,
                              text=True, env={**self.env, **(env or self.agent)}, stdin=subprocess.DEVNULL)

    def calls(self):
        return self.log.read_text().split("\n").count("call") if self.log.exists() else 0

    def stopped(self, done):
        self.assertNotEqual(done.returncode, 0, done.stderr)
        self.assertIn("approval-reminder: stopped this push once", done.stderr)
        return done.stderr

    def passed(self, done):
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    def landed(self, branch="one"):
        return self.git("ls-remote", "origin", branch).split("\t")[0] == self.git("rev-parse", branch)

    def test_stops_the_push_once_names_the_pr_and_approver_then_lets_it_through(self):
        self.commit("one")
        self.github([pr(12, review("ana"))])
        said = self.stopped(self.push())
        self.assertIn("- https://github.com/acme/app/pull/12, approved by ana at 2026-12-20T10:00:00Z\n", said)
        self.assertIn("push again and it goes through", said)
        self.assertFalse(self.landed())
        self.passed(self.push())
        self.assertTrue(self.landed())

    def test_a_codex_session_is_reminded_too_and_each_session_on_its_own(self):
        self.commit("one")
        self.github([pr(12, review("ana"))])
        self.stopped(self.push(CODEX_THREAD_ID="c1"))
        self.stopped(self.push(CODEX_THREAD_ID="c2"))
        self.passed(self.push(CODEX_THREAD_ID="c1"))

    def test_a_persons_own_push_is_never_checked(self):
        self.commit("one")
        self.github([pr(12, review("ana"))])
        self.passed(self.push(HOME=str(self.dir)))
        self.assertEqual(self.calls(), 0)

    def test_a_new_approval_of_the_same_pr_gets_its_own_reminder(self):
        self.commit("one")
        self.github([pr(12, review("ana"))])
        self.stopped(self.push())
        self.passed(self.push())
        self.commit("one")
        self.passed(self.push())  # the approval the agent was told of
        self.commit("one")
        self.github([pr(12, review("ana", at="2026-12-21T10:00:00Z"))])
        self.assertIn("approved by ana at 2026-12-21T10:00:00Z\n", self.stopped(self.push()))
        self.github([pr(12, review("ana", at="2026-12-21T10:00:00Z"), review("bo"))])
        # Every approval the push dismisses, the one named before included.
        self.assertIn("approved by ana at 2026-12-21T10:00:00Z and bo at 2026-12-20T10:00:00Z\n", self.stopped(self.push()))
        self.passed(self.push())

    def test_a_push_that_changes_no_file_passes_and_uses_up_no_reminder(self):
        self.github([pr(12, review("ana"))])
        self.git("checkout", "-q", "one")
        self.git("commit", "-q", "--allow-empty", "-m", "rerun CI")
        self.passed(self.push())
        self.git("commit", "-q", "--allow-empty", "--amend", "-m", "reworded")
        self.passed(self.push("--force", "origin", "one"))
        self.git("commit", "-q", "--allow-empty", "--amend", "-m", "reworded again")
        for message in ("rerun CI", "and again"):
            self.git("commit", "-q", "--allow-empty", "-m", message)
        self.passed(self.push("--force", "origin", "one"))
        self.assertEqual(self.calls(), 0)
        self.commit("one")
        self.stopped(self.push())

    def test_a_change_after_an_empty_commit_is_checked(self):
        self.github([pr(12, review("ana"))])
        self.git("checkout", "-q", "one")
        self.git("commit", "-q", "--allow-empty", "-m", "rerun CI")
        self.commit()
        self.stopped(self.push())

    def test_a_base_that_landed_the_whole_pr_is_checked_when_merged_in(self):
        # The base's commit holds the same files on the same parent, as a reworded tip would.
        for branch in ("one", "base"):
            self.git("checkout", "-q", "-B", branch, "main")
            (self.repo / "whole").write_text("whole\n")
            self.git("add", "whole")
            self.git("commit", "-q", "-m", f"the whole change on {branch}")
        self.git("push", "-q", "--force", "origin", "one")
        self.git("checkout", "-q", "one")
        self.git("merge", "-q", "-m", "merge the base in", "base")
        self.github([pr(12, review("ana"))])
        self.stopped(self.push())

    def test_the_same_files_over_a_new_base_are_checked(self):
        # The base makes the PR's change too, so each push keeps every file and shrinks the diff.
        self.git("branch", "base", "one~1")
        for branch in ("one", "base"):
            self.git("checkout", "-q", branch)
            (self.repo / "same").write_text("same\n")
            self.git("add", "same")
            self.git("commit", "-q", "-m", f"the same change on {branch}")
        self.git("push", "-q", "origin", "one")
        self.github([pr(12, review("ana"))])
        merge = "merge", "-q", "-m", "merge the base in", "base"
        for session, steps in (("merged", [merge]),
                               ("merged after an empty commit", [("commit", "-q", "--allow-empty", "-m", "rerun CI"), merge]),
                               ("rebased", [("rebase", "-q", "base")])):
            with self.subTest(session):
                self.git("checkout", "-q", "-B", "one", "origin/one")
                for step in steps:
                    self.git(*step)
                self.git("diff", "--exit-code", "origin/one", "one")
                self.stopped(self.push("--force", "origin", "one", CLAUDE_CODE_SESSION_ID=session))

    def test_one_commit_rebased_over_part_of_itself_is_checked(self):
        self.git("checkout", "-q", "-B", "one", "main")
        for name in ("part", "own"):
            (self.repo / name).write_text(name)
        self.git("add", "part", "own")
        self.git("commit", "-q", "-m", "both")
        self.git("push", "-q", "--force", "origin", "one")
        self.git("checkout", "-q", "main")
        (self.repo / "part").write_text("part")
        self.git("add", "part")
        self.git("commit", "-q", "-m", "part of it, landed")
        self.git("checkout", "-q", "one")
        self.git("rebase", "-q", "main")
        self.git("diff", "--exit-code", "origin/one", "one")
        self.github([pr(12, review("ana"))])
        self.stopped(self.push("--force", "origin", "one"))

    def test_an_approval_taken_back_doesnt_bring_the_others_reminder_again(self):
        self.commit("one")
        self.github([pr(12, review("ana"), review("bo"))])
        self.stopped(self.push("--dry-run", "origin", "one"))
        for left in (("bo", "ana"), ("ana",)):
            with self.subTest(left=left):
                self.github([pr(12, *map(review, left))])
                self.passed(self.push("--dry-run", "origin", "one"))

    def test_a_push_over_a_commit_this_clone_lacks_is_checked(self):
        self.git("clone", "-q", str(self.dir / "remote/acme/app.git"), str(self.dir / "other"), cwd=self.dir)
        self.git("commit", "-q", "--allow-empty", "-m", "theirs", cwd=self.dir / "other")
        self.git("push", "-q", "origin", "HEAD:one", "--force", cwd=self.dir / "other")
        self.commit("one")
        self.github([pr(12, review("ana"))])
        self.stopped(self.push("--force", "origin", "one"))

    def test_an_answer_it_cant_read_uses_up_no_reminder(self):
        self.commit("one")
        for broken in ({"latestOpinionatedReviews": None}, {"baseRef": {**RULESET, "rules": None}}):
            with self.subTest(broken=broken):
                self.github([pr(12, review("ana")), {**pr(13), **broken}])
                self.passed(self.push("--dry-run", "origin", "one"))
        self.github([pr(12, review("ana")), pr(13)])
        self.stopped(self.push())

    def test_a_pr_with_more_approvals_than_the_record_keeps_stops_once(self):
        self.commit("one")
        self.github([pr(n, *(review(f"r{at}") for at in range(100))) for n in (12, 13, 14)])
        self.stopped(self.push())
        self.passed(self.push())

    def test_one_push_of_a_stack_gets_one_reminder_naming_every_pr(self):
        self.commit("one", "two")
        # A stacked PR's base branch has no rule; the default branch's rule dismisses its approval.
        self.github([pr(12, review("ana"), review("bo"))], [pr(13, review("ana"), base=LAYER)])
        said = self.stopped(self.push("--atomic", "origin", "one", "two"))
        ana, bo = "ana at 2026-12-20T10:00:00Z", "bo at 2026-12-20T10:00:00Z"
        self.assertIn(f"pull/12, approved by {ana} and {bo}\n- https://github.com/acme/app/pull/13, approved by {ana}\n", said)
        self.assertEqual(self.calls(), 1)
        self.passed(self.push("--atomic", "origin", "one", "two"))
        self.assertTrue(self.landed("one") and self.landed("two"))

    def test_a_pr_nobody_approved_isnt_named_beside_one_somebody_did(self):
        self.commit("one", "two")
        self.github([pr(12, review("ana"))], [pr(13, base=LAYER)])
        self.assertNotIn("pull/13", self.stopped(self.push("--atomic", "origin", "one", "two")))

    def test_what_counts_as_a_persons_approval_a_push_dismisses(self):
        self.commit("one")
        for name, prs, stops in (
                ("no PR", [], False),
                ("a ref GitHub doesn't have", None, False),
                ("no review", [pr(1)], False),
                ("an App's approval", [pr(2, review("review-app", kind="Bot"))], False),
                ("an App's and a person's", [pr(3, review("review-app", kind="Bot"), review("ana"))], True),
                ("a change request", [pr(4, review("ana", state="CHANGES_REQUESTED"))], False),
                ("an approval already dismissed", [pr(5, review("ana", state="DISMISSED"))], False),
                ("a deleted account's", [pr(6, {**review("x"), "author": None})], False),
                ("a repo that keeps approvals", [pr(7, review("ana"), base=KEEPS, default=KEEPS)], False),
                ("a repo with no rule", [pr(8, review("ana"), base=NO_RULE, default=NO_RULE)], False),
                ("classic branch protection", [pr(9, review("ana"), base=CLASSIC, default=NO_RULE)], True),
                ("a base branch that's gone", [pr(10, review("ana"), base=None)], False),
                ("a release branch that keeps approvals", [pr(11, review("ana"), base=KEEPS)], False),
                ("a base with no rule that isn't a PR's", [pr(12, review("ana"), base=NO_RULE)], False),
                ("a stack in a repo that keeps approvals", [pr(13, review("ana"), base=LAYER, default=KEEPS)], False),
                ("a stack in a repo that dismisses them", [pr(14, review("ana"), base=LAYER)], True)):
            with self.subTest(name):
                self.github(prs)
                done = self.push("--dry-run", "origin", "one")
                self.stopped(done) if stops else self.passed(done)

    def test_asks_github_for_only_the_branches_the_push_updates(self):
        self.github([])
        self.git("checkout", "-q", "-b", "new")
        self.commit()
        self.git("tag", "v1", "main")
        self.passed(self.push("origin", "new", "v1", "one", ":two"))  # new, new, up to date, a deletion
        self.git("tag", "-f", "v1")
        self.passed(self.push("--force", "origin", "v1"))  # a tag that moves
        self.assertEqual(self.calls(), 0)
        self.commit("one")
        self.passed(self.push("origin", "one:main", "--force"))
        self.assertIn("\nowner=acme\n-f\nname=app\n-f\nr0=refs/heads/main\n", self.log.read_text())

    def test_any_doubt_passes(self):
        def broken_record():
            (self.dir / "state").mkdir()
            (self.dir / "state/approval-reminder-denied.json").write_text("not json")
        for name, break_it in (("gh fails", lambda: self.program(self.dir / "bin/gh", "exit 1")),
                               ("an answer it can't read", lambda: self.answer.write_text("{}")),
                               ("a record it can't read", broken_record)):
            with self.subTest(name):
                self.commit("one")
                self.program(self.dir / "bin/gh", f"cat {self.answer}")
                self.github([pr(12, review("ana"))])
                break_it()
                self.passed(self.push())

    def test_a_repos_own_pre_push_hook_still_runs_and_still_refuses(self):
        if not CONFIG_HOOKS:
            self.skipTest("this git runs one pre-push hook")
        self.program(self.repo / ".git/hooks/pre-push", "echo theirs >&2; exit 1")
        self.commit("one")
        self.github([])
        done = self.push()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("theirs", done.stderr)


class Urls(unittest.TestCase):
    def test_reads_the_repo_from_each_form_of_a_github_url(self):
        for url in ("https://github.com/acme/app", "https://github.com/acme/app.git", "https://x:token@github.com/acme/app/",
                    "git@github.com:acme/app.git", "ssh://git@github.com/acme/app.git",
                    "ssh://git@ssh.github.com:443/acme/app.git", "github.com:acme/app", "git@github.com:/acme/app"):
            with self.subTest(url):
                self.assertEqual(approval_reminder.GITHUB.match(url).groups(), ("acme", "app"))

    def test_reads_no_repo_elsewhere(self):
        for url in ("https://gitlab.com/acme/app", "github.com/acme/app.git", "/Users/t/src/github.com/acme/app", "file:///src/github.com/acme/app",
                    "https://notgithub.com/acme/app", "git@github-work:acme/app.git", "https://github.com/acme"):
            with self.subTest(url):
                self.assertIsNone(approval_reminder.GITHUB.match(url))


if __name__ == "__main__":
    unittest.main()
