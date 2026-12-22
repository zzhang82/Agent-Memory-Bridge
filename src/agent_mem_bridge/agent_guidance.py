"""How an agent should use AMB, said once.

The MCP server instructions, the trigger reminders and the bundled `amb` skill in
`plugins/amb/skills/amb` repeat these words. `tests/test_agent_guidance.py` keeps the
three in step, so the skill cannot drift from the server again.
"""

from __future__ import annotations

from pathlib import Path

SKILL_NAME = "amb"
SKILL_INSTALL_COMMAND = "npx skills add zzhang82/Agent-Memory-Bridge --skill amb"

# The shape that `decisions export` and `decisions check` read.
DECISION_SHAPE = "`record_type: decision` with `claim` and `reason`"

# Where skill installers put a skill, relative to a project or the home folder.
_SKILL_DIRS = (".agents/skills", ".claude/skills", ".codex/skills", ".cursor/skills")


def server_instructions() -> str:
    """Return the short guidance every MCP client receives when it connects."""

    return (
        "Agent Memory Bridge keeps a project's current decisions and their reasons. "
        "At the start of a task, `recall` on the project namespace (limit 5 or less). "
        "When the user states a lasting decision, `recall` the topic; if nothing current conflicts, "
        f"`store` it right away as {DECISION_SHAPE}, without asking. "
        "If it replaces a current decision, ask once, then `revise`. "
        "If the project's own rules already say how to use AMB, follow them. "
        f"For the full procedure, use the `{SKILL_NAME}` skill ({SKILL_INSTALL_COMMAND})."
    )


def skill_installed(*, cwd: Path | None = None, home: Path | None = None) -> bool:
    """Return True when an `amb` skill folder exists in the project or the home folder."""

    roots = (cwd or Path.cwd(), home or Path.home())
    return any((root / folder / SKILL_NAME / "SKILL.md").is_file() for root in roots for folder in _SKILL_DIRS)


def skill_hint(*, cwd: Path | None = None, home: Path | None = None) -> str | None:
    """Return a one-line suggestion to install the skill, or None when it is already there."""

    if skill_installed(cwd=cwd, home=home):
        return None
    return f"tip: give the agent the full AMB procedure with the `{SKILL_NAME}` skill: {SKILL_INSTALL_COMMAND}"
