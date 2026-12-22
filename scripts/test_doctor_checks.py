"""Tests for doctor's hosts, skill links, skill refs, agent, hooks, and policy tools checks in a scratch HOME:
each passes on a working install and fails with a fix line naming what to run."""
from __future__ import annotations

import json, os, pathlib, shlex, shutil, subprocess, sys, unittest

from addystack_home import KIT, SKILLS, Home

sys.path[:0] = [str(KIT / "lib")]
import githooks  # noqa: E402

GH_STACK_RULE = '{ "policy": { "repos": [ { "match": { "remote": "acme" }, "pushVia": "gh-stack" } ] } }'


class Doctor(Home):
    def check(self, name):
        """doctor's line for a check, and its fix line when it has one."""
        lines = self.cli("doctor").stdout.splitlines()
        index = next(i for i, line in enumerate(lines) if line[6:].startswith(f"{name}: "))
        fix = lines[index + 1].strip() if index + 1 < len(lines) and lines[index + 1].startswith("      fix:") else None
        return lines[index], fix

    def only_stubs_on_path(self):
        """PATH holds the stubs and links to the system commands doctor runs, and nothing else:
        a system folder such as /usr/bin can hold a real gh, claude, or codex a test hides."""
        tools = self.home / "tools"
        tools.mkdir(exist_ok=True)
        for name in ("python3", "git", "zsh"):
            found = shutil.which(name)
            if found and not (tools / name).exists():
                (tools / name).symlink_to(found)
        self.env["PATH"] = os.pathsep.join([str(self.stubs), str(tools)])


class Hosts(Doctor):
    def test_each_enabled_host_with_its_version(self):
        self.assertEqual(self.check("hosts"), ("ok    hosts: claude 1.2.3, codex 1.2.3", None))

    def test_an_enabled_host_missing_from_path_fails(self):
        (self.stubs / "codex").unlink()
        self.only_stubs_on_path()
        line, fix = self.check("hosts")
        self.assertTrue(line.startswith("FAIL  hosts: codex is enabled but not on PATH"), line)
        self.assertEqual(fix, "fix: install codex, or set hosts.codex to false in ~/.config/addystack/addystack.jsonc")

    def test_a_disabled_host_isnt_checked(self):
        (self.stubs / "codex").unlink()
        self.only_stubs_on_path()
        self.write(self.config, '{ "hosts": { "codex": false } }')
        self.assertEqual(self.check("hosts"), ("ok    hosts: claude 1.2.3", None))

    def test_a_disabled_host_on_path_is_a_warning(self):
        # A machine may carry a CLI its user doesn't run agents in, so doctor still passes.
        self.write(self.config, '{ "hosts": { "codex": false } }')
        self.assertEqual(self.check("hosts"), (
            "ok    hosts: claude 1.2.3; warning: codex is on PATH but hosts.codex is false, so an agent run in it "
            "gets no merge gates; set it to true in ~/.config/addystack/addystack.jsonc if you use it", None))


class SkillLinks(Doctor):
    linked = False

    def core(self):
        return [name for name, layer in json.loads((KIT / "core/skills.json").read_text())["skills"].items()
                if layer in ("primitive", "orchestrator")]

    def test_a_maintainers_linked_checkout_passes(self):
        self.link_skills()
        line, _ = self.check("skill links")
        self.assertTrue(line.startswith(f"ok    skill links: {len(self.core())} core skills"), line)

    def test_an_npx_install_passes(self):
        # The skills CLI copies into ~/.agents/skills and links Claude Code's folder to it.
        for name in self.core():
            shutil.copytree(SKILLS[name], self.home / ".agents/skills" / name)
            (self.home / ".claude/skills").mkdir(parents=True, exist_ok=True)
            (self.home / ".claude/skills" / name).symlink_to(f"../../.agents/skills/{name}")
        self.assertTrue(self.check("skill links")[0].startswith("ok    skill links"))

    def lock(self):
        # The addystack skill's source names the kit's, though more names came from another.
        theirs = {name: {"source": "someone/else"} for name in ("build", "tidy", "grounding")}
        self.write(self.home / ".local/state/skills/.skill-lock.json",
                   json.dumps({"version": 3, "skills": {"addystack": {"source": "acme/addystack"}, **theirs}}))

    def test_a_core_skill_the_user_didnt_install_is_a_note_not_a_failure(self):
        # D9 lets a user install some core skills with --skill, and update leaves a removed one removed.
        self.lock()
        self.write(self.config, '{ "hosts": { "codex": false } }')
        for name in self.core():
            if name not in ("address-review", "architect"):
                (self.home / ".claude/skills").mkdir(parents=True, exist_ok=True)
                (self.home / ".claude/skills" / name).symlink_to(SKILLS[name])
        line, fix = self.check("skill links")
        count = len(self.core())
        self.assertEqual(line, f"ok    skill links: ~/.claude/skills has {count - 2} of {count} core skills; not installed: "
                               "address-review, architect (npx skills add acme/addystack -g -y -a claude-code --skill "
                               "address-review architect adds them)")
        self.assertIsNone(fix)

    def test_an_installed_core_skill_missing_its_files_fails_with_the_install_command_from_the_lock(self):
        self.lock()
        self.write(self.config, '{ "hosts": { "codex": false } }')
        self.write(self.home / ".claude/skills/build/references/format.md", "left over\n")
        line, fix = self.check("skill links")
        self.assertEqual(line, "FAIL  skill links: ~/.claude/skills/build has no SKILL.md")
        self.assertEqual(fix, "fix: run npx skills add acme/addystack -g -y -a claude-code --skill build, or link each from your "
                              "checkout")

    def test_a_dangling_link_fails(self):
        for folder in (".claude/skills", ".agents/skills"):
            (self.home / folder).mkdir(parents=True)
            for name in self.core():
                (self.home / folder / name).symlink_to(SKILLS[name])
        (self.home / ".claude/skills/build").unlink()
        (self.home / ".claude/skills/build").symlink_to(self.home / "gone")
        line, fix = self.check("skill links")
        self.assertEqual(line, "FAIL  skill links: ~/.claude/skills/build is a dangling link")
        self.assertEqual(fix, "fix: remove each dangling link, then run npx skills add <the addystack repo> -g -y -a "
                              "claude-code --skill build, or link each from your checkout")


    def test_a_dangling_optional_skill_is_in_the_fix(self):
        for folder in (".claude/skills", ".agents/skills"):
            (self.home / folder).mkdir(parents=True)
            for name in self.core():
                (self.home / folder / name).symlink_to(SKILLS[name])
        (self.home / ".claude/skills/cleanest").symlink_to(self.home / "gone")
        line, fix = self.check("skill links")
        self.assertEqual(line, "FAIL  skill links: ~/.claude/skills/cleanest is a dangling link")
        self.assertEqual(fix, "fix: remove each dangling link, then run npx skills add <the addystack repo> -g -y -a "
                              "claude-code --skill cleanest, or link each from your checkout")

class SkillRefs(Doctor):
    # A machine after a branch test: 8 optional skills added from a closed PR's branch, which
    # `skills update` kept fetching, beside the kit's own entries without a ref.
    BRANCH = ["bro", "cleanest", "in-your-own-words", "ketchup", "maintain-verification-skill", "reply-shape",
              "review-artifact", "use-lakebed"]

    def lock(self, skills):
        entries = {name: {"source": "olivercederborg/addystack", "sourceType": "github", **entry}
                   for name, entry in skills.items()}
        self.write(self.home / ".local/state/skills/.skill-lock.json", json.dumps({"version": 3, "skills": entries}))

    def test_kit_skills_on_a_branch_are_a_note_naming_the_add_that_puts_them_back(self):
        self.lock({"addystack": {}, "build": {}, "tidy": {},
                   **{name: {"ref": "unattended-events"} for name in self.BRANCH}})
        line, fix = self.check("skill refs")
        self.assertEqual(line, "ok    skill refs: skills from olivercederborg/addystack pinned to a ref, which update "
                               f"keeps: {', '.join(self.BRANCH)} on unattended-events (npx skills add "
                               "olivercederborg/addystack -g -y -a claude-code codex --skill "
                               f"{' '.join(self.BRANCH)} puts each one the default branch has back on it)")
        self.assertIsNone(fix)

    def test_skills_on_the_default_branch_and_another_repos_refs_are_silent(self):
        self.lock({"addystack": {}, "build": {"ref": ""}, "tidy": {"ref": None}, "bro": {}})
        self.write(self.config, '{ "hosts": { "codex": false } }')
        lock = json.loads((self.home / ".local/state/skills/.skill-lock.json").read_text())
        lock["skills"]["their-skill"] = {"source": "someone/else", "ref": "main"}
        self.write(self.home / ".local/state/skills/.skill-lock.json", json.dumps(lock))
        self.assertEqual(self.check("skill refs"),
                         ("ok    skill refs: every skill from olivercederborg/addystack is on the default branch", None))

    def test_a_kit_on_a_test_branch_is_named_and_the_skills_on_the_default_one_are_not(self):
        # Adding from the kit's ref would move tidy onto the test branch, the state this check names.
        self.lock({"addystack": {"ref": "t3/test"}, "build": {"ref": "t3/test"}, "tidy": {}})
        self.write(self.config, '{ "hosts": { "codex": false } }')
        self.assertEqual(self.check("skill refs"),
                         ("ok    skill refs: skills from olivercederborg/addystack pinned to a ref, which update keeps: "
                          "addystack, build on t3/test (npx skills add olivercederborg/addystack -g -y -a claude-code "
                          "--skill addystack build puts each one the default branch has back on it)", None))

    def test_a_ref_naming_the_default_branch_is_a_pin_too(self):
        # Doctor can't tell offline which branch is the default, so it says pinned, not off the default branch.
        self.lock({"addystack": {"ref": "main"}})
        self.write(self.config, '{ "hosts": { "codex": false } }')
        self.assertEqual(self.check("skill refs"),
                         ("ok    skill refs: skills from olivercederborg/addystack pinned to a ref, which update keeps: "
                          "addystack on main (npx skills add olivercederborg/addystack -g -y -a claude-code --skill "
                          "addystack puts each one the default branch has back on it)", None))

    def test_without_the_kits_entry_nothing_is_checked(self):
        self.assertEqual(self.check("skill refs"),
                         ("ok    skill refs: not checked: ~/.local/state/skills/.skill-lock.json has no addystack entry",
                          None))


class Agent(Doctor):
    def setUp(self):
        super().setUp()
        self.link = self.home / ".claude/agents/work-verifier.md"
        self.link.parent.mkdir(parents=True)

    def test_passes_once_install_links_it(self):
        line, fix = self.check("agent")
        self.assertEqual(line, "FAIL  agent: ~/.claude/agents/work-verifier.md is missing; verify-work's fork needs it "
                               "to record a Done verdict")
        self.assertEqual(fix, "fix: addystack install")
        self.cli("install")
        self.assertEqual(self.check("agent"),
                         ("ok    agent: ~/.claude/agents/work-verifier.md is the work-verifier agent, through "
                          "~/.claude/skills/verify-work/agents/work-verifier.md", None))

    def test_a_link_to_the_old_repo_root_path_fails(self):
        self.link.symlink_to("/old/kit/agents/work-verifier.md")
        line, fix = self.check("agent")
        self.assertTrue(line.startswith("FAIL  agent: ~/.claude/agents/work-verifier.md links to "
                                        "/old/kit/agents/work-verifier.md, not ~/.claude/skills/verify-work/agents/"
                                        "work-verifier.md"), line)
        self.assertEqual(fix, "fix: addystack install")

    def test_a_link_to_an_older_copy_of_the_agent_fails(self):
        # The old repo-root copy still reads as the agent while a kit checkout keeps it.
        old = self.home / "kit/agents/work-verifier.md"
        old.parent.mkdir(parents=True)
        old.write_text((SKILLS["verify-work"] / "agents/work-verifier.md").read_text())
        self.link.symlink_to(old)
        line, fix = self.check("agent")
        self.assertTrue(line.startswith(f"FAIL  agent: ~/.claude/agents/work-verifier.md links to {old}, not "), line)
        self.assertEqual(fix, "fix: addystack install")

    def test_a_file_that_isnt_the_agent_fails_and_one_that_is_passes(self):
        self.link.write_text("---\nname: my-reviewer\n---\n")
        self.assertEqual(self.check("agent")[1], "fix: move ~/.claude/agents/work-verifier.md aside, then run "
                                                 "addystack install")
        self.link.write_text((SKILLS["verify-work"] / "agents/work-verifier.md").read_text())
        self.assertEqual(self.check("agent"),
                         ("ok    agent: ~/.claude/agents/work-verifier.md is the work-verifier agent", None))

    def test_a_verify_work_without_the_agent_fails_with_its_install_command(self):
        (self.home / ".claude/skills/verify-work").unlink()
        self.write(self.home / ".claude/skills/verify-work/SKILL.md", (SKILLS["verify-work"] / "SKILL.md").read_text())
        self.assertEqual(self.check("agent")[1], "fix: run npx skills add <the addystack repo> -g -y -a claude-code --skill "
                                                 "verify-work, then addystack install")

    def test_a_link_to_verify_works_missing_copy_says_the_copy_is_missing(self):
        (self.home / ".claude/skills/verify-work").unlink()
        self.write(self.home / ".claude/skills/verify-work/SKILL.md", (SKILLS["verify-work"] / "SKILL.md").read_text())
        self.link.symlink_to(self.home / ".claude/skills/verify-work/agents/work-verifier.md")
        self.assertEqual(self.check("agent"),
                         ("FAIL  agent: ~/.claude/agents/work-verifier.md links to ~/.claude/skills/verify-work/agents/"
                          "work-verifier.md, which is missing; verify-work's fork needs it to record a Done verdict",
                          "fix: run npx skills add <the addystack repo> -g -y -a claude-code --skill verify-work, then addystack "
                          "install"))

    def test_a_link_to_verify_works_corrupt_copy_says_to_reinstall_verify_work(self):
        (self.home / ".claude/skills/verify-work").unlink()
        self.write(self.home / ".claude/skills/verify-work/SKILL.md", (SKILLS["verify-work"] / "SKILL.md").read_text())
        self.write(self.home / ".claude/skills/verify-work/agents/work-verifier.md", "corrupt agent\n")
        self.link.symlink_to(self.home / ".claude/skills/verify-work/agents/work-verifier.md")
        self.assertEqual(self.check("agent"),
                         ("FAIL  agent: ~/.claude/agents/work-verifier.md links to ~/.claude/skills/verify-work/agents/"
                          "work-verifier.md, which isn't the work-verifier agent; verify-work's fork needs it to "
                          "record a Done verdict",
                          "fix: run npx skills add <the addystack repo> -g -y -a claude-code --skill verify-work, then addystack "
                          "install"))

    def test_a_file_that_differs_from_verify_works_copy_fails(self):
        self.link.write_text("---\nname: work-verifier\n---\nAn older copy.\n")
        self.assertEqual(self.check("agent"),
                         ("FAIL  agent: ~/.claude/agents/work-verifier.md differs from ~/.claude/skills/verify-work/"
                          "agents/work-verifier.md, so it's an older or edited copy; verify-work's fork needs it to "
                          "record a Done verdict",
                          "fix: move ~/.claude/agents/work-verifier.md aside, then run addystack install"))

    def test_a_copy_of_the_agent_beside_verify_work_without_its_copy_fails(self):
        self.link.write_text("---\nname: work-verifier\n---\nAn older copy.\n")
        (self.home / ".claude/skills/verify-work").unlink()
        self.write(self.home / ".claude/skills/verify-work/SKILL.md", (SKILLS["verify-work"] / "SKILL.md").read_text())
        self.assertEqual(self.check("agent")[1], "fix: move ~/.claude/agents/work-verifier.md aside, then run npx "
                                                 "skills add <the addystack repo> -g -y -a claude-code --skill verify-work, then "
                                                 "addystack install")

    def test_a_copy_of_the_agent_without_verify_work_needs_nothing(self):
        self.link.write_text("---\nname: work-verifier\n---\nAn older copy.\n")
        (self.home / ".claude/skills/verify-work").unlink()
        self.assertEqual(self.check("agent"), ("ok    agent: not needed: verify-work isn't in ~/.claude/skills", None))

    def test_without_verify_work_nothing_needs_the_agent(self):
        (self.home / ".claude/skills/verify-work").unlink()
        self.assertEqual(self.check("agent"), ("ok    agent: not needed: verify-work isn't in ~/.claude/skills", None))

    def test_a_disabled_claude_host_needs_none(self):
        self.write(self.config, '{ "hosts": { "claude": false } }')
        self.assertEqual(self.check("agent"), ("ok    agent: not needed: the claude host is off", None))


class Hooks(Doctor):
    def test_missing_settings_fail_until_install(self):
        line, fix = self.check("hooks")
        self.assertTrue(line.startswith("FAIL  hooks: claude: "), line)
        self.assertEqual(fix, "fix: addystack install")
        self.cli("install")
        self.assertEqual(self.check("hooks"), ("ok    hooks: match the selection", None))

    def test_disable_all_hooks_fails_until_removed(self):
        self.cli("install")
        settings = self.json(self.settings)
        self.settings.write_text(json.dumps({**settings, "disableAllHooks": True}))
        self.assertEqual(self.check("hooks"), (
            "FAIL  hooks: claude: disableAllHooks is true in ~/.claude/settings.json, so no hook runs, the merge "
            "gates included", "fix: remove disableAllHooks from ~/.claude/settings.json"))
        self.settings.write_text(json.dumps({**settings, "disableAllHooks": False}))
        self.assertEqual(self.check("hooks"), ("ok    hooks: match the selection", None))

    def test_a_disable_of_a_locked_gate_is_a_note(self):
        self.write(self.config, '{ "hooks": { "disable": ["merge-gate", "stack-gate"] } }')
        self.cli("install")
        self.assertEqual(self.check("hooks"), ("ok    hooks: match the selection; hooks.disable names merge-gate, "
                                               "which can't be turned off, so it stays installed", None))
        self.assertIn("merge-gate.py", json.dumps(self.json(self.settings)))
        self.assertNotIn("stack-gate.py", json.dumps(self.json(self.settings)))

    def test_a_hook_removed_by_hand_fails(self):
        self.cli("install")
        settings = self.json(self.settings)
        settings["hooks"].pop("PreToolUse")
        self.settings.write_text(json.dumps(settings))
        line, _ = self.check("hooks")
        self.assertIn(f"claude: missing PreToolUse {KIT}/hooks/", line)

    def codex_lists(self, hooks):
        """A codex stub whose app-server lists these hooks."""
        (self.stubs / "codex").write_text(f"""#!{sys.executable}
import json, sys
if sys.argv[1:] != ["app-server"]:
    sys.exit(print("1.2.3"))
hooks = json.loads({json.dumps(json.dumps(hooks))})
for line in sys.stdin:
    id_ = json.loads(line).get("id")
    if id_:
        print(json.dumps({{"id": id_, "result": {{"data": [{{"hooks": hooks, "errors": []}}]}}}}), flush=True)
""")

    def test_a_kit_hook_codex_wont_run_fails_with_the_trust_fix(self):
        # Codex review of r165: Codex keys a hook's trust and enabled state by its position,
        # so removing the entries above merge-gate and ready-gate passes both theirs.
        self.cli("install")
        source = str(self.codex_hooks.resolve())
        [(merge, ready, push, stack, t3_merge)] = [[hook["command"] for group in groups for hook in group["hooks"]]
                                         for event, groups in self.json(self.codex_hooks)["hooks"].items()]
        kit = {"eventName": "preToolUse", "sourcePath": source}
        self.codex_lists([{**kit, "key": "0", "command": merge, "trustStatus": "modified", "enabled": True},
                          {**kit, "key": "1", "command": ready, "trustStatus": "trusted", "enabled": False},
                          {**kit, "key": "2", "command": push, "trustStatus": "trusted", "enabled": True},
                          {**kit, "key": "3", "command": stack, "trustStatus": "trusted", "enabled": True},
                          {**kit, "key": "4", "command": t3_merge, "trustStatus": "trusted", "enabled": True},
                          # The user's own hook on a kit script, disabled, and an admin's: not the kit's entries.
                          {**kit, "key": "u", "command": merge, "trustStatus": "trusted", "enabled": False,
                           "sourcePath": str(self.home / ".codex/config.toml")},
                          {**kit, "key": "m", "command": "/opt/audit", "trustStatus": "managed", "enabled": True,
                           "sourcePath": "/etc/codex/requirements.toml"}])
        self.assertEqual(self.check("hooks"), (f"FAIL  hooks: codex: PreToolUse {merge} is modified; "
                                               f"codex: PreToolUse {ready} is disabled", self.CODEX_FIX))
        # A codex that can't answer, like the version stub, leaves the check to drift alone.
        self.stub("codex", "echo 1.2.3")
        self.assertEqual(self.check("hooks"), ("ok    hooks: match the selection", None))

    def test_a_kit_hook_codex_doesnt_load_fails(self):
        # Codex review of r165: with `[features] hooks = false`, Codex lists no hooks at all.
        self.cli("install")
        self.codex_lists([])
        line, fix = self.check("hooks")
        self.assertEqual([part.rsplit("/", 1)[-1] for part in line.removeprefix("FAIL  hooks: ").split("; ")],
                         ["merge-gate.py isn't loaded", "ready-gate.py isn't loaded", "push-gate.py isn't loaded",
                          "stack-gate.py isn't loaded", "merge-gate.py --t3 isn't loaded"])
        self.assertEqual(fix, self.CODEX_FIX)

    CODEX_FIX = ("fix: trust and enable each in codex's /hooks; for one that isn't loaded, check "
                 "`[features] hooks` in its config.toml and that hooks.json parses")


# Whether the git on PATH runs hooks from config; doctor reports one that doesn't as off.
RUNS_CONFIG_HOOKS = githooks.unsupported() is None


class GitHooks(Doctor):
    def old_git(self):
        """A git first on PATH whose `help --config` lists no `hook.` keys, as one from before
        config hooks; everything else runs the real git."""
        git = shlex.quote(shutil.which("git"))
        self.stub("git", f'if [ "$1 $2" = "help --config" ]; then {git} help --config | grep -v "^hook\\."; exit 0; fi\n'
                         f'exec {git} "$@"')

    @unittest.skipUnless(RUNS_CONFIG_HOOKS, "the git on PATH doesn't run hooks from config")
    def test_ok_naming_the_hooks_and_their_events_once_installed(self):
        line, fix = self.check("git hooks")
        self.assertTrue(line.startswith("FAIL  git hooks: + hook.addystack-git-identity-pre-commit.event pre-commit; "),
                        line)
        self.assertEqual(fix, "fix: addystack install")
        self.cli("install")
        self.assertEqual(self.check("git hooks"), ("ok    git hooks: git-identity on pre-commit and pre-push; "
                                                    "approval-reminder on pre-push", None))

    def test_not_needed_when_none_is_selected_and_nothing_is_installed(self):
        self.cli("install")
        self.write(self.config, '{ "hooks": { "disable": ["git-identity", "approval-reminder"] } }')
        line, fix = self.check("git hooks")
        self.assertTrue(line.startswith("FAIL  git hooks: - hook.addystack-git-identity-pre-commit.event pre-commit; "),
                        line)
        self.assertEqual(fix, "fix: addystack install")
        self.cli("install")
        self.assertEqual(self.check("git hooks"), ("ok    git hooks: not needed: no git hook is selected", None))

    def test_a_missing_script_fails_and_is_no_change_for_install(self):
        kit = self.home / "kit"  # a kit without the script, as a checkout from before the hook
        shutil.copytree(KIT, kit, ignore=shutil.ignore_patterns("__pycache__"))
        (kit / "hooks" / "git-identity.py").unlink()
        self.assertIn("(git-hooks)", self.cli("install", bin_=kit / "bin" / "addystack").stdout)
        self.assertNotIn("(git-hooks)", self.cli("install", bin_=kit / "bin" / "addystack").stdout)
        lines = self.cli("doctor", bin_=kit / "bin" / "addystack").stdout.splitlines()
        line = next(line for line in lines if line[6:].startswith("git hooks: "))
        self.assertEqual(line, f"FAIL  git hooks: pre-commit ~/kit/hooks/git-identity.py pre-commit: "
                               f"{kit}/hooks/git-identity.py doesn't exist; pre-push ~/kit/hooks/git-identity.py "
                               f"pre-push: {kit}/hooks/git-identity.py doesn't exist")
        self.assertEqual(lines[lines.index(line) + 1].strip(), "fix: restore each script, executable, in the kit, or "
                         "add its hook to hooks.disable in ~/.config/addystack/addystack.jsonc")

    def test_a_global_git_config_git_cant_read_fails_naming_the_file(self):
        config = pathlib.Path(self.env["GIT_CONFIG_GLOBAL"])
        config.write_text("[bad\n")
        line, fix = self.check("git hooks")
        self.assertTrue(line.startswith("FAIL  git hooks: git can't read the global git config: "), line)
        self.assertIn(f"bad config line 1 in file {config}", line)
        self.assertEqual(fix, "fix: fix the file git names, then run addystack install")

    def test_a_git_without_config_hooks_passes_saying_the_hooks_are_off_and_drift_still_fails(self):
        self.old_git()
        line, fix = self.check("git hooks")
        self.assertTrue(line.startswith("FAIL  git hooks: + hook.addystack-git-identity-pre-commit.event pre-commit; "),
                        line)
        self.assertEqual(fix, "fix: addystack install")
        self.ok("install")  # install exits with doctor's code
        version = subprocess.run([shutil.which("git"), "--version"], capture_output=True, text=True,
                                 env=self.env).stdout.strip().replace("git version ", "", 1)
        self.assertEqual(self.check("git hooks"), (
            f"ok    git hooks: off: git {version} doesn't run hooks from config; upgrade git to turn git-identity and "
            "approval-reminder on",
            None))


class PolicyTools(Doctor):
    def test_nothing_is_needed_without_a_gh_stack_rule(self):
        self.only_stubs_on_path()
        self.assertEqual(self.check("policy tools"), ("ok    policy tools: none needed", None))

    def test_a_gh_stack_rule_needs_gh(self):
        self.only_stubs_on_path()
        self.write(self.config, GH_STACK_RULE)
        line, fix = self.check("policy tools")
        self.assertEqual(line, "FAIL  policy tools: gh isn't on PATH, and a rule pushes through gh stack")
        self.assertEqual(fix, "fix: install the GitHub CLI (https://cli.github.com), then gh extension install "
                              "github/gh-stack")

    def test_a_gh_stack_rule_needs_the_extension(self):
        self.stub("gh", '[ "$1" = stack ] && exit 1; echo gh 2.0')
        self.write(self.config, GH_STACK_RULE)
        self.assertEqual(self.check("policy tools"),
                         ("FAIL  policy tools: gh stack isn't installed, and a rule pushes through gh stack",
                          "fix: gh extension install github/gh-stack"))

    def test_gh_and_the_extension_pass(self):
        self.stub("gh", "echo ok")
        self.write(self.config, GH_STACK_RULE)
        self.assertEqual(self.check("policy tools"), ("ok    policy tools: gh and gh stack", None))


if __name__ == "__main__":
    unittest.main()
