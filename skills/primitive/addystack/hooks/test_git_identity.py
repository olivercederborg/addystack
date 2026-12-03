"""Tests for git-identity.py, each against real temporary repositories with the script wired
as git runs it from config: a `hook.<name>` section per event in a scratch global config
(GIT_CONFIG_GLOBAL), so the caller's own git config and hooks are never read. The clone
reaches its origin through git's `ext::` transport, which runs `git receive-pack` on the
bare repository here, under a URL the script reads as another machine's.

Dec 1, 2026: a verifier ran `git config user.email v@x` in a linked worktree of a work
repo, which shares the repo's config, and every worktree then committed and pushed as v.
PreCommit replays it."""
import os, pathlib, shlex, shutil, subprocess, sys, tempfile, unittest

HOOKS = pathlib.Path(__file__).resolve().parent
SCRIPT = HOOKS / "git-identity.py"
# Whether this git runs hooks from config. One that doesn't, such as Debian 13's 2.47, runs the
# script from a hooks folder the scratch global config names instead, with the same
# arguments, stdin, and environment.
CONFIG_HOOKS = "hook.<friendly-name>.command" in subprocess.run(
    ["git", "help", "--config"], capture_output=True, text=True).stdout.split("\n")
V = {"GIT_AUTHOR_NAME": "v", "GIT_AUTHOR_EMAIL": "v@x", "GIT_COMMITTER_NAME": "v", "GIT_COMMITTER_EMAIL": "v@x"}


class Repo(unittest.TestCase):
    """A clone of a bare origin on another machine, as the script reads its URL, whose main
    holds one commit, pushed, under a global config that names `t <t@acme.com>` and wires
    the script for both events."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = pathlib.Path(folder.name).resolve()
        # No GIT_* or EMAIL from the caller: a hook running this suite sets GIT_DIR, and an
        # identity in the environment would win over the config these tests write.
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_") and key != "EMAIL"}
        self.global_config = self.dir / "gitconfig"
        self.env.update(GIT_CONFIG_GLOBAL=str(self.global_config), GIT_CONFIG_NOSYSTEM="1")
        self.configure(self.global_config, identity=True)
        self.origin, self.repo = self.dir / "origin", self.dir / "repo"
        self.git("init", "-q", "--bare", "-b", "main", str(self.origin), cwd=self.dir)
        self.git("init", "-q", "-b", "main", str(self.repo), cwd=self.dir)
        self.url = f"ext::git %s {self.origin}"
        self.git("remote", "add", "origin", self.url)
        self.remote_head = self.commit_as("first")
        self.git("push", "-q", "origin", "main")

    def configure(self, path, identity):
        """Wires the script for both events, allows the `ext::` transport, and with identity
        `t <t@acme.com>`, in the config at path: as hook sections, or on a git without them,
        through core.hooksPath."""
        if CONFIG_HOOKS:
            settings = [("hook.identity-commit.event", "pre-commit"),
                        ("hook.identity-commit.command", f"{shlex.quote(str(SCRIPT))} pre-commit"),
                        ("hook.identity-push.event", "pre-push"),
                        ("hook.identity-push.command", f"{shlex.quote(str(SCRIPT))} pre-push")]
        else:
            folder = self.dir / "hooks"
            folder.mkdir(exist_ok=True)
            for event in ("pre-commit", "pre-push"):
                (folder / event).write_text(f'#!/bin/sh\nexec {shlex.quote(str(SCRIPT))} {event} "$@"\n')
                (folder / event).chmod(0o755)
            settings = [("core.hooksPath", str(folder))]
        settings.append(("protocol.ext.allow", "always"))
        if identity:
            settings += [("user.name", "t"), ("user.email", "t@acme.com")]
        for key, value in settings:
            self.git("config", "--file", str(path), key, value, cwd=self.dir)

    def git(self, *args, cwd=None, check=True, **env):
        done = subprocess.run(["git", *args], cwd=cwd or self.repo, capture_output=True, text=True,
                              env={**self.env, **env}, stdin=subprocess.DEVNULL)
        if check and done.returncode:
            raise AssertionError(f"git {' '.join(args)} failed: {done.stderr}")
        return done.stdout.strip()

    def commit(self, message, *flags, cwd=None, **identity):
        """A commit through git, hooks and all; its result, which fails on a refusal."""
        return subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", message, *flags], cwd=cwd or self.repo,
                              capture_output=True, text=True, env={**self.env, **identity}, stdin=subprocess.DEVNULL)

    def commit_as(self, message, **identity):
        """A commit under identity that skips pre-commit, as a rebase's would; its sha."""
        done = self.commit(message, "--no-verify", **identity)
        self.assertEqual(done.returncode, 0, done.stderr)
        return self.git("rev-parse", "HEAD")

    def push(self, *args, cwd=None):
        return subprocess.run(["git", "push", "-q", *args], cwd=cwd or self.repo, capture_output=True, text=True,
                              env=self.env, stdin=subprocess.DEVNULL)

    def refused(self, done):
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        return done.stderr

    def run_script(self, event, stdin="", url=None):
        """The script run straight, as git would run it for a push to url, origin's by
        default, with stdin."""
        return subprocess.run([sys.executable, str(SCRIPT), event, "origin", url or self.url], cwd=self.repo,
                              capture_output=True, text=True, env=self.env, input=stdin)


class PreCommit(Repo):
    def test_refuses_a_placeholder_set_through_a_linked_worktree_and_names_the_shared_config(self):
        worktree = self.dir / "verifier"
        self.git("worktree", "add", "-q", "--detach", str(worktree), "main")
        self.git("config", "user.email", "v@x", cwd=worktree)  # what the verifier ran
        config = os.path.realpath(self.repo / ".git" / "config")
        for where in (self.repo, worktree, self.repo):
            with self.subTest(where=where):
                said = self.refused(self.commit("as v", cwd=where))
                self.assertEqual(said, "git-identity: refused this commit, since it would record a placeholder email, "
                                       "one no mail reaches:\n"
                                       f"- `t <v@x>` as author and committer, from `user.email` in {config}: unset it "
                                       "there, or set your own address in its place\n")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.remote_head)  # nothing was committed
        self.git("config", "--unset", "user.email")
        self.assertEqual(self.commit("as t").returncode, 0)

    def test_checks_only_a_repository_with_a_remote_on_another_machine(self):
        fixture = self.dir / "fixture"
        self.git("init", "-q", str(fixture), cwd=self.dir)
        self.assertEqual(self.commit("no remote", cwd=fixture, **V).returncode, 0)
        for url in (str(self.origin), f"file://{self.origin}", "../origin"):
            with self.subTest(url=url):
                self.git("remote", "remove", "origin", cwd=fixture, check=False)
                self.git("remote", "add", "origin", url, cwd=fixture)
                done = self.commit("remote on this machine", cwd=fixture, **V)
                self.assertEqual((done.returncode, done.stderr), (0, ""))
        for url in ("https://origin.invalid/r.git", "ssh://origin.invalid/r.git", "origin.invalid:r.git"):
            with self.subTest(url=url):
                self.git("remote", "set-url", "origin", url, cwd=fixture)
                said = self.refused(self.commit("remote elsewhere", cwd=fixture, **V))
                self.assertIn("- `v <v@x>` as author, from `GIT_AUTHOR_EMAIL` in the environment", said)
        # A path URL whose push URL git rewrites to another machine's.
        self.git("remote", "set-url", "origin", "/srv/r.git", cwd=fixture)
        self.assertEqual(self.commit("remote on this machine", cwd=fixture, **V).returncode, 0)
        self.git("config", "--file", str(self.global_config), "url.ssh://origin.invalid/.pushInsteadOf", "/srv/",
                 cwd=self.dir)
        self.refused(self.commit("pushes elsewhere", cwd=fixture, **V))

    def test_names_an_environment_variable_and_the_environments_git_config(self):
        for identity, email, roles, source in [
                ({"GIT_AUTHOR_EMAIL": "v@x"}, "v@x", "author",
                 "from `GIT_AUTHOR_EMAIL` in the environment, `--author`, or the commit an `--amend` or `-C` reuses: "
                 "commit with your own address instead"),
                ({"GIT_COMMITTER_EMAIL": "t@x.invalid"}, "t@x.invalid", "committer",
                 "from `GIT_COMMITTER_EMAIL` in the environment: unset it, or set your own address in it"),
                ({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "user.email", "GIT_CONFIG_VALUE_0": "v@x"}, "v@x",
                 "author and committer", "from `user.email` in the command line's or the environment's git config "
                                         "(`git -c`, `GIT_CONFIG_COUNT`, or `GIT_CONFIG_PARAMETERS`): unset it there")]:
            with self.subTest(identity=identity):
                said = self.refused(self.commit("as v", **identity))
                self.assertIn(f"- `t <{email}>` as {roles}, {source}", said)
                self.assertEqual(len(said.splitlines()), 2, said)
        self.assertIn("as author, from `GIT_AUTHOR_EMAIL` in the environment, `--author`",
                      self.refused(self.commit("as v", "--author", "v <v@x>")))
        self.assertIn("from `user.email` in the command line's or the environment's git config",
                      self.refused(subprocess.run(["git", "-c", "user.email=v@x", "commit", "-q", "--allow-empty", "-m", "v"],
                                                  cwd=self.repo, capture_output=True, text=True, env=self.env)))
        # Git reads EMAIL after every config file, so a global config without user.email.
        bare = self.dir / "no-email"
        self.configure(bare, identity=False)
        self.env.update(GIT_CONFIG_GLOBAL=str(bare), GIT_AUTHOR_NAME="t", GIT_COMMITTER_NAME="t")
        self.assertIn("- `t <t@box.local>` as author and committer, from `EMAIL` in the environment: unset it",
                      self.refused(self.commit("as t", EMAIL="t@box.local")))
        self.assertEqual(self.commit("as t", EMAIL="t@acme.com").returncode, 0)

    def test_names_the_roles_own_key_before_user_email(self):
        self.git("config", "author.email", "v@x")
        config = os.path.realpath(self.repo / ".git" / "config")
        self.assertIn(f"- `t <v@x>` as author, from `author.email` in {config}: unset it there",
                      self.refused(self.commit("as v")))

    def test_names_a_config_file_whose_path_git_would_quote(self):
        config = self.dir / "é" / "gitconfig"  # `--show-origin` without -z prints it as "\303\251"
        config.parent.mkdir()
        self.configure(config, identity=False)
        self.git("config", "--file", str(config), "user.email", "v@x")
        self.env.update(GIT_CONFIG_GLOBAL=str(config), GIT_AUTHOR_NAME="t", GIT_COMMITTER_NAME="t")
        self.assertIn(f"from `user.email` in {config}: unset it there", self.refused(self.commit("as v")))

    def test_passes_a_real_identity_and_an_event_it_doesnt_check(self):
        self.assertEqual(self.commit("as t").returncode, 0)
        for argv in (["post-commit"], []):
            with self.subTest(argv=argv):
                done = subprocess.run([sys.executable, str(SCRIPT), *argv], cwd=self.repo, capture_output=True,
                                      text=True, env={**self.env, **V})
                self.assertEqual((done.returncode, done.stderr), (0, ""))


class PrePush(Repo):
    def test_refuses_a_push_that_sends_a_placeholder_commit_naming_each_under_its_role(self):
        both = self.commit_as("both", **V)
        committed = self.commit_as("committed by v", GIT_COMMITTER_NAME="v", GIT_COMMITTER_EMAIL="v@x")
        authored = self.commit_as("authored by v", GIT_AUTHOR_NAME="v", GIT_AUTHOR_EMAIL="v@x")
        clean = self.commit_as("clean")
        self.assertEqual(self.refused(self.push("origin", "main")),
                         "git-identity: refused this push, since it sends commits with a placeholder email, one no "
                         "mail reaches; rewrite each with your own address, then push again:\n"
                         f"- `v <v@x>` as author, in 1 commit:\n    {authored[:10]} authored by v\n"
                         f"- `v <v@x>` as committer, in 1 commit:\n    {committed[:10]} committed by v\n"
                         f"- `v <v@x>` as author and committer, in 1 commit:\n    {both[:10]} both\n"
                         f"error: failed to push some refs to '{self.url}'\n")
        self.assertNotIn(clean[:10], self.refused(self.push("origin", "main")))
        self.assertEqual(self.git("rev-parse", "main", cwd=self.origin), self.remote_head)

    def test_a_push_to_this_machine_passes_and_one_elsewhere_is_refused(self):
        made = self.commit_as("by v", **V)
        mirror = self.dir / "mirror:1"  # a colon after a slash, which git reads as a path
        self.git("init", "-q", "--bare", str(mirror), cwd=self.dir)
        for url, ref in ((str(mirror), "path"), (f"file://{mirror}", "file")):
            with self.subTest(url=url):
                done = self.push(url, f"main:refs/heads/{ref}")
                self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(self.git("rev-parse", "path", cwd=mirror), made)
        sends = f"refs/heads/main {made} refs/heads/main {self.remote_head}\n"
        for url in ("https://origin.invalid/r.git", "ssh://origin.invalid/r.git", "origin.invalid:r.git"):
            with self.subTest(url=url):
                self.assertIn(f"    {made[:10]} by v\n", self.refused(self.run_script("pre-push", sends, url=url)))

    def test_a_commit_pushed_only_to_a_remote_on_this_machine_is_still_read(self):
        made = self.commit_as("by v", **V)
        mirror = self.dir / "mirror"
        self.git("init", "-q", "--bare", str(mirror), cwd=self.dir)
        self.git("remote", "add", "mirror", str(mirror))
        self.assertEqual(self.push("mirror", "main").returncode, 0)
        self.assertEqual(self.git("rev-parse", "refs/remotes/mirror/main"), made)  # a tracking ref now holds it
        self.assertIn(f"    {made[:10]} by v\n", self.refused(self.push("origin", "main")))
        # A remote elsewhere whose name `--remotes` would read as a pattern over every remote's refs.
        self.git("config", "remote.*.url", "https://origin.invalid/r.git")
        self.assertIn(f"    {made[:10]} by v\n", self.refused(self.push("origin", "main")))

    def test_passes_a_clean_commit_on_an_already_pushed_placeholder_with_no_tracking_ref(self):
        self.commit_as("pushed by v", **V)
        self.assertEqual(self.push("--no-verify", "origin", "main").returncode, 0)
        self.git("update-ref", "-d", "refs/remotes/origin/main")  # as a clone that tracks no ref for it
        self.commit_as("clean on top")
        done = self.push("origin", "main")
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_a_branch_rebased_onto_someone_elses_placeholder_commit_reads_only_its_own(self):
        self.git("checkout", "-q", "-b", "feature")
        self.commit_as("feature")
        self.assertEqual(self.push("origin", "feature").returncode, 0)
        other = self.dir / "other"  # someone else's clone, whose push the remote's main already holds
        self.git("clone", "-q", str(self.origin), str(other), cwd=self.dir)
        self.assertEqual(self.commit("theirs by v", "--no-verify", cwd=other, **V).returncode, 0)
        self.assertEqual(self.push("--no-verify", "origin", "main", cwd=other).returncode, 0)
        self.git("fetch", "-q", "origin")
        self.git("rebase", "-q", "origin/main")
        done = self.push("--force", "origin", "feature")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        mine = self.commit_as("mine by v", **V)
        said = self.refused(self.push("origin", "feature"))
        self.assertIn(f"- `v <v@x>` as author and committer, in 1 commit:\n    {mine[:10]} mine by v\n", said)

    def test_a_new_branch_reads_only_commits_no_remote_tracking_ref_holds(self):
        self.commit_as("pushed by v", **V)
        self.assertEqual(self.push("--no-verify", "origin", "main").returncode, 0)
        self.git("checkout", "-q", "-b", "feature")
        self.commit_as("clean")
        self.assertEqual(self.push("origin", "feature").returncode, 0)
        self.git("checkout", "-q", "-b", "second")
        made = self.commit_as("unpushed by v", **V)
        said = self.refused(self.push("origin", "second"))
        self.assertIn(f"- `v <v@x>` as author and committer, in 1 commit:\n    {made[:10]} unpushed by v\n", said)

    def test_reads_a_push_whose_refspec_names_a_commit_by_an_expression_with_spaces(self):
        self.commit_as("fix bug")
        self.commit_as("later\n\nits body")
        for source in ("HEAD^{/fix bug}", "HEAD^{/later\n\nits}"):
            with self.subTest(source=source):
                done = self.push("origin", f"{source}:refs/heads/picked")
                self.assertEqual((done.returncode, done.stderr), (0, ""))
        made = self.commit_as("fix by v", **V)
        self.assertIn(f"    {made[:10]} fix by v\n", self.refused(self.push("origin", "HEAD^{/fix by}:refs/heads/picked")))

    def test_a_deletion_passes(self):
        self.git("checkout", "-q", "-b", "obsolete")
        self.commit_as("by v", **V)
        self.assertEqual(self.push("--no-verify", "origin", "obsolete").returncode, 0)
        self.git("update-ref", "-d", "refs/remotes/origin/obsolete")  # so a read of the local branch would find v's
        done = self.push("origin", "--delete", "obsolete")
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_a_force_push_over_commits_it_never_fetched_reads_what_no_tracking_ref_holds(self):
        other = self.dir / "other"
        self.git("clone", "-q", str(self.origin), str(other), cwd=self.dir)
        self.git("commit", "-q", "--allow-empty", "-m", "theirs", cwd=other)
        self.assertEqual(self.push("origin", "main", cwd=other).returncode, 0)
        theirs = self.git("rev-parse", "HEAD", cwd=other)
        self.assertNotEqual(subprocess.run(["git", "cat-file", "-e", theirs], cwd=self.repo, env=self.env).returncode, 0)
        made = self.commit_as("by v", **V)
        self.assertIn(f"    {made[:10]} by v\n", self.refused(self.push("--force", "origin", "main")))
        self.git("reset", "-q", "--hard", self.remote_head)
        self.commit_as("clean")
        done = self.push("--force", "origin", "main")
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_a_graft_and_a_replace_ref_hide_nothing(self):
        hidden = self.commit_as("by v", **V)
        self.commit_as("clean on top")
        self.git("replace", "--graft", "HEAD", self.remote_head)  # git log now skips v's commit, and the push sends it
        self.assertNotIn(hidden, self.git("log", "--format=%H", "HEAD", "--not", "--remotes"))
        denied = f"- `v <v@x>` as author and committer, in 1 commit:\n    {hidden[:10]} by v\n"
        self.assertIn(denied, self.refused(self.push("origin", "HEAD:main")))
        self.git("replace", "-d", "HEAD")
        # The grafts file that replace refs succeeded.
        (self.repo / ".git" / "info").mkdir(exist_ok=True)
        (self.repo / ".git" / "info" / "grafts").write_text(f"{self.git('rev-parse', 'HEAD')} {self.remote_head}\n")
        self.assertNotIn(hidden, self.git("log", "--format=%H", "HEAD", "--not", "--remotes"))
        self.assertIn(denied, self.refused(self.push("origin", "HEAD:main")))

    @unittest.skipUnless(shutil.which("ssh-keygen"), "needs ssh-keygen to sign a commit")
    def test_names_a_signed_commit_whose_signature_git_log_would_show(self):
        key = self.dir / "signing-key"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
        for name, value in [("gpg.format", "ssh"), ("user.signingkey", str(key)), ("commit.gpgsign", "true"),
                            ("log.showSignature", "true")]:  # git log now opens each commit with its signature's status
            self.git("config", name, value)
        signed = self.commit_as("signed by v", **V)
        self.assertIn(f"    {signed[:10]} signed by v\n", self.refused(self.push("origin", "main")))

    def test_reads_an_email_no_mail_reaches_as_a_placeholder(self):
        for email, placeholder in [("v@x", True), ("t@example.com", True), ("t@mail.Example.ORG", True),
                                   ("t@example.net", True), ("t@docs.example", True), ("t@app.test", True),
                                   ("t@x.invalid", True), ("t@LOCALHOST", True), ("t@dev.localhost", True),
                                   ("t@Box.local", True), ("no-at-sign", True), ("V@X", True),
                                   ("t@example.com.", True), ("v@x.", True),
                                   ("1+t@users.noreply.github.com", False), ("t@acme.com", False),
                                   ("t@mytest.com", False), ("t@notexample.com", False), ("t@local.acme.dev", False)]:
            with self.subTest(email=email):
                self.git("reset", "-q", "--hard", self.remote_head)
                self.commit_as(email, GIT_AUTHOR_EMAIL=email)
                done = self.push("--dry-run", "origin", "main")
                if placeholder:
                    self.assertIn(f"- `t <{email}>` as author, in 1 commit:", self.refused(done))
                else:
                    self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.git("reset", "-q", "--hard", self.remote_head)
        self.commit_as("a name Python's splitlines breaks", GIT_AUTHOR_NAME="Ada Lovelace")
        self.commit_as("and a second commit")
        done = self.push("--dry-run", "origin", "main")
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_refuses_when_it_cant_read_what_the_push_sends(self):
        missing = "1" * 40
        sends = f"refs/heads/main {self.remote_head} refs/heads/main {self.remote_head}\n"
        for stdin in (f"refs/heads/main {missing} refs/heads/main {'0' * 40}\n", "not a pre-push line\n",
                      sends * 40 + "a line cut sho"):
            with self.subTest(stdin=stdin):
                done = self.run_script("pre-push", stdin)
                self.assertEqual(done.returncode, 1)
                self.assertTrue(done.stderr.startswith("git-identity: refused, since it couldn't check the commits this "
                                                       "push sends for a placeholder email: "), done.stderr)


if __name__ == "__main__":
    unittest.main()
