"""Records with a state, most of them with a number. Their rules run inside the store and revise transactions.

An agent that writes over MCP gets the same numbers and the same refusals as the CLI. The records are
ordinary memories, so an older AMB can read and check them. Their state is in ``state:``, because an
older AMB calls a store unhealthy when it meets a ``status:`` that it does not know.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from . import open_item_rules, postmortem_rules, skill_rules, skill_use_rules
from .structured_record import (
    StructuredRecord,
    normalize_field_name,
    parse_structured_content,
    set_header_fields,
    split_header,
)

if TYPE_CHECKING:
    from .repository import MemoryRow

# One entry per type. A type gives its number prefix and says what a new and a revised record become.
_RULES: dict[str, Any] = {
    rules.RECORD_TYPE: rules for rules in (open_item_rules, postmortem_rules, skill_rules, skill_use_rules)
}
# Work and bookkeeping, not knowledge: consolidation does not compare or score these.
NOT_KNOWLEDGE = (open_item_rules.RECORD_TYPE, skill_rules.RECORD_TYPE, skill_use_rules.RECORD_TYPE)

_NUMBER_RE = re.compile(r"([A-Z]{2})-(\d+)")


def managed_type(content: str) -> str | None:
    record_type = (parse_structured_content(content).first("record_type") or "").lower()
    return record_type if record_type in _RULES else None


def prepare_new(conn: sqlite3.Connection, *, namespace: str, content: str, record_type: str, actor: str | None) -> str:
    """The content to store. An item that is already open comes back as it is stored, so the caller finds a duplicate."""

    rules = _RULES[record_type]
    refuse_replacing_managed(conn, parse_structured_content(content).values("supersedes"), namespace=namespace)
    asked = read_fields(content)
    fields = rules.new_record(asked, actor=actor, now=datetime.now(UTC))
    for row in _current_rows(conn, record_type, namespace):
        if rules.is_same(read_fields(str(row["content"])), fields):
            return str(row["content"])
    if rules.PREFIX:
        wanted = _count(asked.first("number")) if rules.KEEPS_NUMBER else 0
        fields["number"] = _next_number(conn, record_type, namespace, wanted)
    return _shield(set_header_fields(content, fields))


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
    old, asked = read_fields(before), read_fields(content)
    if (asked.first("record_type") or record_type).lower() != record_type:
        raise ValueError(f"{old.first('number') or memory_id} stays a record of type {record_type}")
    newer = conn.execute(
        "SELECT successor_id FROM memory_revisions WHERE predecessor_id = ? LIMIT 1", (memory_id,)
    ).fetchone()
    if newer is not None:
        raise ValueError(f"{old.first('number') or memory_id} has a newer version: revise {newer['successor_id']}")
    refuse_replacing_managed(
        conn,
        [one for one in parse_structured_content(content).values("supersedes") if one != memory_id],
        namespace=namespace,
    )
    header, body = split_header(content.strip())
    emptied = {
        normalize_field_name(name) for name, _, value in (line.partition(":") for line in header) if not value.strip()
    }
    emptied &= set(getattr(rules, "CAN_BE_EMPTY", ()))
    old = StructuredRecord({name: values for name, values in old.fields.items() if name not in emptied})
    fields = rules.revised_record(old, asked, author=author, actor=actor, now=datetime.now(UTC))
    fields["supersedes"] = memory_id
    if rules.PREFIX and not fields["number"]:  # Written by something that did not know these rules.
        fields["number"] = _next_number(conn, record_type, namespace)
    if not body.strip():
        content = before
        for name in dict.fromkeys(normalize_field_name(line.partition(":")[0]) for line in header):
            fields.setdefault(name, " | ".join(asked.values(name)))
    return _shield(set_header_fields(content, fields))


def _shield(content: str) -> str:
    """Give the header its own value where the text below has a line such as ``Status: resolved``.

    The first value of a field counts, so prose cannot become the metadata of the record.
    """

    header, body = split_header(content)
    prose = parse_structured_content(body)
    own = parse_structured_content("\n".join(header))
    neutral = {"status": "active", "confidence": "observed"}
    return set_header_fields(
        content, {name: value for name, value in neutral.items() if prose.first(name) and not own.first(name)}
    )


def refuse_principal(before: MemoryRow, arguments: Mapping[str, Any], principal: str) -> str | None:
    """Why a principal who is not an admin may not revise this open item, or None.

    The caller may check this before the transaction: the content of a stored version does not change, and a
    version that was replaced in between cannot be revised.
    """

    content = str(arguments.get("replacement_content") or "").strip()
    text, title, tags = split_header(content)[1].strip(), arguments.get("title"), arguments.get("tags")
    more = [
        name
        for name, changed in (
            ("text", text and text != split_header(before.content)[1].strip()),
            ("title", title and str(title).strip() != (before.title or "")),
            ("tags", tags and not set(tags) <= set(before.tags)),
        )
        if changed
    ]
    return open_item_rules.refuse_principal(
        read_fields(before.content), read_fields(content), author=before.actor, principal=principal, more=more
    )


def summarize(content: str) -> str | None:
    """The state of a numbered record in a few words, or None for any other record."""

    record_type = managed_type(content)
    return _RULES[record_type].summary(read_fields(content)) if record_type else None


def refuse_replacing_managed(conn: sqlite3.Connection, targets: Iterable[str], *, namespace: str) -> None:
    """Another record must not hide a numbered one, because that would close it without its rules.

    Only a record of the same namespace could hide it. For any other id, this says nothing about what it is.
    """

    for target in targets:
        row = conn.execute(
            "SELECT mm.record_type FROM memory_metadata mm CROSS JOIN memories m ON m.id = mm.memory_id"
            " WHERE mm.memory_id = ? AND m.namespace = ?"
            " AND NOT EXISTS (SELECT 1 FROM memory_revisions r WHERE r.predecessor_id = mm.memory_id)",
            (target, namespace),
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


def read_fields(content: str) -> StructuredRecord:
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
    return _count(read_fields(str(row["content"])).first("number"))


def _count(number: str | None) -> int:
    match = _NUMBER_RE.fullmatch((number or "").upper())
    return int(match[2]) if match else 0


def _next_number(conn: sqlite3.Connection, record_type: str, namespace: str, wanted: int = 0) -> str:
    """Count up in ``bridge_metadata``, so that the number of a forgotten record is not used again.

    A wanted number is taken when it was never used. Otherwise the record gets the next one.
    """

    prefix = _RULES[record_type].PREFIX
    key = f"sequence:{record_type}:{namespace}"
    row = conn.execute("SELECT value FROM bridge_metadata WHERE key = ?", (key,)).fetchone()
    if row is not None:
        last = int(row["value"])
    else:  # The first number, or records that came in by another way than `store`.
        last = max([_count_of(record) for record in _current_rows(conn, record_type, namespace)], default=0)
    number = max(last + 1, wanted)
    conn.execute(
        "INSERT INTO bridge_metadata (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(number)),
    )
    return f"{prefix}-{number:03d}"
