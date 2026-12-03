#!/usr/bin/env bash
# Builds the review-decisions eval repos in /tmp. Usage: ./setup.sh [target-dir]
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
# Resolve `..` and symlinks first, so the guard sees the path rm -rf will delete.
out=$(python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "${1:-/tmp/review-decisions-evals}")
case "$out" in /tmp/?*|/private/tmp/?*) ;; *) echo "Refusing to write outside /tmp: $out" >&2; exit 1;; esac
rm -rf "$out" && mkdir -p "$out"
commit() { git -c user.email=eval@example.com -c user.name=eval commit -qm "$1"; }

# slack-explains: the PR's base on develop, its head on feature/registry-plots. A local bare
# origin holds develop and pull/4721/head, so the skill's fetches work offline, and pr.json,
# the GitHub fetch result, gets the two commits' SHAs.
id=slack-explains
mkdir "$out/$id"
git init -q --bare "$out/$id-origin.git"
(cd "$out/$id" && git init -q -b develop \
  && cp -R "$here/$id/base/." . && git add -A && commit "Base" \
  && git checkout -q -b feature/registry-plots \
  && cp -R "$here/$id/head/." . && git add -A && commit "Assign garden plots from the city registry's answers" \
  && git remote add origin "$out/$id-origin.git" \
  && git push -q origin develop feature/registry-plots HEAD:refs/pull/4721/head \
  && base=$(git rev-parse develop) head=$(git rev-parse HEAD) \
  && sed -e "s/__BASE__/$base/g" -e "s/__HEAD7__/${head:0:7}/g" -e "s/__HEAD__/$head/g" "$here/$id/pr.json" > pr.json \
  && git checkout -q develop)

echo "Scenarios ready in $out"
