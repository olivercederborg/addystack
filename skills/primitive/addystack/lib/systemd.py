"""One systemd user service that `addystack install` owns, launchd.Agent's counterpart on
Linux: its unit file's path, whether it runs, and starting and stopping it, under the same
names, so guard.py drives either through launchd.plan and launchd.problems.

`ADDYSTACK_SYSTEMCTL` overrides the systemctl it runs, so tests use a stub by absolute
path and a broken stub can never fall through to the real one on PATH.
"""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import launchd

# is-active's exit statuses for a unit that doesn't run: inactive or failed, and unknown.
_NOT_RUNNING = (3, 4)


def _systemctl(*args: str) -> Optional[int]:
    """systemctl --user's exit status, or None when it couldn't run."""
    try:
        return subprocess.run([os.environ.get("ADDYSTACK_SYSTEMCTL", "systemctl"), "--user", *args],
                              capture_output=True, timeout=30, stdin=subprocess.DEVNULL).returncode
    except (OSError, subprocess.SubprocessError):
        return None


def quoted(value: str) -> str:
    """value as one double-quoted word of an ExecStart= line: systemd reads backslash
    escapes, % specifiers, and $ variables there."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$")
    return f'"{escaped}"'


@dataclass(frozen=True)
class Unit:
    label: str  # "addystack.agent-memory-guard"
    name: str   # "the agent memory guard", for install's change lines and doctor's
    tool = "systemctl"
    noun = "systemd unit"

    def path(self) -> Path:
        """~/.config/systemd/user/<label>.service. The user's systemd reads units there by
        its own environment, set when it started, so an XDG_CONFIG_HOME the installing
        shell exports would put the unit where it never looks. A user manager started
        with another XDG_CONFIG_HOME doesn't find it, and the start fails."""
        return Path.home() / ".config" / "systemd" / "user" / f"{self.label}.service"

    def service(self) -> str:
        return f"{self.label}.service"

    def loaded(self) -> Optional[bool]:
        """Whether the service runs, or None when systemctl couldn't say."""
        status = _systemctl("is-active", "--quiet", self.service())
        return True if status == 0 else False if status in _NOT_RUNNING else None

    def start(self, path: Optional[Path] = None) -> None:
        """Enables the service and (re)starts it from its unit file, so a changed unit takes
        effect. When systemd won't, it's disabled and the file goes too, so the next
        install writes it and tries again. Raises OSError then."""
        if not all(_systemctl(*args) == 0 for args in (("daemon-reload",), ("enable", self.service()),
                                                        ("restart", self.service()))):
            _systemctl("disable", self.service())
            launchd._remove(path or self.path())
            _systemctl("daemon-reload")
            raise OSError(f"systemctl couldn't start {self.service()}; run addystack install again")

    def unload(self) -> None:
        """Stops the service. Raises OSError while it still runs, or systemctl can't say."""
        _systemctl("stop", self.service())
        if self.loaded() is not False:
            raise OSError(f"systemctl couldn't stop {self.service()}, or couldn't say; run addystack install again")

    def stop(self, path: Optional[Path] = None) -> None:
        """Stops and disables the service and removes its unit file. Raises OSError while
        it still runs or stays enabled, keeping the file, so the next install retries. A
        unit already gone and disabled, which `disable` refuses, counts as stopped."""
        self.unload()
        if (_systemctl("disable", self.service()) != 0
                and _systemctl("is-enabled", "--quiet", self.service()) in (0, None)):
            raise OSError(f"systemctl couldn't disable {self.service()}; run addystack install again")
        launchd._remove(path or self.path())
        _systemctl("daemon-reload")
