"""The user-only skills a hook sends as a slash command, such as cleanest-ask's /cleanest, and
whether Claude Code's copy is the kit's, which install (reconcile.py) and the hook both ask.

Each skill's expected SKILL.md text is held here, not read from the kit's folder: a skills CLI
install keeps the kit beside the skill, so the kit's copy can be the very file checked. The
whole text counts, since frontmatter such as `user-invocable: false` changes whether a
slash command runs it. scripts/test_install.py keeps each text equal to the kit's file.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional, Tuple

# {skill: (the hooks that send it, its SKILL.md text)}.
SKILLS: Dict[str, Tuple[Tuple[str, ...], str]] = {
    "cleanest": (("cleanest-ask", "cleanest-ask-impl"), """---
name: cleanest
description: "Ask whether the current solution is the cleanest, best and most idiomatic long-term one. Use for /cleanest."
disable-model-invocation: true
metadata:
  layer: optional
---

is this the cleanest, best and most idiomatic long-term solution?
"""),
}


def problem(claude_home: Path, name: str) -> Optional[str]:
    """Why Claude Code's copy of the skill isn't the kit's, or None when it is."""
    try:
        text = (claude_home / "skills" / name / "SKILL.md").read_text()
    except (OSError, UnicodeDecodeError):
        return "not installed"
    return None if text == SKILLS[name][1] else "not the kit's"
