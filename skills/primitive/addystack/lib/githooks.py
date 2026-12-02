"""Wires the kit's git hooks into git's global config, and says how that wiring differs
from the selection.

Git runs a hook defined in config beside a repository's own hooks: a `[hook "<name>"]`
section with an `event`, a githooks(5) name, and a `command` it hands to the shell with
the event's arguments after it and the event's stdin. hooks/manifest.json lists the kit's
under its `git` key, and hookset.git_hooks() selects them as it selects a host's.

Each selected hook gets one section, named `addystack-<id>-<event>`. The kit owns every
`hook.addystack-*` section in the global scope, whole: sync() removes one that isn't
selected or differs, then writes the selected one's `event` and `command`. So a kit that
moved changes a command under the same name, a hook the kit drops goes as an unselected
section, and no ledger records any of it. A user turns a hook off for one repository with
`hook.<name>.enabled false` there.

The command is `test -x <script> || exit 0; <script> <event>`, so a script that's gone,
as in a checkout switched to a commit from before the hook, passes every commit and push
on the machine instead of refusing them; doctor reports the missing script.

Every read and write goes through `git config --global`, so git picks the file
(`GIT_CONFIG_GLOBAL`, `~/.gitconfig`, or the XDG one), keeps the rest of it, and locks it.
An included file, the system config, and a repository's config are never read or written.
Nothing here touches `core.hooksPath`, which would replace a repository's own hooks.

A git without config hooks ignores the sections, so sync() writes them whatever git runs
it and an upgrade turns the hooks on with no install; unsupported() is doctor's to ask.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from config import Resolved

# Every `hook.<PREFIX>*` section in git's global scope is the kit's.
PREFIX = "addystack-"


def config_file() -> Path:
    """The file `git config --global` edits, for a Change's target; edits go through git."""
    raise NotImplementedError


def unsupported() -> Optional[str]:
    """None when the git on PATH runs hooks from config, else why not, as a clause:
    "git 2.47.3 doesn't run hooks from config" or "git isn't on PATH".

    Supported means `git help --config` lists `hook.<friendly-name>.command`, which needs
    no repository and no version table."""
    raise NotImplementedError


def drift(resolved: Resolved) -> List[str]:
    """One `+ <key> <value>` or `- <key> <value>` line per difference between the selected
    git hooks and the kit's sections in the global scope, and one line for each selected
    hook whose script doesn't exist; none without git on PATH.

    Raises ValueError when git can't read the global config."""
    raise NotImplementedError


def sync(resolved: Resolved) -> None:
    """Makes the kit's sections in the global scope equal the selection, leaving every
    other key in the file as it is. Raises OSError when git won't write."""
    raise NotImplementedError
