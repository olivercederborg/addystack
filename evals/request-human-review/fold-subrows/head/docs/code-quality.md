# Code quality

## Names

Name a value for what it holds, and a function for what it returns or does.

## Comments

`example/no-comments` bans comments other than tool directives, license headers, a cited
URL or issue id, and JSDoc on public API, and `example/no-restricted-disable` keeps a file
from switching the ban off. Put a reason in the commit message, or in a better name.

## Lint

Every workspace's `lint` script runs oxlint with one of the presets in
`packages/lint-config/presets/`. A finding that can't be fixed yet goes in the workspace's
`lint-suppressions.json`, which `lint:baselines` keeps from growing.
