# Posting by hand

After the reviewer's explicit go on the drafts as shown, post its verdict's event only:

- **comment**: when it has comments or a summary, `scripts/github.sh review <PR> <head>
  drafts.json COMMENT summary.md`, with `drafts.json` holding `[]` for a summary alone;
  then `scripts/github.sh reply <PR> <replyTo> reply.md` for each reply;
- **approve**, only on a go that says approve: `scripts/github.sh approve <PR> <head>
  drafts.json summary.md`, with `drafts.json` holding `[]`.
