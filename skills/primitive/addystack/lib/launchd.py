"""One labelled launchd agent that `addystack install` owns: its plist's path, whether launchd
has it loaded, and starting and stopping it. guard.py's agent and status_page.py's agent
both use it, so launchctl handling lives in one place. plan() and problems() also take
systemd.Unit, its Linux counterpart, which has the same names.

`ADDYSTACK_LAUNCHCTL` overrides the launchctl it runs, so tests use a stub by absolute
path and a broken stub can never fall through to the real one on PATH.
"""
from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# launchctl print's exit status for a service launchd doesn't have.
_NO_SERVICE = 113
# How long a stop may take. bootout returns once launchd has sent SIGTERM, and print finds
# the agent until its process exits; launchd sends SIGKILL 5 seconds after SIGTERM to an
# agent whose plist sets no ExitTimeOut.
_STOP_SECONDS = 10


def _launchctl(*args: str, timeout: float = 10) -> Optional[int]:
    """launchctl's exit status, or None when it couldn't run within timeout seconds."""
    try:
        return subprocess.run([os.environ.get("ADDYSTACK_LAUNCHCTL", "launchctl"), *args], capture_output=True,
                              timeout=timeout, stdin=subprocess.DEVNULL).returncode
    except (OSError, subprocess.SubprocessError):
        return None


def _domain() -> str:
    return f"gui/{os.getuid()}"


def _read(path: Path) -> Optional[str]:
    """The file's text, or None when it doesn't exist. Raises ValueError when it exists but
    can't be read, so install never replaces a file it couldn't see."""
    try:
        return path.read_text()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"can't read {path}: {error}") from error


@dataclass(frozen=True)
class Agent:
    label: str  # "addystack.coordinator-status"
    name: str   # "the coordinator status page", for install's change lines and doctor's
    tool = "launchctl"
    noun = "launchd plist"

    def path(self) -> Path:
        """~/Library/LaunchAgents/<label>.plist."""
        return Path.home() / "Library" / "LaunchAgents" / f"{self.label}.plist"

    def loaded(self) -> Optional[bool]:
        """Whether launchd has the agent, or None when launchctl couldn't say: only its
        no-such-service status counts as absent, so a failed query never passes for a stop."""
        return _loaded(self.label)

    def start(self, path: Optional[Path] = None) -> None:
        """(Re)loads the agent from its plist, path or its own. When launchd won't load it,
        the plist goes too, so the next install writes it and tries again. Raises OSError then."""
        _load(self.label, path or self.path())

    def unload(self) -> None:
        """Stops the agent, waiting for its process to exit. Raises OSError while launchd
        still has it, or can't say."""
        state = _bootout(self.label)
        if state:
            raise OSError(f"{self.label} is still loaded after launchctl bootout, so it may still run, and its plist "
                          "stays as it was; run addystack install again")
        if state is None:
            raise OSError(f"launchctl couldn't say whether {self.label} stopped, so its plist stays as it was; "
                          f"launchctl print {_domain()}/{self.label} says whether it runs; run addystack install again")

    def stop(self, path: Optional[Path] = None) -> None:
        """Stops the agent and removes its plist, path or its own. Raises OSError while
        launchd still has it."""
        self.unload()
        _remove(path or self.path())


def _loaded(label: str, timeout: float = 10) -> Optional[bool]:
    """Agent.loaded for label."""
    status = _launchctl("print", f"{_domain()}/{label}", timeout=timeout)
    return True if status == 0 else False if status == _NO_SERVICE else None


def _bootout(label: str) -> Optional[bool]:
    """Stops the agent, then waits up to _STOP_SECONDS while launchd still has it, since
    bootout returns before the process exits. Each poll gets the time left, but at least a
    second, so a slow print stretches the wait by a second at most and the last poll still
    gets an answer. Whether launchd has it after, as _loaded."""
    accepted = _launchctl("bootout", f"{_domain()}/{label}") == 0
    deadline = time.monotonic() + _STOP_SECONDS
    state = _loaded(label, timeout=_STOP_SECONDS)
    while accepted and state is True and deadline - time.monotonic() > 0.1:
        time.sleep(0.1)
        state = _loaded(label, timeout=max(deadline - time.monotonic(), 1))
    return state


def _load(label: str, path: Path) -> None:
    """Agent.start for the plist at path. launchd won't bootstrap an agent whose old process
    is still exiting, so any old one stops first."""
    _bootout(label)
    if _launchctl("bootstrap", _domain(), str(path)) != 0:
        os.unlink(path)
        raise OSError(f"launchctl couldn't load {path}; run addystack install again")


def _remove(path: Path) -> None:
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def plan(agent: Agent, text: Optional[str], owned: bool, writes: Dict[Path, str]
         ) -> Tuple[List[Tuple[Path, str, bool]], bool]:
    """Each change as (plist, detail, start), and whether the ledger records the agent as
    install's once they're made. text None means the agent isn't wanted: one the ledger
    owns stops (start False), and one set up by hand stays. A changed text is added to
    writes and starts. Raises ValueError when launchctl can't say whether it's loaded."""
    path = agent.path()
    if text is None:
        return ([(path, f"stops {agent.name} and removes its {agent.noun.split()[-1]}", False)] if owned else []), False
    current = _read(path)
    if current != text:
        writes[path] = text
        verb = "writes" if current is None else "updates"
        return [(path, f"{verb} {agent.name}'s {agent.noun} and starts it", True)], True
    state = agent.loaded()
    if state is None:
        raise ValueError(f"{agent.tool} couldn't say whether {agent.label} is loaded; run addystack install again")
    return ([(path, f"starts {agent.name}, which isn't loaded", True)] if state is False else []), True


def problems(agent: Agent, text: str) -> List[str]:
    """What doctor reports for a wanted agent: its plist missing, differing from text, or
    not loaded. None when all hold."""
    current = _read(agent.path())
    if current is None:
        return [f"{agent.path()} is missing"]
    if current != text:
        return [f"{agent.path()} differs from the kit's"]
    state = agent.loaded()
    if state is None:
        return [f"{agent.tool} couldn't say whether {agent.name} is loaded"]
    return [f"{agent.name} isn't loaded"] if state is False else []
