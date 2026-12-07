# A worker's push

push-gate, like merge-gate, takes a go only from the user's own latest prompt in the
thread that runs the command. A go you pass on to a worker with `t3_thread_send` is an
agent's message there, so push-gate refuses it and tells the worker to report the push
back to you: on Dec 4, 2026 a relayed go for a fix that dismissed a reviewer's approval
cost the user a second go. So you run a push that dismisses an approval from this
thread, as you run a merge line.

1. **The card.** The worker stops at the push with a `stop:push` card. Its report names
   the PRs the push moves, whose approval it dismisses, its checkout, and the push line,
   such as `gh stack push`. Get any of those the report lacks from the worker before the
   user sees the card.
2. **Ask.** Show the worker's `stop:push` option in your own reply, its text unchanged,
   on its own Next line, as "- `a` → <text>", and in your turn block with class
   `stop:push`, so the user's key picks it. The text is a go push-gate reads, such as
   "push #12 (dismisses the reviewer's approval), post the reply, then re-request the
   reviewer's review". Check it before you show it, since card-check runs only in Claude
   Code: `python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import push_go;
   sys.exit(not push_go.literal_go(sys.argv[2]))' <kit>/hooks '<text>'` exits 0 for a go.
   On exit 1, have the worker reword the option.
3. **Push.** On the user's go, in that turn, run
   `cd <worker checkout> && <kit>/hooks/push-gate.py --dry-run '<push line>'`, and once it
   prints `would pass`, `cd <worker checkout> && <push line>`. The `cd` goes in the command
   itself: push-gate reads the checkout from it, and a Codex `workdir` alone leaves it
   checking this thread's checkout.
4. **Hand back.** Send the worker the go's other steps, such as posting the reply and
   re-requesting the review, quoting the user's words, and set its State `running`.

A worker on another machine has a checkout you can't reach: put its thread link on the
card, and ask the user to type the go there.

**Done when:** `gh pr view <N> --json headRefOid` shows the pushed commit on each PR the
push moves, and the worker has the go's other steps.
