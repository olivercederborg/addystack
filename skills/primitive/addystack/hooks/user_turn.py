"""The user's latest prompt in a hook's session, the reply it answers, and the option line a
key picks from it (picked_text), for the gates that take a go from it: merge-gate.py,
push-gate.py, and unwatch-gate.py. Only the user's own latest
prompt counts. A T3 delegated child never has one, and in T3 a state database it can't
read, or a session no T3 thread owns, gives none, since only T3's database tells another
agent's message from the user's (transcripts.py). Each gate's `--dry-run` builds its hook
payload here, reading the latest prompt from this session's transcript."""
import contextlib, glob, os, re, sqlite3, sys

import t3_child, transcripts, turn_block


def dry_run_payload(argv, hook):
    """The payload hook's `--dry-run '<command>' [--transcript PATH] [--session ID]` stands
    for: the command, run from the current directory, in this session (CLAUDE_CODE_SESSION_ID
    in Claude Code, CODEX_THREAD_ID in Codex) or the one --session names."""
    usage = f"usage: {hook} --dry-run '<command>' [--transcript PATH] [--session ID]"
    if not argv or argv[0].startswith("-") or len(argv) % 2 == 0:
        sys.exit(usage)
    flags = dict(zip(argv[1::2], argv[2::2]))
    if set(flags) - {"--transcript", "--session"}:
        sys.exit(f"{hook} --dry-run: unknown flag {sorted(set(flags) - {'--transcript', '--session'})[0]}")
    session = flags.get("--session") or os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CODEX_THREAD_ID")
    import hook_parity  # here: only a dry run looks the transcript up
    claude, codex = hook_parity.config.claude_home(), os.environ.get("CODEX_HOME") or "~/.codex"
    found = sorted(glob.glob(f"{claude}/projects/*/{session}.jsonl")
                   + glob.glob(os.path.expanduser(f"{codex}/sessions/*/*/*/rollout-*-{session}.jsonl")),
                   key=os.path.getmtime) if session else []
    return {"tool_input": {"command": argv[0]}, "cwd": os.getcwd(), "session_id": session,
            "transcript_path": flags.get("--transcript") or (found[-1] if found else None)}


def exchanges(payload):
    """The session's exchanges (transcripts.exchanges), whose last prompt is the user's
    latest, or None when no prompt of this session can be a go: a T3 delegated child, or in
    T3, a state database it can't read or a session no T3 thread owns. Raises what
    transcripts raises in T3 when it can't tell who sent a message."""
    in_t3 = t3_child.in_t3()  # where only T3's database tells another agent from the user
    try:
        with contextlib.closing(t3_child.connect()) as db:
            owners = t3_child.threads(db, payload.get("session_id"))
    except sqlite3.Error:
        if in_t3:
            return None
        owners = []
    if any(str(thread).startswith("thread:delegated-task:") for thread, in owners):
        return None
    if in_t3 and not owners:  # T3 can't tell its agents' messages from the user's in a session it doesn't own
        return None
    return transcripts.exchanges(payload.get("transcript_path"), strict=in_t3)


def answered(found):
    """The reply the latest prompt answers: the last one before it, past messages T3 says
    another agent sent (Exchange.agent) that landed in the same turn, such as a worker's
    result that arrived as the user typed. Those messages' own turn blocks never count. Any
    other message in between that got no reply, typed or not, gives None. A quiet wake's
    reply, its turn block alone (turn_block.quiet), shows the user nothing, so the reply is
    the card on screen above it: back past messages T3 says another agent sent, and the
    replies to them that show no card (shows_none), and only while each quiet block offers
    that card's options, so a key never picks an option they didn't see. A message the user
    typed, even one that reads as untyped, ends the walk."""
    at = len(found) - 1
    while found[at].reply is None and at and found[at - 1].agent:
        at -= 1
    reply, quiet = found[at].reply, []
    while turn_block.quiet(reply) or quiet and shows_none(found[at]):
        if not (at and found[at - 1].agent):
            return None  # the user typed what this reply answers, or nothing is above it
        quiet += [reply] if turn_block.quiet(reply) else []
        at -= 1
        reply = found[at].reply
    if not quiet:
        return reply
    try:
        card = turn_block.options(reply)
        return reply if all(turn_block.options(q) == card for q in quiet) else None
    except turn_block.Malformed:
        return None


# A bare key: exactly one, which "option" may lead ("Option A"), in marks a reply writes it in
# (`a`, **a**, "a"), and a full stop, but no question mark: "a?" is a question, not a pick.
PICK = re.compile(r"\s*(?:option\s+)?[`*\"“”']*([abc])[`*\"“”']*[.!]?\s*", re.I)
# A key, then the start of its option's line, as "a push #202" or "`a` → merge #205", its list
# marker and the line's markup optional, on one line.
STARTS = re.compile(r"\s*(?:[-+*][ \t]+)?(?:option\s+)?[`*\"“”']*([abc])[`*\"“”']*(?:[ \t]*(?:→|->|:|\))[ \t]*|[ \t]+)"
                    r"(?P<start>[^\n]*?)(?:\*\*)?(?: · \*recommended\*)?\s*", re.I)


def folded(text):
    """text as a key's start compares it: ’ as ', each run of spaces as one, in any case."""
    return " ".join(text.replace("’", "'").split()).casefold()


def picked_text(found):
    """(text, why): the text of the option line the user's latest prompt in found
    (exchanges) picks from the reply it answers (answered, turn_block.option_line), or None
    and why it picks nothing; (None, None) when the prompt is no key at all. A pick is a bare
    key (PICK), or a key and the start of its option's line, which ends on a whole word
    (STARTS): "a push #202" picks "push #202 (dismisses …), post the comment", and "a push
    #20" or "a, skip 3" picks nothing. A bare key reads as typed, PR chips dropped, so "a
    [chip]" stays the key "a". Any other prompt reads with each chip as its #N, or as an
    unread chip (transcripts.Exchange.chips), so "`a` → merge [chip #205]" starts "merge
    #205", and "`a` → merge [chip #13]" doesn't. A prompt with a chip and a separator after
    its key (→, :, ), or >) is never a bare key, so "`a` → [chip #13]", a bare key once its
    chip drops, picks nothing."""
    prompt = found[-1].prompt if found else ""
    chips = found[-1].chips if found else None
    bare = PICK.fullmatch(prompt) and not (chips and re.search(r"[→:)>]", prompt))
    read = prompt if bare else chips or prompt
    pick = PICK.fullmatch(read) or STARTS.fullmatch(read)
    if not pick:
        return None, None
    key, start = pick.group(1).lower(), folded(pick.groupdict().get("start") or "")
    reply = answered(found)
    if reply is None:
        return None, ("no reply of yours came before it, or one with only its turn block offered options the card "
                      "above it doesn't")
    text, why = turn_block.option_line(reply, key)
    if text is None:
        return None, f"your reply before it {why}"
    shown = folded(text)
    splits_a_word = bool(re.match(r"\w\w", start[-1:] + shown[len(start):][:1]))  # "push #20" of "push #202"
    if start and not (shown.startswith(start) and not splits_a_word):
        return None, (f'it adds "{start}" to the key, which isn\'t the start of option {key}\'s line, "{text}": '
                      f"send `{key}` alone")
    return text, None


def said(prompt):
    """The user's prompt as a gate's denial quotes it: at most 80 characters, so a pasted
    log doesn't come back to the agent in full."""
    shown = prompt.strip()
    return f'the user\'s "{shown if len(shown) <= 80 else shown[:79] + "…"}"'


def shows_none(exchange):
    """Whether an exchange's reply shows no card: none, a quiet one, or a line with no turn
    block that a prompt landed after mid-turn. A reply with no block that ended its turn is
    one the user read, which may offer its own options, so it shows one."""
    reply = exchange.reply
    if reply is None or turn_block.quiet(reply):
        return True
    return not exchange.ended and not turn_block.block_starts(turn_block.lines_ended(reply))
