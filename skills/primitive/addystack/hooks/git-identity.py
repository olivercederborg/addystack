#!/usr/bin/env python3
"""Git's pre-commit and pre-push hook: refuses a `git commit` or a push under a placeholder
identity, one whose email no mail reaches.

Git runs it from its global config (lib/githooks.py) as `git-identity.py <event>`, beside
a repository's own hooks. Exit 0 passes; exit 1 refuses, with the reason on stderr. An
error while checking refuses too, saying the check couldn't run and why.

It checks only where a commit can leave this machine. A repository that pushes nowhere but
this machine isn't checked, so a test's fixture repositories and a scratch clone of a local
repository commit and push as anyone. A URL is on this machine when git reads it from this
machine's disk: a path, or `file://`. `pre-commit` checks a repository with a remote whose
fetch or push URL, as git rewrites it (`insteadOf`, `pushInsteadOf`), is elsewhere;
`pre-push` checks a push to a URL that is.

`pre-commit` refuses when the author or committer git would record (`git var
GIT_AUTHOR_IDENT`, `GIT_COMMITTER_IDENT`) is a placeholder. The reason names where the
email comes from, so the reader can remove it: the environment variable, or the config
key and its file (`git config --show-origin -z`, a relative path from the repository's
top level), or the environment's own git config. git commit hands the hook the author it
will record in `GIT_AUTHOR_EMAIL`, so that variable is named only when git would read
another email without it.

`pre-push` reads git's stdin, one `<local ref> <local sha> <remote ref> <remote sha>`
line per ref, and refuses when a commit the push sends has a placeholder author or
committer: for every ref, those reachable from `<local sha>` and from neither `<remote
sha>`, when this repository has it, nor a tracking ref of a remote on another machine. So
a branch rebased onto one such a remote already holds reads only its own commits, a force
push over commits this repository never fetched still reads every commit it sends, and a
commit pushed only to a remote on this machine is still read. A deletion sends none. The
reason lists each commit under the role it holds a placeholder in. It reads commits as
they are, past replace refs and a grafts file.

A placeholder email has no `@`, a single-label domain (`v@x`), or a domain that is or
ends in a reserved name: example.com, example.net, example.org, .example, .test,
.invalid, .localhost, localhost (RFC 2606, RFC 6761), or .local (RFC 6762, what git
guesses from a hostname). Case and a trailing dot don't matter.

Limits: `--no-verify` skips both events, and a merge, `git am`, rebase, or cherry-pick
makes commits without `pre-commit`, so `pre-push` is what stops those. A remote whose URL
moves from this machine to another keeps the tracking refs its earlier pushes left, so a
commit pushed only there before the move isn't read.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from typing import Dict, List, Optional, Tuple

# Domains no mail reaches: RFC 2606 and RFC 6761 reserve these, and RFC 6762 gives .local to
# the hostnames git builds an address from when none is set.
RESERVED = re.compile(r"(?:^|\.)(?:example\.(?:com|net|org)|example|test|invalid|localhost|local)$")
ROLES = ("author", "committer")
# A pre-push line's `<local sha> <remote ref> <remote sha>`. The local ref before it is
# what the push's refspec named, which may be an expression with spaces or newlines, such as
# `HEAD^{/fix bug}`, so only the three fields after it are read.
PUSHED = re.compile(r" ([0-9a-f]{40}|[0-9a-f]{64}) \S+ ([0-9a-f]{40}|[0-9a-f]{64})\n")
# Seconds for each git command; git waits on the hook, so a stuck one would hold the commit.
TIMEOUT = 60


def placeholder(email: str) -> bool:
    """Whether email can't receive mail: no @, a single-label domain such as v@x's, or a
    RESERVED one, in any case, with or without the root's trailing dot."""
    _, at, domain = email.lower().rstrip(".").rpartition("@")
    return not at or "." not in domain or bool(RESERVED.search(domain))


def git(*args: str, env: Optional[Dict[str, str]] = None, check: bool = True) -> str:
    """git's output; with check, raises RuntimeError when it fails."""
    done = subprocess.run(["git", *args], capture_output=True, timeout=TIMEOUT, env=env, stdin=subprocess.DEVNULL)
    if done.returncode and check:
        said = done.stderr.decode(errors="replace").strip()[:300]
        raise RuntimeError(f"`git {' '.join(args[:3])}` failed: {said or f'exit {done.returncode}'}")
    return done.stdout.decode(errors="surrogateescape")


def person(ident: str) -> str:
    """`Name <email>` from git var's `Name <email> <time> <zone>`."""
    return ident.strip().rsplit(" ", 2)[0]


def email_of(someone: str) -> str:
    """The email of `Name <email>`."""
    return someone[someone.rfind("<") + 1:].rstrip(">")


def ident(role: str, env: Optional[Dict[str, str]] = None, check: bool = True) -> str:
    """The `Name <email>` git records as role in this repository."""
    return person(git("var", f"GIT_{role.upper()}_IDENT", env=env, check=check))


def origin(role: str, email: str) -> str:
    """Where role's email comes from, as a clause that ends in its fix, in the order git
    reads it (git-commit's COMMIT INFORMATION): GIT_<ROLE>_EMAIL, <role>.email, user.email,
    EMAIL, then a guess from the hostname."""
    variable = f"GIT_{role.upper()}_EMAIL"
    if variable in os.environ:
        # git commit hands its hooks the author it records in GIT_AUTHOR_*, so the variable is
        # the source only when git would read another email without it.
        # The name stays: without it a git that can't guess one, as for a user with no full
        # name, fails before it reads an email.
        rest = {key: value for key, value in os.environ.items() if key != variable}
        if email_of(ident(role, env=rest, check=False)) != email:
            if role == "author":
                return (f"from `{variable}` in the environment, `--author`, or the commit an `--amend` or `-C` "
                        "reuses: commit with your own address instead")
            return f"from `{variable}` in the environment: unset it, or set your own address in it"
    for key in (f"{role}.email", "user.email"):
        # -z, since git otherwise quotes and escapes a path that holds a non-ASCII character.
        found = git("config", "--show-origin", "-z", "--get", key, check=False)
        if not found:
            continue
        scope, _, path = found.split("\0")[0].partition(":")
        if scope == "file":  # git prints the repository's own config relative to its top level
            top = git("rev-parse", "--show-toplevel", check=False).strip() or os.getcwd()
            where = os.path.realpath(os.path.join(top, path))
        elif scope == "command line":
            where = "the command line's or the environment's git config (`git -c`, `GIT_CONFIG_COUNT`, or " \
                    "`GIT_CONFIG_PARAMETERS`)"
        else:
            where = scope
        return f"from `{key}` in {where}: unset it there, or set your own address in its place"
    if "EMAIL" in os.environ:
        return "from `EMAIL` in the environment: unset it, or set your own address in it"
    return "which git guessed from the hostname, since none is set: set your own address as `user.email`"


def on_this_machine(url: str) -> bool:
    """Whether git reads url from this machine's disk: a `file://` URL, or a path. Git tells a
    path from an scp-style `host:path` by its first colon: a path has none, or a slash before
    it (url_is_local_not_ssh in git's connect.c). Any other URL, `https://`, `ssh://`, or a
    remote helper's `<transport>::<address>`, reaches past the disk."""
    if url.startswith("file://"):
        return True
    colon, slash = url.find(":"), url.find("/")
    return colon < 0 or 0 <= slash < colon


def remote_urls() -> Dict[str, List[str]]:
    """Each remote's fetch and push URLs, as git rewrites them."""
    return {name: [url for push in ((), ("--push",))
                   for url in filter(None, git("remote", "get-url", *push, "--all", name).split("\n"))]
            for name in filter(None, git("remote").split("\n"))}


def commit() -> List[str]:
    """A line for each placeholder identity the commit would record, by person and source."""
    found: Dict[Tuple[str, str], List[str]] = {}
    for role in ROLES:
        someone = ident(role)
        if placeholder(email_of(someone)):
            found.setdefault((someone, origin(role, email_of(someone))), []).append(role)
    return [f"`{someone}` as {' and '.join(roles)}, {source}" for (someone, source), roles in found.items()]


def zero(sha: str) -> bool:
    """Whether sha is git's all-zeros name for a ref that doesn't exist."""
    return not sha.strip("0")


def sent(local: str, remote: str, elsewhere: List[str]) -> List[str]:
    """rev-list's arguments for the commits a push of local over remote sends: those
    reachable from local and from neither remote, when this repository has it, nor a
    tracking ref of a remote in elsewhere."""
    known = not zero(remote) and not subprocess.run(
        ["git", "--no-replace-objects", "cat-file", "-e", f"{remote}^{{commit}}"],
        capture_output=True, timeout=TIMEOUT, stdin=subprocess.DEVNULL).returncode
    # ^remote before --not, which would otherwise turn it into a commit to read.
    return [local, *([f"^{remote}"] if known else []), *(["--not"] if elsewhere else []),
            *(f"--remotes={name}" for name in elsewhere)]


def push(lines: str) -> List[str]:
    """The refusal's lines for each placeholder identity in the commits git's pre-push lines
    send: a heading per person and roles, then each commit."""
    # Without replacement refs or a grafts file, neither of which a push follows: a graft would
    # hide the commits it sends. rev-list, since git log's output follows display config such as
    # log.showSignature.
    env = {**os.environ, "GIT_GRAFT_FILE": os.devnull}
    # Only a remote whose every URL is on another machine: a tracking ref of one on this
    # machine's disk, which a push there passes unchecked, shows nothing has left. A name
    # --remotes would read as a pattern excludes nothing.
    elsewhere = [name for name, urls in remote_urls().items()
                 if urls and not any(map(on_this_machine, urls)) and not set(name) & set("*?[\\")]
    commits: Dict[str, Tuple[str, str, str]] = {}  # sha: (author, committer, subject), in the order read
    pushed = list(PUSHED.finditer(lines))
    if lines and (not pushed or pushed[-1].end() != len(lines)):
        raise RuntimeError("git's pre-push input isn't `<local ref> <local sha> <remote ref> <remote sha>` lines")
    for local, remote in (line.groups() for line in pushed):
        if zero(local):  # a deletion sends no commit
            continue
        listed = git("--no-replace-objects", "rev-list", "--no-commit-header", "--format=%H%x00%an <%ae>%x00%cn <%ce>%x00%s",
                     *sent(local, remote, elsewhere), "--", env=env)
        # Split on "\n" alone, since a name may hold a character splitlines breaks at.
        for record in filter(None, listed.split("\n")):
            sha, author, committer, subject = record.split("\0", 3)
            commits.setdefault(sha, (author, committer, subject))
    held: Dict[Tuple[str, str], List[str]] = {}  # (person, roles): each commit, so a rewrite keeps its real role
    for sha, (author, committer, subject) in commits.items():
        roles: Dict[str, List[str]] = {}
        for role, someone in zip(ROLES, (author, committer)):
            if placeholder(email_of(someone)):
                roles.setdefault(someone, []).append(role)
        for someone, these in roles.items():
            held.setdefault((someone, " and ".join(these)), []).append(f"    {sha[:10]} {subject}")
    out = []
    for (someone, roles), shown in held.items():
        out += [f"`{someone}` as {roles}, in {len(shown)} commit{'' if len(shown) == 1 else 's'}:", *shown]
    return out


def main(argv: list) -> int:
    """Runs the event argv[1] names, with pre-push's remote name and URL after it; 0
    passes, 1 refuses, and an unknown event passes."""
    event = argv[1] if len(argv) > 1 else ""
    if event not in ("pre-commit", "pre-push"):
        return 0
    what = "this commit's identity" if event == "pre-commit" else "the commits this push sends"
    try:
        if event == "pre-commit":
            found = commit() if not all(map(on_this_machine, sum(remote_urls().values(), []))) else []
        else:
            lines = sys.stdin.buffer.read().decode(errors="surrogateescape")
            # Git passes the remote's name and the URL it pushes to after the event; a push
            # without that URL is checked.
            found = [] if len(argv) > 3 and on_this_machine(argv[3]) else push(lines)
    except Exception as error:  # fails closed: a check that can't run refuses
        print(f"git-identity: refused, since it couldn't check {what} for a placeholder email: {error}",
              file=sys.stderr)
        return 1
    if not found:
        return 0
    if event == "pre-commit":
        print("git-identity: refused this commit, since it would record a placeholder email, one no mail reaches:",
              *(f"- {line}" for line in found), sep="\n", file=sys.stderr)
    else:
        print("git-identity: refused this push, since it sends commits with a placeholder email, one no mail "
              "reaches; rewrite each with your own address, then push again:",
              *(line if line.startswith(" ") else f"- {line}" for line in found), sep="\n", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
