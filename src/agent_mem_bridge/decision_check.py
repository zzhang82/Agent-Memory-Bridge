"""Check a change set against the project's current decisions.

``decisions export`` writes the current decisions from the local store to a
Markdown file the team commits (``.amb/decisions.md``). ``decisions check``
reads that file and a list of changed files, and reports:

* conflicts: a change adds or edits a file that a decision ``forbids``;
* reminders: a change touches a path a decision ``applies_to``.

Only path globs written on the decision are matched, so every finding can be
traced to a line the team wrote; nothing is guessed from the claim's wording.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from .memory_cli import list_memories
from .namespaces import canonical_namespace
from .paths import resolve_repository_snapshot_root
from .project_resolution import default_project_namespace
from .storage import MemoryStore
from .structured_record import parse_structured_content

DEFAULT_DECISIONS_FILE = ".amb/decisions.md"
REPORT_MARKER = "<!-- amb-decision-check -->"
EMPTY_REPORT_MARKER = "<!-- amb-decision-check:none -->"
EXPORT_LIMIT = 1_000
LIVE_VALIDITY = ("unbounded", "current")
WRITE_STATUSES = ("A", "M", "R")
STATUS_WORDS = {"A": "adds", "M": "changes", "R": "renames into", "D": "deletes"}


@dataclass(frozen=True, slots=True)
class Decision:
    claim: str
    reason: str
    applies_to: tuple[str, ...] = ()
    forbids: tuple[str, ...] = ()
    decided: str = ""
    id: str = ""


@dataclass(frozen=True, slots=True)
class FileChange:
    status: str
    path: str


def _globs(value: str | None) -> tuple[str, ...]:
    return tuple(part.strip() for part in (value or "").split("|") if part.strip())


def current_decisions(store: MemoryStore, namespace: str) -> list[Decision]:
    """Return the live, non-superseded decision records in ``namespace``, oldest first."""
    listing = list_memories(store, namespace=namespace, kind="memory", limit=EXPORT_LIMIT)
    decisions: list[Decision] = []
    for item in sorted(listing["items"], key=lambda row: str(row["id"])):
        if item.get("validity_status") not in LIVE_VALIDITY:
            continue
        record = parse_structured_content(str(item.get("content") or ""))
        claim = record.first("claim")
        if record.first("record_type") != "decision" or not claim:
            continue
        decisions.append(
            Decision(
                claim=claim,
                reason=record.first("reason") or "",
                applies_to=_globs(record.first("applies_to")),
                forbids=_globs(record.first("forbids")),
                decided=str(item.get("created_at") or "")[:10],
                id=str(item["id"]),
            )
        )
    return decisions


def render_decisions_file(decisions: list[Decision], namespace: str) -> str:
    lines = [
        "# Project decisions",
        "",
        f"<!-- Exported by `agent-memory-bridge decisions export` from {namespace}. "
        "Change a decision through your agent (`revise`), then export again; edits here are overwritten. -->",
    ]
    for decision in decisions:
        lines.extend(["", f"## {decision.claim}", ""])
        fields = (
            ("reason", decision.reason),
            ("applies_to", " | ".join(decision.applies_to)),
            ("forbids", " | ".join(decision.forbids)),
            ("decided", decision.decided),
            ("id", decision.id),
        )
        lines.extend(f"- {key}: {value}" for key, value in fields if value)
    return "\n".join(lines) + "\n"


def parse_decisions_file(text: str) -> list[Decision]:
    decisions: list[Decision] = []
    claim: str | None = None
    fields: dict[str, str] = {}

    def flush() -> None:
        if claim:
            decisions.append(
                Decision(
                    claim=claim,
                    reason=fields.get("reason", ""),
                    applies_to=_globs(fields.get("applies_to")),
                    forbids=_globs(fields.get("forbids")),
                    decided=fields.get("decided", ""),
                    id=fields.get("id", ""),
                )
            )

    for line in text.splitlines():
        if line.startswith("## "):
            flush()
            claim, fields = line[3:].strip(), {}
        elif claim and line.startswith("- "):
            key, separator, value = line[2:].partition(":")
            if separator:
                fields.setdefault(key.strip(), value.strip())
    flush()
    return decisions


def parse_name_status(text: str) -> list[FileChange]:
    """Read ``git diff --name-status`` lines (``M\\tpath``, ``R100\\told\\tnew``)."""
    changes: list[FileChange] = []
    for line in text.splitlines():
        parts = line.rstrip("\n").split("\t")
        if len(parts) < 2 or not parts[0]:
            continue
        status = parts[0][0].upper()
        if status == "R" and len(parts) >= 3:
            changes.append(FileChange("D", parts[1]))
            changes.append(FileChange("R", parts[2]))
        elif status in STATUS_WORDS:
            changes.append(FileChange(status, parts[1]))
        else:
            changes.append(FileChange("M", parts[1]))
    return changes


def git_changes(base: str) -> list[FileChange]:
    result = subprocess.run(
        ["git", "diff", "--name-status", "-M", f"{base}...HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise ValueError(result.stderr.strip() or f"git diff against {base} failed")
    return parse_name_status(result.stdout)


def path_matches(pattern: str, path: str) -> bool:
    """Match like .gitignore: a pattern without "/" matches the file name at any depth."""
    pattern = pattern.strip().lstrip("/")
    if pattern.endswith("/"):
        return path.startswith(pattern)
    if "/" not in pattern:
        return fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], pattern)
    return fnmatch.fnmatchcase(path, pattern)


def check_changes(decisions: list[Decision], changes: list[FileChange]) -> dict:
    conflicts: list[dict] = []
    reminders: list[dict] = []
    for decision in decisions:
        hits = [
            {"status": change.status, "path": change.path}
            for change in changes
            if change.status in WRITE_STATUSES and any(path_matches(glob, change.path) for glob in decision.forbids)
        ]
        if hits:
            conflicts.append({"decision": _decision_dict(decision), "changes": hits})
            continue
        touched = sorted(
            {change.path for change in changes if any(path_matches(glob, change.path) for glob in decision.applies_to)}
        )
        if touched:
            reminders.append({"decision": _decision_dict(decision), "paths": touched})
    return {
        "schema": "memory.decision_check.v1",
        "decisions_checked": len(decisions),
        "files_changed": len({change.path for change in changes}),
        "conflicts": conflicts,
        "reminders": reminders,
    }


def _decision_dict(decision: Decision) -> dict:
    return {"claim": decision.claim, "reason": decision.reason, "decided": decision.decided, "id": decision.id}


def render_check_markdown(report: dict) -> str:
    conflicts, reminders = report["conflicts"], report["reminders"]
    if not conflicts and not reminders:
        return "\n".join(
            [
                REPORT_MARKER,
                EMPTY_REPORT_MARKER,
                f"No recorded decision applies to the {report['files_changed']} changed file(s) "
                f"({report['decisions_checked']} decisions checked).",
            ]
        )
    lines = [REPORT_MARKER, "### Project decisions for this change", ""]
    if conflicts:
        lines.append(f"**{len(conflicts)} conflict{'s' if len(conflicts) != 1 else ''}**")
        lines.append("")
        for item in conflicts:
            decision = item["decision"]
            for change in item["changes"]:
                lines.append(
                    f"- This change {STATUS_WORDS[change['status']]} `{change['path']}`, but a decision forbids it:"
                )
            lines.extend(_decision_lines(decision))
        lines.append("")
    if reminders:
        lines.append(f"**{len(reminders)} decision{'s' if len(reminders) != 1 else ''} to keep in mind**")
        lines.append("")
        for item in reminders:
            shown = ", ".join(f"`{path}`" for path in item["paths"][:5])
            more = f" and {len(item['paths']) - 5} more" if len(item["paths"]) > 5 else ""
            lines.append(f"- Applies to {shown}{more}:")
            lines.extend(_decision_lines(item["decision"]))
        lines.append("")
    lines.append(
        "If a decision is out of date, revise it with your agent and run `agent-memory-bridge decisions export`."
    )
    return "\n".join(lines)


def _decision_lines(decision: dict) -> list[str]:
    decided = f" (decided {decision['decided']})" if decision["decided"] else ""
    lines = [f"  > {decision['claim']}{decided}"]
    if decision["reason"]:
        lines.append(f"  > Why: {decision['reason']}")
    return lines


def run_decisions_export(args: argparse.Namespace) -> int:
    namespace = (
        canonical_namespace(args.namespace)
        if args.namespace
        else default_project_namespace(Path.cwd(), snapshot_root=resolve_repository_snapshot_root())
    )
    decisions = current_decisions(MemoryStore.from_env(), namespace)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_decisions_file(decisions, namespace), encoding="utf-8")
    guarded = sum(1 for decision in decisions if decision.applies_to or decision.forbids)
    print(
        f"Wrote {len(decisions)} decision{'s' if len(decisions) != 1 else ''} from {namespace} to {args.output}"
        f" ({guarded} with applies_to or forbids paths). Commit it so `decisions check` can run in CI."
    )
    return 0


def run_decisions_check(args: argparse.Namespace) -> int:
    as_json = args.format == "json"
    decisions_file = Path(args.file)
    if not decisions_file.is_file():
        return _fail(f"{decisions_file} not found; run `agent-memory-bridge decisions export` and commit it", as_json)
    try:
        if args.base:
            changes = git_changes(args.base)
        elif args.changes == "-":
            changes = parse_name_status(sys.stdin.read())
        else:
            changes = parse_name_status(Path(args.changes).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return _fail(str(exc), as_json)

    report = check_changes(parse_decisions_file(decisions_file.read_text(encoding="utf-8")), changes)
    print(json.dumps(report, indent=2, ensure_ascii=False) if as_json else render_check_markdown(report))
    return 1 if args.fail_on_conflict and report["conflicts"] else 0


def _fail(message: str, as_json: bool) -> int:
    if as_json:
        print(json.dumps({"ok": False, "error": message}))
    else:
        print(f"agent-memory-bridge decisions: {message}", file=sys.stderr)
    return 2
