"""The user's latest prompt in a hook's session, and the reply it answers, for the gates
that take a go from it: merge-gate.py and push-gate.py. Only the user's own latest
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


def pick(reply, prompt, chips=None):
    """(key, option, read): the key the user's prompt answers with (turn_block.prompt_key) or
    None, the option of reply it picks (turn_block.picked) or None, and the text it was read
    from. A bare key reads as typed, PR chips dropped, so "a [chip]" stays the key "a". Any
    other prompt reads with every chip in it (chips, transcripts.Exchange.chips), so "`a` →
    merge [chip #205]" echoes "merge #205", and "`a` → merge #12 [chip #13]" echoes nothing. A
    prompt with a chip and a separator after its key (→, :, ), or >) is an echo, never a bare
    key, so "`a` → [chip #13]" and "`a`→ [chip #13]", bare keys once their chip drops, pick
    nothing."""
    bare = turn_block.PICK.fullmatch(prompt) and not (chips and re.search(r"[→:)>]", prompt))
    read = prompt if bare else chips or prompt
    key = turn_block.prompt_key(read)
    return key, turn_block.picked(reply, read) if key else None, read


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


def letter_miss(reply, key, subject="your reply before it", prompt=None):
    """Why the key picks no option of the reply, which subject names; prompt, when given, is
    the user's, which may echo an option's line (turn_block.echoes)."""
    if reply is None:
        return ("no reply of yours came before it, or one with only its turn block offered options the card "
                "above it doesn't")
    try:
        offered = turn_block.options(reply)
    except turn_block.Malformed as error:
        return f"{subject} has no valid turn block ({error})"
    option = next((option for option in offered if option.key == key), None)
    if option is None:
        return f"{subject} offers no option {key}"
    if not turn_block.shows(reply, option):
        return (f'{subject} doesn\'t show option {key}\'s text "{option.text}" on its own line, as '
                f'"- `{key}` → {option.text}", where the user sees it: offer it again that way')
    if prompt is not None and not turn_block.PICK.fullmatch(prompt) and not turn_block.echoes(prompt, option):
        return (f'it repeats option {key}\'s key, but not its line: an echo picks only with the option\'s exact text, '
                f'"{option.text}", and nothing more')
    return ("the gate can't be sure your reply's turn block was hidden: it has raw HTML that can hide it, "
            "such as an open <title>, a comment, or a line that starts an HTML block and has no blank line after it, "
            "or a fence line it can't place")
