"""How an agent should use AMB, said once.

The MCP server instructions, the trigger reminders and the bundled `amb` skill in
`plugins/amb/skills/amb` repeat these words. `tests/test_agent_guidance.py` keeps the
three in step, so the skill cannot drift from the server again.
"""

from __future__ import annotations

import re
from pathlib import Path

from .mcp_boundary import package_version

SKILL_NAME = "amb"
_SKILL_NAMES = (SKILL_NAME, "amb-connect")
_SKILL_ADD = "npx skills add zzhang82/Agent-Memory-Bridge"
SKILL_INSTALL_COMMAND = f"{_SKILL_ADD} --skill {SKILL_NAME}"

# The shape that `decisions export` and `decisions check` read.
DECISION_SHAPE = "`record_type: decision` with `claim` and `reason`"
# Where a project's decisions go when nothing else names a namespace. See `default_project_namespace`.
DEFAULT_NAMESPACE_RULE = (
    "`project:<repository folder name>`, in lowercase with hyphens (in a worktree, the main checkout's)"
)

# Where skill installers put a skill, relative to a project or the home folder.
_SKILL_DIRS = (".agents/skills", ".claude/skills", ".codex/skills", ".cursor/skills")
_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")
_SKILL_VERSION = re.compile(r"^\s*amb-version:\s*(\S+)", re.MULTILINE)


def server_instructions() -> str:
    """Return the short guidance every MCP client receives when it connects."""

    return (
        "Agent Memory Bridge keeps a project's current decisions and their reasons. "
        "Follow the project's own rules or AMB reminders. "
        f"Otherwise use namespace {DEFAULT_NAMESPACE_RULE}. "
        "`recall` (limit 5 or less) when a task starts, when a request asks why or reports a bug, "
        "before the first file change, and after two failed fixes. "
        "Give subagents the namespace and recalled ids. "
        "When the user states a lasting decision, `recall` the topic; if nothing current conflicts, "
        f"`store` it as {DECISION_SHAPE}, without asking. "
        "If it replaces a current decision, ask once, then `revise`. "
        f"The `{SKILL_NAME}` skill has the full procedure. The user can add or update it: {SKILL_INSTALL_COMMAND}"
    )


def _version_key(text: str) -> tuple[int, ...]:
    match = _VERSION.search(text)
    return tuple(int(part) for part in match.groups()) if match else ()


def _skill_version(path: Path) -> tuple[int, ...]:
    """Return the AMB version a skill was written for; the first skills did not always say."""

    match = _SKILL_VERSION.search(path.read_text(encoding="utf-8", errors="replace"))
    return _version_key(match.group(1)) if match else ()


def skill_hint(*, cwd: Path | None = None, home: Path | None = None) -> str | None:
    """Return a one-line suggestion to install or update the skills, or None when they are current."""

    # Project copies first: `npx skills add` updates those, and needs -g for the home folder.
    roots = {(cwd or Path.cwd()): "", (home or Path.home()): " -g"}
    installed = [
        (flag, path)
        for root, flag in roots.items()
        for folder in _SKILL_DIRS
        for name in _SKILL_NAMES
        if (path := root / folder / name / "SKILL.md").is_file()
    ]
    if not any(path.parent.name == SKILL_NAME for _, path in installed):
        return f"tip: give the agent the full AMB procedure with the `{SKILL_NAME}` skill: {SKILL_INSTALL_COMMAND}"
    current = _version_key(package_version())
    for flag, path in installed:
        if _skill_version(path) < current:
            return f"tip: {path} is from an older AMB version. Update it: {_SKILL_ADD}{flag} --skill {path.parent.name}"
    return None
