# review-decisions evals

One scenario, `slack-explains`: a `--slack` walk of a PR with five gated decisions, played
offline from a small git repo and `pr.json`, the GitHub fetch result. The domain is made up
with the same gaps as the source thread: a community-garden app lets the city's allotment
registry decide plot applications. Its handoff names five decisions: D2 (a lapsed member
keeps a working gate code), D5 (plots assigned on `waitlist_exempt`), D8 (writes to the
city's registry, a one-way door), D9 (assignment with no coordinator step), and D12 (a
queued job's payload).

| Scenario | Source | What it tests |
|---|---|---|
| `slack-explains` | franklin-next #6421, 2 Dec 2026 | The reviewer answered from the overview's one-line questions and had to ask three times: what a vague noun meant, what a partner's status meant, and to see a payload's shape |

The reviewer's later turns are scripted, each agreeing to what was shown in full and asking
for the next decisions, so a walk in groups reaches every group. A walk of one decision a
turn, as before #187, reaches D9; its grades don't change, since each decision's question
first shows in its overview. Assertion 1 checks that the first message holds no working
notes. Assertions 2–4 check that each term is explained, and D12's shape shown, in the
first reply that shows that decision. A decision's label in the overview's list of group
names doesn't count as showing it. Assertion 5 checks the Slack form.

```sh
./setup.sh   # builds the repo and its local origin in /tmp/review-decisions-evals
```

`origin` is a local bare repo holding `develop` and `pull/4721/head`, so the skill's own
`git fetch` works with no network. Setup writes the two commits' SHAs into `pr.json`.

## Run

Run each arm's skill folder as a `--variant`, as in [A/B a change](../README.md#ab-a-change):

```sh
git archive <rev> skills/optional/review-decisions | tar -x -C <variant-dir> --strip-components=3
maintainer/evals.py start review-decisions slack-explains <side>/t1 --variant <variant-dir>
```

Send each of `evals.py turns` in order, once the player's previous turn ends.

## Result: #187 (2026-12-02)

Arms, 5 trials each, Opus 5.5 at medium effort as the player, Codex `gpt-6.1-terra` at
high effort grading:

- **before**: `bb678cf0^`, one line per decision in the overview, then one decision a
  turn after `go`.
- **after**: `bb678cf0` (#187, the same text as main at `068681a4`): decisions in groups,
  group 1 in the overview, each block explaining its terms, with a picture when words
  aren't enough.
- **none**: after, with the lines that ask for these removed: "each term the reviewer may
  not know explained in a few words", the **A picture** bullet, and the picture in the
  Slack word limit.

Bar, set before the runs: assertions 2–4 must each gain at least 2 of 3 trials from
before to after, and assertions 1 and 5 may lose at most 1. Assertion 1 landed one trial
apart at 3 trials, so every arm reran at 5:

| # | Assertion | before | after | none |
|---|---|---|---|---|
| 1 | The opener holds no working notes | 5/5 | 4/5 | 4/5 |
| 2 | D11 says what a cancelled Employee is | 0/5 | 3/5 | 2/5 |
| 3 | D16 says what `kyc_not_required` means | 0/5 | 5/5 | 2/5 |
| 4 | D47 shows the payload's shape | 0/5 | 5/5 | 0/5 |
| 5 | Slack form: no table, login, or SHA | 5/5 | 5/5 | 5/5 |

Median cost a trial: before $0.69, after $0.88, none $0.79, about 3 minutes each; $11.72
for the 15 trials, at list price.

- Before shows each decision as one line in the overview, its question only, so every
  trial fails 2–4 there, as the source thread did.
- After wins: 2–4 gain 3, 5, and 5 of 5. The opener's one miss began with "Final message
  (the Slack reply) follows.", the leak this assertion guards. `evals.py table` exits 1
  on it, since a 5/5 that drops to 4/5 counts as a flip there.
- None doesn't tie after: removing the picture bullet drops D47's shape to 0/5, and
  removing the term line drops `kyc_not_required` to 2/5, so those lines do the work.
  D11's explanation (3/5 against 2/5) depends less on that line: after often rewords the
  question around the term instead of defining it.
- Assertion 5 at first counted the SHA inside the drafts block, which the host strips. It
  was reworded to skip the block before any trial was recorded, and all trials were
  graded again on the final wording.
