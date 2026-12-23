"""Checks an addystack install, one line per check.

The checks: the config against schema/v1.json; the built files are fresh (`build
--check`); each note names a core skill that hasn't changed since the note was built
(notes.problems); `claude` and `codex` on PATH with their versions, for each host the config
enables, with a warning, not a failure, for one on PATH that the config turns off, since an
agent run there gets no merge gates; in each enabled host's skill folder, no skill the release lists (core/skills.json)
is a dangling link and each installed core skill has its SKILL.md, from an `npx skills
add` install or a link into a maintainer's checkout, while a core skill that isn't
installed is a note, since a user may install some with `--skill` and update leaves a
removed one removed; each skill the skills CLI's lock records from the kit's repo on a branch
or tag, the kit's own entry included, such as a branch it was added from to test, is a note
naming the `npx skills add` that puts it back on the default branch, since update keeps
each skill on its ref and a branch test may be deliberate; with the claude host enabled and verify-work in its skill folder,
agents/work-verifier.md in Claude Code's folder is the work-verifier agent, as install links
it (reconcile.agent()), or a file holding verify-work's copy's text; the installed hooks match the selection
(hookset.drift), with the claude host enabled, Claude Code's user settings don't set
`disableAllHooks`, and with the codex host enabled, `codex app-server` loads, trusts, and
enables each kit hook in its hooks.json (_codex_skips), while a `hooks.disable` that names a
locked gate is a note saying it stays installed (hookset.ignored_disables); the global git config holds a
section for each selected git hook and no other kit section (githooks.drift), and each
selected hook's script is there to run (githooks.missing), while a git on PATH that
doesn't run hooks from config passes, saying the hooks are off and what turns them on
(githooks.unsupported), since install exits with doctor's code; on macOS, while its hook is
selected, the agent memory guard's plist matches the kit's and is loaded, and a new agent
shell gets a process limit of 3,000 or less (guard.problems), and on Linux its systemd
unit matches the kit's and runs; on macOS, while
`coordinator.statusPage` is on, the status page's plist matches the kit's, is loaded, and
answers at its URL as the status server (status_page.problems); and the tools the policy needs, `gh` and `gh stack` when the defaults or
a repo rule push through gh stack, are present.

A check skipped because the config didn't resolve reports `skipped: …`, with ok True,
since the config check fails.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

import config
import githooks
import guard
import hookset
import notes
import reconcile
import render
import resolved as _resolved
import skill_layer
import skills_cli
import status_page
from config import Resolved

_SKIPPED = "skipped: the config didn't resolve"
# Seconds to wait for a tool's --version or --help.
_TIMEOUT = 10


@dataclass(frozen=True)
class Check:
    """One check's result, with the command or edit that fixes it when it fails."""
    name: str
    ok: bool
    detail: str
    fix: Optional[str]


def _config(value: Optional[Resolved]) -> Check:
    fix = f"edit {config.CONFIG}, then run addystack doctor"
    issues = render.aliases(value) if value is not None else []
    if value is not None and not issues:
        return Check("config", True, f"valid, layers {', '.join(value['layers'])}", None)
    if value is None:
        try:
            issues = config.validate(config.load_layers())
        except config.Invalid as invalid:
            issues = invalid.issues
    return Check("config", False, "; ".join(f"{issue.path}: {issue.message}" for issue in issues), fix)


def _read(path: Path) -> Optional[str]:
    """path's text, or None for a link or a file that's missing or can't be read."""
    try:
        return None if path.is_symlink() or not path.is_file() else path.read_text()
    except (OSError, UnicodeDecodeError):
        return None


def _stale(value: Resolved) -> Dict[Path, Optional[str]]:
    """Each file `addystack build` writes whose current text isn't the built text, with
    that text, and each built note it removes, with None. build, build --check, and doctor
    all decide freshness here."""
    outputs = {_resolved.STATE.expanduser(): json.dumps(value, indent=2) + "\n", **render.instructions(value),
               **notes.built(value)}
    return {**{path: text for path, text in outputs.items() if _read(path) != text},
            **{path: None for path in notes.orphans(value)}}


def _fresh(value: Optional[Resolved]) -> Check:
    if value is None:
        return Check("built files", True, _SKIPPED, None)
    stale = _stale(value)
    if stale:
        return Check("built files", False, f"out of date: {', '.join(map(str, stale))}", "addystack build")
    return Check("built files", True, "match the config", None)


def _notes(value: Optional[Resolved]) -> Check:
    if value is None:
        return Check("notes", True, _SKIPPED, None)
    found = notes.problems(value)
    if found:
        return Check("notes", False, "; ".join(problem for problem, _ in found), "; ".join(fix for _, fix in found))
    names = [note.stem for note in notes.sources()]
    return Check("notes", True, ", ".join(names) if names else f"none in {notes.source_dir()}", None)


def _enabled(value: Resolved) -> List[str]:
    return [host for host in ("claude", "codex") if value["hosts"].get(host)]


def _output(argv: List[str]) -> Optional[str]:
    """The command's first output line when it exits 0, else None."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=_TIMEOUT, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    lines = (done.stdout or done.stderr).strip().splitlines()
    return (lines[0] if lines else "") if done.returncode == 0 else None


def _ungated(value: Resolved) -> List[str]:
    """The hosts the config turns off whose CLI is on PATH: an agent run there gets none of
    the kit's hooks, the merge gates included."""
    return [host for host in ("claude", "codex") if not value["hosts"].get(host) and shutil.which(host)]


def _hosts(value: Optional[Resolved]) -> Check:
    if value is None:
        return Check("hosts", True, _SKIPPED, None)
    found, missing = [], []
    for host in _enabled(value):
        path = shutil.which(host)
        version = _output([path, "--version"]) if path else None
        if version is None:
            missing.append(host)
        else:
            found.append(f"{host} {version}".strip())
    if missing:
        names = " and ".join(missing)
        return Check("hosts", False, f"{names} {'is' if len(missing) == 1 else 'are'} enabled but not on PATH, or "
                     "--version fails", f"install {names}, or set {', '.join(f'hosts.{h}' for h in missing)} to false "
                     f"in {config.CONFIG}")
    # Only a warning: a machine may carry a CLI its user doesn't run agents in.
    off = [f"warning: {host} is on PATH but hosts.{host} is false, so an agent run in it gets no merge gates; "
           f"set it to true in {config.CONFIG} if you use it" for host in _ungated(value)]
    return Check("hosts", True, "; ".join([", ".join(found) or "none enabled", *off]), None)


def _skill_links(value: Optional[Resolved]) -> Check:
    if value is None:
        return Check("skill links", True, _SKIPPED, None)
    kit = Path(value["kit"])
    release = skill_layer.released(kit)
    if release is None:
        return Check("skill links", False, f"{kit / skill_layer.RELEASE} is missing or unreadable",
                     "reinstall addystack with npx skills add")
    core = skill_layer.core(release)
    # Each host's skills to add back, so a fix never reinstalls over another host's healthy copy.
    problems, notes, missing = [], [], {}
    for host in _enabled(value):
        folder = skills_cli.folder(host)
        dangling = [name for name in release if (folder / name).is_symlink() and not (folder / name).exists()]
        # Installed, as a folder or a link that resolves, without its SKILL.md.
        broken = [name for name in core if (folder / name).exists() and not (folder / name / "SKILL.md").is_file()]
        absent = [name for name in core if not os.path.lexists(folder / name)]
        if broken or dangling:
            missing[host] = sorted(broken + dangling)
        problems += [f"{render._home(folder / name)} is a dangling link" for name in dangling]
        problems += [f"{render._home(folder / name)} has no SKILL.md" for name in broken]
        if absent:
            notes.append(f"{render._home(folder)} has {len(core) - len(absent)} of {len(core)} core skills; not "
                         f"installed: {', '.join(absent)} ({skills_cli.add_hint(absent, [host])} adds them)")
    if not problems:
        return Check("skill links", True,
                     "; ".join(notes) or f"{len(core)} core skills in each enabled host's folder", None)
    fix = "remove each dangling link, then " if any("dangling" in problem for problem in problems) else ""
    adds = " and ".join(skills_cli.add_hint(names, [host]) for host, names in missing.items())
    return Check("skill links", False, "; ".join(problems), f"{fix}run {adds}, or link each from your checkout")


def _skill_refs(value: Optional[Resolved]) -> Check:
    """Each skill from the kit's repo, the kit's own entry included, that the lock pins to a ref,
    such as a branch or tag: `skills update` fetches every entry at its own ref, so one added from a branch to test it
    stays on that branch. Only a note, since a branch test may be deliberate, and doctor never
    rewrites a ref."""
    if value is None:
        return Check("skill refs", True, _SKIPPED, None)
    lock = skills_cli.locked()
    kit = skills_cli.source(lock)
    if kit is None:
        return Check("skill refs", True, f"not checked: {render._home(skills_cli.lock_path())} has no "
                     f"{skills_cli.KIT_SKILL} entry", None)
    # The skills CLI groups entries by the ref as written; a missing ref and an empty one both mean the default branch.
    away: Dict[str, List[str]] = {}
    for name in skills_cli.from_source(lock, kit):
        ref = lock[name].get("ref")
        if ref:
            away.setdefault(ref, []).append(name)
    if not away:
        return Check("skill refs", True, f"every skill from {kit} is on the default branch", None)
    names = sorted(name for group in away.values() for name in group)
    hosts = _enabled(value) or list(skills_cli.AGENTS)
    # Not skills_cli.add_hint, which adds from the kit's own ref: here the kit's entry may be the one on a branch.
    restore = " ".join(["npx skills add", shlex.quote(kit), "-g -y -a", *(skills_cli.AGENTS[host] for host in hosts),
                        "--skill", *names])
    where = "; ".join(f"{', '.join(group)} on {ref}" for ref, group in away.items())
    return Check("skill refs", True, f"skills from {kit} pinned to a ref, which update keeps: {where} "
                 f"({restore} puts each one the default branch has back on it)", None)


def _is_verifier(path: Path) -> bool:
    """Whether path reads as an agent whose frontmatter names it work-verifier."""
    try:
        lines = path.read_text().split("\n")
    except (OSError, UnicodeDecodeError):
        return False
    if lines[0] != "---" or "---" not in lines[1:]:
        return False
    return any(re.fullmatch(r"name:\s*(['\"]?)work-verifier\1\s*", line) for line in lines[1:lines.index("---", 1)])


def _same_text(path: Path, other: Path) -> bool:
    """Whether path and other both read and hold the same bytes."""
    try:
        return path.read_bytes() == other.read_bytes()
    except OSError:
        return False


def _agent(value: Optional[Resolved]) -> Check:
    if value is None:
        return Check("agent", True, _SKIPPED, None)
    if not value["hosts"].get("claude"):
        return Check("agent", True, "not needed: the claude host is off", None)
    link, source = reconcile.agent(), reconcile.agent_source()
    regular = os.path.lexists(link) and not link.is_symlink()
    # A link counts only when it's install's, to the copy verify-work ships: one to an older
    # copy, such as a kit checkout's repo root, would run that copy's instructions. A file
    # counts only when it holds that copy's text, for the same reason.
    if _is_verifier(link) and (_same_text(link, source) if regular else os.readlink(link) == str(source)):
        return Check("agent", True, f"{render._home(link)} is the work-verifier agent"
                     + ("" if regular else f", through {render._home(source)}"), None)
    if not os.path.lexists(source.parents[1]):
        return Check("agent", True, f"not needed: verify-work isn't in {render._home(source.parents[2])}", None)
    # verify-work's own copy is missing, or there but not the agent: only reinstalling
    # verify-work restores it, since install links to it as it is.
    restore = not _is_verifier(source)
    install = "addystack install"
    if restore:
        install = f"{skills_cli.add_hint(['verify-work'], ['claude'])}, then addystack install"
    fix = f"run {install}" if restore else install
    if regular:
        if not _is_verifier(link):
            problem = f"{render._home(link)} isn't the work-verifier agent"
        elif source.is_file():
            problem = f"{render._home(link)} differs from {render._home(source)}, so it's an older or edited copy"
        else:
            problem = (f"{render._home(link)} is a copy of the work-verifier agent, and {render._home(source)} "
                       "is missing")
        fix = f"move {render._home(link)} aside, then run {install}"
    elif not link.is_symlink():
        problem = f"{render._home(link)} is missing"
    elif os.readlink(link) == str(source):
        problem = (f"{render._home(link)} links to {render._home(source)}, which "
                   + ("isn't the work-verifier agent" if source.is_file() else "is missing"))
    else:
        problem = f"{render._home(link)} links to {os.readlink(link)}, not {render._home(source)}"
    return Check("agent", False, f"{problem}; verify-work's fork needs it to record a Done verdict", fix)


def _claude_hooks_off() -> Optional[str]:
    """Why Claude Code runs no hooks at all, when its user settings say `disableAllHooks`;
    None otherwise, a settings file that can't be read included, which drift reports."""
    path = hookset.settings_path("claude")
    try:
        settings = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if isinstance(settings, dict) and settings.get("disableAllHooks") is True:
        return f"claude: disableAllHooks is true in {render._home(path)}, so no hook runs, the merge gates included"
    return None


def _hooks(value: Optional[Resolved]) -> Check:
    if value is None:
        return Check("hooks", True, _SKIPPED, None)
    lines = [line for host in _enabled(value) for line in hookset.drift(value, host)]
    off = _claude_hooks_off() if "claude" in _enabled(value) else None
    trust = _codex_skips(value) if "codex" in _enabled(value) else []
    # A disable of a locked gate does nothing; say so, so the user doesn't think it's off.
    ignored = hookset.ignored_disables(value)
    note = [f"hooks.disable names {', '.join(ignored)}, which can't be turned off, so "
            f"{'it stays' if len(ignored) == 1 else 'they stay'} installed"] if ignored else []
    # An install keeps each Codex hook where Codex trusts it, so a hook turned on later runs
    # after the others; that's expected, not drift.
    note += [f"{line} (Codex keeps each hook in the place it trusts)"
             for line in (hookset.order(value, "codex") if "codex" in _enabled(value) else [])]
    if lines or off or trust:
        fix = " and ".join(step for step, needed in (("addystack install", lines),
                                                     (f"remove disableAllHooks from "
                                                      f"{render._home(hookset.settings_path('claude'))}", off),
                                                     (_CODEX_FIX, trust)) if needed)
        return Check("hooks", False, "; ".join(lines + ([off] if off else []) + trust + note), fix)
    return Check("hooks", True, "; ".join(["match the selection" if _enabled(value) else "no host enabled", *note]),
                 None)


def _git_hooks(value: Optional[Resolved]) -> Check:
    if value is None:
        return Check("git hooks", True, _SKIPPED, None)
    selected = hookset.git_hooks(value)
    try:
        wiring = githooks.drift(value)
    except ValueError as error:
        return Check("git hooks", False, str(error), "fix the file git names, then run addystack install")
    gone = githooks.missing(value)
    if not selected and not wiring:
        return Check("git hooks", True, "not needed: no git hook is selected", None)
    if wiring or gone:
        fixes = (["addystack install"] if wiring else []) + (
            [f"restore each script, executable, in the kit, or add its hook to hooks.disable in {config.CONFIG}"]
            if gone else [])
        return Check("git hooks", False, "; ".join(wiring + gone), "; ".join(fixes))
    events: Dict[str, List[str]] = {}
    for hook in selected:
        events.setdefault(hook.id, []).append(hook.event)
    reason = githooks.unsupported()
    if reason:
        # Not a failure: the wiring is in place, and git runs it once it can.
        get = "install" if shutil.which("git") is None else "upgrade"
        return Check("git hooks", True, f"off: {reason}; {get} git to turn {' and '.join(events)} on", None)
    return Check("git hooks", True, "; ".join(f"{id_} on {' and '.join(on)}" for id_, on in events.items()), None)


_CODEX_FIX = ("trust and enable each in codex's /hooks; for one that isn't loaded, check "
              "`[features] hooks` in its config.toml and that hooks.json parses")


def _codex_skips(value: Resolved) -> List[str]:
    """A line for each kit hook in Codex's hooks.json that Codex won't run: not loaded,
    untrusted, or disabled. Codex keys trust and the enabled flag by a hook's position, so
    removing an entry above a gate hands the gate its state. Nothing when codex can't
    answer, or hooks.json can't be read, which leaves the check to drift."""
    import hook_parity
    path = hookset.settings_path("codex")
    try:
        data = hook_parity.codex_hooks()
        installed = json.loads(path.read_text()).get("hooks", {})
    except (hook_parity.NotChecked, OSError, ValueError):
        return []
    source = os.path.realpath(path)
    listed = {(hook.get("eventName"), hook.get("command")): hook for entry in data
              for hook in entry.get("hooks", []) if os.path.realpath(hook.get("sourcePath", "")) == source}
    owned = hookset.owner(value)
    lines = []
    for event, groups in installed.items():
        for command in (hook.get("command", "") for group in groups for hook in group.get("hooks", [])):
            if not owned(event, command):
                continue
            hook = listed.get((event[0].lower() + event[1:], command))
            status = hook.get("trustStatus") if hook else None
            state = ("isn't loaded" if hook is None else f"is {status}" if status not in hook_parity.RUNS
                     else "is disabled" if hook.get("enabled") is False else None)
            if state:
                lines.append(f"codex: {event} {command} {state}")
    return lines


def _guard(value: Optional[Resolved]) -> Check:
    if value is None:
        return Check("memory guard", True, _SKIPPED, None)
    if hookset.host_profile() == "sandbox":
        return Check("memory guard", True, "not needed: a sandbox runs no service", None)
    if not hookset.guard_wanted(value):
        return Check("memory guard", True, "not needed: its hook isn't selected on this machine", None)
    if hookset.host_profile() != "darwin":
        lines = guard.problems(value, None)
        if lines:
            return Check("memory guard", False, "; ".join(lines), "addystack install")
        return Check("memory guard", True, "running, with its check queue", None)
    # One probe: a second could disagree with the first, as a shell timing out would.
    limit = guard.shell_limit()
    lines = guard.problems(value, limit)
    if lines:
        return Check("memory guard", False, "; ".join(lines), "addystack install")
    return Check("memory guard", True, f"loaded, and agent shells capped at {limit:,} processes", None)


def _status_page(value: Optional[Resolved]) -> Check:
    if value is None:
        return Check("status page", True, _SKIPPED, None)
    if not status_page.wanted(value):
        return Check("status page", True, "not needed: coordinator.statusPage is off on this machine", None)
    lines = status_page.problems(value)
    if not lines:
        return Check("status page", True, f"answering at {status_page.url()}", None)
    fix = "addystack install"
    if status_page.plist_text(value) is None:
        # The status server finds coordinator in any enabled host's folder, so one host is enough.
        hosts = _enabled(value)[:1]
        fix = f"{skills_cli.add_hint(['coordinator'], hosts)}, then addystack install" if hosts else \
            "enable a host in hosts, or turn coordinator.statusPage off"
    return Check("status page", False, "; ".join(lines), fix)


def _policy_tools(value: Optional[Resolved]) -> Check:
    if value is None:
        return Check("policy tools", True, _SKIPPED, None)
    table = value["policy"]
    if all(fields.get("pushVia") != "gh-stack" for fields in [table["defaults"], *(r["set"] for r in table["rules"])]):
        return Check("policy tools", True, "none needed", None)
    gh = shutil.which("gh")
    if gh is None:
        return Check("policy tools", False, "gh isn't on PATH, and a rule pushes through gh stack",
                     "install the GitHub CLI (https://cli.github.com), then gh extension install github/gh-stack")
    if _output([gh, "stack", "--help"]) is None:
        return Check("policy tools", False, "gh stack isn't installed, and a rule pushes through gh stack",
                     "gh extension install github/gh-stack")
    return Check("policy tools", True, "gh and gh stack", None)


def run(resolved: Optional[Resolved]) -> List[Check]:
    """Every check. With resolved None, the config didn't resolve, so the config check
    fails with its issues and the checks that need a resolved config are skipped."""
    return [_config(resolved), _fresh(resolved), _notes(resolved), _hosts(resolved), _skill_links(resolved),
            _skill_refs(resolved), _agent(resolved), _hooks(resolved), _git_hooks(resolved), _guard(resolved),
            _status_page(resolved), _policy_tools(resolved)]
