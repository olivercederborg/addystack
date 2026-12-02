# Code quality

## Names

Name a value for what it holds, and a function for what it returns or does.

## Comments

Comment only to explain business logic the code can't show. Reviewers judge whether a
comment restates the code; one that does is removed in review.

## Lint

Every workspace's `lint` script runs oxlint with one of the presets in
`packages/lint-config/presets/`. A finding that can't be fixed yet goes in the workspace's
`lint-suppressions.json`, which `lint:baselines` keeps from growing.
