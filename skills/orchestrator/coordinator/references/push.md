# A worker's push

A push that dismisses a person's approval waits for the user's go. approval-reminder, a git
pre-push hook, stops an agent's first such push once, naming each PR and who approved it,
then lets the next through. It can't tell whether the user agreed: that's what this step
settles. A push that dismisses only a GitHub App's approval, such as the review App's, is
no stop: the worker pushes it with no card, and card-check sends back a `stop:push` card
that offers one.

1. **The card.** The worker stops at the push with a `stop:push` card. Its report names
   the PRs the push moves and whose approval it dismisses. Get either one the report lacks
   from the worker before the user sees the card.
2. **Ask.** Show the option in your own reply on its own Next line, such as "- `a` → push
   #12 and #13 (dismisses the reviewer's approval)", and in your turn block with class
   `stop:push`.
3. **Hand back.** On the user's go, send the worker the go, quoting the user's words and
   saying when they gave it, with any other steps it covers, such as posting the reply and re-requesting the review. Set
   its State `running`. The worker pushes. When the reminder stops it, it pushes again only
   if the go covers every approval the reminder names, each with its time. One it doesn't
   cover, such as an approval given after the go, comes back to you for a new card.

**Done when:** `gh pr view <N> --json headRefOid` shows the pushed commit on each PR the
push moves, and the worker has the go's other steps.
