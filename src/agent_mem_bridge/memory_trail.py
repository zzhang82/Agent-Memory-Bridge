"""``agent-memory-bridge memory trail``: how a record got to what it says now.

One record reads like an ADR: what it says, why, how far to trust it, and every version before it with
who changed it and why. Without an id, the changes of a whole namespace are listed in order. Everything
comes from links, annotations and tombstones the store already keeps.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from .consolidate import UNDO_SOURCE_APP
from .managed_records import find_number, summarize
from .memory_cli import _SUPERSEDED_SQL, resolve_default_namespace
from .paths import resolve_bridge_db_path
from .repository import ARCHIVE_REASON, MemoryRow, fetch_row_by_id, fetch_tombstone_metadata
from .state_io import open_database_read_only
from .structured_record import parse_structured_content
from .trust import load_trust_evidence, score_memory
from .upkeep import label

TRAIL_SCHEMA = "memory.trail.v1"
CHANGES_SCHEMA = "memory.changes.v1"
_REASON_FIELDS = ("reason", "rationale", "why", "cause")


def build_trail(conn: sqlite3.Connection, memory_id: str, *, repository_root: Path | None = None) -> dict[str, Any]:
    """Collect every version connected to one record, oldest first."""

    namespace = _namespace_of(conn, memory_id)
    links = _connected_links(conn, memory_id, namespace)
    ids = {memory_id, *(one for link in links for one in (link["from"], link["to"]))}
    steps: list[dict[str, Any]] = []
    rows: dict[str, MemoryRow] = {}
    for one in ids:
        row = fetch_row_by_id(conn, one)
        if row is not None:
            rows[one] = memory = MemoryRow.from_sqlite(row)
            steps.append(_step(memory))
            continue
        tombstone = fetch_tombstone_metadata(conn, one)
        if tombstone is not None:
            steps.append({"id": one, "at": _written_at(one) or tombstone["deleted_at"], "forgotten": True})
    if not steps:
        return {"schema": TRAIL_SCHEMA, "found": False, "id": memory_id}
    by_id = {step["id"]: step for step in steps}
    for link in links:
        step = by_id.get(link["to"] if not link["archived"] else link["from"])
        if step is None:
            continue
        if link["archived"]:
            step["archived_into"] = link["to"]
            step["archived_at"] = link["at"]
            step["archived_by"] = link["reason"].removeprefix(ARCHIVE_REASON)
        else:
            step["replaces"] = link["from"]
            if link["reason"]:
                step["changed_because"] = link["reason"]
    steps.sort(key=lambda step: (step["at"], step["id"]))

    # Follow the links from the record that was asked for to the one that holds now.
    onward = {link["from"]: link["to"] for link in links}
    current, seen = memory_id, {memory_id}
    while (following := onward.get(current)) and following not in seen:
        current = following
        seen.add(current)
    holder = rows.get(current)
    trust = None
    if holder is not None:
        trust = score_memory(holder, load_trust_evidence(conn, [holder]), repository_root=repository_root).as_dict()
    return {
        "schema": TRAIL_SCHEMA,
        "found": True,
        "id": memory_id,
        "current_id": current,
        "current": _step(holder) if holder is not None else None,
        "status": "forgotten" if holder is None else summarize(holder.content) or holder.status or "current",
        "namespace": next((memory.namespace for memory in rows.values()), None),
        "trust": trust,
        "steps": steps,
        "feedback": _feedback(conn, current),
        "linked": _linked(conn, sorted(ids), namespace),
    }


def _namespace_of(conn: sqlite3.Connection, memory_id: str) -> str | None:
    """Where a record is or was. For an id that AMB does not know: where the first record that replaces it is."""

    for sql in (
        "SELECT namespace FROM memories WHERE id = ?",
        "SELECT namespace FROM memory_tombstones WHERE forgotten_id = ?",
        "SELECT m.namespace FROM memory_edges e CROSS JOIN memories m ON m.id = e.source_id"
        " WHERE e.target_id = ? AND e.relation = 'supersedes' ORDER BY e.source_id LIMIT 1",
    ):
        if row := conn.execute(sql, (memory_id,)).fetchone():
            return str(row["namespace"])
    return None


def _connected_links(conn: sqlite3.Connection, memory_id: str, namespace: str | None) -> list[dict[str, Any]]:
    """Every replacement and archive link in the same family, whichever version was asked for.

    A supersedes link from or to another namespace replaces nothing, also when its target was forgotten since.
    """

    found: dict[tuple[str, str], dict[str, Any]] = {}
    frontier, seen = [memory_id], {memory_id}
    while frontier:
        one = frontier.pop()
        rows = conn.execute(
            """
            SELECT predecessor_id, successor_id, actor, COALESCE(reason, '') AS reason, created_at
            FROM memory_revisions WHERE predecessor_id = ? OR successor_id = ?
            UNION ALL
            SELECT e.target_id, e.source_id, NULL, '', m.created_at
            FROM memory_edges e CROSS JOIN memories m ON m.id = e.source_id
            LEFT JOIN memories t ON t.id = e.target_id
            LEFT JOIN memory_tombstones gone ON gone.forgotten_id = e.target_id
            WHERE e.relation = 'supersedes' AND e.source_id != e.target_id AND (e.target_id = ? OR e.source_id = ?)
              AND m.namespace = COALESCE(?, m.namespace)
              AND m.namespace = COALESCE(t.namespace, gone.namespace, m.namespace)
            """,
            (one, one, one, one, namespace),
        ).fetchall()
        for row in rows:
            key = (str(row["predecessor_id"]), str(row["successor_id"]))
            # The revision link comes first and knows the reason; the edge only confirms it.
            found.setdefault(
                key,
                {
                    "from": key[0],
                    "to": key[1],
                    "by": row["actor"],
                    "reason": str(row["reason"]),
                    "at": str(row["created_at"]),
                    "archived": str(row["reason"]).startswith(ARCHIVE_REASON),
                },
            )
            for other in key:
                if other not in seen:
                    seen.add(other)
                    frontier.append(other)
    return list(found.values())


def _step(memory: MemoryRow) -> dict[str, Any]:
    record = parse_structured_content(memory.content)
    step: dict[str, Any] = {
        "id": memory.id,
        "at": memory.created_at,
        "by": memory.actor,
        "client": memory.source_client,
        "record_type": memory.record_type,
        "says": " ".join(part for part in (record.first("number"), record.first("claim") or label(memory)) if part),
        "state": summarize(memory.content),
        "reason": next((value for name in _REASON_FIELDS if (value := record.first(name))), None),
    }
    undone = [
        str(note["created_at"])
        for note in memory.annotations
        if (said := note.get("provenance") or {}).get("source_app") == UNDO_SOURCE_APP and said.get("restored")
    ]
    if undone:
        step["archive_undone_at"] = undone[-1]
    return {key: value for key, value in step.items() if value is not None}


def _written_at(memory_id: str) -> str | None:
    """A record id starts with the UTC time it was written, which outlives the record."""

    digits = memory_id.partition("-")[0]
    if len(digits) != 20 or not digits.isdigit():
        return None
    date, clock = digits[:8], digits[8:]
    return f"{date[:4]}-{date[4:6]}-{date[6:]}T{clock[:2]}:{clock[2:4]}:{clock[4:6]}.{clock[6:]}+00:00"


def _feedback(conn: sqlite3.Connection, memory_id: str) -> dict[str, int]:
    return {
        str(row["outcome"]): int(row["votes"])
        for row in conn.execute(
            """
            SELECT outcome, COUNT(DISTINCT feedback_identity_digest) AS votes
            FROM retrieval_feedback head
            WHERE memory_id = ? AND feedback_type != 'retraction' AND NOT EXISTS (
                SELECT 1 FROM retrieval_feedback child WHERE child.supersedes_feedback_id = head.feedback_id
            )
            GROUP BY outcome ORDER BY outcome
            """,
            (memory_id,),
        )
    }


def _linked(conn: sqlite3.Connection, versions: list[str], namespace: str | None) -> list[dict[str, str]]:
    """Current records that point at any version of this one. A contradiction counts only in the same namespace."""

    marks = ", ".join("?" for _ in versions)
    rows = conn.execute(
        f"""
        SELECT DISTINCT e.source_id, e.relation FROM memory_edges e CROSS JOIN memories s ON s.id = e.source_id
        WHERE e.target_id IN ({marks}) AND e.source_id NOT IN ({marks}) AND e.relation != 'supersedes' AND e.source_id != e.target_id
          AND NOT EXISTS (SELECT 1 FROM memory_revisions r WHERE r.predecessor_id = e.source_id)
          AND (e.relation != 'contradicts' OR s.namespace = COALESCE(?, s.namespace))
        ORDER BY e.source_id
        """,
        (*versions, *versions, namespace),
    ).fetchall()
    linked = []
    for row in rows:
        source = fetch_row_by_id(conn, str(row["source_id"]))
        if source is not None:
            memory = MemoryRow.from_sqlite(source)
            linked.append({"id": memory.id, "relation": str(row["relation"]), "says": _step(memory)["says"]})
    return linked


def render_trail(trail: dict[str, Any]) -> str:
    current = trail["current"]
    lines = [f"# {current['says'] if current else 'A forgotten record'}", ""]
    lines.append(f"- Status: {trail['status']}")
    lines.append(f"- Record: `{trail['current_id']}` in {trail['namespace'] or 'an unknown namespace'}")
    if trail["trust"]:
        trust = trail["trust"]
        reasons = ", ".join(f"{item['reason']} {item['points']:+d}" for item in trust["reasons"])
        lines.append(f"- Trust: {trust['score']} ({trust['level']})" + (f": {reasons}" if reasons else ""))
    if trail["feedback"]:
        lines.append("- Feedback: " + ", ".join(f"{votes} {outcome}" for outcome, votes in trail["feedback"].items()))
    if current and current.get("reason"):
        lines.extend(["", "## Why", "", current["reason"]])
    lines.extend(["", "## How it got here", ""])
    for number, step in enumerate(trail["steps"], start=1):
        lines.append(f"{number}. {_step_line(step)}")
    if trail["linked"]:
        lines.extend(["", "## Linked records", ""])
        lines.extend(f"- {item['says']} ({item['relation']}, `{item['id']}`)" for item in trail["linked"])
    return "\n".join(lines)


def _step_line(step: dict[str, Any]) -> str:
    day = step["at"][:10]
    if step.get("forgotten"):
        return f"{day}: a version that was forgotten (`{step['id']}`)"
    who = " via ".join(part for part in (step.get("by"), step.get("client")) if part)
    text = f"{day}{f', {who}' if who else ''}: {step.get('state') or step['says']}"
    if step.get("reason"):
        text += f" Why: {step['reason']}"
    if step.get("changed_because"):
        text += f" Changed because: {step['changed_because']}"
    if step.get("archived_into"):
        text += (
            f" Archived {step['archived_at'][:10]} as a copy of `{step['archived_into']}` (run {step['archived_by']})."
        )
    if step.get("archive_undone_at"):
        text += f" Brought back {step['archive_undone_at'][:10]}."
    return text


def build_changes(conn: sqlite3.Connection, namespace: str, *, limit: int) -> dict[str, Any]:
    """The latest changes of a namespace, oldest first: stored, replaced, archived and forgotten."""

    rows = conn.execute(
        """
        SELECT id AS id, created_at AS at, 'stored' AS event, NULL AS other, NULL AS reason FROM memories
        WHERE namespace = :ns AND kind = 'memory' AND COALESCE(is_learning_candidate, 0) = 0
          AND NOT EXISTS (
              SELECT 1 FROM memory_revisions r
              WHERE r.successor_id = memories.id AND COALESCE(r.reason, '') NOT LIKE :archive
          )
        UNION ALL
        SELECT r.successor_id, r.created_at, 'replaced', r.predecessor_id, r.reason
        FROM memory_revisions r JOIN memories m ON m.id = r.successor_id
        WHERE m.namespace = :ns AND COALESCE(r.reason, '') NOT LIKE :archive
        UNION ALL
        SELECT r.predecessor_id, r.created_at, 'archived', r.successor_id, r.reason
        FROM memory_revisions r JOIN memories m ON m.id = r.predecessor_id
        WHERE m.namespace = :ns AND r.reason LIKE :archive
        UNION ALL
        SELECT forgotten_id, deleted_at, 'forgotten', NULL, NULL FROM memory_tombstones
        WHERE namespace = :ns AND kind = 'memory'
        ORDER BY at DESC, id DESC LIMIT :limit
        """,
        {"ns": namespace, "archive": f"{ARCHIVE_REASON}%", "limit": max(1, limit)},
    ).fetchall()
    changes = []
    for row in reversed(rows):
        change = {key: row[key] for key in ("at", "event", "id", "other", "reason") if row[key] is not None}
        for key, name in (("id", "says"), ("other", "other_says")):
            source = fetch_row_by_id(conn, str(change[key])) if key in change else None
            if source is not None:
                step = _step(MemoryRow.from_sqlite(source))
                change[name] = step["says"] if "state" not in step else f"{step['says']} ({step['state']})"
        changes.append(change)
    current = conn.execute(
        f"SELECT COUNT(*) FROM memories WHERE namespace = ? AND kind = 'memory'"
        f" AND COALESCE(is_learning_candidate, 0) = 0 AND NOT {_SUPERSEDED_SQL}",
        (namespace,),
    ).fetchone()[0]
    return {"schema": CHANGES_SCHEMA, "namespace": namespace, "current_records": int(current), "changes": changes}


def render_changes(report: dict[str, Any]) -> str:
    lines = [f"# Changes in {report['namespace']}", "", f"{report['current_records']} current records.", ""]
    for change in report["changes"]:
        says = change.get("says", "a record that was forgotten")
        text = f"- {change['at'][:10]} {change['event']}: "
        if change["event"] == "replaced":
            text += f"{change.get('other_says', 'a forgotten version')} -> {says}"
        elif change["event"] == "archived":
            text += f"{says}, a copy of `{change['other']}`"
        else:
            text += says
        reason = change.get("reason")
        if reason and change["event"] == "replaced":
            text += f" Because: {reason}"
        lines.append(f"{text} (`{change['id']}`)")
    if not report["changes"]:
        lines.append("Nothing is stored here yet.")
    return "\n".join(lines)


def run_memory_trail(args: argparse.Namespace) -> int:
    try:
        conn = open_database_read_only(resolve_bridge_db_path())
        try:
            if args.id is None:
                report = build_changes(conn, resolve_default_namespace(args.namespace), limit=args.limit)
            else:
                asked = args.id.strip()
                memory_id = find_number(conn, asked, resolve_default_namespace(args.namespace)) or asked
                report = build_trail(conn, memory_id, repository_root=Path.cwd())
        finally:
            conn.close()
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f"agent-memory-bridge memory trail: {exc}", file=sys.stderr)
        return 2
    if not report.get("found", True):
        print(f"agent-memory-bridge: record not found: {args.id}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(render_changes(report) if args.id is None else render_trail(report))
    return 0
