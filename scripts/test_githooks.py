"""Tests for lib/githooks.py in a scratch HOME whose global git config is a scratch file
(GIT_CONFIG_GLOBAL): sync() writes one `hook.addystack-<id>-<event>` section per selected
git hook and removes the kit's others, keeping every other key in the file; drift() names
each difference and missing() each script that can't run; unsupported() reads `git help --config`; and an old
git is a stub on PATH that lists no `hook.` keys there."""
from __future__ import annotations

import os, pathlib, re, shlex, shutil, subprocess, sys, unittest, unittest.mock

from addystack_home import KIT, Home
from test_hookset import resolve

sys.path[:0] = [str(KIT / "lib")]
import githooks  # noqa: E402

GIT = shutil.which("git")
# Whether the git on PATH runs hooks from config; Debian 13's 2.47, which the kit's Dagger
# suites run, doesn't, so the checks of a commit git runs the hook on are left out there.
RUNS_CONFIG_HOOKS = githooks.unsupported() is None
SCRIPT = KIT / "hooks" / "git-identity.py"
# A user's own global config: an identity, a hook of their own, and a comment, which every
# sync keeps byte for byte.
THEIRS = "# mine\n[user]\n\tname = t\n\temail = t@acme.com\n[hook \"lint\"]\n\tevent = pre-commit\n" \
         "\tcommand = ~/bin/lint\n[alias]\n\tst = status\n"


def section(event, kit=KIT, id_="git-identity"):
    """The kit's section for a hook on event, as `git config --get-regexp` lists it."""
    name = f"hook.addystack-{id_}-{event}"
    script = f"{kit}/hooks/{id_}.py"
    return [(f"{name}.event", event), (f"{name}.command", f"test -f {script} && test -x {script} || exit 0; {script} {event}")]


# Every section after git-identity's pre-commit, in the manifest's order.
PUSH = section("pre-push") + section("pre-push", id_="approval-reminder")


class GitHooks(Home):
    def setUp(self):
        super().setUp()
        # In this process too, so githooks' git reads the scratch global config.
        patch = unittest.mock.patch.dict(os.environ, self.env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.gitconfig = pathlib.Path(self.env["GIT_CONFIG_GLOBAL"])
        self.resolved = resolve("{}")

    def listed(self):
        """Every key and value in the scratch global config, in order."""
        done = subprocess.run(["git", "config", "--global", "-z", "--list"], capture_output=True, text=True, check=True)
        return [tuple(record.split("\n", 1)) for record in done.stdout.split("\0") if record]

    def repo(self):
        """A new repository with a remote on another machine, where git-identity checks a commit."""
        repo = self.home / "repo"
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        subprocess.run(["git", "remote", "add", "origin", "https://origin.invalid/r.git"], cwd=repo, check=True)
        return repo

    def old_git(self):
        """A git first on PATH whose `help --config` lists no `hook.` keys, as one from before
        config hooks; everything else runs the real git."""
        self.stub("git", f'if [ "$1 $2" = "help --config" ]; then {shlex.quote(GIT)} help --config | grep -v "^hook\\."; '
                         f'exit 0; fi\nexec {shlex.quote(GIT)} "$@"')

    def test_a_fresh_sync_writes_each_selected_section_and_a_second_changes_nothing(self):
        wanted = section("pre-commit") + PUSH
        self.assertEqual(githooks.drift(self.resolved), [f"+ {key} {value}" for key, value in wanted])
        githooks.sync(self.resolved)
        self.assertEqual(self.listed(), wanted)
        self.assertEqual(githooks.drift(self.resolved), [])
        before = self.gitconfig.read_bytes()
        githooks.sync(self.resolved)
        self.assertEqual(self.gitconfig.read_bytes(), before)

    def test_disable_removes_the_sections_and_leaves_the_users_config_as_it_was(self):
        self.write(self.gitconfig, THEIRS)
        githooks.sync(self.resolved)
        self.assertEqual(self.listed()[:7], [("user.name", "t"), ("user.email", "t@acme.com"),
                                             ("hook.lint.event", "pre-commit"), ("hook.lint.command", "~/bin/lint"),
                                             ("alias.st", "status"), *section("pre-commit")])
        off = resolve('{ "hooks": { "disable": ["git-identity", "approval-reminder"] } }')
        self.assertEqual(githooks.drift(off), [f"- {key} {value}" for key, value in section("pre-commit") + PUSH])
        githooks.sync(off)
        self.assertEqual(self.gitconfig.read_text(), THEIRS)
        self.assertEqual(githooks.drift(off), [])

    def test_removes_sections_from_the_xdg_file_once_git_edits_the_home_file(self):
        # Without GIT_CONFIG_GLOBAL git reads both files, and edits ~/.gitconfig once it exists.
        del os.environ["GIT_CONFIG_GLOBAL"]
        xdg, home = self.home / ".config/git/config", self.home / ".gitconfig"
        self.write(xdg, THEIRS)
        githooks.sync(self.resolved)
        self.assertIn("addystack-git-identity-pre-commit", xdg.read_text())
        self.write(home, "[alias]\n\tco = checkout\n")
        self.assertEqual(githooks.config_file(), home)
        wanted = section("pre-commit") + PUSH
        off = resolve('{ "hooks": { "disable": ["git-identity", "approval-reminder"] } }')
        self.assertEqual(githooks.drift(off), [f"- {key} {value} (in {xdg})" for key, value in wanted])
        self.assertEqual(githooks.drift(self.resolved), [f"+ {key} {value}" for key, value in wanted]
                         + [f"- {key} {value} (in {xdg})" for key, value in wanted])
        githooks.sync(self.resolved)  # moves them, so git runs each hook once
        self.assertEqual(xdg.read_text(), THEIRS)
        self.assertIn("addystack-git-identity-pre-commit", home.read_text())
        self.assertEqual(githooks.drift(self.resolved), [])
        githooks.sync(off)
        self.assertEqual((xdg.read_text(), home.read_text()), (THEIRS, "[alias]\n\tco = checkout\n"))

    def test_one_global_file_under_both_names_is_synced_once(self):
        del os.environ["GIT_CONFIG_GLOBAL"]
        xdg, home = self.home / ".config/git/config", self.home / ".gitconfig"
        for file, link in ((xdg, home), (home, xdg)):
            with self.subTest(link=link):
                for path in (xdg, home):
                    path.unlink(missing_ok=True)
                self.write(file, THEIRS)
                link.symlink_to(file)
                githooks.sync(self.resolved)
                self.assertEqual(githooks.drift(self.resolved), [])
                self.assertEqual(self.listed()[5:], section("pre-commit") + PUSH)

    def test_replaces_a_section_that_differs_and_removes_one_no_longer_selected(self):
        moved = section("pre-commit", kit="/old/kit")
        self.write(self.gitconfig, THEIRS + "[hook \"addystack-git-identity-pre-commit\"]\n"
                   f"\tevent = pre-commit\n\tcommand = \"{moved[1][1]}\"\n\tenabled = false\n\tparallel\n"
                   "[hook \"addystack-retired-post-commit\"]\n\tevent = post-commit\n\tcommand = /old/kit/hooks/r.py\n")
        self.assertEqual(githooks.drift(self.resolved), [
            f"+ {section('pre-commit')[1][0]} {section('pre-commit')[1][1]}",
            *(f"+ {key} {value}" for key, value in PUSH),
            f"- {moved[1][0]} {moved[1][1]}",
            "- hook.addystack-git-identity-pre-commit.enabled false",
            "- hook.addystack-git-identity-pre-commit.parallel",
            "- hook.addystack-retired-post-commit.event post-commit",
            "- hook.addystack-retired-post-commit.command /old/kit/hooks/r.py"])
        githooks.sync(self.resolved)
        self.assertEqual(githooks.drift(self.resolved), [])
        self.assertTrue(self.gitconfig.read_text().startswith(THEIRS))
        self.assertNotIn("retired", self.gitconfig.read_text())

    def test_a_missing_script_is_missing_not_drift_and_its_command_passes(self):
        kit = self.home / "kit"  # a kit checkout from before the hook, without the script
        (kit / "hooks").mkdir(parents=True)
        gone = resolve("{}", kit=kit)
        githooks.sync(gone)
        self.assertEqual(githooks.drift(gone), [])  # nothing sync() can change
        # The kit is under HOME, so the command names it as `~/kit`, which the shell expands.
        self.assertEqual(githooks.missing(gone), [
            f"pre-commit ~/kit/hooks/git-identity.py pre-commit: {kit}/hooks/git-identity.py doesn't exist",
            f"pre-push ~/kit/hooks/git-identity.py pre-push: {kit}/hooks/git-identity.py doesn't exist",
            f"pre-push ~/kit/hooks/approval-reminder.py pre-push: {kit}/hooks/approval-reminder.py doesn't exist"])
        script = kit / "hooks" / "git-identity.py"
        repo = self.repo()
        # A file the shell can't run, then a folder, which `test -x` alone would pass.
        for make in (lambda: script.write_text("#!/bin/sh\n"), lambda: (script.unlink(), script.mkdir())):
            make()
            self.assertEqual(githooks.missing(gone)[0], "pre-commit ~/kit/hooks/git-identity.py pre-commit: "
                                                        f"{script} isn't an executable file")
            done = subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "x"], cwd=repo, capture_output=True,
                                  text=True, env={**os.environ, "GIT_AUTHOR_NAME": "v", "GIT_AUTHOR_EMAIL": "v@x",
                                                  "GIT_COMMITTER_NAME": "v", "GIT_COMMITTER_EMAIL": "v@x"})
            self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_a_kit_path_the_shell_must_quote_stays_one_word(self):
        kit = self.home / "my kit"
        (kit / "hooks").mkdir(parents=True)
        shutil.copy(SCRIPT, kit / "hooks" / "git-identity.py")
        quoted = resolve("{}", kit=kit)
        githooks.sync(quoted)
        script = f"{shlex.quote(str(kit))}/hooks/git-identity.py"
        self.assertIn(("hook.addystack-git-identity-pre-commit.command",
                       f"test -f {script} && test -x {script} || exit 0; {script} pre-commit"), self.listed())
        self.assertEqual(githooks.drift(quoted), [])
        if not RUNS_CONFIG_HOOKS:
            return
        repo = self.repo()
        done = subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "x"], cwd=repo, capture_output=True,
                              text=True, env={**os.environ, "GIT_AUTHOR_NAME": "v", "GIT_AUTHOR_EMAIL": "v@x",
                                              "GIT_COMMITTER_NAME": "v", "GIT_COMMITTER_EMAIL": "v@x"})
        self.assertEqual(done.returncode, 1)
        self.assertIn("git-identity: refused this commit", done.stderr)

    def test_unsupported_reads_git_help_config(self):
        if RUNS_CONFIG_HOOKS:
            self.assertIsNone(githooks.unsupported())
        self.old_git()
        version = subprocess.run([GIT, "--version"], capture_output=True, text=True).stdout.strip()
        version = version.replace("git version ", "", 1)  # Apple's ends in `(Apple Git-157)`
        self.assertEqual(githooks.unsupported(), f"git {version} doesn't run hooks from config")
        # An old git still gets the sections, which it ignores until an upgrade.
        githooks.sync(self.resolved)
        self.assertEqual(githooks.drift(self.resolved), [])
        os.environ["PATH"] = str(self.stubs.parent / "empty")
        self.assertEqual(githooks.unsupported(), "git isn't on PATH")
        self.assertEqual(githooks.drift(self.resolved), [])
        githooks.sync(self.resolved)  # nothing to run, so nothing to do

    def test_a_config_git_cant_read_or_write_raises(self):
        self.write(self.gitconfig, "[bad\n")
        with self.assertRaisesRegex(ValueError, "git can't read the global git config: .*bad config line 1 in file "
                                    + re.escape(str(self.gitconfig))):
            githooks.drift(self.resolved)
        os.environ["GIT_CONFIG_GLOBAL"] = str(self.home / "no-such-folder" / "gitconfig")
        with self.assertRaisesRegex(OSError, "git couldn't write .*no-such-folder/gitconfig"):
            githooks.sync(self.resolved)

    def test_config_file_is_the_one_git_writes(self):
        self.assertEqual(githooks.config_file(), self.gitconfig)
        del os.environ["GIT_CONFIG_GLOBAL"]
        xdg = self.write(self.home / ".config" / "git" / "config", THEIRS)
        self.assertEqual(githooks.config_file(), xdg)  # with no ~/.gitconfig, git writes the XDG file
        githooks.sync(self.resolved)
        self.assertIn("addystack-git-identity-pre-commit", xdg.read_text())
        self.assertFalse((self.home / ".gitconfig").exists())
        self.write(self.home / ".gitconfig", "")
        self.assertEqual(githooks.config_file(), self.home / ".gitconfig")


if __name__ == "__main__":
    unittest.main()
