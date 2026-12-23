#!/usr/bin/env python3
"""Launchd watchdog: kill a coding agent's runaway command before it freezes the Mac. On
Linux, a systemd user service that runs only the check queue below.

Each command a `claude` or `codex` process starts is its direct child, and everything
that child spawns is that command's. Every half second this reads the user's processes
from the kernel (libproc, so it still works when the process table is full), attributes
each to its command, and SIGKILLs a command whose processes or physical footprint pass
its budget. When all agent commands together pass the total budget, it kills the biggest.
A notification and a line in ~/Library/Logs/agent-memory-guard.log say what died. The
agent's command fails with no output, since its wrapper shell dies too; in Claude Code,
agent-memory-guard-notice.py reads the log and tells the agent why.

Added after Oct 15, 2026: an agent's stress script lost its parallelism limit and started
200 vitest runs at once, about 4,500 node processes. Memory pressure went critical two
and a half minutes in and the Mac froze. Hooks can't catch this: they see only the
command text, and most of the kit's Bash hooks don't run in Codex. macOS has no memory limit for
a process tree, so this polls. `ulimit -Su 3000` in ~/.zshenv is the kernel backstop for
fork storms.

It also kills an abandoned command, one whose shell, the agent's direct child, is gone,
once it averages over half a core for 30 minutes. Added after Nov 2, 2026: an agent's
Vitest runs hung in a busy loop, and each `pkill` of the main Vitest process left its fork
worker spinning under launchd, since a fork worker exits only when it next messages its
parent. Ten of them ran at 100% CPU for 15 hours. Idle leftovers, such as a dev server an
agent started with `nohup`, stay. A command its agent still waits on, its servers
included, gets 2 hours at that rate, and dies only while still busy in its last 30
minutes, so a dev server's first build doesn't kill it: on Nov 27, 2026 two `bun` probe
scripts Codex started without a shell spun at 100% CPU for 9 and 11 hours under a live
Codex, long after their threads finished. Claude Code in a terminal sets no time limit on
a background command, so 2 hours is a budget, not an agent's cap: in November 2026 no Codex
rollout on one Mac polled one command for more than 37 minutes.

On Linux it reads processes from /proc and logs to agent-memory-guard.log in the state
folder (ADDYSTACK_STATE, else ~/.local/state/addystack). The kill rules, the per-command
and total budgets and the CPU rule above, run on macOS only (KILL_RULES): there a cgroup,
such as the slice T3 Code runs agents in, bounds memory, and no rule kills a spinning
leftover. Nothing notifies; the log and agent-memory-guard-notice.py carry every kill.

It also queues type checks and lints (tsc, tsgo, tsgolint, oxlint, eslint): at most
checkQueue.maxChecks busy ones run at once across every agent's commands, and a new one
waits while running checks and test runs (jest, vitest not watching) use
checkQueue.maxCores cores or more (Governor).
Added after Nov 27, 2026: five agents' type checks and lint runs, turbo's eight lint tasks
each, used all 18 cores and throttled the Mac. A waiting check is SIGSTOPped within a tick
of its start, never mid-run, saved to ~/.local/state/addystack/check-queue.json first, and
resumed oldest first when one finishes or goes idle; one still waiting after 15 minutes
with the queue full is killed, and agent-memory-guard-notice.py tells the agent why, as it
does for every kill here. The next guard start, a SIGTERM,
`"checkQueue": {"enabled": false}`, or any governor error resumes every waiting check. A
running check idle for 30 seconds (under 0.1 cores) stops counting toward maxChecks, so a
watcher can't hold a slot; one that wakes counts again without being stopped, so the count
can pass maxChecks for a while. Test runs count toward the CPU gate only, and are never
held, since a stop past a test's timeout fails it. Nor is a check a test run started: under
vitest or jest it's part of that run, and under `node --test` it counts toward maxChecks
like any other. Until Dec 23, 2026 test runs counted toward maxChecks too, so ten idle
Vitest runs held one-second type checks for minutes on a Mac 63% idle.

On macOS a new check also waits while agent commands together use more than the total budget
less CHECK_FOOTPRINT, since a killed command costs more than a wait. Memory alone never
kills a waiting check: once it has waited 15 minutes, only the cap and the cores hold it,
neither memory nor the 2 seconds between admissions.

Known limits:
- A checker started outside an agent's commands, in the user's own terminal, isn't
  queued, and its CPU doesn't count toward the gate.
- A checker that runs under another name, or as a later argument of a script only that
  script knows, such as `node build.js` calling tsc's API in-process, isn't queued.
- A checker is the binary, or the first argument an interpreter gets that isn't an
  option, so one after an option's own argument, as in `node --require x.cjs tsc`, isn't
  queued. A watcher is told only by its first argument or a watch flag, so `vitest
  --config v.ts watch` counts as a test run.
- A check admitted under the memory limit isn't counted until it grows, so big ones
  admitted seconds apart, or a test run growing beside one, can still pass the total budget.
- A command whose binary or script is named vitest or jest is taken for a test run, so
  checks it starts are held by nothing and count only toward the cores.
- A check started by a test runner other than vitest, jest, or `node --test`, or by a
  watching one, can be held, which can time out its test.
- A worker launchd reaps, never one of its command's processes, such as one whose parent
  exited in the same half second, leaves the CPU it had counted as a debt no process
  repays (cpu_gained), which hides that ancestor's later reaped CPU, so a busy check can
  read idle and the busy rule count low.
- An orphan of an Apple binary (sleep, yes, zsh) whose command exited within one
  half-second tick escapes, since macOS hides those binaries' environment; the ulimit
  backstop caps how many there can be. Work an agent hands to launchd or XPC, or starts
  with a cleared environment, escapes too.
- Codex counts as an agent only when T3 Code starts it, or its process is named codex.
- Processes are signalled by pid right after their kernel id is rechecked; only a pid
  reused within those microseconds would be hit. Linux has no kernel id: there it's the
  start time, in clock ticks, with the pid.
- On Linux an exec is seen by a change in argv, so a shell that execs the same command
  line keeps its version.
- A process running as another user (a `sudo` child) isn't seen.
- An agent's direct child that isn't a shell counts as a service, such as an MCP server:
  it gets the per-command budgets, and only its use past 1 GB and 10 processes counts
  toward the total. Under Codex it also needs a readable environment without the agent
  mark, so a Codex server that's an Apple binary, such as Xcode's mcpbridge, counts in
  full, and a command Codex starts with a cleared environment and no shell gets the
  allowance. So does a Claude command that `exec`s out of its wrapper shell. The CPU rule
  doesn't use this split, so a server over half a core for 2 hours dies like a command.
- An orphan in a process group led by an installed app's own executable (under
  /Applications/, the one its bundle's Info.plist names) isn't agent work by its
  environment alone, since an app such as OrbStack starts its VM with the environment of whichever
  command woke it.
- Codex's code-mode host, a small long-lived server T3 starts with the agent mark,
  counts toward the total, and like Xcode's mcpbridge falls under the 2-hour CPU rule.
  It's one process under each Codex app-server, so killing it fails the `exec` calls of
  every Codex thread on that app-server, not only the one that kept it busy.
- A CPU-heavy job an agent starts dies at over half a core: after 30 minutes when the
  agent doesn't wait on it (`nohup` or `&`), after 2 hours, still busy in the last 30
  minutes, when it does, a background task it tracks included. Run a longer one in a terminal, outside the agent.
- A worker whose parent exits before reaping it loses the CPU it used after the last tick
  saw it.
- When the guard starts, or a command moves between waited-on and abandoned, a worker that
  has exited but isn't reaped yet when that first scan reads it counts all its CPU once its
  parent reaps it, CPU from before the window included."""
import ctypes, ctypes.util, hashlib, json, os, plistlib, re, signal, struct, subprocess, sys, time, zlib
from collections import namedtuple

AGENTS = {"claude", "codex"}
GB = 1024 ** 3
# Measured on a large work repo: the incident's single test peaks at 17 processes and 0.7 GB, the
# full unit suite (`bun run test:unit`) at 229 processes and 13.6 GB. The Mac has 48 GB
# and idles at about 12 GB, so agent commands together get 28 GB. The incident's storm
# passes 600 processes at about 35 runs.
MAX_PROCESSES = 600
MAX_FOOTPRINT = 20 * GB
MAX_TOTAL_PROCESSES = 1500
MAX_TOTAL_FOOTPRINT = 28 * GB
INTERVAL_SECONDS = 0.5
# A service's use past this allowance is work it runs, and counts toward the total. Idle
# MCP servers measured 0.06 to 0.14 GB and 1 or 2 processes each on Nov 8, 2026.
SERVICE_IDLE_FOOTPRINT = 1 * GB
SERVICE_IDLE_PROCESSES = 10
# An abandoned command is killed once it averages ABANDONED_CORES over the window. A
# spinning Vitest worker uses 1 core; an idle dev server, under 0.05.
ABANDONED_CORES = 0.5
ABANDONED_WINDOW_SECONDS = 30 * 60
# A command its agent still waits on, an agent's server included, is killed once it
# averages ABANDONED_CORES over this longer window and over the last
# ABANDONED_WINDOW_SECONDS of it.
ATTENDED_WINDOW_SECONDS = 2 * 60 * 60
CHECKPOINT_SECONDS = 5  # CPU in a window's first this-many seconds may go uncounted
STATE = os.path.expanduser(os.environ.get("ADDYSTACK_STATE", "~/.local/state/addystack"))
# With the user's other logs on macOS, and beside the check queue's state elsewhere.
LOG = (os.path.expanduser("~/Library/Logs/agent-memory-guard.log") if sys.platform == "darwin"
       else os.path.join(STATE, "agent-memory-guard.log"))
# The kill rules (runaway, Abandoned) run on macOS only: on Linux a cgroup, such as the
# slice T3 Code runs agents in, bounds their memory, and only the check queue runs.
KILL_RULES = sys.platform == "darwin"

# ident is the kernel's process id that's never reused within a boot and survives exec;
# version changes on every exec (XNU kern_exec.c, "identity version"); parent_ident is
# the parent's ident, so a parent link survives pid reuse.
# cpu is the process's own user plus system time and reaped its reaped children's, in
# nanoseconds, or None when the read failed; start is when it started, in seconds since
# the epoch. tool_call is the CODEX_TOOL_CALL_ID Codex gives each command, or None.
Proc = namedtuple("Proc", "pid ppid pgid ident version parent_ident footprint argv marked "
                  "cpu start reaped tool_call", defaults=(0, 0, 0, None))


class BsdInfo(ctypes.Structure):  # struct proc_bsdinfo, <sys/proc_info.h>
    _fields_ = [("flags", ctypes.c_uint32), ("status", ctypes.c_uint32),
                ("xstatus", ctypes.c_uint32), ("pid", ctypes.c_uint32),
                ("ppid", ctypes.c_uint32), ("uid", ctypes.c_uint32), ("gid", ctypes.c_uint32),
                ("ruid", ctypes.c_uint32), ("rgid", ctypes.c_uint32),
                ("svuid", ctypes.c_uint32), ("svgid", ctypes.c_uint32), ("rfu", ctypes.c_uint32),
                ("comm", ctypes.c_char * 16), ("name", ctypes.c_char * 32),
                ("nfiles", ctypes.c_uint32), ("pgid", ctypes.c_uint32),
                ("pjobc", ctypes.c_uint32), ("tdev", ctypes.c_uint32),
                ("tpgid", ctypes.c_uint32), ("nice", ctypes.c_int32),
                ("start_sec", ctypes.c_uint64), ("start_usec", ctypes.c_uint64)]


class UniqueIds(ctypes.Structure):  # struct proc_uniqidentifierinfo, XNU proc_info.h
    _fields_ = [("uuid", ctypes.c_uint8 * 16), ("ident", ctypes.c_uint64),
                ("parent_ident", ctypes.c_uint64), ("version", ctypes.c_int32),
                ("orig_ppid_version", ctypes.c_int32), ("reserved", ctypes.c_uint64 * 2)]


class ProcInfo(ctypes.Structure):  # PROC_PIDT_BSDINFOWITHUNIQID
    _fields_ = [("bsd", BsdInfo), ("ids", UniqueIds)]


class RusageInfo(ctypes.Structure):  # struct rusage_info_v1, <sys/resource.h>
    _fields_ = [("uuid", ctypes.c_uint8 * 16), ("user_time", ctypes.c_uint64),
                ("system_time", ctypes.c_uint64), ("pkg_idle_wkups", ctypes.c_uint64),
                ("interrupt_wkups", ctypes.c_uint64), ("pageins", ctypes.c_uint64),
                ("wired_size", ctypes.c_uint64), ("resident_size", ctypes.c_uint64),
                ("phys_footprint", ctypes.c_uint64), ("start_abstime", ctypes.c_uint64),
                ("exit_abstime", ctypes.c_uint64), ("child_user_time", ctypes.c_uint64),
                ("child_system_time", ctypes.c_uint64), ("child_pkg_idle_wkups", ctypes.c_uint64),
                ("child_interrupt_wkups", ctypes.c_uint64), ("child_pageins", ctypes.c_uint64),
                ("child_elapsed_abstime", ctypes.c_uint64)]


class Timebase(ctypes.Structure):  # struct mach_timebase_info, <mach/mach_time.h>
    _fields_ = [("numer", ctypes.c_uint32), ("denom", ctypes.c_uint32)]


libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
PROC_RUID_ONLY, PROC_PIDT_BSDINFOWITHUNIQID, RUSAGE_INFO_V1 = 5, 18, 1
CTL_KERN, KERN_ARGMAX, KERN_PROCARGS2 = 1, 8, 49


def sysctl(mib, buf):
    length = ctypes.c_size_t(len(buf))
    mib = (ctypes.c_int * len(mib))(*mib)
    if libc.sysctl(mib, len(mib), buf, ctypes.byref(length), None, 0) != 0:
        return None
    return ctypes.string_at(buf, length.value)


# KERN_ARGMAX is macOS's. Elsewhere the module still imports, so its tests run on Linux.
if sys.platform == "darwin":
    ARGMAX = struct.unpack("i", sysctl([CTL_KERN, KERN_ARGMAX], ctypes.create_string_buffer(4)))[0]
    args_buffer = ctypes.create_string_buffer(ARGMAX)  # reused: ARGMAX is 1 MB
    # rusage_info's CPU times are Mach ticks, which are nanoseconds on Intel only.
    timebase = Timebase()
    libc.mach_timebase_info(ctypes.byref(timebase))
    NS_PER_TICK = timebase.numer / timebase.denom
# Environment variables an agent passes to everything it runs: Claude Code sets
# CLAUDECODE, T3 Code starts Codex with CODEX_INTERNAL_ORIGINATOR_OVERRIDE, and Codex
# gives each shell command CODEX_THREAD_ID, however Codex was started.
AGENT_ENV = (b"CLAUDECODE=", b"CODEX_INTERNAL_ORIGINATOR_OVERRIDE=", b"CODEX_THREAD_ID=")
# Codex 0.172 sets it to the exec call's id, which its PostToolUse hook gets as tool_use_id.
TOOL_CALL_ENV = b"CODEX_TOOL_CALL_ID="
command_lines = {}


def parse_procargs(raw):
    """KERN_PROCARGS2 is argc, the exec path, NUL padding, argv, then the environment.
    Returns argv, whether the environment marks the process as agent work, or None when
    the environment is hidden or empty, as macOS hides Apple binaries', and its
    CODEX_TOOL_CALL_ID or None."""
    argc = struct.unpack("i", raw[:4])[0]
    body = raw[4:]
    start = body.find(b"\0")
    while 0 <= start < len(body) and body[start] == 0:
        start += 1
    fields = body[start:].split(b"\0") if start >= 0 else []
    args = [arg.decode(errors="replace") for arg in fields[:argc]]
    env = [var for var in fields[argc:] if var]
    return (args, *env_marks(env))


def env_marks(env):
    """Whether environment variables env (bytes, NAME=value) mark agent work, or None
    when there are none, and its CODEX_TOOL_CALL_ID or None."""
    tool_call = next((var[len(TOOL_CALL_ENV):].decode(errors="replace") for var in env
                      if var.startswith(TOOL_CALL_ENV)), None)
    return any(var.startswith(AGENT_ENV) for var in env) if env else None, tool_call


def command_line(pid, ident, version):
    """The process's argv, agent mark, and Codex tool call, read once per exec. The kernel hides argv from
    other users and the environment of Apple's own binaries (sleep, zsh), so either can
    come back empty; a failed read is retried next tick."""
    key = (ident, version)
    if key not in command_lines:
        raw = sysctl([CTL_KERN, KERN_PROCARGS2, pid], args_buffer)
        if not raw:
            return [], False, None
        command_lines[key] = parse_procargs(raw)
    return command_lines[key]


def libproc_processes():
    """Every live process of this user, read in-process so a full process table can't
    stop it."""
    count = libc.proc_listpids(PROC_RUID_ONLY, os.getuid(), None, 0) // 4 + 256
    pids = (ctypes.c_int * count)()
    found = libc.proc_listpids(PROC_RUID_ONLY, os.getuid(), pids, ctypes.sizeof(pids)) // 4
    result = {}
    for pid in pids[:found]:
        info, usage = proc_info(pid), RusageInfo()
        if pid <= 0 or info is None:
            continue  # exited since the listing
        footprint, cpu, reaped = 0, None, None
        if libc.proc_pid_rusage(pid, RUSAGE_INFO_V1, ctypes.byref(usage)) == 0:
            footprint = usage.phys_footprint
            cpu = int((usage.user_time + usage.system_time) * NS_PER_TICK)
            reaped = int((usage.child_user_time + usage.child_system_time) * NS_PER_TICK)
        ident, version = info.ids.ident, info.ids.version
        argv, marked, tool_call = command_line(pid, ident, version)
        result[pid] = Proc(pid, info.bsd.ppid, info.bsd.pgid, ident, version,
                           info.ids.parent_ident, footprint, argv, marked, cpu,
                           info.bsd.start_sec + info.bsd.start_usec / 1e6, reaped, tool_call)
    live = {(p.ident, p.version) for p in result.values()}
    for key in [key for key in command_lines if key not in live]:
        del command_lines[key]
    return result


def proc_info(pid):
    info = ProcInfo()
    if libc.proc_pidinfo(pid, PROC_PIDT_BSDINFOWITHUNIQID, 0, ctypes.byref(info),
                         ctypes.sizeof(info)) != ctypes.sizeof(info):
        return None
    return info


def libproc_identity(pid):
    info = proc_info(pid)
    return info and info.ids.ident


# Linux's scan, from /proc. A process's ident is its start time, in clock ticks since boot,
# above its pid: pid_max is at most 2**22, so no two processes in a boot share one, and
# like XNU's it survives exec. Its version is a checksum of its argv, which changes on
# exec, and on a rewrite of its title, which macOS's argv read shows too.
PID_BITS = 22
CLOCK_TICKS = os.sysconf("SC_CLK_TCK")
PAGE_SIZE = os.sysconf("SC_PAGE_SIZE")


def _stat(root, pid):
    """(ppid, pgid, cpu ticks, reaped ticks, start ticks, resident pages) from
    <root>/<pid>/stat, or None once it's gone."""
    try:
        with open(f"{root}/{pid}/stat", "rb") as file:
            raw = file.read()
        # Fields from the state on, field 3 in proc(5): the name before it, in parentheses,
        # may hold spaces and parentheses itself.
        fields = raw[raw.rindex(b")") + 2:].split()
        return (int(fields[1]), int(fields[2]), int(fields[11]) + int(fields[12]),
                int(fields[13]) + int(fields[14]), int(fields[19]), int(fields[21]))
    except (OSError, ValueError, IndexError):
        return None


def proc_processes(root="/proc", wall=time.time):
    """libproc_processes from a /proc tree at root. A process's environment is read once
    per exec; one it can't read, or an empty one, leaves its agent mark unknown. Boot time
    is `wall` less the uptime, which counts in hundredths like a process's start: the
    stat file's btime is whole seconds, so starts read from it could be a second early."""
    with open(f"{root}/uptime", "rb") as file:
        boot = wall() - float(file.read().split()[0])
    uid, result, live = os.getuid(), {}, set()
    for name in os.listdir(root):
        if not name.isdigit():
            continue
        pid = int(name)
        try:
            if os.stat(f"{root}/{name}").st_uid != uid:
                continue
            with open(f"{root}/{name}/cmdline", "rb") as file:
                raw = file.read()
        except OSError:
            continue  # exited since the listing
        stat = _stat(root, pid)
        if stat is None:
            continue
        ppid, pgid, cpu, reaped, start, pages = stat
        ident, version = start << PID_BITS | pid, zlib.crc32(raw)
        argv = [arg.decode(errors="replace") for arg in raw.split(b"\0")[:-1]] if raw else []
        key = (ident, version)
        if key not in command_lines:
            try:
                with open(f"{root}/{name}/environ", "rb") as file:
                    env = [var for var in file.read().split(b"\0") if var]
            except OSError:
                env = []
            command_lines[key] = (argv, *env_marks(env))
        live.add(key)
        _, marked, tool_call = command_lines[key]
        # The parent's ident comes from this scan, so a parent that started after the
        # child is another process with its exited parent's pid.
        result[pid] = Proc(pid, ppid, pgid, ident, version, ppid, pages * PAGE_SIZE, argv, marked,
                           cpu * 10 ** 9 // CLOCK_TICKS, boot + start / CLOCK_TICKS,
                           reaped * 10 ** 9 // CLOCK_TICKS, tool_call)
    for pid, proc in result.items():
        parent = result.get(proc.ppid)
        started = parent is not None and parent.ident >> PID_BITS <= proc.ident >> PID_BITS
        result[pid] = proc._replace(parent_ident=parent.ident if started else 0)
    for key in [key for key in command_lines if key not in live]:
        del command_lines[key]
    return result


def proc_identity(pid, root="/proc"):
    stat = _stat(root, pid)
    return stat and stat[4] << PID_BITS | pid


# The scan the guard runs: libproc on macOS, /proc elsewhere.
processes, identity = ((libproc_processes, libproc_identity) if sys.platform == "darwin"
                       else (proc_processes, proc_identity))


def is_agent(proc):
    return bool(proc.argv) and os.path.basename(proc.argv[0]) in AGENTS


SHELLS = {"sh", "bash", "zsh", "dash", "fish"}


def is_service(proc, agent):
    """A server an agent keeps for its session, such as an MCP server: a direct child that
    isn't a shell. Claude Code runs each command in a compound shell that never execs, and
    passes CLAUDECODE to its servers. Codex's shell can exec into the program, which keeps
    the agent mark, while Codex starts its servers with a cleared environment; so under
    Codex a service also needs a readable environment without the mark."""
    if not proc.argv or os.path.basename(proc.argv[0]).lstrip("-") in SHELLS:
        return False
    return os.path.basename(agent.argv[0]) == "claude" or proc.marked is False


bundle_executables = {}


def bundle_executable(bundle):
    """The executable an app bundle's Info.plist names, or None."""
    if bundle not in bundle_executables:
        try:
            with open(os.path.join(bundle, "Contents", "Info.plist"), "rb") as info:
                bundle_executables[bundle] = plistlib.load(info).get("CFBundleExecutable")
        except Exception:  # a missing or malformed plist must not fail every tick
            bundle_executables[bundle] = None
    return bundle_executables[bundle]


def is_installed_app(proc):
    """An installed app's own process, such as OrbStack's VM, which leads its own process
    group and inherits the environment of the agent command that woke it. It's the
    executable its bundle's Info.plist names, a nested helper app's included; a CLI the
    app bundles, such as Stremio's node or ChatGPT's, stays agent work, and so do
    Homebrew's Python and Playwright's browsers, which aren't under /Applications/."""
    if not proc.argv or proc.pgid != proc.pid or not proc.argv[0].startswith("/Applications/"):
        return False
    bundle, marker, name = proc.argv[0].rpartition(".app/Contents/MacOS/")
    # A framework's Python.app is the interpreter /usr/bin/python3 runs, not an app.
    return (bool(marker) and "/" not in name and ".framework/" not in bundle
            and bundle_executable(bundle + ".app") == name)


class Owners:
    """Which agent command owns each process. A process keeps its owner after its parent
    exits, and a new orphan joins the command whose process group it's in, so
    backgrounded and reparented jobs still count. An orphan whose command exited before
    any tick saw it is grouped by process group when its environment marks it as agent
    work, headed by the first such orphan seen."""

    def __init__(self):
        self.owner = {}  # process ident -> head: the ident of the command's first process
        self.group = {}  # pgid a command head leads -> head
        self.services = set()  # heads that are an agent's servers, not its commands
        # head -> its argv when first seen, so a Codex shell that execs into its program
        # still names the command it ran.
        self.argv = {}

    def resolve(self, procs, agents):
        owner = {}
        for pid in procs:
            if pid == os.getpid():
                continue  # stopping itself would leave the command stopped, never killed
            # Walk up to an agent, a known process, or a missing parent, then resolve
            # back down: a process inherits its parent's owner, else keeps its own.
            chain, head = [], None
            while True:
                proc = procs[pid]
                key = proc.ident
                if key in owner:
                    head = owner[key]
                    break
                if pid in agents:
                    owner[key] = None
                    break
                parent = procs.get(proc.ppid)
                if parent is not None and parent.ident != proc.parent_ident:
                    parent = None  # the parent exited and its pid was reused mid-scan
                if parent is not None and parent.pid in agents:
                    head = owner[key] = key
                    break
                chain.append(proc)
                if parent is None or parent.pid <= 1 or len(chain) > len(procs):
                    break
                pid = parent.pid
            for proc in reversed(chain):
                head = head or self.owner.get(proc.ident) or self.group.get(proc.pgid)
                # Not while the group's leader is an app, or unread, so may be one: the
                # adoption outlives the read.
                leader = procs.get(proc.pgid)
                if (head is None and proc.marked and not (
                        leader is not None and (not leader.argv or is_installed_app(leader)))):
                    head = self.group[proc.pgid] = proc.ident
                owner[proc.ident] = head
        return owner

    def attribute(self, procs):
        agents = {pid for pid, proc in procs.items() if is_agent(proc)}
        # A group id is only reused once the group is empty, so a remembered group stays
        # valid while a process already known to be in it is alive.
        known = {(proc.pgid, self.owner[proc.ident]) for proc in procs.values()
                 if proc.ident in self.owner}
        self.group = {pgid: head for pgid, head in self.group.items() if (pgid, head) in known}
        groups = dict(self.group)
        owner = self.resolve(procs, agents)
        if self.group != groups:  # a group found late in the scan applies to all of it
            owner = self.resolve(procs, agents)
        self.owner = {ident: head for ident, head in owner.items() if head}
        commands = {}
        for proc in procs.values():
            head = self.owner.get(proc.ident)
            if head:
                commands.setdefault(head, []).append(proc)
                if proc.ident == head and proc.pgid == proc.pid:
                    self.group[proc.pgid] = head
                parent = procs.get(proc.ppid)
                if (proc.ident == head and parent is not None and is_agent(parent)
                        and parent.ident == proc.parent_ident and is_service(proc, parent)):
                    self.services.add(head)
        self.services &= commands.keys()
        for head, members in commands.items():
            first = next((proc for proc in members if proc.ident == head), None)
            if head not in self.argv and first is not None and first.argv:
                self.argv[head] = list(first.argv)
        self.argv = {head: argv for head, argv in self.argv.items() if head in commands}
        return commands


def footprint(members):
    return sum(proc.footprint for proc in members)


def counted(head, members, services):
    """What a command adds to the total, as (processes, bytes). A service adds only what
    it uses past an idle server's allowance, so work it runs, such as a job in Codex's
    Node REPL, still counts."""
    if head not in services:
        return len(members), footprint(members)
    return (max(0, len(members) - SERVICE_IDLE_PROCESSES),
            max(0, footprint(members) - SERVICE_IDLE_FOOTPRINT))


def usage(commands, services):
    """{head: what counted() says that command adds to the total}."""
    return {head: counted(head, members, services) for head, members in commands.items()}


def runaway(commands, services=frozenset(), used=None):
    """Return (head, reason) for the command to kill, or None. A service gets the
    per-command budgets, and only its use past the idle allowance counts toward the
    total: on Nov 8, 2026 one Codex server's 54 sessions kept 19 GB of idle MCP servers,
    and the total killed real work all evening. `used` is usage()'s answer, when the caller
    has it."""
    for head, members in commands.items():
        if len(members) > MAX_PROCESSES:
            return head, f"{len(members)} processes, over the per-command {MAX_PROCESSES}"
        if footprint(members) > MAX_FOOTPRINT:
            return head, (f"{footprint(members) / GB:.1f} GB, over the per-command "
                          f"{MAX_FOOTPRINT / GB:g} GB")
    used = usage(commands, services) if used is None else used
    if not used:
        return None
    total_processes = sum(processes for processes, _ in used.values())
    total_footprint = sum(size for _, size in used.values())
    if total_processes > MAX_TOTAL_PROCESSES:
        head = max(used, key=lambda h: used[h][0])
        return head, (f"agent commands at {total_processes} processes, over the total "
                      f"{MAX_TOTAL_PROCESSES}; this is the biggest")
    if total_footprint > MAX_TOTAL_FOOTPRINT:
        head = max(used, key=lambda h: used[h][1])
        return head, (f"agent commands at {total_footprint / GB:.1f} GB, over the total "
                      f"{MAX_TOTAL_FOOTPRINT / GB:g} GB; this is the biggest")
    return None


class Abandoned:
    """CPU use of each abandoned command since it was first seen abandoned. Each tick adds
    what every member used since the tick before, its own and its reaped children's, so
    a worker that exits between ticks, or lives less than one, still counts through the
    ancestor that reaps it. What a vanished member already counted becomes a debt that
    only that ancestor's reaped CPU repays, so the total never drops or counts it twice,
    even when a scan reads the parent before the reap. The window is 30 minutes of awake
    time, on the monotonic clock, which stops while the Mac sleeps: CPU only burns while
    it's awake. Process start times are compared with the wall clock. A command an agent
    still waits on, its shell or itself a direct child of a live agent, is measured the
    same way over the 2-hour window, and must average over half a core in its last 30
    minutes too; one that moves between the two states starts over."""

    def __init__(self):
        # head -> (attended, wall time first seen in that state,
        #          last {ident: (cpu ns, reaped ns, parent ident)},
        #          debt, cpu_gained's own state, total ns, [(time, total)] oldest first)
        self.state = {}

    def busy(self, commands, agents, now, wall=None):
        """Return (head, reason) for a command whose CPU inside the last window is over
        ABANDONED_CORES for the whole window, or None: 30 minutes for an abandoned command,
        2 hours and its last 30 minutes for one an agent still waits on. `agents` maps each agent's pid to its
        kernel id, so a reused pid can't pass for one."""
        wall = now if wall is None else wall
        found, kept = None, {}
        for head, members in commands.items():
            attended = any(agents.get(proc.ppid) == proc.parent_ident for proc in members)
            window = ATTENDED_WINDOW_SECONDS if attended else ABANDONED_WINDOW_SECONDS
            state = self.state.get(head)
            if state is None or state[0] != attended:
                state = (attended, wall, {}, {}, 0, [])
            _, began, last, debt, total, marks = state
            gained, seen, debt = cpu_gained(members, last, debt, began)
            total += gained
            if not marks or now - marks[-1][0] >= CHECKPOINT_SECONDS:
                marks = marks + [(now, total)]
            while now - marks[0][0] > window:
                marks.pop(0)  # only CPU inside the window counts
            kept[head] = (attended, began, seen, debt, total, marks)
            since, before = marks[0]
            if found or now - since < window - CHECKPOINT_SECONDS:
                continue
            # Divided by the whole window, CPU from its first few seconds is left out, so
            # this never reads above the true average.
            cores = (total - before) / 1e9 / window
            if attended:
                # It must still be busy: a build before its server starts (`next build &&
                # next start`) doesn't kill the server once it idles.
                _, recent = next(mark for mark in marks
                                 if now - mark[0] <= ABANDONED_WINDOW_SECONDS)
                if (total - recent) / 1e9 / ABANDONED_WINDOW_SECONDS <= ABANDONED_CORES:
                    continue
            if cores > ABANDONED_CORES:
                label = "busy while its agent waits on it" if attended else "abandoned by its agent"
                found = head, f"{label}, at {cores:.1f} cores for {window // 60} min"
        self.state = kept
        return found


# A debt fully repaid is kept this many calls more, so a worker a scan missed while its
# parent's reaps repaid it still comes back to its old reading. An unpaid debt never expires:
# a parent may reap long after a worker exits.
PAID_DEBT_CALLS = 2


def cpu_gained(members, last, debt, began):
    """CPU in ns the members used since `last` (from the call before), their own and their
    reaped children's, so a worker that exits between calls, or lives less than one, still
    counts through the ancestor that reaps it. What a vanished member already counted
    becomes a debt against its nearest ancestor still here, which that ancestor's reaped
    CPU repays, however late, so the total never counts it twice. A member a scan missed
    that comes back cancels its debt and goes on from its old reading. A member not in
    `last` counts all its CPU when it started after `began` (epoch seconds), else from now.
    `last` maps each member read to its reading; `debt` is this function's own state: pass
    back what both returned. Returns (ns, the new last, the new debt)."""
    here = {proc.ident for proc in members}
    last = dict(last)
    # vanished ident -> (creditor ident, ns still owed, its last reading, calls since repaid)
    debt = {ident: list(entry) for ident, entry in debt.items()}
    gained_total = 0
    for ident in [ident for ident in debt if ident in here and ident not in last]:
        # Missed for a scan: its old reading still holds, and what its debt absorbed from
        # its parent's reaps was other workers' CPU. It repays that parent's other debts
        # first, since a sibling that exited meanwhile was counted already; the rest counts.
        creditor, owed, reading, _ = debt.pop(ident)
        last[ident] = reading
        freed = reading[0] + reading[1] - owed
        for entry in (entry for entry in debt.values() if entry[0] == creditor):
            repaid = min(freed, entry[1])
            entry[1] -= repaid
            freed -= repaid
        gained_total += freed
    for ident in last.keys() - here:
        cpu, reaped, parent = last[ident]
        debt[ident] = [parent, cpu + reaped, last[ident], 0]
    for entry in debt.values():
        # The nearest ancestor still here reaps it, directly or through parents that
        # vanished with it.
        while entry[0] in last and entry[0] not in here:
            entry[0] = last[entry[0]][2]
    debt = {ident: entry for ident, entry in debt.items()
            if entry[0] in here and (entry[1] > 0 or entry[3] < PAID_DEBT_CALLS)}
    seen = {}
    for proc in members:
        if proc.cpu is None:  # a failed read keeps the last value
            if proc.ident in last:
                seen[proc.ident] = last[proc.ident]
            continue
        if proc.ident in last:
            cpu, reaped, _ = last[proc.ident]
            gained_total += max(0, proc.cpu - cpu)
            gained = max(0, proc.reaped - reaped)
            for entry in (entry for entry in debt.values() if entry[0] == proc.ident):
                repaid = min(gained, entry[1])  # oldest first
                entry[1] -= repaid
                gained -= repaid
            gained_total += gained
        elif proc.start > began:
            gained_total += proc.cpu + proc.reaped  # started since: all of it is new
        # else it existed before tracking began, so it counts from now
        seen[proc.ident] = (proc.cpu, proc.reaped, proc.parent_ident)
    for entry in debt.values():
        if entry[1] == 0:
            entry[3] += 1
    return gained_total, seen, {ident: tuple(entry) for ident, entry in debt.items()}


def signal_all(members, sig, send=os.kill, current=identity):
    """Signal each member that's still the same process; return the pids that refused."""
    refused = []
    for proc in members:
        if current(proc.pid) != proc.ident:
            continue  # exited, or the pid now belongs to another process
        try:
            send(proc.pid, sig)
        except ProcessLookupError:
            pass
        except PermissionError:
            refused.append(proc.pid)
    return refused


def kill(owners, head, scan=processes, send=os.kill, current=identity, log=None):
    """Stop the command until no new process joins it, then kill it all. `log`, when
    given, gets the members about to die, before the kill, so a log line names every call
    it ends. Returns the members killed and the pids that refused."""
    stopped = {}
    try:
        for _ in range(20):
            members = owners.attribute(scan()).get(head, [])
            new = [proc for proc in members if proc.ident not in stopped]
            if not new:
                break
            signal_all(new, signal.SIGSTOP, send, current)
            stopped.update((proc.ident, proc) for proc in new)
        if log is not None:
            log(list(stopped.values()))
    finally:  # never leave a command stopped
        refused = signal_all(stopped.values(), signal.SIGKILL, send, current)
    return list(stopped.values()), refused


def command_text(args):
    """What the agent ran, or the whole argv when no agent's wrapper shell is around it."""
    return agent_command(args) or " ".join(args)


def agent_command(argv):
    """The command an agent ran, from its wrapper shell's argv; None for any other argv.
    A Claude Bash call wraps it as `<setup> && eval '<cmd>' < /dev/null && pwd -P >| <file>`,
    without `< /dev/null` when <cmd> has a heredoc, and with each ' in <cmd> written as
    '"'"'. Codex runs it as `<shell> -lc <cmd>`."""
    text = " ".join(argv)
    start = text.find("eval '")
    if start >= 0:
        end = text.rfind(" && pwd -P >| ")
        quoted = text[start + 6:end if end > start else len(text)]
        return quoted.removesuffix(" < /dev/null").removesuffix("'").replace("'\"'\"'", "'")
    if (len(argv) == 3 and os.path.basename(argv[0]).lstrip("-") in SHELLS
            and argv[1] in ("-lc", "-c")):
        return argv[2]
    return None


def entry(owners, head, members, reason, **more):
    """The log line for killing members of the command `head`, the fields
    agent-memory-guard-notice.py matches on: agent_pid and the full command's hash for
    Claude, tool_call_ids for Codex: every CODEX_TOOL_CALL_ID among the members, since a
    server Codex keeps, such as its code-mode host, runs several calls. `more` adds fields, such as
    rule="queue" and unit=<text>."""
    first = next((p for p in members if p.ident == head), None)
    text = command_text(owners.argv.get(head) or (first or members[0]).argv)
    line = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "at": time.time(), "reason": reason,
            "processes": len(members), "gb": round(footprint(members) / GB, 1),
            "agent_pid": first.ppid if first and first.ppid > 1 else None,
            "command_sha256": hashlib.sha256(text.encode()).hexdigest(), "command": text[:500],
            "tool_call_ids": sorted({p.tool_call for p in members if p.tool_call})}
    line.update(more)
    return line


def record(line):
    """Appends one JSON line to LOG; never raises, since a full disk must not stop a kill."""
    try:
        with open(LOG, "a") as log:
            log.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError as error:
        print(f"{line.get('time', '')} couldn't log a {line.get('event', 'kill')}: {error!r}",
              file=sys.stderr, flush=True)


def notify(title, subtitle, text):
    if sys.platform != "darwin":
        return  # the log and agent-memory-guard-notice.py carry it
    subprocess.Popen(
        ["osascript", "-e", "on run argv", "-e",
         "display notification (item 3 of argv) with title (item 1 of argv) "
         "subtitle (item 2 of argv)", "-e", "end run", title, subtitle, text[:200]],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# The check queue: at most checkQueue.maxChecks busy type checks and lints run across every
# agent's commands, and a new one waits, stopped, until a slot frees and running checks and
# test runs use under checkQueue.maxCores. A unit is the topmost heavy process with
# its descendants, so turbo's eight lint tasks are eight units while oxlint's own tsgolint
# child shares oxlint's slot: a child waiting on a slot its parent holds would deadlock.
HOLD_SECONDS = 15 * 60  # a unit still held this long, with the queue still full, dies
GATE_WINDOW_SECONDS = 2  # the CPU gate's window, and the least time between admissions
# A unit first seen older than this is never held: SIGSTOP mid-run turns a test's timers
# into timeouts, and a unit started before the governor, or before it was re-enabled, is
# never held either. Three seconds covers a scan delayed by a loaded Mac.
NEW_UNIT_SECONDS = 3
# Memory a new check may need: it waits while agent commands use more than the total budget
# less this. The biggest measured on Dec 23, 2026, a large web app's tsc, peaked at 7.9 GB.
CHECK_FOOTPRINT = 8 * GB
QUEUE = os.path.join(STATE, "check-queue.json")
# A checker's binary, or the script an interpreter runs: node_modules/.bin/tsc,
# typescript/bin/tsc, vitest.mjs, eslint.js, a native tsgolint.
HEAVY = re.compile(r"(^|/)(tsc|tsgo|tsgolint|oxlint|eslint|vitest|jest)(\.c?m?js)?$"
                   r"|@typescript/native-preview")
INTERPRETERS = {"node", "bun", "bunx", "deno", "npx"}
# Each checker's own watch flags: Jest's `-w` is --maxWorkers, a one-off run.
WATCH_FLAGS = {"tsc": {"--watch", "-w"}, "tsgo": {"--watch", "-w"}, "vitest": {"--watch", "-w"},
               "jest": {"--watch", "--watchAll"}}
UNIT_IDLE_TICKS = 2  # a running unit missing this many scans in a row has finished
# Test runners count toward the CPU gate, not maxChecks, and are never held: a test's timers
# count wall time, and vitest's first test starts about 200 ms in, before a 0.5 s scan
# can be sure to see it, so a stop of more than 5 s fails a test that would pass ("Test
# timed out in 5000ms", vitest 5.1.0; the research's node probe: a 1 s test read
# "TIMEOUT after 3290ms"). tsc and the linters run no timers, so they stay holdable.
TEST_RUNNERS = {"vitest", "jest"}
# A running unit that used under IDLE_CORES over the last IDLE_SECONDS, with every CPU read
# in them answered and no process found late, stops counting toward maxChecks: a watcher the
# argv tests misread as a check would otherwise hold a slot until it exits, and get queued
# checks killed. An idle dev server measured under 0.05 cores (ABANDONED_CORES above); the
# lightest check measured, a package's tsc, averaged 0.72. One that wakes counts again; it's
# never stopped, so the count can pass maxChecks for a while, and new units wait.
IDLE_SECONDS = 30
IDLE_CORES = 0.1

# top: the topmost heavy process's ident, the unit's id; head: its command's head;
# members: the top and its descendants.
Unit = namedtuple("Unit", "top head members")


def is_heavy(argv):
    """Whether argv runs a heavy check: tsc, tsgo, tsgolint, oxlint, eslint, jest, or
    vitest not watching, by the binary or an interpreter's script, never a later
    argument, so `grep tsc` isn't one. A watcher (`--watch`, `-w`, `vitest watch`,
    `vitest dev`) and tsserver are servers, not checks."""
    return checker(argv) is not None


def checker(argv):
    """The heavy check argv runs, such as "tsc" or "vitest", or None; see is_heavy."""
    if not argv or any("tsserver" in arg for arg in argv[:3]):
        return None
    tool, rest = argv[0], argv[1:]
    if not HEAVY.search(tool):
        if os.path.basename(tool) not in INTERPRETERS:
            return None
        index = next((i for i, arg in enumerate(rest)
                      if not arg.startswith("-") and arg not in {"run", "x", "exec"}), None)
        if index is None or not HEAVY.search(rest[index]):
            return None
        tool, rest = rest[index], rest[index + 1:]
    name = HEAVY.search(tool).group(2) or "tsgo"  # native-preview's binary is tsgo
    flags = WATCH_FLAGS.get(name, set())
    watching = any(_switched_on(arg, flags) for arg in rest)
    vitest_server = name == "vitest" and rest[:1] in (["watch"], ["dev"])
    return None if watching or vitest_server else name


def _switched_on(arg, flags):
    """Whether arg turns one of flags on: `--watch`, or `--watchAll=true` but not `=false`."""
    name, assigned, value = arg.partition("=")
    return name in flags and not (assigned and value.lower() in ("false", "0"))


def ancestors(proc, by_ident):
    """The processes above proc in by_ident ({ident: Proc}), nearest first."""
    seen = set()
    while proc.parent_ident in by_ident and proc.parent_ident not in seen:
        seen.add(proc.parent_ident)
        proc = by_ident[proc.parent_ident]
        yield proc


# Node's options that take the next argument as their value, among those used beside --test.
NODE_VALUE_OPTIONS = {"-r", "--require", "--import", "--loader", "--experimental-loader",
                      "-C", "--conditions", "--env-file"}


def is_node_test(argv):
    """Whether argv is Node running tests: `--test` as Node's own option, before any script,
    so `node build.js --test` isn't. `tsx --test` starts Node this way. A value of an option
    not in NODE_VALUE_OPTIONS reads as the script, so a check under that run can be held."""
    if not argv or os.path.basename(argv[0]) != "node":
        return False
    args = iter(argv[1:])
    for arg in args:
        if arg == "--test":
            return True
        if arg in NODE_VALUE_OPTIONS:
            next(args, None)
        elif arg in {"-", "--"} or not arg.startswith("-"):
            return False
    return False


def in_node_test(top, members):
    """Whether a `node --test` run among members started top."""
    by_ident = {proc.ident: proc for proc in members}
    return any(is_node_test(proc.argv) for proc in ancestors(top, by_ident))


def heavy_units(commands):
    """{top ident: Unit} for every heavy unit in commands ({head: [Proc]})."""
    units = {}
    for head, members in commands.items():
        by_ident = {proc.ident: proc for proc in members}
        hot = {proc.ident for proc in members if is_heavy(proc.argv)}
        if not hot:
            continue
        children = {}
        for proc in members:
            children.setdefault(proc.parent_ident, []).append(proc)

        for top in (by_ident[ident] for ident in hot):
            if any(proc.ident in hot for proc in ancestors(top, by_ident)):
                continue
            tree, stack = [], [top]
            while stack:
                proc = stack.pop()
                tree.append(proc)
                stack.extend(child for child in children.get(proc.ident, []) if child.ident != top.ident)
            units[top.ident] = Unit(top.ident, head, tree)
    return units


_settings = [None, None]  # resolved.json's mtime, and the CheckQueue read at it


def settings():
    """resolved.check_queue(), read again only when resolved.json's mtime changes."""
    import resolved  # here, so a broken config module fails only the check queue
    try:
        mtime = resolved.STATE.expanduser().stat().st_mtime_ns
    except OSError:
        mtime = None
    if _settings[1] is None or _settings[0] != mtime:
        _settings[:] = [mtime, resolved.check_queue()]
    return _settings[1]


class Governor:
    """Every check-queue decision and side effect: units, the cap, the CPU gate, tick
    order, the hold limit, signals, QUEUE, and its log lines. Each tick it drops finished
    units, counts new test runs and the checks they started, resumes held ones oldest first,
    admits new units only when none wait, then kills a unit held HOLD_SECONDS with the queue
    still full. A unit is written to QUEUE before it's stopped, and only a unit first seen
    within NEW_UNIT_SECONDS of its start, after the governor started or was re-enabled, is
    ever held. Memory and CPU rules in tick() still run, and win."""

    def __init__(self, settings=settings, state=QUEUE, send=os.kill, current=identity,
                 record=record, notify=notify, wall=time.time):
        """Resumes what an earlier guard left stopped, where the kernel ident still
        matches, and clears `state`."""
        self.settings, self.state, self.send, self.current = settings, state, send, current
        self.record, self.notify = record, notify
        self.started = wall()  # units that started before this are never held
        self.enabled = True
        self.running = {}  # top -> scans missed in a row
        self.tests = set()  # the tops in running that are test runs
        self.held = {}  # top -> {"members": {ident: Proc}, "since": now, "full": now, "head", "text"},
        # oldest first; "full" is when the 15 minutes before a kill began
        # top -> (last, debt, began, [(now, total ns)], when its reading was last incomplete)
        self.cpu = {}
        self.last_admit = None  # monotonic time a unit was last admitted, at its start or from held
        self.versions = {}  # ident -> exec version of each agent process the last tick saw
        self.error = None
        self._resume_saved()

    def tick(self, owners, commands, agents, now, wall, footprint=0):
        """One pass over commands ({head: [Proc]}) with agents ({pid: ident}), `now` on
        the monotonic clock and `wall` the epoch. `footprint` is what the total memory
        budget counts, in bytes, or 0 where that budget isn't kept. Never raises: on an
        error it resumes every held unit and reports the error once."""
        try:
            self._tick(owners, commands, agents, now, wall, footprint)
            self.error = None
        except Exception as error:  # the memory rules must still run this tick
            self.release(f"the check queue failed: {error!r}")
            if repr(error) != self.error:
                print(f"{time.strftime('%H:%M:%S')} check queue failed: {error!r}",
                      file=sys.stderr, flush=True)
            self.error = repr(error)

    def release(self, why):
        """Resumes every held unit and clears the state file: disabled, stopping, or an
        error."""
        try:
            for top, unit in list(self.held.items()):
                signal_all(unit["members"].values(), signal.SIGCONT, self.send, self.current)
                self.running[top] = 0  # it runs now, so no later tick holds it again
                self._log("release", unit, why=why)
            self.held.clear()
            self._save()
        except Exception as error:  # a release runs on the way out; never fail it
            print(f"{time.strftime('%H:%M:%S')} check queue release failed: {error!r}",
                  file=sys.stderr, flush=True)

    def _tick(self, owners, commands, agents, now, wall, footprint):
        config = self.settings()
        if not config.enabled:
            if self.held:
                self.release("the check queue is off")
            self.enabled = False
            self.running.clear()
            self.tests.clear()
            self.cpu.clear()
            self.versions.clear()
            return
        if not self.enabled:  # re-enabled: what runs now runs on
            self.enabled, self.started = True, wall
        units = heavy_units(commands)
        # 1. Drop finished units.
        for top in list(self.running):
            if top in units:
                self.running[top] = 0
            else:
                self.running[top] += 1
                if self.running[top] >= UNIT_IDLE_TICKS:
                    del self.running[top]
                    self.tests.discard(top)
                    self.cpu.pop(top, None)
        alive = {proc.ident for members in commands.values() for proc in members}
        for top in [top for top in self.held if top not in units]:
            if top in alive:
                continue  # still there, only not read as heavy this scan: keep it held
            # It exited, or a memory rule killed its command: resume any member left.
            signal_all(self.held[top]["members"].values(), signal.SIGCONT, self.send, self.current)
            self._forget(top)
        self._measure(units, now, wall)
        # 2. Keep held units stopped, and let go of one whose agent no longer waits.
        for top, unit in list(self.held.items()):
            if top not in units:
                continue
            members = units[top].members
            if not self._attended(top, commands[unit["head"]], agents):
                self._resume(top, units, now, wall, "its agent's shell is gone")
                continue
            joined = [proc for proc in members if proc.ident not in unit["members"]]
            if joined:
                unit["members"].update((proc.ident, proc) for proc in joined)
                try:
                    self._save()
                except OSError:
                    self._resume(top, units, now, wall, "its new members couldn't be saved")
                    continue
                signal_all(joined, signal.SIGSTOP, self.send, self.current)
        new = [unit for top, unit in units.items() if top not in self.running and top not in self.held]
        tops = {unit.top: next(proc for proc in unit.members if proc.ident == unit.top) for unit in new}

        def fresh(top):
            # A shell that runs setup, then execs its checker (`zsh -c "bun install && tsc"`)
            # keeps its start time, so an exec seen since the last tick also makes it new.
            execed = self.versions.get(top.ident, top.version) != top.version
            return (top.start >= self.started and wall - top.start <= NEW_UNIT_SECONDS) or execed

        # 3. Count new test runs, and the checks they started, first: they're never held, so
        # a check resumed or admitted in this scan must find them running.
        for unit in list(new):
            if checker(tops[unit.top].argv) in TEST_RUNNERS:
                self.tests.add(unit.top)
            elif not in_node_test(tops[unit.top], commands[unit.head]):
                continue
            # Not an admission: runs that keep starting would postpone every held check.
            self._run(unit.top, unit.members, now, wall)
            new.remove(unit)
        # 4. Resume held units, oldest first, while there's room. One held HOLD_SECONDS needs
        # only a free slot: neither memory nor the spacing holds it longer. Time memory alone
        # held them doesn't count toward a kill.
        crowded = footprint > MAX_TOTAL_FOOTPRINT - CHECK_FOOTPRINT
        while self.held and self._slot(config, now):
            top, oldest = next(iter(self.held.items()))
            if now - oldest["since"] < HOLD_SECONDS:
                if crowded:
                    for unit in self.held.values():
                        unit["full"] = now
                if crowded or self._spaced(now):
                    break
            self._resume(top, units, now, wall, "a slot freed")
            self.last_admit = now
        # 5. Admit new units only when none wait; hold the rest.
        for unit in sorted(new, key=lambda unit: tops[unit.top].start):
            top = tops[unit.top]
            holdable = fresh(top) and self._attended(unit.top, commands[unit.head], agents)
            if not holdable:
                self._run(unit.top, unit.members, now, wall)  # already running: never stopped
            elif not self.held and not crowded and self._slot(config, now) and not self._spaced(now):
                self._run(unit.top, unit.members, now, wall)
                self.last_admit = now
            else:
                self._hold(owners, unit, commands[unit.head], now, wall)
        self.versions = {proc.ident: proc.version for members in commands.values() for proc in members}
        # 6. Kill a unit held too long while the queue is still full.
        full = not self._slot(config, now)
        for top, unit in list(self.held.items()):
            if full and now - unit["full"] >= HOLD_SECONDS:
                self._kill(owners, top, unit, len(self.running))

    def _attended(self, top, members, agents):
        """Whether an agent still waits on the unit: its parents, up from its top, still
        reach a live agent. Under a server an agent keeps, such as Codex's code-mode host,
        the host outlives each command's shell, so the command's other members can't tell."""
        by_ident = {proc.ident: proc for proc in members}
        proc, seen = by_ident.get(top), set()
        while proc is not None and proc.ident not in seen:
            if agents.get(proc.ppid) == proc.parent_ident:
                return True
            seen.add(proc.ident)
            parent = by_ident.get(proc.parent_ident)
            proc = parent if parent is not None and parent.pid == proc.ppid else None
        return False

    def _slot(self, config, now):
        """Whether the queue has room for one more unit: busy units under the cap, and
        running ones, idle ones included, under maxCores over the gate's window."""
        return self._busy(now) < config.maxChecks and (
            not self.running or self._cores(now) < config.maxCores)

    def _spaced(self, now):
        """Whether a unit was admitted within the gate's window, so its CPU isn't read yet."""
        return bool(self.running) and (
            self.last_admit is not None and now - self.last_admit < GATE_WINDOW_SECONDS)

    def _measure(self, units, now, wall):
        """Adds each running unit's CPU since the last tick to its marks."""
        for top in self.running:
            if top not in units:
                if top in self.cpu:  # unseen this scan: no reading, so it can't pass for idle
                    self.cpu[top] = self.cpu[top][:4] + (now,)
                continue
            last, debt, began, marks, unread = self.cpu.get(top) or ({}, {}, wall, [], None)
            members = units[top].members
            # A reading is incomplete when a read failed, or when a member that started before
            # tracking began is first seen now: its CPU until now was never counted. A member
            # that started since counts whole, one that left is covered by its debt, and one
            # a scan missed comes back to its old reading (cpu_gained).
            if any(proc.cpu is None or (proc.ident not in last and proc.start <= began)
                   for proc in members):
                unread = now
            gained, last, debt = cpu_gained(members, last, debt, began)
            total = (marks[-1][1] if marks else 0) + gained
            # Keep the newest mark at least the idle window old, so both windows are
            # measured whole.
            old = [i for i, mark in enumerate(marks) if now - mark[0] >= IDLE_SECONDS]
            marks = marks[old[-1] if old else 0:] + [(now, total)]
            self.cpu[top] = (last, debt, began, marks, unread)

    def _busy(self, now):
        """How many running units count toward maxChecks: those neither test runs nor idle."""
        return sum(1 for top in self.running if top not in self.tests and not self._idle(top, now))

    def _idle(self, top, now):
        """Whether the unit, tracked at least IDLE_SECONDS, used under IDLE_CORES since its
        newest mark that old, over IDLE_SECONDS, so a late scan reads high, never low, and
        had no incomplete reading since then: no failed read, missed scan, or member found
        late."""
        if top not in self.cpu:
            return False
        _, _, _, marks, unread = self.cpu[top]
        old = [mark for mark in marks if now - mark[0] >= IDLE_SECONDS]
        if not old or (unread is not None and unread >= old[-1][0]):
            return False
        since, before = old[-1]
        return (marks[-1][1] - before) / 1e9 / IDLE_SECONDS < IDLE_CORES

    def _cores(self, now):
        """Cores the running units used over the last GATE_WINDOW_SECONDS: each unit's CPU
        since its newest mark at least a window old, over the time since that mark. A unit
        tracked for less than the window counts what it used, over the whole window."""
        cores = 0
        for top in self.running:
            marks = self.cpu.get(top, (None, None, None, [], None))[3]
            if len(marks) < 2:
                continue
            old = [mark for mark in marks if now - mark[0] >= GATE_WINDOW_SECONDS]
            since, before = old[-1] if old else marks[0]
            span = now - since if old else GATE_WINDOW_SECONDS
            cores += (marks[-1][1] - before) / 1e9 / span
        return cores

    def _run(self, top, members, now, wall):
        """Counts the unit as running, and takes its first CPU sample now, so the gate
        counts its first tick. A member unread now leaves CPU uncounted, so the unit can't
        read as idle until a whole window after."""
        self.running[top] = 0
        _, last, debt = cpu_gained(members, {}, {}, wall)
        unread = now if any(proc.cpu is None for proc in members) else None
        self.cpu[top] = (last, debt, wall, [(now, 0)], unread)

    def _hold(self, owners, unit, command, now, wall):
        members = {proc.ident: proc for proc in unit.members}
        # The notice matches a Claude kill by the agent's pid, the head's parent.
        head = next((proc for proc in command if proc.ident == unit.head), None)
        held = {"members": members, "since": now, "full": now, "head": unit.head,
                "agent_pid": head.ppid if head is not None and head.ppid > 1 else None,
                "text": " ".join(os.path.basename(arg) for arg in
                                 next(p for p in unit.members if p.ident == unit.top).argv[:4])[:70],
                # Whole: the notice matches it by its hash. Logs show its start.
                "command": command_text(owners.argv.get(unit.head) or members[unit.top].argv)}
        self.held[unit.top] = held
        try:
            self._save()  # saved before it's stopped, so a crash can't strand it
        except OSError as error:
            del self.held[unit.top]
            self._run(unit.top, unit.members, now, wall)
            print(f"{time.strftime('%H:%M:%S')} check queue couldn't save a held unit; it runs: "
                  f"{error!r}", file=sys.stderr, flush=True)
            return
        signal_all(unit.members, signal.SIGSTOP, self.send, self.current)
        self._log("stop", held)

    def _resume(self, top, units, now, wall, why):
        unit = self.held[top]
        members = list(unit["members"].values())
        if top in units:
            members += [proc for proc in units[top].members if proc.ident not in unit["members"]]
        signal_all(members, signal.SIGCONT, self.send, self.current)
        self._forget(top)  # only once it runs, so a failed write can't strand it
        # This scan's readings, not the ones saved when it was held.
        self._run(top, units[top].members if top in units else members, now, wall)
        self._log("cont", unit, why=why, waited=round(now - unit["since"], 1))

    def _kill(self, owners, top, unit, running):
        members = list(unit["members"].values())
        reason = (f"held {HOLD_SECONDS // 60} min while the machine's check queue stayed full "
                  f"({running} {'check' if running == 1 else 'checks'} running)")
        line = entry(owners, unit["head"], members, reason, rule="queue", unit=unit["text"])
        line["command"], line["agent_pid"] = unit["command"][:500], unit["agent_pid"]
        line["command_sha256"] = hashlib.sha256(unit["command"].encode()).hexdigest()
        self.record(line)  # logged before the kill, so the notice finds it
        signal_all(members, signal.SIGKILL, self.send, self.current)
        self._forget(top)
        try:
            self.notify("Killed a queued agent check", reason, unit["command"])
        except OSError:
            pass

    def _log(self, event, unit, **more):
        self.record({"event": event, "time": time.strftime("%Y-%m-%d %H:%M:%S"), "at": time.time(),
                     "unit": unit["text"], "command": unit["command"][:200], "running": len(self.running),
                     "held": len(self.held), **more})

    def _forget(self, top):
        """Drops a held unit once its processes ran or died. A failed write leaves its
        record, which the next guard start resumes harmlessly."""
        del self.held[top]
        try:
            self._save()
        except OSError as error:
            print(f"{time.strftime('%H:%M:%S')} check queue couldn't save: {error!r}",
                  file=sys.stderr, flush=True)

    def _save(self):
        """Writes the held units, oldest first, to the state file in one rename."""
        units = [{"unit": top, "members": [[proc.pid, proc.ident] for proc in unit["members"].values()]}
                 for top, unit in self.held.items()]
        os.makedirs(os.path.dirname(self.state), exist_ok=True)
        tmp = f"{self.state}.{os.getpid()}.tmp"
        with open(tmp, "w") as file:
            json.dump({"held": units}, file)
        os.replace(tmp, self.state)

    def _resume_saved(self):
        """Resumes each member an earlier guard saved and left stopped, then clears the
        file. A pid whose kernel ident changed belongs to another process now."""
        try:
            with open(self.state) as file:
                saved = json.load(file)["held"]
        except (OSError, ValueError, KeyError, TypeError):
            saved = []
        for unit in saved:
            try:
                members = [Proc(pid, 0, 0, ident, 0, 0, 0, [], None) for pid, ident in unit["members"]]
            except (TypeError, ValueError, KeyError):
                continue
            signal_all(members, signal.SIGCONT, self.send, self.current)
        try:
            self._save()
        except OSError:
            pass


def tick(owners, scan=processes, abandoned=None, now=time.monotonic, wall=time.time, governor=None):
    procs = scan()
    commands = owners.attribute(procs)
    agents = {pid: proc.ident for pid, proc in procs.items() if is_agent(proc)}
    used = usage(commands, owners.services) if KILL_RULES else {}
    if governor is not None:
        governor.tick(owners, commands, agents, now(), wall(),  # never raises
                      sum(size for _, size in used.values()))
    if not KILL_RULES:
        return None
    found = runaway(commands, owners.services, used)
    if not found and abandoned is not None:
        found = abandoned.busy(commands, agents, now(), wall())
    if not found:
        return None
    head, reason = found
    # Logged before the kill, so agent-memory-guard-notice.py finds it once the command
    # fails; agent_pid, the full command's hash, and tool_call_ids tell it which run died.
    # kill() calls it once its last scan stopped every member, so a call that joined
    # since this tick's scan is named too.
    logged = []

    def log(members):
        logged.append(entry(owners, head, members or commands[head], reason))
        record(logged[-1])

    _, refused = kill(owners, head, scan, log=log)
    line = logged[-1] if logged else entry(owners, head, commands[head], reason)
    if refused:
        print(f"{line['time']} couldn't kill {refused} of {line['command'][:80]!r}",
              file=sys.stderr, flush=True)
    try:
        notify("Killed a runaway agent command", reason, line["command"])
    except OSError:
        pass  # no notification while the process table is full; the log has it
    return line


def main(scan=processes):
    """Guards until SIGTERM. `scan` is processes, or for a confined run, a scan of only a
    process tree the caller started."""
    owners, abandoned, last_error = Owners(), Abandoned(), None
    governor = Governor()  # resumes what an earlier guard left stopped
    # launchd and systemd stop the guard with SIGTERM; exiting through `finally` resumes held checks.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        while True:
            try:
                tick(owners, scan, abandoned=abandoned, governor=governor)
                last_error = None
            except Exception as error:  # keep guarding; log each distinct failure once
                if repr(error) != last_error:
                    print(f"{time.strftime('%H:%M:%S')} tick failed: {error!r}",
                          file=sys.stderr, flush=True)
                last_error = repr(error)
            time.sleep(INTERVAL_SECONDS)
    finally:
        governor.release("the guard is stopping")


if __name__ == "__main__":
    main()
