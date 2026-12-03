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

The command is `test -f <script> && test -x <script> || exit 0; <script> <event>`, so a
script that's gone, as in a checkout switched to a commit from before the hook, or that
isn't a file the shell can run, passes every commit and push on the machine instead of
refusing them; missing() names it for doctor, apart from drift(), since no write to the
config brings it back.

Every read and write goes through `git config`, so git keeps the rest of the file and
locks it, and the sections go where `--global` picks: `GIT_CONFIG_GLOBAL`, `~/.gitconfig`,
or the XDG file. Without `GIT_CONFIG_GLOBAL` git reads both of the last two, so sync()
also removes the kit's sections from the XDG file once `--global` edits `~/.gitconfig`.
An included file, the system config, and a repository's config are never read or written.
Nothing here touches `core.hooksPath`, which would replace a repository's own hooks.

A git without config hooks ignores the sections, so sync() writes them whatever git runs
it and an upgrade turns the hooks on with no install; unsupported() is doctor's to ask.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import hookset
from config import Resolved

# Every `hook.<PREFIX>*` section in git's global scope is the kit's.
PREFIX = "addystack-"
# Seconds for each git command.
_TIMEOUT = 30
# What `git help --config` lists when git runs hooks from config.
_CONFIG_HOOKS = re.compile(r"^hook\.<[^>]+>\.command$", re.M)

# A (key, value) pair of git's config; a key written without `=` has the value None.
Pair = Tuple[str, Optional[str]]


def config_file() -> Path:
    """The file `git config --global` edits, for a Change's target; edits go through git."""
    # Git's own choice: GIT_CONFIG_GLOBAL as given, else ~/.gitconfig, unless only the XDG file
    # can be read.
    if "GIT_CONFIG_GLOBAL" in os.environ:
        return Path(os.environ["GIT_CONFIG_GLOBAL"])
    home, xdg = Path.home() / ".gitconfig", _xdg()
    return xdg if not os.access(home, os.R_OK) and os.access(xdg, os.R_OK) else home


def unsupported() -> Optional[str]:
    """None when the git on PATH runs hooks from config, else why not, as a clause:
    "git 2.47.3 doesn't run hooks from config" or "git isn't on PATH".

    Supported means `git help --config` lists `hook.<friendly-name>.command`, which needs
    no repository and no version table."""
    if shutil.which("git") is None:
        return "git isn't on PATH"
    try:
        listed = _git("help", "--config")
        if listed.returncode:
            return f"`git help --config` failed: {listed.stderr.strip()[:200] or f'exit {listed.returncode}'}"
        if _CONFIG_HOOKS.search(listed.stdout):
            return None
        version = _git("--version").stdout.strip().replace("git version ", "git ", 1)
    except (OSError, subprocess.SubprocessError) as error:
        return f"`git help --config` failed: {error}"
    return f"{version or 'the git on PATH'} doesn't run hooks from config"


def drift(resolved: Resolved) -> List[str]:
    """One `+ <key> <value>` or `- <key> <value>` line per difference between the selected
    git hooks and the kit's sections in the global scope, each one sync() makes, with `(in
    <file>)` after one in a global file `--global` doesn't edit; none without git on PATH.

    Raises ValueError when git can't read the global config."""
    if shutil.which("git") is None:
        return []
    have = _current()
    want = [pair for pairs in _sections(resolved).values() for pair in pairs]
    lines = [f"+ {key} {value}" for key, value in _less(want, have)]
    lines += [f"- {key}" + ("" if value is None else f" {value}") for key, value in _less(have, want)]
    return lines + [f"- {key}" + ("" if value is None else f" {value}") + f" (in {other})"
                    for other in _others() for key, value in _current(other)]


def missing(resolved: Resolved) -> List[str]:
    """One line for each selected git hook whose script doesn't exist or isn't an executable
    file, which no sync() fixes."""
    lines = []
    for hook in hookset.git_hooks(resolved):
        script = hookset._script(hook.command)
        # As the command's tests read it, since a script it can't run passes everything.
        if not (os.path.isfile(script) and os.access(script, os.X_OK)):
            lines.append(f"{hook.event} {hook.command}: {script} "
                         + ("isn't an executable file" if os.path.exists(script) else "doesn't exist"))
    return lines


def sync(resolved: Resolved) -> None:
    """Makes the kit's sections in the global scope equal the selection, in the file
    `--global` edits alone, leaving every other key as it is. Raises OSError when git won't
    write."""
    if shutil.which("git") is None:
        return
    for other in _others():
        for section in dict.fromkeys(key.rsplit(".", 1)[0] for key, _ in _current(other)):
            _write("--remove-section", section, file=other)
    want = _sections(resolved)
    have: Dict[str, List[Pair]] = {}
    for key, value in _current():
        have.setdefault(key.rsplit(".", 1)[0], []).append((key, value))
    for section, pairs in have.items():
        if Counter(pairs) != Counter(want.get(section, [])):
            _write("--remove-section", section)
    for section, pairs in want.items():
        if Counter(have.get(section, [])) != Counter(pairs):
            for key, value in pairs:
                _write(key, value)


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True, timeout=_TIMEOUT, stdin=subprocess.DEVNULL)


def _xdg() -> Path:
    """Git's XDG global config, `$XDG_CONFIG_HOME/git/config`, with ~/.config for an unset or
    empty variable."""
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "git" / "config"


def _others() -> List[Path]:
    """The global files git reads beside the one `--global` edits. Without GIT_CONFIG_GLOBAL
    git reads the XDG file and then ~/.gitconfig, and edits ~/.gitconfig once it exists, so
    sections an install wrote to the XDG file before then still run."""
    if "GIT_CONFIG_GLOBAL" in os.environ:
        return []
    xdg = _xdg()
    if not xdg.is_file():
        return []
    try:
        # One file under both names, as a link from either to the other, is the one edited.
        return [] if os.path.samefile(xdg, config_file()) else [xdg]
    except OSError:  # no ~/.gitconfig, and an XDG file git can't read
        return [xdg]


def _scope(file: Optional[Path]) -> List[str]:
    """`git config`'s option for file, or for the file `--global` picks."""
    return ["--global"] if file is None else ["--file", str(file)]


def _write(*args: str, file: Optional[Path] = None) -> None:
    """Runs `git config` with args on file, or on the one `--global` edits, raising OSError
    when it fails."""
    path = file or config_file()
    try:
        done = _git("config", *_scope(file), *args)
    except subprocess.SubprocessError as error:
        raise OSError(f"git couldn't write {path}: {error}") from error
    if done.returncode:
        raise OSError(f"git couldn't write {path}: {done.stderr.strip()[:200] or f'exit {done.returncode}'}")


def _current(file: Optional[Path] = None) -> List[Pair]:
    """Each key and value of the kit's sections in file, or in the one `--global` edits, in
    the file's order. Raises ValueError when git can't read it."""
    # For `--global` git parses every global file first and names the one it can't read.
    what = file or "the global git config"
    try:
        done = subprocess.run(["git", "config", *_scope(file), "-z", "--get-regexp", f"^hook\\.{PREFIX}"],
                              capture_output=True, timeout=_TIMEOUT, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError(f"git can't read {what}: {error}") from error
    if done.returncode == 1:  # no such key, or no file yet
        return []
    if done.returncode:
        raise ValueError(f"git can't read {what}: "
                         f"{done.stderr.decode(errors='replace').strip()[:200] or f'exit {done.returncode}'}")
    pairs: List[Pair] = []
    # -z: each `key\nvalue` ends in NUL, so a value can hold any other character; a key with
    # no `=` comes without the newline.
    for record in filter(None, done.stdout.decode(errors="surrogateescape").split("\0")):
        key, newline, value = record.partition("\n")
        if key.startswith(f"hook.{PREFIX}"):
            pairs.append((key, value if newline else None))
    return pairs


def _sections(resolved: Resolved) -> Dict[str, List[Pair]]:
    """The keys and values of each selected hook's section, by section name."""
    sections: Dict[str, List[Pair]] = {}
    for hook in hookset.git_hooks(resolved):
        name = f"hook.{PREFIX}{hook.id}-{hook.event}"
        script = _first_word(hook.command)
        command = f"test -f {script} && test -x {script} || exit 0; {hook.command}"
        sections[name] = [(f"{name}.event", hook.event), (f"{name}.command", command)]
    return sections


def _first_word(command: str) -> str:
    """The command's first shell word as it's written, quotes included, so `~/…` still
    expands and a quoted kit path stays one word."""
    quote = None
    for at, char in enumerate(command):
        if quote:
            quote = None if char == quote else quote
        elif char in "'\"":
            quote = char
        elif char.isspace():
            return command[:at]
    return command


def _less(pairs: List[Pair], other: List[Pair]) -> List[Pair]:
    """pairs without other's, counting repeats, in pairs' order."""
    left = Counter(other)
    kept = []
    for pair in pairs:
        if left[pair]:
            left[pair] -= 1
        else:
            kept.append(pair)
    return kept
