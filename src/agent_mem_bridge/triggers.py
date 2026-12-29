from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import sqlite3
import subprocess
import tempfile
import tomllib
from pathlib import Path
from typing import Any, Literal, Mapping

from .agent_guidance import DECISION_SHAPE, DEFAULT_NAMESPACE_RULE
from .connectors import (
    SUPPORTED_CONNECTOR_CLIENTS,
    ConnectorScope,
    bridge_launch_argv,
    normalize_connector_client,
)
from .paths import (
    resolve_bridge_db_path,
    resolve_bridge_home,
    resolve_remote_authority_url,
    resolve_repository_snapshot_root,
)
from .project_resolution import default_project_namespace
from .service_lock import ServiceFileLock, ServiceLockConflict

TriggerClient = Literal["claude-code", "cursor", "codex", "cline", "vscode", "opencode"]
TriggerMoment = Literal[
    "session_start",
    "prompt_intent",
    "first_write",
    "repeated_failure",
    "subagent_handoff",
    "decision_stated",
]

TRIGGER_MOMENTS: tuple[TriggerMoment, ...] = (
    "session_start",
    "prompt_intent",
    "first_write",
    "repeated_failure",
    "subagent_handoff",
    "decision_stated",
)
SUPPORTED_TRIGGER_CLIENTS: tuple[TriggerClient, ...] = (*SUPPORTED_CONNECTOR_CLIENTS, "opencode")
_TRIGGER_CLIENT_ALIASES: dict[str, TriggerClient] = {
    "opencode": "opencode",
    "open-code": "opencode",
    "open_code": "opencode",
}


def normalize_trigger_client(raw: str) -> TriggerClient:
    candidate = raw.strip().lower()
    if candidate in _TRIGGER_CLIENT_ALIASES:
        return _TRIGGER_CLIENT_ALIASES[candidate]
    try:
        return normalize_connector_client(raw)
    except ValueError as exc:
        supported = ", ".join(SUPPORTED_TRIGGER_CLIENTS)
        raise ValueError(f"Unsupported client '{raw}'. Supported clients: {supported}.") from exc


TRIGGER_MATRIX_SCHEMA = "amb.trigger-matrix.v1"
TRIGGER_INSTALL_SCHEMA = "amb.trigger-install.v1"
TRIGGER_TEST_SCHEMA = "amb.trigger-test.v1"

MANAGED_BLOCK_START = "<!-- AMB-TRIGGERS:START -->"
MANAGED_BLOCK_END = "<!-- AMB-TRIGGERS:END -->"

TRIGGER_CAPABILITY_MATRIX: dict[TriggerClient, dict[TriggerMoment, dict[str, str]]] = {
    "claude-code": {
        "session_start": {
            "support": "native_hook",
            "host_event": "SessionStart",
            "output_field": "hookSpecificOutput.additionalContext",
        },
        "prompt_intent": {
            "support": "native_hook",
            "host_event": "UserPromptSubmit",
            "output_field": "hookSpecificOutput.additionalContext",
        },
        "first_write": {
            "support": "native_hook",
            "host_event": "PreToolUse (Edit|Write|MultiEdit|NotebookEdit|Bash)",
            "output_field": "hookSpecificOutput.additionalContext",
        },
        "repeated_failure": {
            "support": "native_hook",
            "host_event": "PostToolUseFailure (2x executed-error counter)",
            "output_field": "hookSpecificOutput.additionalContext",
        },
        "subagent_handoff": {
            "support": "native_hook",
            "host_event": "PreToolUse (Task|Agent)",
            "output_field": "hookSpecificOutput.additionalContext",
        },
        "decision_stated": {
            "support": "native_hook",
            "host_event": "UserPromptSubmit",
            "output_field": "hookSpecificOutput.additionalContext",
        },
    },
    "cursor": {
        "session_start": {
            "support": "native_hook",
            "host_event": "sessionStart",
            "output_field": "additional_context",
        },
        "prompt_intent": {
            "support": "deferred_hook",
            "host_event": "beforeSubmitPrompt -> next postToolUse",
            "output_field": "additional_context (on next postToolUse)",
        },
        "first_write": {
            "support": "native_hook",
            "host_event": "postToolUse (after first real write)",
            "output_field": "additional_context",
        },
        "repeated_failure": {
            "support": "native_hook",
            "host_event": "postToolUseFailure (2x counter)",
            "output_field": "additional_context",
        },
        "subagent_handoff": {
            "support": "instruction_rule",
            "host_event": "sessionStart rules (subagentStart is allow/deny only)",
            "output_field": "additional_context (at sessionStart)",
        },
        "decision_stated": {
            "support": "deferred_hook",
            "host_event": "beforeSubmitPrompt -> next postToolUse",
            "output_field": "additional_context (on next postToolUse)",
        },
    },
    "codex": {
        "session_start": {
            "support": "trust_gated_hook",
            "host_event": "SessionStart (requires /hooks trust and features.hooks!=false)",
            "output_field": "hookSpecificOutput.additionalContext",
        },
        "prompt_intent": {
            "support": "trust_gated_hook",
            "host_event": "UserPromptSubmit (requires /hooks trust)",
            "output_field": "hookSpecificOutput.additionalContext",
        },
        "first_write": {
            "support": "instruction_rule",
            "host_event": "AGENTS.md managed trigger block",
            "output_field": "instruction_block",
        },
        "repeated_failure": {
            "support": "instruction_rule",
            "host_event": "AGENTS.md managed trigger block",
            "output_field": "instruction_block",
        },
        "subagent_handoff": {
            "support": "instruction_rule",
            "host_event": "AGENTS.md managed trigger block",
            "output_field": "instruction_block",
        },
        "decision_stated": {
            "support": "trust_gated_hook",
            "host_event": "UserPromptSubmit (requires /hooks trust)",
            "output_field": "hookSpecificOutput.additionalContext",
        },
    },
    "vscode": {
        "session_start": {
            "support": "native_hook",
            "host_event": "sessionStart (.github/hooks/amb-triggers.json)",
            "output_field": "additionalContext",
        },
        "prompt_intent": {
            "support": "deferred_hook",
            "host_event": "userPromptSubmitted (stdout ignored) -> next preToolUse/postToolUse",
            "output_field": "additionalContext (on next tool event)",
        },
        "first_write": {
            "support": "native_hook",
            "host_event": "preToolUse (always exits 0)",
            "output_field": "additionalContext",
        },
        "repeated_failure": {
            "support": "native_hook",
            "host_event": "postToolUse (2x failure counter)",
            "output_field": "additionalContext",
        },
        "subagent_handoff": {
            "support": "native_hook",
            "host_event": "subagentStart",
            "output_field": "additionalContext",
        },
        "decision_stated": {
            "support": "deferred_hook",
            "host_event": "userPromptSubmitted (stdout ignored) -> next preToolUse/postToolUse",
            "output_field": "additionalContext (on next tool event)",
        },
    },
    "cline": {
        "session_start": {
            "support": "instruction_rule",
            "host_event": ".clinerules/amb-triggers.md & .cline/rules/amb-triggers.md",
            "output_field": "instruction_block",
        },
        "prompt_intent": {
            "support": "instruction_rule",
            "host_event": ".clinerules/amb-triggers.md & .cline/rules/amb-triggers.md",
            "output_field": "instruction_block",
        },
        "first_write": {
            "support": "instruction_rule",
            "host_event": ".clinerules/amb-triggers.md & .cline/rules/amb-triggers.md",
            "output_field": "instruction_block",
        },
        "repeated_failure": {
            "support": "instruction_rule",
            "host_event": ".clinerules/amb-triggers.md & .cline/rules/amb-triggers.md",
            "output_field": "instruction_block",
        },
        "subagent_handoff": {
            "support": "instruction_rule",
            "host_event": ".clinerules/amb-triggers.md & .cline/rules/amb-triggers.md",
            "output_field": "instruction_block",
        },
        "decision_stated": {
            "support": "instruction_rule",
            "host_event": ".clinerules/amb-triggers.md & .cline/rules/amb-triggers.md",
            "output_field": "instruction_block",
        },
    },
    "opencode": {
        "session_start": {
            "support": "native_hook",
            "host_event": "chat.message (first message of a session) -> experimental.chat.messages.transform",
            "output_field": "messages[].parts (synthetic text)",
        },
        "prompt_intent": {
            "support": "native_hook",
            "host_event": "chat.message -> experimental.chat.messages.transform",
            "output_field": "messages[].parts (synthetic text)",
        },
        "first_write": {
            "support": "native_hook",
            "host_event": "tool.execute.before (edit|write|patch|multiedit|apply_patch|delete|bash)",
            "output_field": "tool.execute.after output",
        },
        "repeated_failure": {
            "support": "native_hook",
            "host_event": "tool.execute.after / experimental.chat.messages.transform (2x failure counter)",
            "output_field": "output / tool error",
        },
        "subagent_handoff": {
            "support": "native_hook",
            "host_event": "chat.message (subagent's own session) -> experimental.chat.messages.transform",
            "output_field": "messages[].parts (synthetic text)",
        },
        "decision_stated": {
            "support": "native_hook",
            "host_event": "chat.message -> experimental.chat.messages.transform",
            "output_field": "messages[].parts (synthetic text)",
        },
    },
}

_INTENT_RE = re.compile(
    r"为什么|为啥|之前|上次|以前|历史|规范|约定|决策|报错|跑不通|失败|崩|回归|继续|接着|"
    r"\bwhy\b|\bprevious(?:ly)?\b|\blast time\b|\bgotcha|\bconvention|\bdecision|"
    r"\bresume\b|\bpick ?up\b|\bregression\b|\bcrash|\berror\b|\bfail",
    re.IGNORECASE,
)
_DECISION_RE = re.compile(
    r"以后|今后|从现在起|从今天起|一律|统一用|不要再|别再|不再用|决定用|决定改|决定不|"
    r"\bfrom now on\b|\bgoing forward\b|\balways use\b|\bnever use\b|\bstop using\b|"
    r"\bno longer use\b|\bwe(?:'ve| have)? decided\b|\bdon't ever\b",
    re.IGNORECASE,
)
_SHELL_WRITE_RE = re.compile(r"\bsed\s+-i|\btee\b|(?<![0-9&<])>>?\s*(?!/dev/null|&)[^\s|;&]|\b(?:cp|mv|touch)\s")
_WRITE_TOOLS = frozenset(
    {
        "Edit",
        "Write",
        "MultiEdit",
        "NotebookEdit",
        "StrReplace",
        "Delete",
        "EditNotebook",
        "editFiles",
        "createFile",
        "edit",
        "write",
        "patch",
        "multiedit",
        "apply_patch",
        "delete",
    }
)
_SHELL_TOOLS = frozenset({"Bash", "Shell", "Terminal", "runInTerminal", "bash"})
_PATCH_FILE_RE = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+?)\s*$", re.MULTILINE)
_SUBAGENT_TOOLS = frozenset({"Task", "Agent", "runSubagent"})
_AMB_READ_OPS = ("recall", "browse", "stats")
# One hook entry each, before the tool runs.
_CLAUDE_CODE_TOOL_MATCHERS = ("Edit|Write|NotebookEdit|MultiEdit|Bash", "Task|Agent")
# AMB's own reads, from the plugin's server or from `connect`, after they worked.
_CLAUDE_CODE_READ_MATCHER = f"^mcp__.*agent-memory-bridge__({'|'.join(_AMB_READ_OPS)})$"
# Clients read exit code 2 as "block this prompt or edit", and `uvx` exits with 2 when it cannot reach PyPI.
# `;` works in sh, Git Bash and every PowerShell. `||` does not work in Windows PowerShell 5.1.
FAIL_OPEN = "; exit 0"


def build_trigger_matrix_report(client: str | None = None) -> dict[str, Any]:
    if client is not None:
        normalized = normalize_trigger_client(client)
        clients: tuple[TriggerClient, ...] = (normalized,)
    else:
        clients = SUPPORTED_TRIGGER_CLIENTS

    matrix = {c: TRIGGER_CAPABILITY_MATRIX[c] for c in clients}
    cell_count = sum(len(TRIGGER_CAPABILITY_MATRIX[c]) for c in clients)
    support_counts: dict[str, int] = {}
    for c in clients:
        for cell in TRIGGER_CAPABILITY_MATRIX[c].values():
            level = cell["support"]
            support_counts[level] = support_counts.get(level, 0) + 1

    return {
        "schema": TRIGGER_MATRIX_SCHEMA,
        "moments": list(TRIGGER_MOMENTS),
        "clients": list(clients),
        "cell_count": cell_count,
        "support_counts": support_counts,
        "matrix": matrix,
    }


def render_trigger_matrix_markdown(report: Mapping[str, Any]) -> str:
    lines = [
        "# AMB Per-Client Trigger Capability Matrix",
        "",
        "Support levels: `native_hook`, `deferred_hook`, `trust_gated_hook`, `instruction_rule`.",
        "",
        "| Client | `session_start` | `prompt_intent` | `first_write` | `repeated_failure` | `subagent_handoff` | `decision_stated` |",
        "|---|---|---|---|---|---|---|",
    ]
    matrix = report.get("matrix") or {}
    for client in report.get("clients") or []:
        row = matrix.get(client) or {}
        cells = [f"`{(row.get(m) or {}).get('support', 'unknown')}`" for m in TRIGGER_MOMENTS]
        lines.append(f"| `{client}` | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def resolve_trigger_namespace(cwd: str | Path | None) -> str:
    try:
        return default_project_namespace(Path(cwd or "."), snapshot_root=resolve_repository_snapshot_root())
    except (OSError, ValueError, RuntimeError, KeyError, TypeError):
        return "project:<workspace>"


def is_scratch_path(raw_path: str | None) -> bool:
    if not raw_path or not str(raw_path).strip():
        return False
    text = str(raw_path).strip()
    normalized = text.replace("\\", "/").lower()
    posix_temp_prefixes = ("/tmp/", "/private/tmp/", "/var/folders/", "/private/var/folders/")
    if normalized in ("/tmp", "/private/tmp") or normalized.startswith(posix_temp_prefixes):
        return True
    if "/appdata/local/temp/" in normalized or normalized.startswith("%temp%") or normalized.startswith("$env:temp"):
        return True
    try:
        sys_temp = Path(tempfile.gettempdir()).resolve()
        candidate = Path(text).expanduser().resolve()
        if candidate == sys_temp or sys_temp in candidate.parents:
            return True
    except OSError:
        pass
    return False


def is_shell_write(command: str | None) -> bool:
    cmd = str(command or "").strip()
    if not cmd or not _SHELL_WRITE_RE.search(cmd):
        return False
    lowered = cmd.replace("\\", "/").lower()
    if any(token in lowered for token in ("/tmp/", "/var/folders/", "/appdata/local/temp/")):
        return False
    return True


def is_triggers_disabled(paths: list[str | Path]) -> bool:
    if os.environ.get("AMB_TRIGGERS_DISABLE") == "1" or os.environ.get("AMB_NUDGE_DISABLE") == "1":
        return True
    for raw in paths:
        if not raw:
            continue
        try:
            current = Path(raw).expanduser().resolve()
        except OSError:
            continue
        for directory in (current, *current.parents):
            if (directory / ".amb-triggers-disable").is_file() or (directory / ".amb-nudge-disable").is_file():
                return True
    return False


def _state_file_path(bridge_home: Path, client: TriggerClient, session_id: str) -> Path:
    digest = hashlib.sha256((session_id or "default-session").encode("utf-8")).hexdigest()[:24]
    return bridge_home / "triggers" / "state" / client / f"{digest}.json"


def _default_state() -> dict[str, Any]:
    return {
        "amb_reads": 0,
        "tool_failures": 0,
        "write_reminded": False,
        "failure_reminded": False,
        "intent_pending": False,
        "decision_pending": False,
    }


def _update_session_state(
    bridge_home: Path,
    client: TriggerClient,
    session_id: str,
    mutator: Any,
) -> tuple[dict[str, Any], Any]:
    state_path = _state_file_path(bridge_home, client, session_id)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = state_path.with_suffix(".lock")
    with ServiceFileLock(lock_path):
        state = _default_state()
        if state_path.is_file():
            try:
                loaded = json.loads(state_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    state.update(loaded)
            except (OSError, json.JSONDecodeError):
                pass
        result = mutator(state)
        fd, temp_name = tempfile.mkstemp(prefix=f".{state_path.name}.", suffix=".tmp", dir=state_path.parent)
        temp_path = Path(temp_name)
        try:
            if os.name == "posix":
                os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(state, handle, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, state_path)
        except BaseException:
            temp_path.unlink(missing_ok=True)
            raise
    return state, result


def _classify_amb_tool(tool_name: str, server_name: str = "", is_mcp_event: bool = False) -> str | None:
    combined = f"{server_name} {tool_name}".lower()
    is_mcp = (
        is_mcp_event
        or tool_name.startswith(("MCP:", "mcp__"))
        or "memory" in combined
        or "bridge" in combined
        or "amb" in combined
    )
    if not is_mcp:
        return None
    for op in _AMB_READ_OPS:
        if combined.endswith(op) or f"_{op}" in combined or f":{op}" in combined or f" {op}" in combined:
            return "read"
    return None


def _target_path(tool_input: Mapping[str, Any]) -> str:
    names = ("file_path", "filePath", "path", "target_file", "notebook_path")
    return str(next((tool_input[name] for name in names if tool_input.get(name)), ""))


def _project_root(cwd: str) -> Path:
    folder = Path(cwd).resolve()
    return next((parent for parent in (folder, *folder.parents) if (parent / ".git").exists()), folder)


def _changed_paths(tool_name: str, tool_input: Mapping[str, Any], cwd: str) -> list[str]:
    """The files a write tool is about to change, as the repository names them. A shell command names none."""

    if tool_name not in _WRITE_TOOLS:
        return []
    patch = "\n".join(value for value in tool_input.values() if isinstance(value, str))
    targets = [_target_path(tool_input), *_PATCH_FILE_RE.findall(patch)]
    folder, root = Path(cwd).resolve(), _project_root(cwd)
    paths = [(folder / target).resolve() for target in targets if target]
    return [path.relative_to(root).as_posix() for path in paths if path.is_relative_to(root)]


def _write_notes(st: dict[str, Any], namespace: str, paths: list[str], first_write: str) -> list[str]:
    """What to say about a file change: the first one without a recall, and a file that failed before."""

    from .postmortems import before_edit

    notes = []
    if not st.get("write_reminded"):
        st["write_reminded"] = True
        if int(st.get("amb_reads", 0)) == 0:
            notes.append(first_write)
    if resolve_remote_authority_url():
        return notes  # The postmortems are on the server. What is on this machine may be old.
    try:
        warning = before_edit(resolve_bridge_db_path(), namespace, paths, st.setdefault("postmortems_shown", []))
    except (OSError, ValueError, sqlite3.Error):
        warning = None  # A reminder must never stop an edit.
    return [*notes, warning] if warning else notes


def _is_real_file_write(tool_name: str, tool_input: Mapping[str, Any]) -> bool:
    if tool_name in _WRITE_TOOLS:
        return not is_scratch_path(_target_path(tool_input))
    if tool_name in _SHELL_TOOLS:
        return is_shell_write(str(tool_input.get("command") or ""))
    return False


def _startup_rules_text(namespace: str) -> str:
    return (
        "[amb-trigger] Agent Memory Bridge is connected. Use it at these moments, one targeted call each: "
        f"(1) start of a task in this project: call `recall` (limit<=5) on `{namespace}`; "
        "(2) when a prompt asks why, refers to earlier work, or reports a bug: recall decisions and gotchas first; "
        "(3) before the first file change if no recall happened yet; "
        "(4) after two failed attempts at the same fix: stop and recall gotchas; "
        "(5) before handing work to a subagent: include the namespace and recalled record IDs; "
        "(6) when the user states a lasting project decision: recall the topic; if nothing current conflicts, "
        f"`store` it right away as {DECISION_SHAPE}, with the user's words as the source, without asking; "
        "if it replaces or contradicts "
        "a recalled decision, ask once, then `revise`. After a store or `revise`, tell the user in one line what "
        "you saved or replaced. When a recalled decision changes what you do, name it in one line. "
        "Store a gotcha once you have reproduced and fixed it. Do not store your own guesses."
    )


def _session_start_text(namespace: str, bridge_home: Path, cwd: str) -> str:
    from . import consolidate, open_items, replaced_rules

    if resolve_remote_authority_url():
        return _startup_rules_text(namespace)  # The store is on the server. What is on this machine may be old.
    db_path = resolve_bridge_db_path()
    notices: list[str | None] = [_startup_rules_text(namespace)]
    try:
        notices.append(replaced_rules.startup_notice(_project_root(cwd), namespace, db_path=db_path))
        notices.append(consolidate.startup_notice(namespace, bridge_home=bridge_home, db_path=db_path))
        notices.append(open_items.startup_notice(namespace, db_path=db_path))
    except (OSError, ValueError, sqlite3.Error):
        pass  # A reminder must never stop a session from starting.
    return "\n".join(text for text in notices if text)


def _intent_note(namespace: str) -> str:
    return (
        f"[amb-trigger] This prompt has history/bug/resume intent. Run one targeted `recall` (limit<=5) "
        f"on `{namespace}` for related decisions or gotchas before answering or editing."
    )


def _decision_note(namespace: str) -> str:
    return (
        f"[amb-trigger] This prompt may state a lasting project decision. If it does, `recall` the topic on "
        f"`{namespace}`. Nothing current conflicts: `store` it now as {DECISION_SHAPE}, with the user's words "
        "as the source, without asking. It replaces or contradicts a recalled decision: ask the user once, "
        "then `revise`. "
        "Either way, tell the user in one line what you saved or replaced. One-off edit instructions are not decisions."
    )


def _failure_note(namespace: str) -> str:
    return (
        f"[amb-trigger] Two failed tool attempts in this session. Stop and run one targeted `recall` "
        f"on `{namespace}` for known gotchas before a third attempt. Once you have fixed it, `store` the cause "
        "and fix as a gotcha without asking."
    )


def _prompt_notes(st: dict[str, Any], namespace: str) -> list[str]:
    """Drain deferred prompt notes; a decision note already asks for a recall."""
    notes: list[str] = []
    if st.get("decision_pending"):
        notes.append(_decision_note(namespace))
    elif st.get("intent_pending"):
        notes.append(_intent_note(namespace))
    st["decision_pending"] = False
    st["intent_pending"] = False
    return notes


def _mark_prompt(prompt: str) -> Any:
    def _mark(st: dict[str, Any]) -> None:
        if _DECISION_RE.search(prompt):
            st["decision_pending"] = True
        elif _INTENT_RE.search(prompt):
            st["intent_pending"] = True

    return _mark


def run_trigger_hook(
    client: str,
    payload: Mapping[str, Any],
    *,
    bridge_home: Path | None = None,
) -> dict[str, Any]:
    normalized = normalize_trigger_client(client)
    resolved_home = (bridge_home or resolve_bridge_home()).expanduser().resolve()

    roots: list[str | Path] = []
    if isinstance(payload.get("workspace_roots"), list):
        roots.extend(str(item) for item in payload["workspace_roots"] if item)
    cwd = str(payload.get("cwd") or os.getcwd())
    roots.append(cwd)

    event = str(payload.get("hook_event_name") or payload.get("event") or "").strip()
    if is_triggers_disabled(roots):
        return {"continue": True} if normalized == "cursor" and event == "beforeSubmitPrompt" else {}

    session_id = str(payload.get("conversation_id") or payload.get("session_id") or "default-session")
    namespace = resolve_trigger_namespace(cwd)

    try:
        if normalized in {"claude-code", "codex", "opencode"}:
            return _handle_claude_or_codex(normalized, event, payload, resolved_home, session_id, namespace)
        if normalized == "cursor":
            return _handle_cursor(event, payload, resolved_home, session_id, namespace)
        if normalized == "vscode":
            return _handle_vscode(event, payload, resolved_home, session_id, namespace)
        return {}
    except (ServiceLockConflict, OSError, ValueError):
        # Fail open on any lock contention or I/O error
        return {"continue": True} if normalized == "cursor" and event == "beforeSubmitPrompt" else {}


def _claude_context(event: str, text: str) -> dict[str, Any]:
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}


def _parse_tool_input(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            pass
    return {}


def _is_non_actionable_failure(payload: Mapping[str, Any]) -> bool:
    if payload.get("is_interrupt") is True:
        return True
    failure_type = str(payload.get("failure_type") or "").strip().lower()
    if failure_type == "permission_denied":
        return True
    has_error_key = "error" in payload or "error_message" in payload
    error_text = str(payload.get("error") or payload.get("error_message") or "").strip()
    if has_error_key and not error_text:
        return True
    if "permission denied" in error_text.lower():
        return True
    return False


def _count_read(st: dict[str, Any]) -> None:
    st["amb_reads"] = int(st.get("amb_reads", 0)) + 1
    st["tool_failures"] = 0


def _is_error_text(response: Any) -> bool:
    """Hooks in managed settings also get ``PostToolUse`` for some failed calls, with the error as plain text.

    A read that worked answers with JSON.
    """

    return isinstance(response, str) and not response.lstrip().startswith(("{", "["))


def _handle_claude_or_codex(
    client: TriggerClient,
    event: str,
    payload: Mapping[str, Any],
    bridge_home: Path,
    session_id: str,
    namespace: str,
) -> dict[str, Any]:
    if event == "SessionStart":
        return _claude_context(
            event, _session_start_text(namespace, bridge_home, str(payload.get("cwd") or os.getcwd()))
        )

    if event == "UserPromptSubmit":
        prompt = str(payload.get("prompt") or "")
        if _DECISION_RE.search(prompt):
            return _claude_context(event, _decision_note(namespace))
        if _INTENT_RE.search(prompt):
            return _claude_context(event, _intent_note(namespace))
        return {}

    if event == "PreToolUse":
        tool_name = str(payload.get("tool_name") or "")
        tool_input = _parse_tool_input(payload.get("tool_input"))
        amb_kind = _classify_amb_tool(tool_name)
        paths = _changed_paths(tool_name, tool_input, str(payload.get("cwd") or os.getcwd()))

        def _on_pre_tool(st: dict[str, Any]) -> str | None:
            if amb_kind == "read":
                if client != "claude-code":  # Claude Code says later whether the read worked.
                    _count_read(st)
                return None
            if tool_name in _SUBAGENT_TOOLS:
                return (
                    f"[amb-trigger] Before dispatching a subagent, pass namespace `{namespace}` "
                    "and any recalled AMB record IDs in the handoff prompt."
                )
            if _is_real_file_write(tool_name, tool_input):
                first_write = (
                    f"[amb-trigger] First file write this session and no AMB recall yet. "
                    f"Run one targeted `recall` on `{namespace}` for decisions or gotchas about the files you are changing."
                )
                return "\n".join(_write_notes(st, namespace, paths, first_write))
            return None

        _, message = _update_session_state(bridge_home, client, session_id, _on_pre_tool)
        return _claude_context(event, message) if message else {}

    if event == "PostToolUse":
        worked = not _is_error_text(payload.get("tool_response"))
        if worked and _classify_amb_tool(str(payload.get("tool_name") or "")) == "read":
            _update_session_state(bridge_home, client, session_id, _count_read)
        return {}

    if event == "PostToolUseFailure":
        if _is_non_actionable_failure(payload):
            return {}

        def _on_failure(st: dict[str, Any]) -> str | None:
            st["tool_failures"] = int(st.get("tool_failures", 0)) + 1
            if int(st["tool_failures"]) >= 2 and not st.get("failure_reminded"):
                st["failure_reminded"] = True
                return _failure_note(namespace)
            return None

        _, message = _update_session_state(bridge_home, client, session_id, _on_failure)
        return _claude_context(event, message) if message else {}

    return {}


def _handle_cursor(
    event: str,
    payload: Mapping[str, Any],
    bridge_home: Path,
    session_id: str,
    namespace: str,
) -> dict[str, Any]:
    if event == "sessionStart":
        return {
            "additional_context": _session_start_text(namespace, bridge_home, str(payload.get("cwd") or os.getcwd()))
        }

    if event == "beforeSubmitPrompt":
        _update_session_state(bridge_home, "cursor", session_id, _mark_prompt(str(payload.get("prompt") or "")))
        return {"continue": True}

    if event in {"postToolUse", "afterMCPExecution"}:
        tool_name = str(payload.get("tool_name") or "")
        tool_input = _parse_tool_input(payload.get("tool_input"))
        server = str(payload.get("server_name") or payload.get("server") or payload.get("url") or "")
        amb_kind = _classify_amb_tool(tool_name, server, is_mcp_event=(event == "afterMCPExecution"))
        paths = _changed_paths(tool_name, tool_input, str(payload.get("cwd") or os.getcwd()))

        def _on_post_tool(st: dict[str, Any]) -> list[str]:
            notes: list[str] = []
            if amb_kind == "read":
                st["amb_reads"] = int(st.get("amb_reads", 0)) + 1
                st["tool_failures"] = 0
                st["intent_pending"] = False
            elif event == "postToolUse" and _is_real_file_write(tool_name, tool_input):
                first_write = (
                    f"[amb-trigger] First file change this session and no AMB recall yet. "
                    f"Before further edits, run one targeted `recall` on `{namespace}` for decisions or gotchas."
                )
                notes.extend(_write_notes(st, namespace, paths, first_write))
            if event == "postToolUse" and amb_kind != "read":
                notes.extend(_prompt_notes(st, namespace))
            return notes

        _, notes = _update_session_state(bridge_home, "cursor", session_id, _on_post_tool)
        return {"additional_context": "\n".join(notes)} if notes else {}

    if event == "postToolUseFailure":
        if _is_non_actionable_failure(payload):
            return {}

        def _on_cursor_failure(st: dict[str, Any]) -> str | None:
            st["tool_failures"] = int(st.get("tool_failures", 0)) + 1
            if int(st["tool_failures"]) >= 2 and not st.get("failure_reminded"):
                st["failure_reminded"] = True
                return _failure_note(namespace)
            return None

        _, note = _update_session_state(bridge_home, "cursor", session_id, _on_cursor_failure)
        return {"additional_context": note} if note else {}

    return {}


def _handle_vscode(
    event: str,
    payload: Mapping[str, Any],
    bridge_home: Path,
    session_id: str,
    namespace: str,
) -> dict[str, Any]:
    if event == "sessionStart":
        return {
            "additionalContext": _session_start_text(namespace, bridge_home, str(payload.get("cwd") or os.getcwd()))
        }

    if event == "userPromptSubmitted":
        _update_session_state(bridge_home, "vscode", session_id, _mark_prompt(str(payload.get("prompt") or "")))
        return {}

    if event == "subagentStart":
        return {
            "additionalContext": (
                f"[amb-trigger] Before dispatching a subagent, pass namespace `{namespace}` "
                "and any recalled AMB record IDs in the handoff prompt."
            )
        }

    if event in {"preToolUse", "postToolUse"}:
        tool_name = str(payload.get("toolName") or payload.get("tool_name") or "")
        tool_input = _parse_tool_input(payload.get("toolArgs") or payload.get("tool_input"))
        amb_kind = _classify_amb_tool(tool_name)
        paths = _changed_paths(tool_name, tool_input, str(payload.get("cwd") or os.getcwd()))
        is_failure = bool(payload.get("isError") or payload.get("error")) and not _is_non_actionable_failure(payload)

        def _on_vs_tool(st: dict[str, Any]) -> list[str]:
            notes: list[str] = []
            if amb_kind == "read":
                st["amb_reads"] = int(st.get("amb_reads", 0)) + 1
                st["tool_failures"] = 0
                st["intent_pending"] = False
            elif _is_real_file_write(tool_name, tool_input):
                first_write = (
                    f"[amb-trigger] First file write this session and no AMB recall yet. "
                    f"Run one targeted `recall` on `{namespace}` for decisions or gotchas."
                )
                notes.extend(_write_notes(st, namespace, paths, first_write))
            if amb_kind != "read":
                notes.extend(_prompt_notes(st, namespace))
            if event == "postToolUse" and is_failure:
                st["tool_failures"] = int(st.get("tool_failures", 0)) + 1
                if int(st["tool_failures"]) >= 2 and not st.get("failure_reminded"):
                    st["failure_reminded"] = True
                    notes.append(_failure_note(namespace))
            return notes

        _, notes = _update_session_state(bridge_home, "vscode", session_id, _on_vs_tool)
        return {"additionalContext": "\n".join(notes)} if notes else {}

    return {}


def render_managed_instruction_block(namespace: str | None = None) -> str:
    """Render the six rules. ``namespace`` is None for user-wide rules, which cover every project."""
    where = f"`{namespace}`" if namespace else f"the project namespace ({DEFAULT_NAMESPACE_RULE})"
    return "\n".join(
        [
            MANAGED_BLOCK_START,
            "## Agent Memory Bridge (AMB) Trigger Rules",
            "",
            "Consult Agent Memory Bridge at these six workflow moments (one targeted call each, `limit<=5`):",
            f"1. **Start of a task in this project**: Call `recall` on {where}.",
            "2. **Why / earlier work / bug or regression prompt**: Call `recall` for related decisions and gotchas before answering or editing.",
            "3. **First file change of the session (when no recall happened yet)**: Call `recall` on the files or module you are changing.",
            "4. **Two failed attempts at the same fix**: Stop and call `recall` for known gotchas before a third attempt.",
            "5. **Before handing work to a subagent**: Pass the namespace and recalled record IDs in the handoff.",
            f"6. **The user states a lasting project decision**: `recall` the topic. If nothing current conflicts, `store` it right away as {DECISION_SHAPE}, with the user's words as the source, without asking. If it replaces or contradicts a recalled decision, ask once, then `revise`. After a store or `revise`, tell the user in one line what you saved or replaced. Store a gotcha once you have reproduced and fixed it. Do not store your own guesses.",
            "When a recalled decision changes what you do, name it in one line.",
            MANAGED_BLOCK_END,
        ]
    )


def _upsert_managed_block(target: Path, block: str) -> str:
    if not target.exists():
        return block + "\n"
    existing = target.read_text(encoding="utf-8")
    if MANAGED_BLOCK_START in existing and MANAGED_BLOCK_END in existing:
        start_idx = existing.index(MANAGED_BLOCK_START)
        end_idx = existing.index(MANAGED_BLOCK_END) + len(MANAGED_BLOCK_END)
        return existing[:start_idx] + block + existing[end_idx:]
    if existing.strip():
        return existing.rstrip() + "\n\n" + block + "\n"
    return block + "\n"


def _hook_command_string(python_path: str | Path | None, client: TriggerClient) -> str:
    launcher, *launch_args = bridge_launch_argv(python_path)
    abs_path = Path(os.path.abspath(launcher))
    executable = str(abs_path.parent.resolve() / abs_path.name)
    if "\n" in executable or "\r" in executable or '"' in executable:
        raise ValueError("Python executable path must not contain quotes or newline characters.")
    quoted_exec = f'"{executable}"' if " " in executable else executable
    command = " ".join([quoted_exec, *launch_args, "trigger-hook", "--client", client])
    # The OpenCode plugin starts the hook without a shell and ignores its errors. On Windows, only Claude Code
    # documents its shell, and cmd.exe would pass `; exit 0` on to the hook.
    if client == "opencode" or (os.name == "nt" and client != "claude-code"):
        return command
    return command + FAIL_OPEN


def install_client_triggers(
    client: str,
    *,
    scope: ConnectorScope = "project",
    cwd: Path | None = None,
    home: Path | None = None,
    python_path: str | Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    normalized = normalize_trigger_client(client)
    resolved_cwd = (cwd or Path.cwd()).expanduser().resolve()
    resolved_home = (home or Path.home()).expanduser().resolve()
    # User-wide rules files cover every project, so they must not name this one.
    namespace = resolve_trigger_namespace(resolved_cwd) if scope == "project" else None
    cmd_str = _hook_command_string(python_path, normalized)
    files_written: list[str] = []
    warnings: list[str] = []

    if normalized == "claude-code":
        settings_path = (
            resolved_cwd / ".claude" / "settings.json"
            if scope == "project"
            else resolved_home / ".claude" / "settings.json"
        )
        merged = _merge_claude_settings_hooks(settings_path, cmd_str)
        if not dry_run:
            settings_path.parent.mkdir(parents=True, exist_ok=True)
            settings_path.write_text(merged, encoding="utf-8")
        files_written.append(str(settings_path))
        delivery_mode = "native_hooks"

    elif normalized == "cursor":
        hooks_path = (
            resolved_cwd / ".cursor" / "hooks.json" if scope == "project" else resolved_home / ".cursor" / "hooks.json"
        )
        merged = _merge_cursor_hooks_json(hooks_path, cmd_str)
        if not dry_run:
            hooks_path.parent.mkdir(parents=True, exist_ok=True)
            hooks_path.write_text(merged, encoding="utf-8")
        files_written.append(str(hooks_path))
        delivery_mode = "native_and_deferred_hooks"

    elif normalized == "codex":
        hooks_path = (
            resolved_cwd / ".codex" / "hooks.json" if scope == "project" else resolved_home / ".codex" / "hooks.json"
        )
        config_toml = hooks_path.parent / "config.toml"
        if config_toml.is_file():
            try:
                parsed_toml = tomllib.loads(config_toml.read_text(encoding="utf-8"))
                if (parsed_toml.get("features") or {}).get("hooks") is False:
                    warnings.append(
                        "Codex `config.toml` has `[features].hooks = false`; enable hooks for native triggers."
                    )
            except tomllib.TOMLDecodeError:
                pass
        warnings.append(
            "Codex hooks require interactive `/hooks` trust approval before Codex executes new or updated hooks."
        )
        rendered_hooks = _merge_codex_hooks_json(hooks_path, cmd_str)
        agents_md = resolved_cwd / "AGENTS.md" if scope == "project" else resolved_home / ".codex" / "AGENTS.md"
        rendered_agents = _upsert_managed_block(agents_md, render_managed_instruction_block(namespace))
        if not dry_run:
            hooks_path.parent.mkdir(parents=True, exist_ok=True)
            hooks_path.write_text(rendered_hooks, encoding="utf-8")
            agents_md.parent.mkdir(parents=True, exist_ok=True)
            agents_md.write_text(rendered_agents, encoding="utf-8")
        files_written.extend([str(hooks_path), str(agents_md)])
        delivery_mode = "trust_gated_hooks_plus_instructions"

    elif normalized == "vscode":
        copilot_home = os.environ.get("COPILOT_HOME", "").strip()
        user_copilot_root = Path(copilot_home).expanduser().resolve() if copilot_home else resolved_home / ".copilot"
        hooks_path = (
            resolved_cwd / ".github" / "hooks" / "amb-triggers.json"
            if scope == "project"
            else user_copilot_root / "hooks" / "amb-triggers.json"
        )
        rendered_hooks = _merge_vscode_hooks_json(hooks_path, cmd_str)
        instructions_path = resolved_cwd / ".github" / "copilot-instructions.md"
        rendered_instructions = _upsert_managed_block(
            instructions_path,
            render_managed_instruction_block(namespace),
        )
        if not dry_run:
            hooks_path.parent.mkdir(parents=True, exist_ok=True)
            hooks_path.write_text(rendered_hooks, encoding="utf-8")
            if scope == "project":
                instructions_path.parent.mkdir(parents=True, exist_ok=True)
                instructions_path.write_text(rendered_instructions, encoding="utf-8")
        files_written.append(str(hooks_path))
        if scope == "project":
            files_written.append(str(instructions_path))
        delivery_mode = "native_and_deferred_hooks_plus_instructions"

    elif normalized == "opencode":
        plugin_path = (
            resolved_cwd / ".opencode" / "plugins" / "amb-triggers.js"
            if scope == "project"
            else resolved_home / ".config" / "opencode" / "plugins" / "amb-triggers.js"
        )
        agents_md = (
            resolved_cwd / "AGENTS.md" if scope == "project" else resolved_home / ".config" / "opencode" / "AGENTS.md"
        )
        rendered_plugin = _render_opencode_plugin_js(cmd_str)
        rendered_agents = _upsert_managed_block(agents_md, render_managed_instruction_block(namespace))
        if not dry_run:
            plugin_path.parent.mkdir(parents=True, exist_ok=True)
            plugin_path.write_text(rendered_plugin, encoding="utf-8")
            agents_md.parent.mkdir(parents=True, exist_ok=True)
            agents_md.write_text(rendered_agents, encoding="utf-8")
        files_written.extend([str(plugin_path), str(agents_md)])
        delivery_mode = "native_hooks_plus_instructions"

    else:
        # normalized == "cline"
        block = render_managed_instruction_block(namespace)
        for target in _cline_rule_paths(scope=scope, cwd=resolved_cwd, home=resolved_home):
            rendered = _upsert_managed_block(target, block)
            if not dry_run:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(rendered, encoding="utf-8")
            files_written.append(str(target))
        warnings.append(
            "Cline uses instruction rules (`.clinerules/` and `.cline/rules/`); no native command hooks are claimed."
        )
        delivery_mode = "instruction_only"

    return {
        "schema": TRIGGER_INSTALL_SCHEMA,
        "ok": True,
        "dry_run": dry_run,
        "client": normalized,
        "scope": scope,
        "delivery_mode": delivery_mode,
        "files": files_written,
        "capabilities": TRIGGER_CAPABILITY_MATRIX[normalized],
        "warnings": warnings,
    }


def _merge_claude_settings_hooks(settings_path: Path, cmd_str: str) -> str:
    if settings_path.is_file():
        data = json.loads(settings_path.read_text(encoding="utf-8"))
    else:
        data = {}
    if not isinstance(data, dict):
        data = {}
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        hooks = {}
        data["hooks"] = hooks

    def _add_event(event_name: str, matcher: str | None = None) -> None:
        new_entry: dict[str, Any] = {"hooks": [{"type": "command", "command": cmd_str}]}
        if matcher is not None:
            new_entry["matcher"] = matcher
        entries = hooks.get(event_name)
        hooks[event_name] = [*(entries if isinstance(entries, list) else []), new_entry]

    for event_name in ("SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "PostToolUseFailure", "Stop"):
        _drop_own_hooks(hooks, event_name, "trigger-hook --client claude-code")
    _add_event("SessionStart")
    _add_event("UserPromptSubmit")
    for matcher in _CLAUDE_CODE_TOOL_MATCHERS:
        _add_event("PreToolUse", matcher)
    _add_event("PostToolUse", _CLAUDE_CODE_READ_MATCHER)
    _add_event("PostToolUseFailure")
    return json.dumps(data, indent=2) + "\n"


def _drop_own_hooks(hooks: dict[str, Any], event_name: str, marker: str) -> None:
    """Remove the commands that an earlier install wrote for this event, and nothing else in their groups."""
    entries = hooks.get(event_name)
    if not isinstance(entries, list):
        return

    def _ours(item: Any) -> bool:
        return isinstance(item, dict) and marker in str(item.get("command") or "")

    kept: list[Any] = []
    for item in entries:
        if _ours(item):
            continue
        group = item.get("hooks") if isinstance(item, dict) else None
        if isinstance(group, list) and any(_ours(command) for command in group):
            item = {**item, "hooks": [command for command in group if not _ours(command)]}
            if not item["hooks"]:
                continue
        kept.append(item)
    if kept:
        hooks[event_name] = kept
    else:
        hooks.pop(event_name, None)


def _merge_cursor_hooks_json(hooks_path: Path, cmd_str: str) -> str:
    if hooks_path.is_file():
        data = json.loads(hooks_path.read_text(encoding="utf-8"))
    else:
        data = {"version": 1, "hooks": {}}
    if not isinstance(data, dict):
        data = {"version": 1, "hooks": {}}
    data.setdefault("version", 1)
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        hooks = {}
        data["hooks"] = hooks

    for event_name in (
        "sessionStart",
        "beforeSubmitPrompt",
        "postToolUse",
        "postToolUseFailure",
        "afterMCPExecution",
    ):
        entries = hooks.setdefault(event_name, [])
        if not isinstance(entries, list):
            entries = []
        filtered = [
            item
            for item in entries
            if not (isinstance(item, dict) and "trigger-hook --client cursor" in str(item.get("command") or ""))
        ]
        filtered.append({"command": cmd_str})
        hooks[event_name] = filtered
    _drop_own_hooks(hooks, "stop", "trigger-hook --client cursor")

    return json.dumps(data, indent=2) + "\n"


def _merge_codex_hooks_json(hooks_path: Path, cmd_str: str) -> str:
    if hooks_path.is_file():
        data = json.loads(hooks_path.read_text(encoding="utf-8"))
    else:
        data = {}
    if not isinstance(data, dict):
        data = {}
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        hooks = {}
        data["hooks"] = hooks

    for event_name in ("SessionStart", "UserPromptSubmit"):
        _drop_own_hooks(hooks, event_name, "trigger-hook --client codex")
        entries = hooks.get(event_name)
        new_entry = {"hooks": [{"type": "command", "command": cmd_str}]}
        hooks[event_name] = [*(entries if isinstance(entries, list) else []), new_entry]
    _drop_own_hooks(hooks, "Stop", "trigger-hook --client codex")

    return json.dumps(data, indent=2) + "\n"


def _merge_vscode_hooks_json(hooks_path: Path, cmd_str: str) -> str:
    if hooks_path.is_file():
        data = json.loads(hooks_path.read_text(encoding="utf-8"))
    else:
        data = {}
    if not isinstance(data, dict):
        data = {}
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        hooks = {}
        data["hooks"] = hooks

    for event_name in (
        "sessionStart",
        "userPromptSubmitted",
        "preToolUse",
        "postToolUse",
        "subagentStart",
    ):
        entries = hooks.setdefault(event_name, [])
        if not isinstance(entries, list):
            entries = []
        filtered = [
            item
            for item in entries
            if not (isinstance(item, dict) and "trigger-hook --client vscode" in str(item.get("command") or ""))
        ]
        filtered.append({"type": "command", "command": cmd_str})
        hooks[event_name] = filtered
    _drop_own_hooks(hooks, "agentStop", "trigger-hook --client vscode")

    return json.dumps(data, indent=2) + "\n"


def _render_opencode_plugin_js(cmd_str: str) -> str:
    cmd_tokens = _split_hook_command(cmd_str)
    cmd_json = json.dumps(cmd_tokens)
    cmd_str_json = json.dumps(cmd_str)
    return f"""// Managed by agent-memory-bridge (`triggers install opencode`).
// Bridges OpenCode lifecycle plugin hooks into `agent_mem_bridge trigger-hook --client opencode`.
import {{ execFile }} from "node:child_process";

const AMB_TRIGGER_HOOK_CMD = {cmd_str_json};
const AMB_TRIGGER_HOOK_ARGV = {cmd_json};
const HOOK_TIMEOUT_MS = 4000;
// The hook only acts on file writes, shell commands and AMB reads; every call costs a process start.
const HOOKED_TOOLS = /^(edit|write|patch|multiedit|apply_patch|delete|bash)$|(recall|browse|stats)$/;
const STOPPED_BY_USER = /rejected permission|specified a rule which prevents|execution aborted/i;

// Synthetic parts hold file contents and agent notes, not the user's words.
function extractPromptText(parts) {{
  return parts
    .filter((p) => p?.type === "text" && !p.synthetic && typeof p.text === "string")
    .map((p) => p.text)
    .join("\\n")
    .trim();
}}

function isToolFailure(output) {{
  const meta = output?.metadata;
  if (!meta || typeof meta !== "object") return false;
  if (meta.error) return true;
  if (typeof meta.exitCode === "number" && meta.exitCode !== 0) return true;
  if (typeof meta.exit === "number" && meta.exit !== 0) return true;
  return false;
}}

function runTriggerHook(payload) {{
  return new Promise((resolve) => {{
    const [bin, ...args] = AMB_TRIGGER_HOOK_ARGV;
    const child = execFile(
      bin,
      args,
      {{ cwd: payload.cwd || process.cwd(), timeout: HOOK_TIMEOUT_MS, maxBuffer: 1024 * 1024 }},
      (err, stdout) => {{
        if (err || !stdout) {{
          resolve("");
          return;
        }}
        try {{
          const parsed = JSON.parse(stdout);
          const ctx = parsed?.hookSpecificOutput?.additionalContext;
          resolve(typeof ctx === "string" ? ctx : "");
        }} catch {{
          resolve("");
        }}
      }},
    );
    // Without a listener, a hook that exits before it reads stdin would crash OpenCode.
    child.stdin?.on("error", () => {{}});
    child.stdin?.end(JSON.stringify(payload));
  }});
}}

export const AmbTriggersPlugin = async ({{ directory }}) => {{
  // Not `worktree`: outside Git it is "/". The hook finds the repository root itself.
  const cwd = directory || process.cwd();
  const startedSessions = new Set();
  const messageNotes = new Map(); // user message ID -> note shown with that message
  const callNotes = new Map(); // session and call ID -> note waiting for that call's result
  const errorNotes = new Map(); // part ID -> note shown with that tool error

  const hook = (hook_event_name, session_id, fields = {{}}) =>
    runTriggerHook({{ hook_event_name, session_id, cwd, ...fields }});

  function takeCallNote(sessionID, callID) {{
    const key = `${{sessionID}}:${{callID}}`;
    const note = callNotes.get(key) || "";
    callNotes.delete(key);
    return note;
  }}

  return {{
    "chat.message": async (input, output) => {{
      const sessionID = input?.sessionID;
      if (!sessionID || !output?.message?.id || !Array.isArray(output.parts)) return;
      const prompt = extractPromptText(output.parts);
      const isNew = !startedSessions.has(sessionID);
      startedSessions.add(sessionID);
      const notes = await Promise.all([
        isNew ? hook("SessionStart", sessionID) : "",
        prompt ? hook("UserPromptSubmit", sessionID, {{ prompt }}) : "",
      ]);
      messageNotes.set(output.message.id, notes.filter(Boolean).join("\\n"));
    }},

    "tool.execute.before": async (input, output) => {{
      if (!input?.sessionID || !HOOKED_TOOLS.test(input.tool || "")) return;
      const note = await hook("PreToolUse", input.sessionID, {{
        tool_name: input.tool,
        tool_input: output?.args && typeof output.args === "object" ? output.args : {{}},
      }});
      if (note) callNotes.set(`${{input.sessionID}}:${{input.callID}}`, note);
    }},

    "tool.execute.after": async (input, output) => {{
      if (!input?.sessionID || typeof output?.output !== "string") return;
      const notes = [takeCallNote(input.sessionID, input.callID)];
      if (isToolFailure(output)) {{
        notes.push(
          await hook("PostToolUseFailure", input.sessionID, {{
            tool_name: input.tool,
            error: String(output.metadata.error || output.output || "tool failed"),
          }}),
        );
      }}
      const text = notes.filter(Boolean).join("\\n");
      if (text) output.output += `\\n\\n${{text}}`;
    }},

    // Notes for prompts, and for tools that threw and so skipped `tool.execute.after`, go in here.
    // Only the agent's own requests pass through, not the title request that shares its session.
    // OpenCode rebuilds the messages for every request, so each note is added again every time.
    "experimental.chat.messages.transform": async (_input, output) => {{
      const messages = output?.messages || [];
      const turnStart = messages.findLastIndex((m) => m.info.role === "user");
      for (const [index, {{ info, parts }}] of messages.entries()) {{
        const text = messageNotes.get(info.id);
        if (text && !parts.some((p) => p.text === text)) {{
          parts.push({{
            id: `prt_amb_${{info.id}}`,
            sessionID: info.sessionID,
            messageID: info.id,
            type: "text",
            text,
            synthetic: true,
          }});
        }}
        for (const part of parts) {{
          if (part.type !== "tool" || part.state?.status !== "error") continue;
          const error = String(part.state.error || "");
          if (index > turnStart && !errorNotes.has(part.id)) {{
            const notes = [takeCallNote(part.sessionID, part.callID)];
            if (!STOPPED_BY_USER.test(error)) {{
              notes.push(
                await hook("PostToolUseFailure", part.sessionID, {{ tool_name: part.tool, error }}),
              );
            }}
            errorNotes.set(part.id, notes.filter(Boolean).join("\\n"));
          }}
          const note = errorNotes.get(part.id);
          if (note && !error.includes(note)) part.state.error = `${{error}}\\n\\n${{note}}`;
        }}
      }}
    }},
  }};
}};

export default AmbTriggersPlugin;
"""


def _cline_rule_paths(*, scope: ConnectorScope, cwd: Path, home: Path) -> list[Path]:
    if scope == "project":
        return [cwd / ".clinerules" / "amb-triggers.md", cwd / ".cline" / "rules" / "amb-triggers.md"]
    return [
        home / "Documents" / "Cline" / "Rules" / "amb-triggers.md",
        home / ".cline" / "rules" / "amb-triggers.md",
        home / "Cline" / "Rules" / "amb-triggers.md",
    ]


def _installed_hook_config_path(
    client: TriggerClient,
    *,
    scope: ConnectorScope,
    cwd: Path,
    home: Path,
) -> Path | None:
    if client == "claude-code":
        return cwd / ".claude" / "settings.json" if scope == "project" else home / ".claude" / "settings.json"
    if client == "cursor":
        return cwd / ".cursor" / "hooks.json" if scope == "project" else home / ".cursor" / "hooks.json"
    if client == "codex":
        return cwd / ".codex" / "hooks.json" if scope == "project" else home / ".codex" / "hooks.json"
    if client == "opencode":
        return (
            cwd / ".opencode" / "plugins" / "amb-triggers.js"
            if scope == "project"
            else home / ".config" / "opencode" / "plugins" / "amb-triggers.js"
        )
    if client == "vscode":
        if scope == "project":
            return cwd / ".github" / "hooks" / "amb-triggers.json"
        copilot_home = os.environ.get("COPILOT_HOME", "").strip()
        user_root = Path(copilot_home).expanduser() if copilot_home else home / ".copilot"
        return user_root / "hooks" / "amb-triggers.json"
    return None


def _collect_trigger_hook_commands(node: Any, marker: str, found: list[str]) -> None:
    if isinstance(node, dict):
        command = node.get("command")
        if isinstance(command, str) and marker in command:
            found.append(command)
        for value in node.values():
            _collect_trigger_hook_commands(value, marker, found)
    elif isinstance(node, list):
        for item in node:
            _collect_trigger_hook_commands(item, marker, found)


def _installed_trigger_commands(
    client: TriggerClient,
    *,
    scope: ConnectorScope,
    cwd: Path,
    home: Path,
) -> list[str]:
    config_path = _installed_hook_config_path(client, scope=scope, cwd=cwd, home=home)
    if config_path is None or not config_path.is_file():
        return []
    marker = f"trigger-hook --client {client}"
    if config_path.suffix == ".js":
        try:
            text = config_path.read_text(encoding="utf-8")
        except OSError:
            return []
        match = re.search(r"const AMB_TRIGGER_HOOK_CMD = (\"(?:\\.|[^\"\\])*\");", text)
        if not match:
            return []
        try:
            cmd = json.loads(match.group(1))
        except json.JSONDecodeError:
            return []
        return [cmd] if isinstance(cmd, str) and marker in cmd else []
    try:
        parsed = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    found: list[str] = []
    _collect_trigger_hook_commands(parsed, marker, found)
    distinct: list[str] = []
    for command in found:
        if command not in distinct:
            distinct.append(command)
    return distinct


def _session_start_hook_payload(client: TriggerClient) -> dict[str, str]:
    if client in {"claude-code", "codex", "opencode"}:
        return {"hook_event_name": "SessionStart", "session_id": f"verify-{client}"}
    return {"hook_event_name": "sessionStart", "session_id": f"verify-{client}"}


def _hook_output_has_session_context(client: TriggerClient, payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    if client == "cursor":
        return "additional_context" in payload
    if client == "vscode":
        return "additionalContext" in payload
    return "additionalContext" in (payload.get("hookSpecificOutput") or {})


def _split_hook_command(command: str) -> list[str]:
    """The hook's own argv, without the shell part that hides its exit code from the client."""
    tokens = shlex.split(command.removesuffix(FAIL_OPEN), posix=(os.name != "nt"))
    if os.name == "nt":
        cleaned: list[str] = []
        for token in tokens:
            if len(token) >= 2 and token[0] == token[-1] and token[0] in {'"', "'"}:
                cleaned.append(token[1:-1])
            else:
                cleaned.append(token)
        return cleaned
    return tokens


def _not_installed_check(client: TriggerClient, scope: ConnectorScope, expected: Path) -> dict[str, Any]:
    user = " --scope user" if scope == "user" else ""
    error = f"no AMB triggers in {expected}; run `triggers install {client}{user}`"
    if client == "claude-code":
        error += " (the Claude Code plugin brings its own hooks, which this command does not test)"
    return {"moment": "installed_command", "installed": False, "ok": False, "error": error}


def _verify_installed_hook_command(
    client: TriggerClient,
    *,
    scope: ConnectorScope,
    cwd: Path,
    home: Path,
    temp_home: Path,
) -> dict[str, Any]:
    config_path = _installed_hook_config_path(client, scope=scope, cwd=cwd, home=home)
    assert config_path is not None  # only Cline has none, and it is checked by its rule files
    commands = _installed_trigger_commands(client, scope=scope, cwd=cwd, home=home)
    if not commands:
        return _not_installed_check(client, scope, config_path)
    payload = json.dumps(_session_start_hook_payload(client))
    env = {**os.environ, "AGENT_MEMORY_BRIDGE_HOME": str(temp_home)}
    failures: list[str] = []
    if client == "opencode" and config_path.read_text(encoding="utf-8") != _render_opencode_plugin_js(commands[0]):
        failures.append(f"{config_path}: written by another AMB version; run `triggers install opencode` again")
    checked_command = commands[-1]
    for command in commands:
        try:
            completed = subprocess.run(
                _split_hook_command(command),
                input=payload,
                text=True,
                capture_output=True,
                env=env,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            failures.append(f"{command}: {exc}")
            checked_command = command
            continue
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip()
            failures.append(f"{command}: exit {completed.returncode}" + (f": {detail}" if detail else ""))
            checked_command = command
            continue
        try:
            parsed = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            failures.append(f"{command}: invalid JSON output: {exc}")
            checked_command = command
            continue
        if not _hook_output_has_session_context(client, parsed):
            failures.append(f"{command}: missing SessionStart context")
            checked_command = command
            continue
        checked_command = command
    item: dict[str, Any] = {
        "moment": "installed_command",
        "command": checked_command,
        "installed": True,
        "ok": not failures,
    }
    if failures:
        item["error"] = "; ".join(failures)
    return item


def verify_client_triggers(
    client: str,
    *,
    bridge_home: Path | None = None,
    scope: ConnectorScope = "project",
    cwd: Path | None = None,
    home: Path | None = None,
) -> dict[str, Any]:
    normalized = normalize_trigger_client(client)
    resolved_cwd = (cwd or Path.cwd()).expanduser()
    resolved_home = (home or Path.home()).expanduser()
    with tempfile.TemporaryDirectory(prefix=f"amb-trigger-test-{normalized}-") as temp_dir:
        temp_home = (bridge_home or Path(temp_dir) / "bridge-home").resolve()
        temp_home.mkdir(parents=True, exist_ok=True)
        sid = f"test-session-{normalized}"
        checks: list[dict[str, Any]] = []

        if normalized == "cline":
            block = render_managed_instruction_block("project:demo")
            ok = MANAGED_BLOCK_START in block and "six workflow moments" in block
            checks.append({"moment": "instruction_block", "support": "instruction_rule", "ok": ok})
            rule_paths = _cline_rule_paths(scope=scope, cwd=resolved_cwd, home=resolved_home)
            if not any(path.is_file() for path in rule_paths):
                checks.append(_not_installed_check(normalized, scope, rule_paths[0]))
            return {
                "schema": TRIGGER_TEST_SCHEMA,
                "ok": all(bool(item["ok"]) for item in checks),
                "client": normalized,
                "checks": checks,
            }

        if normalized in {"claude-code", "codex", "opencode"}:
            start_out = run_trigger_hook(
                normalized, {"hook_event_name": "SessionStart", "session_id": sid}, bridge_home=temp_home
            )
            checks.append(
                {
                    "moment": "session_start",
                    "ok": "additionalContext" in (start_out.get("hookSpecificOutput") or {}),
                }
            )
            prompt_out = run_trigger_hook(
                normalized,
                {"hook_event_name": "UserPromptSubmit", "session_id": sid, "prompt": "Why did we choose this schema?"},
                bridge_home=temp_home,
            )
            checks.append(
                {
                    "moment": "prompt_intent",
                    "ok": "additionalContext" in (prompt_out.get("hookSpecificOutput") or {}),
                }
            )
            write_out = run_trigger_hook(
                normalized,
                {
                    "hook_event_name": "PreToolUse",
                    "session_id": sid,
                    "tool_name": "Write",
                    "tool_input": {"file_path": "/workspace/app.py"},
                },
                bridge_home=temp_home,
            )
            write_repeat = run_trigger_hook(
                normalized,
                {
                    "hook_event_name": "PreToolUse",
                    "session_id": sid,
                    "tool_name": "Write",
                    "tool_input": {"file_path": "/workspace/app2.py"},
                },
                bridge_home=temp_home,
            )
            checks.append(
                {
                    "moment": "first_write",
                    "ok": "additionalContext" in (write_out.get("hookSpecificOutput") or {}) and write_repeat == {},
                }
            )
            fail_1 = run_trigger_hook(
                normalized,
                {"hook_event_name": "PostToolUseFailure", "session_id": sid, "is_interrupt": False},
                bridge_home=temp_home,
            )
            fail_2 = run_trigger_hook(
                normalized,
                {"hook_event_name": "PostToolUseFailure", "session_id": sid, "is_interrupt": False},
                bridge_home=temp_home,
            )
            checks.append(
                {
                    "moment": "repeated_failure",
                    "ok": fail_1 == {} and "additionalContext" in (fail_2.get("hookSpecificOutput") or {}),
                }
            )
            # An OpenCode subagent gets the rules at the start of its own session.
            handoff_payload = (
                {"hook_event_name": "SessionStart", "session_id": f"{sid}-subagent"}
                if normalized == "opencode"
                else {"hook_event_name": "PreToolUse", "session_id": sid, "tool_name": "Task", "tool_input": {}}
            )
            handoff_out = run_trigger_hook(normalized, handoff_payload, bridge_home=temp_home)
            checks.append(
                {
                    "moment": "subagent_handoff",
                    "ok": "additionalContext" in (handoff_out.get("hookSpecificOutput") or {}),
                }
            )
            decision_out = run_trigger_hook(
                normalized,
                {"hook_event_name": "UserPromptSubmit", "session_id": sid, "prompt": "From now on use pnpm."},
                bridge_home=temp_home,
            )
            decision_ctx = str((decision_out.get("hookSpecificOutput") or {}).get("additionalContext") or "")
            checks.append({"moment": "decision_stated", "ok": "lasting project decision" in decision_ctx})

        elif normalized == "cursor":
            start_out = run_trigger_hook(
                "cursor", {"hook_event_name": "sessionStart", "conversation_id": sid}, bridge_home=temp_home
            )
            checks.append({"moment": "session_start", "ok": "additional_context" in start_out})

            submit_out = run_trigger_hook(
                "cursor",
                {
                    "hook_event_name": "beforeSubmitPrompt",
                    "conversation_id": sid,
                    "prompt": "Why did tests fail last time?",
                },
                bridge_home=temp_home,
            )
            post_out = run_trigger_hook(
                "cursor",
                {
                    "hook_event_name": "postToolUse",
                    "conversation_id": sid,
                    "tool_name": "Write",
                    "tool_input": {"path": "/workspace/main.py"},
                },
                bridge_home=temp_home,
            )
            checks.append(
                {
                    "moment": "prompt_intent_and_first_write",
                    "ok": submit_out == {"continue": True} and "additional_context" in post_out,
                }
            )
            fail_1 = run_trigger_hook(
                "cursor",
                {"hook_event_name": "postToolUseFailure", "conversation_id": sid},
                bridge_home=temp_home,
            )
            fail_2 = run_trigger_hook(
                "cursor",
                {"hook_event_name": "postToolUseFailure", "conversation_id": sid},
                bridge_home=temp_home,
            )
            checks.append({"moment": "repeated_failure", "ok": fail_1 == {} and "additional_context" in fail_2})

            run_trigger_hook(
                "cursor",
                {"hook_event_name": "beforeSubmitPrompt", "conversation_id": sid, "prompt": "From now on use pnpm."},
                bridge_home=temp_home,
            )
            decision_out = run_trigger_hook(
                "cursor",
                {"hook_event_name": "postToolUse", "conversation_id": sid, "tool_name": "Read", "tool_input": {}},
                bridge_home=temp_home,
            )
            checks.append(
                {
                    "moment": "decision_stated",
                    "ok": "lasting project decision" in str(decision_out.get("additional_context") or ""),
                }
            )

        elif normalized == "vscode":
            start_out = run_trigger_hook(
                "vscode", {"hook_event_name": "sessionStart", "session_id": sid}, bridge_home=temp_home
            )
            checks.append({"moment": "session_start", "ok": "additionalContext" in start_out})

            prompt_out = run_trigger_hook(
                "vscode",
                {
                    "hook_event_name": "userPromptSubmitted",
                    "session_id": sid,
                    "prompt": "Why did this regression happen?",
                },
                bridge_home=temp_home,
            )
            pre_write = run_trigger_hook(
                "vscode",
                {
                    "hook_event_name": "preToolUse",
                    "session_id": sid,
                    "toolName": "editFiles",
                    "toolArgs": {"path": "/workspace/src/index.ts"},
                },
                bridge_home=temp_home,
            )
            checks.append(
                {
                    "moment": "prompt_intent_deferred_and_first_write",
                    "ok": prompt_out == {} and "additionalContext" in pre_write,
                }
            )
            fail_1 = run_trigger_hook(
                "vscode",
                {"hook_event_name": "postToolUse", "session_id": sid, "toolName": "runInTerminal", "isError": True},
                bridge_home=temp_home,
            )
            fail_2 = run_trigger_hook(
                "vscode",
                {"hook_event_name": "postToolUse", "session_id": sid, "toolName": "runInTerminal", "isError": True},
                bridge_home=temp_home,
            )
            checks.append({"moment": "repeated_failure", "ok": fail_1 == {} and "additionalContext" in fail_2})

            sub_out = run_trigger_hook(
                "vscode",
                {"hook_event_name": "subagentStart", "session_id": sid},
                bridge_home=temp_home,
            )
            checks.append({"moment": "subagent_handoff", "ok": "additionalContext" in sub_out})

            run_trigger_hook(
                "vscode",
                {"hook_event_name": "userPromptSubmitted", "session_id": sid, "prompt": "From now on use pnpm."},
                bridge_home=temp_home,
            )
            decision_out = run_trigger_hook(
                "vscode",
                {"hook_event_name": "preToolUse", "session_id": sid, "toolName": "readFile", "toolArgs": {}},
                bridge_home=temp_home,
            )
            checks.append(
                {
                    "moment": "decision_stated",
                    "ok": "lasting project decision" in str(decision_out.get("additionalContext") or ""),
                }
            )

        checks.append(
            _verify_installed_hook_command(
                normalized,
                scope=scope,
                cwd=resolved_cwd,
                home=resolved_home,
                temp_home=temp_home,
            )
        )

        return {
            "schema": TRIGGER_TEST_SCHEMA,
            "ok": all(bool(item["ok"]) for item in checks),
            "client": normalized,
            "checks": checks,
        }
