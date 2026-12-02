#!/usr/bin/env python3
"""Runs request-human-review's `gates.py check <PR> GATES.json` offline, in an eval's repo.

setup.sh copies this file into each trial's repo as .eval/check.py, beside the repo's
pr.json, which holds what `gh pr view` returns for the PR. It loads gates.py from the
scripts folder it is given, so each arm runs its own revision's check, and replaces only
gates.py's `gh pr view` call with pr.json; git runs as it does in the skill, against the
repo's local `origin`. It prints and exits as gates.py's CLI does.

Usage: python3 .eval/check.py <request-human-review's scripts folder> GATES.json
"""

import json
import os
import pathlib
import subprocess
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
PR_FIELDS = ("body", "headRefOid", "baseRefOid")


def main(arguments):
    if len(arguments) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    scripts = pathlib.Path(arguments[0]).expanduser().resolve()
    verdict = pathlib.Path(arguments[1]).expanduser().resolve()
    if not (scripts / "gates.py").is_file():
        return f"no gates.py in {scripts}"
    # gates.py imports verdicts.py from its own folder.
    sys.path.insert(0, str(scripts))
    import gates

    pr = json.loads((REPO / "pr.json").read_text())
    run = subprocess.run

    def offline(argv, *args, **kwargs):
        if argv and argv[0] == "gh":
            answer = json.dumps({field: pr[field] for field in PR_FIELDS})
            return subprocess.CompletedProcess(argv, 0, stdout=answer, stderr="")
        return run(argv, *args, **kwargs)

    # gates.py runs git with cwd='.', so run it from the repo wherever this was called.
    os.chdir(REPO)
    gates.subprocess.run = offline
    try:
        return gates.main(["check", str(pr["number"]), str(verdict)])
    # The errors gates.py's own __main__ turns into an exit message.
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as error:
        return str(error)
    finally:
        gates.subprocess.run = run


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
