"""Tests for lib/hookset.py: every manifest entry carries an id, tags, and a {{kit}}
command; select() applies the preset's tags, then requires, then enable and disable, then
hosts, in manifest order; a config shaped like the maintainer's selects today's whole
manifest but its trial hooks (plan check 1); render() groups by event and matcher; and drift() compares only the
hooks addystack installs."""
from __future__ import annotations

import dataclasses, json, os, pathlib, shlex, shutil, subprocess, sys, tempfile, unittest, unittest.mock

KIT = pathlib.Path(__file__).resolve().parent.parent / "skills" / "primitive" / "addystack"
sys.path[:0] = [str(KIT / "lib"), str(KIT / "hooks")]
import config  # noqa: E402
import hookset  # noqa: E402

MANIFEST = json.loads((KIT / "hooks" / "manifest.json").read_text())
# Any file serves as replies.rules for selection; this one is in every checkout of the kit.
RULES = KIT / "SKILL.md"
TAGS = {"safety", "workflow", "replies", "machine", "trial"}


def resolve(text, kit=KIT):
    """The Resolved value of a user config, for the kit at kit."""
    with tempfile.TemporaryDirectory() as folder:
        user = pathlib.Path(folder, "addystack.jsonc")
        user.write_text(text)
        layers = config.load_layers(user)
        assert not config.validate(layers), config.validate(layers)
        return config.merge(layers, kit)


def ids(entries):
    return [entry.id for entry in entries]


def manifest_ids(runtime, tags=TAGS, host="darwin"):
    return [e["id"] for e in MANIFEST[runtime]
            if set(e["tags"]) & tags and (not e.get("hosts") or host in e["hosts"])]


class Manifest(unittest.TestCase):
    def test_each_entry_has_an_id_tags_and_a_kit_command(self):
        defaults = resolve("{}")
        for runtime, entries in MANIFEST.items():
            for entry in entries:
                with self.subTest(runtime=runtime, id=entry.get("id")):
                    self.assertRegex(entry["id"], r"^[a-z0-9-]+$")
                    self.assertTrue(entry["tags"] and set(entry["tags"]) <= TAGS)
                    script = entry["command"].split()[0]
                    self.assertTrue(script.startswith("{{kit}}/hooks/"))
                    self.assertTrue((KIT / script.removeprefix("{{kit}}/")).is_file())
                    if "requires" in entry:
                        # A path the kit's defaults hold, so it names a real Resolved key.
                        value = defaults
                        for key in entry["requires"].partition("=")[0].split("."):
                            value = value[key]

    def test_an_id_names_one_script_in_a_runtime(self):
        for runtime, entries in MANIFEST.items():
            scripts = {}
            for entry in entries:
                scripts.setdefault(entry["id"], set()).add(entry["command"].split()[0])
            for name, found in scripts.items():
                with self.subTest(runtime=runtime, id=name):
                    self.assertEqual(len(found), 1)


# githooks(5)'s hook names. Git runs a config hook only on one of these, and says nothing
# about an event it doesn't know.
GITHOOKS = {"applypatch-msg", "pre-applypatch", "post-applypatch", "pre-commit", "pre-merge-commit",
            "prepare-commit-msg", "commit-msg", "post-commit", "pre-rebase", "post-checkout", "post-merge",
            "pre-push", "pre-receive", "update", "proc-receive", "post-receive", "post-update",
            "reference-transaction", "push-to-checkout", "pre-auto-gc", "post-rewrite", "sendemail-validate",
            "fsmonitor-watchman", "p4-changelist", "p4-prepare-changelist", "p4-post-changelist", "p4-pre-submit",
            "post-index-change"}


class GitRows(unittest.TestCase):
    def test_each_git_rows_id_and_event_is_unique_and_its_event_a_githooks_name(self):
        rows = MANIFEST["git"]
        self.assertTrue(rows)
        pairs = [(row["id"], row["event"]) for row in rows]
        self.assertEqual(len(pairs), len(set(pairs)), pairs)
        for row in rows:
            with self.subTest(id=row["id"], event=row["event"]):
                self.assertIn(row["event"], GITHOOKS)
                self.assertFalse({"matcher", "timeout", "onFailure"} & set(row))

    def test_recommended_selects_each_event_with_the_kit_filled_in_whichever_hosts_are_on(self):
        for text in ("{}", '{ "hosts": { "claude": false, "codex": false } }'):
            resolved = resolve(text)
            kit = hookset._kit(resolved)
            with self.subTest(config=text):
                self.assertEqual(hookset.git_hooks(resolved, "linux"), [
                    hookset.GitHook("git-identity", "pre-commit", f"{kit}/hooks/git-identity.py pre-commit"),
                    hookset.GitHook("git-identity", "pre-push", f"{kit}/hooks/git-identity.py pre-push"),
                    hookset.GitHook("approval-reminder", "pre-push", f"{kit}/hooks/approval-reminder.py pre-push")])

    def test_disable_turns_off_every_event_of_an_id(self):
        self.assertEqual([hook.id for hook in hookset.git_hooks(resolve('{ "hooks": { "disable": ["git-identity"] } }'))],
                         ["approval-reminder"])

    def test_a_git_row_is_selected_as_a_hosts_is(self):
        rows = [{"id": "trial", "tags": ["trial"], "event": "pre-commit", "command": "{{kit}}/hooks/t.py"},
                {"id": "rules", "tags": ["safety"], "requires": "replies.rules", "event": "pre-push",
                 "command": "{{kit}}/hooks/r.py"},
                {"id": "mac", "tags": ["safety"], "hosts": ["darwin"], "event": "post-commit",
                 "command": "{{kit}}/hooks/m.py"}]
        with tempfile.TemporaryDirectory() as folder:
            manifest = pathlib.Path(folder, "manifest.json")
            manifest.write_text(json.dumps({**MANIFEST, "git": rows}))
            with unittest.mock.patch.object(hookset, "MANIFEST", manifest):
                def selected(text, host):
                    return [hook.id for hook in hookset.git_hooks(resolve(text), host)]
                self.assertEqual(selected("{}", "darwin"), ["mac"])
                self.assertEqual(selected("{}", "linux"), [])
                self.assertEqual(selected(json.dumps({"hooks": {"enable": ["trial"]}, "replies": {"rules": str(RULES)}}),
                                          "darwin"), ["trial", "rules", "mac"])


class Select(unittest.TestCase):
    def test_recommended_selects_the_safety_and_workflow_hooks(self):
        resolved = resolve("{}")
        for runtime in hookset.RUNTIMES:
            with self.subTest(runtime=runtime):
                self.assertEqual(ids(hookset.select(resolved, runtime, "darwin")),
                                 manifest_ids(runtime, {"safety", "workflow"}))

    def test_a_config_like_the_maintainers_selects_the_whole_manifest(self):
        """Check 1's hook half: preset all with the turn block on selects every manifest
        entry but a trial one, which only an enable by id selects, in order, with only
        `{{kit}}` filled in."""
        resolved = resolve(json.dumps({"hooks": {"preset": "all"},
                                       "replies": {"style": "reply-shape", "rules": str(RULES),
                                                   "turnBlock": True}}))
        kit = hookset._kit(resolved)
        for runtime in hookset.RUNTIMES:
            for host in ("darwin", "linux"):
                with self.subTest(runtime=runtime, host=host):
                    want = [(e["id"], e["event"], e["matcher"], e["command"].replace("{{kit}}", kit), e["timeout"],
                             e.get("onFailure")) for e in MANIFEST[runtime]
                            if (not e.get("hosts") or host in e["hosts"]) and "trial" not in e["tags"]]
                    got = [(e.id, e.event, e.matcher, e.command, e.timeout, e.onFailure)
                           for e in hookset.select(resolved, runtime, host)]
                    self.assertEqual(got, want)

    def test_reply_hooks_follow_their_preferences(self):
        """D11: a reply hook whose preference is off isn't selected, even when enabled."""
        cases = [({"style": "own"}, []),
                 ({"style": "reply-shape"}, ["reply-shape-context"]),
                 ({"style": "own", "rules": str(RULES)}, ["reply-rules"]),
                 ({"style": "reply-shape", "rules": str(RULES)}, ["reply-shape-context", "reply-rules"])]
        for replies, want in cases:
            resolved = resolve(json.dumps({"hooks": {"preset": "all", "enable": ["reply-shape-context", "reply-rules"]},
                                           "replies": replies}))
            for runtime in hookset.RUNTIMES:
                with self.subTest(replies=replies, runtime=runtime):
                    got = [i for i in ids(hookset.select(resolved, runtime, "darwin"))
                           if i in ("reply-shape-context", "reply-rules")]
                    self.assertEqual(got, want)

    def test_the_coordinator_hands_off_gate_installs_only_when_enabled(self):
        """It's opt-in, a trial hook: neither preset selects it, and an enable by id does."""
        for preset in ("recommended", "all"):
            with self.subTest(preset=preset):
                resolved = resolve(json.dumps({"hooks": {"preset": preset}}))
                self.assertNotIn("coordinator-hands-off-gate", ids(hookset.select(resolved, "claude", "linux")))
        resolved = resolve('{ "hooks": { "enable": ["coordinator-hands-off-gate"] } }')
        for host in ("darwin", "linux"):
            with self.subTest(host=host):
                self.assertIn("coordinator-hands-off-gate", ids(hookset.select(resolved, "claude", host)))
        self.assertNotIn("coordinator-hands-off-gate", ids(hookset.select(resolved, "codex", "linux")))

    def test_enable_and_disable_by_id(self):
        resolved = resolve('{ "hooks": { "enable": ["skills-checkout-check"], "disable": ["stack-gate"] } }')
        for runtime in hookset.RUNTIMES:
            with self.subTest(runtime=runtime):
                selected = ids(hookset.select(resolved, runtime, "darwin"))
                self.assertIn("skills-checkout-check", selected)
                self.assertNotIn("stack-gate", selected)
                self.assertNotIn("keychain-home-guard", selected)

    def test_the_locked_gates_are_the_three_merge_safety_hooks(self):
        # Every row of a locked id is locked, so no host or event of one can be turned off.
        locked = {entry["id"] for rows in MANIFEST.values() for entry in rows if entry.get("locked")}
        self.assertEqual(locked, {"merge-gate", "verdict-stamp", "ready-gate"})
        for runtime, rows in MANIFEST.items():
            for entry in rows:
                if entry["id"] in locked:
                    self.assertIs(entry.get("locked"), True, (runtime, entry["command"]))

    def test_disable_cant_turn_a_locked_gate_off(self):
        gates = '["merge-gate", "verdict-stamp", "ready-gate", "git-identity", "approval-reminder", "stack-gate"]'
        resolved = resolve('{ "hooks": { "preset": "recommended", "disable": ' + gates + ' } }')
        self.assertEqual(hookset.ignored_disables(resolved), ["merge-gate", "verdict-stamp", "ready-gate"])
        for runtime in hookset.RUNTIMES:
            with self.subTest(runtime=runtime):
                selected = ids(hookset.select(resolved, runtime, "linux"))
                wanted = {"merge-gate", "ready-gate"} | ({"verdict-stamp"} if runtime == "claude" else set())
                self.assertEqual(wanted - set(selected), set())
                self.assertNotIn("stack-gate", selected)
        # The git hooks are safety hooks too, but the user's preference holds.
        self.assertEqual(hookset.git_hooks(resolved, "linux"), [])
        self.assertEqual(hookset.ignored_disables(resolve("{}")), [])

    def test_a_t3_merge_runs_merge_gate_last_in_each_runtime(self):
        # Last, so adding it leaves every earlier hook's position, which Codex trusts by.
        for runtime in hookset.RUNTIMES:
            with self.subTest(runtime=runtime):
                last = hookset.select(resolve("{}"), runtime, "linux")[-1]
                self.assertEqual((last.id, last.command.split("/")[-1]), ("merge-gate", "merge-gate.py --t3"))
                for name in ("mcp__t3-code__pull_request_merge", "mcp__t3_code__pull_request_merge",
                             "mcp__t3_code_direct__pull_request_merge"):
                    self.assertRegex(name, f"^(?:{last.matcher})$")
                self.assertNotRegex("mcp__t3-code__pull_request_merged", f"^(?:{last.matcher})$")

    def test_hosts_apply_last(self):
        resolved = resolve('{ "hooks": { "preset": "all" } }')
        self.assertIn("keychain-home-guard", ids(hookset.select(resolved, "claude", "darwin")))
        for host in ("linux", "sandbox"):
            self.assertNotIn("keychain-home-guard", ids(hookset.select(resolved, "claude", host)))

    def test_kit_is_under_home_absolute_elsewhere_and_quoted_when_it_must_be(self):
        with tempfile.TemporaryDirectory() as home, unittest.mock.patch.dict(os.environ, {"HOME": home}):
            inside = pathlib.Path(home, "kit")
            self.assertEqual(hookset._kit({"kit": str(inside)}), "~/kit")
            self.assertEqual(hookset._kit({"kit": "/opt/addystack"}), "/opt/addystack")
            spaced = hookset._kit({"kit": f"{home}/my kit"})
            self.assertEqual(shlex.split(f"{spaced}/hooks/x.py"), [f"{home}/my kit/hooks/x.py"])


class Render(unittest.TestCase):
    def test_groups_consecutive_matchers_within_each_event(self):
        entry = lambda id_, event, matcher: hookset.HookEntry(id_, event, matcher, f"/k/{id_}.py", 10, None)
        hooks = hookset.render([entry("a", "PreToolUse", "Bash"), entry("b", "PreToolUse", "Bash"),
                                entry("c", "PreToolUse", "Write"), entry("d", "Stop", None),
                                hookset.HookEntry("e", "PreToolUse", "Write", "/k/e.py", 60, "block")])
        self.assertEqual(hooks, {
            "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "/k/a.py", "timeout": 10},
                                                        {"type": "command", "command": "/k/b.py", "timeout": 10}]},
                           {"matcher": "Write", "hooks": [
                               {"type": "command", "command": "/k/c.py", "timeout": 10},
                               {"type": "command", "command": "/k/e.py", "timeout": 60, "onFailure": "block"}]}],
            "Stop": [{"hooks": [{"type": "command", "command": "/k/d.py", "timeout": 10}]}]})


class Merge(unittest.TestCase):
    """hookset.merge: the selected hooks replace the ones owned() names, in their place."""

    @staticmethod
    def hook(command):
        return {"type": "command", "command": command, "timeout": 10}

    def entry(self, id_, event="Stop", matcher=None):
        return hookset.HookEntry(id_, event, matcher, f"/kit/{id_}.py", 10, None)

    def merge(self, document, entries, ours=("/kit/old.py", "/kit/a.py", "/kit/b.py", "/kit/c.py")):
        return hookset.merge(document, entries, lambda event, command: command in ours, keep_places=True)

    @staticmethod
    def places(document, event="PreToolUse"):
        """Each hook's (group, index), by its command: where Codex keys its trust."""
        return {hook["command"]: (g, i) for g, group in enumerate(document["hooks"][event])
                for i, hook in enumerate(group["hooks"])}

    def test_keeps_every_other_key_and_hook_in_order(self):
        mine = {"matcher": "Bash", "hooks": [self.hook("~/bin/mine.sh")]}
        merged = self.merge({"model": "opus", "hooks": {"PreToolUse": [mine]}, "env": {}},
                            [self.entry("a", "PreToolUse", "Bash"), self.entry("b")])
        self.assertEqual(list(merged), ["model", "hooks", "env"])
        self.assertEqual(merged["hooks"], {"PreToolUse": [mine, {"matcher": "Bash", "hooks": [self.hook("/kit/a.py")]}],
                                           "Stop": [{"hooks": [self.hook("/kit/b.py")]}]})

    def test_a_hook_no_longer_selected_goes_and_an_emptied_group_and_event_go_with_it(self):
        merged = self.merge({"hooks": {"Stop": [{"hooks": [self.hook("/kit/old.py")]}],
                                       "PreToolUse": [{"hooks": [self.hook("/kit/old.py"), self.hook("~/mine.sh")]}]}},
                            [])
        self.assertEqual(merged["hooks"], {"PreToolUse": [{"hooks": [self.hook("~/mine.sh")]}]})

    def test_selected_hooks_take_the_place_of_the_first_one_removed(self):
        first, last = {"hooks": [self.hook("~/first.sh")]}, {"hooks": [self.hook("~/last.sh")]}
        merged = self.merge({"hooks": {"Stop": [first, {"hooks": [self.hook("/kit/old.py")]}, last]}},
                            [self.entry("a"), self.entry("b")])
        self.assertEqual(merged["hooks"]["Stop"], [first, {"hooks": [self.hook("/kit/a.py"), self.hook("/kit/b.py")]},
                                                   last])

    def test_a_group_an_update_adds_goes_after_a_users_group_that_followed_the_kits(self):
        # Codex review round 2: the T3 merge row moved a user's hook down a group, and Codex
        # keys trust by position, so that hook went untrusted.
        mine = {"matcher": "Bash", "hooks": [self.hook("~/mine.sh")]}
        old = {"matcher": "Bash", "hooks": [self.hook("/kit/a.py")]}
        merged = self.merge({"hooks": {"PreToolUse": [old, mine]}},
                            [self.entry("a", "PreToolUse", "Bash"), self.entry("b", "PreToolUse", "mcp__x")])
        self.assertEqual(merged["hooks"]["PreToolUse"],
                         [old, mine, {"matcher": "mcp__x", "hooks": [self.hook("/kit/b.py")]}])
        self.assertEqual(self.merge(merged, [self.entry("a", "PreToolUse", "Bash")])["hooks"]["PreToolUse"],
                         [old, mine])

    def test_a_users_hook_in_a_kit_group_keeps_its_place(self):
        # Codex review round 3: a user's hook after the kit's in one group moved down two
        # groups when the T3 merge row was added, and Codex keys trust by group and index.
        mixed = {"matcher": "Bash", "hooks": [self.hook("/kit/a.py"), self.hook("/kit/b.py"), self.hook("~/mine.sh")]}
        merged = self.merge({"hooks": {"PreToolUse": [mixed]}},
                            [self.entry("a", "PreToolUse", "Bash"), self.entry("b", "PreToolUse", "Bash"),
                             self.entry("c", "PreToolUse", "mcp__x")])
        self.assertEqual(merged["hooks"]["PreToolUse"], [mixed, {"matcher": "mcp__x", "hooks": [self.hook("/kit/c.py")]}])

    def test_a_restored_hook_goes_last_and_moves_no_users_hook(self):
        # Kit owner's review of #225: a gate back from hooks.disable took the first kit slot,
        # every kit hook after it shifted one, a group went, and the user's hook moved up.
        bash, other = "Bash", "mcp__x"
        old = {"PreToolUse": [{"matcher": bash, "hooks": [self.hook("/kit/b.py")]},
                              {"matcher": other, "hooks": [self.hook("/kit/c.py")]},
                              {"matcher": bash, "hooks": [self.hook("~/mine.sh")]}]}
        merged = self.merge({"hooks": old}, [self.entry("a", "PreToolUse", bash), self.entry("b", "PreToolUse", bash),
                                             self.entry("c", "PreToolUse", other)])
        self.assertEqual(merged["hooks"]["PreToolUse"],
                         [*old["PreToolUse"], {"matcher": bash, "hooks": [self.hook("/kit/a.py")]}])

    def test_upgrading_with_a_disabled_gate_keeps_a_users_codex_hook_in_place(self):
        # The kit owner's repro: Codex, preset all, merge-gate in hooks.disable on main, so
        # main's install had neither merge-gate row, and a user's Bash hook after the kit's.
        resolved = resolve('{"hooks": {"preset": "all", "disable": ["merge-gate"]}, "replies": {"style": "reply-shape"}}')
        selected = hookset.select(resolved, "codex", host="linux")
        self.assertIn("merge-gate", ids(selected))
        on_main = [entry for entry in selected if entry.id != "merge-gate"]
        mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": "~/bin/my-hook.sh", "timeout": 10}]}
        owned = hookset.owner(resolved)
        before = hookset.merge({}, on_main, owned, keep_places=True)
        before["hooks"]["PreToolUse"].append(mine)
        after = hookset.merge(before, selected, owned, keep_places=True)
        # Codex trusts by (group, index): every hook installed before, the user's too, keeps its place.
        self.assertLessEqual(self.places(before).items(), self.places(after).items())
        self.assertEqual(set(self.places(after)) - set(self.places(before)),
                         {entry.command for entry in selected if entry.id == "merge-gate"})
        self.assertEqual(hookset.merge(after, selected, owned, keep_places=True), after)

    def test_a_lone_hook_whose_matcher_changed_keeps_its_place(self):
        # Kit owner's review of #233: named-links-check's new matcher dropped its group and
        # appended a new one, so the hooks after it moved up and lost Codex's trust.
        old = {"PreToolUse": [{"matcher": "Bash", "hooks": [self.hook("/kit/a.py")]},
                              {"matcher": "mcp__x", "hooks": [self.hook("/kit/b.py")]},
                              {"matcher": "Bash", "hooks": [self.hook("~/mine.sh")]}]}
        merged = self.merge({"hooks": old}, [self.entry("a", "PreToolUse", "Bash|mcp__y"),
                                             self.entry("b", "PreToolUse", "mcp__x")])
        self.assertEqual(merged["hooks"]["PreToolUse"],
                         [{"matcher": "Bash|mcp__y", "hooks": [self.hook("/kit/a.py")]}, *old["PreToolUse"][1:]])

    def test_a_hook_sharing_its_group_leaves_the_groups_matcher_alone(self):
        shared = {"matcher": "Bash", "hooks": [self.hook("/kit/a.py"), self.hook("~/mine.sh")]}
        merged = self.merge({"hooks": {"PreToolUse": [shared]}}, [self.entry("a", "PreToolUse", "Bash|mcp__y")])
        self.assertEqual(merged["hooks"]["PreToolUse"],
                         [{"matcher": "Bash", "hooks": [self.hook("~/mine.sh")]},
                          {"matcher": "Bash|mcp__y", "hooks": [self.hook("/kit/a.py")]}])

    def test_upgrading_named_links_checks_matcher_keeps_every_codex_hook_in_place(self):
        # The kit owner's repro on #233: preset all, reply-shape replies, a user's hook after
        # the kit's, and named-links-check's matcher before Linear's renamed tools. Codex's
        # review of the fix: the installed command may be absolute, or from a kit that moved.
        resolved = resolve('{"hooks": {"preset": "all"}, "replies": {"style": "reply-shape"}}')
        selected = hookset.select(resolved, "codex", host="linux")
        [named] = [entry for entry in selected if entry.id == "named-links-check"]
        old_matcher = ("Bash|mcp__t3-code__(pull_request_(create|update|respond|review)|comment_on_issue)"
                       "|mcp__.*[Ll]inear.*__save_(issue|comment|project)|mcp__executor(-.+)?__call")
        kit = os.path.dirname(os.path.dirname(named.command.split()[0]))
        home = os.path.dirname(kit)
        commands = {"as installed": named.command,
                    "written with ~": "~/" + os.path.relpath(named.command, home),
                    "from a kit that moved": named.command.replace(kit, "/old/kit", 1),
                    "through an older install's link": None}
        mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": "~/bin/my-hook.sh", "timeout": 10}]}
        # Codex review round 3: a link named otherwise, which _ours reads by its target.
        links = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, links)
        os.symlink(named.command.split()[0], os.path.join(links, "links.py"))
        commands["through an older install's link"] = os.path.join(links, "links.py")
        for variant, command in commands.items():
            with self.subTest(variant), unittest.mock.patch.dict(os.environ, {"HOME": home}):
                on_main = [dataclasses.replace(entry, matcher=old_matcher, command=command)
                           if entry is named else entry for entry in selected]
                owned = hookset.owner(resolved, [(entry.event, entry.command) for entry in on_main])
                before = hookset.merge({}, on_main, owned, keep_places=True)
                before["hooks"]["PreToolUse"].append(mine)
                after = hookset.merge(before, selected, owned, keep_places=True)
                # Codex trusts by (group, index): every hook, the user's too, keeps its place.
                was, now = self.places(before), self.places(after)
                self.assertEqual(now, {named.command if key == command else key: place for key, place in was.items()})
                group, _ = now[named.command]
                self.assertEqual(after["hooks"]["PreToolUse"][group]["matcher"], named.matcher)
                self.assertEqual(hookset.merge(after, selected, owned, keep_places=True), after)

    def test_without_keep_places_the_kits_hooks_go_in_manifest_order_where_the_first_was(self):
        # Claude Code doesn't trust a hook by its place, so a restored gate goes back in
        # manifest order, and doctor's order check holds.
        first, mine = {"hooks": [self.hook("~/first.sh")]}, {"hooks": [self.hook("~/mine.sh")]}
        old = {"Stop": [first, {"hooks": [self.hook("/kit/b.py")]}, mine]}
        merged = hookset.merge({"hooks": old}, [self.entry("a"), self.entry("b")],
                               lambda event, command: command.startswith("/kit/"), keep_places=False)
        self.assertEqual(merged["hooks"]["Stop"],
                         [first, {"hooks": [self.hook("/kit/a.py"), self.hook("/kit/b.py")]}, mine])

    def test_merging_twice_changes_nothing(self):
        once = self.merge({"hooks": {"Stop": [{"hooks": [self.hook("~/mine.sh")]}]}}, [self.entry("a")])
        self.assertEqual(self.merge(once, [self.entry("a")]), once)

    def test_a_document_without_hooks_gets_none_when_nothing_is_selected(self):
        self.assertEqual(self.merge({"model": "opus"}, []), {"model": "opus"})

    def test_owner_names_recorded_hooks_and_the_kits_but_not_a_users(self):
        resolved = resolve("{}")
        owned = hookset.owner(resolved, [("Stop", "/old/kit/hooks/x.py")])
        self.assertTrue(owned("Stop", "/old/kit/hooks/x.py"))
        self.assertFalse(owned("PreToolUse", "/old/kit/hooks/x.py"))
        self.assertTrue(owned("Stop", f"{resolved['kit']}/hooks/merge-gate.py"))
        self.assertTrue(owned("Stop", f"{hookset._kit(resolved)}/hooks/merge-gate.py"))
        self.assertTrue(owned("SessionStart", f"{resolved['kit']}/hooks/reply-shape-context.py --rules"))
        self.assertFalse(owned("Stop", "/opt/my-hooks/merge-gate.py"))

    def test_owner_names_a_retired_kit_hook_without_a_ledger_entry(self):
        # Codex review of the UI cards' removal: settings kept running the deleted reply-card.py.
        resolved = resolve("{}")
        owned = hookset.owner(resolved)
        self.assertTrue(owned("PreToolUse", f"{resolved['kit']}/hooks/reply-card.py"))
        self.assertTrue(owned("PreToolUse", f"{hookset._kit(resolved)}/hooks/reply-card.py"))
        self.assertFalse(owned("PreToolUse", "/opt/my-hooks/reply-card.py"))
        stale = {"hooks": {"PreToolUse": [{"matcher": "mcp__t3-code__html_render", "hooks": [
            {"type": "command", "command": f"{hookset._kit(resolved)}/hooks/reply-card.py", "timeout": 10}]}]}}
        merged = hookset.merge(stale, hookset.select(resolved, "claude"), owned, keep_places=False)
        self.assertNotIn("reply-card.py", json.dumps(merged))
        self.assertFalse((KIT / "hooks" / "reply-card.py").exists())
        # Codex review, round 2: a kit path with a space renders quoted, and a moved kit left its old path.
        spaced = dict(resolved, kit="/opt/my kit")
        self.assertTrue(hookset.owner(spaced)("PreToolUse", f"{hookset._kit(spaced)}/hooks/reply-card.py"))
        self.assertIn("'", hookset._kit(spaced))
        moved = hookset.owner(resolved, moved=["/old/kit"])
        self.assertTrue(moved("PreToolUse", "/old/kit/hooks/reply-card.py"))
        self.assertFalse(moved("PreToolUse", "/old/kit/hooks/my-personal-hook.sh"))

    def test_every_retired_kit_hook_is_drift_and_an_install_removes_it(self):
        # Codex review of r165: settings kept running the deleted hooks, and drift said nothing.
        removed = {"bash-rewrite.py", "no-foreground-waits.py", "ssh-signing-blocked.py", "unparsed-bash-rewrite.py",
                   "bug-route.py", "coordinator-light.py", "existing_work.py", "gh-stack-only.py",
                   "require-writing-for-agents.py", "t3-children-only.py", "thread-titles.py",
                   "bare_references.py", "coordinator_queue.py", "pr_watch.py", "reply_budget.py",
                   "routine_stop.py", "upload_handoff.py", "push-gate.py"}
        self.assertLessEqual(removed, set(hookset.RETIRED))
        resolved = resolve("{}")
        owned = hookset.owner(resolved)
        for name in hookset.RETIRED:
            with self.subTest(name=name):
                command = f"{hookset._kit(resolved)}/hooks/{name}"
                self.assertEqual((KIT / "hooks" / name).exists(), name in hookset.STUBS)
                self.assertTrue(owned("Stop", command))
                stale = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": command, "timeout": 10}]}]}}
                self.assertNotIn(name, json.dumps(hookset.merge(stale, hookset.select(resolved, "claude"), owned,
                                                                       keep_places=False)))

    def test_a_stub_lets_every_call_through(self):
        # Settings from before an install still run it, and a missing file would deny each call.
        for name in hookset.STUBS:
            with self.subTest(name=name):
                self.assertIn(name, hookset.RETIRED)
                payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}})
                done = subprocess.run([str(KIT / "hooks" / name)], input=payload, capture_output=True, text=True)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

    def test_owner_doesnt_name_a_users_hook_on_a_kit_script_no_manifest_entry_runs(self):
        resolved = resolve("{}")
        owned = hookset.owner(resolved)
        self.assertFalse(owned("PreToolUse", f"{resolved['kit']}/hooks/my-personal-hook.sh"))
        self.assertFalse(owned("Stop", f"{resolved['kit']}/hooks/merge-gate.py --my-flag"))


class Drift(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.settings = pathlib.Path(folder.name, "settings.json")
        self.resolved = resolve(json.dumps({"hooks": {"preset": "all"}, "replies": {"rules": str(RULES)}}))
        self.hooks = hookset.render(hookset.select(self.resolved, "claude"))

    def drift(self):
        self.settings.write_text(json.dumps({"hooks": self.hooks}))
        return hookset.drift(self.resolved, "claude", self.settings)

    def test_the_rendered_selection_has_no_drift(self):
        self.assertEqual(self.drift(), [])

    def test_a_users_own_hook_isnt_compared(self):
        self.hooks.setdefault("Stop", []).append({"hooks": [{"type": "command", "command": "~/bin/my-hook.sh"}]})
        self.assertEqual(self.drift(), [])

    def test_a_users_hook_sharing_a_kit_scripts_name_isnt_compared(self):
        self.hooks.setdefault("Stop", []).append({"hooks": [{"type": "command", "command": "/opt/my-hooks/merge-gate.py"}]})
        self.assertEqual(self.drift(), [])

    def test_a_users_hook_on_a_kit_script_no_manifest_entry_runs_isnt_compared(self):
        self.hooks.setdefault("Stop", []).append({"hooks": [{"type": "command",
                                              "command": f"{self.resolved['kit']}/hooks/my-personal-hook.sh"}]})
        self.assertEqual(self.drift(), [])

    def test_a_retired_kit_hook_left_in_the_settings_is_extra(self):
        command = f"{hookset._kit(self.resolved)}/hooks/reply-card.py"
        self.hooks["PreToolUse"].append({"matcher": "mcp__t3-code__html_render",
                                         "hooks": [{"type": "command", "command": command, "timeout": 10}]})
        self.assertEqual(self.drift(), [f"claude: extra PreToolUse {command}"])

    def test_a_regular_file_in_an_older_link_folder_is_the_users(self):
        with tempfile.TemporaryDirectory() as legacy:
            mine = pathlib.Path(legacy, "merge-gate.py")
            mine.write_text("#!/bin/sh\n")
            self.hooks.setdefault("Stop", []).append({"hooks": [{"type": "command", "command": str(mine)}]})
            with unittest.mock.patch.object(hookset, "_legacy_dirs", lambda: (legacy,)):
                self.assertEqual(self.drift(), [])

    def test_an_older_link_to_a_kit_script_is_ours_even_under_another_name(self):
        with tempfile.TemporaryDirectory() as legacy:
            link = pathlib.Path(legacy, "session-start.sh")
            link.symlink_to(KIT / "hooks" / "reply-shape-context.py")
            self.hooks.setdefault("SessionStart", []).append({"hooks": [{"type": "command", "command": str(link)}]})
            with unittest.mock.patch.object(hookset, "_legacy_dirs", lambda: (legacy,)):
                drift = self.drift()
        self.assertEqual(drift, [f"claude: extra SessionStart {link}"])

    def test_a_missing_selected_hook_is_drift(self):
        dropped = self.hooks["SessionStart"][0]["hooks"].pop()
        self.assertEqual(self.drift(), [f"claude: missing SessionStart {dropped['command']}"])

    def test_a_hook_the_config_no_longer_selects_is_extra(self):
        self.resolved["replies"]["rules"] = None
        self.assertEqual(self.drift(), [f"claude: extra SessionStart {hookset._kit(self.resolved)}/hooks/"
                                        "reply-shape-context.py --rules"])


class ClaudeConfigDir(unittest.TestCase):
    """Claude Code's settings and the older installs' link folder are in the folder
    CLAUDE_CONFIG_DIR names, looked up on each call."""

    def test_claudes_settings_and_older_link_folder_follow_claude_config_dir(self):
        with tempfile.TemporaryDirectory() as folder, \
                unittest.mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": folder}):
            self.assertEqual(hookset.settings_path("claude"), pathlib.Path(folder, "settings.json"))
            link = pathlib.Path(folder, "hooks", "merge-gate.py")
            link.parent.mkdir()
            link.symlink_to(KIT / "hooks" / "merge-gate.py")
            self.assertTrue(hookset._ours(str(link), MANIFEST, "~/kit"))

    def test_an_older_link_in_dot_claude_stays_ours_under_claude_config_dir(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as folder, \
                unittest.mock.patch.dict(os.environ, {"HOME": home, "CLAUDE_CONFIG_DIR": folder}):
            link = pathlib.Path(home, ".claude", "hooks", "merge-gate.py")
            link.parent.mkdir(parents=True)
            link.symlink_to(KIT / "hooks" / "merge-gate.py")
            self.assertTrue(hookset._ours("~/.claude/hooks/merge-gate.py", MANIFEST, "~/kit"))


if __name__ == "__main__":
    unittest.main()
