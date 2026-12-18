# Status

When the user asks where the project stands, show the overview inline and change nothing
else: no plan change, no message, no retry.

In Claude Code, `/coordinator-status` runs step 1 itself, with `--this-thread`, and hands you
the page.

1. Run `scripts/project.py <folder> status --html` once. It prints the whole page. Its
   hidden `status-data` element holds the data the page draws; the data's `queue` gives
   the top item the reply ends on.
2. Show the page with `html_render`, passing the printed page, exactly as printed, as
   `html`, and a `height` near 500 for the map or 300 + 160 per open card. T3 fits the frame to the
   page. Never pass a path: T3 takes one only from a full-access thread.
3. With a scheduled task under Listening, run [duties](duties.md)' Missed checks.
4. End the reply on the queue's top item as step 5 says, or on the missing queue for a
   project from before the queue.

In the personal beta, both routes map recorded work from `project.md`. Each line
opens in place with its waits, evidence and links. Only the queue asks for an answer.
Project record shows the goal, phases and recent decisions. The date marks the file's
last edit. For current threads, PRs and checks, run `status --json` on request.
Both commands are read-only. Report failed reads from stderr.

## The ordinary page (live by default)

- **Header**: the project's name and the first line of its Goal.
- **Needs you**: the Queue's items in order, the top one marked. With no Queue section,
  or a table it can't read, it says the queue is unknown.
- **Units**, grouped by state: stuck, waiting, overdue, unknown, running, queued, done,
  dropped, then replaced or absorbed. Each group folds, with its count in its header;
  stuck, waiting, overdue, unknown, running, and a State outside them start open. Each
  Workers row is one card:
  - its thread's title in T3, from `t3 thread show`, linked to the thread; the worker's
    name when the title can't be read, as for a thread on another machine;
  - its State, when it says more than its group's name, such as `done: #12 MERGED`;
  - the thread's live status. A row in a final state (done, dropped, replaced, absorbed)
    shows none. A thread on another machine, or a read that fails, shows `unread`;
  - each PR in Branch or PR with its title, state, draft, and check counts, or `no
    checks`, `checks unread`, or `unread`. A row in a final state shows no checks, and
    `gh` reads none for it, since its State says how it ended. A PR from another repo
    than the checkout's is named `owner/repo#N`. A `#N` or `repo#N` whose repo the
    checkout's origin can't tell shows `repo unknown`, with no `gh` call. A `<repo> #N` or
    `<repo>#N` resolves to the checkout owner's repo when project.md names it in full,
    and shows `repo unknown` when project.md names that short name only under another
    owner, or under two. A bare `#N` resolves to the checkout's repo only when no Workers
    PR cell names another repo, by a short name included, and otherwise shows `repo
    unknown`. Live, the PRs T3 links to the worker's thread join the card, each in place
    of a ref with its number whose repo project.md doesn't name in full, since T3 knows
    their repo;
  - the Issue cell, when the table has the column and the cell isn't empty;
  - what it waits on.
- **Unread rows**: rows whose cells don't match the Workers header, by their first cell.
- **Decisions** and **Phases**, folded: each section's lines as written, Decisions only
  its 10 newest, with a count of the earlier ones.

## The data

`status --json` prints `status_data(lines, live=True)` from `scripts/project.py`:
`project`, `goal`, `queue` (items in `queue show`'s order, under any priority line, or null with no Queue) and `queue_unread`, `groups` in
the order above, each `{state, units}`, then `unread_rows`, `decisions`, and `phases`.
Text is as project.md holds it, unescaped. A unit's `thread_title`, `thread_status`, and
a PR's `read`, `title`, `state`, `draft`, and `checks` are live; each thread and PR is read
once, in parallel. `--no-live` skips `t3` and `gh`, so none of those are there; it still
reads the checkout's origin from git to resolve `#N`.

## Rendering

Both templates share the safe link and text helpers in `scripts/status.html`.
The inline page embeds HTML-escaped JSON in the hidden `status-data` element,
encoding backslashes as `&#92;`. The beta's `scripts/overview.html` can carry
compressed history to fit the page budget. Its queue stays plain. Both keep the
10 latest decisions, use T3's theme and load nothing over the network. Thread links
open through `https://app.t3.codes/threads/<machine>/<thread>`.

The separate [local page](status-page.md) serves `status.html` with its data block
left null and polls `/overview.json`.
