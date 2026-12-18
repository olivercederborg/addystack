#!/usr/bin/env python3
"""Edits a coordinator project's project.md (references/project.md says what each
section holds), so the coordinator never patches it by hand. Every edit leaves the rest
of the file byte for byte and replaces the file atomically.

  project.py DIR init --project P --coordinator LINK --checkout PATH --mode M --goal G --proof P
  project.py DIR decide TEXT        add `- <date> · TEXT` under Decisions
  project.py DIR learn TEXT         add `- <date> · TEXT` under Learnings
  project.py DIR worker SLUG [--thread T] [--pr B] [--state S] [--waits W] [--last L] [--issue I]
                                    set a Workers row's columns, adding the row if it's new;
                                    --issue adds the Issue column to a table without it
  project.py DIR brief TEXT SLUG... [--resume SLUG]
                                    beta: record a decision and reset the named workers' proof,
                                    keeping holds except the one explicitly resumed. Prints its ID
  project.py DIR outcome SLUG ID KIND DETAIL
                                    beta: record a result against the worker's brief
  project.py DIR listen KEY VALUE   set `- KEY: VALUE` under Listening
  project.py DIR queue add KIND NAME [--from F] [--batch B]
                                    queue an item that waits on the user (KIND: stuck,
                                    decide, review, or do), then print the queue; items
                                    of one batch B, such as post, share a card
  project.py DIR queue done ID --answer A
                                    take the item off the queue, adding it, who asked, and
                                    the answer A (the pick in words and the user's own)
                                    under Decisions, then print the queue
  project.py DIR queue batch KEY ID...
                                    put open items, such as imported ones, in batch KEY
  project.py DIR queue show         print the strip and need a reply shows, and every item
  project.py DIR queue import [--from ID=F] [--stuck ID]
                                    start the Queue of a project from before it: queue each
                                    item, needs then standing, that the turn block on
                                    standard input names (a reply, or its block alone),
                                    item ID asked by F, or a stuck run
  project.py DIR phase SLUG --result R (--goal G --proof P | --park REASON)
                                    end the running phase: save project.md to
                                    phases/<NN>-SLUG.md, add its line under Phases, reset
                                    the phase's sections, then start the next or park
  project.py DIR start --goal G --proof P
                                    start the next phase on a parked project
  project.py DIR tick [--send]      print what changed since the last tick that T3 doesn't
                                    report; --send messages it to the coordinator's thread
                                    and saves DIR/tick.json, while Heartbeat is `tick`
  project.py DIR schedules [--once] print each scheduled check Listening names that missed,
                                    is paused, can't be read, or recovered, from
                                    list_scheduled_tasks' JSON on standard input; --once prints
                                    only what changed since its last --once and saves
                                    DIR/schedules.json
  project.py DIR priority set WORDS --match TERM [TERM...] [--until WHEN]
                                    write the user's priority, in their words, for every
                                    project on this machine: items and queued units a TERM
                                    names go first, until WHEN (default a day); `priority
                                    clear` ends it, `priority show` prints it
  project.py DIR status --json|--html [--no-live] [--thread ID | --this-thread]
                                    the project's overview (references/status.md) as data or a page
                                    for html_render. Reads live threads, PRs and checks except
                                    with --no-live or the personal beta's recorded --html.
                                    Use --json for live detail in either mode.
                                    With --thread, DIR is the orchestrate folder, and the project
                                    is the one whose Coordinator line links thread ID;
                                    --this-thread takes T3's T3CODE_THREAD_ID, as the
                                    coordinator-status skill does, and lists the projects when none
                                    names that thread. Never writes DIR

TEXT, VALUE, or A `-` reads standard input. A row's Worker cell is SLUG, or SLUG followed by ` (`
and a label. State starts with one of STATES; detail may follow, as in
`done: #12 MERGED`. Exits 2 on a usage error and 1 on a file it can't edit."""
from __future__ import annotations

import argparse
import concurrent.futures
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

import project_md
import project_queue
import turn_block

STATES = ("queued", "overdue", "unknown", "running", "waiting", "stuck", "done", "dropped",
          "replaced by <worker>", "absorbed into <worker>")
STATE = re.compile(r"(queued|overdue|unknown|running|waiting|stuck|done|dropped)\b|(replaced by|absorbed into) \S")
COLUMNS = {"thread": "Thread", "pr": "Branch or PR", "state": "State", "waits": "Waits on", "last": "Last side effect",
           "issue": "Issue"}  # Issue is optional: `worker --issue` adds it to a table without it

SKELETON = """# ◆ {project}

Coordinator: {coordinator} · Checkout: {checkout} · Mode: {mode}

## Goal

{goal}
Proof: {proof}
Follow-ups: none

## Queue

Next id: 1

| # | Kind | Name | From | Since |
|---|---|---|---|---|

## Decisions

## Workers

| Worker | Thread | Branch or PR | State | Waits on | Last side effect |
|---|---|---|---|---|---|

## Learnings

## Listening

- Heartbeat: none
- Startup: none
- Watches: none
"""


class ProjectError(Exception):
    pass


def imported(lines: list[str], text: str, sources: dict[int, str] | None = None,
             stuck: list[int] | tuple[int, ...] = ()) -> list[project_queue.Item]:
    """Starts the Queue of a project from before it, holding each user item the turn block
    in text names: needs, then standing, in id order, which is the order they arose. Text is
    a reply ending in its block, or the block's JSON alone. sources names who asked an item,
    by its id in the block, else `coordinator`, and an id in stuck queues a stuck run, which
    a turn block can't say. Refuses a project that has a Queue, so a second import can't
    queue a call twice."""
    sources = sources or {}
    if project_queue.read(lines) is not None:
        raise ProjectError("the Queue exists: add a call to it with `queue add`")
    block = f"<!-- turn {text.strip()} -->" if text.lstrip().startswith("{") else text
    try:
        items = sorted(turn_block.parse(block).items, key=lambda need: need.id)
    except turn_block.Malformed as error:
        raise ProjectError(f"queue import takes a turn block on standard input, a reply ending in one or its JSON: {error}")
    if unknown := sorted({*sources, *stuck} - {need.id for need in items}):
        raise ProjectError(f"the turn block has no item {', '.join(map(str, unknown))}")
    project_queue.create(lines)
    # A turn block's name may run over lines; a queue row holds one line, so each line break,
    # with the spaces around it, becomes one space, and the rest of the name stays as written.
    return [project_queue.add(lines, "stuck" if need.id in stuck else need.kind,
                              re.sub(r"[ \t]*(?:\r\n|\r|\n)[ \t]*", " ", need.name), sources.get(need.id, "coordinator"))
            for need in items]


def queue(lines: list[str], action: str, *, kind: str | None = None, name: str | None = None,
          batch: str | None = None,
          source: str | None = None, ident: int | None = None, answer: str | None = None,
          block: str | None = None, sources: list[str] | None = None, stuck: list[int] | None = None,
          idents: list[int] | None = None,
          line: "Priority | None" = None) -> str:
    """Runs a `queue` action on lines and returns what it prints: the queue as `show` gives
    it, in the priority line's order, after a line naming the item an add or done touched,
    and then the priority's note. `done` records the item, who asked it, and the answer
    under Decisions, so a resolved call keeps its trail."""
    answered = None  # done's item, which the confirmation line names
    try:
        if action == "add":
            item = project_queue.add(lines, kind, name, source or "coordinator", batch=batch or "")
            head = [f"queued {item.id}: {item.kind} · {item.name}"]
        elif action == "batch":
            head = [f"batched {item.id}: {item.batch} · {item.name}" for item in project_queue.batch(lines, batch, idents)]
        elif action == "done":
            if not (answer or "").strip():
                raise ProjectError("--answer takes the answer: the pick in words and the user's own")
            item = project_queue.done(lines, ident)
            decide(lines, f"{item.source} asked: {item.name} (queue {item.id}, {item.kind}) → {answer.strip()}")
            head, answered = [f"done {item.id}: {item.kind} · {item.name}"], item
        elif action == "import":
            asked = {}
            for pair in sources or []:
                ident_text, sep, asker = pair.partition("=")
                if not (sep and ident_text.strip().isdigit() and asker.strip()):
                    raise ProjectError(f"--from takes ID=WHO, as in 64=\"R153 <thread link>\", not {pair!r}")
                asked[int(ident_text)] = asker.strip()
            head = [f"imported {item.id}: {item.kind} · {item.name}"
                    for item in imported(lines, block or "", asked, stuck or ())]
        else:
            head = []
        note = priority_note(lines, line)
        shown = project_queue.show(project_queue.read(lines, _ahead(line, lines), held_since=_said(line)), answered)
        return "\n".join([*head, shown, *([note] if note else [])])
    except project_queue.QueueError as error:
        raise ProjectError(str(error))


# The priority line: the user says a priority once, in their words, and every coordinator on
# the machine orders its queue and queued units by it. On Nov 27, 2026 they set one by hand,
# a teammate's PRs being "the most important right now", one of 31 priority messages in four
# weeks, and both queues ran oldest first, so it had nothing to bind to.
PRIORITY_FILE = "priority.md"  # in the orchestrate folder, beside every project folder
PRIORITY_LINE = re.compile(r"- (\d{4}-\d\d-\d\d \d\d:\d\d(?::\d\d(?:\.\d{6})?)?) · ([^·]+?) · until (\d{4}-\d\d-\d\d \d\d:\d\d) · "
                           r"match: (.+?) · \"(.*)\"\Z")
PRIORITY_HEAD = """# Priority

The user's priority, in their words, which every coordinator on this machine reads: what
its terms match goes first in each Queue and in each project's start order, ahead of age,
behind only what has waited a day under it.
`project.py <folder> priority set` writes it and `priority clear` removes it.
"""
STAMP = "%Y-%m-%d %H:%M"
SAID = f"{STAMP}:%S.%f"  # to the microsecond, since it names the line a coordinator echoed
LASTS = timedelta(days=1)  # a priority with no `until` holds for a day


@dataclass(frozen=True)
class Priority:
    said: str  # when, as SAID
    heard_in: str  # the project whose coordinator heard it
    until: str  # STAMP
    terms: tuple[str, ...]
    words: str

    def matches(self, text: str) -> bool:
        """Whether a term is in text. A term or text that names PRs, as a range `#20–#22`,
        a URL, `owner/repo#N`, `repo#N`, or `#N`, names each PR as `#N`, and with what it
        names of its repo as `repo#N` and `owner/repo#N`. A term that is only PRs matches
        any of them in its fullest form; an owner rules out only text that names another
        owner, so `alice/api#41` takes `api#41` but not `bob/api#41`. Any other term
        matches as written."""
        named = _prs(text)
        if any(refs and any(_names(named, ref) for ref in refs) for refs in map(_only_prs, self.terms)):
            return True
        text = f"{text} {' '.join(named)}"
        return any(re.search(("(?<!\\w)" if term[0].isalnum() else "") + re.escape(term)
                             + ("(?!\\w)" if term[-1].isalnum() else ""), text, re.I)
                   for term in self.terms if not _only_prs(term))

    def line(self) -> str:
        return f"- {self.said} · {self.heard_in} · until {self.until} · match: {', '.join(self.terms)} · \"{self.words}\""


SPAN_MAX = 1000  # PRs a range may name, so a typo like #1–#99999 stays one range


def _prs(text: str) -> list[str]:
    """Each PR text names, as `#N`, and as `repo#N` and `owner/repo#N` when it names them,
    lowercase."""
    found = []
    for url_repo, url_n, repo, n, local in project_md.PR_REF.findall(project_md.ranges(text, SPAN_MAX)):
        number, named = url_n or n or local, (url_repo or repo).lower()
        found += [f"#{number}", *([f"{named.split('/')[-1]}#{number}"] if named else []),
                  *([f"{named}#{number}"] if "/" in named else [])]
    return found


def _names(named: list[str], ref: str) -> bool:
    """Whether named, as _prs gives it, holds ref; an `owner/repo#N` ref also takes a
    `repo#N` that came with no owner."""
    repo = ref.partition("/")[2]
    return ref in named or bool(repo) and repo in named and not any(n.endswith(f"/{repo}") for n in named)


def _only_prs(term: str) -> list[str]:
    """The PRs a term names when it's nothing else, each in the fullest form it gives
    (`owner/repo#N`, else `repo#N`, else `#N`), else []."""
    if not re.fullmatch(r"(?:\S+#\d+|#\d+\s*[–-]\s*#?\d+|https?://\S+/pull/\d+)", term.strip()):
        return []
    found = _prs(term)
    return ([ref for ref in found if "/" in ref] or [ref for ref in found if not ref.startswith("#")]
            or found)


def priority(root: Path, now: datetime | None = None) -> Priority | None:
    """The priority line in root's PRIORITY_FILE while it holds, else None. Raises
    ProjectError on a file whose line it can't read."""
    path = root / PRIORITY_FILE
    try:
        text = path.read_text()
    except FileNotFoundError:  # none, or another coordinator's `priority clear` just removed it
        return None
    except (OSError, UnicodeDecodeError) as error:  # a directory, a disk fault, a hand edit
        raise ProjectError(f"{path} can't be read ({error}): fix it or remove it by hand") from error
    found = [PRIORITY_LINE.match(line) for line in text.splitlines() if line.startswith("- ")]
    if len(found) != 1 or not found[0]:
        raise ProjectError(f"{path} holds no one priority line it can read: run `priority set` or `priority clear`")
    line = Priority(*found[0].groups()[:3], tuple(term.strip() for term in found[0][4].split(",")), found[0][5])
    try:
        until, _ = datetime.strptime(line.until, STAMP), _said(line)
    except ValueError as error:
        raise ProjectError(f"{path} holds a date that isn't one ({error}): run `priority set` or "
                           "`priority clear`") from error
    return line if until > (now or datetime.now()) else None


def set_priority(root: Path, words: str, terms: list[str], heard_in: str, until: str | None = None,
                 now: datetime | None = None) -> Priority:
    now = now or datetime.now()
    words, terms = _line("words", words), [_line("match", term) for term in terms or []]
    if not terms or any("," in term or "·" in term for term in terms):
        raise ProjectError("priority set takes at least one --match TERM, each without a comma or ·")
    try:
        end = datetime.strptime(until, STAMP if " " in until else "%Y-%m-%d") if until else now + LASTS
    except ValueError:
        raise ProjectError(f"--until takes YYYY-MM-DD or YYYY-MM-DD HH:MM, not {until!r}")
    if end <= now:
        raise ProjectError("--until is already past")
    line = Priority(now.strftime(SAID), heard_in, end.strftime(STAMP), tuple(terms), words)
    _write(root / PRIORITY_FILE, f"{PRIORITY_HEAD}\n{line.line()}\n")
    return line


def _queued(lines: list[str]) -> list[tuple[str, str, str]]:
    """Each queued Workers row as (slug, the cells that say what it is, what it waits on),
    in table order, oldest first: Waits on stays out of the second, so a unit waiting on the
    priority's work isn't it."""
    return [(row.get("Worker", "?").split(" (")[0],
             " ".join(value for key, value in row.items() if key != COLUMNS["waits"]), row.get(COLUMNS["waits"], ""))
            for row in _workers(lines)[0] if row.get(COLUMNS["state"], "").startswith("queued")]


def _said(line: Priority | None) -> datetime | None:
    return datetime.fromisoformat(line.said) if line else None


def _ahead(line: Priority | None, lines: list[str]):
    """The Queue's priority test, or None when no line holds or it names no item here, so
    aging reorders only a queue the priority does."""
    test = (lambda item: line.matches(f"{item.name} {item.source}")) if line else None
    return test if test and any(map(test, project_queue.read(lines) or [])) else None


def priority_note(lines: list[str], line: Priority | None) -> str | None:
    """The line `queue show` adds while a priority holds: what it moves first here, and,
    until Listening's Priority records its time, that the coordinator should echo it once."""
    if line is None:
        return None
    items = project_queue.read(lines, _ahead(line, lines), held_since=_said(line)) or []
    hit = lambda item: line.matches(f"{item.name} {item.source}")
    last = max((at for at, item in enumerate(items) if hit(item)), default=-1)
    # In ranked order up to its last item: an item it doesn't name there has waited a day under it.
    first = [f"{item.id} {item.name}" + ("" if hit(item) else " (waited a day under it)") for item in items[:last + 1]]
    moved = [slug + (f" (waits on {waits})" if waits not in ("", "—", "slot") else "")
             for slug, text, waits in _queued(lines) if line.matches(text)]
    head = f'priority ({line.said[5:16]} in {line.heard_in}, until {line.until[5:]}): "{line.words}"'
    if not first and not moved:
        return f"{head} · names nothing here"
    head += " · first here: " + "; ".join([*([", ".join(first)] if first else []),
                                           *([f"units {' ▸ '.join(moved)}"] if moved else [])])
    if _listened(lines, "Priority") == line.said:
        return head
    return (f"{head}\nNew here: echo it in one line, then run "
            f"`project.py <folder> listen Priority '{line.said}'`, so it shows once")


def _section(lines: list[str], name: str) -> tuple[int, int]:
    """The index of `## name` and the index where its section ends."""
    try:
        start = lines.index(f"## {name}")
    except ValueError:
        raise ProjectError(f"no `## {name}` section")
    return start, _end(lines, start)


def _insert(lines: list[str], name: str, line: str) -> None:
    """Puts `line` after the section's last non-blank line, keeping a blank line before
    the next heading."""
    start, end = _section(lines, name)
    at = next(i for i in range(end - 1, start - 1, -1) if lines[i].strip()) + 1
    added = [line] if at > start + 1 else ["", line]
    if at < len(lines) and lines[at].startswith("## "):
        added.append("")
    lines[at:at] = added


def _bullet(text: str) -> str:
    """text as one list item: every line ending, CRLF and a lone CR too, as an indented
    line, so no line of it reads as a heading or a row of its own."""
    return "- " + text.replace("\r\n", "\n").replace("\r", "\n").strip().replace("\n", "\n  ")


_cells = project_md.cells


def _row(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _dated(text: str) -> str:
    if not text.strip():
        raise ProjectError("empty text")
    return _bullet(f"{date.today().isoformat()} · {text.strip()}")


def decide(lines: list[str], text: str) -> None:
    _insert(lines, "Decisions", _dated(text))


def learn(lines: list[str], text: str) -> None:
    _insert(lines, "Learnings", _dated(text))


def worker(lines: list[str], slug: str, **columns: str | None) -> dict[str, str]:
    """Writes the row for slug, or a new one, and returns it as {column: cell}."""
    state = columns.get("state")
    if state is not None and not STATE.match(state):
        raise ProjectError(f"state {state!r} doesn't start with one of: {', '.join(STATES)}")
    for value in [slug, *(v for v in columns.values() if v is not None)]:
        if "\n" in value or not value.strip():
            raise ProjectError(f"a cell is one non-empty line: {value!r}")
    start, end = _section(lines, "Workers")
    table = [i for i in range(start + 1, end) if lines[i].startswith("|")]
    if len(table) < 2:
        raise ProjectError("no Workers table")
    header = _cells(lines[table[0]])
    names = {**COLUMNS, "outcome": "Outcome"}
    for key in ("issue", "outcome"):
        if columns.get(key) is not None and names[key] not in header:
            for i, ending in zip(table, [f" {names[key]} |", "---|", *["  |"] * (len(table) - 2)]):
                lines[i] = lines[i].rstrip() + ending
            header.append(names[key])
    rows = [i for i in table[2:] if (first := _cells(lines[i])[0]) == slug or first.startswith(f"{slug} (")]
    if len(rows) > 1:
        raise ProjectError(f"{len(rows)} Workers rows match {slug!r}")
    if not rows and state is None:  # most likely a mistyped slug
        raise ProjectError(f"no Workers row matches {slug!r}: a new row needs --state")
    cells = _cells(lines[rows[0]]) if rows else [slug] + ["—"] * (len(header) - 1)
    if len(cells) != len(header):  # a hand edit dropped or split a cell: which one is a guess
        raise ProjectError(f"the {slug!r} row has {len(cells)} cells and the header {len(header)}: fix it by hand")
    if columns.get("waits") is not None and "Outcome" in header and "outcome" not in columns:
        current = dict(zip(header, cells))
        if current["Outcome"].split()[1:2] == ["held"]:
            decision, _, saved = _outcome(current)
            prior = _hold(current.get("Waits on", ""))[0]
            replacement = _hold(columns["waits"].strip().replace("|", r"\|"))[0]
            if prior != replacement:
                # A regular wait edit while off moves the displaced condition to Outcome.
                # It stays with the worker through phase changes until restored or released.
                condition = saved or prior
                if replacement != condition and _beta():
                    raise ProjectError(f"{slug!r} is on hold. Keep the hold or record release with brief --resume")
                columns["outcome"] = f"{decision} held" if replacement == condition else f"{decision} held {condition}"
    for key, value in columns.items():
        if value is not None:
            if names[key] not in header:
                raise ProjectError(f"the Workers table has no {names[key]!r} column")
            cells[header.index(names[key])] = value.strip().replace("|", "\\|")
    if rows:
        lines[rows[0]] = _row(cells)
    else:
        lines.insert(table[-1] + 1, _row(cells))
    return dict(zip(header, cells))


OUTCOMES = ("technical", "held", "delivered", "integrated")


def _beta() -> bool:
    """Read the same personal build that rendered the router, including in a standalone skill copy."""
    state = Path(os.environ.get("ADDYSTACK_STATE", "~/.local/state/addystack")).expanduser()
    try:
        return json.loads((state / "resolved.json").read_text())["coordinator"]["beta"] is True
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return False


def _hold(wait: str) -> tuple[str, str]:
    """The condition and remaining waits. An ordinary edit can replace the whole wait while off."""
    wait = wait.replace(r"\|", "|")
    detail, end, other = wait.removeprefix("Hold «").partition("»")
    if wait.startswith("Hold «") and detail and end and (not other or other.startswith("; ")):
        return detail, other.removeprefix("; ")
    return "", wait


def _outcome(row: dict) -> tuple[str, str, str]:
    cell = row.get("Outcome", "")
    if cell in EMPTY:
        return "", "", ""
    decision, _, rest = cell.partition(" ")
    kind, _, detail = rest.partition(" ")
    if re.fullmatch(r"D[0-9a-f]{12}", decision):
        if rest in ("pending", "held") or (kind in OUTCOMES and detail):
            return decision, kind, detail.replace(r"\|", "|")
    raise ProjectError(f"unreadable Outcome for {row.get('Worker')}: {cell!r}")


def _track(lines: list[str], args: argparse.Namespace) -> str:
    """One decision shared by the affected rows. A result must echo the ID it was sent."""
    if not _beta():
        raise ProjectError("coordinator.beta is off in the personal build")
    rows, odd = _workers(lines)
    if odd:
        raise ProjectError("unreadable Workers rows: fix the table before recording outcomes")
    workers = dict.fromkeys(args.workers)
    if args.command == "brief":
        from uuid import uuid4

        decision = "D" + uuid4().hex[:12]
        if args.resume and args.resume not in workers:
            raise ProjectError("--resume must name an affected worker")
        resumed = f" · resume {args.resume}" if args.resume else ""
        decide(lines, f"{decision} ({', '.join(workers)}){resumed} · {_line('text', args.text)}")
    else:
        decision = args.decision
    for slug in workers:
        matches = [row for row in rows if row.get("Worker", "").split(" (")[0] == slug]
        if len(matches) != 1:
            raise ProjectError(f"expected one Workers row for {slug!r}")
        previous, kind, detail = _outcome(matches[0])
        waits = None
        if args.command == "brief":
            if args.resume == slug and kind != "held":
                raise ProjectError(f"{slug!r} has no recorded hold")
            if kind == "held" and args.resume != slug:
                worker(lines, slug, outcome=f"{decision} held {detail}".rstrip())
                continue
            if kind == "held" and not detail:
                detail, remaining = _hold(matches[0].get("Waits on", ""))
                waits = remaining or "—"
            result = "pending"
        else:
            if not previous or previous != decision:
                raise ProjectError(f"missing or stale brief for {slug!r}")
            if kind == "held":
                raise ProjectError(f"{slug!r} is on hold. Record the release with brief --resume")
            text = _line("detail", args.detail)
            if args.kind == "held":
                if "»" in text:
                    raise ProjectError("hold text cannot contain »")
                current = matches[0].get("Waits on", "").replace(r"\|", "|")
                waits = f"Hold «{text}»" + (f"; {current}" if current not in EMPTY and current != text else "")
                result = "held"
            else:
                result = f"{args.kind} {text}"
        if kind in OUTCOMES:
            decide(lines, f"{slug} · superseded {previous} {kind} {detail or '· wait changed'}")
        row = worker(lines, slug, outcome=f"{decision} {result}", waits=waits)
        if waits is not None:
            open_work(lines, slug, row)
    return decision


# A wait on a review or approval, matched broadly, since the PR's requested reviewers already say
# whether one was asked for. Not one: a word joined into a name (review-list, bot-review-label.yml),
# a self-check, an okay to mark it ready, a push that would dismiss an approval, the user's own
# call, or an approved reply. Checked against 139 real waits: it finds every review wait the
# earlier wording found, and on a draft with no reviewer requested it also refuses 17 that aren't
# one: the user's calls written with their name ("Johan: approve plan") and passing mentions,
# such as "reviewers join channel later", which the user's okay or `the user: …` rewrites.
REVIEW_WAIT = re.compile(r"(?<![\w.-])(?:re-?)?(?:review(?:ers?|s|ed|ing)?|approv(?:al|als|e|ed|es|ing)?)(?![\w.-])",
                         re.I)
SELF_CHECKS = re.compile(r"(?:review[- ]loop|codex(?:'s)? review|verify[- ]work)(?:'s)?(?: review(?:er)?s?| \w+)?"
                         r"|\b(?:okay|ok|go|approv\w*) to (?:mark|make) (?:it|\S+) ready\b|\bdismiss\w*[^;]*?approvals?\b"
                         r"|\bthe user\b[^;]*|\buser call\b[^;]*|\bapproved (?!by\b)\w+", re.I)


def open_work(lines: list[str], slug: str, row: dict[str, str]) -> None:
    """Refuses a `worker` write whose row hides an open PR: `done` while the row's PR is open,
    since the tick reads a PR only on an open row and a phase end drops done rows, and a
    Waits on naming a review of a draft no reviewer is requested on, which nobody is asked
    to give. A wait written `<PR> ← <blocker>` holds for its PR, free text for each of the
    row's PRs. A PR gh can't read passes, and so does one `gh`'s user didn't open, such as a
    teammate's a review row lists. On Dec 1, 2026 a coordinator wrote `--state done --waits
    "<the maintainer>'s review of draft #183"`, and the draft sat 2.5 hours with no reviewer
    asked, until the user asked why it was still a draft."""
    origin, refs = _origin(_checkout(lines)), set()
    _pr_refs(row.get(COLUMNS["pr"], ""), origin, refs)
    reviewed = set()
    for entry in _unlabel(row.get(COLUMNS["waits"], "")).split(";"):
        named = {wait.pull for wait in _waits(entry, origin)}  # an entry that names no PR is free text
        text = entry.partition("←")[2] if named else entry
        if REVIEW_WAIT.search(PR_REF.sub("", SELF_CHECKS.sub("", text))):  # a PR names no review
            reviewed |= named or refs
    done, me = row.get(COLUMNS["state"], "").startswith("done"), None
    for ref in sorted(ref for ref in (refs if done else set()) | reviewed if not ref.startswith("?")):
        pull = view_pr(ref)
        me = gh_user() if pull and me is None else me  # read once, as the tick does
        if pull and pull.author.lower() != (me or "").lower():  # a review row's teammate PR isn't the coordinator's
            continue
        if done and ref in refs and pull and pull.state == "OPEN":
            raise ProjectError(f"{ref} is still open, so {slug!r} isn't done: the tick reads a PR only on an open "
                               "row, and a phase end drops done rows. Set --state waiting, with --waits naming who "
                               "acts next, such as the user's merge go, the merge line, or a requested reviewer")
        if ref in reviewed and pull and pull.state == "OPEN" and pull.draft and not pull.reviewers:
            raise ProjectError(f"{ref} is a draft with no reviewer requested, so nobody is asked for that review: "
                               "request the reviewer (`gh pr edit --add-reviewer`), or mark it ready when the user's "
                               "trust allows, then write the wait; or write what comes first, such as review-loop or "
                               "the user's okay")


def listen(lines: list[str], key: str, value: str) -> None:
    start, end = _section(lines, "Listening")
    if not key.strip() or ":" in key or not value.strip() or "\n" in value.strip():
        raise ProjectError("listen takes a KEY without a colon and a one-line VALUE")
    line = _bullet(f"{key}: {value.strip()}")
    found = [i for i in range(start + 1, end) if lines[i].startswith(f"- {key}:")]
    if found:
        lines[found[0]] = line
    else:
        _insert(lines, "Listening", line)


FINAL = re.compile(r"(done|dropped)\b|(replaced by|absorbed into) \S")  # the end states in STATE
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
PARKED = "Parked "  # a parked Goal's first line: `Parked <date>: <reason>`


def phase(lines: list[str], archive: str, result: str, *,
          goal: str | None = None, proof: str | None = None, park: str | None = None) -> None:
    """Ends the running phase whose snapshot is at `archive` (`phases/<NN>-<slug>.md`): adds
    `- <date> · <NN-slug>: RESULT · ARCHIVE` under Phases, creating it after Goal; empties
    Decisions and Learnings; removes each Result section; drops Workers rows in a FINAL
    state; then writes Goal as GOAL and `Proof: PROOF`, or as `Parked <date>: PARK`, keeping
    its Follow-ups. Refuses a parked project, and needs goal and proof, or park alone."""
    if _parked(lines):
        raise ProjectError("the project is parked: start its next phase with start")
    if (goal is None or proof is None) == (park is None):
        raise ProjectError("a phase ends with a goal and a proof, or with park alone")
    today = date.today().isoformat()
    body = [f"{PARKED}{today}: {_line('park', park)}"] if park is not None else _next(goal, proof)
    line = f"- {today} · {Path(archive).stem}: {_line('result', result)} · {archive}"
    while (heading := next((i for i, text in enumerate(lines)
                            if text == "## Result" or text.startswith("## Result (")), None)) is not None:
        del lines[heading:_end(lines, heading)]
    for name in ("Decisions", "Learnings"):
        if f"## {name}" in lines:
            start_at, end = _section(lines, name)
            lines[start_at + 1:end] = [""]
    _drop_final(lines)
    _goal(lines, body)
    if "## Phases" in lines:
        _insert(lines, "Phases", line)
    else:
        at = _section(lines, "Goal")[1]
        lines[at:at] = ["## Phases", "", line, ""]


def start(lines: list[str], goal: str, proof: str) -> None:
    """Starts the next phase on a parked project: Goal becomes GOAL and `Proof: PROOF`,
    keeping its Follow-ups. Refuses a project whose phase is running."""
    if not _parked(lines):
        raise ProjectError("the project's phase is running: end it with phase")
    _goal(lines, _next(goal, proof))


def _end(lines: list[str], start: int) -> int:
    return next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))


def _line(name: str, value: str) -> str:
    if not value.strip() or "\n" in value.strip() or "\r" in value:
        raise ProjectError(f"--{name} takes one non-empty line")
    return value.strip()


def _next(goal: str, proof: str) -> list[str]:
    return [_line("goal", goal), f"Proof: {_line('proof', proof)}"]


def _parked(lines: list[str]) -> bool:
    """Goal opens with `phase`'s parked line, `Parked <date>: `, and has no `Proof:` above its
    Follow-ups, so a running goal that happens to start with the word stays running."""
    start_at, end = _section(lines, "Goal")
    body = lines[start_at + 1:end]
    body = body[:next((i for i, text in enumerate(body) if text.startswith("Follow-ups:")), len(body))]
    first = next((text for text in body if text.strip()), "")
    return (re.match(rf"{PARKED}\d{{4}}-\d\d-\d\d: ", first) is not None
            and not any(text.startswith("Proof:") for text in body))


def _goal(lines: list[str], body: list[str]) -> None:
    """Replaces Goal's body with `body` and its Follow-ups: the `Follow-ups:` line and the
    lines after it up to Goal's next `###` subheading or its end, or `Follow-ups: none`."""
    start_at, end = _section(lines, "Goal")
    at = next((i for i in range(start_at + 1, end) if lines[i].startswith("Follow-ups:")), None)
    follow_ups = ["Follow-ups: none"]
    if at is not None:
        stop = next((i for i in range(at + 1, end) if lines[i].startswith("### ")), end)
        while not lines[stop - 1].strip():
            stop -= 1
        follow_ups = lines[at:stop]
    lines[start_at + 1:end] = ["", *body, *follow_ups, ""]


def _drop_final(lines: list[str]) -> list[str]:
    """Drops Workers rows whose State is FINAL. A row whose cells don't match the header
    stays, since its State is a guess, and its Worker cell is returned."""
    if "## Workers" not in lines:
        return []
    start_at, end = _section(lines, "Workers")
    table = [i for i in range(start_at + 1, end) if lines[i].startswith("|")]
    header = _cells(lines[table[0]]) if table else []
    if len(table) < 2 or COLUMNS["state"] not in header:
        return []
    state = header.index(COLUMNS["state"])
    unread = []
    for i in reversed(table[2:]):
        cells = _cells(lines[i])
        if len(cells) != len(header):
            unread.insert(0, cells[0] if cells else lines[i])
        elif FINAL.match(cells[state]):
            del lines[i]
    return unread


def _archive(folder: Path, snapshot: bytes, slug: str) -> str:
    """Writes `snapshot` to `phases/<NN>-<slug>.md` under `folder`, NN one past the highest
    there, from 01, never overwriting. A file there that already holds these bytes, left
    by a run whose project.md write failed, is reused. Returns the path from `folder`."""
    phases = folder / "phases"
    phases.mkdir(exist_ok=True)
    numbered = [(m, p) for p in phases.iterdir() if (m := re.match(r"(\d+)-(.+)\.md\Z", p.name))]
    for match, path in numbered:
        if match.group(2) == slug and path.read_bytes() == snapshot:
            os.chmod(path, path.stat().st_mode & (folder / "project.md").stat().st_mode)
            return f"phases/{path.name}"
    name = f"{max((int(m.group(1)) for m, _ in numbered), default=0) + 1:02d}-{slug}.md"
    handle, tmp = tempfile.mkstemp(dir=phases, prefix=".phase.")
    try:
        with os.fdopen(handle, "wb") as f:
            f.write(snapshot)
        os.chmod(tmp, (folder / "project.md").stat().st_mode)  # no wider than its source
        os.link(tmp, phases / name)  # fails if the name exists, where os.replace would overwrite it
    finally:
        os.unlink(tmp)
    return f"phases/{name}"


# The tick: the machine's timer runs `tick --send` every 10 minutes (references/tick.md), so
# the coordinator's model wakes only for news T3 doesn't deliver. A heartbeat that woke it
# hourly took no action on 91% of its turns.
ACTIVE = {"preparing", "queued", "starting", "running", "waiting"}  # T3's run statuses still under way
PR_ROW = re.compile(r"(running|overdue|unknown|waiting|stuck)\b")  # a row whose PR is still open work
LINK, PR_REF, THREAD_ROW = project_md.LINK, project_md.PR_REF, project_md.THREAD_ROW
REMOTE = re.compile(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$")
# Seconds with no new thread item before a worker counts as stalled, by its thread's status. A
# waiting worker's background work wakes it when it ends: of 938 such waits on both machines
# (2026-11-03 to 12-03), 9 ran 30 min or more, and three stalls ran 40 to 60.
STALL = {"running": 3600, "waiting": 1800}
REPEAT = 3600  # a finding still true this long after it was sent is sent again
TIMER_STAMP = ".tick"  # touched in the orchestrate folder by scripts/tick.sh on each run
# T3's refusal once a move landed, as `t3 thread send` words it: "Unable to send to thread <id>:
# This thread moved to <machine>. Continue it there." A proposed, declined, or failed move
# leaves sends working, and `t3 thread show` names no move.
MOVED = re.compile(r"This thread moved to (.+?)\. Continue it there\.")
IDLE_DRAFT = 1800  # seconds a draft may sit at one head before it needs a named wait
TIME = r"(?:\d{4}-\d\d-\d\d(?:[ T]\d{1,2}:\d\d(?::\d\d)?)?|\d{1,2}:\d\d(?::\d\d)?)Z?(?:\s*UTC)?"
TIME_NOTE = re.compile(rf"(?:[·—–,]\s*)?(?:\(\s*since\b[^()]*\)|\(\s*{TIME}\s*\)|(?:since\s+)?{TIME})", re.I)  # when a wait started
PR_PAGE = re.compile(r"(github\.com/[\w.-]+/[\w.-]+/pull/\d+)[/?#][^\s;]*")  # a PR URL's subpage, such as /files


def _run(args: list[str], cwd: Path | None = None, stdin: str | None = None) -> tuple[int, str]:
    try:
        done = subprocess.run(args, cwd=cwd, input=stdin, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as error:
        return 127, str(error)
    return done.returncode, done.stdout if done.returncode == 0 else done.stderr


def _warn(text: str) -> None:
    """A line for the timer's log, which has no times of its own, stamped in UTC."""
    print(f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ} {text}", file=sys.stderr)


def show_thread(thread: str) -> dict | None:
    """The thread's state from `t3 thread show`, or None when it can't be read, with the
    CLI's reason in the log."""
    code, out = _run(["t3", "thread", "show", thread, "--json", "--messages", "0"])
    try:
        return json.loads(out)["thread"] if code == 0 else None
    except (ValueError, KeyError, TypeError):
        return None
    finally:
        if code:
            _warn(f"tick: `t3 thread show {thread}` exited {code}: {(out.strip().splitlines() or [''])[-1][:200]}")


def this_environment() -> str:
    """This machine's T3 environment id, or "" when unknown."""
    path = Path(os.environ.get("T3CODE_HOME", "~/.t3")).expanduser() / "userdata" / "environment-id"
    try:
        return path.read_text().strip()
    except OSError:
        return ""


class Pull(NamedTuple):
    state: str  # "OPEN", "MERGED", or "CLOSED"
    draft: bool
    head: str  # the head commit's SHA
    author: str  # the login that opened it
    reviewers: tuple[str, ...] = ()  # the logins and teams asked to review it


def view_pr(ref: str) -> Pull | None:
    """The state, draft flag, head, author, and requested reviewers of `owner/repo#N`; None
    when unread."""
    repo, number = ref.split("#")
    code, out = _run(["gh", "pr", "view", number, "-R", repo, "--json",
                      "state,isDraft,headRefOid,author,reviewRequests"])
    if code:
        _warn(f"tick: `gh pr view {number} -R {repo}` exited {code}: {(out.strip().splitlines() or [''])[-1][:200]}")
    try:
        pr = json.loads(out) if code == 0 else None
        return Pull(pr["state"], pr["isDraft"], pr["headRefOid"], pr["author"]["login"],
                    tuple(who.get("login") or who.get("name") or "" for who in pr["reviewRequests"])) if pr else None
    except (ValueError, KeyError, TypeError):
        return None


def gh_user() -> str:
    """The login gh runs as, or "" when unread."""
    code, out = _run(["gh", "api", "user", "-q", ".login"])
    if code:
        _warn(f"tick: `gh api user` exited {code}: {(out.strip().splitlines() or [''])[-1][:200]}")
    return out.strip() if code == 0 else ""


def _pr(ref: str) -> dict | None:
    """{title, state, isDraft} of `owner/repo#N` for status; None when unread. view_pr
    reads the head too, which status doesn't show."""
    repo, number = ref.split("#")
    code, out = _run(["gh", "pr", "view", number, "-R", repo, "--json", "title,state,isDraft"])
    if code:
        _warn(f"status: `gh pr view {number} -R {repo}` exited {code}: {(out.strip().splitlines() or [''])[-1][:200]}")
    try:
        pr = json.loads(out) if code == 0 else None
        return {key: pr[key] for key in ("title", "state", "isDraft")} if pr else None
    except (ValueError, KeyError, TypeError):
        return None


def _checks(ref: str) -> dict[str, int] | None:
    """The count of `owner/repo#N`'s checks per gh bucket (pass, fail, pending, skipping,
    cancel), {} when it has none, None when unread. With --json, gh exits 0 while checks
    are pending, and 1 with `no checks reported` when there are none."""
    repo, number = ref.split("#")
    code, out = _run(["gh", "pr", "checks", number, "-R", repo, "--json", "bucket"])
    if code and "no checks reported" in out:
        return {}
    try:
        counts: dict[str, int] = {}
        for check in json.loads(out) if code == 0 else None:
            counts[check["bucket"]] = counts.get(check["bucket"], 0) + 1
        return counts
    except (ValueError, KeyError, TypeError):
        _warn(f"status: `gh pr checks {number} -R {repo}` exited {code}: {(out.strip().splitlines() or [''])[-1][:200]}")
        return None


def _header(lines: list[str], field: str) -> str:
    """A `Field: value` from the line under the title, up to the next ` · `."""
    line = next((text for text in lines if text.startswith("Coordinator:")), "")
    match = re.search(rf"(?:^| · ){field}: (.*?)(?= · |$)", line)
    return match.group(1).strip() if match else ""


def _workers(lines: list[str]) -> tuple[list[dict[str, str]], list[str]]:
    """The Workers rows as {column: cell}, and the rows whose cells don't match the header."""
    return project_md.workers(lines, *_section(lines, "Workers"))


def _listened(lines: list[str], key: str) -> str:
    start, end = _section(lines, "Listening")
    return next((lines[i][len(f"- {key}:"):].strip() for i in range(start + 1, end)
                 if lines[i].startswith(f"- {key}:")), "")


PR_LINK = re.compile(r"\]\(<?(https?://github\.com/[\w.-]+/[\w.-]+/pull/\d+)>?[^)]*\)")  # a Markdown link to a PR, from its `](`


CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)")  # a Markdown code span: a backtick run, closed by one as long


def _unlabel(text: str) -> str:
    """text with each Markdown link to a PR replaced by its URL. The label runs back from
    the link's `](` to its matching `[`, as CommonMark reads it: brackets nest, a
    backslash escapes one, and one inside a code span doesn't count."""
    code = {i for span in CODE_SPAN.finditer(text) for i in range(*span.span())}
    out, at = [], 0
    for match in PR_LINK.finditer(text):
        depth, start = 0, None
        for i in range(match.start(), at - 1, -1):
            escaped = (len(text[:i]) - len(text[:i].rstrip("\\"))) % 2
            if text[i] in "[]" and not escaped and i not in code:
                depth += 1 if text[i] == "]" else -1
                if depth == 0:
                    start = i
                    break
        if start is not None:
            out += [text[at:start], match.group(1)]
            at = match.end()
    return "".join(out) + text[at:]


def _pr_refs(text: str, origin: str, refs: set[str], bare: bool = True) -> None:
    """Adds each PR the text names to refs as `owner/repo#N`: `#N` and `repo#N` resolve
    against the checkout's origin, `owner/repo`, and a range `#20–#22` names each PR in
    it. Without an origin, `#N` becomes `?#N` and `repo#N` `?/repo#N`, which tick reports;
    with bare False, `#N` becomes `?#N` either way. A `none` Watches value names none."""
    if text.startswith("none"):
        return
    text = project_md.ranges(_unlabel(text))  # a link's label `[#7, …]` names its URL's PR, not #7 here
    owner = origin.split("/")[0] if origin else "?"
    for url_repo, url_n, repo, n, local in PR_REF.findall(text):
        repo = url_repo or (repo if not repo or "/" in repo else f"{owner}/{repo}") or (origin if bare else "") or "?"
        refs.add(f"{repo}#{url_n or n or local}")


def _checkout(lines: list[str]) -> Path | None:
    """The Checkout field's directory: the path as written, or, when that isn't a
    directory, without a trailing note such as ` (on `main`)`. None when it's empty."""
    value = _header(lines, "Checkout")
    if not value:
        return None
    path = Path(value).expanduser()
    return path if path.is_dir() else Path(re.sub(r" \([^()]*\)$", "", value)).expanduser()


class Wait(NamedTuple):
    pull: str  # the PR that waits, "owner/repo#N"
    blocker_pull: str | None  # "owner/repo#N" when the blocker is one PR written alone


def _waits(cell: str, origin: str) -> list[Wait]:
    """The Waits on entries, split at `;`, that name their PR as `<PR> ← <blocker>`, such as
    `#21 ← acme/tools#138` or `#20 ← sandbox tests`, each PR read as _pr_refs reads it. A
    side that holds more than PRs, such as `web #20`, names no PR; any other entry, such as a
    call, a slot, or a worker, is free text and isn't returned. A PR the origin can't
    resolve keeps the `?` form _pr_refs gives it."""
    def alone(text: str) -> set[str] | None:  # its PRs, when it holds nothing else
        refs: set[str] = set()
        _pr_refs(text, origin, refs)
        rest = PR_REF.sub("", project_md.ranges(text)).replace("https://", "").replace("http://", "")
        return refs if refs and not rest.strip(" ·,") else None

    found = []
    for entry in PR_PAGE.sub(r"\1", _unlabel(cell)).split(";"):  # a link's label may hold a `;` or a `←`
        # An autolink or a code span names the PR inside it, on either side.
        pull, arrow, blocker = (re.sub(r"[<>`]", "", part).strip() for part in entry.partition("←"))
        blocker = TIME_NOTE.sub("", blocker).strip(" ·—–-")
        if arrow and blocker.lower() not in ("", "none"):
            named = alone(blocker)
            found += [Wait(ref, next(iter(named)) if named and len(named) == 1 else None)
                      for ref in sorted(alone(pull) or ())]
    return found


def _origin(checkout: Path | None) -> str:
    """`owner/repo` of the checkout's GitHub origin, or ""."""
    code, out = _run(["git", "-C", str(checkout), "remote", "get-url", "origin"]) if checkout else (1, "")
    match = REMOTE.search(out) if code == 0 else None
    return match.group(1).removesuffix(".git") if match else ""


def _when(stamp: str | None) -> float | None:
    """Seconds since the epoch for T3's ISO time, or None."""
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp() if stamp else None
    except ValueError:
        return None


def _task(tasks: list[dict]) -> str:
    """The first pending background task that holds its thread `waiting`, as T3 decides: an
    awaited one, a subagent, or a background task. Named by its description's first line, or
    its kind."""
    task = next((task for task in tasks if task.get("awaited") or task.get("kind") in ("subagent", "background_task")),
                tasks[0])
    return ((task.get("description") or "").strip().splitlines() or [task.get("kind", "?")])[0][:80]


def tick(lines: list[str], state: dict, now: float, show=show_thread, view=view_pr,
         hold: bool = True, user=gh_user) -> tuple[list[tuple[str, str]], dict] | None:
    """What changed since the last tick that T3 doesn't tell the coordinator, as (key, line)
    pairs due to send, and the state to save once they're sent; None when the coordinator's
    thread can't be read or is archived. While it runs, threads are still read, so a stop or
    a stall is timed from when it happened, but nothing is due and PRs wait, so its own turn
    settles first; hold=False, for a dry run, checks as if it were idle. A read that fails
    is named on stderr, which the timer logs. A row's thread is news when
    it stopped, or has a question, through two ticks while its row says running, since a
    completion T3 delivers gets its row fixed by then; when it runs or waits with no new item for
    its status's STALL since its `updatedAt`; or when it's on another machine, which
    `t3 thread show` can't read. Each of
    these repeats every REPEAT until its row changes. A PR on an open row or under Watches
    is news once when it merges, closes, reopens, or turns ready or draft against what the
    tick last saw, and a merged or closed PR still under Watches repeats like a row: T3's watch sends
    checks, comments, reviews, and conflicts, not those. So does an open draft the gh user
    opened, on an open row, at one head for IDLE_DRAFT that no `<PR> ← <blocker>` entry on
    any row names, nor a one-PR row's free-text Waits on, and an open PR whose named blocker
    PR merged or closed, judged on fresh reads only; and, each tick until it's watched, an open
    PR a worker's thread lists, in a repo project.md names, neither under Watches nor on a row."""
    coordinator = LINK.search(_header(lines, "Coordinator"))
    lead = coordinator and show(coordinator.group(2))
    if not lead or lead.get("archived"):
        _warn(f"tick: can't read the coordinator's thread, or it's archived: {_header(lines, 'Coordinator')}")
        return None
    # `waiting` is a finished turn whose background work, such as its workers, holds the thread.
    busy = hold and lead.get("status") in ACTIVE - {"waiting"}
    origin = _origin(_checkout(lines))
    seen, threads, prs, found = state.get("threads", {}), {}, {}, []
    watched: set[str] = set()
    _pr_refs(_listened(lines, "Watches"), origin, watched)
    refs, unwaited, waits, named = set(watched), set(), [], set()
    listed: dict[str, str] = {}  # each PR a worker's thread lists, as owner/repo#N, and the worker
    on_rows: list[str] = []  # each row's PR cell, read for the unwatched-PR finding
    rows, odd = _workers(lines)
    for line in odd:
        if any(re.match(r"(running|overdue|unknown|waiting)\b", cell) for cell in _cells(line)):  # a cell that opens with a state
            first = (_cells(line) or ["?"])[0]
            found.append((f"odd:{first}", f"{first}: its row's cells don't match the Workers header, so the tick "
                                          "can't read it"))
    for row in rows:
        slug, row_state = row.get("Worker", "?"), row.get(COLUMNS["state"], "")
        on_rows.append(row.get(COLUMNS["pr"], ""))
        if PR_ROW.match(row_state):
            mine: set[str] = set()
            _pr_refs(row.get(COLUMNS["pr"], ""), origin, mine)
            row_waits = _waits(row.get(COLUMNS["waits"], ""), origin)
            unresolved = {ref for wait in row_waits for ref in wait if ref and ref.startswith("?")}  # flagged as the row's are
            refs, waits, unwaited = refs | mine | unresolved, waits + row_waits, unwaited | mine
            named |= {wait.pull.lower() for wait in row_waits}  # GitHub reads owner/repo in any case
            if len(mine) == 1 and row.get(COLUMNS["waits"], "").strip(" —–-").lower() not in ("", "none"):
                named |= {ref.lower() for ref in mine}  # a one-PR row's free-text wait is that PR's
        link = LINK.search(row.get(COLUMNS["thread"], ""))
        if PR_ROW.match(row_state) and not THREAD_ROW.match(row_state) and link and link.group(1) == coordinator.group(1):
            listed |= dict.fromkeys(_linked(show(link.group(2))), slug)  # a waiting or stuck row's thread, for its PRs
        if not THREAD_ROW.match(row_state):
            continue
        if not link:
            found.append((f"unlinked:{slug}", f"{slug}: its row says {row_state} but has no thread link to check"))
            continue
        place, thread = link.groups()
        if place != coordinator.group(1):
            found.append((f"remote:{thread}", f"{slug}: its thread is on another machine, so read its status with "
                                              f"`t3_thread_read` and environmentId {place}"))
            continue
        now_seen = show(thread)
        if now_seen is None:
            _warn(f"tick: can't read thread {thread}")
            if thread in seen:
                threads[thread] = seen[thread]  # keep its last look, so a stall stays timed
            found.append((f"unread:{thread}", f"{slug}: `t3 thread show` can't read its thread"))
            continue
        listed |= dict.fromkeys(_linked(now_seen), slug)
        before = seen.get(thread, {})
        status, runs, items = now_seen.get("status"), now_seen.get("runCount"), now_seen.get("itemCount")
        asked = now_seen.get("pendingRequestCount") or 0
        tasks = now_seen.get("pendingBackgroundTasks") or []
        # The item count dates activity; updatedAt, which metadata such as a title also moves,
        # dates only a new count or the first look.
        since = before["since"] if before.get("items") == items and "since" in before else (
            _when(now_seen.get("updatedAt")) or now)
        threads[thread] = {"status": status, "runs": runs, "items": items, "asked": asked, "since": since, "at": now}
        held = before.get("status") == status and before.get("runs") == runs  # the same for a whole tick
        if status not in ACTIVE and held:
            found.append((f"ended:{thread}:{runs}", f"{slug}: its thread stopped ({status}) while its row says {row_state}"))
        elif asked and held and before.get("asked") == asked:
            found.append((f"asked:{thread}:{asked}", f"{slug}: its thread waits on {asked} question(s) its row doesn't show"))
        elif status in STALL and now - since >= STALL[status]:
            found.append((f"stalled:{thread}:{items}", f"{slug}: no new thread item in {int((now - since) // 60)} min"
                          + (f" while it waits on `{_task(tasks)}`: if that can't end, send it what to stop and "
                             "its next step" if status == "waiting" and tasks else "")))
    unwaited = {ref for ref in unwaited if ref.lower() not in named}  # a wait on any row names its PR
    for ref in sorted(ref for ref in refs if ref.startswith("?")):
        refs.discard(ref)
        found.append((f"owner:{ref}", f"{ref.lstrip('?/')}: the tick can't tell its repo from the checkout's origin, so "
                                      "write it as owner/repo#N"))
    if busy:
        return [], {**state, "threads": threads}
    events, read_at, drafts, clocks, fresh, unread = [], dict(state.get("prsAt", {})), {}, state.get("drafts", {}), {}, set()
    me = None
    for ref in sorted(refs):
        known = state.get("prs", {}).get(ref)
        pull = view(ref)
        prs[ref] = [pull.state, pull.draft] if pull else known  # tick.json keeps [state, draft], so a push isn't news
        if pull:
            read_at[ref] = now
        fresh[ref] = pull.state if pull else None
        if not pull:
            _warn(f"tick: can't read PR {ref}")
            unread |= {key for key in state.get("sent", {}) if key.startswith(f"idle:{ref}:")}
            if ref in clocks:
                drafts[ref] = clocks[ref]  # keep its clock, but judge nothing on a stale look
        elif pull.state == "OPEN" and pull.draft:
            clock = clocks.get(ref)
            drafts[ref] = clock if clock and clock["head"] == pull.head else {"head": pull.head, "since": now}
            idle = now - drafts[ref]["since"]
            if ref in unwaited and idle >= IDLE_DRAFT:
                me = user() if me is None else me  # read once a run, and only when a draft is due
                if pull.author.lower() == me.lower():  # a review row's draft isn't the coordinator's to ready
                    found.append((f"idle:{ref}:{pull.head}", f"{ref}: a draft at {pull.head[:7]} for {int(idle // 60)} min, "
                                  "and its row's Waits on names nothing it waits for: mark it ready, or write "
                                  f"`{ref} ← <what it waits on>`"))
        if ref in watched and prs[ref] and prs[ref][0] != "OPEN":  # a watch left on a finished PR
            found.append((f"watch:{ref}", f"{ref}: {prs[ref][0].lower()}, and still under Watches"))
        elif known and prs[ref] != known:
            change = ({"OPEN": "reopened"}.get(prs[ref][0], prs[ref][0].lower()) if prs[ref][0] != known[0]
                      else "turned draft" if prs[ref][1] else "marked ready")
            events.append((f"pr:{ref}", f"{ref}: {change}"))

    def state_of(ref: str) -> str | None:  # a PR only a wait names is read for it, not saved
        if ref not in fresh:
            pull = view(ref)
            fresh[ref] = pull.state if pull else None
        return fresh[ref]

    for wait in dict.fromkeys(waits):  # two rows may name one wait
        if not wait.blocker_pull or "?" in wait.pull + wait.blocker_pull:
            continue
        key, waiting, blocker = f"blocker:{wait.pull}:{wait.blocker_pull}", state_of(wait.pull), state_of(wait.blocker_pull)
        if waiting in (None, "OPEN") and None in (waiting, blocker):  # unknown, so it keeps its repeat clock
            unread.add(key)
        elif waiting == "OPEN" and blocker in ("MERGED", "CLOSED"):
            found.append((key, f"{wait.pull} waits on {wait.blocker_pull}, which {blocker.lower()}"))
    # A worker's PR nobody watches: a child task can't watch, so reviews on it wake no one. Sent
    # each tick, not hourly, until it's under Watches or on a row; T3's own state can be stale.
    repos = _repos(lines, origin)
    shown = {ref for text in [_listened(lines, "Watches"), *on_rows] for ref in _shown(text, repos, origin)}
    for ref, slug in sorted(listed.items()):
        if ref.split("#")[0] in repos and ref not in shown and state_of(ref) == "OPEN":
            events.append((f"unwatched:{ref}", f"{slug}: its thread lists {ref}, which is open and isn't under Watches "
                                               "or on a row: call `watch_pull_request` on it, then list it under Watches"))
    sent = {key: at for key, at in state.get("sent", {}).items() if key in {k for k, _ in found} | unread}
    due = [(key, line) for key, line in found if now - sent.get(key, 0) >= REPEAT] + events
    sent.update({key: now for key, _ in due if not key.startswith(("pr:", "unwatched:"))})
    kept = {**state.get("prs", {}), **{k: v for k, v in prs.items() if v}}  # a PR that leaves and returns isn't new
    return due, {"threads": threads, "prs": kept, "prsAt": {ref: at for ref, at in read_at.items() if ref in kept},
                 "drafts": drafts, "sent": sent}


STALE = 1200  # seconds: tick data older than this reads stale, as _tick's timer warning does


def snapshot(folder: Path) -> dict:
    """One project's card for the live status page (status_server.py), from folder/project.md
    and folder/tick.json alone: status_data(live=False), with each unit's `thread_status`
    and each open row's PR's `state` and `draft` filled from what the tick last saw, where
    it holds them, and asOf.tick when the oldest of those was read. Never raises: a project.md it
    can't read or parse gives an `unknown` card with the reason, and a tick.json it can't,
    a card with no tick data (asOf.tick None).

        Card = {folder, state: "ok", data: status_data, phase: "active" | "parked" | "closed"
                  | "unknown", asOf: {project: mtime, tick: time | None}, tickOn: bool}
             | {folder, state: "unknown", error: str, asOf: {project: mtime | None, tick: mtime | None}}

    phase is parked by _parked, closed only once `## Result` is written and no row is live,
    and unknown otherwise when the Goal can't be read. tickOn: Heartbeat is `tick`, the
    coordinator's link names this machine, and the tick hasn't found that thread moved."""
    as_of = {"project": _mtime(folder / "project.md"), "tick": _mtime(folder / "tick.json")}
    try:
        lines = (folder / "project.md").read_text().split("\n")
        data = status_data(lines, live=False, line=_held(folder))  # queue show's order
        lead = LINK.search(_header(lines, "Coordinator"))
        try:
            threads, prs, prs_at = _seen(folder / "tick.json")
            moved = _moved(_state(folder / "tick.json"), lead)
        except (OSError, ValueError):  # the project still shows, with no tick data
            (threads, prs, prs_at, moved), as_of["tick"] = ({}, {}, {}, None), None
        # When the tick last read each state shown: one it kept from an earlier look, as it
        # does for a failed read or a PR while the coordinator runs, keeps that look's time.
        # A look from before the tick kept times is undated, and so is one the tick should
        # hold but doesn't, such as a live row's thread whose first read failed: either way
        # the card has no tick data.
        read, here = [], this_environment()
        for unit in (unit for group in data["groups"] for unit in group["units"]):
            link = LINK.search(unit["thread"] or "")
            seen = threads.get(link.group(2)) if link and not FINAL.match(unit["state"]) else None
            if isinstance(seen, dict) and seen.get("status"):
                unit["thread_status"] = seen["status"]
                read.append(seen.get("at"))
            elif link and THREAD_ROW.match(unit["state"]) and link.group(1) == here:
                read.append(None)
            # Only an open row's PRs, the ones every tick reads: another row's keep the look from
            # while it ran, such as open for a PR merged since, so they show by name and link.
            for pr in unit["prs"] if PR_ROW.match(unit["state"]) else []:
                state = prs.get(pr["ref"])
                if isinstance(state, list) and len(state) == 2:
                    pr["state"], pr["draft"] = state
                    read.append(prs_at.get(pr["ref"]))
                elif pr["url"] is not None:
                    read.append(None)
        # A read time that isn't a number is undated too, so odd tick data can't hide the card.
        read = [at if isinstance(at, (int, float)) and not isinstance(at, bool) else None for at in read]
        if read:
            as_of["tick"] = None if None in read else min(read)
        ticking = ("## Listening" in lines and _listened(lines, "Heartbeat") == "tick" and lead is not None
                   and lead.group(1) == here and not moved)
        return {"folder": folder.name, "state": "ok", "data": data, "phase": _phase(lines, data), "asOf": as_of,
                "tickOn": ticking}
    except Exception as error:  # whatever a file holds, the page gets a card that says so
        return {"folder": folder.name, "state": "unknown", "error": str(error) or type(error).__name__, "asOf": as_of}


def _mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def _seen(path: Path) -> tuple[dict, dict, dict]:
    """The threads, PRs, and PR read times tick.json holds, each {} without a tick.json.
    Raises ValueError when it holds something else."""
    try:
        state = json.loads(path.read_text())
    except FileNotFoundError:
        return {}, {}, {}
    found = [state.get(key, {}) if isinstance(state, dict) else None for key in ("threads", "prs", "prsAt")]
    if not all(isinstance(part, dict) for part in found):
        raise ValueError(f"{path} doesn't hold the tick's threads and prs")
    # Keyed lowercase, as status_data's refs are. Two spellings of one ref keep the newer look,
    # one with no number read time counting as the oldest.
    at = lambda ref: found[2][ref] if isinstance(found[2].get(ref), (int, float)) else float("-inf")
    newest = sorted([*found[1], *(ref for ref in found[2] if ref not in found[1])], key=at)  # last wins below
    lower = lambda refs: {ref.lower(): refs[ref] for ref in newest if ref in refs}
    return found[0], lower(found[1]), lower(found[2])


def _workers_unread(lines: list[str], required: set[str]) -> bool:
    """A phase needs only states. Inline work also needs names."""
    table = [line for line in _body(lines, "Workers") if line.startswith("|")]
    return (len(table) < 2 or not required.issubset(_cells(table[0]))
            or not re.match(r"\|\s*:?-", table[1]))


def _phase(lines: list[str], data: dict) -> str:
    """snapshot's phase. Closed needs a `## Result` with text and a Workers table it can read,
    present, whose rows are all FINAL; a Result beside a live or unread row, an empty Result, or a
    Workers table it can't read is unknown, since the project may be closing or only
    recording an interim result. A parked Goal is parked unless such a Result says otherwise."""
    if "## Goal" not in lines or data["goal"] is None:
        return "unknown"
    headings = [i for i, text in enumerate(lines) if text == "## Result" or text.startswith("## Result (")]
    if not headings:
        return "parked" if _parked(lines) else "active"
    written = all(any(text.strip() for text in lines[i + 1:_end(lines, i)]) for i in headings)
    unread = _workers_unread(lines, {COLUMNS["state"]})
    live = unread or data["unread_rows"] or any(not FINAL.match(unit["state"])
                                                for group in data["groups"] for unit in group["units"])
    if _parked(lines):
        return "unknown" if live else "parked"
    return "closed" if written and not live else "unknown"


def status_data(lines: list[str], *, live: bool = True, line: Priority | None = None, beta: bool = False) -> dict:
    """The project's overview as JSON-ready data, read-only. Text stays as project.md holds
    it, unescaped. Groups come in STATUS_ORDER, each Workers row a unit
    with its worker, thread link, State, PRs, Issue, and Waits on. Live fields come from
    `t3` and `gh`, as _read_live says. With live=False they're absent and neither runs; the checkout's
    origin is still read from git, since `#N` resolves against it."""
    goal = _body(lines, "Goal")
    data: dict = {"project": lines[0].removeprefix("# ◆").strip() if lines else None,
                  "goal": goal[0] if goal else None, "queue": None, "queue_unread": None,
                  "groups": [], "unread_rows": [], "decisions": _body(lines, "Decisions"),
                  "phases": _body(lines, "Phases")}
    try:
        items = project_queue.read(lines, _ahead(line, lines), held_since=_said(line))  # queue show's order
        data["queue"] = None if items is None else [
            {key: value for key, value in asdict(item).items() if key != "band"} for item in items]
    except project_queue.QueueError as error:
        data["queue_unread"] = str(error)
    if "## Workers" in lines:
        origin = _origin(_checkout(lines)).lower()  # GitHub matches repos ignoring case, as _repos keeps them
        repos = _repos(lines, origin)
        rows, odd = _workers(lines)
        named: set[str] = set()  # every PR the cells name other than by a bare #N
        for row in rows:
            cell, unknown = _named(row.get(COLUMNS["pr"], ""), repos, origin)
            _pr_refs(cell, origin, named, bare=False)
            named |= unknown  # another owner's short name counts as another repo
        bare = all(ref.split("#")[0].lower() == origin for ref in named if not ref.startswith("?#"))
        groups: dict[str, list[dict]] = {}
        for row in rows:
            match = STATE.match(row.get(COLUMNS["state"], ""))
            group = (match.group(1) or "replaced/absorbed") if match else "other"
            unit = _unit(row, origin, repos, bare)
            groups.setdefault(group, []).append(unit)
            if not beta and "Outcome" not in row:
                continue
            try:
                decision, kind, detail = _outcome(row)
            except ProjectError as error:
                if not beta:
                    continue
                kind, unit["outcome"] = "unread", str(error)
            else:
                if kind == "held" and not detail and not _hold(row.get("Waits on", ""))[0]:
                    detail = "wait changed, check the original restriction"
                if not beta:
                    # Keep a displaced restriction visible in the ordinary card after rollback.
                    if kind == "held" and detail:
                        unit["waits_on"] = "; ".join(filter(None, (f"held · {detail}", unit["waits_on"])))
                    continue
                if kind:
                    label = f"{kind} · {detail}" if detail else kind
                    unit["outcome"] = f"{label} ({decision})"
                elif group in ("waiting", "stuck", "unknown", "other"):
                    kind = "unclassified"
            counts = data.setdefault("overview", {})
            if kind:
                counts[kind] = counts.get(kind, 0) + 1
        if live:
            _read_live([unit for units in groups.values() for unit in units], origin, repos)
        data["groups"] = [{"state": name, "units": groups[name]}
                          for name in sorted(groups, key=lambda name: STATUS_ORDER.index(name))]
        data["unread_rows"] = [(_cells(line) or ["?"])[0] for line in odd]
    return data


STATUS_PAGE = Path(__file__).with_name("status.html")
STATUS_DATA = '<script type="application/json" id="status-data">null</script>'  # draw(data)'s feed
PAGE_DECISIONS = 10  # the newest Decisions lines the page shows; the rest stay in project.md
PAGE_CELL = 80  # characters of a card's State or Waits on the page keeps once it sheds long text
PAGE_BUDGET = 25000  # characters a page stays under when it can, below Claude Code's 30,000-character Bash output


def status_html(data: dict) -> str:
    """status.html with status_data's data in it, so the page draws it with no network, and
    small enough for a thread to pass whole to html_render as `html`: comments, indents,
    and blank lines go, only the PAGE_DECISIONS newest decisions stay, and past
    PAGE_BUDGET the page sheds finished units' PRs, finished units, decisions, open
    units' PRs, then each card's long State and Waits on.
    The data is plain JSON in a hidden element, HTML-escaped with each backslash as
    `&#92;`: no project.md text can end the element, and no `\\uXXXX` is left for
    html_render's `html` input to turn back into a character. The page sets every text
    through textContent."""
    page = STATUS_PAGE.read_text()
    if page.count(STATUS_DATA) != 1:
        raise ValueError(f"{STATUS_PAGE} must hold the status-data block exactly once")
    page = _compact(page)
    shown = _page_data(data)
    # Past the budget, the page sheds what matters least, saying what it left out: finished
    # units' PRs, then finished units, then decisions, then open units' PRs, then long cells.
    for shed in (_shed_finished_prs, _shed_finished_units, _shed_decisions, _shed_open_prs, _shed_long_text):
        baked = _baked(page, shown)
        if len(baked) <= PAGE_BUDGET:
            return baked
        shed(shown)
    baked = _baked(page, shown)
    if len(baked) > PAGE_BUDGET:
        print(f"status: the page is {len(baked):,} characters, over {PAGE_BUDGET:,} even with finished units "
              "and decisions, and every card's PRs, left out", file=sys.stderr)
    return baked


def _compact(page: str) -> str:
    page = re.sub(r"<!--.*?-->", "", page, flags=re.S)
    return "\n".join(line for line in map(str.strip, page.splitlines()) if line and not line.startswith("//")) + "\n"


def _page_data(data: dict) -> dict:
    entries: list[str] = []  # a decision and its indented continuation lines, as decide writes it
    for line in data["decisions"]:
        if line.startswith("- ") or not entries:
            entries.append(line)
        else:
            entries[-1] += "\n" + line
    return {**data, "decisions": entries[-PAGE_DECISIONS:],
            "decisions_earlier": max(0, len(entries) - PAGE_DECISIONS),
            "groups": [{**group, "units": [_lean(unit) for unit in group["units"]]} for group in data["groups"]]}


def _overview(data: dict, lines: list[str], modified: float | None) -> str:
    """The beta's inline page. The queue stays plain for the coordinator's closing card."""
    page = STATUS_PAGE.with_name("overview.html").read_text()
    _, shared, _ = STATUS_PAGE.read_text().split("// shared links")
    page = _compact(page.replace("// shared links", shared))
    shown = _page_data(data)
    if _workers_unread(lines, {"Worker", COLUMNS["state"]}):
        shown["unread_rows"] = [*shown["unread_rows"], "Missing or unreadable Workers table"]
    shown["modified"] = modified
    shown["groups"] = _work(shown)
    shown["tone"], shown["headline"], shown["featured"] = _headline(shown)
    baked = _baked(page, shown)
    if len(baked) <= PAGE_BUDGET:
        return baked

    # A long history can dwarf the page. Pack it before shedding any rows. Even a final
    # state can carry a displaced hold, an unresolved wait, or proof for the current brief.
    import base64
    import gzip

    history = {key: shown.pop(key) for key in ("groups", "decisions", "phases")}
    for compact in (False, True):
        if compact:
            for group in history["groups"]:
                if group["state"] == "history":
                    units = group["units"]
                    group["units"] = [u for u in units if u.get("outcome") or u.get("waits_on")]
                    group["earlier"] = len(units) - len(group["units"])
                    group["names"] = [_label(u) for u in group["units"][:3]]
        raw = json.dumps(history, ensure_ascii=False, separators=(",", ":")).encode()
        shown["packed"] = base64.b64encode(gzip.compress(raw, mtime=0)).decode()
        baked = _baked(page, shown)
        if len(baked) <= PAGE_BUDGET:
            return baked
    print(f"status: {len(baked):,} characters, over {PAGE_BUDGET:,}. Kept the queue and work intact.", file=sys.stderr)
    return baked


def _work(data: dict) -> list[dict]:
    """Group by what can happen next. A recorded hold or failure can outlive a worker."""
    groups: dict[str, list] = {}
    for group in data["groups"]:
        for unit in group["units"]:
            state = group["state"]
            kind = unit.get("outcome", "").partition(" ")[0]
            wait = unit.get("waits_on", "")
            if kind == "unreadable" or state in ("unknown", "other"):
                state = "unknown"
            elif kind == "technical" or state in ("stuck", "overdue"):
                state = "blocked"
            elif kind == "held" or _hold(wait)[0]:
                state = "held"
            elif state == "waiting" and not kind and re.search(
                    r"(?:^|←\s*)on hold(?:$| (?:by|until|for)\b)", wait, re.I):
                # Before Outcome, a wait could name a pause directly or after a PR reference.
                state = "held"
            elif kind == "pending" and FINAL.match(unit["state"]):
                state = "pending"
            elif FINAL.match(unit["state"]):
                state = "history"
            elif kind in ("delivered", "integrated") and state == "waiting":
                state = kind
            groups.setdefault(state, []).append(unit)
    order = ("blocked", "unknown", "running", "queued", "pending", "waiting", "held",
             "delivered", "integrated", "history")
    result = []
    for state in order:
        if state not in groups:
            continue
        units = groups[state]
        group = {"state": state, "units": units, "names": [_label(u) for u in units[:3]]}
        wait = units[0].get("waits_on", "")
        if state == "waiting" and len(units) > 1 and wait and all(
                u.get("waits_on", "").casefold() == wait.casefold() for u in units[1:]):
            group["shared_wait"] = wait
        # A free-text wait describes the current state. Only the recorded PR ← blocker
        # form gives a single worker a definite dependency to plot.
        if state in ("waiting", "running") and len(units) == 1 and ";" not in wait and wait.count("←") == 1:
            entries = _waits(wait, "")
            refs: set[str] = set()
            for pr in units[0]["prs"]:
                _pr_refs(pr["name"], "", refs)
                if pr["url"]:
                    _pr_refs(pr["url"], "", refs)
            if len(entries) == 1 and entries[0].pull in refs:
                blocker = wait.partition("←")[2].strip()
                group["dependency"] = re.sub(r"\s*\(since [^()]+\)$", "", blocker, flags=re.I)
        result.append(group)
    return result


def _label(unit: dict) -> str:
    slug, _, label = unit["worker"].partition(" (")
    words = re.sub(r"^[a-z]+[0-9]+-", "", slug, flags=re.I).replace("-", " ").replace("_", " ")
    text = label.removesuffix(")") or words
    return text[:1].upper() + text[1:] or unit["worker"]


def _subject(tasks: list[dict], fallback: str) -> str:
    label = _label(tasks[0]) if len(tasks) == 1 else ""
    return label if label and len(label) <= 32 else fallback


def _headline(data: dict) -> tuple[str, str, str | None]:
    """The tone, title and any group whose count the title already conveys."""
    if data["queue"] is None:
        return "ask", "Queue unknown", None
    if data["queue"]:
        return "ask", data["queue"][0]["name"], None
    groups = {g["state"]: g["units"] for g in data["groups"]}
    if data["unread_rows"] or "unknown" in groups:
        return "ask", "Some work is unreadable", None
    if "blocked" in groups:
        return "ask", "Work is blocked", None
    if "running" in groups:
        tasks = groups["running"]
        subject = _subject(tasks, f"{len(tasks)} tasks" if len(tasks) > 1 else "1 task")
        return "run", subject + " in progress", "running"
    if "queued" in groups or "pending" in groups:
        return "run", "Work is pending", None
    if "held" in groups:
        return "ask", "Work on hold", None
    if "waiting" in groups:
        return "quiet", "Work is waiting", None
    for state in ("delivered", "integrated"):
        if state in groups:
            tasks = groups[state]
            return "quiet", _subject(tasks, "Results") + " " + state, state if len(tasks) == 1 else None
    if any(unit.get("outcome") for unit in groups.get("history", [])):
        return "quiet", "Results recorded", None
    return "quiet", "No open work recorded", None


def _shed_finished_prs(shown: dict) -> None:
    for group in shown["groups"]:
        for unit in group["units"]:
            if FINAL.match(unit["state"]) and unit["prs"]:
                unit["prs"], unit["prs_left_out"] = [], len(unit["prs"])


def _shed_finished_units(shown: dict) -> None:
    for group in shown["groups"]:
        if group["units"] and all(FINAL.match(unit["state"]) for unit in group["units"]):
            group["units"], group["left_out"] = [], len(group["units"])


def _shed_open_prs(shown: dict) -> None:
    for group in shown["groups"]:
        for unit in group["units"]:
            if unit["prs"]:
                unit["prs"], unit["prs_left_out"] = [], len(unit["prs"])


def _shed_long_text(shown: dict) -> None:
    """Shortens each card's State and Waits on to PAGE_CELL characters, the full text
    staying in project.md."""
    for group in shown["groups"]:
        for unit in group["units"]:
            for key in ("state", "waits_on", "outcome"):
                if unit.get(key) and len(unit[key]) > PAGE_CELL:
                    unit[key] = unit[key][:PAGE_CELL - 1].rstrip() + "…"


def _shed_decisions(shown: dict) -> None:
    shown["decisions_earlier"] += len(shown["decisions"])
    shown["decisions"] = []


def _lean(unit: dict) -> dict:
    """A unit as the page draws it: no empty Issue or Waits on, and no PR `ref`."""
    lean = {key: value for key, value in unit.items() if value is not None or key not in ("issue", "waits_on")}
    lean["prs"] = [{key: value for key, value in pr.items() if key != "ref"} for pr in unit["prs"]]
    return lean


def _baked(page: str, data: dict) -> str:
    text = html.escape(json.dumps(data, ensure_ascii=False, separators=(",", ":")), quote=False).replace("\\", "&#92;")
    return page.replace(STATUS_DATA, f'<div id="status-data" hidden>{text}</div>')


# status's state groups, in the order the user reads them: what needs a look, then work under
# way, then work that ended; `other` holds a State a hand edit left outside STATES.
STATUS_ORDER = ["stuck", "waiting", "overdue", "unknown", "running", "queued", "done", "dropped",
                "replaced/absorbed", "other"]
EMPTY = ("", "—", "-")  # a cell that holds nothing


def _body(lines: list[str], name: str) -> list[str]:
    """The non-blank lines of `## name`, or [] when it has none or isn't there."""
    if f"## {name}" not in lines:
        return []
    start_at, end = _section(lines, name)
    return [text for text in lines[start_at + 1:end] if text.strip()]


REPO_URL = re.compile(r"github\.com/([\w.-]+/[\w-]+(?:\.[\w-]+)*)")  # a repo's GitHub link, minus a trailing `.` or `.git`


def _coordinator_link(path: Path) -> str | None:
    """The thread link the Coordinator line of the project.md at path holds, or None."""
    try:
        line = next((text for text in path.read_text().split("\n") if text.startswith("Coordinator:")), "")
    except (OSError, UnicodeError):
        return None
    link = LINK.search(line)
    return link.group(0) if link else None


def _repos(lines: list[str], origin: str) -> set[str]:
    """Each repo project.md names in full, as an `owner/repo#N` ref or a GitHub link, and
    the checkout's origin, lowercased, as GitHub matches them."""
    text = "\n".join(lines)
    named = {repo for _, _, repo, _, _ in PR_REF.findall(text) if "/" in repo}
    named |= {repo.removesuffix(".git") for repo in REPO_URL.findall(text)}
    return {repo.lower() for repo in named | {origin} if "/" in repo}


def _named(text: str, repos: set[str], origin: str) -> tuple[str, set[str]]:
    """text with each `<repo> #N`, `<repo>#N`, or `<repo> #N–#M` whose short name a repo
    project.md names in full, each PR of a range included, taken out: written as
    `owner/repo#N` when that repo is the one the checkout's owner would own, and returned
    as `?/repo#N`, repo unknown, when another owner's repo or two repos have that name."""
    owners: dict[str, list[str]] = {}
    for repo in repos:
        owners.setdefault(repo.split("/")[1], []).append(repo)
    if not owners:
        return text, set()
    owner = origin.split("/")[0] if origin else ""
    unknown: set[str] = set()

    def place(match: re.Match) -> str:
        name, numbers = match[1].lower(), match[2].split()
        if owners[name] == [f"{owner}/{name}"]:
            return " ".join(f"{owner}/{name}{number}" for number in numbers) + " "
        unknown.update(f"?/{name}{number}" for number in numbers)
        return " "

    names = "|".join(re.escape(name) for name in sorted(owners, key=len, reverse=True))
    text = re.sub(rf"(?<![\w/.-])({names}) ?((?:#\d+\b *)+)", place, project_md.ranges(text), flags=re.I)
    return text, unknown


def _unit(row: dict[str, str], origin: str, repos: set[str], bare: bool) -> dict:
    """One Workers row as status_data's unit, before any live read. A `<repo> #N` resolves
    as _named says; a bare `#N` resolves to the checkout's origin only when bare, as
    when the Workers PR cells name no other repo, and is otherwise `repo unknown`."""
    state = row.get(COLUMNS["state"], "")
    link = LINK.search(row.get(COLUMNS["thread"], ""))
    unit: dict = {"worker": row.get("Worker", "?"), "thread": link.group(0) if link else None, "state": state}
    cell, refs = _named(row.get(COLUMNS["pr"], ""), repos, origin)
    _pr_refs(cell, origin, refs, bare=bare)
    refs = {ref.lower() for ref in refs}  # GitHub matches repos ignoring case
    unit["prs"] = [_pr_data(ref, origin)
                   for ref in sorted(refs, key=lambda ref: (ref.split("#")[0], int(ref.split("#")[1])))]
    issue, waits = row.get(COLUMNS["issue"], ""), row.get(COLUMNS["waits"], "")
    unit["issue"], unit["waits_on"] = (issue if issue not in EMPTY else None), (waits if waits not in EMPTY else None)
    return unit


def _pr_data(ref: str, origin: str) -> dict:
    """A PR as {ref, name, url}: url None when its repo isn't known, and name `#N` in the
    checkout's repo, `owner/repo#N` in another."""
    if ref.startswith("?"):
        return {"ref": ref, "name": ref.lstrip("?/"), "url": None}
    repo, number = ref.split("#")
    return {"ref": ref, "name": f"#{number}" if repo == origin else ref,
            "url": f"https://github.com/{repo}/pull/{number}"}


RUN = re.compile(r"\b([\w.-]+/[\w.-]+)#\d+((?:\s*·\s*#\d+(?:\s*[–-]\s*#?\d+)?)+)")  # owner/repo#186 · #189–#191


def _shown(text: str, repos: set[str], origin: str) -> set[str]:
    """Each PR a Watches value or a row's PR cell names, lowercase, for the unwatched-PR
    finding: as _pr_refs reads it, a repo's short name as _named places it, and each `#N` in a
    run written `acme/kit#186 · #189–#191` as that run's repo's. A short name two named repos
    share reads as the checkout owner's, as the tick reads `repo#N`. Elsewhere the tick reads
    a bare `#N` as the checkout's own repo."""
    text = RUN.sub(lambda match: match[0][:len(match[0]) - len(match[2])] + re.sub(
        r"(?<![\w/])#(\d+)", lambda n: f" {match[1]}#{n[1]}", project_md.ranges(match[2])), text)
    origin, refs = origin.lower(), set()  # _named matches the lowercase repos _repos keeps
    text, unknown = _named(text, repos, origin)
    owner = origin.split("/")[0] if origin else "?"
    _pr_refs(text, origin, refs)
    return {ref.lower() for ref in refs} | {f"{owner}/{ref[2:]}" for ref in unknown}


def _linked(seen: dict | None) -> list[str]:
    """Each PR T3 links to a thread `t3 thread show` read, as a lowercase `owner/repo#N`."""
    refs = [f"{linked.get('repository', '')}#{linked.get('number', '')}".lower()
            for linked in (seen or {}).get("pullRequests") or []]
    return [ref for ref in refs if PR_REF.fullmatch(ref)]


def _read_live(units: list[dict], origin: str, repos: set[str]) -> None:
    """Adds the live fields to each unit, reading each thread and PR once, in parallel.
    Every linked thread on this machine gets `thread_title`; a row not FINAL also gets
    `thread_status`, `unread` when its thread is elsewhere or unread. The PRs T3 links to a
    unit's thread join its PRs, each taking the place of a ref with its number whose repo
    project.md doesn't name in full, since T3 knows their repo. Every resolved PR gets `read`, and when it read, its title,
    state, and draft; a PR on a row not FINAL also gets `checks`, None when they didn't
    read. A FINAL row's checks aren't read: its State says how it ended."""
    here = this_environment()
    threads = {unit["thread"] for unit in units
               if unit["thread"] and here and LINK.match(unit["thread"]).group(1) == here}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        shown = {link: pool.submit(show_thread, LINK.match(link).group(2)) for link in threads}
    for unit in units:
        seen = shown[unit["thread"]].result() if unit["thread"] in shown else None
        if seen and seen.get("title"):
            unit["thread_title"] = seen["title"]
        if unit["thread"] and not FINAL.match(unit["state"]):
            unit["thread_status"] = (seen.get("status") or "unread") if seen else "unread"
        links = _linked(seen)
        for ref in links:
            if any(pr["ref"] == ref for pr in unit["prs"]):
                continue
            unit["prs"] = [pr for pr in unit["prs"] if pr["ref"] in links  # never drop a PR T3 links
                           or not (pr["ref"].split("#")[0] not in repos and pr["ref"].endswith(f"#{ref.split('#')[1]}"))]
            unit["prs"].append(_pr_data(ref, origin))
        unit["prs"].sort(key=lambda pr: (pr["ref"].split("#")[0], int(pr["ref"].split("#")[1])))
    prs = {pr["ref"] for unit in units for pr in unit["prs"] if pr["url"]}
    checks = {pr["ref"] for unit in units if not FINAL.match(unit["state"]) for pr in unit["prs"] if pr["url"]}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        viewed = {ref: pool.submit(_pr, ref) for ref in prs}
        counted = {ref: pool.submit(_checks, ref) for ref in checks}
    for unit in units:
        for pr in unit["prs"]:
            if pr["ref"] not in viewed:
                continue
            seen_pr = viewed[pr["ref"]].result()
            pr["read"] = seen_pr is not None
            if seen_pr is not None:
                pr.update(title=seen_pr["title"], state=seen_pr["state"], draft=seen_pr["isDraft"])
                if not FINAL.match(unit["state"]):
                    pr["checks"] = counted[pr["ref"]].result()


def tick_message(lines: list[str], due: list[tuple[str, str]], path: Path) -> str:
    project = lines[0].removeprefix("# ◆").strip() if lines else "?"
    return "\n".join([f'<coordinator-tick project="{project}">', *(f"- {line}" for _, line in due),
                      "</coordinator-tick>",
                      f"Read {path} and handle each line with step 4 of the coordinator skill, loading it only "
                      "if it isn't in your context. Fix the line's row in project.md, or the tick repeats it."])


def _held(folder: Path) -> Priority | None:
    """The machine's priority line, or None with the reason on stderr when it can't be read,
    so a broken file never stops a queue or a board."""
    try:
        return priority(folder.resolve().parent)
    except ProjectError as error:
        print(error, file=sys.stderr)
        return None


def _write(path: Path, text: str) -> None:
    handle, tmp = tempfile.mkstemp(dir=path.parent, prefix=".project.md.")
    with os.fdopen(handle, "w") as f:
        f.write(text)
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:  # a new file, or one another process just removed
        mode = 0o644
    os.chmod(tmp, mode)  # mkstemp makes it 0600
    os.replace(tmp, path)


SCHEDULED = re.compile(r"scheduled-task:[^\s·,;()<>`]+")  # a T3 scheduled task's id
CURSOR = re.compile(r"\blast (\d{4}-\d\d-\d\dT[\d:.]+(?:Z|[+-]\d\d:?\d\d)?)")  # a duty line's last good window end
PAUSED = re.compile(r"\bpaused \d{4}-\d\d-\d\d")  # the pause a Listening line records: `paused <date>: <reason>`
DAYS = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")  # T3's weekdays, 0 for Sunday


def _cadence(schedule: dict) -> str:
    """A schedule in words."""
    if schedule.get("type") == "interval" and isinstance(schedule.get("everyMs"), (int, float)):
        return f"every {_span(schedule['everyMs'] / 1000)}"
    if schedule.get("type") == "fixed_time":
        days = sorted(set(schedule.get("weekdays") or []))
        return f"{'/'.join(DAYS[d % 7] for d in days) or 'daily'} {schedule.get('timeOfDay', '?')}"
    return str(schedule.get("type", "unknown schedule"))


def _span(seconds: float) -> str:
    hours = seconds / 3600
    return f"{round(seconds / 60)} min" if hours < 1 else f"{round(hours)} h" if hours < 48 else f"{round(hours / 24)} d"


def _due(task: dict, now: float) -> list[float]:
    """The two latest times at or before now that T3 runs the task at, newest first, as T3's
    Schedule.ts counts them: an interval back from its next run, a fixed time in this
    machine's zone on its weekdays (0 for Sunday). Empty for a one-time or webhook task."""
    schedule = task.get("schedule") or {}
    if schedule.get("type") == "interval" and isinstance(schedule.get("everyMs"), (int, float)):
        every, at = max(schedule["everyMs"] / 1000, 60), _utc(task.get("nextRunAt") or "")
        if at is None:
            return []
        while at > now:
            at -= every
        return [at, at - every]
    clock = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(schedule.get("timeOfDay", "")).strip())
    if schedule.get("type") != "fixed_time" or not clock:
        return []
    days, today, found = set(schedule.get("weekdays") or []), datetime.fromtimestamp(now).date(), []
    for back in range(15):
        day = today - timedelta(days=back)
        at = datetime(day.year, day.month, day.day, int(clock.group(1)), int(clock.group(2))).timestamp()
        if at <= now and (not days or day.isoweekday() % 7 in days):
            found.append(at)
    return found[:2]


def _utc(stamp: str) -> float | None:
    """Seconds since the epoch for an ISO time, read as UTC when it names no offset."""
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp()


def schedules(lines: list[str], tasks: list[dict], seen: dict, now: float, once: bool = False) -> tuple[list[str], dict]:
    """Each scheduled check Listening names, against list_scheduled_tasks' tasks, as the
    lines worth showing and the outages to save; with once, only an outage whose kind `seen`
    doesn't hold, and a recovery. A check is missed when its task's last run failed, or, on
    a `Duty` line whose task has run, when its `last` time is older than the run before T3's
    latest by a quarter of a period, since a probe that fails leaves that time where it was
    and T3 keeps only a task's latest run; paused when its task is off and its line records
    `paused <date>`; unknown when its task is off with no recorded pause, unless it was a
    one-time task that ran, or isn't in tasks. A duty recovers when its last good window
    covers the missed due time. A non-duty task recovers on success. A task on again after
    a pause or an unknown is back on, dated then. T3 keeps its status from before, so only
    a run since, which moves its next run time, or for a duty a missed run after that date,
    counts. A non-duty miss overwritten before any read stays unseen."""
    start, end = _section(lines, "Listening")
    by_id = {task.get("scheduledTaskId"): task for task in tasks if isinstance(task, dict)}
    found, states = [], {}
    for line in lines[start + 1:end]:
        key, _, value = line.removeprefix("- ").partition(":")
        ident = SCHEDULED.search(value)
        if not line.startswith("- ") or not ident or value.strip().lower().startswith("none"):
            continue
        ident, key = ident.group(0), key.strip()
        task, before = by_id.get(ident), seen.get(ident) if isinstance(seen.get(ident), dict) else {}
        duty = key.startswith("Duty ")
        cursor = CURSOR.search(value) if duty else None
        last = _utc(cursor.group(1)) if cursor else None
        words = _cadence((task or {}).get("schedule") or {})
        missed = None
        if task is None:
            kind, text = "unknown:gone", ("unknown: list_scheduled_tasks didn't return its task; read it with its "
                                          "projectId, or it was deleted")
        elif not task.get("enabled") and not ((task.get("schedule") or {}).get("type") == "once"
                                              and task.get("lastRunStatus") == "succeeded"):  # one that ran is done
            kind, text = (("paused", "paused, as its line records") if PAUSED.search(value.replace(ident, "")) else
                          ("unknown:off", "unknown: its task is off, and its line records no pause"))
        else:
            status, due, kept = task.get("lastRunStatus"), _due(task, now), before.get("kind")
            later = f"next run {task.get('nextRunAt') or 'none'}"
            if kept in ("paused", "unknown:off", "unknown:gone"):  # on again: named once, dated now
                states[ident] = {"kind": "back on", "since": now, "next": task.get("nextRunAt")}
                found.append(f"{key}: back on, {words} · {later}")
                continue
            back = kept == "back on"
            # T3 keeps a task's status through a pause, so only a run since, which moves nextRunAt as it
            # finishes, says anything; a run in progress leaves it, so the task stays back on meanwhile.
            ran = not back or task.get("nextRunAt") != before.get("next")
            failed = status == "failed" and ran
            gap = due[1] - (due[0] - due[1]) / 4 if len(due) == 2 else None
            stale = (duty and gap is not None and status != "never" and (last is None or last < gap)
                     and not (back and gap <= before.get("since", 0)))
            if back and not (failed or stale):
                waiting = (last is None or last <= before.get("since", 0)) if duty else not ran
                if waiting:
                    states[ident] = before
                    if not once:
                        found.append(f"{key}: back on, {words} · "
                                     + ("waiting for a probe to move `last`" if duty else later))
                continue
            if duty:
                # The latest probe may still be out. A stale cursor suggests a miss at the
                # previous due time. A failure belongs to that run too until nextRunAt moves.
                missed = before.get("due")
                if due and (failed or stale):
                    next_run = _utc(task.get("nextRunAt") or "")
                    at = due[0] if failed and (next_run is None or next_run > now) else due[1]
                    missed = at if missed is None else max(missed, at)
                elif failed and missed is None:
                    missed = now  # no due time to infer
                pending = missed is not None and (last is None or last < missed)
            else:
                pending = kept == "missed" and status != "succeeded"
            if not (failed or stale or pending):
                if before:
                    found.append(f"{key}: recovered, {words}" + (f", covered through {cursor.group(1)}" if cursor
                                                                  else ", its last run succeeded"))
                continue
            covered = (f"covered through {cursor.group(1)}, {_span(now - last)} uncovered" if last is not None
                       else "no good window recorded" if duty else "last good run unknown")
            why = ("last run failed" if failed else "its probe hasn't covered the missed run" if duty
                   else "waiting for a run to succeed")
            kind, text = "missed", f"missed, {words} · {covered} · {why} · {later}"
        states[ident] = {"kind": kind}
        if missed is not None:
            states[ident]["due"] = missed
        if not (once and before.get("kind") == kind):
            found.append(f"{key}: {text}")
    return found, states


def _tasks(text: str) -> list[dict]:
    """The tasks in one or more list_scheduled_tasks results, as JSON objects or lists one after
    another, or a list of tasks."""
    decoder, tasks, at = json.JSONDecoder(), [], 0
    while at < len(text.rstrip()):
        while text[at].isspace():
            at += 1
        value, at = decoder.raw_decode(text, at)
        tasks += value.get("tasks", []) if isinstance(value, dict) else value if isinstance(value, list) else []
    return tasks


def _state(store: Path) -> dict:
    """What tick.json holds, or {} when it's missing or isn't a JSON object. Raises OSError
    when it's there but can't be read, so a tick never saves over it."""
    try:
        state = json.loads(store.read_text())
    except (FileNotFoundError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def _moved(state: dict, lead: re.Match | None) -> str | None:
    """The machine the coordinator's thread moved to, when T3 refused the tick's send to the
    thread the Coordinator line still links; None once the line links another thread."""
    moved = state.get("moved")
    if isinstance(moved, dict) and lead and moved.get("thread") == lead.group(2):
        return str(moved.get("to") or "another machine")
    return None


def _tick(folder: Path, lines: list[str], send: bool) -> int:
    """Runs tick: with --send only while Listening's Heartbeat is `tick`, saving the state
    only after the message went out, so a failed send is retried next tick."""
    if send and _listened(lines, "Heartbeat") != "tick":
        return 0
    # A copy of a project whose coordinator runs on another machine: T3 here can't read or
    # message its thread, and that machine's timer ticks it.
    lead, here = LINK.search(_header(lines, "Coordinator")), this_environment()
    if lead and here and lead.group(1) != here:
        if not send:
            print(f"its coordinator's thread is on environment {lead.group(1)}, not this machine's {here}, "
                  "so that machine's timer ticks it")
        return 0
    store = folder / "tick.json"
    state = _state(store)
    to = _moved(state, lead)
    if to:
        if not send:
            print(f"its coordinator's thread moved to {to}, so nothing here can reach it: once that "
                  "machine's copy ticks and watches its PRs, set this copy's Heartbeat to none")
        return 0
    if not send:
        stamp = folder.parent / TIMER_STAMP
        if not stamp.exists() or time.time() - stamp.stat().st_mtime > 1200:
            print("the tick timer hasn't run in 20 minutes: install it as references/tick.md says")
    result = tick(lines, state, time.time(), hold=send)
    if result is None:
        return 1
    due, after = result
    if not send:
        print("\n".join(f"- {line}" for _, line in due) or "nothing new")
        return 0
    if due:
        thread = LINK.search(_header(lines, "Coordinator")).group(2)
        code, out = _run(["t3", "thread", "send", thread, "-"], stdin=tick_message(lines, due, folder / "project.md"))
        to = MOVED.search(out) if code else None
        if to:  # no later send can land, so this copy stops until project.md links another thread
            _warn(f"tick: {thread} moved to {to.group(1)}, so this copy stops sending; set its Heartbeat to none "
                  "once that machine's copy ticks and watches its PRs")
            _write(store, json.dumps({**state, "moved": {"thread": thread, "to": to.group(1), "at": time.time()}},
                                     indent=1) + "\n")
            return 0
        if code:
            raise ProjectError(f"t3 thread send failed: {out.strip()[:300]}")
    _write(store, json.dumps(after, indent=1) + "\n")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="project.py", description=__doc__, allow_abbrev=False,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dir", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", allow_abbrev=False)
    for name in ("project", "coordinator", "checkout", "mode", "goal", "proof"):
        init.add_argument(f"--{name}", required=True)
    for name in ("decide", "learn"):
        commands.add_parser(name).add_argument("text")
    row = commands.add_parser("worker", allow_abbrev=False)
    row.add_argument("slug")
    for name in COLUMNS:
        row.add_argument(f"--{name}")
    brief = commands.add_parser("brief", allow_abbrev=False)
    brief.add_argument("text")
    brief.add_argument("workers", nargs="+", metavar="SLUG")
    brief.add_argument("--resume", metavar="SLUG")
    outcome = commands.add_parser("outcome", allow_abbrev=False)
    outcome.add_argument("workers", nargs=1, metavar="SLUG")
    outcome.add_argument("decision")
    outcome.add_argument("kind", choices=OUTCOMES)
    outcome.add_argument("detail")
    listening = commands.add_parser("listen")
    listening.add_argument("key")
    listening.add_argument("value")
    ending = commands.add_parser("phase", allow_abbrev=False)
    ending.add_argument("slug")
    ending.add_argument("--result", required=True)
    ending.add_argument("--proof")
    next_or_park = ending.add_mutually_exclusive_group(required=True)
    next_or_park.add_argument("--goal")
    next_or_park.add_argument("--park")
    starting = commands.add_parser("start", allow_abbrev=False)
    starting.add_argument("--goal", required=True)
    starting.add_argument("--proof", required=True)
    commands.add_parser("tick", allow_abbrev=False).add_argument("--send", action="store_true")
    commands.add_parser("schedules", allow_abbrev=False).add_argument("--once", action="store_true")
    ranking = commands.add_parser("priority", allow_abbrev=False).add_subparsers(dest="action", required=True)
    setting = ranking.add_parser("set", allow_abbrev=False)
    setting.add_argument("words")
    setting.add_argument("--match", action="extend", nargs="+", required=True)
    setting.add_argument("--until")
    ranking.add_parser("clear", allow_abbrev=False)
    ranking.add_parser("show", allow_abbrev=False)
    showing = commands.add_parser("status", allow_abbrev=False)
    showing.add_argument("--json", action="store_true")
    showing.add_argument("--html", action="store_true")
    showing.add_argument("--no-live", action="store_true")
    showing.add_argument("--thread", metavar="ID")
    showing.add_argument("--this-thread", action="store_true")
    queued = commands.add_parser("queue", allow_abbrev=False).add_subparsers(dest="action", required=True)
    adding = queued.add_parser("add", allow_abbrev=False)
    adding.add_argument("kind", choices=project_queue.KINDS)
    adding.add_argument("name")
    adding.add_argument("--from", dest="source")
    adding.add_argument("--batch")
    resolving = queued.add_parser("done", allow_abbrev=False)
    resolving.add_argument("ident", type=int, metavar="id")
    resolving.add_argument("--answer", required=True)
    queued.add_parser("show", allow_abbrev=False)
    batching = queued.add_parser("batch", allow_abbrev=False)
    batching.add_argument("batch", metavar="key")
    batching.add_argument("idents", type=int, nargs="+", metavar="id")
    importing = queued.add_parser("import", allow_abbrev=False)
    importing.add_argument("--from", dest="sources", action="append", metavar="ID=WHO")
    importing.add_argument("--stuck", type=int, action="append", metavar="ID")
    args = parser.parse_args(argv)
    if args.command == "status" and args.json == args.html:
        showing.error("status takes --json or --html")
    if args.command == "phase" and (args.goal is None) != (args.proof is None):
        ending.error("--goal needs --proof, and --park takes neither")
    if args.command == "status" and args.this_thread:
        args.thread = os.environ.get("T3CODE_THREAD_ID", "")
        if not args.thread:
            showing.error("--this-thread needs T3CODE_THREAD_ID, which T3 sets in its threads")
    if args.command == "status" and args.thread:
        coordinated = [found.parent for found, _, _ in project_md.coordinated(args.thread, args.dir)]
        if len(coordinated) > 1:  # a thread that closed one project and started the next: the open one
            coordinated = [folder for folder in coordinated
                           if "## Result" not in (folder / "project.md").read_text().split("\n")]
        if not coordinated and args.this_thread:  # /coordinator-status outside a coordinator thread: the projects
            print("No coordinator project names this thread. The projects on this machine:")
            for found in sorted(args.dir.glob("*/project.md")):
                print(f"- {found.parent.name}: coordinator {_coordinator_link(found) or 'unknown'}")
            return 0
        if len(coordinated) != 1:
            print(f"status: {len(coordinated) or 'no'} project in {args.dir} names thread {args.thread} as its "
                  "coordinator; run status from a coordinator thread, or pass the project's folder", file=sys.stderr)
            return 1
        args.dir = coordinated[0]
    path = args.dir / "project.md"
    try:
        if args.command == "init":
            if path.exists():
                raise ProjectError(f"{path} exists")
            args.dir.mkdir(parents=True, exist_ok=True)
            _write(path, SKELETON.format(**{k: v for k, v in vars(args).items() if k not in ("dir", "command")}))
            print(path)
            return 0
        if not path.is_file():
            raise ProjectError(f"no {path}: run init first")
        if args.command == "priority":
            root = args.dir.resolve().parent
            if args.action == "set":
                held = set_priority(root, args.words, args.match, args.dir.resolve().name, args.until)
            elif args.action == "clear":
                (root / PRIORITY_FILE).unlink(missing_ok=True)
                held = None
            else:
                held = priority(root)
            print(held.line() if held else "no priority holds")
            return 0
        if args.command == "phase":
            snapshot = path.read_bytes()
            lines = snapshot.decode().replace("\r\n", "\n").replace("\r", "\n").split("\n")  # as read_text does
            if not SLUG.match(args.slug):
                raise ProjectError(f"slug {args.slug!r} isn't lowercase words joined by hyphens")
            ends = {"goal": args.goal, "proof": args.proof, "park": args.park}
            phase(lines[:], f"phases/00-{args.slug}.md", args.result, **ends)  # every refusal, before any write
            archive = _archive(args.dir, snapshot, args.slug)
            phase(lines, archive, args.result, **ends)
            _write(path, "\n".join(lines))
            if unread := _drop_final(lines):  # phase dropped the rest, so this only names them
                print(f"kept {len(unread)} Workers rows whose cells don't match the header, so their"
                      f" State is unread: {', '.join(unread)}. Fix or delete each by hand.", file=sys.stderr)
            print(args.dir / archive)
            print(path)
            return 0
        lines = path.read_text().split("\n")
        if args.command == "tick":
            return _tick(args.dir, lines, args.send)
        if args.command == "schedules":
            try:
                text = sys.stdin.read()
                if not text.strip():
                    raise ValueError("standard input is empty")
                tasks = _tasks(text)
            except (ValueError, IndexError) as error:
                raise ProjectError(f"schedules reads list_scheduled_tasks' JSON on standard input: {error}")
            store = args.dir / "schedules.json"
            found, states = schedules(lines, tasks, _state(store), time.time(), once=args.once)
            print("".join(f"{text}\n" for text in found), end="", flush=True)
            if args.once:  # saved after the lines are out, so a lost print names them again
                _write(store, json.dumps(states, indent=1) + "\n")
            return 0
        if args.command == "status":
            beta = _beta()
            inline = beta and args.html
            data = status_data(lines, live=not (args.no_live or inline), line=_held(args.dir), beta=beta)
            if inline:
                print(_overview(data, lines, _mtime(path)), end="")
                return 0
            print(status_html(data) if args.html else json.dumps(data, ensure_ascii=False, indent=2), end="")
            if not args.html:
                print()
            return 0
        if args.command == "queue":
            answer = getattr(args, "answer", None)
            printed = queue(lines, args.action, kind=getattr(args, "kind", None), name=getattr(args, "name", None),
                            batch=getattr(args, "batch", None), idents=getattr(args, "idents", None),
                            source=getattr(args, "source", None), ident=getattr(args, "ident", None),
                            answer=sys.stdin.read() if answer == "-" else answer,
                            block=sys.stdin.read() if args.action == "import" else None,
                            sources=getattr(args, "sources", None), stuck=getattr(args, "stuck", None),
                            line=_held(args.dir))
            if args.action != "show":
                _write(path, "\n".join(lines))
            print(printed)
            return 0
        if args.command in ("brief", "outcome"):
            decision = _track(lines, args)
            _write(path, "\n".join(lines))
            print(decision)
            return 0
        if args.command in ("decide", "learn"):
            body = sys.stdin.read() if args.text == "-" else args.text
            (decide if args.command == "decide" else learn)(lines, body)
        elif args.command == "start":
            start(lines, args.goal, args.proof)
        elif args.command == "worker":
            columns = {key: getattr(args, key) for key in COLUMNS}
            row = worker(lines, args.slug, **columns)
            if any(columns[key] is not None for key in ("pr", "state", "waits")):  # a row stands until these change
                open_work(lines, args.slug, row)
        else:
            listen(lines, args.key, sys.stdin.read() if args.value == "-" else args.value)
        _write(path, "\n".join(lines))
    except ProjectError as error:
        print(error, file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
