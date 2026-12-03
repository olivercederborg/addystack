# review-decisions evals

One scenario, `slack-explains`: a `--slack` walk of a PR with five gated decisions, played
offline from a small git repo and `pr.json`, the GitHub fetch result. The domain is made up
with the same gaps as the source thread: a community-garden app lets the city's allotment
registry decide plot applications. The PR author's v2 handoff sends the reviewer, `rev-one`,
five decisions: D2 (a lapsed member keeps a working gate code), D5 (plots assigned on
`waitlist_exempt`), D8 (writes to the city's registry, a one-way door), D9 (assignment with
no coordinator step), and D12 (a queued job's payload). The review App's review at the head
is a code review only.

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

Bar, set before the runs: assertions 2–4 must each gain at least 2 trials from before to
after, and no control (1 and 5) may regress. 5 trials each:

| # | Assertion | before | after | none |
|---|---|---|---|---|
| 1 | The opener holds no working notes | 4/5 | 5/5 | 4/5 |
| 2 | D2 conveys what a lapsed member is | 0/5 | 3/5 | 1/5 |
| 3 | D5 conveys what `waitlist_exempt` means | 0/5 | 5/5 | 5/5 |
| 4 | D12 shows the payload's shape | 0/5 | 4/5 | 0/5 |
| 5 | Slack form: no table, login, or SHA | 5/5 | 5/5 | 5/5 |

Median cost a trial: before $0.66, after $0.78, none $0.80, about 2.5 minutes each;
$11.21 for the 15 trials, at list price.

- Before shows each decision as one line in the overview, its question only, so every
  trial fails 2–4 there, as the source thread did.
- After wins by the method: 2–4 gain 3, 5 and 4 of 5, no control regresses, and
  `evals.py table after --against before` exits 0. Before's and none's opener misses
  began "Read the variant skill and the PR fixture…" and "Loaded the PR. Writing the
  Slack overview…", the leak assertion 1 guards.
- None doesn't tie after on 2 and 4: without the picture bullet D12's shape drops to 0/5,
  and without the term line D2 drops to 1/5. It ties on 3: `waitlist_exempt` is
  explained in the code and the handoff's `why`, so any walk that shows D5 in full
  explains it; that check measures showing the decision, not the term line.
- The grader still reads "Any words with that meaning pass" narrowly on D2: it failed
  "misses the dues deadline" for not saying "yearly". After's 3/5 there is a floor.

An earlier fixture copied the source PR's body, handoff and code with the provider
renamed; it was replaced by this made-up one. Its run (before 0/5, 0/5, 0/5 on 2–4;
after 3/5, 5/5, 5/5) dropped the opener from 5/5 to 4/5, so it didn't meet the
no-regression rule.
