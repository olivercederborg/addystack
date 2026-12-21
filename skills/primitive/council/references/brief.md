# The brief

One brief, identical for every seat. Seats anchor on whatever the brief leans toward, so
it carries only what the user said and what anyone could check.

## Template

```markdown
Council <slug> · seat <SEAT>

You are a seat: answer this brief yourself, and start no council and no other agent.
You are one of <N> independent members on different model providers, answering the same
brief. You won't see the others' work. <Access, from references/kinds.md.> Write your
answer to <folder>/<SEAT>.md. Timebox: <minutes>. If the API goes quiet, retry once,
then write what you have.

## The user's words (verbatim)
<Every message that asks for or shapes this council, quoted exactly, with its date. Say
when a quote is a translation, a transcript, or an excerpt.>

## Facts and pointers
<What exists and where to read it: paths, URLs, commits, versions, the environment.
Statements anyone could check, with no word that grades them.>

## Constraints
<The user's own constraints only, each quoted or traced to their words. With none,
ask each seat to state the criteria it uses.>

## What to hand back
<The deliverable the user's words ask for: its form, its length, the questions to
answer. Ask for the reasoning, and for each claim its source (a URL, or a local file
or command, with a date) or that it is the seat's own judgment.>
```

`<folder>` is the round's folder. Save each seat's copy as `brief-<SEAT>.md`, replacing
only `<SEAT>`. Diff two copies before seating; any other difference is a bug.

## What stays out

The brief has no field for the convener. Unless the user's own words ask for it, it
holds none of these:

- a direction, a preference, a hypothesis, or the answer you expect;
- an example, a starter design, or a sketch to react to;
- options ranked, or a list of options that leaves one out;
- a fact shown in full for one option and in part for its peers;
- a grading word on a fact ("the clean option", "the legacy hack");
- a deliverable that asks for more than the user did, such as an extra section or a
  setting to pick;
- one seat's answer, or a model's opinion of a model.

What the user asked for goes in as their words: "inspired by X" quotes them, and X is a
pointer.

## Bias check

Start it on a model other than yours, read-only apart from `bias-check.md`, with this
task:

> You are a council's bias checker: do this check yourself, and start no council and no
> other agent. Read `<folder>/brief.md`. A council of independent models will answer
> it, and it may hold only the user's words verbatim, facts and pointers, the user's
> constraints, and the deliverable. List every line that steers the answer: an opinion, a suggested
> answer, an example or option the user didn't ask for, a grading or ranking word, a
> fact chosen or framed to favor one option, a deliverable that presumes an answer, and
> any fact a member would need but can't find from the brief. Quote each line and give
> its fix. If you find none, say "no steering found". Write your list to
> `<folder>/bias-check.md`. Don't edit the brief.

Apply every fix to `brief.md` before seating. When one doesn't apply, add a line under it
in `bias-check.md` saying why.
