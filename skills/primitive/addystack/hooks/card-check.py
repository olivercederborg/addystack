#!/usr/bin/env python3
"""Stop, in Claude Code: sends a reply back once when its turn block (turn_block.py) offers a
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
It sends back once a turn: a Stop that a hook already continued (stop_hook_active) passes when
the transcript shows card-check's own send-back since the last Stop that ended a turn, or
can't be read, so a card written again after another Stop hook's block, such as a `/goal`
check's, is still checked. Any doubt or error passes.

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

It also sends back a coordinator's card once the user's key answered the card above, none
of whose needs is on this card, unless a line above its 🟡 headline confirms the answered
item as `✅ **<item>**: <one sentence>` and the line under it is the strip `project.py
queue done` prints (subject_gap). On Dec 3, 2026 a user answered one integration's scope
card with `a`, got "<it> scope is with its worker. Take my three answers for cross-currency
exports?", and asked "is this still for <it> or is it a different one?". From Nov 1 to
Dec 3, 2026, on two machines, 191 such cards followed a key; 36 had a line above the
headline, and 2 of those were the confirmation as written."""
import json, os, re, sys, time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DISMISS = re.compile(r"\bdismiss", re.I)
DECLINES = r"\b(?:don't|dont|do not|never|not|without|skip|hold|avoid)\s+(?:\w+\s+)?"  # then a push verb
SHAPE = ("the push first, naming each PR, then the dismissal, as in \"push #12 and #13 (dismisses the reviewer's "
         "approval)\" or \"push the stack (dismisses the reviewer's approvals on #12 and #13)\", then only steps such as "
         "\"post the reply\", with no other step before the push, and no condition, modal, or `no:` lead, which push-gate "
         "takes as the user's go")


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
KEY = r"(?:\*\*`?(?P<bold>[abc])`?[.):]?\*\*\.?|`(?P<code>[abc])`\.?|(?P<plain>[abc])(?:[.):]| →))"
KEYED = re.compile(rf"(?: {{0,3}}> ?)* {{0,3}}(?:(?:[-+*]|\d{{1,9}}[.)])[ \t]+)?(?:\*\*Next\*\*:?[ \t]*)?{KEY}"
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


def sent_back(path):
    """Whether card-check already sent this turn's reply back: the transcript at path has a
    Stop hook_success record of card-check.py with output since the last Stop that ended a
    turn or the user interrupted it (transcripts.stops). A worker's result or a task notice
    lands as a prompt inside a turn, so a prompt doesn't end one. True when it can't be read,
    so a doubt never sends twice."""
    import transcripts
    try:
        found = transcripts.entries(path)
    except (OSError, TypeError, UnicodeDecodeError):
        return True
    ends, sent = transcripts.stops(found), False
    for at, entry in enumerate(found):
        if ends.get(at) in ("ended", "interrupted"):
            sent = False
        part = entry.get("attachment") if isinstance(entry, dict) else None
        if isinstance(part, dict) and part.get("type") == "hook_success" and part.get("hookEvent") == "Stop" \
                and str(part.get("command", "")).endswith("card-check.py") and part.get("stdout"):
            sent = True
    return sent


# A coordinator's card after the user's answer shows the next queue item, often on another
# subject. Its 🟡 headline opened on the answered item's outcome, as in "<item> is with its
# worker. Take my three answers for <another item>?", and nothing said the subject changed.
# The reply now opens on a line confirming the answered item, then the card, whose strip
# names only its own item; a headline's wording is step 5's prose, since a punctuation
# check was right on 28 of 81 real cards it would send back.
HEADLINE = re.compile(r"[ \t]*🟡[ \t]*\*\*(?P<text>.+?)\*\*[ \t]*")
CONFIRMS = re.compile(r"[ \t]*✅[ \t]*\*\*(?P<name>.+?)\*\*")


def words(text):
    """text's words of 3+ letters or digits, as a turn block's need names a visible item."""
    return set(re.findall(r"[^\W_]{3,}", text.casefold()))


def confirms(line, gone):
    """Whether line opens as the confirmation `project.py queue done` prints, `✅ **<item>**: `,
    its bold naming one of gone, an item the user just answered, by a word of 3+ letters:
    the queue's full names are long, so the line may shorten it."""
    match = CONFIRMS.match(line)
    return bool(match) and any(words(match["name"]) & words(need.name) for need in gone)


def marks(under, needs):
    """Whether under opens as the strip `project.py queue done` prints: the card's lead need,
    or a batch of its first needs by id and name, in order, then 🟡; a need after them, such
    as a blocking Do, is the reply's own. Names compare as the strip writes them
    (turn_block.as_written), with each whitespace run one space, as `queue import` stores them."""
    import turn_block
    written = lambda name: turn_block.as_written(" ".join(name.split()))
    line = " ".join(under.split())
    batch = re.match(r"(\d+) of \d+ need you, on one card 🟡 · .* · ", line)
    if not batch:
        return line.startswith(f"{written(needs[0].name)} 🟡 · ")
    shown = needs[:int(batch[1])]
    return len(shown) == int(batch[1]) > 1 and line[batch.end():].endswith(
        "; ".join(f"{need.id} {written(need.name)}" for need in shown))


def subject_gap(reply, event):
    """Why a coordinator's card on another item than the one the user just answered doesn't
    say so at a glance, or None. It counts as one when its block names a project, one of its
    first two lines is a 🟡 headline, the user's own latest prompt is a key that picks an
    option of the card it answers (user_turn.answered, turn_block.picked), and no need of
    that card is among this card's needs or standing, by id or, since `queue import`
    renumbers, by name. That prompt may sit before messages another agent sent in the turn
    it started, while no reply between them showed a card (user_turn.shows_none). Queue ids
    are never reused, so those needs are gone from the queue. Such a card goes back unless
    the line above its headline confirms an answered item (confirms; after a batch, one line
    may cover it) and the line under it is the strip (marks), counting no more items than
    the Queue now holds. Outside a queue, ids restart each card, so a card without a project
    passes, as does one in a thread no project.md names its Coordinator
    (project_md.coordinated)."""
    import project_md, turn_block, user_turn
    turn = turn_block.parse(reply)
    if turn.state != "stop" or not turn.project or not turn.needs or turn_block.quiet(reply):
        return None
    lines = [line for line in turn_block.before_block(reply).split("\n") if line.strip()]
    at = next((i for i, line in enumerate(lines[:2]) if HEADLINE.fullmatch(line)), None)
    projects = list(project_md.coordinated(os.environ.get("T3CODE_THREAD_ID", ""))) if at is not None else []
    if not projects:
        return None  # a worker's block names its project too: only a coordinator holds a queue
    found = user_turn.exchanges(event)
    last = len(found or []) - 1
    while last > 0 and found[last].agent and user_turn.shows_none(found[last]):
        last -= 1  # a worker's notice that landed after the user's prompt, in the turn it started
    if last < 0 or not found[last].prompt or found[last].agent:
        return None
    before = user_turn.answered(found[:last + 1])
    if not turn_block.picked(before, found[last].prompt):
        return None  # words, not a key: a question may leave the item to a probe, so nothing says it was answered
    try:
        shown = turn_block.parse(before)
    except turn_block.Malformed:
        shown = None
    named = lambda needs: {" ".join(need.name.split()) for need in needs}
    if not shown or shown.project != turn.project or not shown.needs \
            or {need.id for need in shown.needs} & {need.id for need in turn.items} \
            or named(shown.needs) & named(turn.items):
        return None  # another queue's ids, or the same item, by id or, after `queue import` renumbers, by name
    gone, now = shown.needs, turn.needs[0]
    under = lines[at + 1] if len(lines) > at + 1 else ""
    wrong = []
    if not (at == 1 and confirms(lines[0], gone)):
        wrong.append("no line above its 🟡 headline confirms the answered item as `✅ **<item>**: <one sentence>`")
    if not marks(under, turn.needs):
        wrong.append(f'the line under its headline isn\'t the strip `project.py queue done` printed, naming "{now.name}" 🟡')
    if not wrong:
        # A batch's earlier `queue done` counts an item done after it; a `queue add` after the last one only
        # raises the Queue, so a count below it is current.
        size = next((project_md.queue_size(text) for path, _, text in projects if path.parent.name == turn.project
                     or text[:1] == [f"# ◆ {turn.project}"]), None)
        count = re.search(r"\d+ of (\d+) needs? you", under)
        if size is None or not count or int(count[1]) <= size:
            return None
        return (f"the strip under this card's headline counts {count[1]} items, but the project's Queue holds {size} "
                "now: it's an earlier `queue done`'s. Put the strip the last `queue done` printed on that line")
    was = " or ".join(f'"{need.name}" (need {need.id})' for need in gone)
    return (f'this card is about "{now.name}" (need {now.id}), but the user just answered {was}, and '
            f"{' and '.join(wrong)}. Open the reply on the `✅ **<item>**: ` line `queue done` printed, ended with one "
            "sentence on what happens to the answered item now, then this card: its headline the question alone and "
            "the strip under it")


def main():
    try:
        event = json.loads(sys.stdin.read())
        if event.get("stop_hook_active") and sent_back(event.get("transcript_path")):
            return
        import turn_block
        reply = event.get("last_assistant_message") or ""
    except Exception:
        return
    try:
        found = refused(turn_block.options(reply))
    except Exception:  # Malformed included: no block, or no options to read
        found = []
    try:
        unpicked = unpickable(reply, event)
    except Exception:
        unpicked = []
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
        subject = subject_gap(reply, event) if turn else None
    except Exception:  # the transcript or T3's database unread: pass
        subject = None
    try:
        import t3_child
        gap = wake_gap(turn, reply, os.environ.get("T3CODE_THREAD_ID", ""), time.time()) \
            if turn and t3_child.in_t3() else None
    except Exception:  # T3's database unread: a T3 outage never holds a turn
        gap = None
    # A running block that parses carries no options, and one that doesn't gets no wake check, so the wake
    # check and the push check never both hold; a quiet card that isn't the one on screen goes back first.
    if mismatch:
        reason, step = mismatch[0].upper() + mismatch[1:], "as the card or as its block"
    elif gap:
        reason, step = gap[0].upper() + gap[1:], "with the wake set"
    elif found or unpicked or subject:
        # One send-back a turn, so it names each: a wording the gate refuses, a key that picks nothing, and a
        # change of subject the card doesn't show.
        reasons = [subject[0].upper() + subject[1:]] if subject else []
        if found:
            reasons.append("; ".join(f'option {option.key}, "{option.text}", is stop:push, but push-gate would refuse '
                                     f"it if the user picked it" for option in found) + f". Write it as {SHAPE}")
        if unpicked:
            reasons.append("; ".join(f'option {key}, "{text}", is one a gate takes as the user\'s go, but their key '
                                     f"wouldn't pick it: {why}" for key, text, why in unpicked)
                           + ". End the reply with its turn block, and show each option's text, as the block writes "
                           'it, on its own Next line, as "- `a` → <text>"')
        reason = ". Also, ".join(reasons)
        steps = [("with the card's options and turn block fixed" if unpicked
                  else "with only that option reworded, or its other steps split into their own option" if found
                  else None), "with the lines around its headline fixed" if subject else None]
        step = ", and ".join(part for part in steps if part)
    else:
        return
    # Claude Code continues a Stop through additionalContext, shown as "Stop hook feedback";
    # its docs keep "block" for errors.
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": (
        f"{reason}. Send your whole reply again {step}. T3 shows the turn's last message as its reply, so the "
        "resent reply has to stand on its own. Add no note about the change.")}}))

main()
