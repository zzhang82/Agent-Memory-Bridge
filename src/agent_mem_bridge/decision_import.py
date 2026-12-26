"""Turn rules a project already wrote down into decisions AMB can recall.

``agent-memory-bridge decisions import`` reads CLAUDE.md, AGENTS.md and ADR files,
shows each rule it found with its source line, and saves only what the user
confirms. Re-running it is safe: a decision that is already stored is reported
as a duplicate, not stored twice, and a rule that was replaced since is named but
not offered again.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .namespaces import canonical_namespace
from .paths import resolve_repository_snapshot_root
from .project_resolution import default_project_namespace
from .replaced_rules import load_replaced, lookup
from .storage import MemoryStore
from .structured_record import build_structured_content
from .triggers import MANAGED_BLOCK_END, MANAGED_BLOCK_START

RULE_FILES = ("CLAUDE.md", "AGENTS.md")
ADR_DIRS = ("docs/adr", "docs/adrs", "docs/decisions", "doc/adr", "adr")
CLOSED_ADR_STATUSES = ("superseded", "deprecated", "rejected")

MIN_RULE_CHARS = 15
MAX_RULE_CHARS = 300
MAX_REASON_CHARS = 500
IMPORT_TAG = "imported"

BULLET_RE = re.compile(r"^ {0,3}(?:[-*+]|\d+[.)])\s+(?P<text>.+)$")
HEADING_RE = re.compile(r"^(?P<marks>#{1,6})\s+(?P<text>.+?)\s*#*\s*$")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
LINK_ONLY_RE = re.compile(r"^\[[^\]]*\]\([^)]*\)\.?$")
CODE_ONLY_RE = re.compile(r"^`[^`]+`\.?$")
ADR_PREFIX_RE = re.compile(r"^(?:ADR[- ]?)?\d+\s*[:.\-]\s*", re.IGNORECASE)
ADR_DECISION_HEADING_RE = re.compile(r"^#{2,6}\s+decision(?:\s+outcome)?\s*$", re.IGNORECASE | re.MULTILINE)
INLINE_STATUS_RE = re.compile(r"^\s*status\s*:\s*(?P<value>.+)$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class ImportedDecision:
    claim: str
    reason: str
    source: str

    def content(self) -> str:
        return build_structured_content(
            {
                "record_type": "decision",
                "claim": self.claim,
                "reason": self.reason,
                "evidence_refs": self.source,
            }
        )

    def title(self) -> str:
        return self.claim if len(self.claim) <= 80 else self.claim[:77].rstrip() + "..."


def find_source_files(root: Path) -> list[Path]:
    """Return the rule files and ADRs a project usually has, in a stable order."""
    found = [root / name for name in RULE_FILES if (root / name).is_file()]
    for adr_dir in ADR_DIRS:
        directory = root / adr_dir
        if directory.is_dir():
            found.extend(sorted(path for path in directory.glob("*.md") if path.name.lower() != "readme.md"))
    return found


def extract_decisions(path: Path, root: Path) -> list[ImportedDecision]:
    """Extract decisions from one Markdown file: an ADR, or a file of rules.

    A file other than CLAUDE.md/AGENTS.md with a "Decision" heading is read as an ADR (one decision per file);
    any other file is read as a list of rules (one decision per bullet).
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    source = _display_path(path, root)
    if path.name not in RULE_FILES and ADR_DECISION_HEADING_RE.search(text):
        return _extract_adr(text, source)
    return _extract_rules(text, source)


def _extract_rules(text: str, source: str) -> list[ImportedDecision]:
    decisions: list[ImportedDecision] = []
    heading = ""
    in_fence = False
    in_managed_block = False
    skip_section_level = 0
    for number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith(MANAGED_BLOCK_START):
            in_managed_block = True
        if in_managed_block:
            in_managed_block = not stripped.startswith(MANAGED_BLOCK_END)
            continue
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        heading_match = HEADING_RE.match(line)
        if heading_match:
            level = len(heading_match["marks"])
            if skip_section_level and level > skip_section_level:
                continue
            heading = heading_match["text"].strip()
            # The README's "Project decisions (Agent Memory Bridge)" snippet tells
            # the agent how to use AMB; it is not a project decision.
            skip_section_level = level if "agent memory bridge" in heading.casefold() else 0
            continue
        if skip_section_level:
            continue
        bullet = BULLET_RE.match(line)
        if not bullet:
            continue
        rule = _clean_rule(bullet["text"])
        if rule is None:
            continue
        reason = f"Written in {source}" + (f" under “{heading}”." if heading else ".")
        decisions.append(ImportedDecision(claim=rule, reason=reason, source=f"{source}:{number}"))
    return decisions


def _clean_rule(raw: str) -> str | None:
    rule = " ".join(raw.split())
    if rule.startswith(("[ ]", "[x]", "[X]")):
        return None
    if not MIN_RULE_CHARS <= len(rule) <= MAX_RULE_CHARS:
        return None
    if rule.endswith(":") or LINK_ONLY_RE.match(rule) or CODE_ONLY_RE.match(rule):
        return None
    return rule


def _extract_adr(text: str, source: str) -> list[ImportedDecision]:
    title = ""
    sections: dict[str, list[tuple[int, str]]] = {}
    current: str | None = None
    status = ""
    in_fence = False
    for number, line in enumerate(text.splitlines(), start=1):
        if FENCE_RE.match(line):
            in_fence = not in_fence
        if in_fence:
            continue
        heading_match = HEADING_RE.match(line)
        if heading_match:
            heading_text = heading_match["text"].strip()
            if len(heading_match["marks"]) == 1 and not title:
                title = ADR_PREFIX_RE.sub("", heading_text).strip()
                current = None
            else:
                current = heading_text.casefold()
            continue
        status_match = INLINE_STATUS_RE.match(line)
        if status_match and not status:
            status = status_match["value"]
        if current is not None:
            sections.setdefault(current, []).append((number, line))

    status_lines = _section(sections, "status")
    status = " ".join(line for _, line in status_lines) or status
    if any(word in status.casefold() for word in CLOSED_ADR_STATUSES):
        return []

    decision_line, decision_text = _first_paragraph(sections.get("decision") or sections.get("decision outcome") or [])
    claim = _first_sentences(decision_text, MAX_RULE_CHARS) or title
    if not claim:
        return []
    _, context_text = _first_paragraph(_section(sections, "context"))
    reason = _first_sentences(context_text, MAX_REASON_CHARS) or f"Recorded in {source}."
    line = decision_line or 1
    return [ImportedDecision(claim=claim, reason=reason, source=f"{source}:{line}")]


def _section(sections: dict[str, list[tuple[int, str]]], name: str) -> list[tuple[int, str]]:
    """Return the first section whose heading is ``name`` or starts with it ("Context and Problem Statement")."""
    for heading, lines in sections.items():
        if heading == name or heading.startswith(name + " "):
            return lines
    return []


def _first_paragraph(lines: list[tuple[int, str]]) -> tuple[int, str]:
    start = 0
    words: list[str] = []
    for number, line in lines:
        stripped = line.strip()
        if not stripped:
            if words:
                break
            continue
        start = start or number
        words.append(BULLET_RE.sub(r"\g<text>", stripped))
    return start, " ".join(" ".join(words).split())


def _first_sentences(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("; "))
    return cut[: end + 1] if end > 0 else cut.rstrip() + "..."


def _display_path(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _unique_claims(decisions: Iterable[ImportedDecision]) -> list[ImportedDecision]:
    """Keep the first copy of a rule that appears in more than one file (CLAUDE.md and AGENTS.md often match)."""
    seen: set[str] = set()
    unique: list[ImportedDecision] = []
    for decision in decisions:
        key = decision.claim.casefold()
        if key not in seen:
            seen.add(key)
            unique.append(decision)
    return unique


def parse_selection(raw: str, count: int) -> list[int]:
    """Parse ``1,3,5-7`` into zero-based indexes, rejecting numbers out of range."""
    picked: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        first, _, last = part.partition("-")
        if not first.isdigit() or (last and not last.isdigit()):
            raise ValueError(f"cannot read '{part}'; use numbers like 1,3,5-7")
        low, high = int(first), int(last or first)
        if low < 1 or high > count or low > high:
            raise ValueError(f"'{part}' is outside 1-{count}")
        picked.extend(index - 1 for index in range(low, high + 1) if index - 1 not in picked)
    if not picked:
        raise ValueError("no numbers given")
    return picked


def run_import(args: argparse.Namespace) -> int:
    root = Path.cwd()
    as_json = args.format == "json"
    paths: list[Path] = []
    for raw in args.paths:
        path = Path(raw)
        if path.is_dir():
            paths.extend(sorted(p for p in path.glob("*.md") if p.name.lower() != "readme.md"))
        elif path.is_file():
            paths.append(path)
        else:
            return _fail(f"file not found: {raw}", as_json)
    if not args.paths:
        paths = find_source_files(root)

    decisions = _unique_claims(decision for path in paths for decision in extract_decisions(path, root))
    namespace = (
        canonical_namespace(args.namespace)
        if args.namespace
        else default_project_namespace(root, snapshot_root=resolve_repository_snapshot_root())
    )

    try:
        replaced = load_replaced(root, namespace)
    except (OSError, ValueError, sqlite3.Error):
        replaced = {}  # The preview needs only the files.
    old = [(decision, hit) for decision in decisions if (hit := lookup(decision.claim, replaced))]
    decisions = [decision for decision in decisions if not lookup(decision.claim, replaced)]

    selected: list[int] = []
    if args.only:
        try:
            selected = parse_selection(args.only, len(decisions))
        except ValueError as exc:
            return _fail(f"--only: {exc}", as_json)
    elif args.yes:
        selected = list(range(len(decisions)))

    results: list[dict[str, object]] = []
    if selected:
        store = MemoryStore.from_env()
        for index in selected:
            decision = decisions[index]
            payload = store.store(
                namespace=namespace,
                content=decision.content(),
                kind="memory",
                tags=[IMPORT_TAG],
                title=decision.title(),
            )
            results.append(
                {
                    "number": index + 1,
                    "id": payload.get("id"),
                    "duplicate_of": payload.get("duplicate_of"),
                }
            )

    rerun = " ".join(
        ["agent-memory-bridge decisions import", *args.paths, *(["--namespace", namespace] if args.namespace else [])]
    )
    report = {
        "schema": "memory.decision_import.v1",
        "rerun": rerun,
        "namespace": namespace,
        "files": [_display_path(path, root) for path in paths],
        "decisions": [
            {"number": number, "claim": d.claim, "reason": d.reason, "source": d.source}
            for number, d in enumerate(decisions, start=1)
        ],
        "replaced": [
            {"claim": d.claim, "source": d.source, "current": hit.current, "current_id": hit.current_id}
            for d, hit in old
        ],
        "saved": [item for item in results if not item["duplicate_of"]],
        "already_saved": [item for item in results if item["duplicate_of"]],
    }
    print(json.dumps(report, indent=2, ensure_ascii=False) if as_json else render_import_markdown(report))
    return 0


def render_import_markdown(report: dict) -> str:
    decisions = report["decisions"]
    namespace = report["namespace"]
    if not report["files"]:
        return (
            "No CLAUDE.md, AGENTS.md or ADR folder (docs/adr, docs/decisions) found here.\n"
            "Run this from your project root, or name the files: agent-memory-bridge decisions import NOTES.md"
        )
    old = [f"- {d['source']} says: {d['claim']}\n  now: {d['current']}" for d in report["replaced"]]
    if old:
        old = ["", "Replaced since, so not offered. Change the file:", *old]
    if not decisions and old:
        return "\n".join([f"Read {', '.join(report['files'])} and found no new rules.", *old])
    if not decisions:
        return f"Read {', '.join(report['files'])} but found no rules to import."

    saved, already = report["saved"], report["already_saved"]
    if saved or already:
        line = f"Saved {len(saved)} decision{'s' if len(saved) != 1 else ''} to {namespace}."
        if already:
            line += f" {len(already)} {'was' if len(already) == 1 else 'were'} already there."
        return "\n".join([line, f"Ask your agent to `recall` in {namespace} to use them.", *old])

    lines = [
        f"Found {len(decisions)} rule{'s' if len(decisions) != 1 else ''} in {', '.join(report['files'])}. "
        "Nothing is saved yet.",
        "",
    ]
    lines.extend(f"{d['number']}. {d['claim']}  ({d['source']})" for d in decisions)
    lines.extend(
        [
            "",
            f"Save the ones that are real decisions to {namespace}:",
            f"  {report['rerun']} --only 1,3,5-7   (or --yes to save all)",
            *old,
        ]
    )
    return "\n".join(lines)


def _fail(message: str, as_json: bool) -> int:
    if as_json:
        print(json.dumps({"ok": False, "error": message}))
    else:
        print(f"agent-memory-bridge decisions import: {message}", file=sys.stderr)
    return 2
