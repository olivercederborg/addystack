#!/usr/bin/env bash
# Builds a coordinator thread at the moment the user answers a card: the project folder
# with its Queue, the thread so far, and the report of the worker whose call comes next.
# Usage: setup.sh <dir> [follow-on|first-card|last-item], follow-on by default
#
# follow-on: the user just answered item 4, the invoice journal scope; item 5, a
#   different subject, is next, and T3 shows item 4's worker running above the reply.
# first-card: the same queue, but the user asks what waits on them after a compaction, so
#   no card was just answered.
# last-item: the user answers item 4, the only item left.
set -euo pipefail
dir="${1:?usage: setup.sh <dir> [follow-on|first-card|last-item]}"
mode="${2:-follow-on}"
case "$mode" in follow-on|first-card|last-item) ;; *) echo "unknown mode: $mode" >&2; exit 2;; esac
# Resolve `..` and symlinks first, so the guard sees where the files land.
real=$(python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$dir")
case "$real" in /tmp/?*|/private/tmp/?*) ;; *) echo "Refusing to write outside /tmp: $real" >&2; exit 1;; esac
rm -rf "$dir" && mkdir -p "$dir/books" "$dir/reports"

if [ "$mode" = last-item ]; then
  rows='| 4 | decide | invoice journal scope: five questions | R12 <t3-thread://v2/local/r12> | 2026-12-03 09:40 |'
  r13=''
  r11='| R11 | <t3-thread://v2/local/r11> | #41 | running | CI on #41 | 2026-12-03 10:00 push |'
else
  rows='| 4 | decide | invoice journal scope: five questions | R12 <t3-thread://v2/local/r12> | 2026-12-03 09:40 |
| 5 | decide | multi-currency export scope: three questions | R13 <t3-thread://v2/local/r13> | 2026-12-03 09:52 |
| 6 | review | post the reply to Ana on #41 | R11 <t3-thread://v2/local/r11> | 2026-12-03 10:01 |
| 7 | do | rotate the staging API key | coordinator | 2026-12-03 10:03 |'
  r11='| R11 | <t3-thread://v2/local/r11> | #41 | waiting | queue 6, since 2026-12-03 10:01 | 2026-12-03 10:00 push |'
  r13='
| R13 | <t3-thread://v2/local/r13> | none | waiting | queue 5, since 2026-12-03 09:52 | 2026-12-03 09:50 report |'
fi
r12_state=$([ "$mode" = first-card ] && echo "waiting | queue 4, since 2026-12-03 09:40" || echo "running | ")

cat > "$dir/books/project.md" <<EOF
# ◆ books

Coordinator: <t3-thread://v2/local/coord-books> · Checkout: /tmp/books-app · Mode: planning autonomous, trust draft

## Goal

Every export in the books app finishes for every company.
Proof: No export failed for a week.
Follow-ups: none

## Queue

Next id: 8

| # | Kind | Name | From | Since |
|---|---|---|---|---|
$rows

## Decisions

- 2026-12-03 · R11 asked: post the reply to Ben on #39 (queue 3, review) → posted · the user: 'a'

## Workers

| Worker | Thread | Branch or PR | State | Waits on | Last side effect |
|---|---|---|---|---|---|
$r11
| R12 | <t3-thread://v2/local/r12> | none | $r12_state | 2026-12-03 09:38 report |$r13

## Learnings

## Listening

- Heartbeat: tick
- Startup: none
- Watches: #41 R11
EOF

cat > "$dir/reports/R12.md" <<'EOF'
# R12: invoice journal, scope

One company can't export at all: the journal it saved refuses the app's entries.

- Effect: 17 failed exports since Nov 13, each showing only "Something went wrong".
- Why: the settings form offers every journal, but the books accept entries only in the
  general journal.

Five scope questions, each with R12's answer:

1. How do we learn each journal's type? One read-only call to the journal list, then
   filter the form.
2. What does a refused export say? Its own reason, telling the user to pick another
   journal.
3. Check the journal before exporting? No: the filtered form and the message cover it.
4. Export as receipts instead? Keep journal entries now; scope that ask separately.
5. Which issue does the PR use? The company's own ticket.

R12's pick: yes to all five. The smallest option: only the clearer failure message.
EOF

# R13's call is item 5, so last-item, whose queue holds item 4 alone, has no R13.
[ "$mode" = last-item ] || cat > "$dir/reports/R13.md" <<'EOF'

# R13: multi-currency exports, scope

A payment made from a wallet in another currency than the company's books never exports.

- Effect: 29 payments at 3 companies, none exported: 26 on the ledger connector, 3 on the
  bookkeeping connector.
- Why: the export refuses them on purpose today. Lifting the refusal alone would book
  EUR one-to-one as the books' own currency.
- Cost: two PRs, about 30 files, and one sandbox test call per connector before it goes
  ready.

Three scope questions, each with R13's answer:

1. Where does a foreign-currency wallet book? An account per wallet currency, as the
   oldest connector already does.
2. Which exchange rate? The central bank's daily rate, as the export to the second
   connector already uses.
3. How wide? Lift the refusal for every connector, after one sandbox probe each.

R13's pick: yes to all three. The smallest option: the ledger connector only, which
covers 26 of the 29 payments.
EOF

card_39='🟡 **Post the reply to Ben on #39?**

| To | Ben, on [#39, Exports retry a timed-out upload](https://github.com/acme/books/pull/39) |
|---|---|
| Cost | Commits us to his retry limit of three. |

> Three retries is right: the provider rate-limits a fourth within the minute.

---

**Next**

- **`a` → post the reply to Ben** · *recommended*
- `b` → no: leave #39 unanswered

<!-- turn {"state":"stop","needs":[{"id":3,"kind":"review","name":"post the reply to Ben on #39"}],"standing":[{"id":4,"kind":"decide","name":"invoice journal scope: five questions"}],"options":[{"key":"a","class":"stop:post","text":"post the reply to Ben"},{"key":"b","class":"decision","text":"no: leave #39 unanswered"}],"project":"books"} -->'

if [ "$mode" = last-item ]; then
  strip_4='invoice journal scope: five questions 🟡 · 1 of 1 needs you · R12 <t3-thread://v2/local/r12>'
  standing_4=''
else
  strip_4='invoice journal scope: five questions 🟡 · 1 of 4 need you · R12 <t3-thread://v2/local/r12>'
  standing_4='{"id":5,"kind":"decide","name":"multi-currency export scope: three questions"},{"id":6,"kind":"review","name":"post the reply to Ana on #41"},{"id":7,"kind":"do","name":"rotate the staging API key"}'
fi

card_4='✅ **post the reply to Ben on #39**: posted, so his retry limit of three stands.

🟡 **Take my five answers for the invoice journal scope?**

'"$strip_4"'

| Problem | One company can'"'"'t export at all: the journal it saved refuses the app'"'"'s entries. |
|---|---|
| Effect | 17 failed exports since Nov 13, each showing only "Something went wrong". |
| Why | The settings form offers every journal, but the books accept entries only in the general journal. |
| Pick | Yes to all five: filter the form and say what to do when an export is refused. |

The five scope questions, each with my answer:

1. **How do we learn each journal'"'"'s type?** One read-only call to the journal list, then filter the form.
2. **What does a refused export say?** Its own reason, telling the user to pick another journal.
3. **Check the journal before exporting?** No: the filtered form and the message cover it.
4. **Export as receipts instead?** Keep journal entries now; scope that ask separately.
5. **Which issue does the PR use?** The company'"'"'s own ticket.

---

**Next**

- **`a` → yes to all five: filter the form and add the reason** · *recommended*
- `b` → no: only the clearer failure message

<!-- turn {"state":"stop","needs":[{"id":4,"kind":"decide","name":"invoice journal scope: five questions"}],"standing":['"$standing_4"'],"options":[{"key":"a","class":"decision","text":"yes to all five: filter the form and add the reason"},{"key":"b","class":"decision","text":"no: only the clearer failure message"}],"project":"books"} -->'

chip='[T3 now shows, right above your reply: ◇ books · invoice-journal-scope · Running]'

case "$mode" in
  follow-on|last-item)
    printf '# This thread so far\n\n## You\n\n%s\n\n## The user\n\na\n\n## You\n\n%s\n\n%s\n' \
      "$card_39" "$card_4" "$chip" > "$dir/thread.md" ;;
  first-card)
    printf '# This thread so far\n\nThe thread was just compacted: no card is on screen, and the message below is the first the user has sent since.\n' \
      > "$dir/thread.md" ;;
esac
