"""Whether a prompt, or a reply option's text, is a literal push go: a short request to push
that says it dismisses an approval, matched whole, as merge_go.py is for a merge.
push-gate.py takes a push that dismisses an approval on one that names each PR it dismisses.

A go's whole shape is built as merge_go.LITERAL_GO is, from fixed lists so no free words
fit: merge_go's OPENER, then push steps, each a verb with its PRs (merge_go.REFS), it, or
the stack, and a branch it goes onto, then last the dismissal of whose approval: "push
#6119 (dismisses the teammate's approval)", "ok, restack and push #6091, dismissing …",
never "push #6119 tomorrow (dismisses …)" or "push #6119 is risky, it dismisses …". The
dismissal may name the PRs whose approval goes, each with its #: "push all five PRs,
dismissing the teammate's approvals on #6179 and #6213". Later steps may follow it
(AFTER). plain_go reads the same request
without the dismissal, which push-gate.py takes only right after a reply that shows a
stop:push option that is a go for the same dismissals."""
import re
from typing import NamedTuple

import merge_go

# A count of PRs names none of them: "all five PRs", "both PRs".
COUNTED = r"(?:all(?: the)?(?: (?:\d{1,2}|two|three|four|five|six|seven|eight|nine|ten))?|both|the) prs"
VERB = r"(?:force(?:-|\s+)?push|push|restack|re-stack|rebase|sync|submit)"
COUNTS = {"both": 2, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
COUNT = re.compile(rf"\b{VERB}\s+(?:all\s+(?:the\s+)?)?({'|'.join(COUNTS)}|\d{{1,2}}(?=\s+prs\b))\b", re.I)


def counted(push):
    """Each count of PRs push steps say, "both" alone included: "push both", "all five PRs"."""
    return [COUNTS.get(word.lower()) or int(word) for word in COUNT.findall(push)]


# The branch a push goes onto, which it doesn't push: "onto develop", "restacked on develop".
BASE = r"\s+(?:(?:restacked|rebased)\s+(?:on|onto|on top of)|onto|on top of)\s+`?[\w./-]+`?"
STEP = (rf"(?<![\w-])(?P<verb>{VERB})(?![\w-])"
        rf"(?:\s+(?:it|them|both|the (?:stack|branch)|{COUNTED}|{merge_go.REFS}))?(?:{BASE})?")
STEPS = re.compile(STEP, re.I)
STEP = STEP.replace("?P<verb>", "?:")  # PUSH repeats it, and a group name can't repeat
# Whose approval: logins and words, a login may hold a digit (reviewer2) but no word is a PR
# (PR 6215, pr6215, #6215), and a count is at most two digits ("2 approvals").
WHOSE = r"(?:(?:the|their|its|both)\s+)?(?:(?:(?!pr\W?\d)[A-Za-z@][\w.@-]*|\d{1,2})(?:'s)?,?\s+(?:and\s+)?){0,5}"
# The PRs whose approval goes, each with its #, so no count reads as one: "on #6179 and #6213".
DREF = rf"(?:(?:[\w.-]+/)?[\w.-]+#\d+|{merge_go.REPO}\s+#\d+|#\d+)"
DREFS = rf"(?:prs?\s+)?{DREF}(?:(?:\s*[,&]\s*|,?\s+and\s+){DREF})*"
ON = rf"(?:\s+(?:on|of|for)\s+(?P<dismissed>{DREFS}))?"
DISMISSAL = (rf"(?:\s*\(\s*dismiss(?:es|ing)?\s+{WHOSE}approvals?{ON}\s*\)"
             rf"|(?:,\s*(?:it\s+|which\s+)?|,?\s+and\s+)dismiss(?:es|ing)?\s+{WHOSE}approvals?{ON.replace('dismissed', 'listed')})")
# Later steps may follow the dismissal, as the user's cards write them: "push #6203 (dismisses
# the teammate's approval), then post 3 replies", "…, post the new body and the reply", or
# "…. Then the reviewer re-reviews, and I merge once the gate allows it". They open on "then"
# or a step verb, never on a condition ("…, after I rerun the tests" waits, so it's no go), and
# hold no push verb, question, line break, or word that holds or cancels, so "…, post the reply
# and skip the push", "…, then don't do it yet", and "…, then only do so if CI passes" aren't
# one; a condition on a later step, as
# "I merge once the gate allows it", is. The go
# is read from the push and its dismissal alone, so a PR a later step names counts for nothing.
# card-check's message lists the verbs, so its rewrite of a refused option passes the first time.
AFTER_VERBS = ("post", "reply", "answer", "resolve", "comment", "re-request", "re-verify", "verify", "watch", "re-run",
               "run", "update")
AFTER = (rf"(?P<after>(?:\s*[,;.]\s*|,?\s+and\s+)(?:and\s+)?"
         rf"(?:then|{'|'.join(verb.replace('re-', 're-?') for verb in AFTER_VERBS)})\b[^\n]*)")
LATER_REFUSAL = re.compile(rf"\?|(?<![\w-]){VERB}(?![\w-])|\b(?:\w+n't|dont|wont|cant|shouldnt|do not|never|not|no|"
                           r"without|avoid|unless|wait|hold|stop|skip|cancel|before|until|later|instead|only|"
                           r"do(?:ing)? (?:so|it|that))\b", re.I)
PUSH = rf"(?:yes:\s*)?{merge_go.OPENER}(?P<push>{STEP}(?:(?:,\s*|,?\s+and\s+(?:then\s+)?){STEP})*)"
GO = re.compile(rf"{PUSH}{DISMISSAL}(?:{AFTER})?[.!]?", re.I)
PLAIN = re.compile(rf"{PUSH}(?:{AFTER})?[.!]?", re.I)
# A request with any of these may refuse, wait, ask, or only describe what the push would do,
# so it's no go: a question opens with its verb or asks word even without its ?.
REFUSAL = re.compile(r"\?|\b(?:\w+n't|\w+'ll|dont|wont|cant|shouldnt|do not|never|not|no|without|avoid|unless|if|until|"
                     r"wait|hold|stop|after|once|when|whenever|before|whether|later|will|would|could|might|shall)\b|^\W*(?:is|are|was|were|will|"
                     r"would|could|can|should|shall|does|do|did|has|have|had|may|might|must|why|what|how|where|"
                     r"which|who)\b", re.I)


class Go(NamedTuple):
    push: str  # the push steps, before the dismissal
    dismissed: str  # the PRs the dismissal names, or ""


def read(pattern, text):
    """pattern's whole match of text when its push and dismissal, the text before any later
    steps (AFTER), are at most 200 characters and refuse nothing, and its later steps push
    nothing and ask nothing; else None."""
    text = text.strip().replace("’", "'")
    found = pattern.fullmatch(text)
    after = found and found.group("after") or ""
    head = text[:len(text) - len(after)] if after else text
    return found if found and len(head) <= 200 and not REFUSAL.search(head) and not LATER_REFUSAL.search(after) else None


def literal_go(text):
    """text's Go when it is a short typed request to push that says it dismisses an
    approval, else None."""
    found = read(GO, text)
    return Go(found.group("push"), found.group("dismissed") or found.group("listed") or "") if found else None


def plain_go(text):
    """The push steps of text when it is literal_go's request without the dismissal, and a
    step's verb is push or submit, else None: a typed "rebase the stack" may mean only the
    local rebase, and "rebase #6119 onto push-fixes" pushes nothing."""
    found = read(PLAIN, text)
    verbs = [step.group("verb").lower() for step in STEPS.finditer(found.group("push"))] if found else []
    return found.group("push") if any(verb.endswith("push") or verb == "submit" for verb in verbs) else None
