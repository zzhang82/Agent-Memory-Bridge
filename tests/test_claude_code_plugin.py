from __future__ import annotations

import json
from pathlib import Path

from agent_mem_bridge.mcp_boundary import package_version
from agent_mem_bridge.triggers import FAIL_OPEN, _merge_claude_settings_hooks

PLUGIN_DIR = Path(__file__).resolve().parents[1] / "plugins" / "amb"
PINNED = f"agent-memory-bridge@{package_version()}"


def _load(relative: str) -> dict:
    return json.loads((PLUGIN_DIR / relative).read_text(encoding="utf-8"))


def test_plugin_version_and_server_pin_match_the_package() -> None:
    assert _load(".claude-plugin/plugin.json")["version"] == package_version()
    server = _load(".mcp.json")["mcpServers"]["agent-memory-bridge"]
    assert server["command"] == "uvx"
    assert server["args"] == [PINNED]


def test_plugin_hooks_match_triggers_install_for_claude_code() -> None:
    expected = json.loads(
        _merge_claude_settings_hooks(
            Path("/nonexistent/settings.json"), f"uvx {PINNED} trigger-hook --client claude-code{FAIL_OPEN}"
        )
    )
    assert _load("hooks/hooks.json") == expected
