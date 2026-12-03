# Gated decisions

In a repo whose policy names a review App (`review` in `<kit>/bin/addystack policy --repo
<checkout>`, where `<kit>` is the addystack skill's folder), with
`<kit>/../request-human-review/SKILL.md` installed, a person reviews only the decisions
the PR's author sends them. Its **The gates** say which decisions need the author's
verdict, and the author can give it while planning.

- **Tag** each decision a gate names in the Summary's **Gates** list, as `D3 · interface`,
  or write `none`. Only the author's verdicts take the `**Gated**` label, which `log.sh
  import` reads as theirs.
- **Ask** in the plan-ready round, on a plain line under its one question rather than a
  second ❓, for the author's optional verdict on each, in any words: agreed with someone
  in person, within their expertise, or a request for someone's review, which you write as
  `review requested from @login`, or `review requested` for the suggested reviewer, since
  only that form sends one; or one for them all, such as `skip all`. A decision left
  without one is asked again at mark-ready. The author's call is final: state one
  disagreement at most, then write the verdict as given.
- **Save** the answers as the plan's Gated line, under its Decisions: ``**Gated.** D1, D2
  agreed with Casper in person · D3 review requested from `@leo` `` (logins in backticks),
  or `**Gated:** skipped by author` for `skip all`. A skip settles every gated decision of
  the PR, so no later step asks again, even for one the build adds. With no answer, the
  plan has no Gated line.
