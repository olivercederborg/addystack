#!/usr/bin/env python3
"""Stop, in Claude Code: sends a reply back when its turn block (turn_block.py) offers a
`stop:push` option that asks for a push (a push_go.STEPS verb) and says it dismisses an
approval, but isn't a go push-gate.py takes (push_go.literal_go), so the agent rewords it
before the user picks it.
A refused pick costs the user a pick, a denial, and a new card: on Nov 26, 2026 push-gate
refused three informed goes in a row on one push (PushGate in test_hooks.py replays them).

It checks only what the reply can know offline. Whether a push dismisses an approval
depends on reviews the reply can't see, so an option that names no dismissal passes, and so
does one whose PRs the gate would find incomplete. An option whose every push verb is
declined (DECLINES), such as "don't push #12, it dismisses the approval", passes; one with a
condition, a modal, or a `no:` lead asks for a push the gate refuses, so it goes back. A `stop:merge` option isn't checked: merge-gate reads the go only
for a PR with no checks, which the reply can't see either.

Of 1,198 cards with a push or merge stop from Nov 18 to 26, 2026, on two machines, it flags
21 push options, 16 distinct. T3 shows a reply as it streams, so the user sees the first card too;
the resent one comes seconds later and is the one a key answers (user_turn.answered).
It sends back at most twice a turn (SEND_BACKS): a Stop that a hook already continued
(stop_hook_active) passes when the transcript shows two of card-check's own send-backs since
the last Stop that ended a turn, or can't be read, so a card written again after another Stop
hook's block, such as a `/goal` check's, is still checked. After one send-back, only the push
and merge options are checked again: on Dec 4, 2026 it sent back a stop:push option, passed
the resend unchecked though push-gate still refused it, and the gate then refused the user's
key. Any doubt or error passes.

It also sends back a card whose push or merge option the user's key can't pick (unpickable),
with why, as the gates read it (turn_block.picked, user_turn.letter_miss): a `stop:push` or
`stop:merge` option whose text no Next line shows, or a line offering by its key, one the
turn block lacks, or with no block in a session that has written one, a push or merge a
gate would take typed, or a push it doesn't decline that says it dismisses an approval. From
Nov 25 to Dec 1, 2026, push-gate and merge-gate refused 17 of the user's key picks for want
of a block or a line (in one thread, two in a row before a push went through). Of 9,788
replies from Nov 17 to Dec 2, 2026, on one machine, it sends back 117: 115 with a block and
2 without, 4 of them followed by the user's key.

It also sends back a reply whose block is `running` when nothing in T3 will wake its thread
on what it waits for (wake_gap). A user's Stop ends every PR watch on a thread without a
word (T3 0.1.13's holdStoppedThread), and on Nov 26, 2026 a coordinator promised CI news on
#6153 from such a watch for three hours, until the user asked "WHY DO I KEEP HAVING TO ASK
FOR STATUS?". So it goes back when it names an open PR this thread watched and never
unwatched that T3 no longer watches; when its coordinator's Workers table says a worker runs
on another machine, whose end wakes nothing here, and no timer or task is pending; when no
PR is watched, no task or child is pending, and no timer on the thread runs next; and when
its `eta` has no timer by then or pending task, since a watch can miss a re-run that ends
between polls. Replayed on 2,284 `running` turns from Nov 19 to 26, 2026, on two machines,
it sends back the turn before 10 of the 12 status asks that a missing wake caused. It reads
T3's state database, since `t3 thread show` lists no pending task while a run is active,
and passes outside T3 or when the database can't be read.

A quiet wake's reply is its turn block alone (turn_block.quiet), which shows the user
nothing, so the card on screen stays the card above it. It goes back when its block is
`stop` but a key typed next would answer no card, or one whose needs or options differ
(user_turn.answered, which the gates read a key with); and its wake check counts every
watch T3 ended, since a block names no PR. Of 544 quiet `running` turns in a replay of
Nov 23-27, 2026, 101 had named a PR in their own text that the card on screen didn't.
From Sep 30 to Nov 27, 2026, 1,674 of 6,910 unprompted replies in ◆ threads showed
again a card the user already had.

It also sends back a reply the reader can't answer from what it shows (unanswerable): one
that asks for an option letter, marked as **a**, `a`, or **`a`**, that no line or sentence
it shows opens or labels (a line, a sentence, a `·` or `→` item, "Reply `a` and I'll …",
"(**a**)"), or that points to steps or options in an earlier reply. A pick it reports as made
("you picked `a`") and a quote ask nothing. Replayed on the last reply of each of 5,930 T3 runs from
Nov 20 to 27, 2026, it sends back 90; most carry an open call by its letters alone ("still
waits on your **a** or **b**") or point to an earlier reply's steps, and about 10 are
one-letter code names in review findings or a call the reply calls moot. Known limits: a letter written plain ("say
a or b") isn't read, nor a code letter whose ask word is in another sentence ("Still waiting
on your call. Is it `a` or `b`?"), nor any letter in a reply with a fence a list item may hold, one card's options also answer another call's letters, and a report
that "the earlier setup steps failed" goes back. On Nov 26 and
27, 2026 a coordinator re-asked open calls as "say **a** or **b**" and "following the 5
steps in my last reply", and the user asked four times for the full question again
(CardCheckUnanswerable replays them). It reads the text outside code fences and HTML
comments, never the turn block, so it runs on a reply with no block or a malformed one, and
one whose block defines a letter its visible text doesn't. It reads letters only when the
block says `stop` or doesn't parse: a `done` or `running` reply asks nothing, so a key its
prose mentions ("the resent `a` matched") is no ask; its pointers are still read. A plain "a or b", an inline
"**a** builds it, …", and "earlier" that points to no steps or options pass, as does a T3
delegated child's reply, whose reader is its parent agent, unless its brief opts into reply
rules (t3_child.rules_on). When another check also holds, both reasons go back in one
send-back."""
import json, os, re, sys, time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DISMISS = re.compile(r"\bdismiss", re.I)
DECLINES = r"\b(?:don't|dont|do not|never|not|without|skip|hold|avoid)\s+(?:\w+\s+)?"  # then a push verb
def shape():
    """How push-gate takes a push go, with push_go's own steps after the dismissal, so the
    rewrite passes the first time: on Dec 4, 2026 a resent "…, post the new body and the reply
    to …" was still refused, since "body" isn't one of a step's objects."""
    import push_go
    verbs, objects = push_go.AFTER_VERBS, list(push_go.AFTER_OBJECTS)
    return ("the push first, naming each PR, then the dismissal, as in \"push #12 and #13 (dismisses the reviewer's "
            "approval)\" or \"push the stack (dismisses the reviewer's approvals on #12 and #13)\". After the dismissal "
            f"push-gate takes only these steps: {', '.join(verbs[:-1])}, or {verbs[-1]}, each on a "
            f"{', '.join(objects[:-1])}, or {objects[-1]}, as in \"push #12 (dismisses the reviewer's approval), update "
            "the description, post the reply, then re-request the reviewer's review\". Any other object, such as "
            "\"post the new body\", a PR, a step before the push, a condition, a modal, or a `no:` lead makes it no go")


def asks_push(text):
    """Whether text asks for a push: a push verb (push_go.STEPS) it doesn't decline (DECLINES),
    with ’ as ', as push_go.read reads it."""
    import push_go
    declines = re.compile(rf"{DECLINES}{push_go.VERB}\b", re.I)
    return bool(push_go.STEPS.search(declines.sub("", text.replace("’", "'"))))


def gate_go(text):
    """Whether a gate takes text as the user's go when their key picks it: a push or merge it
    would take typed (push_go.literal_go, merge_go.literal_go), or a push it doesn't decline
    that says it dismisses an approval. No gate reads a key for "mark #12 ready" or "push
    abc123 to #12"."""
    import merge_go, push_go
    return bool(push_go.literal_go(text) or merge_go.literal_go(text) or DISMISS.search(text) and asks_push(text))


def refused(offered):
    """Each of offered, a turn block's options, that asks for a push dismissing an approval
    that push-gate wouldn't take."""
    import push_go
    return [option for option in offered if option.cls == "stop:push" and DISMISS.search(option.text)
            and asks_push(option.text) and not push_go.literal_go(option.text)]


# A line that offers an option by its key, what the user answers with a key: in a spelling
# the gates take (turn_block.key_pattern), or one cards use that they refuse, as in
# "**Next**: `a` merge #12", "2. a. merge #12", or "- `a`. merge #12", in a quote or not. Either
# key's case.
# Its quote prefix reads each space once, as key_pattern's does, so a line of many "> " markers
# doesn't backtrack past the hook's timeout.
KEY = r"(?:\*\*`?(?P<bold>[abc])`?[.):]?\*\*\.?|`(?P<code>[abc])`\.?|(?P<plain>[abc])(?:[.):]| →))"
KEYED = re.compile(rf" {{0,3}}(?:> {{0,4}})*(?:(?:[-+*]|\d{{1,9}}[.)])[ \t]+)?(?:\*\*Next\*\*:?[ \t]*)?{KEY}"
                   r"(?:[ \t]*(?:→|:))?[ \t]+(?P<text>.+?)(?:\*\*)?(?: · \*recommended\*)?[ \t]*", re.I)


def keyed(reply):
    """(key, text, line) for each line the user sees that offers an option by its key, in order,
    its text without the markup around it; none when raw HTML may hide lines (turn_block.scan)."""
    import turn_block
    offers = re.compile(turn_block.key_pattern("(?P<key>[abc])", "(?P<text>.+?)"), re.I)
    lines, found = turn_block.lines_ended(reply).split("\n"), []
    if not turn_block.scan(lines)[1]:
        return found
    for line, seen in zip(lines, turn_block.shown_lines(lines)):
        match = (offers.fullmatch(line) or KEYED.fullmatch(line)) if seen else None
        if match:
            groups = match.groupdict()
            key = groups.get("key") or groups.get("bold") or groups.get("code") or groups.get("plain")
            found.append((key.lower(), groups["text"].strip("`* "), line))
    return found


def writes_blocks(exchanges):
    """Whether an earlier reply of the session's exchanges ends on a turn block, so the agent
    has the format: the rules that ask for one may be a rules file or the user's own
    instructions."""
    import turn_block

    def ends_on_block(reply):  # where parse looks for it, so a marker quoted in prose isn't one
        try:
            turn_block.block_body(reply)
        except turn_block.Malformed:
            return False
        return True

    return any(ends_on_block(exchange.reply) for exchange in exchanges if exchange.reply)


def unpickable(reply, event):
    """(key, text, why) for each option of the reply that a gate takes as the user's go,
    whose key the user can't pick (turn_block.picked), with why (user_turn.letter_miss):
    each stop:push or stop:merge option, and each line offering by its key, unless the key
    picks that line's option in the class its gate needs, with text a gate takes as a go, or
    with no block in a session that has written one (writes_blocks), whose text a gate takes
    as a go (gate_go). A gate then
    refuses the user's key and they pick again. A quiet reply passes: a key typed next
    answers the card on screen (user_turn.answered), which the quiet check compares it with.
    So does a reply in a session where no key is a go (user_turn.exchanges), such as a T3
    delegated child's, whose cards its parent reads."""
    import merge_go, turn_block, user_turn
    if turn_block.quiet(reply):
        return []
    try:
        block = turn_block.options(reply)
    except turn_block.Malformed:
        block = None
    lines = [(key, text, line) for key, text, line in keyed(reply) if gate_go(text)]
    gos = [option for option in block or () if option.cls in ("stop:push", "stop:merge") and gate_go(option.text)]
    exchanges = user_turn.exchanges(event) if lines or gos else None  # read the transcript only for a go
    if exchanges is None:
        return []
    if block is None and lines and not writes_blocks(exchanges):
        lines = []
    missed = [(option.key, option.text, user_turn.letter_miss(reply, option.key, "this reply")) for option in gos
              if turn_block.picked(reply, option.key) is None]
    for key, text, line in lines:
        option, needs = turn_block.picked(reply, key), "stop:merge" if merge_go.literal_go(text) else "stop:push"
        if key in {miss[0] for miss in missed}:
            continue
        if option is None:
            why = user_turn.letter_miss(reply, key, "this reply")
        elif option.cls != needs:
            why = (f'this reply\'s turn block gives key {key} to the {option.cls} option "{option.text}", and a gate '
                   f"takes the user's key as that go only from a {needs} option")
        elif not turn_block.key_line(key, turn_block.as_shown(option.text)).fullmatch(turn_block.as_shown(line)):
            why = (f'this reply offers key {key} for "{option.text}" too, which its turn block gives it to: '
                   "give each option its own key")
        elif not gate_go(option.text):  # the line's markup in the block's text, as "merge #12 · *recommended*"
            why = (f'this reply\'s turn block gives key {key} the text "{option.text}", which no gate takes as a go: '
                   "write the option's text in the block without the line's markup")
        else:
            continue
        missed.append((key, text, why))
    return missed


# T3's work that outlives the run and wakes the thread when it ends (pendingBackgroundTurnItems).
ACTIVE = "('pending', 'running', 'waiting')"
SLACK = 120  # seconds a timer may fire after the eta: T3's scheduler polls, so one at the eta lands a little late
UNITS = {"s": 1, "sec": 1, "second": 1, "m": 60, "min": 60, "minute": 60, "h": 3600, "hr": 3600, "hour": 3600,
         "d": 86400, "day": 86400, "w": 604800, "wk": 604800, "week": 604800}
DURATION = re.compile(r"(\d+(?:\.\d+)?)\s*(s|secs?|seconds?|m|mins?|minutes?|h|hrs?|hours?|d|days?|w|wks?|weeks?)\b", re.I)


def seconds(eta):
    """The eta's duration in seconds, such as "about 6 min" or "1 h 30 min", or None for a
    clock time, a range's words, or anything else it can't read."""
    found = DURATION.findall(eta or "")
    if not found or re.search(r"\d:\d", eta):
        return None
    unit = lambda word: UNITS.get(word.lower().rstrip("s"), UNITS.get(word.lower(), 60))
    return sum(float(number) * unit(word) for number, word in found)


def when(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def wakes(thread):
    """What T3 holds for thread, from its state database: (watched PR numbers, the open PRs
    whose watch this thread started and never ended, which T3 then ended, pending task kinds,
    the next timer's epoch or None). Raises sqlite3.Error or LookupError in doubt. A watch
    another thread started for this one isn't read: finding it scans every thread's calls,
    about a minute on an 18.8 GB database, and 50 calls in 3 threads did so by Nov 26, 2026."""
    import t3_child
    db = t3_child.connect()
    try:
        row = db.execute("select payload_json, active_provider_thread_id from orchestration_v2_projection_threads "
                         "where thread_id = ? and deleted_at is null", (thread,)).fetchone()
        if row is None:
            raise LookupError(thread)
        links = json.loads(row[0]).get("pullRequests") or []
        # A stack-dismissed link's watch wakes nobody (T3's pullRequestWatchTasks).
        watched = {link.get("number") for link in links if link.get("watch") and link.get("source") != "stack-dismissed"}
        calls = {}  # (repository, number) -> whether its last watch or unwatch call that went through was a watch
        for name, given, output in db.execute(
                "select json_extract(payload_json, '$.toolName'), json_extract(payload_json, '$.input'), "
                "json_extract(payload_json, '$.output') from orchestration_v2_projection_turn_items where thread_id = ? "
                "and type = 'dynamic_tool' and status = 'completed' and json_extract(payload_json, '$.toolName') "
                "like '%watch_pull_request' order by ordinal", (thread,)):
            given = json.loads(given) if given else {}
            if given.get("threadId") not in (None, thread):  # a call on another thread's watch
                continue
            # T3's result names the PR it resolved, such as a short repository's owner/repo.
            done = re.search(r'"repository": ?"([^"]+)", ?"number": ?(\d+)', str(output).replace('\\"', '"'))
            url = URL.search(str(given.get("url")))
            pr = (done.group(1), int(done.group(2))) if done else (url.group(1), int(url.group(2))) if url else (
                str(given.get("repository")), given.get("number"))
            if isinstance(pr[1], int) and not re.search(r'"isError": ?true|hook error', str(output)):
                calls[(pr[0].lower(), pr[1])] = not name.endswith("unwatch_pull_request")
        ended = {(str(link.get("repository")).lower(), link.get("number")) for link in links
                 if calls.get((str(link.get("repository")).lower(), link.get("number"))) and not link.get("watch")
                 and (link.get("snapshot") or {}).get("state") == "open"}
        tasks = [task.get("kind") for payload, in db.execute(
            "select payload_json from orchestration_v2_projection_provider_threads where thread_id = ?1 "
            "and (?2 is null or provider_thread_id = ?2)", (thread, row[1]))
            for task in json.loads(payload).get("pendingBackgroundTasks") or []]
        tasks += [kind for kind, persistent in db.execute(
            "select i.type, json_extract(i.payload_json, '$.input.persistent') from orchestration_v2_projection_turn_items i "
            "left join orchestration_v2_projection_runs r on r.run_id = i.run_id "
            f"where i.thread_id = ? and i.type in ('command_execution', 'dynamic_tool', 'subagent') and i.status in {ACTIVE} "
            "and (r.status is null or r.status != 'rolled_back')", (thread,)) if persistent != 1]
        timer = db.execute("select min(next_run_at) from scheduled_tasks where thread_id = ? and enabled = 1 "
                           "and thread_mode != 'new_thread' and next_run_at is not null", (thread,)).fetchone()[0]
    finally:
        db.close()
    return watched, ended, tasks, when(timer) if timer else None


URL = re.compile(r"github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)", re.I)
# A bare thread id, as `project.py worker --thread mcp:launch:…` writes one: a launched thread,
# a delegated child, or a UUID.
BARE = re.compile(r"(?<![\w:/])(mcp:launch:[0-9a-f]+|thread:[\w%:.-]+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})")


def remote(cell, coordinator, known):
    """Whether a Workers row's Thread cell names a thread on another machine: a link to
    another environment than the coordinator's, or a bare id that T3 here doesn't know."""
    import project_md
    link = project_md.LINK.search(cell)
    if link:
        return link.group(1) != coordinator
    bare = BARE.search(cell)
    return bool(bare) and not known(bare.group(1))


def remote_workers(thread, known):
    """The live Workers rows (running, overdue, or unknown), in project.md of the coordinator
    project whose thread this is, whose thread is on another machine: T3 here can't see such
    a thread end, so nothing here wakes on it. known(id) says whether T3 here has a thread."""
    import project_md
    found = []
    for _, environment, lines in project_md.coordinated(thread):
        start = next((at for at, line in enumerate(lines) if line.strip() == "## Workers"), len(lines))
        stop = next((at for at in range(start + 1, len(lines)) if lines[at].startswith("## ")), len(lines))
        for row in project_md.workers(lines, start, stop)[0]:  # an odd row is the tick's to flag
            if project_md.THREAD_ROW.match(row.get("State", "")) and remote(
                    row.get("Thread", ""), environment, known):
                found.append(row.get("Worker", "?"))
    return found


def known_thread(thread):
    import t3_child
    db = t3_child.connect()
    try:
        return db.execute("select 1 from orchestration_v2_projection_threads where thread_id = ?", (thread,)).fetchone() is not None
    finally:
        db.close()


def wake_gap(turn, reply, thread, now):
    """Why a `running` turn's thread has nothing to wake it on what it waits for, or None
    when it has, the turn isn't running, or an eta it can't read leaves only a watch. A
    quiet reply, its block alone, names every PR whose watch T3 ended."""
    if turn.state != "running":
        return None
    watched, ended, tasks, timer = wakes(thread)
    import project_md
    import turn_block
    said = project_md.ranges(reply[:reply.rfind("<!--")])  # a range `#20–#22` names each PR in it
    named = [((url_repo or repo).lower(), int(url_n or n)) if url_repo or repo else (None, int(local))
             for url_repo, url_n, repo, n, local in project_md.PR_REF.findall(said)]
    if turn_block.quiet(reply):
        named = [(None, number) for _, number in ended]
    # #N names any repo's #N; repo#N matches owner/repo by its last part.
    hit = sorted({pr for pr in ended for repo, number in named if number == pr[1] and (
        repo is None or repo == pr[0] or "/" not in repo and pr[0].endswith("/" + repo))})
    if hit:
        prs = ", ".join(f"#{number}" for _, number in hit)
        return (f"this reply names {prs}, which this thread watched and never unwatched, but T3 no longer watches "
                "it: a user's Stop ends every watch on a thread without a word. Call `watch_pull_request` on it again "
                "before ending the turn")
    if not (tasks or timer) and (away := remote_workers(thread, known_thread)):
        return (f"this reply's turn block is `running`, and Workers says {', '.join(away)} runs on another machine, "
                "whose end wakes nothing here. Set a `once` `schedule_task` on this thread at the time you expect "
                "its news, or read its status now")
    if not (watched or tasks or timer):
        return ("this reply's turn block is `running`, but nothing in T3 will wake this thread: no PR here is "
                "watched (`watch_pull_request` returns `wasWatching: false` for one T3 ended), no background "
                "task or child is pending, and no timer on this thread runs next. Set up the wake the reply waits "
                "on before ending the turn: watch each PR it waits on, or set a `once` `schedule_task` on this "
                "thread at the time it expects news. If nothing is pending, end `stop` or `done`")
    due = seconds(turn.eta)
    if due is None or tasks or timer is not None and timer <= now + due + SLACK:
        return None
    return (f"this reply's eta is {turn.eta}, but only a PR watch will wake this thread, and a watch can miss a "
            "re-run that ends between its polls. Set a `once` `schedule_task` on this thread at the eta, or drop "
            "the eta if it isn't measured")


def on_screen(path, reply):
    """The card a key typed after reply would answer (user_turn.answered), read from the
    transcript at path, so card-check and the gates walk to one card. None when there's
    none: a message the user typed comes first, or a quiet block offers other options."""
    import transcripts, user_turn
    return user_turn.answered([*transcripts.exchanges(path), transcripts.Exchange(reply, "")])


def unlike(turn, card):
    """Why a quiet `stop` block isn't the card on screen's, or None when it is."""
    import turn_block
    if card is None:
        return ("this reply is its turn block alone, but a key typed next would answer no card: the user typed "
                "the message it answers, no card with text comes before it, or a quiet block between offers "
                "other options. Show the card in full")
    try:
        shown = turn_block.parse(card)
    except turn_block.Malformed:
        shown = None
    if shown is None or (shown.needs, shown.options) != (turn.needs, turn.options):
        return ("this reply is its turn block alone, so the user sees the card above it, but its needs or options "
                "differ from that card's, and a key answers the card on screen. Show the new card in full, or copy "
                "that card's block exactly")
    return None


# An option letter as a reply marks one: **a**, `a`, or **`a`**. A plain "a or b" is prose.
LETTER = re.compile(r"(?<![\w`])(?:\*\*`([a-e])`\*\*|\*\*([a-e])\*\*|`([a-e])`)(?![\w`])")
# What may come before a letter that opens an option: a line's start past list and quote
# markers, or a sentence's or table cell's start, with the option's own bold.
OPENS = re.compile(r"(?:[ \t>]*(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)?|.*[.?!:;|·→]\**[ \t]+)(?:\*\*)?")
# What follows such a letter: the option's text, not "or b" or "and b".
STATES = re.compile(r"(?:\*\*)?[ \t]*(?:\*?\([^()\n]*\)\*?[ \t]*)?(?:[→:·,—–-]+[ \t]*)?(?!(?:or|and|nor)\b)[^\s.,;:()*]")
# A letter a pick verb opens, as in "Reply `a` and I'll approve it" or "Picking **a** posts the reply".
PICKS = re.compile(r"(?:.*[\s(]|)(?:reply|say|pick|picking|answer|choose|choosing|option)[ \t]+(?:\*\*)?", re.I)
# A letter in parentheses after what it does, as in "approve now (**a**)".
LABEL = re.compile(r".*\w[^\n(]*\((?:\*\*)?")
SHUT = re.compile(r"(?:\*\*)?\)")
THEN = re.compile(r"(?:\*\*)?[ \t]+and[ \t]+(?:I|I'll|I’ll|we)\b")
# A letter that follows a defined one in the same line, as in "**a** builds it, or **b** stops here".
NEXT_ONE = re.compile(r".*(?:,|\bor|\band)[ \t]*(?:\*\*)?")
# A line that asks for a pick: a letter only in backticks elsewhere is code, as in "returns `a`".
ASKS = re.compile(r"\b(?:say|pick|answer|choose|reply|option|call|waits?|decide|next|open)\b", re.I)
# A letter the reply reports as already picked, as in "you picked `a`" or "I sent your **a**": it asks nothing.
PICKED = re.compile(r".*\b(?:picked|said|chose|took|taking|resolved as|sent your|went with|approved|accepted|answered)[ \t]+(?:\*\*)?", re.I)
STEP = re.compile(r"[ \t>]*(?:\d{1,9}[.)]|[-*+](?![ \t]+\*\*`?[a-e]`?\*\*))[ \t]")  # a step, not an option
QUOTED = re.compile(r"\"[^\"\n]*\s[^\"\n]*\"|“[^”\n]*\s[^”\n]*”|‘[^’\n]*\s[^’\n]*’"
                    r"|(?<!\w)'[^'\n]*\s[^'\n]*'(?!\w)")  # a quote of words, not a quoted "**a**"


def unquoted(text, keep):
    """text with each quote of words, and each code span of words, replaced by keep(span)."""
    text = re.sub(r"`[^`\n]+`", lambda span: keep(span.group(0)) if " " in span.group(0) else span.group(0), text)
    return QUOTED.sub(lambda quote: keep(quote.group(0)), text)
# An option's text that is only badges, as "(recommended)" or "*(my pick)*".
BADGE = re.compile(r"[*_ \t]*(?:\([^()\n]*\)[*_ \t]*)*")
# Steps or options the reply says live in an earlier one, as in "the 5 steps in my last reply"
# or "the earlier App steps". Not "earlier" alone: "I got b wrong earlier" points nowhere.
EARLIER = re.compile(r"\b(?:steps?|options?|instructions?)\b[^.\n]{0,40}?\b(?:in|from|of)\s+(?:my|the|your|our)\s+"
                     r"(?:last|earlier|previous|prior)\s+(?:reply|replies|message|card|turn|answer)\b"
                     r"|\b(?:earlier|previous|prior)\s+(?:[\w'’-]+\s+){0,2}?(?:steps|options|instructions)\b"
                     r"|\b(?:steps?|options?|instructions?)\b[^.\n]{0,40}?\b(?:I|we)\s+(?:sent|gave|wrote|listed|shared)"
                     r"(?:\s+you)?\s+(?:earlier|before)\b"
                     r"|\bsame as (?:before|earlier|last time)\b", re.I)


def unanswerable(reply):
    """Why the reader can't answer the reply from what it shows, or None: it asks for an
    option letter its visible Next list doesn't define, or points to options or steps in an
    earlier reply. Reads the text outside code fences and the turn block, never the block."""
    import turn_block
    lines = reply.splitlines()
    marks, sure = turn_block.scan(lines)  # not sure: a fence a list item may hold, so letters go unread
    shown = "\n".join(line for line, fenced in zip(lines, marks) if not fenced)
    shown = re.sub(r"<!--.*?(?:-->|\Z)", "", shown, flags=re.S)  # the turn block, or any comment, shows nothing
    asked, defined = [], set()
    try:  # a block that says done or running asks nothing, so a letter in its prose is no ask
        sure = sure and turn_block.parse(reply).state == "stop"
    except turn_block.Malformed:
        pass  # no block, or one that doesn't parse: read the letters as before
    for line in shown.splitlines():
        line = unquoted(line, lambda quote: '"' + "q" * (len(quote) - 2) + '"')  # text, not letters
        previous = False  # whether the line's last letter was defined
        for found in LETTER.finditer(line) if sure else ():
            letter = next(group for group in found.groups() if group)
            before = line[:found.start()]
            if PICKED.fullmatch(before):
                continue
            # The sentence that holds the letter, so "as option `a`" and "your `a` from my last reply" ask,
            # and "Still open: none. Later fix: … your `a` carries a note" doesn't.
            sentence = re.split(r"[.?!;]\s", before)[-1] + re.split(r"[.?!;](?:\s|$)", line[found.start():])[0]
            if letter not in asked and not (found.group(3) and not ASKS.search(sentence)):
                asked.append(letter)
            states = STATES.match(line, found.end())
            previous = bool(states and (OPENS.fullmatch(before) or PICKS.fullmatch(before)
                                        or previous and NEXT_ONE.fullmatch(before))
                            or PICKS.fullmatch(before) and THEN.match(line, found.end())
                            or LABEL.fullmatch(before) and SHUT.match(line, found.end()))
            if previous:
                defined.add(letter)
    # A shown line the gates read as offering a key defines it when it says what the option does:
    # not a badge alone, as "- **a** (recommended)", nor a pointer back, as "- a: same as before".
    offered = keyed(shown)
    defined.update(key for key, text, _ in offered if not BADGE.fullmatch(text) and not EARLIER.search(text))
    reasons = []
    if missing := [letter for letter in asked if letter not in defined]:
        does = "it does" if len(missing) == 1 else "each does"
        reasons.append(f"this reply asks for {' and '.join(f'`{letter}`' for letter in missing)}, but nothing it shows "
                       f"says what {does}, so the reader can't answer. List each option the reply asks for in its Next "
                       "options, with what it does")
    visible = unquoted(shown, lambda quote: "").splitlines()
    pointer = next((found for at, line in enumerate(visible) for found in [EARLIER.search(line)]
                    if found and not (line.rstrip().rstrip("*_").endswith(":")
                                      and STEP.match(next((after for after in visible[at + 1:] if after.strip()), "")))
                    and (LETTER.search(line) or line in {line for _, _, line in offered}
                         or not found.group(0).lower().startswith("same as"))), None)
    if pointer:
        reasons.append(f"this reply points to \"{pointer.group(0)}\", which the reader may no longer see. Write those "
                       "steps or options out in this reply")
    return ". ".join(reason[0].upper() + reason[1:] if at else reason for at, reason in enumerate(reasons)) or None


SEND_BACKS = 2  # a turn's most: the second only for a push or merge option a gate still refuses


def sent_back(path):
    """How often card-check already sent this turn's reply back: the Stop hook_success records
    of card-check.py with output in the transcript at path since the last Stop that ended a
    turn or the user interrupted it (transcripts.stops). A worker's result or a task notice
    lands as a prompt inside a turn, so a prompt doesn't end one. SEND_BACKS when it can't be
    read, so a doubt never sends again."""
    import transcripts
    try:
        found = transcripts.entries(path)
    except (OSError, TypeError, UnicodeDecodeError):
        return SEND_BACKS
    ends, sent = transcripts.stops(found), 0
    for at, entry in enumerate(found):
        if ends.get(at) in ("ended", "interrupted"):
            sent = 0
        part = entry.get("attachment") if isinstance(entry, dict) else None
        if isinstance(part, dict) and part.get("type") == "hook_success" and part.get("hookEvent") == "Stop" \
                and str(part.get("command", "")).endswith("card-check.py") and part.get("stdout"):
            sent += 1
    return sent


def main():
    try:
        event = json.loads(sys.stdin.read())
        sent = sent_back(event.get("transcript_path")) if event.get("stop_hook_active") else 0
        if sent >= SEND_BACKS:
            return
        import turn_block
        reply = event.get("last_assistant_message") or ""
    except Exception:
        return
    found, unpicked = card_options(reply, event)
    if sent:  # sent back once this turn: only a push or merge option a gate refuses goes back again
        if found or unpicked:
            reason, step = card_reason(found, unpicked)
            send_back([f"This reply still offers a push or merge option a gate refuses: {reason}"], [step])
        return
    try:  # what the reader sees, so it runs with no block or a malformed one
        import t3_child
        brief = t3_child.delegated_brief(event.get("session_id"))  # a child that writes no cards passes
        blind = None if brief is not None and not t3_child.rules_on(brief) else unanswerable(reply)
    except Exception:
        blind = None
    try:
        turn = turn_block.parse(reply)  # wake_gap reads state and eta, which options doesn't
    except turn_block.Malformed:
        turn = None  # as before options: a block parse rejects gets no wake check
    try:
        quiet_card = turn and turn.state == "stop" and turn_block.quiet(reply)
        mismatch = unlike(turn, on_screen(event.get("transcript_path"), reply)) if quiet_card else None
    except Exception:
        mismatch = None
    try:
        import t3_child
        gap = wake_gap(turn, reply, os.environ.get("T3CODE_THREAD_ID", ""), time.time()) \
            if turn and t3_child.in_t3() else None
    except Exception:  # T3's database unread: a T3 outage never holds a turn
        gap = None
    # A running block that parses carries no options, and one that doesn't gets no wake check, so the wake
    # check and the push check never both hold; a quiet card that isn't the one on screen goes first. An
    # unanswerable reply joins any of them.
    upper = lambda reason: reason[0].upper() + reason[1:]
    reasons, steps = [upper(blind)] if blind else [], ["with what it asks for shown"] if blind else []
    if mismatch:
        reasons.append(upper(mismatch))
        steps.append("as the card or as its block")
    elif gap:
        reasons.append(upper(gap))
        steps.append("with the wake set")
    elif found or unpicked:
        reason, step = card_reason(found, unpicked)
        reasons.append(reason)
        steps.append(step)
    send_back(reasons, steps)


def card_reason(found, unpicked):
    """(reason, step) for a card's push or merge options: found, which push-gate refuses
    (refused), and unpicked, which a key can't pick (unpickable). It names both: a wording the
    gate refuses, and a key that picks nothing."""
    card = []
    if found:
        card.append("; ".join(f'option {option.key}, "{option.text}", is stop:push, but push-gate would refuse '
                              f"it if the user picked it" for option in found) + f". Write it as {shape()}")
    if unpicked:
        card.append("; ".join(f'option {key}, "{text}", is one a gate takes as the user\'s go, but their key '
                              f"wouldn't pick it: {why}" for key, text, why in unpicked)
                    + ". End the reply with its turn block, and show each option's text, as the block writes "
                    'it, on its own Next line, as "- `a` → <text>"')
    return (". Also, ".join(card), "with only that option reworded, or its other steps split into their own option"
            if not unpicked else "with the card's options and turn block fixed")


def card_options(reply, event):
    """(found, unpicked): the reply's stop:push options push-gate refuses (refused), and its
    push or merge options a key can't pick (unpickable)."""
    import turn_block
    try:
        found = refused(turn_block.options(reply))
    except Exception:  # Malformed included: no block, or no options to read
        found = []
    try:
        unpicked = unpickable(reply, event)
    except Exception:
        unpicked = []
    return found, unpicked


def send_back(reasons, steps):
    if not reasons:
        return
    reason = ". ".join(reasons)
    step = ", and ".join(steps)
    # Claude Code continues a Stop through additionalContext, shown as "Stop hook feedback";
    # its docs keep "block" for errors.
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": (
        f"{reason}. Send your whole reply again {step}. T3 shows the turn's last message as its reply, so the "
        "resent reply has to stand on its own. Add no note about the change.")}}))

main()
