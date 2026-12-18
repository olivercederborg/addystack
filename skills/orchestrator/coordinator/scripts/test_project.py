"""project.py on a project.md shaped like a real coordinator's: blank lines between some
decisions, a Result section, notes under the Workers table, and a learning that runs
into the Listening heading. Each edit changes only its own lines.
Run: python3 -m unittest discover -s coordinator/scripts"""
import contextlib, html, io, json, os, pathlib, re, subprocess, sys, tempfile, unittest, unittest.mock
from datetime import date, datetime, timedelta

import project
from test_tick import FAKE_GH, FAKE_T3, thread

SCRIPT = pathlib.Path(__file__).resolve().parent / "project.py"
TODAY = date.today().isoformat()

PROJECT = """# ◆ audit

Coordinator: <t3-thread://v2/e/c> · Checkout: ~/skills · Mode: personal, planning autonomous

## Goal

Audit the suite.
Plan: ~/plan.md
Proof: five reports.
Follow-ups: none

## Result (interim, 2026-10-30)

Shipped: #149.

## Decisions

- 2026-10-29 · coordinator: pilot is teammate-reviews.

- 2026-10-30 · the user: "a" to "merge #202" → merged 31ddd00.

## Workers

| Worker | Thread | Branch or PR | State | Waits on | Last side effect |
|---|---|---|---|---|---|
| review (pilot) | <t3-thread://v2/e/r> · task t1 | — | done | — | report written |
| review-quality | <t3-thread://v2/e/q> · task t2 | — | running (slot 1) | — | launched |

Proofs:
- review: a ranked report.

## Learnings

- 2026-10-29 · review: comment substance is good.
Follow-ups from r3: delete the transition hooks.
## Listening

- Heartbeat: scheduled-task:hb
- Reminder: scheduled-task:ci (20:00, one-time)
- Watches: none
"""


class Fixture:
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.dir)])
        (self.dir / "project.md").write_text(PROJECT)

    def project(self, *args, code=0, stdin=None):
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.dir), *args], capture_output=True, text=True,
                                input=stdin)
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def text(self):
        return (self.dir / "project.md").read_text()


class Project(Fixture, unittest.TestCase):
    def test_a_decision_goes_after_the_last_one(self):
        self.project("decide", "R5 asked: may a verifier record without a checkout? → a · source: the user: \"a\"")
        self.assertEqual(self.text(), PROJECT.replace(
            "merged 31ddd00.\n", f"merged 31ddd00.\n- {TODAY} · R5 asked: may a verifier record without a checkout?"
                                 " → a · source: the user: \"a\"\n"))

    def test_a_learning_from_stdin_keeps_a_blank_line_before_listening(self):
        self.project("learn", "-", stdin="r5: `a | b` names verify-work/SKILL.md\nand wraps\n")
        self.assertEqual(self.text(), PROJECT.replace(
            "transition hooks.\n## Listening",
            f"transition hooks.\n- {TODAY} · r5: `a | b` names verify-work/SKILL.md\n  and wraps\n\n## Listening"))

    def test_a_worker_row_changes_only_the_named_columns(self):
        self.project("worker", "review-quality", "--state", "done: #12 MERGED", "--last", "merged a1b2c3d, 15:40")
        self.assertEqual(self.text(), PROJECT.replace(
            "| running (slot 1) | — | launched |", "| done: #12 MERGED | — | merged a1b2c3d, 15:40 |"))
        self.project("worker", "review", "--waits", "the user's go | merge")  # matches `review (pilot)`
        self.assertIn("| review (pilot) | <t3-thread://v2/e/r> · task t1 | — | done | the user's go \\| merge |", self.text())

    def test_a_new_row_without_a_state_is_refused_as_a_likely_typo(self):
        result = self.project("worker", "review-qualty", "--last", "pushed abc", code=1)
        self.assertEqual(result.stderr, "no Workers row matches 'review-qualty': a new row needs --state\n")
        self.assertEqual(self.text(), PROJECT)

    def test_an_edit_keeps_the_files_mode(self):
        (self.dir / "project.md").chmod(0o644)
        self.project("decide", "x")
        self.assertEqual((self.dir / "project.md").stat().st_mode & 0o777, 0o644)

    def test_a_new_worker_row_goes_under_the_table(self):
        self.project("worker", "r5", "--thread", "<t3-thread://v2/e/5> · task t5", "--state", "queued",
                     "--waits", "slot")
        self.assertIn("| launched |\n| r5 | <t3-thread://v2/e/5> · task t5 | — | queued | slot | — |\n\nProofs:",
                      self.text())

    def test_a_state_outside_the_vocabulary_is_refused(self):
        for state in ["blocked", "in progress", "doneish", "replaced by"]:
            with self.subTest(state=state):
                result = self.project("worker", "review", "--state", state, code=1)
                self.assertIn("doesn't start with one of: queued, overdue", result.stderr)
        self.assertEqual(self.text(), PROJECT)
        for state in ["replaced by r5", "waiting (no slot), retry 1", "absorbed into r4"]:
            self.project("worker", "review", "--state", state)

    def test_a_row_short_of_a_cell_is_refused(self):
        short = PROJECT.replace("| running (slot 1) | — | launched |", "| running (slot 1) | launched |")
        (self.dir / "project.md").write_text(short)
        result = self.project("worker", "review-quality", "--last", "pushed abc", code=1)
        self.assertEqual(result.stderr, "the 'review-quality' row has 5 cells and the header 6: fix it by hand\n")
        self.assertEqual(self.text(), short)

    def test_an_issue_on_a_table_without_the_column_adds_it_and_keeps_every_other_cell(self):
        self.project("worker", "review-quality", "--issue", "[DEV-1](https://linear.app/a/issue/DEV-1)")
        added = PROJECT.replace("| Last side effect |\n|---|---|---|---|---|---|\n",
                                "| Last side effect | Issue |\n|---|---|---|---|---|---|---|\n") \
            .replace("| report written |\n", "| report written |  |\n") \
            .replace("| launched |\n", "| launched | [DEV-1](https://linear.app/a/issue/DEV-1) |\n")
        self.assertEqual(self.text(), added)
        self.project("worker", "review", "--issue", "DEV-2, DEV-3")  # the column exists now
        self.assertEqual(self.text(), added.replace("| report written |  |", "| report written | DEV-2, DEV-3 |"))
        self.project("worker", "r5", "--state", "queued")
        self.assertIn("| r5 | — | — | queued | — | — | — |\n", self.text())

    def test_listen_replaces_its_line_or_adds_one(self):
        self.project("listen", "Watches", "#1 (owner a)\n#2 (owner b)", code=1)
        self.project("listen", "Heartbeat", "none")
        self.project("listen", "Startup", "scheduled-task:st")
        self.assertEqual(self.text(), PROJECT.replace("- Heartbeat: scheduled-task:hb", "- Heartbeat: none")
                         .replace("- Watches: none\n", "- Watches: none\n- Startup: scheduled-task:st\n"))

    def test_init_writes_a_skeleton_the_edits_work_on(self):
        init = ["init", "--project", "p", "--coordinator", "<t3-thread://v2/e/c>", "--checkout", "~/p",
                "--mode", "personal, planning autonomous", "--goal", "Ship it.", "--proof", "a merged PR"]
        self.project(*init, code=1)  # it never overwrites
        self.assertEqual(self.text(), PROJECT)
        (self.dir / "project.md").unlink()
        self.project(*init)
        self.project("decide", "first")
        self.project("learn", "first")
        self.project("worker", "a", "--state", "running")
        text = self.text()
        self.assertTrue(text.startswith("# ◆ p\n\nCoordinator: <t3-thread://v2/e/c> · Checkout: ~/p · Mode: personal,"))
        self.assertIn(f"## Decisions\n\n- {TODAY} · first\n\n## Workers", text)
        self.assertIn("|---|---|---|---|---|---|\n| a | — | — | running | — | — |\n\n## Learnings", text)
        self.assertIn(f"## Learnings\n\n- {TODAY} · first\n\n## Listening\n\n- Heartbeat: none\n", text)
        self.assertIn("Follow-ups: none\n\n## Queue\n\nNext id: 1\n\n| # | Kind | Name | From | Since |\n"
                      "|---|---|---|---|---|\n\n## Decisions", text)
        self.assertEqual(self.project("queue", "show").stdout, "Nothing waits on the user.\n")


class Beta(Fixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        state = unittest.mock.patch.dict(os.environ, {"ADDYSTACK_STATE": str(self.dir)})
        state.start()
        self.addCleanup(state.stop)
        self.settings = self.dir / "resolved.json"
        self.settings.write_text('{"coordinator":{"beta":true}}')

    def test_feedback_invalidates_just_the_named_work_and_preserves_a_hold(self):
        self.project("worker", "copy", "--state", "waiting", "--waits", "design | finance")
        self.project("worker", "access", "--state", "waiting", "--issue", "internal")
        before = self.project("brief", "Cancel immediately", "review", "review-quality", "copy", "access").stdout.strip()
        self.project("outcome", "copy", before, "held", "until legal clears; A | B")
        self.project("outcome", "access", before, "delivered", "try /access")
        self.project("outcome", "review", before, "delivered", "old proof")
        unchanged = self.text()
        self.project("brief", "New promise", "review", "missing", code=1)
        self.assertEqual(self.text(), unchanged)

        after = self.project("brief", "At renewal | allow undo", "review", "review-quality", "copy", "review").stdout.strip()
        self.assertNotEqual(before, after)
        current = self.text()
        self.assertEqual(current.count("At renewal | allow undo"), 1)
        self.assertIn(f"{after} pending", current)
        self.assertIn(f"{before} delivered try /access", current)
        self.assertIn(f"{after} held", current)
        self.assertEqual(current.count("until legal clears"), 1)
        self.assertEqual(current.count(f"superseded {before} delivered old proof"), 1)
        self.project("brief", "Wrong worker", "review", "--resume", "copy", code=1)
        self.project("brief", "No hold", "review", "--resume", "review", code=1)
        for wait in ("—", "Hold «until anything»"):
            failure = self.project("worker", "copy", "--waits", wait, code=1)
            self.assertIn("brief --resume", failure.stderr)
        for slug, decision in [("review", before), ("review-quality", after[:-1]), ("copy", after)]:
            self.project("outcome", slug, decision, "delivered", "late", code=1)
        self.assertEqual(self.text(), current)
        self.project("outcome", "review-quality", after, "technical", "probe the expiry boundary")
        self.project("outcome", "review-quality", after, "delivered", "check A | B")
        resumed = self.project("brief", "Legal cleared", "copy", "--resume", "copy").stdout.strip()
        self.project("outcome", "copy", resumed, "delivered", "preview the copy")
        self.assertIn(f"superseded {after} held until legal clears; A | B", self.text())
        self.assertIn(f"superseded {after} technical probe the expiry boundary", self.text())
        self.assertIn(r"| design \| finance |", self.text())
        self.project("outcome", "review", after, "integrated", "heads abc + def, renewal and undo pass")

    def test_in_thread_status_separates_recorded_outcomes_from_the_actual_queue(self):
        def status():
            return json.loads(self.project("status", "--json", "--no-live").stdout)

        self.project("worker", "review-quality", "--state", "waiting", "--waits", "not approved, hold?")
        self.assertIsNone(status()["queue"])
        self.assertEqual(status()["overview"], {"unclassified": 1})
        self.project("queue", "import", stdin='<!-- turn {"state":"done","needs":[]} -->')
        decision = self.project("brief", "Try undo", "review", "review-quality").stdout.strip()
        self.project("outcome", "review-quality", decision, "held", "until policy changes")
        self.assertEqual(status()["queue"], [])
        self.project("queue", "add", "stuck", "Check still fails after the allowed retries")
        data = status()
        self.assertEqual(data["overview"], {"pending": 1, "held": 1})
        self.assertEqual(data["queue"][0]["kind"], "stuck")
        self.assertEqual(data["groups"][0]["units"][0]["outcome"], f"held ({decision})")
        page = self.project("status", "--html", "--no-live").stdout
        self.assertIn('"overview":', page)
        self.assertIn("until policy changes", page)
        self.assertIn('"headline":"Check still fails after the allowed retries"', page)
        saved = self.text()
        (self.dir / "project.md").write_text(saved.replace("| 1 | stuck |", "| bad | stuck |"))
        self.assertIsNone(status()["queue"])
        self.assertTrue(status()["queue_unread"])
        (self.dir / "project.md").write_text(saved)
        self.settings.unlink()
        self.assertNotIn("overview", status())
        plain = self.project("status", "--html", "--no-live").stdout
        self.assertNotIn("worker.outcome", plain)
        self.assertNotIn("data.overview", plain)
        self.project("worker", "review", "--issue", "app-1")
        self.assertIn("until policy changes", status()["groups"][0]["units"][0]["waits_on"])
        self.assertEqual(status()["queue"], data["queue"])

    def test_hold_survives_rollback_with_no_prior_wait_and_resume_removes_it(self):
        def wait():
            data = json.loads(self.project("status", "--json", "--no-live").stdout)
            return data["groups"][0]["units"][0]["waits_on"]

        decision = self.project("brief", "Copy edit", "review-quality").stdout.strip()
        self.project("outcome", "review-quality", decision, "held", "until »", code=1)
        self.project("outcome", "review-quality", decision, "held", "until legal clears")
        self.settings.write_text("{}")
        self.assertIn("until legal clears", wait())
        self.settings.write_text('{"coordinator":{"beta":true}}')
        self.project("brief", "Legal cleared", "review-quality", "--resume", "review-quality")
        self.assertIsNone(wait())

    def test_rebrief_after_a_legacy_wait_edit_keeps_the_hold_until_explicit_release(self):
        slug = "review-quality"
        decision = self.project("brief", "Original", slug).stdout.strip()
        self.project("outcome", slug, decision, "held", "until Finance clears")
        self.settings.write_text("{}")
        self.project("worker", slug, "--waits", "design | copy")
        off = json.loads(self.project("status", "--json", "--no-live").stdout)
        unit = off["groups"][0]["units"][0]
        self.assertNotIn("overview", off)
        self.assertNotIn("outcome", unit)
        self.assertIn("until Finance clears", unit["waits_on"])
        self.assertIn("design", unit["waits_on"])
        self.assertIn("until Finance clears", self.project("status", "--html", "--no-live").stdout)
        self.settings.write_text('{"coordinator":{"beta":true}}')
        data = json.loads(self.project("status", "--json", "--no-live").stdout)
        self.assertIn("until Finance clears", data["groups"][0]["units"][0]["outcome"])
        self.assertEqual(self.text().count("until Finance clears"), 1)
        revised = self.project("brief", "Narrow scope", slug, "review").stdout.strip()
        self.project("outcome", slug, revised, "delivered", "no release", code=1)
        self.assertIn("until Finance clears", self.text())
        self.project("brief", "Finance cleared", slug, "--resume", slug)
        self.assertIn(r"| design \| copy |", self.text())

    def test_restoring_a_missing_hold_preserves_the_release_guard(self):
        slug = "review-quality"
        decision = self.project("brief", "Copy edit", slug).stdout.strip()
        self.project("outcome", slug, decision, "held", "until legal clears")
        self.settings.write_text("{}")
        self.project("worker", slug, "--waits", "—")
        off = json.loads(self.project("status", "--json", "--no-live").stdout)
        self.assertIn("until legal clears", off["groups"][0]["units"][0]["waits_on"])
        self.settings.write_text('{"coordinator":{"beta":true}}')
        self.project("phase", "copy", "--result", "Checked", *NEXT)
        self.project("worker", slug, "--waits", "Hold «until anyone agrees»", code=1)
        self.project("worker", slug, "--waits", "Hold «until legal clears»")
        self.assertEqual(self.text().count("until legal clears"), 1)
        self.project("worker", slug, "--waits", "Hold «until legal clears» and design", code=1)
        self.project("worker", slug, "--waits", "Hold «until legal clears»; design")
        self.project("brief", "Legal cleared", slug, "--resume", slug)
        self.assertIn("| design |", self.text())

    def test_an_older_writer_cannot_turn_a_missing_condition_into_a_release(self):
        slug = "review-quality"
        decision = self.project("brief", "Copy edit", slug).stdout.strip()
        self.project("outcome", slug, decision, "held", "until legal clears")
        (self.dir / "project.md").write_text(self.text().replace("Hold «until legal clears»", "design"))
        for enabled, field in (("false", "waits_on"), ("true", "outcome")):
            self.settings.write_text('{"coordinator":{"beta":' + enabled + '}}')
            data = json.loads(self.project("status", "--json", "--no-live").stdout)
            self.assertIn("wait changed, check the original restriction", data["groups"][0]["units"][0][field])
        self.project("worker", slug, "--waits", "Hold «anyone can clear»", code=1)
        self.project("brief", "Legal cleared", slug, "--resume", slug)
        self.assertIn(f"superseded {decision} held · wait changed", self.text())
        self.assertIn("| design |", self.text())

    def test_status_surfaces_unknown_and_corrupt_rows_and_refuses_to_guess(self):
        self.project("worker", "review", "--state", "stuck")
        decision = self.project("brief", "Undo", "review-quality").stdout.strip()
        bad = self.text().replace(f"{decision} pending", f"{decision} delivered")
        (self.dir / "project.md").write_text(bad)
        data = json.loads(self.project("status", "--json", "--no-live").stdout)
        self.assertEqual(data["overview"], {"unclassified": 1, "unread": 1})
        self.assertIn("unreadable Outcome", data["groups"][1]["units"][0]["outcome"])
        self.project("brief", "New scope", "review-quality", code=1)
        self.assertEqual(self.text(), bad)

    def test_only_the_built_boolean_enables_writes(self):
        initial = self.text()
        for config in ("{}", "{", '{"coordinator":null}', '{"coordinator":{"beta":1}}', '{"coordinator":{"beta":false}}'):
            self.settings.write_text(config)
            self.project("brief", "ask", "review", code=1)
            self.assertEqual(self.text(), initial)


class OpenWork(unittest.TestCase):
    """`worker` writes that hid an open PR from the tick, replayed from a coordinator's
    Dec 1, 2026 commands with names changed: a draft marked done while it waited on a
    review no one was asked for, and a ready PR marked done while it waited on approval."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.root)])
        (self.root / "bin").mkdir()
        (self.root / "bin" / "gh").write_text(FAKE_GH)
        (self.root / "bin" / "gh").chmod(0o755)
        checkout = self.root / "app"
        subprocess.run(["git", "init", "-q", str(checkout)], check=True)
        subprocess.run(["git", "-C", str(checkout), "remote", "add", "origin", "git@github.com:acme/app.git"], check=True)
        (self.root / "project.md").write_text(PROJECT.replace("Checkout: ~/skills", f"Checkout: {checkout}").replace(
            "| review-quality | <t3-thread://v2/e/q> · task t2 | — | running (slot 1) | — | launched |",
            "| fix-picks | <t3-thread://v2/e/f> | acme/kit, local branch | running | none | launched |\n"
            "| narrow-paths | <t3-thread://v2/e/n> | #64 narrow-paths | running | none | launched |"))
        self.prs = {"acme/kit#183": {"state": "OPEN", "isDraft": True}, "acme/app#64": {"state": "OPEN", "isDraft": False}}

    def worker(self, *args, code=0):
        (self.root / "prs.json").write_text(json.dumps(self.prs))
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.root), "worker", *args], capture_output=True,
                                text=True, env={**os.environ, "FAKE": str(self.root),
                                                "PATH": f"{self.root / 'bin'}:{os.environ['PATH']}"})
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stderr

    def test_hold_cannot_bypass_the_draft_review_check(self):
        self.worker("fix-picks", "--pr", "acme/kit#183")
        (self.root / "resolved.json").write_text('{"coordinator":{"beta":true}}')
        env = {**os.environ, "ADDYSTACK_STATE": str(self.root), "FAKE": str(self.root),
               "PATH": f"{self.root / 'bin'}:{os.environ['PATH']}"}
        cmd = [sys.executable, str(SCRIPT), str(self.root)]
        decision = subprocess.check_output([*cmd, "brief", "Review", "fix-picks"], env=env, text=True).strip()
        before = (self.root / "project.md").read_bytes()
        result = subprocess.run([*cmd, "outcome", "fix-picks", decision, "held", "the maintainer's review"],
                                capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("no reviewer requested", result.stderr)
        self.assertEqual((self.root / "project.md").read_bytes(), before)

    def test_refuses_done_on_a_row_whose_pr_is_open(self):
        before = (self.root / "project.md").read_text()
        said = self.worker("fix-picks", "--pr", "acme/kit#183 card-check-unpickable-keys", "--state", "done",
                           "--waits", "the maintainer's review of draft #183", code=1)
        self.assertIn("acme/kit#183 is still open, so 'fix-picks' isn't done: the tick reads a PR only on an open row", said)
        said = self.worker("narrow-paths", "--state", "done", "--waits", "a code-owner approval on #64", code=1)
        self.assertIn("acme/app#64 is still open, so 'narrow-paths' isn't done", said)
        self.assertEqual((self.root / "project.md").read_text(), before)
        self.worker("narrow-paths", "--state", "waiting", "--waits", "a code-owner approval on #64")  # a ready PR
        self.prs["acme/app#64"]["state"] = "MERGED"
        self.worker("narrow-paths", "--state", "done", "--waits", "none")
        # Dec 3, 2026: a review row lists the teammate's PR it reviewed, which stays open after the review.
        self.prs["acme/kit#183"]["author"] = {"login": "teammate"}
        self.worker("fix-picks", "--pr", "acme/kit#183", "--state", "done", "--waits", "none")
        self.worker("fix-picks", "--state", "waiting", "--waits", "the maintainer's review of draft #183")

    def test_refuses_a_review_wait_on_a_draft(self):
        said = self.worker("fix-picks", "--pr", "acme/kit#183", "--state", "waiting",
                           "--waits", "the maintainer's review of draft #183", code=1)
        self.assertIn("acme/kit#183 is a draft with no reviewer requested", said)
        self.worker("fix-picks", "--pr", "acme/kit#183", "--state", "waiting",
                    "--waits", "review-loop, then the user's okay to mark it ready")
        self.prs["acme/kit#183"]["isDraft"] = False
        self.worker("fix-picks", "--waits", "the maintainer's review, requested 17:47 CET")

    def test_judges_the_row_it_writes_by_any_name_and_after_any_column(self):
        self.prs["acme/app#12"] = {"state": "OPEN", "isDraft": True}
        said = self.worker("review (pilot)", "--pr", "#12", code=1)  # done already, now with an open PR
        self.assertIn("acme/app#12 is still open, so 'review (pilot)' isn't done", said)
        self.worker("review", "--state", "waiting", "--waits", "the maintainer's review")  # no PR on the row yet
        said = self.worker("review", "--pr", "#12", code=1)
        self.assertIn("acme/app#12 is a draft", said)

    def test_a_review_wait_holds_only_for_the_pr_it_names(self):
        self.prs["acme/app#13"] = {"state": "OPEN", "isDraft": True}
        self.worker("narrow-paths", "--pr", "#64 · #13", "--state", "waiting",
                    "--waits", "#64 ← code-owner review; #13 ← sandbox tests")
        said = self.worker("narrow-paths", "--waits", "#13 ← the maintainer's review", code=1)
        self.assertIn("acme/app#13 is a draft", said)

    def test_a_wait_that_names_no_review_of_the_draft_passes(self):
        for waits in ("review-loop's reviewer", "the user's approval to mark it ready", "preview deployment",
                      "Codex review round 2, then verify-work's verdict", "the user's approval to mark acme/kit#183 ready",
                      "waiting for review-loop review round 2"):
            with self.subTest(waits):
                self.worker("fix-picks", "--pr", "acme/kit#183", "--state", "waiting", "--waits", waits)

    def test_a_review_wait_in_any_form_is_refused_on_a_draft(self):
        for waits in ("ready for the maintainer's review", "waiting to be reviewed by the maintainer",
                      "web acme/kit#183 ← the maintainer's review",  # an arrow with no PR before it is free text
                      "the maintainer review of draft #183", "a reviewer", "a human reviewer", "an approving review",
                      "the maintainer re-review", "the maintainer’s review", "Frankie re-review at 6cc256b"):
            with self.subTest(waits):
                said = self.worker("fix-picks", "--pr", "acme/kit#183", "--state", "waiting", "--waits", waits, code=1)
                self.assertIn("acme/kit#183 is a draft", said)

    def test_a_blocker_pr_is_no_review_whatever_its_repo_is_called(self):
        self.prs["acme/app#12"] = {"state": "OPEN", "isDraft": True}
        self.worker("narrow-paths", "--pr", "#12", "--state", "waiting", "--waits", "#12 ← acme/code-review#5")

    def test_a_review_wait_passes_on_a_draft_whose_reviewer_was_requested(self):
        # Dec 2, 2026: the user asked for a teammate's review on three drafts, and their rows wait on it.
        self.prs["acme/kit#183"]["reviewRequests"] = [{"login": "teammate"}]
        self.worker("fix-picks", "--pr", "acme/kit#183", "--state", "waiting",
                    "--waits", "the maintainer's re-review (re-requested 2026-12-01)")

    def test_only_a_review_someone_else_gives_counts_as_a_review_wait(self):
        # Real waits written on drafts with no reviewer requested, none of them a review of the PR.
        for waits in ("after review-loop + ready + request: the coordinator sends the approved reply in the thread",
                      "the user: plan approval (queue 5) since 2026-12-01", "the user: approve 3 replies",
                      "the user: push #6504 dismissing both approvals (queue 12)",
                      "build slot; after review-list (DEV-4227) since both edit the inbox",
                      "restack onto develop: a modify/delete conflict on bot-review-label.yml",
                      "the user's approval of the close drafts", "user call: approve plan + 14 additions",
                      "user call: push 2 tests (dismisses the maintainer's approval) or merge a520f47"):
            with self.subTest(waits):
                self.worker("fix-picks", "--pr", "acme/kit#183", "--state", "waiting", "--waits", waits)

    def test_passes_what_it_cant_read_and_writes_that_set_neither(self):
        self.worker("fix-picks", "--pr", "acme/kit#999", "--state", "done")  # gh can't read it
        self.worker("narrow-paths", "--last", "pushed 1a761bd")  # an earlier done row stands until state or waits change
        self.worker("narrow-paths", "--state", "running", "--waits", "Codex review round 2")


class Queue(Fixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.project("queue", "import", stdin='<!-- turn {"state":"done"} -->')  # PROJECT predates the queue

    def test_a_project_from_before_the_queue_starts_it_by_import(self):
        (self.dir / "project.md").write_text(PROJECT)
        self.assertIn("no Queue yet: start it with `queue import`",
                      self.project("queue", "add", "decide", "keep the v1 export", code=1).stderr)
        reply = ('⏳ **R153 runs.**\n\n<!-- turn {"state":"running","elapsed":"1 min","needs":[{"id":63,"kind":"do",'
                 '"name":"pull the dotfiles"}],"standing":[{"id":64,"kind":"decide","name":"request a reviewer on ready"},'
                 '{"id":5,"kind":"decide","name":"merge #39"}]} -->')
        out = self.project("queue", "import", stdin=reply).stdout
        self.assertTrue(out.startswith("imported 1: decide · merge #39\nimported 2: do · pull the dotfiles\n"
                                       "imported 3: decide · request a reviewer on ready\n1 of 3 need you · merge #39 · "), out)
        self.assertIn("the Queue exists", self.project("queue", "import", stdin=reply, code=1).stderr)
        (self.dir / "project.md").write_text(PROJECT)
        duplicate = '{"state":"done","standing":[{"id":5,"kind":"do","name":"pull it"},{"id":5,"kind":"do","name":"push it"}]}'
        for refused in ["no block", duplicate]:
            self.assertIn("takes a turn block", self.project("queue", "import", stdin=refused, code=1).stderr)
        self.assertEqual(self.text(), PROJECT)
        (self.dir / "project.md").write_text(PROJECT)
        wrapped = ('{"state":"done","standing":[{"id":4,"kind":"decide","name":"approve \\nthe release"},'
                   '{"id":5,"kind":"decide","name":"keep token `a  b`"}]}')
        out = self.project("queue", "import", stdin=wrapped).stdout
        self.assertIn("imported 1: decide · approve the release\nimported 2: decide · keep token `a  b`\n", out)
        (self.dir / "project.md").write_text(PROJECT)
        quoted = 'A block looks like `<!-- turn {"state":"done"} -->`.\n\n' + reply
        self.assertIn("imported 3: decide · request a reviewer on ready", self.project("queue", "import", stdin=quoted).stdout)
        # Who asked and a stuck run, which the turn block can't say, come from the coordinator.
        (self.dir / "project.md").write_text(PROJECT)
        out = self.project("queue", "import", "--from", "64=R153 <t3-thread://v2/e/t>", "--stuck", "5", stdin=reply).stdout
        self.assertIn("imported 1: stuck · merge #39", out)
        self.assertIn("1 of 3 need you · merge #39 · coordinator", out)
        self.assertIn("  3 decide · request a reviewer on ready · R153 <t3-thread://v2/e/t> · since", out)
        for wrong, error in [(["--stuck", "9"], "the turn block has no item 9"), (["--from", "64"], "--from takes ID=WHO")]:
            (self.dir / "project.md").write_text(PROJECT)
            self.assertIn(error, self.project("queue", "import", *wrong, stdin=reply, code=1).stderr)
            self.assertEqual(self.text(), PROJECT)

    def test_add_done_and_show_keep_the_queue_and_its_answers(self):
        added = self.project("queue", "add", "do", "pull the laptop's dotfiles").stdout
        self.assertTrue(added.startswith("queued 1: do · pull the laptop's dotfiles\n1 of 1 needs you · pull the laptop's dotfiles · coordinator\n"))
        self.project("queue", "add", "decide", "keep the v1 export", "--from", "export-v2 <t3-thread://v2/e/8f>")
        self.assertEqual(self.project("queue", "show").stdout.split("\n")[:2], [
            "1 of 2 need you · keep the v1 export · export-v2 <t3-thread://v2/e/8f>",
            'needs: [{"id":2,"kind":"decide","name":"keep the v1 export"}]'])
        self.assertIn("## Queue\n\nNext id: 3\n\n| # | Kind | Name | From | Since |\n|---|---|---|---|---|\n"
                      "| 1 | do | pull the laptop's dotfiles | coordinator |", self.text())
        self.assertTrue(self.text().index("## Queue") < self.text().index("## Decisions"))
        done = self.project("queue", "done", "2", "--answer", "-", stdin='keep it one release · the user: "a"\n').stdout
        # The next card is on another subject, so a line confirming the answered item comes first.
        self.assertTrue(done.startswith("done 2: decide · keep the v1 export\n✅ **keep the v1 export**: \npull the "
                                        "laptop's dotfiles 🟡 · 1 of 1 needs you · coordinator\n"))
        self.assertTrue(self.project("queue", "show").stdout.startswith("1 of 1 needs you · pull the laptop's dotfiles"),
                        "show, with nothing just answered, keeps the plain strip")
        self.assertIn(f"merged 31ddd00.\n- {TODAY} · export-v2 <t3-thread://v2/e/8f> asked: keep the v1 export (queue 2, "
                      "decide) → keep it one release · the user: \"a\"\n", self.text())
        self.project("queue", "done", "1", "--answer", "pulled · the user: \"done.\nBoth machines.\"")
        self.assertIn(f"- {TODAY} · coordinator asked: pull the laptop's dotfiles (queue 1, do) → pulled · the user: "
                      "\"done.\n  Both machines.\"\n", self.text())

    def test_add_with_a_batch_puts_the_batch_on_one_card(self):
        self.project("queue", "add", "decide", "keep the v1 export")
        for name in ("post the reply to Ana on #41", "re-request Ana on #42"):
            self.project("queue", "add", "review", name, "--from", "rv", "--batch", "post")
        self.assertIn("| # | Kind | Name | From | Since | Batch |", self.text())
        self.assertIn("| 1 | decide | keep the v1 export | coordinator |", self.text())
        out = self.project("queue", "done", "1", "--answer", "keep · the user: \"a\"").stdout
        self.assertIn("✅ **keep the v1 export**: \n2 of 2 need you, on one card 🟡 · post · 2 post the reply to Ana on #41; "
                      "3 re-request Ana on #42\n"
                      'needs: [{"id":2,"kind":"review","name":"post the reply to Ana on #41"},'
                      '{"id":3,"kind":"review","name":"re-request Ana on #42"}]', out)
        self.assertIn("--batch takes one word", self.project("queue", "add", "review", "post it", "--batch", "post it",
                                                             code=1).stderr)
        self.project("queue", "add", "review", "approve #43", "--from", "rv")
        self.assertIn("batched 4: post · approve #43", self.project("queue", "batch", "post", "4").stdout)

    def test_an_answer_with_any_line_ending_stays_inside_its_decision(self):
        self.project("queue", "add", "decide", "keep the v1 export")
        self.project("queue", "done", "1", "--answer", "yes\r## Workers\r\nno table")
        self.assertIn(f"- {TODAY} · coordinator asked: keep the v1 export (queue 1, decide) → yes\n  ## Workers\n  no table",
                      self.text())
        self.assertEqual(self.text().count("\n## Workers"), 1)
        self.project("worker", "review", "--last", "pushed abc")

    def test_a_refused_queue_edit_leaves_the_file_untouched(self):
        self.project("queue", "add", "decide", "keep the v1 export")
        before = self.text()
        for args, error in [(["add", "decide", "ok"], "a word of 3+ letters"),
                            (["done", "7", "--answer", "a"], "no open Queue item 7"),
                            (["done", "1", "--answer", "  "], "--answer takes the answer")]:
            with self.subTest(args=args):
                self.assertIn(error, self.project("queue", *args, code=1).stderr)
                self.assertEqual(self.text(), before)
        self.project("queue", "add", "blocked", "keep it", code=2)

    def test_a_phase_keeps_the_open_queue(self):
        self.project("queue", "add", "decide", "keep the v1 export")
        queue = self.text()[self.text().index("## Queue"):self.text().index("## Decisions")]
        self.project("phase", "audit", "--result", "five reports", *NEXT)
        self.assertIn(queue, self.text())


class PriorityLine(unittest.TestCase):
    """The user's priority, said in one project, orders every project's queue on the machine."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.root)])
        self.heard, self.other = self.root / "audit", self.root / "export"
        for folder in (self.heard, self.other):
            folder.mkdir()
            (folder / "project.md").write_text(PROJECT.replace("| running (slot 1) | — | launched |",
                                                               "| running (slot 1) | — | launched |\n"
                                                               "| docs | — | — | queued | Ana's fix | — |\n"
                                                               "| ana-fixes | — | #41 by ana | queued | slot | — |"))
            self.run_in(folder, "queue", "import", stdin='<!-- turn {"state":"done"} -->')
        for kind, name, source in [("decide", "keep the v1 export", "export-v2"),
                                   ("review", "post the reply to Ana on #41", "rv41"),
                                   ("review", "approve #410 for Ben", "rv410")]:
            self.run_in(self.other, "queue", "add", kind, name, "--from", source)

    def run_in(self, folder, *args, code=0, stdin=None):
        result = subprocess.run([sys.executable, str(SCRIPT), str(folder), *args], capture_output=True, text=True,
                                input=stdin)
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def order(self):
        return [line.split()[0] for line in self.run_in(self.other, "queue", "show").stdout.splitlines()
                if line.startswith("  ")]

    def test_the_status_pages_card_orders_its_queue_as_queue_show_does(self):
        self.run_in(self.heard, "priority", "set", "Ana first", "--match", "Ana", "--match", "#41")
        card = project.snapshot(self.other)
        self.assertEqual([str(item["id"]) for item in card["data"]["queue"]], self.order())
        self.assertEqual(self.order(), ["2", "1", "3"])

    def test_one_project_hears_it_and_another_reorders_with_no_message(self):
        self.assertEqual(self.order(), ["1", "2", "3"])
        said = self.run_in(self.heard, "priority", "set", "specifically Ana's PRs are the most important right now",
                           "--match", "Ana", "--match", "#41").stdout
        self.assertRegex(said, r'^- \d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{6} · audit · until .* · match: Ana, #41 · "specifically')
        out = self.run_in(self.other, "queue", "show").stdout
        self.assertEqual(self.order(), ["2", "1", "3"], "#410 and Ben's name aren't Ana's #41")
        self.assertTrue(out.startswith("1 of 3 need you · post the reply to Ana on #41 · rv41\n"
                                       'needs: [{"id":2,"kind":"review","name":"post the reply to Ana on #41"}]'), out)
        self.assertIn("first here: 2 post the reply to Ana on #41; units ana-fixes\nNew here: echo it in one line", out)
        stamp = said.split(" · ")[0][2:]
        self.run_in(self.other, "listen", "Priority", stamp)
        out = self.run_in(self.other, "queue", "show").stdout
        self.assertNotIn("New here", out, "the coordinator echoes it once")
        self.assertIn('"specifically Ana\'s PRs are the most important right now" · first here: 2 post', out)
        self.assertIn("first here: units ana-fixes\nNew here", self.run_in(self.heard, "queue", "show").stdout)
        self.run_in(self.heard, "priority", "clear")
        self.assertEqual((self.order(), self.run_in(self.other, "priority", "show").stdout), (["1", "2", "3"],
                                                                                               "no priority holds\n"))

    def test_an_item_waiting_a_day_under_it_goes_first_so_none_starves(self):
        text = (self.other / "project.md").read_text()
        text = re.sub(r"(\| post the reply to Ana on #41 \| \S+ \| )[^|]+", r"\g<1>2020-01-01 09:00 ", text)
        (self.other / "project.md").write_text(text)
        self.run_in(self.heard, "priority", "set", "Ben first", "--match", "Ben")
        self.assertEqual(self.order(), ["3", "1", "2"], "an old item ages only from when the priority was said")
        line = (self.root / "priority.md").read_text()
        said = re.search(r"- (\S+ \S+) · ", line)[1]
        (self.root / "priority.md").write_text(line.replace(f"- {said} · ", "- 2026-01-01 09:00 · ").replace(
            re.search(r"until (\S+ \S+)", line)[1], "2999-01-01 00:00"))
        text = re.sub(r"(\| keep the v1 export \| \S+ \| )[^|]+", r"\g<1>2999-01-01 09:00 ", text)
        (self.other / "project.md").write_text(text)
        self.assertEqual(self.order(), ["2", "3", "1"], "what waited a day under it, then the priority's, then the rest")
        self.run_in(self.heard, "priority", "set", "nothing here", "--match", "zebra")
        self.assertIn("names nothing here", self.run_in(self.other, "queue", "show").stdout)
        self.assertEqual(self.order(), ["1", "2", "3"], "a priority that names nothing here leaves the order as before")

    def test_it_reads_pr_ranges_and_urls_keeps_the_words_and_echoes_each_line(self):
        # Codex review of r204/priority, round 1.
        self.run_in(self.other, "queue", "add", "decide", "mark #6242–#6244 ready", "--from", "w")
        self.run_in(self.other, "queue", "add", "review", "post on https://github.com/o/r/pull/7001", "--from", "w")
        said = self.run_in(self.heard, "priority", "set", 'only the "urgent" PRs', "--match", "#6243", "#7001").stdout
        self.assertIn('match: #6243, #7001 · "only the "urgent" PRs"', said)
        self.assertEqual(self.order()[:2], ["4", "5"], "a range and a URL name their PRs")
        self.assertIn('"only the "urgent" PRs"', self.run_in(self.other, "priority", "show").stdout)
        first = said.split(" · ")[0][2:]
        self.run_in(self.other, "listen", "Priority", first)
        (self.root / "priority.md").write_text((self.root / "priority.md").read_text().replace(first, "2026-01-01 09:00:00"))
        self.assertIn("New here", self.run_in(self.other, "queue", "show").stdout,
                      "a second line set in the same minute is echoed too")

    def test_round_two_edges_of_matching_echo_and_aging(self):
        # Codex review of r204/priority, round 2, read in-process.
        sys.path.insert(0, str(SCRIPT.parent))
        import project as p, project_queue as q
        line = lambda term, said="2026-01-01 09:00:00": p.Priority(said, "audit", "2999-01-01 00:00", (term,), "w")
        for term, text in [("#6242–#6244", "Review #6242–#6244"), ("#6242–#6244", "Review #6243"),
                           ("https://github.com/o/r/pull/7001", "Review o/r#7001"), ("#7001", "post on o/r#7001")]:
            self.assertTrue(line(term).matches(text), (term, text))
        self.assertFalse(line("#62").matches("Review #6243"))
        root = self.root / "same-second"
        root.mkdir()
        now = datetime(2026, 11, 28, 12, 0, 59)
        first = p.set_priority(root, "Ana first", ["Ana"], "audit", "2999-01-01", now)
        second = p.set_priority(root, "Ana now", ["Ana"], "audit", "2999-01-01", now.replace(microsecond=5))
        self.assertNotEqual(first.said, second.said)
        lines = p.SKELETON.format(project="p", coordinator="c", checkout="x", mode="m", goal="g", proof="p").split("\n")
        q.add(lines, "review", "Review old release", "w", now - timedelta(days=3))
        q.add(lines, "do", "Old task", "w", now - timedelta(days=7))
        q.add(lines, "review", "Review Ana PR", "w", now)
        p.worker(lines, "ana-docs", state="queued", waits="pilot proof")
        held = line("Ana", (now - timedelta(days=2)).strftime(p.SAID))
        ranked = q.read(lines, p._ahead(held, lines), now, held_since=p._said(held))
        self.assertEqual([item.name for item in ranked], ["Old task", "Review old release", "Review Ana PR"])
        self.assertIn("first here: 2 Old task (waited a day under it), 1 Review old release (waited a day under it), "
                      "3 Review Ana PR; units ana-docs (waits on pilot proof)", p.priority_note(lines, held))
        # Round 3: a PR term keeps its repo, a phrase stays a phrase, a long range is an interval.
        for term, text, hit in [("acme/beta#41", "Merge acme/alpha#41", False), ("acme/beta#41", "Merge acme/beta#41", True),
                                ("beta#41", "https://github.com/acme/beta/pull/41", True),
                                ("review #41", "merge #41", False), ("review #41", "review #41 now", True),
                                ("#5602", "Review #5581–#5618 together", True),
                                ("#5581–#5618", "post on #5602", True), ("#41", "Merge acme/alpha#41", True),
                                # Blast radius of #154 (R206, risk 6): a term's owner counts too.
                                ("alice/api#41", "Merge bob/api#41", False), ("alice/api#41", "Merge alice/api#41", True),
                                ("alice/api#41", "https://github.com/bob/api/pull/41", False),
                                ("https://github.com/alice/api/pull/41", "Merge alice/api#41", True),
                                ("api#41", "Merge bob/api#41", True), ("alice/api#41", "Merge api#41", True),
                                ("https://github.com/acme/skills/pull/105", "Re-review skills#105", True)]:
            self.assertEqual(line(term).matches(text), hit, (term, text))

    def test_it_ends_at_its_time_and_refuses_what_it_cant_hold(self):
        self.run_in(self.heard, "priority", "set", "Ana first", "--match", "Ana", "--until", "2999-01-01")
        self.assertIn("until 2999-01-01 00:00", self.run_in(self.other, "priority", "show").stdout)
        line = (self.root / "priority.md").read_text().replace("until 2999-01-01", "until 2020-01-01")
        (self.root / "priority.md").write_text(line)
        self.assertEqual(self.order(), ["1", "2", "3"], "an expired priority orders nothing")
        for args, error in [(["--match", "Ana", "--until", "2020-01-01"], "already past"),
                            (["--match", "Ana, Ben"], "without a comma"),
                            (["--match", "Ana", "--until", "friday"], "--until takes")]:
            self.assertIn(error, self.run_in(self.heard, "priority", "set", "Ana first", *args, code=1).stderr)
        self.run_in(self.heard, "priority", "set", "Ana first", code=2)
        (self.root / "priority.md").write_text("# Priority\n\n- garbled\n")
        shown = self.run_in(self.other, "queue", "show")
        self.assertEqual((self.order(), "no one priority line" in shown.stderr), (["1", "2", "3"], True))

    def test_a_file_it_cant_read_warns_and_the_queue_goes_on(self):
        # Blast radius of #154 (R206, risk 2): each of these stopped `queue show` for every coordinator.
        good = '- 2026-11-28 01:00:00.000000 · audit · until {until} · match: Ana · "Ana first"\n'
        path = self.root / "priority.md"
        for name, write in [("an impossible until", lambda: path.write_text(good.format(until="2026-13-45 99:99"))),
                            ("an impossible said", lambda: path.write_text(
                                good.replace("2026-11-28 01:00", "2026-02-30 01:00").format(until="2999-01-01 00:00"))),
                            ("invalid UTF-8", lambda: path.write_bytes(b"- \xff\xfe\n")),
                            ("a directory", path.mkdir)]:
            with self.subTest(name):
                write()
                shown = self.run_in(self.other, "queue", "show")
                self.assertEqual(self.order(), ["1", "2", "3"])
                self.assertIn(str(path), shown.stderr)
                path.rmdir() if path.is_dir() else path.unlink()


LISTENING = PROJECT[PROJECT.index("## Listening"):]
NEXT = ["--goal", "Fix what the audit found.", "--proof", "each finding merged"]


class Phase(Fixture, unittest.TestCase):
    def files(self):
        return sorted(p.name for p in self.dir.rglob("*") if p.is_file())

    def test_a_phase_archives_the_file_and_resets_only_the_phase(self):
        result = self.project("phase", "audit", "--result", "five reports", *NEXT)
        self.assertEqual(result.stdout, f"{self.dir}/phases/01-audit.md\n{self.dir}/project.md\n")
        self.assertEqual((self.dir / "phases/01-audit.md").read_bytes(), PROJECT.encode())
        self.assertEqual(self.text(), PROJECT[:PROJECT.index("## Goal")] + f"""## Goal

Fix what the audit found.
Proof: each finding merged
Follow-ups: none

## Phases

- {TODAY} · 01-audit: five reports · phases/01-audit.md

## Decisions

## Workers

| Worker | Thread | Branch or PR | State | Waits on | Last side effect |
|---|---|---|---|---|---|
| review-quality | <t3-thread://v2/e/q> · task t2 | — | running (slot 1) | — | launched |

Proofs:
- review: a ranked report.

## Learnings

""" + LISTENING)

    def test_a_parked_project_starts_again_and_numbers_the_next_archive(self):
        self.project("start", *NEXT, code=1)  # its phase is running
        self.project("phase", "audit", "--result", "five reports", "--park", "until the user asks")
        parked = self.text()
        self.assertIn(f"## Goal\n\nParked {TODAY}: until the user asks\nFollow-ups: none\n\n## Phases\n", parked)
        self.assertEqual(self.project("phase", "fixes", "--result", "r", *NEXT, code=1).stderr,
                         "the project is parked: start its next phase with start\n")
        self.assertEqual((self.text(), self.files()), (parked, ["01-audit.md", "project.md"]))
        self.project("start", *NEXT)
        self.assertIn("## Goal\n\nFix what the audit found.\nProof: each finding merged\nFollow-ups: none\n\n",
                      self.text())
        started = self.text().encode()
        self.project("phase", "fixes", "--result", "all merged", "--park", "done for now")
        self.assertEqual((self.dir / "phases/02-fixes.md").read_bytes(), started)
        self.assertIn(f"## Phases\n\n- {TODAY} · 01-audit: five reports · phases/01-audit.md\n"
                      f"- {TODAY} · 02-fixes: all merged · phases/02-fixes.md\n\n## Decisions", self.text())

    def test_a_retry_after_a_failed_write_reuses_its_archive(self):
        self.project("phase", "audit", "--result", "five reports", *NEXT)
        (self.dir / "project.md").write_text(PROJECT)  # as if the project.md write had failed
        self.project("phase", "audit", "--result", "five reports", *NEXT)
        self.assertEqual(self.files(), ["01-audit.md", "project.md"])
        self.assertIn("· 01-audit: five reports · phases/01-audit.md\n\n## Decisions", self.text())

    def test_follow_ups_unknown_sections_and_unreadable_rows_carry(self):
        real = (PROJECT.replace("Follow-ups: none\n", "Follow-ups:\n- lockfile risk\n  wraps here\n\n- stray rows\n"
                                "* starred\n1. numbered\nunindented tail\n\n"
                                "### Milestones done\n\n- G1–G6\n")
                .replace("| done | — | report written |", "| done | report written |")
                .replace("## Learnings", "## Queue (cards for the user)\n\n- c1\n\n## Learnings"))
        (self.dir / "project.md").write_text(real)
        ended = self.project("phase", "audit", "--result", "five reports", "--park", "p")
        self.assertIn("kept 1 Workers rows whose cells don't match the header, so their State is unread:"
                      " review (pilot).", ended.stderr)
        self.assertIn(f"## Goal\n\nParked {TODAY}: p\nFollow-ups:\n- lockfile risk\n  wraps here\n\n- stray rows\n"
                      "* starred\n1. numbered\nunindented tail\n\n"
                      "## Phases\n", self.text())
        self.assertIn("| review (pilot) | <t3-thread://v2/e/r> · task t1 | — | done | report written |\n", self.text())
        self.assertIn("## Queue (cards for the user)\n\n- c1\n\n## Learnings\n\n## Listening", self.text())

    def test_a_proof_inside_follow_ups_leaves_a_parked_project_parked(self):
        (self.dir / "project.md").write_text(PROJECT.replace("Follow-ups: none\n", "Follow-ups:\n- report\nProof: report received\n"))
        self.project("phase", "audit", "--result", "five reports", "--park", "later")
        self.project("phase", "again", "--result", "r", "--park", "later", code=1)
        self.project("start", *NEXT)

    def test_a_running_goal_that_starts_with_parked_is_running(self):
        self.project("phase", "audit", "--result", "five reports", "--goal", "Parked work is ready.", "--proof", "p")
        self.project("start", *NEXT, code=1)
        self.project("phase", "review", "--result", "r", "--park", "later")

    def test_an_archive_is_no_wider_than_its_source(self):
        (self.dir / "project.md").chmod(0o600)
        self.project("phase", "audit", "--result", "five reports", *NEXT)
        self.assertEqual((self.dir / "phases/01-audit.md").stat().st_mode & 0o777, 0o600)

    def test_a_reused_archive_narrows_to_its_source(self):
        (self.dir / "phases").mkdir()
        (self.dir / "phases/01-audit.md").write_text(PROJECT)
        (self.dir / "phases/01-audit.md").chmod(0o644)
        (self.dir / "project.md").chmod(0o600)
        self.project("phase", "audit", "--result", "five reports", *NEXT)
        self.assertEqual((self.dir / "phases/01-audit.md").stat().st_mode & 0o777, 0o600)

    def test_a_refused_phase_leaves_every_file_untouched(self):
        for args, code in [(["Bad_Slug", "--result", "r", *NEXT], 1),
                           (["audit", "--result", "two\nlines", *NEXT], 1),
                           (["audit", "--result", "ok\r## Listening", *NEXT], 1),
                           (["audit", "--result", "r", "--goal", "g", "--proof", "a\nb"], 1),
                           (["audit", "--result", "r", "--park", "p", "--goal", "g"], 2),
                           (["audit", "--result", "r", "--goal", "g"], 2),
                           (["audit", "--result", "r", "--proof", "p", "--park", "x"], 2)]:
            with self.subTest(args=args):
                self.project("phase", *args, code=code)
                self.assertEqual((self.text(), self.files()), (PROJECT, ["project.md"]))


STATUS = """# ◆ export

Coordinator: <t3-thread://v2/env/lead> · Checkout: {checkout} (on `main`) · Mode: personal

## Goal

Ship the export.
Proof: #12 merged.
Follow-ups: none

## Phases

- 2026-11-01 · 01-spike: spike done · phases/01-spike.md

## Queue

Next id: 2

| # | Kind | Name | From | Since |
|---|---|---|---|---|
| 1 | decide | pick the export format | coordinator | 2026-11-20 09:00 |

## Decisions

- 2026-11-20 · coordinator: CSV first.

## Workers

| Worker | Thread | Branch or PR | State | Waits on | Last side effect | Issue |
|---|---|---|---|---|---|---|
| build | <t3-thread://v2/env/w1> · task t1 | `export` · #12 | running | — | pushed abc | [DEV-1](https://linear.app/a/issue/DEV-1) |
| probe | [probe](t3-thread://v2/env/w2) · task t2 | #13 | done | — | report | — |
| remote | <t3-thread://v2/other/w3> · task t3 | other#5 | waiting | the user's go | launched |  |
| odd | broken | row |

## Learnings

## Listening

- Heartbeat: tick
- Startup: none
- Watches: #12 (build)
"""


class Wake(Fixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.dir = self.dir / "sample's work"
        self.project("init", "--project", "sample", "--coordinator", "<t3-thread://v2/e/c>", "--checkout", "/sample",
                     "--mode", "draft", "--goal", "Audit", "--proof", "Report")
        self.path = self.dir / "project.md"
        self.project("queue", "add", "decide", "Approve #22?", "--from", "live <t3-thread://v2/e/w>", "--batch", "post")
        self.project("listen", "Duty audit", "scheduled-task:check")
        self.finished = "".join(f"| past{i} | — | — | done | — | — |\n" for i in range(7))
        history = "- 2026-01-01 · earlier\n  detail\n  - nested\n"
        self.source = self.text().replace("## Decisions\n", "## Decisions\n" + history).replace(
            "## Learnings", self.finished +
            "| live | <t3-thread://v2/e/w> · task t1 | #22 | waiting | approval | draft |\n"
            "| held | — | — | done | hold for go | — |\n"
            "| stale | — | #45 | done | — | — |\n"
            "| other | — | — | unknown | — | last check failed |\n\n## Learnings")
        self.path.write_text(self.source)

    def test_wake_omits_empty_finished_rows_and_shows_how_to_find_them(self):
        import shlex

        before = {p: p.stat().st_mtime_ns for p in self.dir.iterdir()}
        view = self.project("wake").stdout
        self.assertIn("7 finished worker", view)
        command = view.splitlines()[0].split("Search: ")[1]
        self.assertEqual(shlex.split(command), ["rg", "-n", "-F", "--", "TERM", str(self.path)])
        self.assertNotIn(self.finished, view)
        self.assertIn(self.source.replace(self.finished, ""), view)
        self.assertEqual(self.text(), self.source)
        self.assertEqual({p: p.stat().st_mtime_ns for p in self.dir.iterdir()}, before)

    def test_a_multibyte_lookup_path_cannot_make_the_view_larger(self):
        self.dir = self.dir.rename(self.dir.with_name("界" * 80))
        # The rows cost more characters but fewer bytes than the search notice.
        history = "".join(f"| past{i} | - | - | done | - | - |\n" for i in range(9))
        source = self.source.replace(self.finished, history)
        (self.dir / "project.md").write_text(source)
        self.assertEqual(self.project("wake").stdout, source)

    def test_annotated_states_handoffs_notes_and_issues_survive(self):
        for i, state in enumerate(("done (publish only after signoff)", "dropped: draft only",
                                   "replaced by next", "absorbed into next", "replaced by x, await go",
                                   "absorbed into y — keep local", "done-ish")):
            self.project("worker", f"unit{i}", "--state", state)
        self.project("worker", "report", "--state", "done", "--last", "Only the first batch is approved")
        self.project("worker", "label (draft only)", "--state", "done")
        self.project("worker", "ticket", "--state", "done", "--issue", "https://example.invalid/1")
        self.project("worker", "past7", "--state", "dropped")
        view = self.project("wake").stdout
        for line in self.text().splitlines():
            if not line.startswith("| past"):
                self.assertIn(line, view)
        self.assertIn("8 finished worker", view)

    def test_only_repeated_task_ids_on_finished_rows_can_go(self):
        task = " · task node:delegated-task:abc"
        link = "<t3-thread://v2/e/thread:delegated-task:abc>"
        for name, state, suffix in [("report", "done", task), ("open", "running", task),
                                    ("held", "done (draft only)", task), ("other", "done", task + "2")]:
            self.project("worker", name, "--state", state, "--thread", link + suffix, "--last", "Keep local")
        self.project("worker", "manual", "--state", "done", "--thread", "<t3-thread://v2/e/thread:abc> · task node:abc")
        self.project("worker", "quoted", "--state", "done", "--thread", link + task,
                     "--last", f"Relaunch {link}{task} only after signoff")
        view = self.project("wake").stdout
        self.assertIn("1 duplicate task", view)
        self.assertIn(self.text().replace(self.finished, "").replace(f"| report | {link}{task} |",
                                                                     f"| report | {link} |"), view)

    def test_an_older_answer_keeps_its_source_approval_and_hold(self):
        self.project("queue", "done", "1", "--answer", "merge #22 when green\nhold #23 until Monday")
        self.project("decide", "The go for #24 stands once green\nCode changes wait for a separate go.")
        for n in range(10):
            self.project("decide", f"newer {n}")
        view = self.project("wake").stdout
        self.assertIn("The go for #24 stands once green\n  Code changes wait for a separate go.", view)
        self.assertNotIn(self.finished, view)
        self.assertIn("live <t3-thread://v2/e/w> asked: Approve #22? (queue 1, decide) → "
                      "merge #22 when green\n  hold #23 until Monday", view)
        self.assertIn(self.text().replace(self.finished, ""), view)

    def test_an_unclear_project_shows_even_old_history(self):
        table = self.source.split("## Workers\n")[1].split("## Learnings")[0]
        duplicate = table.replace("|\n", "| — |\n").replace("effect | — |", "effect | Thread |").replace(
            "---| — |", "---|---|")
        extra = duplicate.replace(" Thread |\n", " Approval |\n").replace(" — | — |\n", " — | draft only |\n")
        for old, new in [("| waiting | approval |", "| waiting |"), ("| State |", "| Status |"),
                         ("| waiting |", "|  |"), ("|---|\n\n| past", "| bad |\n\n| past"),
                         (table, ""), (table, duplicate), (table, extra), ("| past0 |", "|  |"),
                         ("|---|---|\n\n| past", "|---|\n\n| past"), ("- 2026-01-01 · earlier", "- undated note"),
                         ("| past0 | — | — | done | — | — |", "| past0 | — | — | done | — | — | extra"),
                         ("## Decisions\n-", "## Decisions\n  stray\n-"),
                         ("  detail\n", "a loose note\n"), ("| 1 | decide |", "| ? | decide |"),
                         ("## Listening", "## Workers"), ("## Goal", "## Missing"),
                         ("Audit\nProof: Report", "Parked 2026-03-01: await restart")]:
            with self.subTest(new=new):
                source = self.source.replace(old, new)
                self.assertNotEqual(source, self.source)
                self.path.write_text(source)
                self.assertEqual(self.project("wake").stdout, source)

    def test_the_current_priority_survives_even_when_the_view_is_full(self):
        self.path.write_text(self.source.replace(self.finished, "| a | — | — | done | — | — |\n"))
        self.project("priority", "set", "Start with #22", "--match", "#22")
        self.assertEqual(self.project("wake").stdout, self.project("priority", "show").stdout + self.text())
        (self.dir.parent / "priority.md").write_text("- broken\n")
        result = self.project("wake", code=1)
        self.assertIn("priority.md", result.stderr)
        self.assertEqual(result.stdout, self.text())


class Status(unittest.TestCase):
    """status against the tick's fake `t3` and `gh` on PATH, which log every call they get."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.root)])
        state = unittest.mock.patch.dict(os.environ, {"ADDYSTACK_STATE": str(self.root)})
        state.start()
        self.addCleanup(state.stop)
        self.fake, self.dir = self.root / "fake", self.root / "orchestrate" / "export"
        (self.fake / "bin").mkdir(parents=True)
        (self.fake / "userdata").mkdir()
        (self.fake / "userdata" / "environment-id").write_text("env\n")
        self.dir.mkdir(parents=True)
        for name, body in [("t3", FAKE_T3), ("gh", FAKE_GH)]:
            (self.fake / "bin" / name).write_text(body)
            (self.fake / "bin" / name).chmod(0o755)
        self.checkout = self.root / "app"
        subprocess.run(["git", "init", "-q", str(self.checkout)], check=True)
        subprocess.run(["git", "-C", str(self.checkout), "remote", "add", "origin", "git@github.com:acme/app.git"],
                       check=True)
        self.threads = {"lead": thread("completed", 40),  # T3 links build's #12, which its cell can't place
                        "w1": thread(title="◇ export · build", pullRequests=[{"repository": "acme/app", "number": 12}]),
                        "w2": thread("completed", title="◇ export · probe", pullRequests=[{"repository": "acme/app", "number": 13}]), "w3": thread()}
        self.prs = {"acme/app#12": {"title": "Add the export", "state": "OPEN", "isDraft": True},
                    "acme/app#13": {"title": "Spike the format", "state": "MERGED", "isDraft": False},
                    "acme/other#5": {"title": "Fix the parser", "state": "OPEN", "isDraft": False}}
        self.checks = {"acme/app#12": [0, [{"bucket": "pass"}, {"bucket": "pending"}, {"bucket": "pending"}]],
                       "acme/app#13": [0, []]}
        self.write()

    def write(self, text=STATUS, **replace):
        text = text.format(checkout=self.checkout)
        for old, new in replace.items():
            text = text.replace(old, new)
        (self.dir / "project.md").write_text(text)

    def run_project(self, *args):
        for name, value in [("threads", self.threads), ("prs", self.prs), ("checks", self.checks)]:
            (self.fake / f"{name}.json").write_text(json.dumps(value))
        env = {**os.environ, "FAKE": str(self.fake), "T3CODE_HOME": str(self.fake),
               "PATH": f"{self.fake / 'bin'}:{os.environ['PATH']}"}
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.dir), *args], capture_output=True, text=True,
                                env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def calls(self, tool):
        path = self.fake / f"{tool}-calls.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def status(self, *args):
        return json.loads(self.run_project("status", "--json", *args))

    def units(self, data):
        return {unit["worker"]: unit for group in data["groups"] for unit in group["units"]}

    def test_status_reads_each_unit_with_its_links_and_live_state_and_writes_nothing(self):
        before = (self.dir / "project.md").read_text()
        data = self.status()
        self.assertEqual({key: data[key] for key in ("project", "goal", "queue", "queue_unread", "decisions", "phases")}, {
            "project": "export", "goal": "Ship the export.", "queue_unread": None,
            "queue": [{"id": 1, "kind": "decide", "name": "pick the export format", "source": "coordinator",
                       "since": "2026-11-20 09:00", "batch": ""}],
            "decisions": ["- 2026-11-20 · coordinator: CSV first."],
            "phases": ["- 2026-11-01 · 01-spike: spike done · phases/01-spike.md"]})
        self.assertEqual([(group["state"], [unit["worker"] for unit in group["units"]]) for group in data["groups"]],
                         [("waiting", ["remote"]), ("running", ["build"]), ("done", ["probe"])])
        self.assertEqual(data["unread_rows"], ["odd"])
        self.assertEqual(self.units(data), {
            "remote": {"worker": "remote", "thread": "t3-thread://v2/other/w3", "state": "waiting",
                       "thread_status": "unread", "issue": None, "waits_on": "the user's go",
                       "prs": [{"ref": "acme/other#5", "name": "acme/other#5", "url": "https://github.com/acme/other/pull/5",
                                "read": True, "title": "Fix the parser", "state": "OPEN", "draft": False, "checks": {}}]},
            "build": {"worker": "build", "thread": "t3-thread://v2/env/w1", "state": "running", "thread_status": "running",
                      "thread_title": "◇ export · build",
                      "issue": "[DEV-1](https://linear.app/a/issue/DEV-1)", "waits_on": None,
                      "prs": [{"ref": "acme/app#12", "name": "#12", "url": "https://github.com/acme/app/pull/12",
                               "read": True, "title": "Add the export", "state": "OPEN", "draft": True,
                               "checks": {"pass": 1, "pending": 2}}]},
            "probe": {"worker": "probe", "thread": "t3-thread://v2/env/w2", "state": "done", "issue": None,
                      "waits_on": None, "thread_title": "◇ export · probe",  # a done row's thread: its title, no status
                      "prs": [{"ref": "acme/app#13", "name": "#13", "url": "https://github.com/acme/app/pull/13",
                               "read": True, "title": "Spike the format", "state": "MERGED",
                               "draft": False}]}})  # a done row's PR: read, but not its checks
        self.assertEqual((self.dir / "project.md").read_text(), before)
        self.assertEqual(sorted(path.name for path in self.dir.iterdir()), ["project.md"])

    def test_status_takes_json_or_html(self):
        env = {**os.environ, "PATH": f"{self.fake / 'bin'}:{os.environ['PATH']}"}
        for flags in ([], ["--json", "--html"]):
            result = subprocess.run([sys.executable, str(SCRIPT), str(self.dir), "status", *flags], capture_output=True,
                                    text=True, env=env)
            self.assertEqual(result.returncode, 2)
            self.assertIn("status takes --json or --html", result.stderr)

    @staticmethod
    def lean(data):
        """data as the page holds it: no PR ref, no empty Issue or Waits on."""
        groups = [{**group, "units": [{**{key: value for key, value in unit.items() if value is not None},
                                       "prs": [{key: value for key, value in pr.items() if key != "ref"}
                                               for pr in unit["prs"]]} for unit in group["units"]]}
                  for group in data["groups"]]
        return {**data, "groups": groups, "decisions_earlier": 0}

    def page_data(self, page):
        """The data a printed page draws, as the browser reads its hidden element's text."""
        opener = '<div id="status-data" hidden>'
        self.assertEqual(page.count(opener), 1)
        return json.loads(html.unescape(page.split(opener)[1].split("</div>")[0]))

    def test_beta_reads_the_record_once_in_either_host_and_keeps_live_json(self):
        (self.root / "resolved.json").write_text('{"coordinator":{"beta":true}}')
        self.write(**{"| 1 | decide": "| 2 | stuck | Fix the export | coordinator | 2026-11-21 |\n| 1 | decide"})
        before = (self.dir / "project.md").read_bytes()
        page = self.run_project("status", "--html")
        with unittest.mock.patch.dict(os.environ, {"T3CODE_THREAD_ID": "lead"}):
            self.assertEqual(self.page_data(page), self.page_data(self.run_project_in(
                self.dir.parent, "status", "--html", "--this-thread")))
        self.assertEqual(self.calls("t3") + self.calls("gh"), [])
        self.assertNotIn("fetch(", page)
        data = self.page_data(page)
        self.assertEqual(data["headline"], "Fix the export")
        self.assertEqual(data["tone"], "ask")
        self.assertEqual(data["unread_rows"], ["odd"])
        self.assertEqual(data["queue"], self.status()["queue"])
        self.assertTrue(self.calls("t3") and self.calls("gh"))
        self.assertEqual((self.dir / "project.md").read_bytes(), before)

    def test_overview_keeps_unfinished_outcomes_even_on_final_rows_under_pressure(self):
        import base64
        import gzip

        (self.root / "resolved.json").write_text('{"coordinator":{"beta":true}}')
        rows = [f"| audio-{i} | <t3-thread://v2/env/t{i}> | acme/audio#{i} | running | — | — | — |"
                for i in range(1, 120)]
        rows.extend(["| text | — | — | done | policy | — | D123456789abc held until a new review |",
                     "| video | — | — | done | — | — | D123456789abc technical check failed |",
                     "| sync | — | — | done | — | — | D123456789abc pending |"])
        header = "| Worker | Thread | Branch or PR | State | Waits on | Last side effect | Outcome |"
        self.write(STATUS.split("## Workers")[0] + "## Workers\n" + header + "\n|---|---|---|---|---|---|---|\n"
                   + "\n".join(rows))
        page = self.run_project("status", "--html", "--no-live")
        self.assertLessEqual(len(page), project.PAGE_BUDGET)
        data = self.page_data(page)
        self.assertEqual(data["queue"], self.status("--no-live")["queue"])
        self.assertEqual(data["headline"], data["queue"][0]["name"])
        self.assertIsNone(data["featured"])
        packed = json.loads(gzip.decompress(base64.b64decode(data["packed"])))
        groups = {g["state"]: g["units"] for g in packed["groups"]}
        self.assertEqual(len(groups["running"]), 119)
        self.assertIn("until a new review", groups["held"][0]["outcome"])
        self.assertEqual(groups["held"][0]["waits_on"], "policy")
        self.assertIn("check failed", groups["blocked"][0]["outcome"])
        self.assertEqual(groups["pending"][0]["worker"], "sync")

    def test_a_hold_never_masks_a_problem_while_other_work_runs(self):
        (self.root / "resolved.json").write_text('{"coordinator":{"beta":true}}')
        prefix = STATUS.split("| 1 | decide")[0] + ("## Workers\n| Worker | State | Waits on | Outcome |\n"
                                                  "|---|---|---|---|\n| audio | running | — | — |\n")
        for state, outcome, expected in [
            ("stuck", "held", "blocked"), ("overdue", "held", "blocked"),
            ("unknown", "held", "unknown"), ("waiting", "broken", "unknown"),
            ("waiting", "technical failed", "blocked"), ("waiting", "held", "held"),
        ]:
            with self.subTest(state=state, outcome=outcome):
                self.write(prefix + f"| text | {state} | Hold «approval» | D123456789abc {outcome} |")
                data = self.page_data(self.run_project("status", "--html"))
                self.assertEqual(data["tone"], "run" if expected == "held" else "ask")
                groups = {g["state"]: g["units"] for g in data["groups"]}
                self.assertEqual(groups[expected][0]["waits_on"], "Hold «approval»")
                self.assertEqual(groups[expected][0]["state"], state)

    def test_map_only_projects_one_explicit_dependency(self):
        (self.root / "resolved.json").write_text('{"coordinator":{"beta":true}}')
        prefix = STATUS.split("| 1 | decide")[0] + """## Workers
| Worker | Branch or PR | State | Waits on |
|---|---|---|---|
"""
        for state, wait, expected in [
            ("waiting", "acme/audio#8 ← sandbox tests", "sandbox tests"),
            ("running", "acme/audio#8 ← acme/tools#9 (since 10:00)", "acme/tools#9"),
            ("waiting", "waiting for tests", None),
            ("waiting", "acme/audio#8 ← none", None),
            ("waiting", "release ← tests", None),
            ("waiting", "acme/video#8 ← tests", None),
            ("waiting", "acme/audio#8 ← release at 14:00", "release at 14:00"),
            ("waiting", "acme/audio#8 ← tests; acme/audio#8 ← review", None),
            ("waiting", "acme/audio#8 ← on hold until release", None),
            ("unknown", "acme/audio#8 ← sandbox tests", None),
        ]:
            with self.subTest(state=state, wait=wait):
                self.write(prefix + f"| voice | acme/audio#8 | {state} | {wait} |")
                group = self.page_data(self.run_project("status", "--html"))["groups"][0]
                self.assertEqual(group.get("dependency"), expected)
                self.assertEqual(group["units"][0]["waits_on"], wait)

    def test_shared_wait_needs_the_same_reason_on_every_row(self):
        (self.root / "resolved.json").write_text('{"coordinator":{"beta":true}}')
        prefix = STATUS.split("| 1 | decide")[0] + """## Workers
| Worker | Branch or PR | State | Waits on |
|---|---|---|---|
| voice | acme/audio#8 | waiting | Captions delivered |
"""
        for wait in ("captions delivered", "Check audio", "—"):
            with self.subTest(wait=wait):
                self.write(prefix + f"| mix | acme/audio#9 | waiting | {wait} |")
                data = self.page_data(self.run_project("status", "--html"))
                group = data["groups"][0]
                self.assertEqual(group.get("shared_wait"), "Captions delivered" if wait == "captions delivered" else None)
                self.assertEqual(group["state"], "waiting")
                self.assertEqual(data["queue"], [])
                self.assertNotIn("dependency", group)

    def test_map_separates_explicit_legacy_holds_from_other_waits(self):
        (self.root / "resolved.json").write_text('{"coordinator":{"beta":true}}')
        self.write(STATUS.split("| 1 | decide")[0] + """## Workers
| Worker | State | Waits on |
|---|---|---|
| rv2-export | waiting | #12 ← on hold until release |
| captions | waiting | On hold by the editor |
| audio | waiting | Check if the edit is on hold |
| player | waiting | No longer on hold |
""")
        data = self.page_data(self.run_project("status", "--html"))
        groups = {g["state"]: g for g in data["groups"]}
        self.assertEqual(groups["waiting"]["names"], ["Audio", "Player"])
        self.assertEqual(groups["held"]["names"], ["Export", "Captions"])
        self.assertEqual(groups["held"]["units"][0]["waits_on"], "#12 ← on hold until release")
        self.assertEqual(data["headline"], "Work on hold")

    def test_the_headline_identifies_which_count_it_already_gives(self):
        (self.root / "resolved.json").write_text('{"coordinator":{"beta":true}}')
        prefix = STATUS.split("| 1 | decide")[0] + "## Workers\n| Worker | State | Outcome |\n|---|---|---|\n"
        for state in ("delivered", "integrated"):
            row = f"| voice | waiting | D123456789abc {state} checked on mobile |"
            self.write(prefix + row)
            data = self.page_data(self.run_project("status", "--html"))
            self.assertEqual((data["headline"], data["featured"]), (f"Voice {state}", state))
            self.write(prefix + row + "\n" + row.replace("voice", "text"))
            data = self.page_data(self.run_project("status", "--html"))
            self.assertEqual((data["headline"], data["featured"]), (f"Results {state}", None))

    def test_overview_distinguishes_empty_missing_and_unread_records(self):
        (self.root / "resolved.json").write_text('{"coordinator":{"beta":true}}')
        empty = STATUS.split("| 1 | decide")[0] + "## Workers\n| Worker | State |\n|---|---|\n"
        outcomes = STATUS.split("| 1 | decide")[0] + "## Workers\n| Worker | State | Outcome |\n|---|---|---|\n"
        for text, tone, headline, featured in [
            (empty, "quiet", "No open work recorded", None),
            (empty.replace("## Queue", "## Archive"), "ask", "Queue unknown", None),
            (empty.replace("Kind", "Old"), "ask", "Queue unknown", None),
            (empty.split("## Workers")[0], "ask", "Some work is unreadable", None),
            (empty + "| voice | running |", "run", "Voice in progress", "running"),
            (empty + "| job23-audio-mix | running |", "run", "Audio mix in progress", "running"),
            (empty + "| w1-test (Playback) | running |", "run", "Playback in progress", "running"),
            (empty + "| voice | running |\n| web | running |", "run", "2 tasks in progress", "running"),
            (empty + "| voice | stuck |", "ask", "Work is blocked", None),
            (empty + "| voice | waiting |", "quiet", "Work is waiting", None),
            (empty + "| voice | undocumented |", "ask", "Some work is unreadable", None),
            (empty + "| voice | queued |", "run", "Work is pending", None),
            (outcomes + "| voice | waiting | D123456789abc held |", "ask", "Work on hold", None),
            (outcomes + "| voice | done | D123456789abc delivered proof |", "quiet", "Results recorded", None),
        ]:
            with self.subTest(headline=headline):
                self.write(text)
                data = self.page_data(self.run_project("status", "--html"))
                self.assertEqual((data["tone"], data["headline"], data["featured"]), (tone, headline, featured))

    def test_html_prints_the_page_with_the_data_json_prints_reading_live_state_once(self):
        alone = self.status()
        calls = (len(self.calls("t3")), len(self.calls("gh")))
        self.assertEqual(calls, (2, 5))  # w1 and w2's threads; 3 PR views, and checks for the 2 on rows not done
        for tool in ("t3", "gh"):
            (self.fake / f"{tool}-calls.jsonl").unlink()
        page = self.run_project("status", "--html")
        self.assertEqual((len(self.calls("t3")), len(self.calls("gh"))), calls)
        self.assertTrue(page.startswith("<!doctype html>"))
        self.assertEqual(self.page_data(page), self.lean(alone))
        self.assertIn("function draw(data, root", page)
        self.assertNotRegex(page, r"<!--|\n\s|\n//")  # no comments, indents, or comment lines
        self.assertEqual(sorted(path.name for path in self.dir.iterdir()), ["project.md"])

    def test_a_page_over_budget_sheds_finished_prs_then_finished_units_then_decisions(self):
        data = self.status()
        full = len(project.status_html(data))
        with unittest.mock.patch.object(project, "PAGE_BUDGET", full - 1):
            first = self.page_data(project.status_html(data))
        probe = self.units(first)["probe"]
        self.assertEqual((probe["prs"], probe["prs_left_out"]), ([], 1))
        self.assertEqual(len(self.units(first)["build"]["prs"]), 1)
        stderr = io.StringIO()
        self.units(data)["remote"]["waits_on"] = "a long wait " * 20
        self.units(data)["remote"]["outcome"] = "technical · " + "more " * 40
        with unittest.mock.patch.object(project, "PAGE_BUDGET", 100), contextlib.redirect_stderr(stderr):
            last = self.page_data(project.status_html(data))
        self.assertEqual([(group["state"], len(group["units"]), group.get("left_out")) for group in last["groups"]],
                         [("waiting", 1, None), ("running", 1, None), ("done", 0, 1)])
        self.assertEqual((last["decisions"], last["decisions_earlier"]), ([], 1))
        self.assertEqual(self.units(last)["build"]["prs_left_out"], 1)  # then open cards' PRs
        waits = self.units(last)["remote"]["waits_on"]
        self.assertEqual((len(waits) <= project.PAGE_CELL, waits[-1]), (True, "…"))  # then long cells
        outcome = self.units(last)["remote"]["outcome"]
        self.assertEqual((len(outcome) <= project.PAGE_CELL, outcome[-1]), (True, "…"))
        self.assertIn("over 100", stderr.getvalue())

    def test_a_decision_with_continuation_lines_stays_one_entry(self):
        lines = "".join(f"- 2026-11-{day:02} · coordinator: call {day}.\n" for day in range(1, 12))
        lines += "  its first detail\n  its second detail\n"
        self.write(**{"- 2026-11-20 · coordinator: CSV first.\n": lines})
        data = self.page_data(self.run_project("status", "--html", "--no-live"))
        self.assertEqual((data["decisions_earlier"], len(data["decisions"])), (1, 10))
        self.assertEqual(data["decisions"][-1],
                         "- 2026-11-11 · coordinator: call 11.\n  its first detail\n  its second detail")

    def test_this_thread_outside_a_coordinator_lists_the_projects(self):
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.dir.parent), "status", "--html", "--this-thread"],
                                capture_output=True, text=True, env={**os.environ, "T3CODE_THREAD_ID": "nobody"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("No coordinator project names this thread", result.stdout)
        self.assertIn("- export: coordinator t3-thread://v2/env/lead", result.stdout)

    def test_a_project_md_that_isnt_utf8_is_skipped(self):
        # One that names this thread but can't be decoded used to crash both lookups.
        bad = self.dir.parent / "bad"
        bad.mkdir()
        (bad / "project.md").write_bytes(b"Coordinator: <t3-thread://v2/env/lead>\n\xff\n")
        data = json.loads(self.run_project_in(self.dir.parent, "status", "--json", "--no-live", "--thread", "lead"))
        self.assertEqual(data["project"], "export")
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.dir.parent), "status", "--html", "--this-thread"],
                                capture_output=True, text=True, env={**os.environ, "T3CODE_THREAD_ID": "nobody"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("- bad: coordinator unknown", result.stdout)

    def test_thread_skips_a_finished_project_that_names_the_same_thread(self):
        done = self.dir.parent / "done"
        done.mkdir()
        (done / "project.md").write_text("# ◆ done\n\nCoordinator: <t3-thread://v2/env/lead> · Checkout: .\n\n## Result\n\nShipped.\n")
        data = json.loads(self.run_project_in(self.dir.parent, "status", "--json", "--no-live", "--thread", "lead"))
        self.assertEqual(data["project"], "export")

    def test_thread_finds_the_project_its_coordinator_line_links(self):
        other = self.dir.parent / "other"
        other.mkdir()
        (other / "project.md").write_text("# ◆ other\n\nCoordinator: <t3-thread://v2/env/someone> · Checkout: .\n")
        data = json.loads(self.run_project_in(self.dir.parent, "status", "--json", "--no-live", "--thread", "lead"))
        self.assertEqual(data["project"], "export")
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.dir.parent), "status", "--json", "--thread",
                                 "nobody"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("no project in", result.stderr)

    def run_project_in(self, folder, *args):
        result = subprocess.run([sys.executable, str(SCRIPT), str(folder), *args], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_the_page_shows_only_the_newest_decisions(self):
        lines = "".join(f"- 2026-11-{day:02} · coordinator: call {day}.\n" for day in range(1, 15))
        self.write(**{"- 2026-11-20 · coordinator: CSV first.\n": lines})
        data = self.page_data(self.run_project("status", "--html", "--no-live"))
        self.assertEqual((data["decisions_earlier"], len(data["decisions"])), (4, 10))
        self.assertEqual(data["decisions"][-1], "- 2026-11-14 · coordinator: call 14.")

    def test_the_queue_comes_in_queue_shows_order_under_a_priority_line(self):
        self.run_project("queue", "add", "decide", "approve the urgent export PR")
        self.run_project("priority", "set", "urgent first", "--match", "urgent")
        shown = self.run_project("queue", "show")
        names = [item["name"] for item in self.status("--no-live")["queue"]]
        self.assertEqual(names, ["approve the urgent export PR", "pick the export format"])
        self.assertIn(f"need you · {names[0]} · coordinator", shown)

    def test_a_pr_on_two_rows_is_read_once(self):
        self.write(**{"| other#5 |": "| #12 |"})
        units = self.units(self.status())
        self.assertEqual(units["remote"]["prs"], units["build"]["prs"])
        self.assertEqual(sorted((call["key"], call["command"]) for call in self.calls("gh")),
                         [("acme/app#12", "checks"), ("acme/app#12", "view"),
                          ("acme/app#13", "view")])  # the done row's #13: its view only

    def test_a_thread_on_another_machine_is_never_read(self):
        self.status()
        self.assertEqual(sorted(call[2] for call in self.calls("t3")), ["w1", "w2"])

    def test_a_failed_pr_or_checks_read_is_marked_unread(self):
        self.checks["acme/app#12"] = [1, "HTTP 502"]
        del self.prs["acme/other#5"]
        units = self.units(self.status())
        self.assertIsNone(units["build"]["prs"][0]["checks"])
        self.assertEqual(units["remote"]["prs"], [{"ref": "acme/other#5", "name": "acme/other#5",
                                                   "url": "https://github.com/acme/other/pull/5", "read": False}])

    def test_t3s_link_replaces_a_same_number_ref_whose_owner_was_guessed(self):
        self.write(**{"`export` · #12": "`export` · other2#12"})  # read as acme/other2#12, a guess
        self.assertEqual([pr["ref"] for pr in self.units(self.status())["build"]["prs"]], ["acme/app#12"])

    def test_two_prs_t3_links_with_one_number_both_stay(self):
        self.threads["w1"]["pullRequests"] = [{"repository": "acme/x", "number": 12}, {"repository": "acme/y", "number": 12}]
        self.prs.update({ref: {"title": "Twin", "state": "OPEN", "isDraft": False} for ref in ("acme/x#12", "acme/y#12")})
        self.assertEqual([pr["ref"] for pr in self.units(self.status())["build"]["prs"]], ["acme/x#12", "acme/y#12"])

    def test_a_pr_whose_repo_is_unknown_is_unresolved_with_no_gh_call_unless_t3_links_it(self):
        subprocess.run(["git", "-C", str(self.checkout), "remote", "remove", "origin"], check=True)
        self.write(**{"| other#5 |": "| acme/other#5 |"})
        self.assertEqual(self.units(self.status("--no-live"))["build"]["prs"], [{"ref": "?#12", "name": "#12", "url": None}])
        self.assertEqual([pr["ref"] for pr in self.units(self.status())["build"]["prs"]], ["acme/app#12"])  # T3's link
        self.assertNotIn("?#12", {call["key"] for call in self.calls("gh")})

    def test_a_repo_named_ref_resolves_by_its_name_and_a_bare_ref_in_a_many_repo_project_is_unknown(self):
        self.write(**{"| other#5 |": "| acme/other#5 · other #6 · #7 |"})
        refs = [pr["ref"] for pr in self.units(self.status("--no-live"))["remote"]["prs"]]
        self.assertEqual(refs, ["?#7", "acme/other#5", "acme/other#6"])  # #7 could be acme/app or acme/other
        self.write(**{"| other#5 |": "| app #5 · #6 |"})  # a project that names only its checkout's repo
        refs = [pr["ref"] for pr in self.units(self.status("--no-live"))["remote"]["prs"]]
        self.assertEqual(refs, ["acme/app#5", "acme/app#6"])
        for cell, named, expected in [
                ("| other #6 · #7 |", "https://github.com/acme/other, a link", ["?#7", "acme/other#6"]),
                ("| other #6 · #7 |", "https://github.com/acme/other.", ["?#7", "acme/other#6"]),
                ("| app #3 · #4 · other/app#2 |", "CSV first.", ["?#4", "?/app#3", "other/app#2"]),  # two repos named app
                ("| skills#5 |", "other-org/skills#1", ["?/skills#5"]),  # named only under another owner
                ("| skills#5 · #6 |", "other-org/skills#1", ["?#6", "?/skills#5"]),  # still many-repo
                ("| #6 |", "upstream lovell/sharp#4644", ["acme/app#6"]),  # a repo named outside the PR cells
                ("| other#6 · skills#9 |", "CSV first.", ["acme/other#6", "acme/skills#9"]),
                ("| other#6 · #7 |", "CSV first.", ["?#7", "acme/other#6"]),  # a repo#N cell makes it many-repo
                ("| #4 · https://github.com/ACME/app/pull/4 |", "CSV first.", ["acme/app#4"]),  # one PR, any case
                ("| app #3 · #4 |", "https://github.com/Acme/App", ["acme/app#3", "acme/app#4"]),  # one repo
                ("| app #12–#14 |", "CSV first.", ["acme/app#12", "acme/app#13", "acme/app#14"])]:
            self.write(**{"| other#5 |": cell, "CSV first.": named})
            refs = [pr["ref"] for pr in self.units(self.status("--no-live"))["remote"]["prs"]]
            self.assertEqual(refs, expected, (cell, named))

    def test_a_checkout_path_with_parentheses_keeps_them_and_a_note_after_it_is_dropped(self):
        demo = self.root / "app (demo)"
        subprocess.run(["git", "init", "-q", str(demo)], check=True)
        subprocess.run(["git", "-C", str(demo), "remote", "add", "origin", "git@github.com:other/real.git"], check=True)
        self.write(**{f"Checkout: {self.checkout} (on `main`)": f"Checkout: {demo}"})
        self.assertEqual(self.units(self.status("--no-live"))["remote"]["prs"][0]["ref"], "other/other#5")
        self.write()  # the fixture's `<checkout> (on `main`)`: the note goes, the sibling app's origin stays
        self.assertEqual(self.units(self.status("--no-live"))["remote"]["prs"][0]["ref"], "acme/other#5")

    def test_a_markdown_link_to_a_pr_names_only_its_urls_pr(self):
        self.write(**{"| other#5 |": "| [#5, Their change](https://github.com/acme/other/pull/5) |"})
        self.status()
        self.assertNotIn("acme/app#5", {call["key"] for call in self.calls("gh")})
        self.assertIn("acme/other#5", {call["key"] for call in self.calls("gh")})

    def test_a_link_label_with_escaped_brackets_still_names_only_its_urls_pr(self):
        for label in (r"#7, Fix \[CI\] failure", "#7, Fix [CI] failure"):
            refs: set[str] = set()
            project._pr_refs(f"[{label}](https://github.com/other/repo/pull/7)", "acme/app", refs)
            self.assertEqual(refs, {"other/repo#7"}, label)
        for label in ("#7, Support [API [v2]]", r"#7, Fix [escape \] in key]", "#7, Handle `[`", "#7, Keep `` ` `` and `]`"):
            refs = set()
            project._pr_refs(f"[{label}](https://github.com/other/repo/pull/7) and #8", "acme/app", refs)
            self.assertEqual(refs, {"other/repo#7", "acme/app#8"}, label)
        for url in ("<https://github.com/other/repo/pull/7>", "http://github.com/other/repo/pull/7"):
            refs = set()
            project._pr_refs(f"[#7, Fix it]({url})", "acme/app", refs)
            self.assertEqual(refs, {"other/repo#7"}, url)

    def test_a_project_without_a_queue_or_an_issue_column_reads_and_ticks_the_same(self):
        old = STATUS.split("## Queue")[0] + "## Decisions" + STATUS.split("## Decisions")[1]
        old = old.replace(" | Issue |\n|---|---|---|---|---|---|---|", " |\n|---|---|---|---|---|---|") \
            .replace(" | [DEV-1](https://linear.app/a/issue/DEV-1) |", " |").replace(" | report | — |", " | report |") \
            .replace(" | launched |  |", " | launched |")
        ticked = self.run_project("tick")
        self.write(old)
        data = self.status()
        self.assertEqual((data["queue"], data["queue_unread"]), (None, None))
        self.assertEqual(self.units(data)["build"]["prs"][0]["checks"], {"pass": 1, "pending": 2})
        self.assertIsNone(self.units(data)["build"]["issue"])
        self.assertEqual(self.run_project("tick"), ticked)

    def test_no_live_reads_neither_t3_nor_gh_and_leaves_each_live_field_out(self):
        data = self.status("--no-live")
        self.assertEqual((self.calls("t3"), self.calls("gh")), ([], []))
        self.assertEqual(self.units(data)["build"], {
            "worker": "build", "thread": "t3-thread://v2/env/w1", "state": "running", "issue":
            "[DEV-1](https://linear.app/a/issue/DEV-1)", "waits_on": None,
            "prs": [{"ref": "?#12", "name": "#12", "url": None}]})  # a bare #N beside other#5: T3's link places it live

    def test_a_project_with_no_workers_decisions_or_phases_reads_empty(self):
        self.write("# ◆ bare\n\nCoordinator: <t3-thread://v2/env/lead> · Checkout: {checkout}\n\n## Goal\n\nShip.\n")
        self.assertEqual(self.status(), {"project": "bare", "goal": "Ship.", "queue": None, "queue_unread": None,
                                         "groups": [], "unread_rows": [], "decisions": [], "phases": []})

    def test_html_bakes_the_data_into_one_element_that_round_trips_and_no_text_escapes_it(self):
        hostile = "</div></script><script>alert(1)</script> <!-- <script> x \\u003c/div> \\ \x01"
        self.write(**{"the user's go": hostile, "CSV first.": "<img src=x onerror=alert(1)>"})
        self.prs["acme/app#12"]["title"] = "</script><b>x</b>"
        data = self.status()
        page = self.run_project("status", "--html")
        pasted = re.sub(r"\\u([0-9a-fA-F]{4})", lambda match: chr(int(match.group(1), 16)), page)  # html_render's `html`
        self.assertEqual(pasted, page)  # no \uXXXX left for the copy to turn back
        self.assertEqual(self.page_data(page), self.lean(data))
        before, rest = page.split('<div id="status-data" hidden>')
        text, after = rest.split("</div>", 1)
        self.assertNotRegex(text, r"[<>\\]")  # the data can't open or close a tag, nor hold an escape
        self.assertNotRegex(before + after, r"(?i)alert\(1\)|<b>|<img|<(script|link)[^>]+src=|innerHTML")
        self.assertIn("function draw(data, root", page)

if __name__ == "__main__":
    unittest.main()
