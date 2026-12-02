#!/usr/bin/env bash
# Builds one case's repo: the base on develop, the PR's head on its own branch, and a local
# bare `origin` holding both, so `git fetch origin <sha>` works offline. pr.json is what
# `gh pr view` returns for the PR, with the real SHAs and files, and .eval/check.py runs
# gates.py's check against it. A case with a first-pass.json replays another case's repo
# after the player's first pass of GATES.json: its SHAs are filled in, and it is written to
# .eval/first-pass/GATES.json.
# Usage: ./setup.sh <dir under /tmp> <case>
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
# Resolve `..` and symlinks first, so the guard sees the path rm -rf will delete.
out=$(python3 -c 'import os,sys;print(os.path.realpath(sys.argv[1]))' "${1:?usage: setup.sh <dir> <case>}")
case "$out" in /tmp/?*|/private/tmp/?*) ;; *) echo "Refusing to write outside /tmp: $out" >&2; exit 1;; esac
name=${2:?usage: setup.sh <dir> <case>}
case "$name" in keeps-behavior-check) fixture=keeps-behavior;; *) fixture=$name;; esac
case_dir="$here/$fixture"
first_pass="$here/$name/first-pass.json"
[ -f "$case_dir/pr.json" ] || { echo "no case $name" >&2; exit 1; }
git() { command git -c user.email=eval@example.com -c user.name=eval -c commit.gpgsign=false "$@"; }
head_branch=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["headRefName"])' "$case_dir/pr.json")
title=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["title"])' "$case_dir/pr.json")

rm -rf "$out" && mkdir -p "$out"
cd "$out"
git init -q -b develop
printf '.eval/\npr.json\n' >> .git/info/exclude
cp -R "$case_dir/base/." . && git add -A && git commit -qm "Base"
git checkout -q -b "$head_branch"
# The head tree replaces the base's, so a file the PR deletes is gone.
git rm -rq . && cp -R "$case_dir/head/." . && git add -A && git commit -qm "$title"

mkdir .eval
git init -q --bare .eval/origin.git
git remote add origin "$out/.eval/origin.git"
git push -q origin develop "$head_branch"
git fetch -q origin
git branch -q --set-upstream-to "origin/$head_branch"
cp "$here/check.py" .eval/check.py

python3 - "$case_dir/pr.json" "$(git rev-parse develop)" "$(git rev-parse HEAD)" <<'PY'
import json, subprocess, sys
pr = json.load(open(sys.argv[1]))
pr["baseRefOid"], pr["headRefOid"] = sys.argv[2], sys.argv[3]
numstat = subprocess.run(["git", "diff", "--numstat", sys.argv[2], sys.argv[3]],
                         capture_output=True, text=True, check=True).stdout
pr["files"] = [{"path": path, "additions": int(added), "deletions": int(deleted)}
               for added, deleted, path in (line.split("\t") for line in numstat.splitlines())]
with open("pr.json", "w") as file:
    json.dump(pr, file, indent=2, ensure_ascii=False)
    file.write("\n")
PY
if [ -f "$first_pass" ]; then
  mkdir .eval/first-pass
  sed -e "s/BASE_SHA/$(git rev-parse develop)/" -e "s/HEAD_SHA/$(git rev-parse HEAD)/" \
    "$first_pass" > .eval/first-pass/GATES.json
fi
echo "Case $name ready in $out"
