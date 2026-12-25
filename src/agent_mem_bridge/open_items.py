"""``agent-memory-bridge items``: hand out work, see what went stale, and close it with evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .managed_records import find_number
from .memory_cli import resolve_default_namespace, truncate_on_word
from .open_item_rules import (
    DEFAULT_EXPECTED_DAYS,
    RECORD_TYPE,
    STATES,
    STEP_INTERVAL,
    STEPS,
    read_moment,
    state_of,
    times_postponed,
)
from .paths import resolve_bridge_db_path
from .repository import MEMORY_ROW_SELECT, MemoryRow, fetch_row_by_id
from .state_io import open_database_read_only
from .storage import MemoryStore
from .structured_record import build_structured_content, parse_structured_content

DIGEST_SCHEMA = "items.digest.v1"
ACTOR = "amb-items"
CHECK_WITHIN_DAYS = 2


def list_items(conn: sqlite3.Connection, namespace: str | None, *, done: bool = False) -> list[dict[str, Any]]:
    """The current version of every open item, the most urgent first. ``namespace`` None means all of them."""

    rows = conn.execute(
        f"""
        SELECT {MEMORY_ROW_SELECT} FROM memories
        WHERE id IN (SELECT memory_id FROM memory_metadata WHERE record_type = ?)
          AND NOT EXISTS (SELECT 1 FROM memory_revisions r WHERE r.predecessor_id = memories.id)
          AND (? IS NULL OR namespace = ?)
        """,
        (RECORD_TYPE, namespace, namespace),
    )
    items = [_item(MemoryRow.from_sqlite(row)) for row in rows]
    return sorted(
        (item for item in items if done or item["state"] != "done"), key=lambda item: (item["expected_by"], item["id"])
    )


def _item(memory: MemoryRow) -> dict[str, Any]:
    fields = parse_structured_content(memory.content)
    expected = read_moment(fields.first("expected_by"))
    if expected is None:  # Written without the rules: judge it by its age.
        expected = datetime.fromisoformat(memory.created_at) + timedelta(days=DEFAULT_EXPECTED_DAYS)
    return {
        "id": memory.id,
        "namespace": memory.namespace,
        "number": fields.first("number"),
        "claim": fields.first("claim") or memory.title or "",
        "state": state_of(fields),
        "owner": fields.first("owner"),
        "alternate_owner": fields.first("alternate_owner"),
        "expected_by": expected.isoformat(),
        "postponed": times_postponed(fields),
        "evidence": fields.first("evidence"),
        "returned_by": fields.first("returned_by"),
        "returned_at": fields.first("returned_at"),
        "checked_by": fields.first("checked_by"),
        "blocked_reason": fields.first("blocked_reason"),
        "escalation": fields.first("escalation"),
        "escalated_at": fields.first("escalated_at"),
    }


def stale_items(
    conn: sqlite3.Connection,
    namespace: str | None,
    *,
    check_within_days: float = CHECK_WITHIN_DAYS,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Items past their date, and returned items that nobody checked. Items that are done are never stale."""

    moment = now or datetime.now(UTC)
    stale = []
    for item in list_items(conn, namespace):
        since = datetime.fromisoformat(item["expected_by"])
        why = "blocked and past its date" if item["state"] == "blocked" else "past its date"
        if item["state"] == "returned":
            since = (read_moment(item["returned_at"]) or since) + timedelta(days=check_within_days)
            why = "returned, not checked"
        if moment <= since:
            continue
        stale.append({**item, "why": why, "days": (moment - since).days, "next_step": _next_step(item, moment)})
    return sorted(stale, key=lambda item: -item["days"])


def _next_step(item: dict[str, Any], now: datetime) -> str | None:
    """The escalation that is due now. None when the last one is less than a day old or there is no further one."""

    last = read_moment(item["escalated_at"])
    if last is not None and now - last < STEP_INTERVAL:
        return None
    ahead = STEPS[STEPS.index(item["escalation"]) + 1 :] if item["escalation"] in STEPS else STEPS
    return next((step for step in ahead if step != "alternate" or item["alternate_owner"]), None)


def escalate(store: MemoryStore, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Move each stale item one step, as a revision that says why."""

    moved = []
    for item in items:
        step = item["next_step"]
        if step is None:
            continue
        reason = f"{item['why']} for {item['days']} days: {step}"
        content = build_structured_content({"record_type": RECORD_TYPE, "escalation": step})
        try:
            result = store.revise(item["id"], replacement_content=content, actor=ACTOR, reason=reason)
        except ValueError:
            continue  # Someone changed it since the digest was read.
        moved.append({"id": result["successor_id"], "number": item["number"], "step": step})
    return moved


def digest(
    db_path: Path,
    namespace: str | None,
    *,
    apply: bool = False,
    check_within_days: float = CHECK_WITHIN_DAYS,
    now: datetime | None = None,
) -> dict[str, Any]:
    def read() -> tuple[list[dict[str, Any]], int]:
        conn = open_database_read_only(db_path)
        try:
            items = stale_items(conn, namespace, check_within_days=check_within_days, now=now)
            return items, len(list_items(conn, namespace))
        finally:
            conn.close()

    stale, unfinished = read()
    moved = escalate(MemoryStore(db_path), stale) if apply and stale else []
    if moved:
        stale, unfinished = read()
    return {
        "schema": DIGEST_SCHEMA,
        "mode": "escalated" if apply else "dry-run",
        "namespace": namespace,
        "unfinished": unfinished,
        "stale": stale,
        "escalated": moved,
    }


def render_digest(report: dict[str, Any]) -> str:
    where = report["namespace"] or "all namespaces"
    lines = [f"{len(report['stale'])} of {report['unfinished']} unfinished items in {where} are stale."]
    for item in report["stale"]:
        lines.append(f"- {describe(item)}, {item['why']} for {_days(item['days'])}{_asked(item)}")
    if report["mode"] == "dry-run" and any(item["next_step"] for item in report["stale"]):
        lines.append("Nothing was changed. `--escalate` reminds, then hands over, then asks for a person.")
    for step in report["escalated"]:
        lines.append(f"Escalated {step['number'] or step['id']}: {step['step']}")
    return "\n".join(lines)


def describe(item: dict[str, Any]) -> str:
    return f"{item['number'] or item['id']} {truncate_on_word(item['claim'], 90)} ({item['owner'] or 'no owner'})"


def _asked(item: dict[str, Any]) -> str:
    notes = []
    if item["escalation"]:
        notes.append("needs a person" if item["escalation"] == "person" else f"escalated: {item['escalation']}")
    if item["postponed"]:
        notes.append(f"postponed {item['postponed']} times")
    if item["state"] == "blocked":
        notes.append(f"blocked by: {item['blocked_reason']}")
    return "".join(f"; {note}" for note in notes)


def _days(count: int) -> str:
    return "less than a day" if count < 1 else "1 day" if count == 1 else f"{count} days"


def startup_notice(namespace: str, *, db_path: Path) -> str | None:
    """One line for the start of a session, only when something in this project is stale."""

    if not db_path.is_file():
        return None
    conn = open_database_read_only(db_path)
    try:
        stale = stale_items(conn, namespace)
    finally:
        conn.close()
    if not stale:
        return None
    person = [item for item in stale if item["escalation"] == "person"]
    first = (person or stale)[0]
    ask = (
        "Ask the user what should happen to it."
        if person
        else "If it is yours, `revise` it with `state: returned` and `evidence:`."
    )
    if first["state"] == "returned" and not person:
        ask = "If you did not work on it, compare its evidence with the claim, then `revise` it with `state: done` and `check:`."
    return (
        f"[amb-items] {len(stale)} open items in `{namespace}` are stale. First: {describe(first)}, {first['why']} "
        f"for {_days(first['days'])}. {ask} The full list: `agent-memory-bridge items digest`."
    )


def file_evidence(value: str) -> str:
    """Add the hash to a file, so that a later change shows. Other evidence stays as it is."""

    path = Path(value)
    if value.startswith(("http://", "https://", "commit:", "record:")) or "@sha256:" in value:
        return value
    if not path.is_file():
        raise ValueError(f"no such file: {value}")
    return f"{value}@sha256:{_sha256(path)}"


def changed_evidence(evidence: str | None) -> list[str]:
    """Files that are gone or no longer have the hash that was returned."""

    changed = []
    for part in (evidence or "").split(" | "):
        name, separator, expected = part.strip().rpartition("@sha256:")
        if separator and not (Path(name).is_file() and _sha256(Path(name)) == expected):
            changed.append(name)
    return changed


def _sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def add_items_parser(subparsers: Any) -> None:
    parser = subparsers.add_parser(
        "items",
        help="Hand out work, list what went stale, and close it with evidence that someone else checked.",
        description="Run it on the machine that holds the store. Agents can use `store` and `revise` instead.",
    )
    commands = parser.add_subparsers(dest="items_command", required=True)
    add = commands.add_parser("add", help="Open an item.")
    add.add_argument("claim", help="What has to be done.")
    update = commands.add_parser("update", help="Return, block, close, reopen, hand over or reschedule an item.")
    update.add_argument("item", help="Number such as OI-001, or a memory ID.")
    update.add_argument("--state", choices=STATES)
    update.add_argument("--claim", help="New wording. Only while the item is open.")
    update.add_argument(
        "--evidence", action="append", help="File, URL, commit:<hash> or record:<id>. A file gets a SHA-256."
    )
    update.add_argument("--check", help="To close: what you compared and found.")
    update.add_argument("--blocked-reason", help="To block: what it waits for.")
    update.add_argument("--reason", help="Why it changes. Kept in the trail.")
    for command in (add, update):
        command.add_argument("--by", required=True, help="Who does this. The name decides who may close the item.")
        command.add_argument("--owner", help="Who has to do it." + (" Default: --by." if command is add else ""))
        command.add_argument("--alternate-owner", help="Who takes over when the owner does not deliver.")
        command.add_argument("--expected-by", metavar="DATE", help="Such as 2027-01-31.")
        command.add_argument("--brief", help="More detail, on one line.")
    listing = commands.add_parser("list", help="List unfinished items.")
    listing.add_argument("--done", action="store_true", help="Also list items that are done.")
    stale = commands.add_parser("digest", help="List stale items. Changes nothing without --escalate.")
    stale.add_argument("--escalate", action="store_true", help="Move each stale item one step, at most once a day.")
    stale.add_argument(
        "--check-within", type=float, default=CHECK_WITHIN_DAYS, metavar="DAYS", help="Time to check returned work."
    )
    for command in (listing, stale):
        command.add_argument("--all", action="store_true", help="Read all namespaces.")
        command.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format.")
    for command in (add, update, listing, stale):
        command.add_argument("--namespace", help="Default: bound namespace, else project:<folder>.")


def run_items(args: argparse.Namespace) -> int:
    namespace = None if getattr(args, "all", False) else resolve_default_namespace(args.namespace)
    db_path = resolve_bridge_db_path()
    try:
        if args.items_command == "digest":
            report = digest(db_path, namespace, apply=args.escalate, check_within_days=args.check_within)
            print(json.dumps(report, indent=2, ensure_ascii=False) if args.format == "json" else render_digest(report))
            return 0
        if args.items_command == "list":
            conn = open_database_read_only(db_path)
            try:
                items = list_items(conn, namespace, done=args.done)
            finally:
                conn.close()
            if args.format == "json":
                print(json.dumps(items, indent=2, ensure_ascii=False))
            else:
                print("\n".join(f"{item['state']:<9} {item['expected_by'][:10]} {describe(item)}" for item in items))
            return 0
        assert namespace is not None
        fields = {
            name: getattr(args, name, None)
            for name in (
                "state",
                "claim",
                "owner",
                "alternate_owner",
                "expected_by",
                "brief",
                "check",
                "blocked_reason",
            )
        }
        store = MemoryStore(db_path)
        if args.items_command == "add":
            content = build_structured_content({"record_type": RECORD_TYPE, **{k: v for k, v in fields.items() if v}})
            memory_id = str(store.store(namespace=namespace, content=content, actor=args.by)["id"])
        else:
            memory_id = _update(store, namespace, fields, args)
        with store._connect() as conn:
            row = fetch_row_by_id(conn, memory_id)
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f"agent-memory-bridge items: {exc}", file=sys.stderr)
        return 2
    item = _item(MemoryRow.from_sqlite(row)) if row is not None else {}
    print(f"{describe(item)}: {item['state']}, expected by {item['expected_by'][:10]}")
    return 0


def _update(store: MemoryStore, namespace: str, fields: dict[str, str | None], args: argparse.Namespace) -> str:
    with store._connect() as conn:
        memory_id = find_number(conn, args.item, namespace) or args.item
        row = fetch_row_by_id(conn, memory_id)
    if row is None or MemoryRow.from_sqlite(row).record_type != RECORD_TYPE:
        raise ValueError(f"no open item {args.item} in {namespace}")
    if args.evidence:
        fields["evidence"] = " | ".join(file_evidence(value) for value in args.evidence)
    if args.state == "done":
        evidence = fields.get("evidence") or parse_structured_content(str(row["content"])).first("evidence")
        if changed := changed_evidence(evidence):
            raise ValueError(f"the evidence is missing here or changed since it was returned: {', '.join(changed)}")
    given = {name: value for name, value in fields.items() if value}
    if not given:
        raise ValueError("nothing to change")
    content = build_structured_content({"record_type": RECORD_TYPE, **given})
    result = store.revise(memory_id, replacement_content=content, actor=args.by, reason=args.reason)
    return str(result["successor_id"])
