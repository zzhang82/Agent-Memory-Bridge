"""Records with a number and a state. Their rules run inside the store and revise transactions.

An agent that writes over MCP gets the same numbers and the same refusals as the CLI. The records are
ordinary memories, so an older AMB can read and check them. Their state is in ``state:``, because an
older AMB calls a store unhealthy when it meets a ``status:`` that it does not know.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from . import open_item_rules
from .structured_record import (
    StructuredRecord,
    normalize_field_name,
    parse_structured_content,
    set_header_fields,
    split_header,
)

# One entry per type. A type gives its number prefix, its fields and what a new and a revised record become.
_RULES = {open_item_rules.RECORD_TYPE: open_item_rules}
MANAGED_TYPES = tuple(_RULES)

_NUMBER_RE = re.compile(r"([A-Z]{2})-(\d+)")


def managed_type(content: str) -> str | None:
    record_type = (parse_structured_content(content).first("record_type") or "").lower()
    return record_type if record_type in _RULES else None


def prepare_new(conn: sqlite3.Connection, *, namespace: str, content: str, record_type: str, actor: str | None) -> str:
    """The content to store. An item that is already open comes back as it is stored, so the caller finds a duplicate."""

    rules = _RULES[record_type]
    refuse_replacing_managed(conn, parse_structured_content(content).values("supersedes"))
    asked = _fields(content)
    fields = rules.new_item(asked, actor=actor, now=datetime.now(UTC))
    for row in _current_rows(conn, record_type, namespace):
        known = parse_structured_content(str(row["content"]))
        if rules.state_of(known) != "done" and all(
            _plain(known.first(name)) == _plain(fields[name]) for name in ("claim", "brief")
        ):
            return str(row["content"])
    fields["number"] = _next_number(conn, record_type, namespace)
    return set_header_fields(content, fields)


def prepare_revision(
    conn: sqlite3.Connection,
    *,
    memory_id: str,
    namespace: str,
    before: str,
    author: str | None,
    content: str,
    record_type: str,
    actor: str | None,
) -> str:
    """The content of the next version. A replacement that has only fields keeps the text below them."""

    rules = _RULES[record_type]
    old, asked = _fields(before), _fields(content)
    if (asked.first("record_type") or record_type).lower() != record_type:
        raise ValueError(f"{old.first('number') or memory_id} stays a record of type {record_type}")
    newer = conn.execute(
        "SELECT successor_id FROM memory_revisions WHERE predecessor_id = ? LIMIT 1", (memory_id,)
    ).fetchone()
    if newer is not None:
        raise ValueError(f"{old.first('number') or memory_id} has a newer version: revise {newer['successor_id']}")
    refuse_replacing_managed(
        conn, [one for one in parse_structured_content(content).values("supersedes") if one != memory_id]
    )
    fields = rules.revised_item(old, asked, author=author, actor=actor, now=datetime.now(UTC))
    fields["supersedes"] = memory_id
    if not fields["number"]:  # Written by something that did not know these rules.
        fields["number"] = _next_number(conn, record_type, namespace)
    header, body = split_header(content.strip())
    if not body.strip():
        content = before
        for name in dict.fromkeys(normalize_field_name(line.partition(":")[0]) for line in header):
            fields.setdefault(name, " | ".join(asked.values(name)))
    return set_header_fields(content, fields)


def summarize(content: str) -> str | None:
    """The state of a numbered record in a few words, or None for any other record."""

    record_type = managed_type(content)
    return _RULES[record_type].summary(parse_structured_content(content)) if record_type else None


def refuse_replacing_managed(conn: sqlite3.Connection, targets: Iterable[str]) -> None:
    """Another record must not hide a numbered one, because that would close it without its rules."""

    for target in targets:
        row = conn.execute(
            "SELECT record_type FROM memory_metadata WHERE memory_id = ?"
            " AND NOT EXISTS (SELECT 1 FROM memory_revisions r WHERE r.predecessor_id = memory_id)",
            (target,),
        ).fetchone()
        if row is not None and row["record_type"] in _RULES:
            raise ValueError(f"{target} is a record of type {row['record_type']}: change it with `revise`")


def find_number(conn: sqlite3.Connection, number: str, namespace: str) -> str | None:
    """The id of the current version of ``OI-001`` in a namespace."""

    match = _NUMBER_RE.fullmatch(number.strip().upper())
    record_type = next((name for name, rules in _RULES.items() if match and rules.PREFIX == match[1]), None)
    if match is None or record_type is None:
        return None
    for row in _current_rows(conn, record_type, namespace):
        if _count_of(row) == int(match[2]):
            return str(row["id"])
    return None


def _fields(content: str) -> StructuredRecord:
    """The fields above the text. In a record that starts with text, the fields wherever they are."""

    header = parse_structured_content("\n".join(split_header(content)[0]))
    return header if header.first("record_type") else parse_structured_content(content)


def _current_rows(conn: sqlite3.Connection, record_type: str, namespace: str) -> list[Any]:
    return conn.execute(
        """
        SELECT m.id, m.content FROM memory_metadata mm JOIN memories m ON m.id = mm.memory_id
        WHERE mm.record_type = ? AND m.namespace = ?
          AND NOT EXISTS (SELECT 1 FROM memory_revisions r WHERE r.predecessor_id = m.id)
        ORDER BY m.created_at, m.id
        """,
        (record_type, namespace),
    ).fetchall()


def _count_of(row: Any) -> int:
    match = _NUMBER_RE.fullmatch(parse_structured_content(str(row["content"])).first("number") or "")
    return int(match[2]) if match else 0


def _next_number(conn: sqlite3.Connection, record_type: str, namespace: str) -> str:
    """Count up in ``bridge_metadata``, so that the number of a forgotten record is not used again."""

    prefix = _RULES[record_type].PREFIX
    key = f"sequence:{record_type}:{namespace}"
    row = conn.execute("SELECT value FROM bridge_metadata WHERE key = ?", (key,)).fetchone()
    # The counter is missing when records came in by another way than `store`.
    taken = [_count_of(record) for record in _current_rows(conn, record_type, namespace)]
    number = max([int(row["value"]) if row is not None else 0, *taken]) + 1
    conn.execute(
        "INSERT INTO bridge_metadata (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(number)),
    )
    return f"{prefix}-{number:03d}"


def _plain(value: str | None) -> str:
    return " ".join((value or "").casefold().split())
