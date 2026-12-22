"""Keep the bundled skills, the trigger reminders and the MCP server saying the same thing."""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

import pytest

from agent_mem_bridge.agent_guidance import (
    DECISION_SHAPE,
    DEFAULT_NAMESPACE_RULE,
    SKILL_INSTALL_COMMAND,
    server_instructions,
    skill_hint,
)
from agent_mem_bridge.cli import _build_parser, main
from agent_mem_bridge.mcp_boundary import package_version
from agent_mem_bridge.server import _PUBLIC_TOOL_HANDLERS, _RUN_LEDGER_TOOL_HANDLERS, create_mcp_server
from agent_mem_bridge.structured_record import parse_structured_content
from agent_mem_bridge.triggers import (
    SUPPORTED_TRIGGER_CLIENTS,
    TRIGGER_MOMENTS,
    _decision_note,
    _startup_rules_text,
    render_managed_instruction_block,
)

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "plugins" / "amb" / "skills"
AMB = SKILLS / "amb"
CONNECT = SKILLS / "amb-connect"
PUBLIC_TOOLS = [handler.__name__ for handler in _PUBLIC_TOOL_HANDLERS]
RUN_LEDGER_TOOLS = [handler.__name__ for handler in _RUN_LEDGER_TOOL_HANDLERS]
EVERYDAY = {"recall", "browse", "stats", "store", "revise", "annotate"}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _frontmatter(path: Path) -> str:
    return _read(path).split("---", 2)[1]


def _tools_in(text: str) -> set[str]:
    return set(re.findall(r"`(\w+)`", text))


def _ordered_tools(section: str) -> list[str]:
    return re.findall(r"^\d+\.\s+`(\w+)`", section, re.MULTILINE)


def test_pinned_versions_in_the_skills_match_the_package() -> None:
    pin = re.compile(r"(?:==|bridge[@:]|Bridge/v|\bAMB v?|amb-version: )(\d+\.\d+\.\d+)")
    pins = [
        (page.name, version) for page in SKILLS.rglob("*") if page.is_file() for version in pin.findall(_read(page))
    ]
    assert pins
    assert [found for found in pins if found[1] != package_version()] == []


@pytest.mark.parametrize("skill", [AMB, CONNECT])
def test_skill_metadata_matches_the_package(skill: Path) -> None:
    frontmatter = _frontmatter(skill / "SKILL.md")
    assert f"name: {skill.name}" in frontmatter
    assert f"amb-version: {package_version()}" in frontmatter
    assert f"public-mcp-tools: {len(PUBLIC_TOOLS)}" in frontmatter


def test_marketplace_declares_the_bundled_skills() -> None:
    marketplace = json.loads(_read(ROOT / ".claude-plugin" / "marketplace.json"))
    plugin = next(entry for entry in marketplace["plugins"] if entry["name"] == "amb")
    plugin_root = ROOT / plugin["source"]
    declared = sorted((plugin_root / path).resolve() for path in plugin["skills"])
    assert declared == sorted(path.resolve() for path in SKILLS.iterdir() if (path / "SKILL.md").is_file())


def test_amb_skill_names_every_server_tool() -> None:
    text = _read(AMB / "SKILL.md")
    tools_section = text.split("## Tools", 1)[1].split("\n## ", 1)[0]
    mentioned = _tools_in(tools_section)
    assert set(PUBLIC_TOOLS) | set(RUN_LEDGER_TOOLS) <= mentioned
    everyday_line = re.search(r"Six cover everyday work: ([^\n]+)", tools_section)
    assert everyday_line is not None
    assert _tools_in(everyday_line.group(1)) == EVERYDAY


def test_tool_matrix_has_one_section_per_server_tool() -> None:
    headers = re.findall(r"^### `(\w+)`\s*$", _read(AMB / "references" / "tool_matrix.md"), re.MULTILINE)
    assert sorted(headers) == sorted(PUBLIC_TOOLS + RUN_LEDGER_TOOLS)


def test_tool_profiles_list_the_server_order() -> None:
    text = _read(CONNECT / "references" / "tool_profiles.md")
    public = text.split("Public order:", 1)[1].split("Run ledger order", 1)[0]
    run_ledger = text.split("Run ledger order", 1)[1].split("\n## ", 1)[0]
    assert _ordered_tools(public) == PUBLIC_TOOLS
    assert _ordered_tools(run_ledger) == RUN_LEDGER_TOOLS
    everyday_row = re.search(r"\|\s*Everyday \(6\)\s*\|([^|]+)\|", text)
    assert everyday_row is not None
    assert _tools_in(everyday_row.group(1)) == EVERYDAY
    enabled = re.search(r'"enabledTools"\s*:\s*\[(.*?)\]', text, re.DOTALL)
    assert enabled is not None
    assert set(re.findall(r'"(\w+)"', enabled.group(1))) == EVERYDAY


def test_verification_expects_the_everyday_tools() -> None:
    line = re.search(r"Everyday expects ([^\n]+)", _read(CONNECT / "references" / "verification_and_repair.md"))
    assert line is not None
    assert _tools_in(line.group(1)) == EVERYDAY


def test_every_guidance_surface_asks_for_the_decision_shape() -> None:
    surfaces = {
        "server instructions": server_instructions(),
        "startup reminder": _startup_rules_text("project:demo"),
        "decision reminder": _decision_note("project:demo"),
        "managed rules block": render_managed_instruction_block("project:demo"),
    }
    for name, text in surfaces.items():
        assert DECISION_SHAPE in text, name
    assert "`record_type: decision` with `claim` and `reason`" in _read(AMB / "SKILL.md")


@pytest.mark.parametrize(
    "path",
    [
        AMB / "SKILL.md",
        AMB / "references" / "everyday_workflows.md",
        AMB / "references" / "record_templates.md",
        AMB / "references" / "revision_and_correction.md",
    ],
)
def test_skill_decision_examples_are_readable_by_the_decision_check(path: Path) -> None:
    examples = re.findall(r'(?:content|replacement_content)="(record_type: decision\\n[^"]+)"', _read(path))
    assert examples, f"{path.name} has no decision example"
    for raw in examples:
        record = parse_structured_content(raw.replace("\\n", "\n"))
        assert record.first("record_type") == "decision"
        assert record.first("claim")
        assert record.first("reason")


def test_server_instructions_point_to_the_skill() -> None:
    server = create_mcp_server()
    assert server.instructions == server_instructions()
    assert SKILL_INSTALL_COMMAND in server.instructions
    assert DEFAULT_NAMESPACE_RULE in server.instructions
    assert len(server.instructions.split()) <= 125


def test_server_instructions_cover_every_moment() -> None:
    words = {
        "session_start": "when a task starts",
        "prompt_intent": "asks why or reports a bug",
        "first_write": "before the first file change",
        "repeated_failure": "after two failed fixes",
        "subagent_handoff": "subagents",
        "decision_stated": "states a lasting decision",
    }
    assert set(words) == set(TRIGGER_MOMENTS)
    for moment, phrase in words.items():
        assert phrase in server_instructions(), moment


def test_hooks_reference_covers_every_moment_and_client() -> None:
    text = _read(CONNECT / "references" / "lifecycle_and_hooks.md")
    for moment in TRIGGER_MOMENTS:
        assert f"`{moment}`" in text, moment
    for client in SUPPORTED_TRIGGER_CLIENTS:
        assert re.search(rf"^\|\s*`{re.escape(client)}`\s*\|", text, re.MULTILINE), client


def test_skill_links_resolve() -> None:
    for page in SKILLS.rglob("*.md"):
        for target in re.findall(r"\]\(([^)\s]+)\)", _read(page)):
            if target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            assert (page.parent / target.split("#", 1)[0]).exists(), f"{page.relative_to(ROOT)} -> {target}"


def _install_skill(root: Path, name: str, version: str | None) -> Path:
    path = root / ".claude" / "skills" / name / "SKILL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    stated = f"metadata:\n  amb-version: {version}\n" if version else "version: 1.2.0\n"
    path.write_text(f"---\nname: {name}\n{stated}---\n", encoding="utf-8")
    return path


def test_skill_hint_asks_to_install_or_update(tmp_path: Path) -> None:
    project, home = tmp_path / "project", tmp_path / "home"
    project.mkdir()
    home.mkdir()

    def hint() -> str:
        return skill_hint(cwd=project, home=home) or ""

    assert SKILL_INSTALL_COMMAND in hint()

    old = _install_skill(home, "amb", None)
    assert str(old) in hint() and hint().endswith("Agent-Memory-Bridge -g --skill amb")

    _install_skill(home, "amb", package_version())
    assert hint() == ""

    # The command names the skill that is old, not always `amb`.
    _install_skill(project, "amb-connect", "0.39.0")
    assert hint().endswith("Agent-Memory-Bridge --skill amb-connect")


def test_skill_hint_leaves_a_newer_skill_alone(tmp_path: Path) -> None:
    _install_skill(tmp_path, "amb", "999.0.0")
    assert skill_hint(cwd=tmp_path, home=tmp_path / "home") is None


def test_an_unreadable_skill_does_not_fail_the_command(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def deny() -> str:
        raise PermissionError("skills folder")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("agent_mem_bridge.agent_guidance.skill_hint", deny)
    assert main(["triggers", "install", "cursor"]) == 0


def test_documented_commands_parse() -> None:
    parser = _build_parser()
    commands: set[str] = set()
    for page in SKILLS.rglob("*.md"):
        text = _read(page).replace("\\\n", " ")
        commands.update(re.findall(r"uvx agent-memory-bridge ([a-z][^`\n#]*)", text))
    assert len(commands) > 20
    for command in sorted(commands):
        concrete = command.replace("<client>", "cursor").replace("<A>", "cursor").replace("<B>", "codex")
        parser.parse_args(shlex.split(concrete))
