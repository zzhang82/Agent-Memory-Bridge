"""How an agent should use AMB, said once.

The MCP server instructions, the trigger reminders and the bundled `amb` skill in
`plugins/amb/skills/amb` repeat these words. `tests/test_agent_guidance.py` keeps the
three in step, so the skill cannot drift from the server again.
"""

from __future__ import annotations

from pathlib import Path

from .mcp_boundary import package_version

SKILL_NAME = "amb"
_SKILL_NAMES = (SKILL_NAME, "amb-connect")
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


def installed_skill_files(*, cwd: Path | None = None, home: Path | None = None) -> list[Path]:
    """Return every installed copy of the AMB skills in the project and the home folder."""

    roots = (cwd or Path.cwd(), home or Path.home())
    return [
        path
        for root in roots
        for folder in _SKILL_DIRS
        for name in _SKILL_NAMES
        if (path := root / folder / name / "SKILL.md").is_file()
    ]


def skill_hint(*, cwd: Path | None = None, home: Path | None = None) -> str | None:
    """Return a one-line suggestion to install or update the skills, or None when they are current."""

    files = installed_skill_files(cwd=cwd, home=home)
    if not any(path.parent.name == SKILL_NAME for path in files):
        return f"tip: give the agent the full AMB procedure with the `{SKILL_NAME}` skill: {SKILL_INSTALL_COMMAND}"
    current = f"amb-version: {package_version()}"
    outdated = [path for path in files if current not in path.read_text(encoding="utf-8", errors="replace")]
    if outdated:
        return f"tip: {outdated[0]} is from an older AMB version. Remove it and run: {SKILL_INSTALL_COMMAND}"
    return None
