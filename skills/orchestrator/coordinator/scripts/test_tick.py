"""project.py tick and tick.sh against fake `t3` and `gh` on PATH, which serve thread and PR
state from JSON files and record each `t3 thread send`. The rule under test: a change T3
doesn't tell the coordinator wakes it once, and an unchanged project wakes nothing.
Run: python3 -m unittest discover -s coordinator/scripts"""
import json, os, pathlib, re, subprocess, sys, tempfile, time, unittest, unittest.mock

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE / "project.py"

PROJECT = """# ◆ export

Coordinator: <t3-thread://v2/env/lead> · Checkout: {checkout} (on `main`) · Mode: personal

## Goal

Ship the export.
Proof: #12 merged.
Follow-ups: none

## Workers

| Worker | Thread | Branch or PR | State | Waits on | Last side effect |
|---|---|---|---|---|---|
| build | <t3-thread://v2/env/w1> · task t1 | `export` · #12 | running | #12 ← review | pushed abc |
| probe | <t3-thread://v2/env/w2> · task t2 | — | done | — | report |
| remote | <t3-thread://v2/other/w3> · task t3 | — | {remote} | — | launched |

## Listening

- Heartbeat: {heartbeat}
- Startup: none
- Watches: #12 (build), acme/app#7 (the user)
"""

FAKE_T3 = r"""#!/usr/bin/env python3
import json, os, sys
fake = os.environ["FAKE"]
if sys.argv[1:3] == ["thread", "show"]:
    with open(f"{fake}/t3-calls.jsonl", "a") as out:
        out.write(json.dumps(sys.argv[1:]) + "\n")
    threads = json.load(open(f"{fake}/threads.json"))
    if sys.argv[3] not in threads:
        sys.exit("Thread is no longer available.")
    print(json.dumps({"thread": threads[sys.argv[3]], "messages": []}))
elif sys.argv[1:3] == ["thread", "send"]:
    with open(f"{fake}/sent.jsonl", "a") as out:
        out.write(json.dumps({"to": sys.argv[3], "message": sys.stdin.read()}) + "\n")
    if os.environ.get("SEND_ERR"):
        print(os.environ["SEND_ERR"].replace("<id>", sys.argv[3]), file=sys.stderr)
    sys.exit(int(os.environ.get("SEND_CODE", "0")))
"""

FAKE_GH = r"""#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
if args[:2] == ["api", "user"]:  # the login gh runs as
    print(os.environ.get("GH_USER", "me"))
    sys.exit(0)
repo = args[args.index("-R") + 1]
prs = json.load(open(os.environ["FAKE"] + "/prs.json"))
key = f"{repo}#{args[2]}"
with open(os.environ["FAKE"] + "/gh-calls.jsonl", "a") as out:
    out.write(json.dumps({"key": key, "command": args[1]}) + "\n")
if args[1] == "checks":  # checks.json: {ref: [exit code, [{bucket}…]]}; with --json, gh exits 0 while any is pending
    path = os.environ["FAKE"] + "/checks.json"
    checks = json.load(open(path)) if os.path.exists(path) else {}
    if key not in checks:
        sys.exit("no checks reported on the 'export' branch")
    print(json.dumps(checks[key][1]))
    sys.exit(checks[key][0])
if key not in prs:
    sys.exit("no pull requests found")
pr = {"headRefOid": "c0ffee1234", "author": {"login": "me"}, "reviewRequests": [], **prs[key]}  # a head that never moves, unless a test sets one
print(json.dumps({field: pr[field] for field in args[args.index("--json") + 1].split(",")}))
"""


def thread(status="running", runs=1, items=10, asked=0, **more):
    return {"status": status, "runCount": runs, "itemCount": items, "pendingRequestCount": asked, **more}


class Tick(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.root)])
        self.fake, self.dir = self.root / "fake", self.root / "orchestrate" / "export"
        (self.fake / "bin").mkdir(parents=True)
        (self.fake / "userdata").mkdir()
        (self.fake / "userdata" / "environment-id").write_text("env\n")  # this machine's, as T3 writes it
        self.dir.mkdir(parents=True)
        for name, body in [("t3", FAKE_T3), ("gh", FAKE_GH)]:
            (self.fake / "bin" / name).write_text(body)
            (self.fake / "bin" / name).chmod(0o755)
        self.checkout = self.root / "check out"  # a space, as a real path may have
        subprocess.run(["git", "init", "-q", str(self.checkout)], check=True)
        subprocess.run(["git", "-C", str(self.checkout), "remote", "add", "origin", "git@github.com:acme/app.git"], check=True)
        self.write_project()
        self.threads = {"lead": thread("completed", 40), "w1": thread()}
        self.prs = {"acme/app#12": {"state": "OPEN", "isDraft": True}, "acme/app#7": {"state": "OPEN", "isDraft": False}}

    def write_project(self, heartbeat="tick", remote="done", rows=None):
        text = PROJECT.format(checkout=self.checkout, heartbeat=heartbeat, remote=remote)
        for old, new in (rows or {}).items():
            text = text.replace(old, new)
        (self.dir / "project.md").write_text(text)

    def tick(self, *args, code=0, send_code=0, send_err=""):
        (self.fake / "threads.json").write_text(json.dumps(self.threads))
        (self.fake / "prs.json").write_text(json.dumps(self.prs))
        env = {**os.environ, "FAKE": str(self.fake), "SEND_CODE": str(send_code), "SEND_ERR": send_err,
               "T3CODE_HOME": str(self.fake),
               "PATH": f"{self.fake / 'bin'}:{os.environ['PATH']}"}
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.dir), "tick", *args],
                                capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def sent(self):
        path = self.fake / "sent.jsonl"
        messages = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        path.unlink(missing_ok=True)
        return messages

    def state(self):
        return json.loads((self.dir / "tick.json").read_text())

    def age(self, seconds):
        """Moves every saved time back, as if the last tick ran `seconds` ago."""
        state = self.state()
        for saved in [*state["threads"].values(), *state.get("drafts", {}).values()]:
            saved["since"] -= seconds
        state["sent"] = {key: at - seconds for key, at in state["sent"].items()}
        (self.dir / "tick.json").write_text(json.dumps(state))

    def test_an_unchanged_project_wakes_nothing(self):
        for _ in range(3):
            self.tick("--send")
        self.assertEqual(self.sent(), [])

    def test_a_stopped_worker_wakes_the_coordinator_once_its_row_is_stale_for_a_tick(self):
        self.tick("--send")
        self.threads["w1"] = thread("failed", 1, 12)
        self.tick("--send")
        self.assertEqual(self.sent(), [], "a just-stopped thread waits a tick for T3's own delivery")
        self.tick("--send")
        [sent] = self.sent()
        self.assertEqual(sent["to"], "lead")
        self.assertTrue(sent["message"].startswith('<coordinator-tick project="export">\n'), sent["message"])
        self.assertIn("- build: its thread stopped (failed) while its row says running\n", sent["message"])
        self.assertIn(f"Read {self.dir / 'project.md'} and handle", sent["message"], "a fresh session finds the folder")
        self.tick("--send")
        self.assertEqual(self.sent(), [], "sent once an hour, not each tick")
        self.age(3600)
        self.tick("--send")
        self.assertEqual(len(self.sent()), 1, "still unfixed an hour later, so it repeats")

    def test_a_stopped_worker_whose_row_the_coordinator_fixed_wakes_nothing(self):
        self.tick("--send")
        self.threads["w1"] = thread("completed", 1, 12)
        self.tick("--send")
        self.write_project(rows={"| `export` · #12 | running |": "| `export` · #12 | done |"})
        self.tick("--send")
        self.assertEqual(self.sent(), [])

    def test_a_worker_with_no_new_item_for_an_hour_is_stalled(self):
        self.tick("--send")
        self.age(3000)
        self.tick("--send")
        self.assertEqual(self.sent(), [])
        self.age(700)
        self.tick("--send")
        [sent] = self.sent()
        self.assertIn("- build: no new thread item in 61 min\n", sent["message"])
        self.threads["w1"] = thread(items=11)
        self.tick("--send")
        self.assertEqual(self.sent(), [], "a new item ends the stall")

    def test_a_waiting_worker_whose_task_makes_no_new_item_for_half_an_hour_is_stalled(self):
        # The 13:42Z tick of a real stall: waiting 38 min on its own build-slot loop, and nothing sent.
        task = {"taskId": "b1", "kind": "command", "description": "/tmp/checks.sh > /tmp/checks.out\nsecond line",
                "awaited": True}
        server = {"taskId": "b0", "kind": "command", "description": "dev server"}  # listed, but holds nothing
        self.threads["w1"] = thread("waiting", 11, 363, pendingBackgroundTasks=[server, task])
        self.tick("--send")
        self.age(1700)
        self.tick("--send")
        self.assertEqual(self.sent(), [])
        self.age(580)
        self.tick("--send")
        [sent] = self.sent()
        self.assertIn("- build: no new thread item in 38 min while it waits on `/tmp/checks.sh > /tmp/checks.out`: if "
                      "that can't end, send it what to stop and its next step\n", sent["message"])
        self.threads["w1"] = thread("running", 12, 364)
        self.tick("--send")
        self.assertEqual(self.sent(), [], "a new item ends the stall")
        self.age(2280)
        self.tick("--send")
        self.assertEqual(self.sent(), [], "a running thread still gets the hour")

    def test_a_waiting_thread_with_nothing_listed_is_timed_like_any_waiting_thread(self):
        self.threads["w1"] = thread("waiting")
        self.tick("--send")
        self.age(1700)
        self.tick("--send")
        self.assertEqual(self.sent(), [])
        self.age(120)
        self.tick("--send")
        [sent] = self.sent()
        self.assertIn("- build: no new thread item in 30 min\n", sent["message"], "no task to name")

    def test_a_running_thread_never_waits_on_a_task(self):
        task = {"taskId": "b1", "kind": "command", "description": "dev server"}
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3660))
        self.threads["w1"] = thread("running", 1, 11, updatedAt=stamp, pendingBackgroundTasks=[task])
        self.tick("--send")
        [sent] = self.sent()
        self.assertIn("- build: no new thread item in 61 min\n", sent["message"])

    def test_a_question_the_row_doesnt_show_wakes_it(self):
        self.tick("--send")
        self.threads["w1"] = thread("waiting", asked=1)
        self.tick("--send")
        self.tick("--send")
        [sent] = self.sent()
        self.assertIn("- build: its thread waits on 1 question(s) its row doesn't show\n", sent["message"])

    def test_a_pr_that_merges_or_turns_ready_wakes_it_once(self):
        self.write_project(rows={"- Watches: #12 (build), acme/app#7 (the user)": "- Watches: acme/app#7 (the user)"})
        self.tick("--send")
        self.prs["acme/app#12"] = {"state": "MERGED", "isDraft": False}
        self.prs["acme/app#7"] = {"state": "OPEN", "isDraft": True}
        self.tick("--send")
        [sent] = self.sent()
        self.assertIn("- acme/app#12: merged", sent["message"])
        self.assertIn("- acme/app#7: turned draft\n", sent["message"])
        self.tick("--send")
        self.assertEqual(self.sent(), [])

    def test_a_push_to_a_pr_is_no_pr_event(self):
        self.tick("--send")
        self.prs["acme/app#12"]["headRefOid"] = "d00d"
        self.tick("--send")
        self.assertEqual(self.sent(), [])
        self.assertEqual(self.state()["prs"]["acme/app#12"], ["OPEN", True], "tick.json keeps [state, draft]")

    def test_a_draft_idle_for_30_min_that_no_wait_names_is_flagged(self):
        # Nov 25-27, 2026: a row held two repos' PRs with one Waits on, so two drafts that needed nothing
        # sat for two days behind another PR's blocker.
        self.write_project(rows={"| `export` · #12 | running | #12 ← review |":
                                 "| #20 · #21 · #31 | waiting | #21 ← acme/tools#138 |"})
        for n in (20, 21, 31):
            self.prs[f"acme/app#{n}"] = {"state": "OPEN", "isDraft": True, "headRefOid": f"{n}aaaaaaaa"}
        self.prs["acme/tools#138"] = {"state": "OPEN", "isDraft": False}
        self.tick("--send")
        self.age(1700)
        self.tick("--send")
        self.assertEqual(self.sent(), [], "under 30 min at one head")
        self.age(200)
        self.tick("--send")
        [sent] = self.sent()
        for n in (20, 31):
            self.assertIn(f"- acme/app#{n}: a draft at {n}aaaaa for 31 min, and its row's Waits on names nothing it "
                          f"waits for: mark it ready, or write `acme/app#{n} ← <what it waits on>`\n", sent["message"])
        self.assertNotIn("acme/app#21", sent["message"])
        self.assertNotIn("acme/app#12:", sent["message"], "a PR only Watches names isn't a Worker draft")
        self.write_project(rows={"| `export` · #12 | running | #12 ← review |": "| #20 · #21 · #31 | waiting | "
                                 "#21 ← acme/tools#138; #20 ← sandbox tests; #31 ← review |"})
        self.age(3600)
        self.tick("--send")
        self.assertEqual(self.sent(), [], "a named wait silences it")

    def test_a_one_pr_rows_free_text_wait_names_its_pr(self):
        # Nov 30, 2026: three one-PR rows, such as one waiting on "the user's go on queue 12", got hourly idle lines.
        self.write_project(rows={"| running | #12 ← review |": "| waiting | the user's go on queue 12 |"})
        self.tick("--send")
        self.age(1900)
        self.tick("--send")
        self.assertEqual(self.sent(), [])
        self.write_project(rows={"| running | #12 ← review |": "| waiting | none |"})
        self.age(3600)
        self.tick("--send")
        self.assertIn("- acme/app#12: a draft at", self.sent()[0]["message"], "a wait of `none` names nothing")
        self.write_project(rows={"| `export` · #12 | running | #12 ← review |": "| #12 · #13 | waiting | the user's go |"})
        self.prs["acme/app#13"] = {"state": "OPEN", "isDraft": True, "headRefOid": "13aaaaaaa"}
        self.tick("--send")
        self.age(3600)  # #12's line repeats hourly
        self.tick("--send")
        message = "".join(m["message"] for m in self.sent())
        for n in (12, 13):
            self.assertIn(f"- acme/app#{n}: a draft at", message, "a two-PR row's free text names neither")

    def test_a_draft_someone_else_opened_is_not_idle(self):
        # Nov 30, 2026: a review worker's row told the coordinator to mark the teammate's draft it reviews ready.
        self.write_project(rows={"| running | #12 ← review |": "| waiting | — |"})
        self.prs["acme/app#12"]["author"] = {"login": "teammate"}
        self.tick("--send")
        self.age(1900)
        self.tick("--send")
        self.assertEqual(self.sent(), [])

    def test_another_row_listing_the_pr_keeps_its_named_wait(self):
        row = "| <t3-thread://v2/env/w1> · task t1 | #21 | {} | {} | pushed abc |"
        self.write_project(rows={"| build | <t3-thread://v2/env/w1> · task t1 | `export` · #12 | running | #12 ← review | pushed abc |":
                                 "| build " + row.format("waiting", "#21 ← acme/tools#138") + "\n| review " + row.format("waiting", "—")})
        self.prs["acme/app#21"] = {"state": "OPEN", "isDraft": True, "headRefOid": "21aaaaaaa"}
        self.prs["acme/tools#138"] = {"state": "OPEN", "isDraft": False}
        self.tick("--send")
        self.age(1900)
        self.tick("--send")
        self.assertEqual(self.sent(), [], "the build row's wait names #21 for every row")

    def test_a_push_or_leaving_draft_restarts_the_draft_clock_and_a_failed_read_keeps_it(self):
        self.write_project(rows={"| running | #12 ← review |": "| waiting | — |"})
        self.tick("--send")
        self.age(1900)
        self.prs["acme/app#12"]["headRefOid"] = "d00d"
        self.tick("--send")
        self.assertEqual(self.sent(), [], "a push restarts the clock")
        self.age(1900)
        self.tick("--send")
        self.assertIn("- acme/app#12: a draft at d00d for 31 min", self.sent()[0]["message"])
        self.prs["acme/app#12"]["isDraft"] = False
        self.tick("--send")
        self.assertEqual(self.state()["drafts"], {}, "a ready PR leaves the draft clocks")
        self.prs["acme/app#12"]["isDraft"] = True
        self.tick("--send")
        self.assertEqual([m["message"].count("- acme/app#12: a draft") for m in self.sent()], [0, 0])
        self.age(1900)
        del self.prs["acme/app#12"]
        self.tick("--send")
        self.assertEqual(self.sent(), [], "no finding on a stale look")
        self.prs["acme/app#12"] = {"state": "OPEN", "isDraft": True, "headRefOid": "d00d"}
        self.tick("--send")
        self.assertIn("- acme/app#12: a draft at d00d for 31 min", self.sent()[0]["message"], "the clock survived")

    def test_a_wait_on_a_pr_that_merged_or_closed_is_flagged(self):
        self.write_project(rows={"| `export` · #12 | running | #12 ← review |":
                                 "| #21 · #22 | waiting | #21 ← acme/tools#138; #22 ← acme/tools#139 |"})
        for n in (21, 22):
            self.prs[f"acme/app#{n}"] = {"state": "OPEN", "isDraft": True}
        for n in (138, 139):
            self.prs[f"acme/tools#{n}"] = {"state": "OPEN", "isDraft": False}
        self.tick("--send")
        self.assertEqual(self.sent(), [], "its blocker is still open")
        self.prs["acme/tools#138"]["state"] = "MERGED"
        self.prs["acme/tools#139"]["state"] = "CLOSED"
        self.tick("--send")
        [sent] = self.sent()
        self.assertIn("- acme/app#21 waits on acme/tools#138, which merged\n", sent["message"])
        self.assertIn("- acme/app#22 waits on acme/tools#139, which closed\n", sent["message"])
        self.assertNotIn("acme/tools#138", self.state()["prs"], "a blocker has no merge event of its own")
        self.prs["acme/app#21"]["state"] = "MERGED"
        self.age(3600)
        self.tick("--send")
        message = self.sent()[0]["message"]
        self.assertNotIn("acme/app#21 waits on", message, "a PR that's no longer open waits on nothing")
        self.assertIn("- acme/app#22 waits on acme/tools#139, which closed\n", message, "repeats hourly")
        saved = self.prs.pop("acme/app#22")  # closed meanwhile, but its read fails
        self.age(3600)
        self.tick("--send")
        self.assertNotIn("acme/app#22 waits on", "".join(m["message"] for m in self.sent()),
                         "a wait is judged on fresh reads only")
        self.prs["acme/app#22"] = saved

    def test_a_wait_names_its_pr_in_any_case(self):
        self.prs["acme/app#13"] = {"state": "OPEN", "isDraft": False}  # a second PR, so the row's free text names neither
        self.write_project(rows={"| `export` · #12 | running | #12 ← review |": "| `export` · #12 · #13 | running | acme/App#12 ← review |"})
        self.tick("--send")
        self.age(1900)
        self.tick("--send")
        self.assertEqual(self.sent(), [])

    def test_a_wait_two_rows_name_is_flagged_once(self):
        row = "| <t3-thread://v2/env/w1> · task t1 | #21 | waiting | #21 ← acme/tools#138 | pushed abc |"
        self.write_project(rows={"| build | <t3-thread://v2/env/w1> · task t1 | `export` · #12 | running | #12 ← review | pushed abc |":
                                 f"| build {row}\n| review {row}"})
        self.prs["acme/app#21"] = {"state": "OPEN", "isDraft": False}
        self.prs["acme/tools#138"] = {"state": "MERGED", "isDraft": False}
        self.tick("--send")
        self.assertEqual(self.sent()[0]["message"].count("waits on acme/tools#138"), 1)

    def test_an_unread_pr_keeps_its_idle_and_blocker_clocks(self):
        self.write_project(rows={"| `export` · #12 | running | #12 ← review |":
                                 "| #20 · #21 | waiting | #21 ← acme/tools#138 |"})
        for n in (20, 21):
            self.prs[f"acme/app#{n}"] = {"state": "OPEN", "isDraft": True, "headRefOid": f"{n}aaaaaaaa"}
        self.prs["acme/tools#138"] = {"state": "MERGED", "isDraft": False}
        self.tick("--send")
        self.age(1900)
        self.tick("--send")
        message = "".join(m["message"] for m in self.sent())
        self.assertIn("- acme/app#20: a draft at 20aaaaa", message)
        self.assertIn("- acme/app#21 waits on acme/tools#138, which merged", message)
        saved = {ref: self.prs.pop(ref) for ref in ("acme/app#20", "acme/tools#138")}
        self.age(600)
        self.tick("--send")
        self.prs.update(saved)
        self.age(600)
        self.tick("--send")
        self.assertEqual(self.sent(), [], "read again 20 min after the alert, so each waits for the hour")

    def test_an_unread_waiting_pr_keeps_its_blocker_clock(self):
        self.write_project(rows={"| `export` · #12 | running | #12 ← review |": "| #21 | waiting | #21 ← acme/tools#138 |"})
        self.prs["acme/app#21"] = {"state": "OPEN", "isDraft": False}
        self.prs["acme/tools#138"] = {"state": "MERGED", "isDraft": False}
        self.tick("--send")
        self.assertIn("- acme/app#21 waits on acme/tools#138, which merged", self.sent()[0]["message"])
        waiting = self.prs.pop("acme/app#21")
        self.age(600)
        self.tick("--send")
        self.prs["acme/app#21"] = waiting
        self.age(600)
        self.tick("--send")
        self.assertNotIn("waits on", "".join(m["message"] for m in self.sent()), "read again 20 min after the alert")

    def test_a_closed_pr_that_reopens_on_an_unread_blocker_is_judged_again(self):
        self.write_project(rows={"| `export` · #12 | running | #12 ← review |": "| #21 | waiting | #21 ← acme/tools#9 |"})
        self.prs["acme/app#21"] = {"state": "OPEN", "isDraft": False}
        self.prs["acme/tools#9"] = {"state": "CLOSED", "isDraft": False}
        self.tick("--send")
        self.assertIn("- acme/app#21 waits on acme/tools#9, which closed", self.sent()[0]["message"])
        self.prs["acme/app#21"]["state"] = "CLOSED"
        blocker = self.prs.pop("acme/tools#9")
        self.tick("--send")  # known closed, so the finding clears though its blocker is unread
        self.prs["acme/app#21"]["state"] = "OPEN"
        self.prs["acme/tools#9"] = blocker
        self.tick("--send")
        self.assertIn("- acme/app#21 waits on acme/tools#9, which closed", "".join(m["message"] for m in self.sent()))

    def test_an_open_pr_a_workers_thread_lists_that_nobody_watches_is_flagged_every_tick(self):
        # Dec 2, 2026: a worker opened #186, #189, and #191 between reports, and review comments on them woke
        # nobody for two hours; Nov 27, 2026: four PRs got reviews while Watches said none.
        def linked(repository, number, source="created"):
            return {"repository": repository, "number": number, "state": "open", "source": source}
        self.threads["w1"] = thread(pullRequests=[linked("acme/app", 30), linked("acme/app", 12),
                                                  linked("acme/app", 31, "agent"), linked("acme/app-sandbox", 5)])
        self.prs["acme/app#30"] = {"state": "OPEN", "isDraft": True}
        self.prs["acme/app#31"] = {"state": "MERGED", "isDraft": False}  # T3's state can be stale
        self.prs["acme/app-sandbox#5"] = {"state": "OPEN", "isDraft": False}
        self.tick("--send")
        [sent] = self.sent()
        self.assertIn("- build: its thread lists acme/app#30, which is open and isn't under Watches or on a row: "
                      "call `watch_pull_request` on it, then list it under Watches\n", sent["message"])
        for other in ("acme/app#12", "acme/app#31", "acme/app-sandbox#5"):  # watched, merged, a repo the project doesn't name
            self.assertNotIn(f"lists {other}", sent["message"])
        self.tick("--send")
        self.assertIn("lists acme/app#30", self.sent()[0]["message"], "it repeats each tick until watched")
        self.write_project(rows={"- Watches: #12 (build), acme/app#7 (the user)": "- Watches: #12 (build), acme/app#7, #30"})
        self.tick("--send")
        self.assertEqual(self.sent(), [])

    def test_a_watch_written_as_a_run_after_a_full_ref_counts(self):
        # Dec 2, 2026's real Watches line: `olivercederborg/addystack#186 · #189 · #191 (gate-load)`.
        self.threads["w1"] = thread(pullRequests=[{"repository": "acme/kit", "number": n, "state": "open",
                                                   "source": "created"} for n in (186, 189, 191)])
        for n in (186, 189, 191):
            self.prs[f"acme/kit#{n}"] = {"state": "OPEN", "isDraft": False}
        self.write_project(rows={"- Watches: #12 (build), acme/app#7 (the user)":
                                 "- Watches: #12 (build), acme/kit#186 · #189 · #191 (gate-load)"})
        self.tick("--send")
        self.assertEqual(self.sent(), [])

    def test_a_run_names_only_its_own_repos_prs_and_none_names_none(self):
        self.threads["w1"] = thread(pullRequests=[{"repository": repository, "number": 189, "state": "open",
                                                   "source": "created"} for repository in ("acme/app", "acme/kit")])
        for ref in ("acme/app#189", "acme/kit#189"):
            self.prs[ref] = {"state": "OPEN", "isDraft": False}
        for watches, flagged in (("acme/kit#186 · #189", ["acme/app#189"]),  # the run is acme/kit's, not the checkout's
                                 ("none (unwatched acme/kit#186 · #189)", ["acme/app#189", "acme/kit#189"])):
            with self.subTest(watches):
                self.write_project(rows={"- Watches: #12 (build), acme/app#7 (the user)": f"- Watches: {watches}"})
                self.tick("--send")
                message = "".join(m["message"] for m in self.sent())
                self.assertEqual(sorted(re.findall(r"lists (\S+),", message)), flagged)

    def test_watches_and_rows_read_as_the_tick_reads_them(self):
        def lists(*refs):
            self.threads["w1"] = thread(pullRequests=[{"repository": ref.split("#")[0], "number": int(ref.split("#")[1]),
                                                       "state": "open", "source": "created"} for ref in refs])
            for ref in refs:
                self.prs[ref] = {"state": "OPEN", "isDraft": False}
        cases = [  # (Watches, the build row's PR cell, PRs the thread lists, the ones flagged)
            ("#12, acme/kit#5", "kit #30", ["acme/kit#30", "acme/app#30"], ["acme/app#30"]),  # a repo's short name
            ("#12, acme/kit#186, #189", "#12", ["acme/kit#189", "acme/app#189"], ["acme/kit#189"]),  # a comma isn't a run
            ("#12, acme/kit#186 · #189–#191", "#12", ["acme/kit#189", "acme/kit#190", "acme/kit#191"], []),  # a range in a run
            ("#12, acme/kit#5, other/kit#6, kit#30", "#12", ["acme/kit#30"], []),  # two kits: kit#30 is the owner's, as the tick reads it
        ]
        for watches, cell, listed, flagged in cases:
            with self.subTest(watches=watches, cell=cell):
                lists(*listed)
                self.write_project(rows={"- Watches: #12 (build), acme/app#7 (the user)": f"- Watches: {watches}",
                                         "| `export` · #12 | running |": f"| {cell} | running |"})
                self.tick("--send")
                message = "".join(m["message"] for m in self.sent())
                self.assertEqual(sorted(re.findall(r"lists (\S+),", message)), sorted(flagged))
                if watches.startswith("#12, acme/kit#5,"):  # and with the origin written in another case
                    subprocess.run(["git", "-C", str(self.checkout), "remote", "set-url", "origin",
                                    "git@github.com:Acme/App.git"], check=True)
                    self.write_project(rows={"- Watches: #12 (build), acme/app#7 (the user)": "- Watches: #12, acme/kit#5",
                                             "| `export` · #12 | running |": "| kit #30 | running |"})
                    self.tick("--send")
                    self.assertNotIn("lists acme/kit#30", "".join(m["message"] for m in self.sent()))
                if flagged:
                    self.assertIn("or the tick repeats it.", message, "it repeats each tick, not hourly")

    def test_a_waiting_rows_thread_is_read_for_its_prs(self):
        self.write_project(rows={"| running | #12 ← review |": "| waiting | #12 ← review |"})
        self.threads["w1"] = thread("completed", pullRequests=[{"repository": "acme/app", "number": 30, "state": "open",
                                                                "source": "created"}])
        self.prs["acme/app#30"] = {"state": "OPEN", "isDraft": False}
        self.tick("--send")
        self.assertIn("- build: its thread lists acme/app#30", self.sent()[0]["message"])

    def test_a_finished_pr_left_under_watches_repeats_until_unwatched(self):
        self.prs["acme/app#7"] = {"state": "MERGED", "isDraft": False}
        self.tick("--send")
        self.assertIn("- acme/app#7: merged, and still under Watches\n", self.sent()[0]["message"],
                      "even one that merged before the tick first saw it")
        self.tick("--send")
        self.assertEqual(self.sent(), [])
        self.age(3600)
        self.threads["w1"] = thread(items=11)  # the worker is busy, so only the watch repeats
        self.tick("--send")
        self.assertEqual(len(self.sent()), 1)
        self.write_project(rows={"- Watches: #12 (build), acme/app#7 (the user)": "- Watches: #12 (build)"})
        self.age(3600)
        self.threads["w1"] = thread(items=12)
        self.tick("--send")
        self.assertEqual(self.sent(), [])

    def test_one_pr_written_two_ways_or_in_a_range_is_checked_once_each(self):
        self.write_project(rows={"- Watches: #12 (build), acme/app#7 (the user)": "- Watches: #12, acme/app#12, app#12, #20–#22"})
        for n in (20, 21, 22):
            self.prs[f"acme/app#{n}"] = {"state": "OPEN", "isDraft": False}
        self.tick("--send")
        self.assertEqual(sorted(self.state()["prs"]), ["acme/app#12", "acme/app#20", "acme/app#21", "acme/app#22"])

    def test_a_repo_ref_without_a_known_owner_is_flagged(self):
        subprocess.run(["git", "-C", str(self.checkout), "remote", "remove", "origin"], check=True)
        self.write_project(rows={"- Watches: #12 (build), acme/app#7 (the user)": "- Watches: skills#246"})
        self.tick("--send")
        self.assertIn("- skills#246: the tick can't tell its repo from the checkout's origin, so write it as owner/repo#N\n", self.sent()[0]["message"])

    def test_a_failed_read_keeps_the_stall_clock(self):
        self.tick("--send")
        self.age(3060)
        del self.threads["w1"]
        self.tick("--send")
        self.sent()
        self.threads["w1"] = thread()
        self.age(600)
        self.tick("--send")
        self.assertIn("- build: no new thread item in 61 min\n", self.sent()[0]["message"])

    def test_a_pr_number_without_a_checkout_origin_is_flagged(self):
        subprocess.run(["rm", "-rf", str(self.checkout)], check=True)
        self.tick("--send")
        message = self.sent()[0]["message"]
        self.assertIn("- #12: the tick can't tell its repo from the checkout's origin, so write it as owner/repo#N\n", message)
        self.assertNotIn("acme/app#7:", message, "a full owner/repo#N needs no checkout")

    def test_a_wait_ref_without_a_checkout_origin_is_flagged(self):
        subprocess.run(["rm", "-rf", str(self.checkout)], check=True)
        self.write_project(rows={"| `export` · #12 | running | #12 ← review |":
                                 "| acme/app#21 | waiting | #21 ← tools#138; discuss issue #42 |"})
        self.tick("--send")
        message = self.sent()[0]["message"]
        for ref in ("#21", "tools#138"):
            self.assertIn(f"- {ref}: the tick can't tell its repo from the checkout's origin, so write it as "
                          "owner/repo#N\n", message)
        self.assertNotIn("#42", message, "free text in Waits on names no PR the tick reads")

    def test_a_reopened_pr_says_so(self):
        self.tick("--send")
        self.prs["acme/app#12"] = {"state": "CLOSED", "isDraft": True}
        self.tick("--send")
        self.sent()
        self.prs["acme/app#12"] = {"state": "OPEN", "isDraft": True}
        self.tick("--send")
        self.assertIn("- acme/app#12: reopened\n", self.sent()[0]["message"])

    def test_a_metadata_update_doesnt_reset_the_stall_clock(self):
        stamp = lambda ago: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago))
        self.threads["w1"] = thread(updatedAt=stamp(600))
        self.tick("--send")
        self.age(3060)
        self.threads["w1"] = thread(updatedAt=stamp(0))  # a title change, no new item
        self.tick("--send")
        self.assertIn("- build: no new thread item in 61 min\n", self.sent()[0]["message"])

    def test_a_worker_on_another_machine_gets_an_hourly_reminder(self):
        self.write_project(remote="running")
        self.tick("--send")
        [sent] = self.sent()
        self.assertIn("- remote: its thread is on another machine, so read its status with `t3_thread_read` "
                      "and environmentId other\n", sent["message"])

    def test_a_running_row_with_no_thread_link_is_flagged(self):
        self.write_project(rows={"<t3-thread://v2/env/w1> · task t1": "task t1"})
        self.tick("--send")
        self.assertIn("- build: its row says running but has no thread link to check\n", self.sent()[0]["message"])

    def test_links_paths_and_refs_parse_as_coordinators_write_them(self):
        self.write_project(rows={"<t3-thread://v2/env/w1> · task t1": "[build](t3-thread://v2/env/w1) · task t1",
                                 "- Watches: #12 (build), acme/app#7 (the user)": "- Watches: #12 (build), app#7 and acme/app#7"})
        self.tick("--send")
        calls = [json.loads(line) for line in (self.fake / "gh-calls.jsonl").read_text().splitlines()]
        self.assertEqual(sorted({call["key"] for call in calls}), ["acme/app#12", "acme/app#7"],
                         "#12 resolved through the origin of a checkout path with a space")
        self.assertEqual(list(self.state()["threads"]), ["w1"])

    def test_a_watches_line_that_says_none_names_no_pr(self):
        self.write_project(rows={"- Watches: #12 (build), acme/app#7 (the user)": "- Watches: none (#7 unwatched at handback)"})
        self.tick("--send")
        self.assertEqual(list(self.state()["prs"]), ["acme/app#12"])

    def test_a_live_row_the_tick_cant_parse_is_flagged(self):
        self.write_project(rows={"| probe | <t3-thread://v2/env/w2> · task t2 | — | done | — | report |":
                                 "| probe | <t3-thread://v2/env/w2> | running (round 2) |"})
        self.tick("--send")
        self.assertIn("- probe: its row's cells don't match the Workers header", self.sent()[0]["message"])
        self.write_project(rows={"| probe | <t3-thread://v2/env/w2> · task t2 | — | done | — | report |":
                                 "| probe | <t3-thread://v2/env/w2> | done | was running fine |"})
        self.age(3600)
        self.threads["w1"] = thread(items=11)
        self.tick("--send")
        self.assertEqual(self.sent(), [], "a done row that mentions running isn't live")

    def test_nothing_is_sent_while_the_coordinator_runs_but_workers_are_still_timed(self):
        self.tick("--send")
        self.threads["lead"] = thread("running", 41)
        self.threads["w1"] = thread("failed", 1, 12)
        self.prs["acme/app#12"] = {"state": "MERGED", "isDraft": False}
        self.tick("--send")
        self.tick("--send")
        self.assertEqual(self.sent(), [])
        self.assertEqual(self.state()["prs"]["acme/app#12"], ["OPEN", True], "a PR waits for the coordinator's turn to end")
        self.threads["lead"] = thread("completed", 41)
        self.tick("--send")
        [sent] = self.sent()
        self.assertIn("- build: its thread stopped (failed)", sent["message"], "its stop was timed while it ran")
        self.assertIn("- acme/app#12: merged", sent["message"])

    def test_a_coordinator_whose_finished_turn_waits_on_its_workers_still_gets_news(self):
        child = {"taskId": "w1", "kind": "subagent", "description": "build"}
        self.threads["lead"] = thread("waiting", 41, pendingBackgroundTasks=[child])
        self.tick("--send")
        self.threads["w1"] = thread("failed", 1, 12)
        self.tick("--send")
        self.tick("--send")
        self.assertIn("- build: its thread stopped (failed)", self.sent()[0]["message"])

    def test_a_stall_is_timed_from_the_threads_last_update(self):
        hour_ago = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3660))
        self.threads["w1"] = thread(updatedAt=hour_ago)
        self.tick("--send")
        self.assertIn("- build: no new thread item in 61 min\n", self.sent()[0]["message"])

    def test_a_failed_send_keeps_the_state_so_the_next_tick_retries(self):
        self.tick("--send")
        self.prs["acme/app#12"] = {"state": "CLOSED", "isDraft": True}
        before = self.state()
        result = self.tick("--send", code=1, send_code=1)
        self.assertIn("t3 thread send failed", result.stderr)
        self.assertEqual(self.state(), before)
        self.sent()
        self.tick("--send")
        self.assertIn("- acme/app#12: closed", self.sent()[0]["message"])

    def calls(self):
        """The t3 and gh reads since the last call, and forgets them."""
        found = []
        for name in ("t3-calls.jsonl", "gh-calls.jsonl"):
            path = self.fake / name
            found += path.read_text().splitlines() if path.exists() else []
            path.unlink(missing_ok=True)
        return found

    # Dec 2 to 13, 2026: two copies of projects moved to another machine logged 893 refusals in this
    # shape, one per 10-minute tick, since a failed send keeps the news due.
    MOVED = "Unable to send to thread <id>: This thread moved to buildhost. Continue it there."

    def test_a_send_t3_refuses_as_moved_stops_this_copy_until_project_md_links_another_thread(self):
        self.tick("--send")
        self.threads["w1"] = thread("completed", 2)
        self.tick("--send")
        result = self.tick("--send", send_code=1, send_err=self.MOVED)
        self.assertEqual(len(self.sent()), 1)  # the one refused send
        self.assertRegex(result.stderr, r"^\S+Z tick: lead moved to buildhost, so this copy stops sending; set its "
                                        r"Heartbeat to none once that machine's copy ticks and watches its PRs\n$")
        self.assertEqual(self.state()["moved"]["thread"], "lead")
        self.assertEqual(self.state()["moved"]["to"], "buildhost")
        self.calls()
        for _ in range(3):  # each later tick reads, sends, and logs nothing
            result = self.tick("--send", send_code=1, send_err=self.MOVED)
            self.assertEqual((result.stderr, self.sent(), self.calls()), ("", [], []))
        self.assertEqual(self.tick().stdout, "its coordinator's thread moved to buildhost, so nothing here can reach "
                                             "it: once that machine's copy ticks and watches its PRs, set this "
                                             "copy's Heartbeat to none\n")
        # A Coordinator line that links another thread, such as a move back, ticks again.
        (self.dir / "project.md").write_text((self.dir / "project.md").read_text().replace("env/lead", "env/lead2"))
        self.threads["lead2"] = thread("completed", 1)
        self.tick("--send")
        self.tick("--send")
        self.assertEqual([sent["to"] for sent in self.sent()], ["lead2"])

    def test_a_tick_json_it_cant_read_is_kept_and_the_tick_fails(self):
        # Review r1: a read error other than a missing file isn't a fresh start, or the next save drops what
        # the tick last saw, and a PR that merged meanwhile is never news.
        self.tick("--send")
        before = (self.dir / "tick.json").read_text()
        (self.dir / "tick.json").chmod(0)
        self.addCleanup((self.dir / "tick.json").chmod, 0o644)
        self.prs["acme/app#12"] = {"state": "MERGED", "isDraft": False}
        self.assertIn("PermissionError", self.tick("--send", code=1).stderr)
        (self.dir / "tick.json").chmod(0o644)
        self.assertEqual((self.dir / "tick.json").read_text(), before)
        self.tick("--send")
        self.assertIn("- acme/app#12: merged", self.sent()[0]["message"])

    def test_a_transient_send_failure_keeps_retrying(self):
        # The real shapes the Mac's timer log holds besides the move: the server not running, or
        # not reachable. Neither is a move, so the news stays due.
        self.tick("--send")
        self.threads["w1"] = thread("completed", 2)
        self.tick("--send")
        for err in ("No running T3 Code server uses /Users/me/.t3. Start T3 Code, then retry.",
                    "Could not reach the T3 Code server at http://127.0.0.1:3773. fetch failed",
                    "Unable to send to thread <id>: This thread is archived."):
            self.assertIn("t3 thread send failed", self.tick("--send", code=1, send_code=1, send_err=err).stderr)
            self.assertNotIn("moved", self.state())
        self.sent()
        self.tick("--send")
        self.assertIn("build: its thread stopped", self.sent()[0]["message"])

    def test_a_proposed_or_failed_move_keeps_the_copy_ticking(self):
        # t3_thread_handoff answers `state: proposed`; until the import lands, or when it's declined or
        # fails, the source thread takes sends as before, so the copy here goes on covering the project.
        self.tick("--send")
        self.threads["w1"] = thread("completed", 2)
        self.tick("--send")
        self.tick("--send")
        self.assertEqual(len(self.sent()), 1)
        self.assertNotIn("moved", self.state())

    def test_the_status_page_counts_a_moved_copy_as_tick_off(self):
        sys.path.insert(0, str(HERE))
        import project
        with unittest.mock.patch.dict(os.environ, {"T3CODE_HOME": str(self.fake)}):
            self.assertTrue(project.snapshot(self.dir)["tickOn"])
            (self.dir / "tick.json").write_text(json.dumps({"moved": {"thread": "lead", "to": "buildhost", "at": 1}}))
            self.assertFalse(project.snapshot(self.dir)["tickOn"])

    def test_with_the_heartbeat_off_send_does_nothing(self):
        self.write_project(heartbeat="none", remote="running")
        self.tick("--send")
        self.assertEqual((self.sent(), (self.dir / "tick.json").exists()), ([], False))

    def test_a_dry_run_prints_without_sending_or_saving(self):
        self.write_project(remote="running")
        result = self.tick()
        self.assertIn("the tick timer hasn't run in 20 minutes", result.stdout)
        self.assertIn("- remote: its thread is on another machine", result.stdout)
        self.assertEqual((self.sent(), (self.dir / "tick.json").exists()), ([], False))

    def test_a_dry_run_from_the_running_coordinator_still_checks_and_warns(self):
        self.threads["lead"] = thread("running", 41)
        self.write_project(remote="running")
        result = self.tick()
        self.assertIn("the tick timer hasn't run in 20 minutes", result.stdout)
        self.assertIn("- remote: its thread is on another machine", result.stdout)

    def test_failed_reads_are_named_on_stderr(self):
        del self.prs["acme/app#12"]
        self.assertIn("tick: can't read PR acme/app#12", self.tick("--send").stderr)
        del self.threads["lead"]
        self.assertIn("tick: can't read the coordinator's thread", self.tick("--send", code=1).stderr)

    def test_a_failed_read_names_the_clis_reason_with_the_time(self):
        # The Mac's timer log held 158 bare "can't read" lines by Nov 25, 2026, with no time or cause.
        del self.threads["lead"]
        err = self.tick("--send", code=1).stderr
        self.assertRegex(err, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ tick: `t3 thread show lead` exited 1: "
                              r"Thread is no longer available\.\n")
        self.assertRegex(err, r"\n\S+Z tick: can't read the coordinator's thread")
        self.threads["lead"] = thread("completed", 40)
        del self.prs["acme/app#7"]  # review-loop r1: a PR read names gh's reason too
        self.assertRegex(self.tick("--send").stderr, r"\S+Z tick: `gh pr view 7 -R acme/app` exited 1: no pull requests found")

    def test_a_project_whose_coordinator_is_on_another_machine_is_left_to_that_machine(self):
        # Nov 23 to 26, 2026: a linked machine's timer logged "can't read the coordinator's thread" 410 times for
        # a copy of a Mac project, every 10 minutes, since its T3 can't read a Mac thread.
        (self.fake / "userdata" / "environment-id").write_text("linked\n")
        result = self.tick("--send")
        self.assertEqual((result.stderr, self.sent(), (self.dir / "tick.json").exists()), ("", [], False))
        self.assertEqual(self.tick().stdout, "its coordinator's thread is on environment env, not this machine's "
                                             "linked, so that machine's timer ticks it\n")
        (self.fake / "userdata" / "environment-id").unlink()  # unknown: ticks as before
        self.threads["w1"] = thread("completed", 2)
        self.tick("--send")
        self.tick("--send")
        self.assertEqual(len(self.sent()), 1)

    def test_tick_sh_ticks_each_project_and_stamps_its_run(self):
        other = self.dir.parent / "parked"
        other.mkdir()
        (other / "project.md").write_text((self.dir / "project.md").read_text().replace("Heartbeat: tick", "Heartbeat: none"))
        self.write_project(remote="running")
        (self.fake / "threads.json").write_text(json.dumps(self.threads))
        (self.fake / "prs.json").write_text(json.dumps(self.prs))
        env = {**os.environ, "FAKE": str(self.fake), "T3CODE_HOME": str(self.fake),
               "PATH": f"{self.fake / 'bin'}:{os.environ['PATH']}"}
        subprocess.run([str(HERE / "tick.sh"), str(self.dir.parent)], env=env, check=True)
        self.assertEqual([m["to"] for m in self.sent()], ["lead"])
        self.assertLess(time.time() - (self.dir.parent / ".tick").stat().st_mtime, 60)
        self.assertFalse((other / "tick.json").exists())


class Waits(unittest.TestCase):
    """project._waits on Waits on cells: only entries that name their PR count."""
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(HERE))
        import project
        cls.project = project

    def waits(self, cell, origin="acme/box"):
        return self.project._waits(cell, origin)

    def test_entries_split_at_semicolons_name_the_pr_that_waits(self):
        Wait = self.project.Wait
        self.assertEqual(self.waits("#21 ← acme/tools#138; #20 ← sandbox tests;box#31 ← review; #40–#41 ← #9"),
                         [Wait("acme/box#21", "acme/tools#138"), Wait("acme/box#20", None), Wait("acme/box#31", None),
                          Wait("acme/box#40", "acme/box#9"), Wait("acme/box#41", "acme/box#9")])

    def test_a_blocker_pull_is_one_pr_written_alone(self):
        cases = [("https://github.com/acme/tools/pull/9", "acme/tools#9"), ("#9", "acme/box#9"),
                 ("tools#9", "acme/tools#9"), ("acme/tools#9 and a review", None), ("tools #9", None),
                 ("#9 #10", None), ("acme/tools#9 (since 2026-11-27 10:00 UTC)", "acme/tools#9"),
                 ("[#9, Fix it](https://github.com/acme/tools/pull/9)", "acme/tools#9"),
                 ("acme/tools#9 since 10:00", "acme/tools#9"), ("<https://github.com/acme/tools/pull/9>", "acme/tools#9"),
                 ("`acme/tools#9`", "acme/tools#9"), ("acme/tools#9 (and a security review)", None),
                 ("acme/tools#9 (2 security reviews)", None), ("acme/tools#9 (10:00 UTC)", "acme/tools#9"),
                 ("acme/tools#9 since 2026-11-17 10:08", "acme/tools#9"), ("acme/tools#9 · 2026-11-29 10:00 UTC", "acme/tools#9"),
                 ("acme/tools#9 since 10:00 and a security review", None),
                 ("https://github.com/acme/tools/pull/9/files", "acme/tools#9"), ("acme/tools#9 (since Mon 30 Nov)", "acme/tools#9"), ("acme/tools#9 (Since 10:00)", "acme/tools#9"),
                 ("[#9, fix; ship ← it](https://github.com/acme/tools/pull/9)", "acme/tools#9")]
        for blocker, pull in cases:
            with self.subTest(blocker):
                self.assertEqual(self.waits(f"#5 ← {blocker}"), [self.project.Wait("acme/box#5", pull)])

    def test_a_pr_url_subpage_keeps_the_next_entry(self):
        Wait = self.project.Wait
        self.assertEqual(self.waits("#5 ← https://github.com/acme/tools/pull/9/files; #20 ← acme/tools#7"),
                         [Wait("acme/box#5", "acme/tools#9"), Wait("acme/box#20", "acme/tools#7")])

    def test_the_pr_that_waits_reads_through_links_and_code_spans(self):
        for pull in ("<https://github.com/acme/box/pull/5>", "`#5`", "[#5, Ship it](https://github.com/acme/box/pull/5)",
                     "[#5, fix; ship ← it](https://github.com/acme/box/pull/5)", "https://github.com/acme/box/pull/5/files"):
            with self.subTest(pull):
                self.assertEqual(self.waits(f"{pull} ← review"), [self.project.Wait("acme/box#5", None)])

    def test_every_other_entry_is_free_text(self):
        for cell in ["—", "#12 open", "the user's call on retries", "slot 2; worker review", "web #20 ← review",
                     " ← review", "#12 ←", "#12 ← —", "#12 ← (since 10:00)", "#12 ← none"]:
            with self.subTest(cell):
                self.assertEqual(self.waits(cell), [])
        self.assertEqual(self.waits("#5 ← tools#9", ""), [self.project.Wait("?#5", "?/tools#9")],
                         "with no origin, a PR keeps the `?` form the tick reports")


if __name__ == "__main__":
    unittest.main()
