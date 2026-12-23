# Copy of skills/primitive/addystack/hooks/turn_block.py, written by scripts/sync-copies.py: edit the source, then run the script.
"""Parses the turn block every final reply ends with: `<!-- turn {json} -->`, the
reply's state, what it needs from the user, and its Next options with each one's class.
An optional `standing` list, in the same item shape, holds the user's items still open
from earlier replies that don't block this turn's next step; ids are unique across both
lists, and nothing that reads attention or a stop counts it.

Hooks used to read the reply's English with regexes to decide whether option `a` was
routine, or whether a prompt asked for a merge. The stakes are the user's typing: they
answered a bare `a` 1,636 times in October 2026 (36.7% of their typed messages), and 66% of
1,726 `a` picks since Sep 28 were routine. A typed block makes "is `a` a stop?" and "did
they pick a merge?" lookups instead of guesses. The block is prefrontal-turns' base, which
Prefrontal reads, plus addystack's extensions, which the kit's references/turn-block.md
spells out, or the Turn block section of the user's reply rules file when they keep one.

The block is an HTML comment so the user never sees it: T3 Code renders markdown through
rehype-raw, then rehype-sanitize, which drops comment nodes, and an unclosed `<!--` while
the reply streams is a comment to the end of input. So the body can't hold `-->` or
`--!>`, either of which ends the comment early and shows the rest.

It must be the last non-whitespace text of the reply, outside any code block, and the
only one there: a block in a code block or a code span is an example, and a second one
outside makes the reply Malformed. It starts at column 0 of its own line, which per
CommonMark 0.31.2 puts it at the top level, since `<!--` starts an HTML block that
interrupts a paragraph.

The gates that take a key as a go (merge-gate.py, unwatch-gate.py) don't read
the block: a key picks the text of the one line the user sees offering it (option_line), as
"- `a` → merge #12", so a block that is missing, malformed, or says something else can't
change what a key means. From Dec 2 to 9, 2026 they and the since removed push-gate, which
read it, refused the user's key 26 times; 12 of those keys meant a go the card's line showed,
half over a block that was missing, broken, or listed no options. A line counts only when the user surely sees it: outside fenced code and
`<details>` folds (shown_lines), not in a quote, and below no raw HTML other than a fold's
tags or plain formatting tags (HIDES), which may hide what follows; a fence line a line
reader can't place (scan) refuses every line. Two lines offering one key give no pick.
`in_fence` is the fence reader check_examples.py shares."""
from __future__ import annotations

import json, re
from dataclasses import dataclass
from typing import Literal, get_args

MARK = "<!-- turn "

State = Literal["stop", "done", "running"]
Kind = Literal["decide", "review", "do"]
Class = Literal["routine", "decision", "stop:merge", "stop:push", "stop:post", "stop:prod", "stop:credential"]

# A fence opens with 3+ backticks or tildes after 0-3 spaces; a backtick fence's info string
# has no backtick.
OPENER = re.compile(r"( {0,3})(`{3,}(?=[^`]*$)|~{3,})")
# A fence marker after any indent and container prefixes ("- ", "1. ", "> ").
MARKER = re.compile(r"([ \t>]*(?:(?:[-+*]|\d{1,9}[.)])[ \t>]*)*)(?:`{3}|~{3})")
OPENS_FOLD = re.compile(r"<details(?=[\t\f />]|$)", re.I)
# A URI autolink (CommonMark 0.31.2 §6.5), which is a link, not a tag.
AUTOLINK = r"<[A-Za-z][A-Za-z0-9+.-]{1,31}:[^\x00-\x20<>`\x7f]*>"
# Inline tags that format text and hide none of it, such as the reviewer-reply disclosure's.
PLAIN = r"</?(?:sub|sup|br|wbr|b|i|em|strong|code|kbd|s|del|ins|mark|small)\s*/?>"
# Raw HTML that may hide what follows it: a comment, or any `<!` or `<?`, or a tag other than
# a fold's own, `<details>`, `<details open>`, and `<summary>`, or a PLAIN one, each with no
# other attributes. A line reader can't tell what it hides, so no key line at or below it picks.
HIDES = re.compile(rf"<(?!{AUTOLINK[1:]})(?!/?(?:details|summary)>|details open>|{PLAIN[1:]})(?=[!?/A-Za-z])", re.I)
CARRIER = re.compile(r"<!--\s*turn\b")
TICKS = re.compile(r"`+")
BLOCK = re.compile(r"<!--\s*turn\b\s*(.*?)\s*-->\s*\Z", re.S)
WORD = re.compile(r"[^\W\d_]{3}")
# Exactly what JS trim() drops: ECMAScript WhiteSpace and LineTerminator.
JS_SPACE = ("\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
            "\u2028\u2029\u202f\u205f\u3000\ufeff")


@dataclass(frozen=True)
class Need:
    id: int  # >= 1, unique; the number the visible Needs you list gives it
    kind: Kind
    name: str  # 1-80 characters, with a word of 3+ letters


@dataclass(frozen=True)
class Option:
    key: str  # "a", "b", "c", in order
    cls: Class  # "class" in the JSON
    text: str  # 1-400 characters


@dataclass(frozen=True)
class Turn:
    state: State
    needs: tuple[Need, ...]
    options: tuple[Option, ...]
    eta: str | None  # running only, and only when measured
    elapsed: str | None  # running only
    project: str | None = None  # 1-40 characters; threads that share it group into one row
    # Items still open from earlier replies that don't block this turn's next step. They
    # never count as needing the user: attention reads needs only.
    standing: tuple[Need, ...] = ()

    @property
    def recommended(self) -> Option | None:
        return self.options[0] if self.options else None

    @property
    def items(self) -> tuple[Need, ...]:
        """Every user item the reply lists, needs then standing, for naming an id."""
        return self.needs + self.standing


class Malformed(ValueError):
    """A reply with no valid turn block. str(error) is the reason, one line, such as 'no
    turn block at the end of the reply' or 'options[1].class "merge" is not one of …'."""


def in_fence(lines):
    """For each line, whether it's in a code block, its fences included, read as top-level
    lines by CommonMark's fence rules. An unclosed fence runs to the end, as Markdown
    renders it."""
    return scan(lines)[0]


def scan(lines):
    """in_fence's marks for lines, and whether a line reader can place every fence line:
    False when a fence marker sits after a list marker or `>`, or indented 4+ or by a tab,
    where a container may hold it, or a line left of an indented opener may end the list
    item that holds the fence."""
    marks, sure, fence, indent = [], True, None, 0
    for line in lines:
        if fence:
            marks.append(True)
            sure = sure and not line[:indent].strip(" \t")
            if re.match(rf" {{0,3}}{re.escape(fence[0])}{{{len(fence)},}}[ \t]*$", line):
                fence = None
            continue
        marker, opener = MARKER.match(line), OPENER.match(line)
        if marker and (marker.group(1).strip(" ") or len(marker.group(1)) > 3):
            sure = False
        marks.append(bool(opener))
        if opener:
            indent, fence = len(opener.group(1)), opener.group(2)
    return marks, sure


def carriers(line):
    """Where blocks start on a line outside code blocks, skipping code spans, as Markdown
    reads them left to right: a run of backticks opens a span that the next run of the same
    length closes, and a `<!--` that comes first is a comment, backticks and all."""
    found, at = [], 0
    while True:
        carrier, ticks = CARRIER.search(line, at), TICKS.search(line, at)
        if carrier and (not ticks or carrier.start() < ticks.start()):
            found.append(carrier.start())
            at = carrier.end()
        elif not ticks:
            return found
        else:
            close = re.compile(f"(?<!`){ticks.group()}(?!`)").search(line, ticks.end())
            at = close.end() if close else ticks.end()


def show(value):
    """A value as one short line of JSON, for a reason."""
    text = json.dumps(value)
    return text if len(text) <= 40 else text[:37] + "..."


def unique(pairs):
    found = {}
    for key, value in pairs:
        if key in found:
            raise Malformed(f"field {show(key)} appears twice")
        found[key] = value
    return found


def constant(name):
    raise Malformed(f"not JSON: {name}")


def lines_ended(text):
    """text as the renderer reads its lines: one leading byte-order mark dropped, and
    CommonMark's other line endings, CRLF and a lone CR, as LF."""
    return text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")


def block_body(reply):
    """The JSON text of the reply's one turn block; raises Malformed."""
    return located(reply)[1].group(1)


def before_block(reply):
    """The reply's text before its turn block, line endings as lines_ended writes them: what
    the user sees above it. Raises Malformed."""
    text, block = located(reply)
    return text[:block.start()]


# What surely renders nothing above a block, under CommonMark's rules, and nothing else: a
# comment alone on its lines (`<!-->` and `<!--->` are text-ending forms, so not those), a
# link reference definition whose destination and title are well formed, and space, a
# byte-order mark or a zero-width character. Anything in doubt counts as text.
UNSEEN = re.compile(r"^ {0,3}<!--(?!-?>)(?:(?!-->).)*-->[ \t]*$"
                    r"|^ {0,3}\[[^\]\n]+\]:[ \t]*(?:<[^<>\n]*>|[^\s<]\S*)"
                    r"(?:[ \t]+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\)))?[ \t]*$"
                    r"|[\u200b-\u200d\u2060" + JS_SPACE + "]", re.S | re.M)


def quiet(reply):
    """Whether the reply is its turn block alone, as a quiet wake's is: the user sees none of
    it, so the card on screen is still the reply above it. Text that renders nothing, as
    UNSEEN finds it, counts as none."""
    try:
        return not UNSEEN.sub("", before_block(reply))
    except Malformed:
        return False


def block_starts(reply):
    """Where turn blocks start in reply, as lines_ended writes it, outside code."""
    starts, offset = [], 0
    lines = reply.split("\n")
    for line, fenced in zip(lines, in_fence(lines)):
        if not fenced:
            starts += [offset + at for at in carriers(line)]
        offset += len(line) + 1
    return starts


def located(reply):
    """(lines_ended(reply), the BLOCK match of its one turn block); raises Malformed."""
    if not isinstance(reply, str):
        raise Malformed("no turn block at the end of the reply")
    reply = lines_ended(reply)
    starts = block_starts(reply)
    if not starts:
        raise Malformed("no turn block at the end of the reply")
    if len(starts) > 1:
        raise Malformed("more than one turn block")
    # Any indent or text before it puts it in a container or a paragraph: an example.
    if starts[0] and reply[starts[0] - 1] != "\n":
        raise Malformed("the turn block must start at the beginning of its own line")
    block = BLOCK.match(reply, starts[0])
    if not block:
        closed = "-->" in reply[starts[0]:]
        raise Malformed("the turn block is not the last thing in the reply" if closed
                        else "the turn block is not closed with -->")
    if "-->" in block.group(1) or "--!>" in block.group(1):
        raise Malformed("the turn block holds --> or --!>, which ends the comment early")
    return reply, block


def read_fields(value, where, required, optional=()):
    """value as a dict holding every required field and no unknown one; a field may be in both."""
    if not isinstance(value, dict):
        raise Malformed(f"{where or 'the turn block'} is not a JSON object")
    prefix = f"{where}." if where else ""
    for key in value:
        if key not in (*required, *optional):
            raise Malformed(f"unknown field {show(prefix + key)}")
    for key in required:
        if key not in value:
            raise Malformed(f"missing field {show(prefix + key)}")
    return value


def one_of(value, allowed, where):
    if value not in allowed:  # list and dict values compare unequal to every string
        raise Malformed(f"{where} {show(value)} is not one of {', '.join(allowed)}")
    return value


def read_text(value, where, longest, rule=None):
    if not isinstance(value, str) or not value.strip() or len(value) > longest or (rule and not rule.search(value)):
        extra = " with a word of 3+ letters" if rule else ""
        raise Malformed(f"{where} must be text of 1-{longest} characters{extra}")
    return value


def read_list(value, where):
    if not isinstance(value, list):
        raise Malformed(f"{where} is not a list")
    return value


def read_need(value, at, ids, field="needs"):
    """An item of field, needs or standing; ids maps each id read so far to its list, since
    an id is unique across both."""
    where = f"{field}[{at}]"
    value = read_fields(value, where, ("id", "kind", "name"))
    number = value["id"]
    if type(number) is not int or number < 1:
        raise Malformed(f"{where}.id {show(number)} is not a whole number of 1 or more")
    if number in ids:
        earlier = "an earlier need" if ids[number] == "needs" else "an earlier standing item"
        raise Malformed(f"{where}.id {number} repeats {earlier}")
    ids[number] = field
    return Need(number, one_of(value["kind"], get_args(Kind), f"{where}.kind"),
                read_text(value["name"], f"{where}.name", 80, WORD))


def read_option(value, at):
    where = f"options[{at}]"
    value = read_fields(value, where, ("key", "class", "text"))
    if value["key"] != "abc"[at]:
        raise Malformed(f"{where}.key {show(value['key'])} should be \"{'abc'[at]}\"")
    return Option(value["key"], one_of(value["class"], get_args(Class), f"{where}.class"),
                  read_text(value["text"], f"{where}.text", 400))


def load(reply):
    """The reply's turn block's JSON value; raises Malformed with the reason."""
    body = block_body(reply)
    try:
        return json.loads(body, object_pairs_hook=unique, parse_constant=constant)
    except Malformed:
        raise
    except (ValueError, RecursionError) as error:  # Python 3.9 recurses on deep nesting
        raise Malformed(f"not JSON: {' '.join(str(error).split())}") from None


def read_options(value):
    """value's options list, checked as parse checks it; a missing one is ()."""
    listed = read_list(value.get("options", []), "options")
    if len(listed) > 3:
        raise Malformed(f"options has {len(listed)} items, at most 3")
    return tuple(read_option(item, at) for at, item in enumerate(listed))


def options(reply: str) -> tuple[Option, ...]:
    """The reply's turn block's options, for a reader that needs only them, as the gates
    that take a pick as a go do: the block's place, its JSON, and its options list are
    checked as parse checks them, and no other field is read. In the two weeks to Nov 26,
    2026, 432 of 9,094 blocks failed parse, 418 of them only on a field no gate reads,
    mostly a standing name over 80 characters or a missing needs, and a pick of one read
    as no pick. Raises Malformed with the reason."""
    value = load(reply)
    if not isinstance(value, dict):
        raise Malformed("the turn block is not a JSON object")
    return read_options(value)


def parse(reply: str) -> Turn:
    """The reply's turn block as a Turn; raises Malformed with the reason."""
    value = load(reply)
    # A missing list reads as [] on running and done, where [] is the only valid options and
    # done's only valid needs. A stop still names both, since merge-gate reads its picks from
    # them and a forgotten list there goes back. An explicit null is still not a list.
    lists = () if isinstance(value, dict) and value.get("state") in ("running", "done") else ("needs", "options")
    value = read_fields(value, "", ("state", *lists), ("needs", "options", "eta", "elapsed", "project", "standing"))
    state = one_of(value["state"], get_args(State), "state")
    ids = {}
    needs = tuple(read_need(item, at, ids) for at, item in enumerate(read_list(value.get("needs", []), "needs")))
    standing = tuple(read_need(item, at, ids, "standing")
                     for at, item in enumerate(read_list(value.get("standing", []), "standing")))
    options = read_options(value)
    # eta stays optional, as in prefrontal-turns, since only a measured one helps the user.
    if state == "running" and "elapsed" not in value:
        raise Malformed("state running needs elapsed")
    for field in ("eta", "elapsed"):
        if state != "running" and field in value:
            raise Malformed(f"state {state} carries {field}")
        if field in value:
            read_text(value[field], field, 40)
    if "project" in value:
        read_text(value["project"], "project", 40)
    if state == "running" and options:
        raise Malformed("state running carries options")
    if state == "done" and (options or needs):
        raise Malformed(f"state done carries {'options' if options else 'needs'}")
    # standing is allowed with every state, and alone it doesn't make a stop.
    if state == "stop" and not (options or needs):
        raise Malformed("state stop has no options or needs")
    return Turn(state, needs, options, value.get("eta"), value.get("elapsed"), value.get("project"), standing)


def key_pattern(key, text):
    """The pattern of a line that offers option key with text, key and text as patterns, as
    the views write it, "- **`a` → text** · *recommended*" or "- `b` → text", or with the key
    in the other spellings cards use, "- **a**: text", "- **a)** text", "- **a**) text", or
    "- `a`: text": the key, plain, bold, or in code, then →, a colon, or a parenthesis. On Nov
    30 and Dec 1, 2026 a gate refused four picks over such a key. Its marker is one that
    always interrupts a paragraph, so a definition's title above it can't swallow it: a
    bullet or 1., not 2. (CommonMark §5.2), indented under 4 spaces, past which it's code, with
    one space after it, since five make the item's text indented code. Its
    quote prefix reads each space once: written as
    `(?: {0,3}> ?)* {0,3}`, a space could sit on either side of a marker, and a line opening
    with 40 markers backtracked past a gate's 60 s timeout (#206 review)."""
    return rf"^ {{0,3}}(?:> {{0,4}})*(?:[-+*]|1[.)]) {offered(key, text)}[ \t]*$"


def offered(key, text):
    """An option's line past its list marker, with key and text as patterns: the key in a
    spelling key_pattern lists, then the text and the line's own markup."""
    spelled = rf"(?:\*\*)?(?P<tick>`?){key}(?P=tick)(?:(?: →|:|\))(?:\*\*)?|\*\*(?: →|:|\)))"
    return rf"{spelled} {text}(?:\*\*)?(?: · \*recommended\*)?"


def shown_lines(lines):
    """For each line, whether the user sees it: outside fenced code and any <details> fold
    past its summary line, and after no line that leaves a link's parentheses, a
    definition's title, or a label that starts a line open, since each may run on into text
    the renderer never shows (CommonMark §4.7, §6.3). A fold counts as collapsed, open or
    not: each <details on a line opens one, except that a line starting with <details and
    ending with </details> closes its own, and a line starting with </details> closes one.
    An attribute or a code span can hold either tag, and reading them would need HTML's
    tokenizer."""
    out, folds, title = [], [], False
    for line, fenced in zip(lines, in_fence(lines)):
        out.append(not fenced and not title and not any(folds))
        if fenced:
            continue
        opens = len(OPENS_FOLD.findall(line))
        if re.match(r" {0,3}</details(?=[\t\f />]|$)", line, re.I):
            folds = folds[:-1]
        elif re.match(r" {0,3}<details(?=[\t\f />]|$).*</details>\s*$", line, re.I):  # its own fold closes on it
            opens -= 1
        folds = folds + [True] * max(opens, 0)
        title = title or bool(re.search(r"\]\([^)]*$", line) or re.match(r"[ \t>]*\[[^\]]*$", line)
                              or re.match(r"[ \t>]*\[[^\]]+\]:", line) and (line.count('"') % 2 or line.count("'") % 2
                                                                         or line.count("(") > line.count(")")))
    return out


# A line that offers an option by its key, in key_pattern's grammar, either key's case.
OFFER = re.compile(key_pattern("(?P<key>[abc])", "(?P<text>.+?)"), re.I)
# A line where a key stands as an offer in any spelling cards use, at any indent and in any
# container: "- a. merge #12", "**Next**: `a` merge #12", "| `a` → merge #12 |", or a nested
# or quoted item. The gates count each one outside fenced code, so a second line for a key in
# another shape refuses the pick instead of passing as nothing: they detect loosely and accept
# only the one OFFER line the user surely sees.
# Count a second key even after whitespace, a braille blank or default-ignorable characters.
# Unicode 18 DerivedCoreProperties.txt, Default_Ignorable_Code_Point (not in Python's re).
_KEY_SPACE = (r"\s\u2800\u00ad\u034f\u061c\u115f-\u1160\u17b4-\u17b5\u180b-\u180f\u200b-\u200f"
              r"\u202a-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufff8"
              r"\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff")
KEY = r"(?:\*\*`?(?P<bold>[abc])`?[.):]?\*\*\.?|`(?P<code>[abc])`\.?|(?P<plain>[abc])(?:[.):]|\s+→))"
KEYED = re.compile(rf"[{_KEY_SPACE}>|]*(?:(?:[-+*]|\d{{1,9}}[.)])[{_KEY_SPACE}]+)?"
                   rf"(?:\*\*Next\*\*:?[{_KEY_SPACE}]*)?{KEY}"
                   r"(?:\s*(?:→|:))?\s+(?P<text>\S.*?)(?:\*\*)?(?: · \*recommended\*)?[ \t|]*", re.I)
# A line that may end the item above it: blank, another list item, a comment or fence, or a
# heading. Any other line right below a key line runs on as its text (CommonMark §5.2's lazy
# continuation), as "once CI passes" under "- `a` → merge #12" does.
ENDS_ITEM = re.compile(r"[ \t>]*$| {0,3}(?:> {0,4})*(?:(?:[-+*]|\d{1,9}[.)])(?:[ \t]|$)|<!--|`{3}|~{3}|#{1,6}(?:[ \t]|$))")
SPAN = re.compile(r"(`+)(?!`).*?(?<!`)\1(?!`)")
# A line that starts an HTML block, which runs to the next blank line (CommonMark §4.6): no
# backtick in it starts a code span.
HTML_BLOCK = re.compile(r" {0,3}</?[A-Za-z]")


def hides(line, raw=False):
    """Whether line, outside code, holds raw HTML that may hide what follows it (HIDES). A
    code span holds none, unless the line is raw HTML, or an escaped backtick or a link
    destination may end the span early: then a tag in backticks counts too."""
    return bool(HIDES.search(line if raw or "\\`" in line or "](" in line else SPAN.sub("", line)))


def runs_on(lines, at):
    """Whether the list item that lines[at] opens may hold more than that line: a next line
    that doesn't end it (ENDS_ITEM), or, past blank lines, a line indented deeper than the key
    line, tabs to 4, as a nested list or a second paragraph is (CommonMark §5.2). A sibling
    item at the key line's own indent, as in a list under a numbered step, ends it."""
    if at + 1 == len(lines):
        return False
    if not ENDS_ITEM.match(lines[at + 1]):
        return True
    # Only spaces and tabs count as blank or as indentation (CommonMark §2.1).
    indent = lambda line: len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip(" "))
    return indent(next((line for line in lines[at + 1:] if line.strip(" \t")), "")) > indent(lines[at])


def offers(reply):
    """(key, text, why) for each line of reply outside fenced code where a key stands as an
    offer in any shape (KEYED), in order, the key lowercased and the text without the line's
    markup and with ’ as ': why is None for an OFFER line the user surely sees as the whole
    option, else why not: another shape, in a fold (shown_lines), at or below raw HTML that
    may hide it (hides), in a quote, or in an item that runs on past it (runs_on). None when a
    fence line can't be placed (scan), since then no line is sure."""
    lines = lines_ended(reply).split("\n") if isinstance(reply, str) else []
    if not scan(lines)[1]:
        return None
    found, hidden, html = [], False, False
    for at, (line, fenced, seen) in enumerate(zip(lines, in_fence(lines), shown_lines(lines))):
        html = not fenced and bool(line.strip(" \t")) and (html or bool(HTML_BLOCK.match(line)))
        hidden = hidden or not fenced and hides(line, raw=html)
        offer = None if fenced else OFFER.fullmatch(line)
        keyed = offer or (None if fenced else KEYED.fullmatch(line))
        if not keyed:
            continue
        key = next(group for group in (keyed.groupdict().get(name) for name in ("key", "bold", "code", "plain")) if group)
        why = (f'shows "{line.strip()}", which offers it in a shape the gates don\'t read' if not offer
               else "shows it only where the user may not see it, such as a fold" if not seen
               else "shows it only at or below raw HTML that may hide it, such as a comment or a tag" if hidden
               else "shows it only in a quote, as an earlier card" if line.lstrip(" ").startswith(">")
               else "shows its text running on past its line, which may add to it" if runs_on(lines, at)
               else None)
        found.append((key.lower(), keyed.group("text").strip("`* ").replace("’", "'") if not offer
                      else offer.group("text").replace("’", "'"), why))
    return found


def option_line(reply, key):
    """(text, why): the text of the one line of reply that offers key (offers), or None and
    why not, as words that follow "your reply before it" or "this reply"."""
    found = offers(reply)
    if found is None:
        return None, "has a fence line the gate can't place, after a list marker or `>`, or indented 4+"
    lines = [(text, why) for offered_key, text, why in found if offered_key == key]
    if not lines:
        return None, (f'shows no line for option {key}, as "- `{key}` → <text>", where the user sees it: '
                      "offer it again that way")
    if len(lines) > 1:
        return None, f"shows {len(lines)} lines for option {key}, so the gate can't tell which the user picked"
    text, why = lines[0]
    return (None, why) if why else (text, None)
