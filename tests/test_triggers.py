from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from agent_mem_bridge import triggers
from agent_mem_bridge.cli import main
from agent_mem_bridge.lifecycle_activation import activate
from agent_mem_bridge.project_resolution import default_project_namespace
from agent_mem_bridge.repository_snapshot_store import RepositorySnapshotStore, repository_identity
from agent_mem_bridge.service_lock import ServiceFileLock
from agent_mem_bridge.triggers import (
    FAIL_OPEN,
    MANAGED_BLOCK_START,
    SUPPORTED_TRIGGER_CLIENTS,
    TRIGGER_CAPABILITY_MATRIX,
    TRIGGER_MOMENTS,
    _hook_command_string,
    _split_hook_command,
    _state_file_path,
    build_trigger_matrix_report,
    install_client_triggers,
    is_scratch_path,
    render_managed_instruction_block,
    render_trigger_matrix_markdown,
    resolve_trigger_namespace,
    run_trigger_hook,
    verify_client_triggers,
)


def test_trigger_capability_matrix_has_all_36_cells_and_honest_support_levels() -> None:
    report = build_trigger_matrix_report()
    assert report["cell_count"] == 36
    assert tuple(report["clients"]) == SUPPORTED_TRIGGER_CLIENTS
    assert tuple(report["moments"]) == TRIGGER_MOMENTS

    # Verify honest non-native cells per Klaus audit
    assert TRIGGER_CAPABILITY_MATRIX["cursor"]["prompt_intent"]["support"] == "deferred_hook"
    assert TRIGGER_CAPABILITY_MATRIX["cursor"]["subagent_handoff"]["support"] == "instruction_rule"
    assert TRIGGER_CAPABILITY_MATRIX["vscode"]["prompt_intent"]["support"] == "deferred_hook"
    assert TRIGGER_CAPABILITY_MATRIX["codex"]["session_start"]["support"] == "trust_gated_hook"
    assert TRIGGER_CAPABILITY_MATRIX["codex"]["first_write"]["support"] == "instruction_rule"
    assert TRIGGER_CAPABILITY_MATRIX["opencode"]["session_start"]["support"] == "native_hook"
    assert TRIGGER_CAPABILITY_MATRIX["cline"]["decision_stated"]["support"] == "instruction_rule"
    assert TRIGGER_CAPABILITY_MATRIX["cursor"]["decision_stated"]["support"] == "deferred_hook"
    for moment in TRIGGER_MOMENTS:
        assert TRIGGER_CAPABILITY_MATRIX["cline"][moment]["support"] == "instruction_rule"

    markdown = render_trigger_matrix_markdown(report)
    assert "`deferred_hook`" in markdown
    assert "`trust_gated_hook`" in markdown
    assert "`instruction_rule`" in markdown


def test_vendor_hook_payloads_into_core_lifecycle_hook_stay_ignored() -> None:
    claude_payload = {
        "hook_event_name": "UserPromptSubmit",
        "session_id": "s-1",
        "prompt": "Why did we choose SQLite WAL?",
        "transcript_path": "/tmp/transcript.jsonl",
    }
    cursor_payload = {
        "hook_event_name": "sessionStart",
        "conversation_id": "c-1",
    }
    assert activate(claude_payload).kind == "ignore"
    assert activate(cursor_payload).kind == "ignore"


@pytest.mark.parametrize("client", SUPPORTED_TRIGGER_CLIENTS)
def test_all_five_clients_pass_trigger_self_test_and_leak_no_private_namespaces(tmp_path: Path, client: str) -> None:
    paths = {"cwd": tmp_path / "repo", "home": tmp_path / "home"}
    missing = verify_client_triggers(client, **paths)
    assert missing["ok"] is False
    assert f"run `triggers install {client}`" in missing["checks"][-1]["error"]

    install_client_triggers(client, **paths)
    result = verify_client_triggers(client, bridge_home=tmp_path / "amb-home", **paths)
    assert result["ok"] is True, json.dumps(result, indent=2)
    serialized = json.dumps(result)
    assert "cole-" not in serialized


def test_trigger_state_uses_sha256_filenames_and_fails_open_on_lock_contention(tmp_path: Path) -> None:
    bridge_home = tmp_path / "amb-home"
    # Distinct session IDs that only differ in punctuation must not collide
    path_a = _state_file_path(bridge_home, "claude-code", "session:alpha/1")
    path_b = _state_file_path(bridge_home, "claude-code", "session_alpha_1")
    assert path_a != path_b

    # Hold the lock on session state and verify run_trigger_hook fails open (returns {} or {"continue": True})
    path_a.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path_a.with_suffix(".lock")
    with ServiceFileLock(lock_path):
        claude_res = run_trigger_hook(
            "claude-code",
            {
                "hook_event_name": "PreToolUse",
                "session_id": "session:alpha/1",
                "tool_name": "Write",
                "tool_input": {"file_path": "/workspace/src/app.py"},
            },
            bridge_home=bridge_home,
        )
        cursor_res = run_trigger_hook(
            "cursor",
            {
                "hook_event_name": "beforeSubmitPrompt",
                "conversation_id": "session:alpha/1",
                "prompt": "Why did this fail?",
            },
            bridge_home=bridge_home,
        )
    assert claude_res == {}
    assert cursor_res == {"continue": True}


def test_cross_platform_scratch_path_detection() -> None:
    assert is_scratch_path("/tmp/scratch.py") is True
    assert is_scratch_path("/private/tmp/test.txt") is True
    assert is_scratch_path("C:\\Users\\alice\\AppData\\Local\\Temp\\scratch.py") is True
    assert is_scratch_path("/workspace/src/agent_mem_bridge/cli.py") is False


@pytest.mark.parametrize("client", SUPPORTED_TRIGGER_CLIENTS)
def test_install_client_triggers_preserves_existing_hooks_and_is_idempotent(tmp_path: Path, client: str) -> None:
    workspace = tmp_path / "repo"
    user_home = tmp_path / "home"
    workspace.mkdir()
    user_home.mkdir()

    if client == "claude-code":
        settings = workspace / ".claude" / "settings.json"
        settings.parent.mkdir(parents=True)
        settings.write_text(
            json.dumps(
                {
                    "model": "sonnet",
                    "hooks": {
                        "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "echo existing"}]}]
                    },
                }
            ),
            encoding="utf-8",
        )
    elif client == "cursor":
        hooks = workspace / ".cursor" / "hooks.json"
        hooks.parent.mkdir(parents=True)
        hooks.write_text(
            json.dumps({"version": 1, "hooks": {"sessionStart": [{"command": "echo other"}]}}),
            encoding="utf-8",
        )
    elif client == "codex":
        codex_dir = workspace / ".codex"
        codex_dir.mkdir(parents=True)
        (codex_dir / "config.toml").write_text("[features]\nhooks = false\n", encoding="utf-8")
        (codex_dir / "hooks.json").write_text(
            json.dumps(
                {"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "echo existing-codex"}]}]}}
            ),
            encoding="utf-8",
        )
    elif client == "vscode":
        vs_hooks = workspace / ".github" / "hooks" / "amb-triggers.json"
        vs_hooks.parent.mkdir(parents=True)
        vs_hooks.write_text(
            json.dumps({"hooks": {"sessionStart": [{"type": "command", "command": "echo existing-vscode"}]}}),
            encoding="utf-8",
        )

    first = install_client_triggers(client, scope="project", cwd=workspace, home=user_home)
    second = install_client_triggers(client, scope="project", cwd=workspace, home=user_home)
    assert first["ok"] is True
    assert second["ok"] is True

    for file_path in second["files"]:
        text = Path(file_path).read_text(encoding="utf-8")
        assert "cole-" not in text
        if file_path.endswith(".md"):
            assert text.count(MANAGED_BLOCK_START) == 1

    if client == "claude-code":
        parsed = json.loads((workspace / ".claude" / "settings.json").read_text(encoding="utf-8"))
        assert parsed["model"] == "sonnet"
        pre_entries = parsed["hooks"]["PreToolUse"]
        assert any("echo existing" in json.dumps(item) for item in pre_entries)
        amb_write_entries = [
            item for item in pre_entries if item.get("matcher") == "Edit|Write|NotebookEdit|MultiEdit|Bash"
        ]
        assert len(amb_write_entries) == 1
        claude_denied_1 = run_trigger_hook(
            "claude-code",
            {"hook_event_name": "PostToolUseFailure", "session_id": "c-perm", "error": "Permission denied by user"},
            bridge_home=tmp_path / "c-perm-home",
        )
        claude_empty = run_trigger_hook(
            "claude-code",
            {"hook_event_name": "PostToolUseFailure", "session_id": "c-perm", "error": "   "},
            bridge_home=tmp_path / "c-perm-home",
        )
        claude_real_1 = run_trigger_hook(
            "claude-code",
            {"hook_event_name": "PostToolUseFailure", "session_id": "c-perm", "error": "AssertionError"},
            bridge_home=tmp_path / "c-perm-home",
        )
        claude_real_2 = run_trigger_hook(
            "claude-code",
            {"hook_event_name": "PostToolUseFailure", "session_id": "c-perm", "error": "AssertionError"},
            bridge_home=tmp_path / "c-perm-home",
        )
        assert claude_denied_1 == {} and claude_empty == {} and claude_real_1 == {}
        assert "additionalContext" in (claude_real_2.get("hookSpecificOutput") or {})
    elif client == "codex":
        assert any("features" in w for w in first["warnings"])
        assert any("/hooks" in w for w in first["warnings"])
        codex_hooks = json.loads((workspace / ".codex" / "hooks.json").read_text(encoding="utf-8"))
        assert "echo existing-codex" in json.dumps(codex_hooks["hooks"]["SessionStart"])
    elif client == "cursor":
        denied_1 = run_trigger_hook(
            "cursor",
            {"hook_event_name": "postToolUseFailure", "conversation_id": "perm-1", "failure_type": "permission_denied"},
            bridge_home=tmp_path / "perm-home",
        )
        denied_2 = run_trigger_hook(
            "cursor",
            {
                "hook_event_name": "postToolUseFailure",
                "conversation_id": "perm-1",
                "error_message": "Permission denied by user",
            },
            bridge_home=tmp_path / "perm-home",
        )
        empty_err = run_trigger_hook(
            "cursor",
            {"hook_event_name": "postToolUseFailure", "conversation_id": "perm-1", "error_message": "   "},
            bridge_home=tmp_path / "perm-home",
        )
        real_fail_1 = run_trigger_hook(
            "cursor",
            {"hook_event_name": "postToolUseFailure", "conversation_id": "perm-1", "error_message": "AssertionError"},
            bridge_home=tmp_path / "perm-home",
        )
        real_fail_2 = run_trigger_hook(
            "cursor",
            {"hook_event_name": "postToolUseFailure", "conversation_id": "perm-1", "error_message": "AssertionError"},
            bridge_home=tmp_path / "perm-home",
        )
        assert denied_1 == {} and denied_2 == {} and empty_err == {} and real_fail_1 == {}
        assert "additional_context" in real_fail_2
        spaced_dir = tmp_path / "path with spaces"
        spaced_dir.mkdir()
        spaced_py = spaced_dir / "python3"
        spaced_py.write_text("", encoding="utf-8")
        assert _hook_command_string(spaced_py, "cursor").startswith(f'"{spaced_py.resolve()}"')
        with pytest.raises(ValueError, match="must not contain quotes or newline"):
            _hook_command_string(tmp_path / 'bad"quote', "cursor")
        with pytest.raises(ValueError, match="must not contain quotes or newline"):
            _hook_command_string(tmp_path / "bad\nline", "cursor")
    elif client == "vscode":
        vs_parsed = json.loads((workspace / ".github" / "hooks" / "amb-triggers.json").read_text(encoding="utf-8"))
        assert "echo existing-vscode" in json.dumps(vs_parsed["hooks"]["sessionStart"])
        vs_denied_1 = run_trigger_hook(
            "vscode",
            {"hook_event_name": "postToolUse", "session_id": "vs-perm", "isError": True, "error": "Permission denied"},
            bridge_home=tmp_path / "vs-perm-home",
        )
        vs_empty = run_trigger_hook(
            "vscode",
            {"hook_event_name": "postToolUse", "session_id": "vs-perm", "isError": True, "error": "   "},
            bridge_home=tmp_path / "vs-perm-home",
        )
        vs_real_1 = run_trigger_hook(
            "vscode",
            {"hook_event_name": "postToolUse", "session_id": "vs-perm", "isError": True, "error": "AssertionError"},
            bridge_home=tmp_path / "vs-perm-home",
        )
        vs_real_2 = run_trigger_hook(
            "vscode",
            {"hook_event_name": "postToolUse", "session_id": "vs-perm", "isError": True, "error": "AssertionError"},
            bridge_home=tmp_path / "vs-perm-home",
        )
        assert vs_denied_1 == {} and vs_empty == {} and vs_real_1 == {}
        assert "additionalContext" in vs_real_2


def test_cli_triggers_and_trigger_hook_entrypoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["triggers", "matrix", "--json"]) == 0
    matrix_out = json.loads(capsys.readouterr().out)
    assert matrix_out["cell_count"] == 36

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    for scope in ("project", "user"):
        assert main(["triggers", "test", "claude-code", "--scope", scope]) == 1
        assert "ok=false\nfailed=installed_command no AMB triggers in" in capsys.readouterr().out
        assert main(["triggers", "install", "claude-code", "--scope", scope]) == 0
        capsys.readouterr()
        assert main(["triggers", "test", "claude-code", "--scope", scope, "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["ok"] is True

    monkeypatch.setattr(
        "sys.stdin",
        type(
            "FakeStdin",
            (),
            {"read": lambda self: json.dumps({"hook_event_name": "SessionStart", "session_id": "cli-1"})},
        )(),
    )
    assert main(["trigger-hook", "--client", "claude-code"]) == 0
    hook_out = json.loads(capsys.readouterr().out)
    assert "additionalContext" in hook_out["hookSpecificOutput"]
    assert "cole-" not in render_managed_instruction_block("project:demo")


def test_cli_triggers_install_lists_written_files_and_dirty_worktree_note(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    assert main(["triggers", "install", "claude-code", "--yes"]) == 0
    out = capsys.readouterr().out
    written = workspace / ".claude" / "settings.json"
    assert written.is_file()
    assert f"file={written}" in out
    assert "worktree dirty" in out
    assert "`explore`/`inspect`" in out
    assert "files=1" in out


def test_split_hook_command_preserves_windows_backslashes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "name", "nt")
    unquoted = r"C:\Tools\Python\python.exe -I -m agent_mem_bridge"
    spaced = r"C:\Program Files\Python\python.exe -I -m agent_mem_bridge"
    quoted = '"C:\\Program Files\\Python 3\\python.exe" -I -m agent_mem_bridge trigger-hook --client cursor'
    assert _split_hook_command(unquoted)[0] == r"C:\Tools\Python\python.exe"
    assert _split_hook_command(spaced)[:2] == [r"C:\Program", r"Files\Python\python.exe"]
    assert _split_hook_command(quoted)[0] == r"C:\Program Files\Python 3\python.exe"
    assert _split_hook_command(quoted)[-1] == "cursor"


def test_hook_command_string_preserves_symlinked_venv_python(tmp_path: Path) -> None:
    venv_python = tmp_path / ".amb-venv" / "bin" / "python"
    venv_python.parent.mkdir(parents=True)
    venv_python.symlink_to(sys.executable)
    command = _hook_command_string(venv_python, "claude-code")
    assert command.startswith(f"{venv_python} -I -m agent_mem_bridge")
    assert not command.startswith(str(Path(sys.executable).resolve()))


def test_hook_command_string_uses_uvx_when_running_from_uv_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "executable", str(tmp_path / "uv" / "archive-v0" / "abc" / "bin" / "python"))
    uvx = tmp_path / "bin" / ("uvx.exe" if os.name == "nt" else "uvx")  # shutil.which needs a PATHEXT suffix on Windows
    uvx.parent.mkdir()
    uvx.write_text("#!/bin/sh\n", encoding="utf-8")
    uvx.chmod(0o755)
    monkeypatch.setenv("PATH", str(uvx.parent))
    command = _hook_command_string(None, "claude-code")
    assert command.startswith(f"{uvx.resolve()} agent-memory-bridge@")
    assert command.endswith(" trigger-hook --client claude-code" + FAIL_OPEN)


@pytest.mark.parametrize("client", ["claude-code", "cursor", "codex", "vscode"])
@pytest.mark.parametrize(
    "shell", [["sh", "-c"], ["powershell", "-NoProfile", "-Command"], ["pwsh", "-NoProfile", "-Command"]]
)
def test_a_hook_that_cannot_start_does_not_block_the_client(
    client: str, shell: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if shutil.which(shell[0]) is None or (os.name == "nt" and client != "claude-code"):
        pytest.skip("this client does not run its hooks in this shell here")
    launcher = [sys.executable, "missing.py"]  # Exits with 2, like `uvx` without a network.
    assert subprocess.run(launcher, cwd=tmp_path, capture_output=True).returncode == 2
    monkeypatch.setattr(triggers, "bridge_launch_argv", lambda _python: launcher)
    command = _hook_command_string(None, client)
    assert subprocess.run([*shell, command], cwd=tmp_path, capture_output=True).returncode == 0


def _claude_code_runs(matcher: str, tool_name: str) -> bool:
    """How Claude Code reads a matcher: a list of exact names, or else an unanchored regular expression."""
    if re.fullmatch(r"[\w\-|, ]+", matcher):
        return tool_name in re.split(r"[|,]", matcher)
    return re.search(matcher, tool_name) is not None


@pytest.mark.parametrize("server", ["agent-memory-bridge", "plugin_amb_agent-memory-bridge"])
def test_claude_code_counts_a_recall_only_when_it_worked(server: str, tmp_path: Path) -> None:
    result = install_client_triggers("claude-code", scope="project", cwd=tmp_path, home=tmp_path / "home")
    hooks = json.loads(Path(result["files"][0]).read_text(encoding="utf-8"))["hooks"]

    def run(event: str, tool_name: str, session_id: str, **more: Any) -> list[dict[str, Any]]:
        payload = {"hook_event_name": event, "session_id": session_id, "cwd": str(tmp_path)}
        payload |= {"tool_name": tool_name, "tool_input": {"file_path": "app.py"}, **more}
        return [
            run_trigger_hook("claude-code", payload, bridge_home=tmp_path / "amb")
            for entry in hooks.get(event, [])
            if "matcher" not in entry or _claude_code_runs(entry["matcher"], tool_name)
        ]

    def call(tool_name: str, session_id: str, *, works: bool) -> str:
        notes = run("PreToolUse", tool_name, session_id)
        if works:
            notes += run("PostToolUse", tool_name, session_id, tool_response='{"count": 0, "items": []}')
        else:
            notes += run("PostToolUseFailure", tool_name, session_id, error="AMB is not available")
        return json.dumps(notes)

    recall, no_recall, failed_twice = f"mcp__{server}__recall", "no AMB recall yet", "Two failed tool attempts"
    assert no_recall not in call(recall, "works", works=True)
    assert no_recall not in call("Edit", "works", works=False)
    assert failed_twice not in call(f"mcp__{server}__browse", "works", works=True)
    assert failed_twice not in call("Edit", "works", works=False)
    assert failed_twice in call("Edit", "works", works=False)

    assert failed_twice not in call(recall, "fails", works=False)
    assert failed_twice in call(recall, "fails", works=False)
    assert no_recall in call("Edit", "fails", works=True)

    # Managed settings also run PostToolUse after some failed calls. The response is then the text of the error.
    run("PostToolUse", recall, "managed", tool_response="MCP error -32000: Connection closed")
    assert no_recall in call("Edit", "managed", works=True)

    for other in ("Edit", "Read", "Bash", f"mcp__{server}__store", "mcp__other__recall"):
        assert run("PostToolUse", other, "other") == []
    for other in (recall, "Read", "TodoWrite", "BashOutput"):
        assert run("PreToolUse", other, "other") == []


@pytest.mark.parametrize(("client", "event"), [("claude-code", "PreToolUse"), ("codex", "SessionStart")])
def test_reinstall_keeps_your_commands_in_a_group_with_an_older_amb_command(
    client: str, event: str, tmp_path: Path
) -> None:
    old = {"type": "command", "command": f"uvx agent-memory-bridge@0.45.1 trigger-hook --client {client}"}
    mine, also_mine = ({"type": "command", "command": f"echo {name}", "timeout": 5} for name in ("mine", "also mine"))
    file = Path(install_client_triggers(client, scope="project", cwd=tmp_path, home=tmp_path / "home")["files"][0])
    fresh = json.loads(file.read_text(encoding="utf-8"))["hooks"]
    group = {"matcher": "Edit|Write", "hooks": [mine, old, also_mine]}
    before = {event: [{"hooks": [old]}, group, {"hooks": [mine]}], "Stop": [{"hooks": [old, mine]}]}
    file.write_text(json.dumps({"hooks": before}), encoding="utf-8")
    for _ in range(2):
        install_client_triggers(client, scope="project", cwd=tmp_path, home=tmp_path / "home")
        after = json.loads(file.read_text(encoding="utf-8"))["hooks"]
        assert after[event] == [{**group, "hooks": [mine, also_mine]}, {"hooks": [mine]}, *fresh[event]]
        assert after["Stop"] == [{"hooks": [mine]}]


@pytest.mark.parametrize(("client", "event"), [("cursor", "postToolUse"), ("vscode", "postToolUse")])
def test_reinstall_keeps_your_commands_next_to_an_older_amb_command(client: str, event: str, tmp_path: Path) -> None:
    old = {"command": f"uvx agent-memory-bridge@0.45.1 trigger-hook --client {client}"}
    mine, also_mine = {"command": "echo mine", "matcher": "Shell"}, {"command": "echo also mine"}
    file = Path(install_client_triggers(client, scope="project", cwd=tmp_path, home=tmp_path / "home")["files"][0])
    fresh = json.loads(file.read_text(encoding="utf-8"))["hooks"]
    file.write_text(json.dumps({"version": 1, "hooks": {event: [mine, old, also_mine]}}), encoding="utf-8")
    install_client_triggers(client, scope="project", cwd=tmp_path, home=tmp_path / "home")
    assert json.loads(file.read_text(encoding="utf-8"))["hooks"][event] == [mine, also_mine, *fresh[event]]


def test_reinstall_replaces_the_hooks_of_an_older_version(tmp_path: Path) -> None:
    settings = tmp_path / ".claude" / "settings.json"
    settings.parent.mkdir()
    old = {
        "hooks": [{"type": "command", "command": "uvx agent-memory-bridge@0.45.1 trigger-hook --client claude-code"}]
    }
    mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}
    settings.write_text(
        json.dumps(
            {"hooks": {"PreToolUse": [{**old, "matcher": "Edit|Write"}, mine, {**old, "matcher": "Task|Agent"}]}}
        ),
        encoding="utf-8",
    )
    install_client_triggers("claude-code", scope="project", cwd=tmp_path, home=tmp_path / "home")
    entries = json.loads(settings.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    assert entries[0] == mine
    assert [entry["matcher"] for entry in entries[1:]] == list(triggers._CLAUDE_CODE_TOOL_MATCHERS)
    assert "@0.45.1 trigger-hook" not in json.dumps(entries)


def test_verify_client_triggers_fails_when_installed_hook_command_is_broken(tmp_path: Path) -> None:
    workspace = tmp_path / "repo"
    hooks_path = workspace / ".cursor" / "hooks.json"
    hooks_path.parent.mkdir(parents=True)
    broken = tmp_path / "broken-python"
    broken.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    broken.chmod(0o755)
    hooks_path.write_text(
        json.dumps(
            {
                "version": 1,
                "hooks": {
                    "sessionStart": [
                        {"command": f"{broken} -I -m agent_mem_bridge trigger-hook --client cursor{FAIL_OPEN}"},
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    result = verify_client_triggers(
        "cursor",
        bridge_home=tmp_path / "amb-home",
        cwd=workspace,
        home=tmp_path / "home",
    )
    assert result["ok"] is False
    installed = next(item for item in result["checks"] if item["moment"] == "installed_command")
    assert installed["installed"] is True
    assert installed["ok"] is False
    assert "error" in installed
    assert str(broken) in installed["command"]


def test_install_opencode_triggers_writes_plugin_and_agents_md_for_project_and_user_scopes(tmp_path: Path) -> None:
    workspace = tmp_path / "repo"
    home = tmp_path / "home"
    workspace.mkdir()
    home.mkdir()

    proj = install_client_triggers("opencode", scope="project", cwd=workspace, home=home)
    assert proj["ok"] is True
    assert proj["delivery_mode"] == "native_hooks_plus_instructions"
    proj_plugin = workspace / ".opencode" / "plugins" / "amb-triggers.js"
    proj_agents = workspace / "AGENTS.md"
    assert proj_plugin.is_file()
    assert proj_agents.is_file()
    assert "trigger-hook --client opencode" in proj_plugin.read_text(encoding="utf-8")
    assert MANAGED_BLOCK_START in proj_agents.read_text(encoding="utf-8")

    user = install_client_triggers("open-code", scope="user", cwd=workspace, home=home)
    assert user["ok"] is True
    assert user["client"] == "opencode"
    user_plugin = home / ".config" / "opencode" / "plugins" / "amb-triggers.js"
    user_agents = home / ".config" / "opencode" / "AGENTS.md"
    assert user_plugin.is_file()
    assert user_agents.is_file()

    verified = verify_client_triggers("opencode", bridge_home=tmp_path / "amb-home", cwd=workspace, home=home)
    assert verified["ok"] is True
    installed = next(item for item in verified["checks"] if item["moment"] == "installed_command")
    assert installed["installed"] is True
    assert installed["ok"] is True

    # The plugin is a copy, so upgrading AMB leaves the old one in place.
    proj_plugin.write_text(proj_plugin.read_text(encoding="utf-8") + "// older\n", encoding="utf-8")
    outdated = verify_client_triggers("opencode", bridge_home=tmp_path / "amb-home", cwd=workspace, home=home)
    installed = next(item for item in outdated["checks"] if item["moment"] == "installed_command")
    assert outdated["ok"] is False
    assert "`triggers install opencode` again" in installed["error"]


def test_opencode_lowercase_tools_and_filepath_trigger_first_write(tmp_path: Path) -> None:
    bridge_home = tmp_path / "amb-home"
    scratch_write = run_trigger_hook(
        "opencode",
        {
            "hook_event_name": "PreToolUse",
            "session_id": "oc-1",
            "tool_name": "write",
            "tool_input": {"filePath": "/tmp/scratch.md"},
        },
        bridge_home=bridge_home,
    )
    assert scratch_write == {}

    real_write = run_trigger_hook(
        "opencode",
        {
            "hook_event_name": "PreToolUse",
            "session_id": "oc-1",
            "tool_name": "edit",
            "tool_input": {"filePath": "/workspace/src/app.py"},
        },
        bridge_home=bridge_home,
    )
    assert "First file write this session" in real_write["hookSpecificOutput"]["additionalContext"]


# Calls the installed plugin the way OpenCode 1.x does: the same hooks, order and message shapes,
# recorded from a live run. It prints the messages each request would send to the model.
_OPENCODE_HOST = """
import { pathToFileURL } from "node:url";
const [pluginPath, directory] = process.argv.slice(2);
const { default: plugin } = await import(pathToFileURL(pluginPath));
const hooks = await plugin({ directory, worktree: "/" });
const sessionID = "ses_1";
const history = [];

async function prompt(id, parts) {
  const message = { id, role: "user", sessionID };
  await hooks["chat.message"]({ sessionID }, { message, parts });
  history.push({ info: message, parts });
}
async function tool(callID, name, args, { error, output, metadata } = {}) {
  await hooks["tool.execute.before"]({ tool: name, sessionID, callID }, { args });
  const result = { title: "", output: output || "", metadata: metadata || {} };
  if (!error) await hooks["tool.execute.after"]({ tool: name, sessionID, callID, args }, result);
  const state = error ? { status: "error", error } : { status: "completed", output: result.output };
  const part = { id: `prt_${callID}`, sessionID, callID, type: "tool", tool: name, state };
  history.push({ info: { id: `msg_${callID}`, role: "assistant", sessionID }, parts: [part] });
}
async function request() {
  const messages = structuredClone(history);
  await hooks["experimental.chat.messages.transform"]({}, { messages });
  return messages.map((m) => m.parts.map((p) => p.text || p.state?.output || p.state?.error || ""));
}

const text = (value, extra) => ({ type: "text", text: value, ...extra });
await prompt("msg_1", [text("From now on use pnpm."), text("why did it crash", { synthetic: true })]);
const seen = { hooks: Object.keys(hooks), stored: structuredClone(history) };
seen.prompt = await request();
await tool("call_1", "edit", { filePath: "/workspace/app.py" }, { error: "File not found" });
await tool("call_2", "bash", { command: "ls" }, { error: "The user rejected permission to use this specific tool call." });
seen.oneFailure = await request();
await tool("call_3", "bash", { command: "npm test" }, { output: "1 failed", metadata: { exit: 1 } });
seen.twoFailures = await request();
seen.again = await request();
console.log(JSON.stringify(seen));
"""


def _run_opencode_host(tmp_path: Path, workspace: Path) -> dict[str, Any]:
    host = tmp_path / "host.mjs"
    host.write_text(_OPENCODE_HOST, encoding="utf-8")
    plugin = tmp_path / "amb-triggers.mjs"
    text = (workspace / ".opencode" / "plugins" / "amb-triggers.js").read_text(encoding="utf-8")
    assert "HOOK_TIMEOUT_MS = 4000" in text  # longer here: a busy CI machine can start Python slowly
    plugin.write_text(text.replace("HOOK_TIMEOUT_MS = 4000", "HOOK_TIMEOUT_MS = 30000"), encoding="utf-8")
    completed = subprocess.run(
        ["node", str(host), str(plugin), str(workspace)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "AGENT_MEMORY_BRIDGE_HOME": str(tmp_path / "amb-home")},
        timeout=180,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js to run the OpenCode plugin")
def test_opencode_plugin_shows_each_note_to_the_agent_and_only_to_the_agent(tmp_path: Path) -> None:
    workspace = tmp_path / "My Repo"
    workspace.mkdir()
    install_client_triggers("opencode", cwd=workspace, home=tmp_path / "home")

    seen = _run_opencode_host(tmp_path, workspace)

    # The title request shares the session and is sent first, so nothing may wait in the system prompt
    # or in the stored message, where the title model would take it.
    assert "experimental.chat.system.transform" not in seen["hooks"]
    assert "[amb-trigger]" not in json.dumps(seen["stored"])

    prompt_note = seen["prompt"][0][-1]
    # Outside Git, OpenCode reports "/" as the worktree. The folder still names the project.
    assert "Agent Memory Bridge is connected" in prompt_note
    assert "`project:my-repo`" in prompt_note
    assert "lasting project decision. If it does" in prompt_note
    assert "history/bug/resume" not in prompt_note  # that text was a file OpenCode attached

    _, edit, denied = seen["oneFailure"]
    assert "First file write this session" in edit[0]
    assert "Two failed tool attempts" not in json.dumps(seen["oneFailure"])
    assert "[amb-trigger]" not in denied[0]

    assert "Two failed tool attempts" in seen["twoFailures"][3][0]
    assert seen["twoFailures"][0] == seen["prompt"][0]
    assert seen["twoFailures"][1] == edit
    assert seen["again"] == seen["twoFailures"]


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js to run the OpenCode plugin")
def test_opencode_plugin_leaves_the_session_alone_when_the_hook_command_fails(tmp_path: Path) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    install_client_triggers("opencode", cwd=workspace, home=tmp_path / "home")
    plugin = workspace / ".opencode" / "plugins" / "amb-triggers.js"
    # Exits at once without reading stdin.
    broken = json.dumps([sys.executable, "-c", "raise SystemExit(1)"])
    text = re.sub(
        r"(?m)^const AMB_TRIGGER_HOOK_ARGV = .*$",
        lambda _: f"const AMB_TRIGGER_HOOK_ARGV = {broken};",
        plugin.read_text(encoding="utf-8"),
    )
    plugin.write_text(text, encoding="utf-8")

    seen = _run_opencode_host(tmp_path, workspace)

    assert "[amb-trigger]" not in json.dumps(seen)
    assert seen["again"][3] == ["1 failed"]


@pytest.mark.parametrize(
    ("prompt", "is_decision"),
    [
        ("From now on use pnpm, npm breaks the lockfile.", True),
        ("以后统一用 pnpm，npm 会把 lockfile 弄乱", True),
        ("We decided to drop Python 3.10.", True),
        ("把这个函数改成异步的", False),
        ("Switch this call to the async client.", False),
    ],
)
def test_decision_prompts_store_without_asking_and_edit_requests_do_not(
    tmp_path: Path, prompt: str, is_decision: bool
) -> None:
    out = run_trigger_hook(
        "claude-code",
        {"hook_event_name": "UserPromptSubmit", "session_id": "s-decision", "prompt": prompt},
        bridge_home=tmp_path,
    )
    context = str((out.get("hookSpecificOutput") or {}).get("additionalContext") or "")
    assert ("lasting project decision" in context) is is_decision
    if is_decision:
        assert "without asking" in context
        assert "ask the user once" in context


def test_cursor_defers_the_decision_note_to_the_next_tool_event_once(tmp_path: Path) -> None:
    base = {"conversation_id": "c-decision"}
    run_trigger_hook(
        "cursor",
        {**base, "hook_event_name": "beforeSubmitPrompt", "prompt": "从现在起不要再用 npm"},
        bridge_home=tmp_path,
    )
    tool_event = {**base, "hook_event_name": "postToolUse", "tool_name": "Read", "tool_input": {}}
    first = run_trigger_hook("cursor", tool_event, bridge_home=tmp_path)
    second = run_trigger_hook("cursor", tool_event, bridge_home=tmp_path)
    assert "lasting project decision" in str(first.get("additional_context") or "")
    assert "lasting project decision" not in str(second.get("additional_context") or "")


def test_no_client_blocks_the_end_of_a_turn_to_ask_for_confirmation(tmp_path: Path) -> None:
    assert run_trigger_hook("claude-code", {"hook_event_name": "Stop", "session_id": "s"}, bridge_home=tmp_path) == {}
    assert run_trigger_hook("codex", {"hook_event_name": "Stop", "session_id": "s"}, bridge_home=tmp_path) == {}
    assert run_trigger_hook("cursor", {"hook_event_name": "stop", "conversation_id": "s"}, bridge_home=tmp_path) == {}
    assert run_trigger_hook("vscode", {"hook_event_name": "agentStop", "session_id": "s"}, bridge_home=tmp_path) == {}
    block = render_managed_instruction_block("project:demo")
    assert "wait for user confirmation" not in block
    assert "without asking" in block


def test_reinstall_removes_stop_hooks_left_by_older_installs(tmp_path: Path) -> None:
    workspace = tmp_path / "repo"
    user_home = tmp_path / "home"
    workspace.mkdir()
    user_home.mkdir()
    settings = workspace / ".claude" / "settings.json"
    settings.parent.mkdir(parents=True)
    old_cmd = "agent-memory-bridge trigger-hook --client claude-code"
    settings.write_text(
        json.dumps(
            {
                "hooks": {
                    "Stop": [
                        {"hooks": [{"type": "command", "command": old_cmd}]},
                        {"hooks": [{"type": "command", "command": "echo mine"}]},
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    install_client_triggers("claude-code", scope="project", cwd=workspace, home=user_home)
    stop_entries = json.loads(settings.read_text(encoding="utf-8"))["hooks"]["Stop"]
    assert stop_entries == [{"hooks": [{"type": "command", "command": "echo mine"}]}]

    cursor_hooks = workspace / ".cursor" / "hooks.json"
    cursor_hooks.parent.mkdir(parents=True)
    cursor_hooks.write_text(
        json.dumps({"version": 1, "hooks": {"stop": [{"command": "x trigger-hook --client cursor", "loop_limit": 1}]}}),
        encoding="utf-8",
    )
    install_client_triggers("cursor", scope="project", cwd=workspace, home=user_home)
    assert "stop" not in json.loads(cursor_hooks.read_text(encoding="utf-8"))["hooks"]


def test_reminders_and_decision_export_use_the_same_default_namespace(tmp_path: Path) -> None:
    repo = tmp_path / "My_App"
    (repo / "src").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for folder in (repo, repo / "src"):
        assert resolve_trigger_namespace(folder) == "project:my-app"
        assert default_project_namespace(folder, snapshot_root=tmp_path / "snapshots") == "project:my-app"


def test_a_worktree_shares_the_main_checkouts_namespace(tmp_path: Path) -> None:
    def git(repo: Path, *args: str) -> None:
        subprocess.run(
            ["git", "-C", str(repo), "-c", "user.name=a", "-c", "user.email=a@example.invalid", *args], check=True
        )

    repo, module = tmp_path / "shop", tmp_path / "Pay_Lib"
    for folder in (repo, module):
        folder.mkdir()
        git(folder, "init", "-q")
        git(folder, "commit", "-q", "--allow-empty", "-m", "initial")
    worktree = repo / ".claude" / "worktrees" / "brave-fox"
    git(repo, "worktree", "add", "-q", str(worktree), "-b", "side")
    git(repo, "-c", "protocol.file.allow=always", "submodule", "--quiet", "add", str(module), "Pay_Lib")
    snapshots = tmp_path / "snapshots"

    assert default_project_namespace(worktree, snapshot_root=snapshots) == "project:shop"
    assert default_project_namespace(repo / "Pay_Lib", snapshot_root=snapshots) == "project:pay-lib"

    repository_id = repository_identity(repo)["repository_id"]
    RepositorySnapshotStore(snapshots).bind_namespace("project:storefront", repository_id)
    assert default_project_namespace(worktree, snapshot_root=snapshots) == "project:storefront"


def test_non_ascii_folder_names_get_separate_namespaces(tmp_path: Path) -> None:
    names = set()
    for folder in ("厨房", "客厅"):
        (tmp_path / folder).mkdir()
        names.add(resolve_trigger_namespace(tmp_path / folder))
    assert len(names) == 2 and "project:project" not in names


def test_user_wide_rules_do_not_name_one_project(tmp_path: Path) -> None:
    repo, home = tmp_path / "one-project", tmp_path / "home"
    repo.mkdir()
    install_client_triggers("codex", scope="user", cwd=repo, home=home)
    install_client_triggers("codex", cwd=repo, home=home)
    assert "one-project" not in (home / ".codex" / "AGENTS.md").read_text(encoding="utf-8")
    assert "`project:one-project`" in (repo / "AGENTS.md").read_text(encoding="utf-8")
