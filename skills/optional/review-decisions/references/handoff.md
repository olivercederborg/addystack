# Handoff and reviews queries

`review-decisions` reads every handoff on the PR with this, from the repository's
checkout:

```sh
gh api "repos/{owner}/{repo}/issues/<PR>/comments" --paginate --jq '.[]
  | select(.body | contains("<!-- addystack-handoff:v1\n"))
  | {by: .user.login, app: (.user.type == "Bot"), url: .html_url,
     handoff: (.body | [match("<!-- addystack-handoff:v1\n([^\n]*)\n-->"; "g")] | last | .captures[0].string
       | try fromjson catch null)}
  | select(.handoff != null)'
```

A handoff's `decisions` each hold `key`, `id` (`D<n>` or null), `gate`, `decision`, `ask`
(the question the person answers), `why`, `code` (`path:line`), and `domain`. Its
`reviewers` lists who was asked, each with the `domains` they cover, `main` who holds the
PR's main area (or null), and `base` and `head` are the own diff it judged. A block that
doesn't parse is skipped, not the whole scan.

## Reviews at the head

The reviews at the PR's head, and for a review with an empty body, its first new inline
comment:

```sh
gh api "repos/{owner}/{repo}/pulls/<PR>/reviews" --paginate \
  --jq '.[] | select(.commit_id == "<head>") | {id, user: .user.login, app: (.user.type == "Bot"), state, body}'
gh api "repos/{owner}/{repo}/pulls/<PR>/reviews/<id>/comments" \
  --jq '[.[] | select(.in_reply_to_id == null)][0].body'
```
