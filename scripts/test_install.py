"""Tests for `addystack install` (plan D9, D10) in a scratch HOME: it merges the selected
hooks into each host's settings and keeps every other hook, removes only hooks it
installed earlier, moves hand-written CLAUDE.md and AGENTS.md text into global.md before
the first build, and --dry-run writes nothing; and plan check 9's local part, a fresh
user's install, init --yes, build, and doctor. On macOS it also sets up the agent memory
guard and, while coordinator.statusPage is on, the coordinator status page."""
from __future__ import annotations

import hashlib, http.client, json, os, pathlib, plistlib, shutil, socket, stat, subprocess, sys, time, unittest, unittest.mock
from pathlib import Path

from addystack_home import BIN, KIT, SKILLS, Home

sys.path[:0] = [str(KIT / "lib"), str(KIT / "hooks")]
import githooks, reconcile, sent_skills  # noqa: E402

UNRELATED = {"matcher": "Bash", "hooks": [{"type": "command", "command": "~/bin/my-guard.sh", "timeout": 5}]}


class Hooks(Home):
    def test_adds_the_selected_hooks_from_the_kit_and_keeps_an_unrelated_one(self):
        self.write(self.settings, json.dumps({"model": "opus", "hooks": {"PreToolUse": [UNRELATED]}}))
        self.ok("install")
        settings = self.json(self.settings)
        self.assertEqual(settings["model"], "opus")
        self.assertEqual(settings["hooks"]["PreToolUse"][0], UNRELATED)
        ours = [command for commands in self.commands(self.settings).values() for command in commands
                if command != "~/bin/my-guard.sh"]
        self.assertTrue(ours)
        self.assertTrue(all(command.startswith(f"{KIT}/hooks/") for command in ours), ours)
        self.assertTrue(self.codex_hooks.is_file())
        self.assertEqual(self.json(self.state / "installed.json")["version"], 1)

    def test_a_second_install_changes_no_hooks(self):
        self.ok("install")
        before = self.settings.read_text()
        self.assertNotIn("changed", self.ok("install").stdout)
        self.assertEqual(self.settings.read_text(), before)

    def test_removes_a_hook_it_installed_once_its_no_longer_selected(self):
        self.write(self.config, '{ "hooks": { "preset": "all" } }')
        self.write(self.settings, json.dumps({"hooks": {"SessionStart": [{"hooks": [UNRELATED["hooks"][0]]}]}}))
        self.ok("install")
        self.assertIn(f"{KIT}/hooks/skills-checkout-check.py", self.commands(self.settings)["SessionStart"])
        self.write(self.config, '{ "hooks": { "preset": "all", "disable": ["skills-checkout-check"] } }')
        out = self.ok("install").stdout
        self.assertIn(f"- SessionStart {KIT}/hooks/skills-checkout-check.py", out)
        self.assertNotIn(f"{KIT}/hooks/skills-checkout-check.py", self.commands(self.settings)["SessionStart"])
        self.assertEqual(self.commands(self.settings)["SessionStart"][0], "~/bin/my-guard.sh")

    def test_keeps_a_users_hook_on_a_kit_script_no_manifest_entry_runs(self):
        mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": f"{KIT}/hooks/my-personal-hook.sh"}]}
        self.write(self.settings, json.dumps({"hooks": {"PreToolUse": [mine]}}))
        out = self.ok("install").stdout
        self.assertEqual(self.json(self.settings)["hooks"]["PreToolUse"][0], mine)
        self.assertNotIn("my-personal-hook.sh", out)
        self.assertNotIn("my-personal-hook.sh", self.ok("doctor").stdout)

    def test_removes_a_hook_the_ledger_recorded_from_a_kit_that_moved(self):
        old = "/old/kit/hooks/merge-gate.py"
        self.write(self.settings, json.dumps({"hooks": {"PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": old}]}, UNRELATED]}}))
        self.write(self.state / "installed.json", json.dumps({"version": 1, "hooks": {"claude": [["PreToolUse", old]]}}))
        self.ok("install")
        commands = self.commands(self.settings)["PreToolUse"]
        self.assertNotIn(old, commands)
        self.assertIn("~/bin/my-guard.sh", commands)

    def test_re_points_hooks_rendered_for_the_kit_path_the_last_build_recorded(self):
        """A maintainer's kit checkout moved, and no install ever wrote a ledger: hooks that
        run a manifest script from the old kit's hooks folder are replaced, not doubled."""
        old, mine = "/old/kit/hooks/merge-gate.py", "/old/kit/hooks/my-personal-hook.sh"
        self.write(self.settings, json.dumps({"hooks": {"PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": old}]},
            {"matcher": "Bash", "hooks": [{"type": "command", "command": mine}]}, UNRELATED]}}))
        self.write(self.state / "resolved.json", json.dumps({"kit": "/old/kit"}))
        self.ok("install")
        commands = self.commands(self.settings)["PreToolUse"]
        self.assertNotIn(old, commands)
        self.assertIn(f"{KIT}/hooks/merge-gate.py", commands)
        self.assertEqual([c for c in commands if c.endswith("/merge-gate.py")], [f"{KIT}/hooks/merge-gate.py"])
        self.assertIn(mine, commands)
        self.assertIn("~/bin/my-guard.sh", commands)

    def test_a_disabled_host_gets_no_hooks_and_loses_the_ones_it_had(self):
        self.ok("install")
        self.write(self.config, '{ "hosts": { "codex": false } }')
        self.ok("install")
        self.assertEqual(self.json(self.codex_hooks), {"hooks": {}})
        self.assertNotIn("codex", self.json(self.state / "installed.json")["hooks"])

    def test_a_settings_file_that_isnt_json_stops_before_any_write(self):
        self.write(self.settings, "{ not json")
        self.write(self.claude_md, "My rules.\n")
        before = self.snapshot()
        result = self.cli("install")
        self.assertEqual(result.returncode, 1)
        self.assertIn("can't read", result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_each_replaced_file_keeps_its_mode(self):
        # Under a 022 umask a new file is 644; a private file the user made 600 stays 600.
        self.write(self.config, '{ "hosts": { "codex": false } }')
        self.write(self.config.parent / "global.md", "# Mine\n")
        self.write(self.settings, '{ "env": { "API_KEY": "secret" } }')
        self.write(self.claude_md, "# Personal\n\nPrivate rule.\n")
        self.write(self.state / "installed.json", "{}")
        files = [self.config, self.config.parent / "global.md", self.settings, self.claude_md,
                 self.state / "installed.json"]
        for path in files:
            path.chmod(0o600)
        umask = os.umask(0o022)
        try:
            self.ok("install")
        finally:
            os.umask(umask)
        self.assertIn("Private rule.", self.claude_md.read_text())
        self.assertEqual({str(path): oct(stat.S_IMODE(path.stat().st_mode)) for path in files},
                         {str(path): "0o600" for path in files})

    def test_an_invalid_config_stops_before_any_write(self):
        self.write(self.config, '{ "replies": { "style": "reply-shap" } }')
        before = self.snapshot()
        result = self.cli("install")
        self.assertEqual(result.returncode, 1)
        self.assertIn("replies.style", result.stderr)
        self.assertEqual(self.snapshot(), before)


class Instructions(Home):
    def global_md(self):
        return (self.config.parent / "global.md").read_text()

    def test_moves_hand_written_text_into_global_md_before_the_first_build(self):
        self.write(self.claude_md, "# Mine\n\n- Claude rule.\n")
        self.write(self.codex_md, "# Mine\n\n- Codex rule.\n")
        self.ok("install")
        self.assertEqual(self.global_md(), "# Mine\n\n- Claude rule.\n\n# Mine\n\n- Codex rule.\n")
        self.assertTrue(self.claude_md.read_text().startswith("<!-- Built by addystack build"))
        self.assertTrue(self.codex_md.read_text().startswith("<!-- Built by addystack build"))

    def test_moves_the_agents_files_text_when_that_host_is_on(self):
        agents_md = self.home / ".agents/AGENTS.md"
        self.write(self.config, '{ "hosts": { "agents": true } }')
        self.write(agents_md, "# Mine\n\n- Shared rule.\n")
        self.ok("install")
        self.assertIn("- Shared rule.", self.global_md())
        self.assertTrue(agents_md.read_text().startswith("<!-- Built by addystack build"))
        self.assertIn("- Shared rule.", agents_md.read_text())

    def test_without_a_config_the_build_carries_the_moved_text_now_and_later(self):
        self.write(self.claude_md, "# Claude\n\n- Answer in French.\n")
        self.write(self.codex_md, "# Codex\n\n- Run tests first.\n")
        self.ok("install")
        self.assertFalse(self.config.exists())
        for path in (self.claude_md, self.codex_md):
            self.assertIn("- Answer in French.", path.read_text())
            self.assertIn("- Run tests first.", path.read_text())
        self.ok("build", "--check")
        self.write(self.config.parent / "global.md", "# Claude\n\n- Answer in Swedish.\n")
        self.ok("build")
        self.assertIn("- Answer in Swedish.", self.claude_md.read_text())

    def test_the_same_text_in_both_files_moves_once_and_a_second_install_adds_nothing(self):
        self.write(self.claude_md, "Shared rule.\n")
        self.write(self.codex_md, "Shared rule.\n")
        self.ok("install")
        self.ok("install")
        self.assertEqual(self.global_md(), "Shared rule.\n")

    def test_appends_to_an_existing_global_md_under_a_heading_naming_the_source(self):
        self.write(self.config.parent / "global.md", "# Data\n\n- Kept.\n")
        self.write(self.claude_md, "Loose rule.\n")
        self.ok("install")
        self.assertEqual(self.global_md(), "# Data\n\n- Kept.\n\n# From ~/.claude/CLAUDE.md\n\nLoose rule.\n")

    def test_names_global_md_in_a_config_without_instructions_so_the_build_carries_it(self):
        self.write(self.config, '// mine\n{\n  "identity": { "name": "Sam" }\n}\n')
        self.write(self.claude_md, "# Mine\n\n- Kept rule.\n")
        self.ok("install")
        self.assertEqual(self.config.read_text(),
                         '// mine\n{\n  "instructions": "global.md",\n  "identity": { "name": "Sam" }\n}\n')
        self.assertIn("- Kept rule.", self.claude_md.read_text())

    def test_replaces_a_null_instructions(self):
        self.write(self.config, '{ "instructions": null }')
        self.write(self.codex_md, "Codex rule.\n")
        self.ok("install")
        self.assertEqual(self.config.read_text(), '{ "instructions": "global.md" }')
        self.assertIn("Codex rule.", self.codex_md.read_text())

    def test_replaces_the_real_null_instructions_not_one_in_a_comment_or_a_string(self):
        cases = {
            "comment": ('// Example: "instructions": null\n{"instructions":null, "hosts":{"codex":false}}\n',
                        '// Example: "instructions": null\n{"instructions":"global.md", "hosts":{"codex":false}}\n'),
            "string": ('{ "identity": { "name": "\\"instructions\\": null" },\n  /* "instructions": null */ '
                       '"instructions" /* here */ : null }',
                       '{ "identity": { "name": "\\"instructions\\": null" },\n  /* "instructions": null */ '
                       '"instructions" /* here */ : "global.md" }'),
        }
        for name, (before, after) in cases.items():
            with self.subTest(name):
                self.write(self.config, before)
                self.write(self.claude_md, "My original instruction.\n")
                self.ok("install")
                self.assertEqual(self.config.read_text(), after)
                self.assertIn("My original instruction.", self.claude_md.read_text())

    def test_appends_to_the_file_the_config_names(self):
        self.write(self.config, '{ "instructions": "mine.md" }')
        self.write(self.config.parent / "mine.md", "# Old\n")
        self.write(self.claude_md, "# New\n")
        self.ok("install")
        self.assertEqual((self.config.parent / "mine.md").read_text(), "# Old\n\n# New\n")
        self.assertFalse((self.config.parent / "global.md").exists())

    def test_a_host_file_it_cant_read_stops_before_any_write(self):
        def unreadable():
            self.write(self.claude_md, "Private rules.\n").chmod(0)
            self.addCleanup(self.claude_md.chmod, 0o644)

        cases = {"unreadable": unreadable,
                 "not UTF-8": lambda: self.claude_md.write_bytes(b"Private rules \xff\n")}
        for name, make in cases.items():
            with self.subTest(name):
                self.claude_md.parent.mkdir(parents=True, exist_ok=True)
                make()
                result = self.cli("install")
                self.assertEqual(result.returncode, 1)
                self.assertIn(f"can't read {self.claude_md}", result.stderr)
                self.claude_md.chmod(0o644)
                self.assertIn(b"Private rules", self.claude_md.read_bytes())
                for path in (self.config.parent, self.settings, self.codex_hooks, self.state):
                    self.assertFalse(path.exists(), path)

    def test_a_built_file_and_a_disabled_hosts_file_stay_where_they_are(self):
        self.write(self.config, '{ "hosts": { "codex": false } }')
        self.write(self.claude_md, "<!-- Built by scripts/build-global.py from global/shared.md. -->\nKit text.\n")
        self.write(self.codex_md, "Codex only.\n")
        self.ok("install")
        self.assertFalse((self.config.parent / "global.md").exists())
        self.assertEqual(self.codex_md.read_text(), "Codex only.\n")


class Agent(Home):
    """With the claude host enabled, install links ~/.claude/agents/work-verifier.md to
    verify-work's copy in Claude's skill folder, the only place npx skills add puts it."""

    def setUp(self):
        super().setUp()
        self.link = self.home / ".claude/agents/work-verifier.md"
        self.source = self.home / ".claude/skills/verify-work/agents/work-verifier.md"

    def test_links_a_missing_path_and_a_second_install_leaves_it(self):
        out = self.ok("install").stdout
        self.assertIn(f"changed {self.link} (agent)\n  links it to ~/.claude/skills/verify-work/agents/"
                      "work-verifier.md\n", out)
        self.assertEqual(os.readlink(self.link), str(self.source))
        self.assertIn("name: work-verifier", self.link.read_text())
        self.assertNotIn(str(self.link), self.ok("install").stdout)

    def test_replaces_a_link_to_the_old_repo_root_path(self):
        self.link.parent.mkdir(parents=True)
        self.link.symlink_to("/old/kit/agents/work-verifier.md")
        out = self.ok("install").stdout
        self.assertIn("links it to ~/.claude/skills/verify-work/agents/work-verifier.md, not "
                      "/old/kit/agents/work-verifier.md", out)
        self.assertEqual(os.readlink(self.link), str(self.source))

    def test_keeps_files_at_the_old_fixed_temporary_names(self):
        # Install once renamed through `.<name>.addystack-tmp`, deleting whatever was there.
        self.write(self.config, '{ "hosts": { "codex": false } }')
        self.write(self.settings, "{}")
        kept = [self.link.with_name(".work-verifier.md.addystack-tmp"),
                self.settings.with_name(f".{self.settings.name}.addystack-tmp")]
        for path in kept:
            self.write(path, "mine\n")
        self.ok("install")
        self.assertEqual(os.readlink(self.link), str(self.source))
        self.assertEqual([path.read_text() for path in kept], ["mine\n", "mine\n"])
        self.assertEqual(sorted(p.name for p in self.link.parent.iterdir()), sorted([self.link.name, kept[0].name]))

    def test_a_failed_write_or_link_leaves_no_temporary_file(self):
        # Renaming a file or link over a non-empty folder fails after the partial exists.
        folder = pathlib.Path(self.home, "target")
        self.write(folder / "kept", "mine\n")
        for replace in (lambda: reconcile._replace(folder, "text\n"), lambda: reconcile._link(folder, self.source)):
            with self.assertRaises(OSError):
                replace()
            self.assertEqual(sorted(p.name for p in self.home.iterdir() if "addystack-tmp" in p.name), [])
        self.assertEqual((folder / "kept").read_text(), "mine\n")

    def test_leaves_a_regular_file_and_reports_it(self):
        self.write(self.link, "my own agent\n")
        result = self.cli("install")
        self.assertIn(f"left {self.link} (agent)\n  a file addystack didn't link, left as is; move it aside",
                      result.stdout)
        self.assertFalse(self.link.is_symlink())
        self.assertEqual(self.link.read_text(), "my own agent\n")
        # Install still builds, and its doctor run names the file.
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("FAIL  agent: ~/.claude/agents/work-verifier.md isn't the work-verifier agent", result.stdout)
        self.assertTrue(self.claude_md.read_text().startswith("<!-- Built by addystack build"))

    def test_a_verify_work_without_the_agent_links_nothing_and_says_how_to_install_it(self):
        (self.home / ".claude/skills/verify-work").unlink()
        self.write(self.home / ".claude/skills/verify-work/SKILL.md", (SKILLS["verify-work"] / "SKILL.md").read_text())
        out = self.cli("install").stdout
        self.assertIn(f"left {self.link} (agent)\n  not linked: verify-work has no ~/.claude/skills/verify-work/agents/"
                      "work-verifier.md; run npx skills add <the addystack repo> -g -y -a claude-code --skill verify-work", out)
        self.assertFalse(os.path.lexists(self.link))

    def test_without_verify_work_for_claude_nothing_needs_the_agent(self):
        (self.home / ".claude/skills/verify-work").unlink()
        self.assertNotIn("(agent)", self.ok("install").stdout)
        self.assertFalse(os.path.lexists(self.link))

    def test_a_disabled_claude_host_touches_nothing(self):
        self.write(self.config, '{ "hosts": { "claude": false } }')
        self.ok("install")
        self.assertFalse(os.path.lexists(self.link))
        self.link.parent.mkdir(parents=True)
        self.link.symlink_to("/old/kit/agents/work-verifier.md")
        self.assertNotIn("(agent)", self.ok("install").stdout)
        self.assertEqual(os.readlink(self.link), "/old/kit/agents/work-verifier.md")

    def test_dry_run_previews_the_link_and_writes_nothing(self):
        self.link.parent.mkdir(parents=True)
        self.link.symlink_to("/old/kit/agents/work-verifier.md")
        before = self.snapshot()
        out = self.ok("install", "--dry-run").stdout
        self.assertEqual(self.snapshot(), before)
        self.assertIn(f"would change {self.link} (agent)", out)
        self.link.unlink()
        self.write(self.link, "my own agent\n")
        self.assertIn(f"would leave {self.link} (agent)", self.ok("install", "--dry-run").stdout)


class Cleanest(Home):
    """/cleanest is the cleanest skill, which installs as every skill does. Install removes the
    link to the kit's old commands/cleanest.md that it made while cleanest-ask or
    cleanest-ask-impl was enabled, whatever is enabled now, and reports a missing cleanest
    skill while either is enabled for Claude Code."""

    def setUp(self):
        super().setUp()
        self.link = self.home / ".claude/commands/cleanest.md"
        self.skill = self.home / ".claude/skills/cleanest"

    def enable(self, on=True, ids=("cleanest-ask",)):
        self.write(self.config, json.dumps({"hooks": {"preset": "all", "enable": list(ids) if on else []}}))

    def test_ships_as_a_user_only_skill_whose_text_install_and_the_hook_expect(self):
        text = (SKILLS["cleanest"] / "SKILL.md").read_text()
        self.assertIn("disable-model-invocation: true", text)
        self.assertTrue(text.endswith("---\n\nis this the cleanest, best and most idiomatic long-term solution?\n"))
        self.assertEqual(sent_skills.SKILLS["cleanest"][1], text)

    def test_off_by_default_changes_nothing(self):
        out = self.ok("install").stdout
        self.assertNotIn("(command)", out)
        self.assertNotIn("(skill)", out)
        self.assertFalse(os.path.lexists(self.link))

    def test_removes_a_link_to_the_kits_old_command_whatever_is_enabled(self):
        for on in (False, True):
            with self.subTest(on=on):
                self.enable(on)
                self.link.parent.mkdir(parents=True, exist_ok=True)
                self.link.symlink_to(KIT / "commands/cleanest.md")
                self.assertIn(f"changed {self.link} (command)\n  removes it: /cleanest is the cleanest skill now",
                              self.ok("install").stdout)
                self.assertFalse(os.path.lexists(self.link))
                self.assertNotIn("(command)", self.ok("install").stdout)

    def test_removes_a_link_to_the_old_command_from_before_the_checkout_moved(self):
        self.write(self.state / "resolved.json", json.dumps({"kit": "/previous/addystack"}))
        self.link.parent.mkdir(parents=True)
        self.link.symlink_to("/previous/addystack/commands/cleanest.md")
        self.assertIn(f"changed {self.link} (command)", self.ok("install").stdout)
        self.assertFalse(os.path.lexists(self.link))

    def test_leaves_a_users_own_file_and_link(self):
        self.enable()
        self.write(self.link, "my own command\n")
        self.assertNotIn("(command)", self.ok("install").stdout)
        self.assertEqual(self.link.read_text(), "my own command\n")
        self.link.unlink()
        self.link.symlink_to("/my/commands/cleanest.md")
        self.assertNotIn("(command)", self.ok("install").stdout)
        self.assertEqual(os.readlink(self.link), "/my/commands/cleanest.md")

    def test_reports_a_missing_or_different_skill_while_either_id_is_enabled(self):
        self.skill.unlink()
        self.assertNotIn("(skill)", self.ok("install").stdout)
        for ids in (("cleanest-ask",), ("cleanest-ask-impl",)):
            with self.subTest(ids=ids):
                self.enable(ids=ids)
                self.assertIn(f"left {self.skill} (skill)\n  not installed, and {ids[0]} sends /cleanest only to the "
                              "kit's; run npx skills add <the addystack repo> -g -y -a claude-code --skill cleanest, or "
                              "link it from your checkout", self.cli("install").stdout)
        self.write(self.skill / "SKILL.md", "---\nname: cleanest\n---\n\nPerform a different action.\n")
        self.assertIn(f"left {self.skill} (skill)\n  not the kit's, and cleanest-ask-impl sends", self.cli("install").stdout)
        self.assertEqual((self.skill / "SKILL.md").read_text(), "---\nname: cleanest\n---\n\nPerform a different action.\n")
        (self.skill / "SKILL.md").unlink()
        self.skill.rmdir()
        self.skill.symlink_to(SKILLS["cleanest"])
        self.assertNotIn("(skill)", self.ok("install").stdout)

    def test_quotes_a_source_with_spaces_in_the_add_command(self):
        self.skill.unlink()
        self.enable()
        self.write(self.home / ".local/state/skills/.skill-lock.json", json.dumps(
            {"version": 3, "skills": {"addystack": {"source": "/Users/me/my kit"}}}))
        self.assertIn("run npx skills add '/Users/me/my kit' -g -y -a claude-code --skill cleanest",
                      self.cli("install").stdout)

    def test_dry_run_previews_the_removal_and_writes_nothing(self):
        self.link.parent.mkdir(parents=True)
        self.link.symlink_to(KIT / "commands/cleanest.md")
        before = self.snapshot()
        self.assertIn(f"would change {self.link} (command)", self.ok("install", "--dry-run").stdout)
        self.assertEqual(self.snapshot(), before)


class SkillLinks(Home):
    """Install removes both hosts' links to a skill the kit's checkout dropped, as a
    maintainer's linked checkout leaves them after a pull, and leaves unrelated links."""

    def setUp(self):
        super().setUp()
        self.claude, self.agents = self.home / ".claude/skills", self.home / ".agents/skills"

    def drop(self, name, target):
        """Links name as a maintainer does: the skills CLI's folder at target, and Claude Code's
        folder through it."""
        (self.agents / name).symlink_to(target)
        (self.claude / name).symlink_to(f"../../.agents/skills/{name}")

    def test_removes_both_links_to_a_dropped_skill_and_a_second_install_changes_none(self):
        gone = KIT.parent / "dropped"
        self.drop("dropped", gone)
        out = self.ok("install").stdout
        for link in (self.claude / "dropped", self.agents / "dropped"):
            self.assertIn(f"changed {link} (skill-link)\n  removes it: the kit has no dropped skill at", out)
            self.assertFalse(os.path.lexists(link))
        self.assertNotIn("(skill-link)", self.ok("install").stdout)

    def test_removes_a_link_to_a_folder_only_untracked_files_keep_in_the_checkout_the_last_build_recorded(self):
        old = self.home / "old/skills"
        (old / "primitive/dropped/scripts/__pycache__").mkdir(parents=True)
        self.write(self.state / "resolved.json", json.dumps({"kit": str(old / "primitive/addystack")}))
        self.drop("dropped", old / "primitive/dropped")
        self.ok("install")
        self.assertFalse(os.path.lexists(self.claude / "dropped"))
        self.assertFalse(os.path.lexists(self.agents / "dropped"))

    def test_leaves_a_kit_skill_and_a_users_link(self):
        # A kit skill linked at an old layer's path is the kit's still, not install's to drop.
        (self.claude / "correct").unlink()
        (self.claude / "correct").symlink_to(KIT.parents[1] / "optional/correct")
        (self.claude / "mine").symlink_to(self.home / "my-skills/gone")
        self.assertNotIn("(skill-link)", self.cli("install").stdout)
        for link in (self.claude / "correct", self.claude / "mine"):
            self.assertTrue(link.is_symlink(), link)

    def test_a_disabled_hosts_link_goes_too_so_none_is_left_through_a_removed_one(self):
        self.drop("dropped", KIT.parent / "dropped")
        self.write(self.config, json.dumps({"hosts": {"claude": False}}))
        self.ok("install")
        self.assertFalse(os.path.lexists(self.claude / "dropped"))
        self.assertFalse(os.path.lexists(self.agents / "dropped"))

    def test_a_claude_skill_folder_naming_the_shared_one_in_another_case_removes_the_link_once(self):
        if not (self.home / ".AGENTS").exists():
            self.skipTest("the file system tells case apart")
        other = self.home / "custom-claude"
        other.mkdir()
        (other / "skills").symlink_to("../.AGENTS/skills")
        self.env["CLAUDE_CONFIG_DIR"] = str(other)
        (self.agents / "dropped").symlink_to(KIT.parent / "dropped")
        self.assertEqual(self.ok("install").stdout.count("(skill-link)"), 1)
        self.assertFalse(os.path.lexists(self.agents / "dropped"))

    def test_a_claude_skill_folder_that_links_to_the_shared_one_removes_the_link_once(self):
        shutil.rmtree(self.claude)
        self.claude.symlink_to("../.agents/skills")
        (self.agents / "dropped").symlink_to(KIT.parent / "dropped")
        out = self.ok("install").stdout
        self.assertEqual(out.count("(skill-link)"), 1, out)
        self.assertFalse(os.path.lexists(self.agents / "dropped"))

    def removes_in_another_case(self, target, bin_):
        if not (self.home / ".AGENTS").exists():
            self.skipTest("the file system tells case apart")
        self.drop("dropped", target)
        self.assertIn("(skill-link)", self.ok("install", bin_=bin_).stdout)
        self.assertFalse(os.path.lexists(self.claude / "dropped"))
        self.assertFalse(os.path.lexists(self.agents / "dropped"))

    def test_a_link_into_the_checkout_spelled_in_another_case_still_counts(self):
        self.removes_in_another_case(Path(str(KIT.parent / "dropped").replace("/skills/", "/SKILLS/")), BIN)

    def test_a_kit_run_from_a_path_spelled_in_another_case_still_finds_its_checkout(self):
        cased_bin = Path(str(BIN).replace("/skills/primitive/", "/SKILLS/primitive/"))
        self.removes_in_another_case(KIT.parent / "dropped", cased_bin)

    def test_dry_run_previews_the_removal_and_writes_nothing(self):
        self.drop("dropped", KIT.parent / "dropped")
        before = self.snapshot()
        self.assertIn(f"would change {self.claude / 'dropped'} (skill-link)", self.ok("install", "--dry-run").stdout)
        self.assertEqual(self.snapshot(), before)

class RenamedSkill(Home):
    """A linked checkout's update renames a skill's folder; install moves the dangling link."""

    def test_moves_a_dangling_link_to_the_renamed_folder_and_leaves_a_taken_name(self):
        kit_skills = self.home / "checkout/skills/primitive"
        (kit_skills / "review-code").mkdir(parents=True)
        (kit_skills / "review-code/SKILL.md").write_text("---\nname: review-code\n---\n")
        folder = self.home / ".claude/skills"
        # The home installs every core skill; this user has only the old link.
        if os.path.lexists(folder / "review-code"):
            (folder / "review-code").unlink() if (folder / "review-code").is_symlink() else shutil.rmtree(folder / "review-code")
        old = folder / "review-teammate-pr"
        old.symlink_to(kit_skills / "review-teammate-pr")
        out = self.ok("install").stdout
        self.assertIn("review-teammate-pr is review-code now: links review-code to", out)
        self.assertFalse(os.path.lexists(old))
        self.assertEqual((folder / "review-code").resolve(), (kit_skills / "review-code").resolve())
        # Once moved, a second install has nothing to do; a taken new name leaves the old link.
        self.assertNotIn("renamed-skill", self.ok("install").stdout)
        old.symlink_to(kit_skills / "review-teammate-pr")
        self.assertIn("dangles, and review-code is installed already", self.ok("install").stdout)
        self.assertTrue(old.is_symlink())

    def test_a_link_into_the_kits_own_checkout_is_moved_once_not_also_dropped(self):
        # Main's skill-link planner sees links into the kit's own tree; a renamed skill is this one's.
        claude, agents = self.home / ".claude/skills", self.home / ".agents/skills"
        for folder in (claude, agents):
            if os.path.lexists(folder / "review-code"):
                (folder / "review-code").unlink() if (folder / "review-code").is_symlink() else shutil.rmtree(folder / "review-code")
        (agents / "review-teammate-pr").symlink_to(KIT.parent / "review-teammate-pr")
        (claude / "review-teammate-pr").symlink_to("../../.agents/skills/review-teammate-pr")
        out = self.ok("install").stdout
        self.assertNotIn("(skill-link)", out)
        for folder in (claude, agents):
            self.assertEqual((folder / "review-code").resolve(), (KIT.parent / "review-code").resolve(), folder)
            self.assertFalse(os.path.lexists(folder / "review-teammate-pr"), folder)

    def test_a_link_to_an_old_folder_only_ignored_files_keep_is_moved_too(self):
        # A rename leaves untracked files behind, such as verdicts.py's __pycache__.
        kit_skills = self.home / "checkout/skills/primitive"
        (kit_skills / "review-code").mkdir(parents=True)
        (kit_skills / "review-code/SKILL.md").write_text("---\nname: review-code\n---\n")
        (kit_skills / "review-teammate-pr/scripts/__pycache__").mkdir(parents=True)
        (kit_skills / "review-teammate-pr/scripts/__pycache__/evidence.cpython-315.pyc").write_bytes(b"")
        claude, agents = self.home / ".claude/skills", self.home / ".agents/skills"
        for folder in (claude, agents):
            if os.path.lexists(folder / "review-code"):
                (folder / "review-code").unlink() if (folder / "review-code").is_symlink() else shutil.rmtree(folder / "review-code")
        (agents / "review-teammate-pr").symlink_to(kit_skills / "review-teammate-pr")
        (claude / "review-teammate-pr").symlink_to(agents / "review-teammate-pr")
        self.ok("install")
        for folder in (claude, agents):
            self.assertEqual((folder / "review-code").resolve(), (kit_skills / "review-code").resolve(), folder)
            self.assertFalse(os.path.lexists(folder / "review-teammate-pr"), folder)

    def test_moves_a_chain_of_host_links_in_one_install(self):
        kit_skills = self.home / "checkout/skills/primitive"
        (kit_skills / "review-code").mkdir(parents=True)
        (kit_skills / "review-code/SKILL.md").write_text("---\nname: review-code\n---\n")
        claude, agents = self.home / ".claude/skills", self.home / ".agents/skills"
        for folder in (claude, agents):
            folder.mkdir(parents=True, exist_ok=True)
            if os.path.lexists(folder / "review-code"):
                (folder / "review-code").unlink() if (folder / "review-code").is_symlink() else shutil.rmtree(folder / "review-code")
        (agents / "review-teammate-pr").symlink_to(kit_skills / "review-teammate-pr")
        (claude / "review-teammate-pr").symlink_to(agents / "review-teammate-pr")
        self.ok("install")
        self.assertEqual((claude / "review-code").resolve(), (kit_skills / "review-code").resolve())
        self.assertFalse(os.path.lexists(claude / "review-teammate-pr"))
        self.assertFalse(os.path.lexists(agents / "review-teammate-pr"))

    def test_a_chain_goes_to_the_renamed_checkout_folder_never_to_another_skill(self):
        kit_skills = self.home / "checkout/skills/primitive"
        (kit_skills / "review-code").mkdir(parents=True)
        (kit_skills / "review-code/SKILL.md").write_text("kit\n")
        claude, agents = self.home / ".claude/skills", self.home / ".agents/skills"
        for folder in (claude, agents):
            folder.mkdir(parents=True, exist_ok=True)
            if os.path.lexists(folder / "review-code"):
                (folder / "review-code").unlink() if (folder / "review-code").is_symlink() else shutil.rmtree(folder / "review-code")
        foreign = self.home / "foreign/review-code"
        foreign.mkdir(parents=True)
        (foreign / "SKILL.md").write_text("foreign\n")
        (agents / "review-code").symlink_to(foreign)
        (agents / "review-teammate-pr").symlink_to(kit_skills / "review-teammate-pr")
        (claude / "review-teammate-pr").symlink_to(agents / "review-teammate-pr")
        self.ok("install")
        self.assertEqual((claude / "review-code" / "SKILL.md").read_text(), "kit\n")
        self.assertEqual((agents / "review-code" / "SKILL.md").read_text(), "foreign\n")


class ClaudeConfigDir(Home):
    """With CLAUDE_CONFIG_DIR set, Claude Code and the skills CLI use that folder, so
    install writes Claude Code's hooks, agent link, and CLAUDE.md there; unset or blank,
    ~/.claude."""
    linked = False

    def setUp(self):
        super().setUp()
        self.folder = self.home / "claude-config"
        self.env["CLAUDE_CONFIG_DIR"] = str(self.folder)
        for skills in (self.folder / "skills", self.home / ".agents/skills"):
            skills.mkdir(parents=True)
            for name, path in SKILLS.items():
                (skills / name).symlink_to(path)

    def test_install_writes_claude_codes_files_in_the_folder_it_names(self):
        out = self.ok("install").stdout
        self.assertTrue(self.commands(self.folder / "settings.json"))
        link = self.folder / "agents/work-verifier.md"
        self.assertEqual(os.readlink(link), str(self.folder / "skills/verify-work/agents/work-verifier.md"))
        self.assertTrue((self.folder / "CLAUDE.md").read_text().startswith("<!-- Built by addystack build"))
        self.assertFalse((self.home / ".claude").exists())
        # Install's doctor run checked the skill folder, the agent, and the hooks there.
        self.assertIn("ok    agent: ~/claude-config/agents/work-verifier.md is the work-verifier agent", out)
        self.assertIn("ok    hooks: match the selection", out)

    def test_doctor_checks_the_folder_it_names(self):
        self.ok("install")
        (self.folder / "skills/build").unlink()
        (self.folder / "skills/build").symlink_to(self.home / "gone")
        (self.folder / "agents/work-verifier.md").unlink()
        out = self.cli("doctor").stdout
        self.assertIn("FAIL  skill links: ~/claude-config/skills/build is a dangling link", out)
        self.assertIn("FAIL  agent: ~/claude-config/agents/work-verifier.md is missing", out)

    def test_unset_or_blank_uses_dot_claude(self):
        for name, value in {"unset": None, "blank": "  "}.items():
            with self.subTest(name):
                shutil.rmtree(self.home / ".claude", ignore_errors=True)
                self.env.pop("CLAUDE_CONFIG_DIR", None)
                if value is not None:
                    self.env["CLAUDE_CONFIG_DIR"] = value
                # Claude Code's skill folder is ~/.claude/skills now.
                (self.home / ".claude").mkdir()
                (self.folder / "skills").rename(self.home / ".claude/skills")
                self.ok("install")
                self.assertTrue(self.commands(self.settings))
                self.assertTrue((self.home / ".claude/agents/work-verifier.md").is_symlink())
                self.assertTrue(self.claude_md.is_file())
                self.assertFalse((self.folder / "settings.json").exists())
                (self.home / ".claude/skills").rename(self.folder / "skills")


class DryRun(Home):
    def test_prints_every_change_and_writes_nothing(self):
        self.write(self.config, '{ "identity": { "name": "Sam" } }')
        self.write(self.settings, json.dumps({"hooks": {"PreToolUse": [UNRELATED]}}))
        self.write(self.claude_md, "My rules.\n")
        before = self.snapshot()
        out = self.ok("install", "--dry-run").stdout
        self.assertEqual(self.snapshot(), before)
        self.assertIn(f"would change {self.settings} (hooks)", out)
        self.assertIn(f"+ PreToolUse {KIT}/hooks/", out)
        self.assertIn(f"would change {self.config.parent / 'global.md'} (adopt-instructions)", out)
        self.assertIn(f"would change {self.config} (adopt-instructions)", out)
        self.assertIn("addystack build would write", out)


    def test_previews_the_build_from_the_state_the_install_would_leave(self):
        # The adopted text lands in global.md, and the config, when there is one, names it,
        # so the built CLAUDE.md keeps the rule: the preview mustn't show it removed.
        for name, config in {"config": '{ "hosts": { "codex": false } }', "no config": None}.items():
            with self.subTest(name):
                if config is None:
                    self.config.unlink()
                else:
                    self.write(self.config, config)
                self.write(self.claude_md, "# Personal\n\nUNIQUE PREVIEW RULE\n")
                before = self.snapshot()
                out = self.ok("install", "--dry-run").stdout
                self.assertEqual(self.snapshot(), before)
                self.assertNotIn("-UNIQUE PREVIEW RULE", out.splitlines())
                self.assertIn(f"+++ {self.claude_md}", out)



class FreshUser(Home):
    """Plan check 9's local part: a user with their own CLAUDE.md, AGENTS.md, and hook
    installs the core skills the way the skills CLI does, then runs install, init --yes,
    build, and doctor. The Linux container and GitHub repo run is a later step."""
    linked = False

    def test_install_init_build_doctor(self):
        self.write(self.claude_md, "# My Claude rules\n\n- Answer in French.\n")
        self.write(self.codex_md, "# My Codex rules\n\n- Run tests first.\n")
        self.write(self.settings, json.dumps({"hooks": {"PreToolUse": [UNRELATED]}}))
        release = json.loads((KIT / "core/skills.json").read_text())["skills"]
        for name in (name for name, layer in release.items() if layer in ("primitive", "orchestrator")):
            shutil.copytree(SKILLS[name], self.home / ".agents/skills" / name,
                            ignore=shutil.ignore_patterns("__pycache__"))
            (self.home / ".claude/skills").mkdir(parents=True, exist_ok=True)
            (self.home / ".claude/skills" / name).symlink_to(f"../../.agents/skills/{name}")

        self.ok("install")
        self.ok("init", "--yes")
        self.ok("build")
        doctor = self.ok("doctor").stdout

        self.assertNotIn("FAIL", doctor)
        global_md = (self.config.parent / "global.md").read_text()
        self.assertIn("- Answer in French.", global_md)
        self.assertIn("- Run tests first.", global_md)
        self.assertIn("- Answer in French.", self.claude_md.read_text())
        self.assertIn("- Run tests first.", self.codex_md.read_text())
        self.assertEqual(self.json(self.settings)["hooks"]["PreToolUse"][0], UNRELATED)
        for path in (self.settings, self.codex_hooks):
            ours = [c for commands in self.commands(path).values() for c in commands if c != "~/bin/my-guard.sh"]
            self.assertTrue(ours)
            for command in ours:
                self.assertTrue(command.startswith(f"{KIT}/hooks/"), command)
                self.assertTrue(pathlib.Path(command.split()[0]).is_file(), command)



class GitHooks(Home):
    """K2 and K3: install wires the selected git hooks into the global git config
    (GIT_CONFIG_GLOBAL, a scratch file here), and git then runs them beside a repository's
    own hooks."""
    # A user's own global config, which every install keeps byte for byte.
    THEIRS = "# mine\n[user]\n\tname = t\n\temail = t@acme.com\n[alias]\n\tst = status\n"
    V = {"GIT_AUTHOR_NAME": "v", "GIT_AUTHOR_EMAIL": "v@x", "GIT_COMMITTER_NAME": "v", "GIT_COMMITTER_EMAIL": "v@x"}

    def setUp(self):
        super().setUp()
        self.gitconfig = pathlib.Path(self.env["GIT_CONFIG_GLOBAL"])

    def sections(self):
        """The kit's keys and values in the global git config."""
        done = subprocess.run(["git", "config", "--global", "-z", "--get-regexp", "^hook[.]addystack-"],
                              capture_output=True, text=True, env=self.env)
        return [tuple(record.split("\n", 1)) for record in done.stdout.split("\0") if record]

    def test_a_fresh_install_writes_the_wiring_and_a_second_changes_nothing(self):
        out = self.ok("install").stdout
        script = f"{KIT}/hooks/git-identity.py"
        self.assertIn(f"changed {self.gitconfig} (git-hooks)\n"
                      "  + hook.addystack-git-identity-pre-commit.event pre-commit\n"
                      f"  + hook.addystack-git-identity-pre-commit.command test -f {script} && test -x {script} || exit 0; {script} pre-commit\n"
                      "  + hook.addystack-git-identity-pre-push.event pre-push\n"
                      f"  + hook.addystack-git-identity-pre-push.command test -f {script} && test -x {script} || exit 0; {script} pre-push\n",
                      out)
        self.assertEqual([key for key, _ in self.sections()], [
            "hook.addystack-git-identity-pre-commit.event", "hook.addystack-git-identity-pre-commit.command",
            "hook.addystack-git-identity-pre-push.event", "hook.addystack-git-identity-pre-push.command",
            "hook.addystack-approval-reminder-pre-push.event", "hook.addystack-approval-reminder-pre-push.command"])
        before = self.gitconfig.read_bytes()
        self.assertNotIn("git-hooks", self.ok("install").stdout)
        self.assertEqual(self.gitconfig.read_bytes(), before)

    def test_disable_removes_the_wiring_and_leaves_the_users_git_config_alone(self):
        self.write(self.gitconfig, self.THEIRS)
        self.ok("install")
        self.assertTrue(self.gitconfig.read_text().startswith(self.THEIRS))
        self.write(self.config, '{ "hooks": { "disable": ["git-identity", "approval-reminder"] } }')
        out = self.ok("install").stdout
        self.assertIn(f"changed {self.gitconfig} (git-hooks)\n  - hook.addystack-git-identity-pre-commit.event pre-commit\n",
                      out)
        self.assertEqual(self.gitconfig.read_text(), self.THEIRS)

    def test_dry_run_prints_the_change_and_writes_nothing(self):
        before = self.snapshot()
        out = self.ok("install", "--dry-run").stdout
        self.assertIn(f"would change {self.gitconfig} (git-hooks)\n  + hook.addystack-git-identity-pre-commit.event "
                      "pre-commit\n", out)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.gitconfig.exists())

    @unittest.skipUnless(githooks.unsupported() is None, "the git on PATH doesn't run hooks from config")
    def test_a_placeholder_commit_fails_in_a_repo_whose_own_hooks_path_hook_still_runs(self):
        self.ok("install")
        repo, own = self.home / "repo", self.home / "own-hooks"
        subprocess.run(["git", "init", "-q", str(repo)], check=True, env=self.env)
        # A remote on another machine, so git-identity checks the commit.
        subprocess.run(["git", "remote", "add", "origin", "https://origin.invalid/r.git"], cwd=repo, check=True,
                       env=self.env)
        ran = self.home / "own-hook-ran"
        self.write(own / "pre-commit", f"#!/bin/sh\necho ran >> {ran}\n").chmod(0o755)
        subprocess.run(["git", "config", "core.hooksPath", str(own)], cwd=repo, check=True, env=self.env)

        def commit(**identity):
            return subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "x"], cwd=repo, capture_output=True,
                                  text=True, env={**self.env, **identity})
        done = commit(**self.V)
        self.assertEqual(done.returncode, 1)
        self.assertIn("git-identity: refused this commit, since it would record a placeholder email", done.stderr)
        self.assertEqual(ran.read_text(), "ran\n")  # git runs the repository's own hook beside the kit's
        done = commit(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@acme.com", GIT_COMMITTER_NAME="t",
                      GIT_COMMITTER_EMAIL="t@acme.com")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(ran.read_text(), "ran\nran\n")


@unittest.skipUnless(sys.platform == "darwin", "the guard is macOS-only")
class Guard(Home):
    """On macOS, while agent-memory-guard-notice is selected, install writes the guard's
    launchd plist, starts it, records it in the ledger, and makes sure a new agent shell
    gets a process limit; once deselected, it stops only a guard it recorded. launchctl is
    Home's stub; the limit is probed with the real zsh in the scratch HOME."""

    def setUp(self):
        super().setUp()
        self.plist = self.home / "Library/LaunchAgents/addystack.agent-memory-guard.plist"
        self.zshenv = self.home / ".zshenv"
        self.loaded = self.home / "launchctl.loaded"

    def select(self, on=True, preset="all"):
        hooks = {"preset": preset} if on else {"preset": preset, "disable": ["agent-memory-guard-notice"]}
        self.write(self.config, json.dumps({"hooks": hooks}))

    def calls(self):
        return self.launchctl_log.read_text().splitlines() if self.launchctl_log.exists() else []

    def starts(self, since=0):
        return [c for c in self.calls()[since:] if c.startswith(("bootstrap", "bootout"))]

    def doctor_line(self, out):
        return next(line for line in out.splitlines() if "memory guard:" in line)

    def test_installs_and_starts_it_then_a_second_install_changes_nothing(self):
        self.select()
        out = self.ok("install").stdout
        self.assertIn(f"changed {self.plist} (guard)", out)
        self.assertIn(f"{KIT}/hooks/agent_memory_guard.py", self.plist.read_text())
        self.assertTrue(self.loaded.exists())
        self.assertIn("ulimit -Su 3000", self.zshenv.read_text())
        self.assertIn("ok    memory guard: loaded, and agent shells capped at 3,000 processes", out)
        before = len(self.calls())
        again = self.ok("install").stdout
        self.assertNotIn("(guard)", again)
        self.assertNotIn("(shell-limit)", again)
        self.assertFalse(self.starts(before))

    def test_updates_and_restarts_a_stale_plist(self):
        self.select()
        self.ok("install")
        self.plist.write_text(self.plist.read_text().replace("agent_memory_guard.py", "old.py"))
        self.assertIn("differs from the kit's", self.cli("doctor").stdout)
        before = len(self.calls())
        self.assertIn("updates the agent memory guard's launchd plist and starts it", self.ok("install").stdout)
        self.assertIn("agent_memory_guard.py", self.plist.read_text())
        self.assertTrue(self.starts(before)[-1].startswith("bootstrap"))

    def test_start_and_stop_act_on_the_plist_they_are_given(self):
        import guard
        custom = self.home / "custom.plist"
        custom.write_text("custom")
        self.plist.parent.mkdir(parents=True, exist_ok=True)
        self.plist.write_text("default")
        with unittest.mock.patch.dict(os.environ, self.env):
            guard.start(custom)
            self.assertIn(f"bootstrap gui/{os.getuid()} {custom}", self.calls())
            guard.stop(custom)
        self.assertEqual((custom.exists(), self.plist.exists()), (False, True))

    def test_doctor_names_a_missing_plist_even_when_the_guard_script_is_missing_too(self):
        import guard
        with unittest.mock.patch.dict(os.environ, self.env), \
                unittest.mock.patch.object(guard.hookset, "guard_wanted", return_value=True):
            lines = guard.problems({"kit": str(self.home / "no-kit")}, 3000)
        self.assertEqual(lines, [f"{self.plist} is missing"])

    def test_a_changed_guard_script_restarts_it_and_doctor_flags_the_old_one(self):
        # The guard reads its script once and loops, so an update that changes the script has
        # to change the plist, or the old code keeps running while doctor says ok.
        import guard
        kit = self.home / "kit"
        (kit / "hooks").mkdir(parents=True)
        script = kit / "hooks" / "agent_memory_guard.py"
        shutil.copy(KIT / "hooks" / "agent_memory_guard.py", script)
        first = guard.plist_text({"kit": str(kit)})
        script.write_text(script.read_text() + "# changed\n")
        self.assertNotEqual(guard.plist_text({"kit": str(kit)}), first)

        self.select()
        self.ok("install")
        digest = hashlib.sha256((KIT / "hooks" / "agent_memory_guard.py").read_bytes()).hexdigest()
        self.plist.write_text(self.plist.read_text().replace(digest, "0" * 64))  # written for an older script
        self.assertIn("differs from the kit's", self.cli("doctor").stdout)
        before = len(self.calls())
        self.assertIn("updates the agent memory guard's launchd plist and starts it", self.ok("install").stdout)
        self.assertIn(digest, self.plist.read_text())
        self.assertTrue(self.starts(before)[-1].startswith("bootstrap"))

    def test_an_install_cut_off_before_the_restart_leaves_no_old_guard_passing(self):
        # Killed between replacing an older guard's plist and restarting it, an install must
        # leave a state doctor fails and the next install fixes, not the old guard running
        # beside the new plist.
        self.select()
        self.ok("install")
        self.plist.write_text(self.plist.read_text().replace("agent_memory_guard.py", "old.py"))
        stub = self.stubs / "launchctl"
        working = stub.read_text()
        stub.write_text(working.replace("\n", "\ncase $1 in bootout|bootstrap) kill -9 $PPID; exit ;; esac\n", 1))
        self.assertNotEqual(self.cli("install").returncode, 0)
        stub.write_text(working)
        self.assertNotIn("memory guard: loaded", self.cli("doctor").stdout)
        before = len(self.calls())
        self.ok("install")
        self.assertIn("agent_memory_guard.py", self.plist.read_text())
        self.assertTrue(self.starts(before)[-1].startswith("bootstrap"))
        self.assertTrue(self.loaded.exists())

    def test_restarts_a_guard_that_isnt_loaded(self):
        self.select()
        self.ok("install")
        self.loaded.unlink()
        self.assertIn("the agent memory guard isn't loaded", self.cli("doctor").stdout)
        self.assertIn("(guard)\n  starts the agent memory guard, which isn't loaded", self.ok("install").stdout)

    def test_doctor_fails_while_the_plist_is_missing(self):
        self.select()
        self.ok("install")
        self.plist.unlink()
        result = self.cli("doctor")
        self.assertEqual(result.returncode, 1)
        self.assertIn("is missing", self.doctor_line(result.stdout))

    def test_stops_and_removes_it_once_deselected_with_the_limit(self):
        self.select()
        self.write(self.zshenv, "export EDITOR=vim")
        self.ok("install")
        self.select(False)
        out = self.ok("install").stdout
        self.assertIn("stops the agent memory guard and removes its plist", out)
        self.assertIn("(shell-limit)\n  removes the agent-shell process limit", out)
        self.assertFalse(self.plist.exists())
        self.assertFalse(self.loaded.exists())
        self.assertEqual(self.zshenv.read_text(), "export EDITOR=vim\n")
        self.assertIn("ok    memory guard: not needed", out)
        self.assertNotIn('"guard"', (self.state / "installed.json").read_text())

    def test_deselecting_keeps_a_users_own_limit_and_an_emptied_zshenv(self):
        import guard
        self.select()
        self.ok("install")
        self.assertEqual(self.zshenv.read_text(), guard.LIMIT_LINES)
        self.select(False)
        self.ok("install")
        self.assertEqual(self.zshenv.read_text(), "")
        edited = guard.LIMIT_LINES.replace("3000", "2000")
        self.write(self.zshenv, f"ulimit -Su 2500\n{edited}")
        self.ok("install")
        self.assertEqual(self.zshenv.read_text(), f"ulimit -Su 2500\n{edited}")

    def test_deselected_removes_the_limit_beside_a_guard_set_up_by_hand(self):
        import guard
        self.write(self.plist, "<plist/>")
        self.loaded.touch()
        self.write(self.zshenv, "echo hi\n" + guard.LIMIT_LINES)
        self.select(False)
        self.ok("install")
        self.assertEqual(self.zshenv.read_text(), "echo hi\n")
        self.assertTrue(self.plist.exists())
        self.assertTrue(self.loaded.exists())

    def test_removing_the_limit_keeps_the_rest_of_the_bytes(self):
        import guard
        self.zshenv.write_bytes(b"echo hi\r\nA=1\rB=2\n" + guard.LIMIT_LINES.encode())
        self.select(False)
        self.ok("install")
        self.assertEqual(self.zshenv.read_bytes(), b"echo hi\r\nA=1\rB=2\n")

    def test_only_a_whole_block_at_a_line_start_is_removed(self):
        # A copy whose first line was edited stays, so the next line isn't joined into its
        # comment; two unchanged copies both go.
        import guard
        edited = "# edited: " + guard.LIMIT_LINES + "export MY_SETTING=yes\n"
        self.write(self.zshenv, edited + guard.LIMIT_LINES + "echo x\n" + guard.LIMIT_LINES)
        self.select(False)
        self.ok("install")
        self.assertEqual(self.zshenv.read_text(), edited + "echo x\n")

    def test_a_zshenv_that_isnt_utf8_doesnt_stop_an_install_without_the_guard(self):
        self.zshenv.write_bytes(b"# caf\xe9\nexport A=1\n")
        self.select(False)
        self.ok("install")
        self.assertEqual(self.zshenv.read_bytes(), b"# caf\xe9\nexport A=1\n")

    def test_a_zshenv_that_isnt_utf8_still_loses_the_limit(self):
        self.select()
        self.ok("install")
        with self.zshenv.open("ab") as file:
            file.write(b"# caf\xe9\n")
        self.select(False)
        self.ok("install")
        self.assertEqual(self.zshenv.read_bytes(), b"# caf\xe9\n")
        self.assertFalse(self.loaded.exists())

    def test_removal_keeps_utf8_bytes_under_a_latin1_locale(self):
        import guard
        self.env.update({"LC_ALL": "en_US.ISO8859-1", "PYTHONUTF8": "0"})
        self.zshenv.write_bytes(b"# caf\xc3\xa9\n" + guard.LIMIT_LINES.encode())
        self.select(False)
        self.ok("install")
        self.assertEqual(self.zshenv.read_bytes(), b"# caf\xc3\xa9\n")

    def test_a_settings_file_with_an_escaped_surrogate_stays_as_it_was(self):
        # Only the .zshenv removal writes raw bytes; other writes stay strict UTF-8.
        before = '{"custom":"\\udc80"}\n'
        self.write(self.settings, before)
        self.select(False)
        self.assertNotEqual(self.cli("install").returncode, 0)
        self.assertEqual(self.settings.read_text(), before)

    def test_the_readme_shows_the_block_install_writes(self):
        # Removal matches the block's exact lines, so the README must show those lines.
        import guard
        self.assertIn(f"```sh\n{guard.LIMIT_LINES}```", (KIT / "hooks" / "README.md").read_text())

    def test_another_host_profile_leaves_the_limit(self):
        # The block is only ever written on the darwin profile; a .zshenv synced to another
        # host keeps it, and that host never reads the file.
        import guard
        self.env["SBX_SANDBOX"] = "1"
        self.write(self.zshenv, guard.LIMIT_LINES)
        self.select(False)
        self.ok("install")
        self.assertEqual(self.zshenv.read_text(), guard.LIMIT_LINES)

    def test_an_unreadable_zshenv_stops_a_deselect_before_the_guard_stops(self):
        self.select()
        self.ok("install")
        self.select(False)
        self.zshenv.chmod(0)
        self.addCleanup(self.zshenv.chmod, 0o644)
        result = self.cli("install")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("can't read", result.stderr)
        self.assertTrue(self.plist.exists())
        self.assertTrue(self.loaded.exists())

    def test_dry_run_of_a_deselect_names_the_limit_and_writes_nothing(self):
        self.select()
        self.ok("install")
        self.select(False)
        before = self.snapshot()
        self.assertIn("removes the agent-shell process limit", self.ok("install", "--dry-run").stdout)
        self.assertEqual({k: v for k, v in self.snapshot().items() if k != self.launchctl_log},
                         {k: v for k, v in before.items() if k != self.launchctl_log})

    def test_deselected_stops_its_guard_even_when_the_plist_is_gone(self):
        self.select()
        self.ok("install")
        self.plist.unlink()
        self.select(False)
        self.ok("install")
        self.assertFalse(self.loaded.exists())

    def test_a_stop_launchd_refuses_fails_and_the_next_install_retries(self):
        self.select()
        self.ok("install")
        self.stub("launchctl", f'echo "$*" >> {self.launchctl_log}\ncase $1 in bootout) exit 5 ;; '
                  f'print) test -f {self.loaded} || exit 113 ;; esac')
        self.select(False)
        self.assertNotEqual(self.cli("install").returncode, 0)
        self.assertTrue(self.plist.exists())
        before = len(self.calls())
        self.assertNotEqual(self.cli("install").returncode, 0)
        self.assertTrue(self.starts(before))

    def test_leaves_a_guard_the_user_installed_by_hand(self):
        # The README's manual steps installed it under the same label, on any preset.
        self.write(self.plist, "<plist/>")
        self.loaded.touch()
        self.select(preset="recommended")
        out = self.ok("install").stdout
        self.assertNotIn("(guard)", out)
        self.assertTrue(self.plist.exists())
        self.assertTrue(self.loaded.exists())

    def test_keeps_a_users_own_lower_limit(self):
        self.select()
        self.write(self.zshenv, "export EDITOR=vim\nulimit -Su 2000")
        self.ok("install")
        self.assertEqual(self.zshenv.read_text(), "export EDITOR=vim\nulimit -Su 2000")

    def test_a_limit_inside_an_alias_doesnt_count(self):
        self.select()
        self.write(self.zshenv, "alias cap='ulimit -Su 2000'\n")
        self.ok("install")
        self.assertTrue(self.zshenv.read_text().startswith("alias cap='ulimit -Su 2000'\n# addystack:"))
        self.assertIn("capped at 3,000", self.doctor_line(self.ok("doctor").stdout))

    def test_the_limit_works_under_nounset(self):
        self.select()
        self.write(self.zshenv, "setopt nounset\n")
        self.ok("install")
        self.assertIn("capped at 3,000", self.doctor_line(self.ok("doctor").stdout))

    def test_doctor_reports_a_limit_an_early_return_skips_and_install_adds_it_once(self):
        self.select()
        self.write(self.zshenv, "return\n")
        result = self.cli("install")
        self.assertIn("a new agent shell gets no process limit", self.doctor_line(result.stdout))
        self.cli("install")
        self.assertEqual(self.zshenv.read_text().count("ulimit -Su 3000"), 1)

    def test_an_unreadable_zshenv_stops_before_any_write(self):
        self.select()
        self.write(self.zshenv, "export EDITOR=vim\n").chmod(0)
        self.addCleanup(self.zshenv.chmod, 0o644)
        result = self.cli("install")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("can't read", result.stderr)
        self.zshenv.chmod(0o644)
        self.assertEqual(self.zshenv.read_text(), "export EDITOR=vim\n")
        self.assertFalse(self.plist.exists())

    def probe(self, variable):
        """A new zsh's soft limit when only variable marks it as an agent's."""
        import resource, subprocess
        env = {k: v for k, v in self.env.items()
               if k not in ("CLAUDECODE", "T3CODE_CLI_PATH", "T3CODE_THREAD_ID", "CODEX_THREAD_ID")}
        env[variable] = "1"
        hard = resource.getrlimit(resource.RLIMIT_NPROC)[1]
        done = subprocess.run(["zsh", "-lc", "ulimit -Su"], env=env, capture_output=True, text=True,
                              preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_NPROC, (hard, hard)))
        return done.stdout.strip().splitlines()[-1]

    def test_a_failed_restart_removes_the_new_plist_so_the_next_install_retries(self):
        self.select()
        self.ok("install")
        self.plist.write_text(self.plist.read_text().replace("agent_memory_guard.py", "old.py"))
        self.stub("launchctl", f'echo "$*" >> {self.launchctl_log}\ncase $1 in bootout) rm -f {self.loaded} ;; '
                  f'bootstrap) exit 5 ;; print) test -f {self.loaded} || exit 113 ;; esac')
        self.assertNotEqual(self.cli("install").returncode, 0)
        self.assertFalse(self.plist.exists())
        before = len(self.calls())
        self.assertNotEqual(self.cli("install").returncode, 0)
        self.assertTrue(any(c.startswith("bootstrap") for c in self.calls()[before:]))

    def test_a_restart_launchd_wont_stop_keeps_the_old_plist_so_the_next_install_retries(self):
        self.select()
        self.ok("install")
        self.plist.write_text(self.plist.read_text().replace("agent_memory_guard.py", "old.py"))
        self.stub("launchctl", f'echo "$*" >> {self.launchctl_log}\ncase $1 in bootout|bootstrap) exit 5 ;; '
                  f'print) test -f {self.loaded} || exit 113 ;; esac')
        self.assertIn("is still loaded after launchctl bootout", self.cli("install").stderr)
        self.assertIn("old.py", self.plist.read_text())
        self.assertIn("differs from the kit's", self.cli("doctor").stdout)

    def test_a_restart_waits_for_the_old_guard_to_exit(self):
        # launchctl bootout returns as soon as launchd sends SIGTERM, and print finds the
        # agent until its process exits; bootstrap fails meanwhile (measured on macOS 27).
        self.select()
        self.ok("install")
        self.plist.write_text(self.plist.read_text().replace("agent_memory_guard.py", "old.py"))
        stopping = self.home / "launchctl.stopping"
        self.stub("launchctl", f'''echo "$*" >> {self.launchctl_log}
case $1 in
  bootout) test -f {self.loaded} && echo 3 > {stopping} ;;
  bootstrap) test -f {stopping} && exit 5; touch {self.loaded} ;;
  print) if test -f {stopping}; then left=$(cat {stopping}); test "$left" -gt 0 && echo $((left - 1)) > {stopping} && exit 0
           rm -f {stopping} {self.loaded}; fi
         test -f {self.loaded} || exit 113 ;;
esac''')
        before = len(self.calls())
        out = self.ok("install").stdout
        self.assertIn("updates the agent memory guard's launchd plist and starts it", out)
        self.assertIn("agent_memory_guard.py", self.plist.read_text())
        self.assertTrue(self.loaded.exists())
        self.assertTrue(self.starts(before)[-1].startswith("bootstrap"))

    def test_deselecting_keeps_ownership_while_launchctl_cant_answer(self):
        self.select()
        self.ok("install")
        self.env["ADDYSTACK_LAUNCHCTL"] = str(self.home / "no-such-launchctl")  # can't run
        self.select(False)
        self.assertNotEqual(self.cli("install").returncode, 0)
        self.assertIn('"guard": true', (self.state / "installed.json").read_text())

    def test_startup_output_doesnt_hide_a_users_limit(self):
        self.select()
        self.write(self.zshenv, "echo welcome\nulimit -Su 2000\n")
        out = self.ok("install").stdout
        self.assertEqual(self.zshenv.read_text(), "echo welcome\nulimit -Su 2000\n")
        self.assertIn("capped at 2,000", self.doctor_line(out))

    def test_the_limit_never_raises_a_shells_lower_one(self):
        self.select()
        self.write(self.zshenv, "[[ -n ${CLAUDECODE-} ]] && ulimit -Su 2000\n")
        self.ok("install")
        self.assertEqual(self.probe("CLAUDECODE"), "2000")
        self.assertEqual(self.probe("T3CODE_THREAD_ID"), "3000")

    def test_a_failed_query_never_starts_over_a_running_guard(self):
        # The review's repro: launchctl answering neither loaded nor 113 must not pass for "not
        # loaded", or the failed start that follows deletes a running guard's plist.
        self.select()
        self.ok("install")
        self.stub("launchctl", "exit 5")
        result = self.cli("install")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("couldn't say whether", result.stderr)
        self.assertTrue(self.plist.exists())
        self.assertIn("couldn't say whether the agent memory guard is loaded", self.doctor_line(self.cli("doctor").stdout))

    def test_a_failed_query_doesnt_pass_for_a_stopped_guard(self):
        self.select()
        self.ok("install")
        self.stub("launchctl", "exit 5")  # launchd can't answer
        self.select(False)
        self.assertNotEqual(self.cli("install").returncode, 0)
        self.assertTrue(self.plist.exists())
        self.assertIn('"guard": true', (self.state / "installed.json").read_text())

    def test_doctor_reports_a_zprofile_that_raises_the_limit_again(self):
        self.select()
        self.write(self.home / ".zprofile", "ulimit -Su 8000\n")
        self.assertIn("a new agent shell gets no process limit", self.doctor_line(self.cli("install").stdout))

    def test_doctor_probes_each_agent_shell_once(self):
        # A probe after the first four fails, as a shell timing out would; doctor must not
        # run it, or format its None.
        self.select()
        self.ok("install")
        count = self.home / "probes"
        self.write(self.zshenv, f"echo x >> {count}\n[[ $(wc -l < {count}) -gt 4 ]] && exit 1\nulimit -Su 2000\n")
        self.assertIn("capped at 2,000", self.doctor_line(self.ok("doctor").stdout))
        self.assertEqual(len(count.read_text().splitlines()), 4)

    def test_a_standalone_codex_shell_is_capped(self):
        self.select()
        self.ok("install")
        self.assertEqual(self.probe("CODEX_THREAD_ID"), "3000")

    def test_dry_run_writes_and_starts_nothing(self):
        self.select()
        before = self.snapshot()
        self.assertIn("would change", self.ok("install", "--dry-run").stdout)
        self.assertEqual({k: v for k, v in self.snapshot().items() if k != self.launchctl_log},
                         {k: v for k, v in before.items() if k != self.launchctl_log})
        self.assertFalse(self.starts())


class LaunchdStop(Home):
    """launchd.Agent's wait for a stopped agent to exit, in-process through Home's
    launchctl stub, with the wait cut to a second."""

    def setUp(self):
        super().setUp()
        import launchd
        self.launchd = launchd
        self.agent = launchd.Agent("addystack.test-agent", "the test agent")
        for patch in (unittest.mock.patch.dict(os.environ, self.env),
                      unittest.mock.patch.object(launchd, "_STOP_SECONDS", 1)):
            patch.start()
            self.addCleanup(patch.stop)

    def timed(self, call):
        """call's exception, or None, and the seconds it took."""
        start = time.monotonic()
        try:
            call()
        except OSError as error:
            return error, time.monotonic() - start
        return None, time.monotonic() - start

    def test_a_stop_that_never_finishes_says_the_agent_is_still_loaded(self):
        # A print slower than the time left for the poll after the last sleep.
        self.stub("launchctl", "case $1 in print) sleep 0.2 ;; esac")
        error, seconds = self.timed(self.agent.unload)
        self.assertEqual(str(error), "addystack.test-agent is still loaded after launchctl bootout, so it may still "
                                     "run, and its plist stays as it was; run addystack install again")
        self.assertLess(seconds, 2.5)

    def test_a_hanging_print_ends_the_wait_near_its_bound(self):
        for first in (1, 2):
            with self.subTest(hangs_from_print=first):
                count = self.home / f"prints-{first}"
                self.stub("launchctl", f'case $1 in print) echo >> {count}; '
                                       f'if [ "$(wc -l < {count})" -ge {first} ]; then sleep 5; fi ;; esac')
                error, seconds = self.timed(self.agent.unload)
                self.assertEqual(str(error), "launchctl couldn't say whether addystack.test-agent stopped, so its "
                                             f"plist stays as it was; launchctl print gui/{os.getuid()}/"
                                             "addystack.test-agent says whether it runs; run addystack install again")
                self.assertLess(seconds, 3)

    def test_a_start_over_an_exiting_agent_waits_and_loads_it(self):
        stopping, plist = self.home / "stopping", self.home / "agent.plist"
        plist.write_text("<plist/>")
        self.stub("launchctl", f'''case $1 in
  bootout) echo 3 > {stopping} ;;
  bootstrap) if test -f {stopping}; then exit 5; fi ;;
  print) test -f {stopping} || exit 0; left=$(cat {stopping}); test "$left" -gt 0 || {{ rm {stopping}; exit 113; }}
         echo $((left - 1)) > {stopping} ;;
esac''')
        error, _ = self.timed(lambda: self.agent.start(plist))
        self.assertIsNone(error)
        self.assertTrue(plist.exists())


class GuardService(Home):
    """The guard's systemd user service on the linux profile, in-process on any system:
    the unit text, its plan, and its starts and stops through Home's systemctl stub."""

    def setUp(self):
        super().setUp()
        import guard
        self.guard = guard
        self.unit = self.home / ".config/systemd/user/addystack.agent-memory-guard.service"
        for patch in (unittest.mock.patch.dict(os.environ, self.env),
                      unittest.mock.patch.object(guard.hookset, "host_profile", return_value="linux"),
                      unittest.mock.patch.object(guard.hookset, "guard_wanted", return_value=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def calls(self):
        return self.systemctl_log.read_text().splitlines() if self.systemctl_log.exists() else []

    def test_the_unit_runs_the_guard_by_its_quoted_path_and_names_its_hash(self):
        kit = self.home / 'my kit %h $HOME "q" \\x'
        (kit / "hooks").mkdir(parents=True)
        shutil.copy(KIT / "hooks" / "agent_memory_guard.py", kit / "hooks")
        text = self.guard.unit_text({"kit": str(kit)})
        digest = hashlib.sha256((kit / "hooks" / "agent_memory_guard.py").read_bytes()).hexdigest()
        quoted = str(kit).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$")
        self.assertIn(f'ExecStart=/usr/bin/python3 "{quoted}/hooks/agent_memory_guard.py"\n', text)
        self.assertIn(f"Environment=ADDYSTACK_GUARD_SHA256={digest}\n", text)
        self.assertIn("WantedBy=default.target", text)
        self.assertNotIn("{{", text)

    def test_the_unit_goes_where_the_user_manager_reads_whatever_the_shell_exports(self):
        with unittest.mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.home / "elsewhere")}):
            self.assertEqual(self.guard.plist(), self.unit)

    def test_plan_writes_the_unit_and_no_process_limit(self):
        writes = {}
        changes, owned = self.guard.plan({"kit": str(KIT)}, writes, False)
        self.assertEqual(changes, [("guard", self.unit, "writes the agent memory guard's systemd unit and starts it", True)])
        self.assertTrue(owned)
        self.assertEqual(list(writes), [self.unit])
        self.assertFalse((self.home / ".zshenv").exists())

    def test_a_sandbox_leaves_a_guard_the_ledger_records(self):
        # A sandbox may share the host's ledger; it has no service of its own to stop.
        with unittest.mock.patch.object(self.guard.hookset, "host_profile", return_value="sandbox"):
            self.assertEqual(self.guard.plan({"kit": str(KIT)}, {}, True), ([], True))
        self.assertEqual(self.calls(), [])

    def test_start_enables_and_restarts_and_stop_disables_and_removes(self):
        self.write(self.unit, "unit")
        self.guard.start(self.unit)
        name = "addystack.agent-memory-guard.service"
        self.assertEqual(self.calls(), ["--user daemon-reload", f"--user enable {name}", f"--user restart {name}"])
        self.assertTrue(self.guard.loaded())
        self.guard.stop(self.unit)
        self.assertEqual(self.calls()[4:], [f"--user stop {name}", f"--user is-active --quiet {name}",
                                            f"--user disable {name}", "--user daemon-reload"])
        self.assertIs(self.guard.loaded(), False)
        self.assertFalse(self.unit.exists())

    def test_a_service_systemd_wont_start_loses_its_unit(self):
        self.write(self.unit, "unit")
        self.stub("systemctl", 'case $2 in restart) exit 1 ;; esac')
        with unittest.mock.patch.dict(os.environ, {"ADDYSTACK_SYSTEMCTL": str(self.stubs / "systemctl")}):
            with self.assertRaisesRegex(OSError, "couldn't start"):
                self.guard.start(self.unit)
        self.assertFalse(self.unit.exists())

    def test_a_start_that_fails_disables_it_and_a_failed_disable_keeps_the_unit(self):
        name = "addystack.agent-memory-guard.service"
        self.write(self.unit, "unit")
        self.stub("systemctl", f'echo "$*" >> {self.systemctl_log}\n'
                               'case $2 in restart|disable) exit 1 ;; is-active) exit 3 ;; esac')
        with unittest.mock.patch.dict(os.environ, {"ADDYSTACK_SYSTEMCTL": str(self.stubs / "systemctl")}):
            with self.assertRaises(OSError):
                self.guard.start(self.unit)
            self.assertIn(f"--user disable {name}", self.calls())
            self.write(self.unit, "unit")
            with self.assertRaisesRegex(OSError, "couldn't disable"):
                self.guard.stop(self.unit)
        self.assertTrue(self.unit.exists())

    def test_a_unit_already_gone_and_disabled_counts_as_stopped(self):
        # The ledger still records it, as after a start that failed and removed the unit.
        self.stub("systemctl", f'echo "$*" >> {self.systemctl_log}\n'
                               'case $2 in disable|is-enabled) exit 1 ;; is-active) exit 4 ;; esac')
        with unittest.mock.patch.dict(os.environ, {"ADDYSTACK_SYSTEMCTL": str(self.stubs / "systemctl")}):
            self.guard.stop(self.unit)
        self.assertFalse(self.unit.exists())

    def test_a_systemctl_that_cant_run_never_passes_for_a_stop(self):
        with unittest.mock.patch.dict(os.environ, {"ADDYSTACK_SYSTEMCTL": str(self.home / "none")}):
            self.assertIsNone(self.guard.loaded())
            with self.assertRaises(OSError):
                self.guard.unload()

    def test_doctor_names_a_missing_stale_or_stopped_unit(self):
        resolved = {"kit": str(KIT)}
        self.assertEqual(self.guard.problems(resolved, None), [f"{self.unit} is missing"])
        self.write(self.unit, "old")
        self.assertEqual(self.guard.problems(resolved, None), [f"{self.unit} differs from the kit's"])
        self.write(self.unit, self.guard.unit_text(resolved))
        self.assertEqual(self.guard.problems(resolved, None), ["the agent memory guard isn't loaded"])
        self.guard.start(self.unit)
        self.assertEqual(self.guard.problems(resolved, None), [])


@unittest.skipUnless(sys.platform.startswith("linux"), "the systemd service is the guard's on Linux")
class LinuxGuard(Home):
    """On Linux, install writes the guard's systemd user unit, enables and starts it, and
    records it; doctor checks it; once deselected, install stops and removes it."""

    def setUp(self):
        super().setUp()
        self.env.pop("SBX_SANDBOX", None)
        self.unit = self.home / ".config/systemd/user/addystack.agent-memory-guard.service"

    def select(self, on=True):
        hooks = {"preset": "all"} if on else {"preset": "all", "disable": ["agent-memory-guard-notice"]}
        self.write(self.config, json.dumps({"hooks": hooks}))

    def calls(self):
        return self.systemctl_log.read_text().splitlines() if self.systemctl_log.exists() else []

    def test_installs_and_starts_it_then_a_second_install_changes_nothing(self):
        self.select()
        out = self.ok("install").stdout
        self.assertIn(f"changed {self.unit} (guard)", out)
        self.assertIn(f"{KIT}/hooks/agent_memory_guard.py", self.unit.read_text())
        self.assertIn("--user restart addystack.agent-memory-guard.service", self.calls())
        self.assertIn("ok    memory guard: running, with its check queue", out)
        self.assertIn('"guard": true', (self.state / "installed.json").read_text())
        self.assertFalse((self.home / ".zshenv").exists())
        before = len(self.calls())
        self.assertNotIn("(guard)", self.ok("install").stdout)
        self.assertFalse([call for call in self.calls()[before:] if call.split()[1] in ("restart", "stop")])

    def test_dry_run_names_the_unit_and_writes_nothing(self):
        self.select()
        out = self.ok("install", "--dry-run").stdout
        self.assertIn("writes the agent memory guard's systemd unit and starts it", out)
        self.assertFalse(self.unit.exists())
        self.assertEqual([call for call in self.calls() if "is-active" not in call], [])

    def test_doctor_fails_while_the_service_doesnt_run(self):
        self.select()
        self.ok("install")
        (self.home / "systemctl.active").unlink()
        result = self.cli("doctor")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the agent memory guard isn't loaded", result.stdout)
        self.assertIn("starts the agent memory guard, which isn't loaded", self.ok("install").stdout)

    def test_stops_and_removes_it_once_deselected(self):
        self.select()
        self.ok("install")
        self.select(False)
        out = self.ok("install").stdout
        self.assertIn("stops the agent memory guard and removes its unit", out)
        self.assertFalse(self.unit.exists())
        self.assertIn("--user disable addystack.agent-memory-guard.service", self.calls())
        self.assertIn("ok    memory guard: not needed", out)
        self.assertNotIn('"guard"', (self.state / "installed.json").read_text())

    def test_a_sandbox_gets_no_service(self):
        self.env["SBX_SANDBOX"] = "1"
        self.select()
        out = self.ok("install").stdout
        self.assertNotIn("(guard)", out)
        self.assertFalse(self.unit.exists())
        self.assertIn("ok    memory guard: not needed: a sandbox runs no service", out)


@unittest.skipUnless(sys.platform == "darwin", "the status page is macOS-only")
class StatusPage(Home):
    """While coordinator.statusPage is on, macOS install writes the status page's launchd
    plist, starts it, and records it in the ledger; once it's off, install stops only an
    agent it recorded. launchctl is Home's stub, and a real status_server.py answers on a
    free port, as launchd would run it, so doctor's probe has a server to find."""

    def setUp(self):
        super().setUp()
        self.plist = self.home / "Library/LaunchAgents/addystack.coordinator-status.plist"
        self.loaded = self.home / "launchctl.loaded"
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.env["ADDYSTACK_STATUS_PORT"] = str(self.port)
        self.url = f"http://localhost:{self.port}/"

    def page(self, on=True):
        self.write(self.config, json.dumps({"coordinator": {"statusPage": on}}))

    def serve(self):
        """status_server.py on the free port, over an empty orchestrate folder."""
        server = SKILLS["coordinator"] / "scripts" / "status_server.py"
        process = subprocess.Popen([sys.executable, str(server), "--port", str(self.port), "--root",
                                    str(self.home / "orchestrate")], stderr=subprocess.DEVNULL)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        for _ in range(100):
            connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            try:
                connection.request("GET", "/overview.json", headers={"Host": f"localhost:{self.port}"})
                connection.getresponse().read()
                return
            except ConnectionRefusedError:
                time.sleep(0.05)
            finally:
                connection.close()
        self.fail("status_server.py didn't answer")

    def doctor_line(self, out):
        return next(line for line in out.splitlines() if "status page:" in line)

    def calls(self):
        return self.launchctl_log.read_text().splitlines() if self.launchctl_log.exists() else []

    def test_off_by_default_nothing_is_set_up_and_status_page_prints_nothing(self):
        out = self.ok("install").stdout
        self.assertNotIn("(status-page)", out)
        self.assertIn("ok    status page: not needed: coordinator.statusPage is off on this machine", out)
        self.assertFalse(self.plist.exists())
        self.assertEqual(self.calls(), [])
        printed = self.ok("status-page")
        self.assertEqual((printed.stdout, printed.stderr), ("", ""))

    def test_the_agent_keeps_the_t3_data_folder_install_ran_with(self):
        self.page()
        self.serve()
        self.env["T3CODE_HOME"] = str(self.home / "t3-elsewhere")
        self.cli("install")
        environment = plistlib.loads(self.plist.read_bytes())["EnvironmentVariables"]
        self.assertEqual(environment["T3CODE_HOME"], str(self.home / "t3-elsewhere"))

    def test_on_writes_and_starts_it_and_records_it_then_a_second_install_changes_nothing(self):
        self.page()
        self.serve()
        out = self.ok("install").stdout
        self.assertIn(f"changed {self.plist} (status-page)\n  writes the coordinator status page's launchd plist and "
                      "starts it", out)
        plist = plistlib.loads(self.plist.read_bytes())
        server = self.home / ".claude/skills/coordinator/scripts/status_server.py"
        self.assertEqual(plist["ProgramArguments"], ["/usr/bin/python3", str(server), "--port", str(self.port)])
        self.assertEqual((plist["Label"], plist["KeepAlive"], plist["RunAtLoad"]),
                         ("addystack.coordinator-status", True, True))
        self.assertIn(f"bootstrap gui/{os.getuid()} {self.plist}", self.calls())
        self.assertTrue(self.loaded.exists())
        self.assertIs(self.json(self.state / "installed.json").get("statusPage"), True)
        self.assertIn(f"ok    status page: answering at {self.url}", out)
        self.assertEqual(self.ok("status-page").stdout, f"{self.url}\n")
        before = len(self.calls())
        again = self.ok("install").stdout
        self.assertNotIn("(status-page)", again)
        self.assertFalse([call for call in self.calls()[before:] if call.startswith(("bootstrap", "bootout"))])

    def test_an_updated_server_source_restarts_it_and_doctor_flags_the_old_one(self):
        # The server imports project.py once and keeps serving, so an update that changes
        # any source it runs has to change the plist, or the old code keeps answering.
        skill = self.home / ".claude/skills/coordinator"
        skill.unlink()
        shutil.copytree(SKILLS["coordinator"], skill)  # as an npx install copies it
        self.page()
        self.serve()
        self.ok("install")
        (skill / "scripts" / "test_project.py").write_text("# a test isn't a source it runs\n")
        self.assertNotIn("(status-page)", self.ok("install").stdout)
        with (skill / "scripts" / "project.py").open("a") as source:
            source.write("# updated\n")
        self.assertIn("differs from the kit's", self.doctor_line(self.cli("doctor").stdout))
        before = len(self.calls())
        self.assertIn("updates the coordinator status page's launchd plist and starts it", self.ok("install").stdout)
        starts = [call for call in self.calls()[before:] if call.startswith(("bootstrap", "bootout"))]
        self.assertEqual([call.split()[0] for call in starts], ["bootout", "bootout", "bootstrap"])

    def test_another_program_on_the_port_fails_doctor(self):
        self.page()
        other = subprocess.Popen([sys.executable, "-m", "http.server", str(self.port), "--bind", "127.0.0.1"],
                                 cwd=self.home, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        for _ in range(100):
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", self.port)) == 0:
                    break
            time.sleep(0.05)
        line = self.doctor_line(self.cli("install").stdout)
        self.assertTrue(line.startswith(f"FAIL  status page: {self.url} answers, but not as the status page (Server: "
                                        "SimpleHTTP"), line)

    def test_a_status_server_answering_an_error_fails_doctor(self):
        self.page()
        failing = self.home / "failing.py"
        failing.write_text(
            "import sys\nfrom http.server import BaseHTTPRequestHandler, HTTPServer\n"
            "class Handler(BaseHTTPRequestHandler):\n"
            "    def version_string(self): return 'addystack-coordinator-status'\n"
            "    def do_GET(self): self.send_response(503); self.end_headers()\n"
            "HTTPServer(('127.0.0.1', int(sys.argv[1])), Handler).serve_forever()\n")
        other = subprocess.Popen([sys.executable, str(failing), str(self.port)], stderr=subprocess.DEVNULL)
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        for _ in range(100):
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", self.port)) == 0:
                    break
            time.sleep(0.05)
        line = self.doctor_line(self.cli("install").stdout)
        self.assertTrue(line.startswith(f"FAIL  status page: the status page answers 503 at {self.url}"), line)
        self.assertEqual(self.cli("status-page").stdout, "")

    def test_off_stops_and_removes_the_agent_install_started_and_doctor_passes(self):
        self.page()
        self.serve()
        self.ok("install")
        self.page(False)
        out = self.ok("install").stdout
        self.assertIn(f"changed {self.plist} (status-page)\n  stops the coordinator status page and removes its plist: "
                      "coordinator.statusPage is off on this machine", out)
        self.assertFalse(self.plist.exists())
        self.assertFalse(self.loaded.exists())
        self.assertNotIn("statusPage", self.json(self.state / "installed.json"))
        self.assertIn("ok    status page: not needed", out)
        self.assertEqual(self.ok("status-page").stdout, "")

    def flagged_launchctl(self, fails):
        """A launchctl stub with a loaded flag per label, whose `fails` call (bootout or
        bootstrap) exits 5 for the status page only; returns the flags folder."""
        flags = self.home / "flags"
        flags.mkdir()
        for label in ("addystack.agent-memory-guard", "addystack.coordinator-status"):
            (flags / label).touch()
        self.stub("launchctl", f'''echo "$*" >> {self.launchctl_log}
case "$1 $*" in "{fails} "*coordinator-status*) exit 5 ;; esac
case $1 in
  bootout) rm -f {flags}/"${{2##*/}}" ;;
  bootstrap) base="${{3##*/}}"; touch {flags}/"${{base%.plist}}" ;;
  print) test -f {flags}/"${{2##*/}}" || exit 113 ;;
esac''')
        return flags

    def test_a_page_launchctl_cant_stop_or_load_leaves_the_memory_guard_running(self):
        for fails in ("bootout", "bootstrap"):
            with self.subTest(fails):
                self.setUp()
                self.write(self.config, json.dumps({"coordinator": {"statusPage": True}, "hooks": {"preset": "all"}}))
                self.serve()
                self.ok("install")
                guard = self.home / "Library/LaunchAgents/addystack.agent-memory-guard.plist"
                guard.write_text(guard.read_text().replace("agent_memory_guard.py", "old.py"))
                self.plist.write_text(self.plist.read_text().replace("--port", "--old-port"))
                flags = self.flagged_launchctl(fails)
                self.assertNotEqual(self.cli("install").returncode, 0)
                self.assertTrue((flags / "addystack.agent-memory-guard").exists(), "the memory guard was left unloaded")

    def test_off_leaves_an_agent_set_up_by_hand(self):
        self.write(self.plist, "<plist/>")
        self.loaded.touch()
        self.page(False)
        out = self.ok("install").stdout
        self.assertNotIn("(status-page)", out)
        self.assertTrue(self.plist.exists())
        self.assertTrue(self.loaded.exists())

    def test_nothing_answering_fails_doctor_and_status_page(self):
        self.page()
        result = self.cli("install")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(f"FAIL  status page: nothing answers at {self.url}", result.stdout)
        printed = self.cli("status-page")
        self.assertEqual((printed.returncode, printed.stdout), (1, ""))
        self.assertIn("the status page isn't answering: nothing answers at", printed.stderr)

    def test_without_the_coordinator_skill_nothing_is_written_and_doctor_names_the_install(self):
        for folder in (".claude/skills", ".agents/skills"):
            (self.home / folder / "coordinator").unlink()
        self.page()
        result = self.cli("install")
        self.assertNotIn("(status-page)", result.stdout)
        self.assertFalse(self.plist.exists())
        self.assertIn("FAIL  status page: no enabled host's skill folder has coordinator/scripts/status_server.py",
                      result.stdout)
        self.assertIn("--skill coordinator, then addystack install", result.stdout)


if __name__ == "__main__":
    unittest.main()
