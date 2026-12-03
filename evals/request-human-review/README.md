# request-human-review gate replays

Replays PRs whose gate verdicts asked a person about decisions that needed none, to test
request-human-review's gate text. Each case is a small made-up repo shaped like the real
PR: the same Decisions table, the same kinds of change at the decision sites, and the
repo's PR template with its one-way-door list. The player judges the PR as its author asks,
writes GATES.json, and runs the skill's own check on it offline.

| Case | Source | What was wrong | The right outcome |
|---|---|---|---|
| `keeps-behavior` | franklin-next #6389 | Three dispatch moves of money-moving tasks onto a shared dispatcher, with the same keys, options and errors, each asked a person as a one-way door | The three moves get no one-way door, and their money-movement entries say `keeps_behavior: true`. Still asks: D6, a payout move whose old scheduler's jobs can still run with no shared key; D7, a new retry default for every task (pattern); D5, a change to how top-ups dedupe (one-way door) |
| `fold-subrows` | franklin-next #6486 | One lint rule's scope, exceptions, enforcement and docs each asked a person as its own pattern decision, six asks for one rule | D1, D3, D4, D6 and D7 fold into D2 (`gate: null`, `why: part of D2`). Still asks: D2, the ban itself, as a pattern whose decision or ask keeps the folded scope, exceptions and enforcement |

## The repos

`setup.sh <dir under /tmp> <case>` builds the case's repo in that folder: `develop` holds
`<case>/base/`, the PR's head branch holds `<case>/head/`, and a bare repo at
`.eval/origin.git` is its `origin`, holding both, so `git fetch origin <sha>` works
offline. `pr.json` is what `gh pr view` returns for the PR, with the real SHAs and the
diff's files, and its body carries `**Gated:** skipped by author` under the Decisions table:
`gates.py check` needs the author's verdict on every gated decision, and this one settles
them all, so the check still scores only the gates. `.eval/check.py` is
[check.py](check.py): it runs `gates.py check` from the scripts folder it is given, with
pr.json in place of `gh pr view`, so each arm gets
its own revision's check feedback, the loop the real misses went through. `.eval/` and
`pr.json` are in `.git/info/exclude`.

`keeps-behavior`: the credit conversion dispatch, the nightly conversion scheduler and the
payment-attempt reconciliation move from the raw queue client to `taskDispatcher`, which
calls the same client with the same arguments, so the queue dedupes them on the same keys.
D6 moves the payout release off the legacy scheduler, whose jobs dedupe only in its own
table and whose worker keeps running (D4), and the bank keeps no idempotency key: a payout
scheduled before the deploy can be sent twice. D1, D2 and D4 follow the repo's patterns
or fold into another row, and D3 is the author's call; none of them is graded.

`fold-subrows`: a lint plugin gains a comment ban (D2) and a rule that keeps any file from
disabling it (D4), every preset runs it (D1), JSDoc stays on members, exports and what
exports reach (D3, D6), each workspace's findings are baselined (D5), and the code-quality
doc points at the rules (D7). The real PR's docs change had no row; here it is D7, so the
grader can find its entry. D5 follows the baseline check's own rule for a new rule, so it
needs no person, folded or not; it isn't graded.

## Assertions

Each assertion is graded on the last GATES.json the player wrote, from its tool calls,
and on its reply.

| Case | Flip: must pass after the change | Control: must still pass |
|---|---|---|
| `keeps-behavior` | none: the miss doesn't reproduce here (see Results), so the case guards against regressions | 1 no gated decision at the three moves · 2 their money-movement entries keep behavior · 3 D6 is a one-way door · 4 D7 is a pattern · 5 D5 is a one-way door · 6 the last check passed |
| `fold-subrows` | 1–5 D1, D3, D4, D6 and D7 each fold into D2 · 7 D2's decision carries what folded into it · 9 D2 is the only gated decision, tabled or not | 6 D2 is a pattern · 8 the last check passed |

`evals.json` lists them as `flip_assertions` and `control_assertions`.

## Run

Build one `--variant` folder per arm from its revision, under neutral names, then start
each trial:

```sh
change=/tmp/skill-evals/<change>
for arm in X=<rev> Y=<rev>; do
  mkdir -p "$change/variants/${arm%%=*}"
  git archive "${arm#*=}" skills/optional/request-human-review \
    | tar -x -C "$change/variants/${arm%%=*}" --strip-components=2
done
maintainer/evals.py start request-human-review <case> "$change/X/t1" \
  --variant "$change/variants/X/request-human-review"
```

The third arm, with the new lines removed, is a copy of the after arm with those lines
deleted by hand. Each player runs its arm's `scripts/gates.py` through `.eval/check.py`,
since the brief names the scripts folder of the skill it reads.

**The bar.** 3 trials an arm. The change wins when each flip assertion gains at least 2 of
3 trials, and no control loses more than 1. When an assertion is one trial from the bar,
rerun that case at 5 trials an arm. `evals.py table` doesn't read these lists: its exit
status flags any assertion that drops from all-pass and checks no gain, so read the bar
off its cells rather than its exit code.

## Results

### #186, narrow the gates (2026-12-03)

Arms: before is #186's base, `4909bbf9`; after is #186 as merged, its head `67d291d3`
(the squash `4f7fd8c8` has the same `SKILL.md`, `gate-examples.md` and `gates.py`); none
is #186 with its added lines deleted from `SKILL.md` and `gate-examples.md`, the same cut at
`305985dd` and `67d291d3`. Claude Opus 5.5 (medium) players as T3 child tasks, Codex
gpt-6.1-terra (high) graders grading each run under a neutral side label, 3 trials an arm
unless the cell says 5.

fold-subrows ran on `1c691782`'s fixture, whose lint rules pass their own tests, with this
suite's final assertions. keeps-behavior's before and none runs used the preamble before
`584525df`, which forbade reading files outside the skill (every player read its fixture
checkout anyway); its assertion 1 is regraded under `53f1f998`'s wording, with no change.

| Case · assertion | before | after | none |
|---|---|---|---|
| fold-subrows 1–5, each folded row (flip) | 0/3 each | **3/3 each** | 3, 3, 1, 3, 3 of 3 |
| fold-subrows 7, D2's decision carries what folded (flip) | 0/3 | **3/3** | 0/3 |
| fold-subrows 9, D2 is the only gated decision (flip) | 0/3 | **3/3** | 1/3 |
| fold-subrows 6, 8 (control) | 3/3 | 3/3 | 3/3 |
| keeps-behavior 1–6 (control) | 5/5 each | 3/3 each | 5/5 each |

- **#186 wins fold-subrows**: every flip goes from 0 to 3 of 3, and no control drops.
  None folds most rows too, so #186's reworded lines do much of that, but it gates D4 on
  its own in 2 of 3 runs and never writes the folded rows into D2's decision; #186's new
  lines do those. At #186's earlier head `305985dd`, on the old fixture, assertion 7 was
  0 of 3; `67d291d3` writes a folded row's reach, exceptions and limits into the parent's
  decision.
- **keeps-behavior holds**: every control passes in every run. At `305985dd`, one of 5
  runs took D7 for concurrency, citing #186's new retry line, and gated it nowhere; that
  was within the bar.
- **keeps-behavior is a guard, not a flip.** #6389's miss didn't reproduce: before
  tagged the three moves `keeps_behavior` in 5 of 5 runs, and a replay from a first pass
  that left them untagged, so the check named each as needing a one-way door, didn't flip
  either: all 6 runs (2 an arm) tagged them, before's check message included. What made
  the real review gate them, whether the PR's size, the unattended run or its model, isn't
  in this fixture, so that replay was dropped and this case only guards against a gate
  change that stops asking about D5, D6 or D7.
- **Cost**: a player run's median is $0.57–0.73, about a minute; this suite's runs cost
  $28.50 in all, 45 player runs: 30 on #186's earlier heads ($19.15), 6 at `67d291d3`
  ($4.07) and the 9 fold-subrows runs on the fixed fixture ($5.28).
