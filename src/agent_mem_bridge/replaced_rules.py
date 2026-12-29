"""Find lines in agent rule files that still state a decision that was replaced.

``revise`` retires a decision in the store. The same rule in ``CLAUDE.md`` stays, and the client loads it at the
start of every session. Only a whole rule or sentence with the same words counts, so a rule that merely mentions
the old choice is never named, and a rule in other words is not found. Nothing here writes.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .memory_cli import truncate_on_word
from .paths import resolve_bridge_db_path, resolve_remote_authority_url, resolve_repository_snapshot_root
from .project_resolution import default_project_namespace
from .repository import ARCHIVE_REASON
from .state_io import open_database_read_only
from .structured_record import parse_structured_content
from .upkeep import loose_text_key

NEGATION_RE = re.compile(r"\b(not|never|don't|do not|avoid|instead of|no longer|deprecated|forbidden)\b", re.IGNORECASE)
_BLOCK_START_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_SENTENCE_END_RE = re.compile(r"(?<=[.!?;])\s+|(?<=[。！？；])")
_LISTED_AT_START = 2


@dataclass(frozen=True, slots=True)
class Replaced:
    """A claim that no longer holds, and what holds now."""

    claim: str
    current: str
    current_id: str


@dataclass(frozen=True, slots=True)
class OldRule:
    line: int
    text: str
    replaced: Replaced


def replaced_decisions(conn: sqlite3.Connection, namespace: str) -> dict[tuple[str, ...], Replaced]:
    """The words of each replaced decision or constraint. One that was made again later holds, so it is left out."""

    claims = {}
    for row in conn.execute(
        "SELECT m.id, m.content FROM memories m JOIN memory_metadata mm ON mm.memory_id = m.id"
        " WHERE m.namespace = ? AND mm.record_type IN ('decision', 'constraint')"
        " AND COALESCE(m.is_learning_candidate, 0) = 0",
        (namespace,),
    ):
        if claim := parse_structured_content(str(row["content"])).first("claim"):
            claims[str(row["id"])] = claim
    onward: dict[str, tuple[str, bool]] = {}
    for row in conn.execute(
        """
        SELECT e.target_id AS old, e.source_id AS new, '' AS reason
        FROM memory_edges e CROSS JOIN memories s ON s.id = e.source_id
        WHERE e.relation = 'supersedes' AND e.source_id != e.target_id AND s.namespace = ?
        UNION ALL
        SELECT predecessor_id, successor_id, COALESCE(reason, '') FROM memory_revisions
        """,
        (namespace,),
    ):
        # Consolidation archives a copy in favour of the same rule. That replaces nothing.
        onward[str(row["old"])] = (str(row["new"]), not str(row["reason"]).startswith(ARCHIVE_REASON))
    found = {}
    for memory_id, claim in claims.items():
        latest, changed, seen = memory_id, False, {memory_id}
        while (step := onward.get(latest)) and step[0] not in seen:
            latest, changed = step[0], changed or step[1]
            seen.add(latest)
        if changed and latest in claims:
            found[loose_text_key(claim)] = Replaced(claim, claims[latest], latest)
    for memory_id, claim in claims.items():
        if memory_id not in onward:
            found.pop(loose_text_key(claim), None)
    return found


def load_replaced(root: Path, namespace: str | None = None) -> dict[tuple[str, ...], Replaced]:
    """The replaced decisions of the project at ``root``, or nothing when this machine does not hold its store."""

    db_path = resolve_bridge_db_path()
    if resolve_remote_authority_url() or not db_path.is_file():
        return {}
    namespace = namespace or default_project_namespace(root, snapshot_root=resolve_repository_snapshot_root())
    conn = open_database_read_only(db_path)
    try:
        return replaced_decisions(conn, namespace)
    finally:
        conn.close()


def lookup(text: str, replaced: Mapping[tuple[str, ...], Replaced]) -> Replaced | None:
    """The replaced decision that ``text``, or one sentence in it, states."""

    for part in (text, *_SENTENCE_END_RE.split(text)):
        if (key := loose_text_key(part)) and key in replaced:
            return replaced[key]
    return None


def old_rules(text: str, replaced: Mapping[tuple[str, ...], Replaced]) -> list[OldRule]:
    """Each rule or paragraph of a Markdown file that states a replaced decision, with its first line.

    A section such as "No longer true" is left out, because it names old rules on purpose.
    """

    found = []
    block: list[str] = []
    start = 0
    in_code = under_negation = False

    def close() -> None:
        if block and not under_negation and (hit := lookup(" ".join(block), replaced)):
            found.append(OldRule(start, " ".join(block), hit))
        block.clear()

    for number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        fence = stripped.startswith(("```", "~~~"))
        if fence or in_code or not stripped or stripped.startswith("#") or _BLOCK_START_RE.match(line):
            close()
        if stripped.startswith("#") and not in_code:
            under_negation = bool(NEGATION_RE.search(stripped))
        in_code ^= fence
        if fence or in_code or not stripped or stripped.startswith("#"):
            continue
        if not block:
            start = number
        block.append(_BLOCK_START_RE.sub("", stripped))
    close()
    return found


def startup_notice(root: Path, namespace: str, *, db_path: Path) -> str | None:
    """One line for the start of a session, when a rule file at the top of the project states a replaced decision."""

    from .rule_scan import RULE_FILE_NAMES

    files = [path for name in sorted(RULE_FILE_NAMES) if (path := root / name).is_file()]
    if not files or not db_path.is_file():
        return None
    conn = open_database_read_only(db_path)
    try:
        replaced = replaced_decisions(conn, namespace)
    finally:
        conn.close()
    if not replaced:
        return None
    hits: dict[tuple[Path, int], tuple[str, OldRule]] = {}
    for path in files:
        for rule in old_rules(path.read_text(encoding="utf-8", errors="replace"), replaced):
            hits.setdefault((path.resolve(), rule.line), (path.name, rule))
    if not hits:
        return None
    listed = [
        f'{name}:{rule.line} says "{truncate_on_word(rule.replaced.claim, 100)}", '
        f'now "{truncate_on_word(rule.replaced.current, 100)}"'
        for name, rule in list(hits.values())[:_LISTED_AT_START]
    ]
    more = f"; and {len(hits) - len(listed)} more: `agent-memory-bridge scan`" if len(hits) > len(listed) else ""
    return (
        f"[amb-rules] Rule files still state decisions that were replaced: {'; '.join(listed)}{more}. "
        "Follow the new ones. Tell the user in one line, and offer to change the file."
    )
