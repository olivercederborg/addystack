#!/usr/bin/env python3
"""Git's pre-commit and pre-push hook: refuses a commit or a push under a placeholder
identity, one whose email no mail reaches.

Git runs it from its global config (lib/githooks.py) as `git-identity.py <event>`, beside
a repository's own hooks. Exit 0 passes; exit 1 refuses, with the reason on stderr.

`pre-commit` refuses when the author or committer git would record (`git var
GIT_AUTHOR_IDENT`, `GIT_COMMITTER_IDENT`) is a placeholder. The reason names where the
email comes from, so the reader can remove it: the environment variable, or the config
key and its file (`git config --show-origin -z`, a relative path from the repository's
top level), or the environment's own git config.

`pre-push` reads git's stdin, one `<local ref> <local sha> <remote ref> <remote sha>`
line per ref, and refuses when a commit the push sends has a placeholder author or
committer: the commits in `<remote sha>..<local sha>`, or for a ref the remote doesn't
have, those reachable from `<local sha>` and from no remote-tracking ref. A deletion
sends none. The reason lists each commit under the role it holds a placeholder in. It
reads commits as they are, past replace refs and a grafts file.

A placeholder email has no `@`, a single-label domain (`v@x`), or a domain that is or
ends in a reserved name: example.com, example.net, example.org, .example, .test,
.invalid, .localhost, localhost (RFC 2606, RFC 6761), or .local (RFC 6762, what git
guesses from a hostname). Case and a trailing dot don't matter.

Limits: `--no-verify` skips both events, and a rebase or cherry-pick makes commits
without `pre-commit`, so `pre-push` is what stops those.
"""
from __future__ import annotations

import sys


def main(argv: list) -> int:
    """Runs the event argv[1] names; 0 passes, 1 refuses, and an unknown event passes."""
    raise NotImplementedError


if __name__ == "__main__":
    sys.exit(main(sys.argv))
