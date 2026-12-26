"""Open items: they go stale in sight, and the one who did the work cannot close them (#165)."""

from __future__ import annotations

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agent_mem_bridge import open_items
from agent_mem_bridge.cli import main
from agent_mem_bridge.consolidate import consolidate, run_nightly
from agent_mem_bridge.memory_index import compile_memory_index
from agent_mem_bridge.open_items import digest, list_items, render_digest, startup_notice
from agent_mem_bridge.storage import MemoryStore
from agent_mem_bridge.structured_record import parse_structured_content, set_header_fields

NS = "project:shop"
URL = "https://example.com/run/7"


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MemoryStore:
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_HOME", str(tmp_path))
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_DB_PATH", str(tmp_path / "bridge.db"))
    monkeypatch.chdir(tmp_path)
    return MemoryStore(tmp_path / "bridge.db")


def lines(**fields: str) -> str:
    return "\n".join(["record_type: open-item", *(f"{name}: {value}" for name, value in fields.items())])


def opened(store: MemoryStore, claim: str = "Fix the login test", **fields: str) -> str:
    return str(store.store(NS, lines(claim=claim, **{"owner": "bob", **fields}), actor="lead")["id"])


def changed(store: MemoryStore, item: str, actor: str | None, **fields: str) -> str:
    return str(store.revise(item, replacement_content=lines(**fields), actor=actor)["successor_id"])


def returned(store: MemoryStore, item: str, actor: str = "bob") -> str:
    return changed(store, item, actor, state="returned", evidence=URL)


def closed(store: MemoryStore, item: str, actor: str = "lead") -> str:
    return changed(store, item, actor, state="done", check="Ran it 50 times, no failure")


def current(store: MemoryStore) -> dict[str, Any]:
    with store._connect() as conn:
        (item,) = list_items(conn, NS, done=True)
    return item


def text(store: MemoryStore, memory_id: str) -> str:
    with store._connect() as conn:
        return str(conn.execute("SELECT content FROM memories WHERE id = ?", (memory_id,)).fetchone()[0])


def in_days(count: float) -> datetime:
    return datetime.now(UTC) + timedelta(days=count)


def test_an_item_gets_a_number_an_owner_and_a_date(store: MemoryStore) -> None:
    store.store(NS, lines(claim="Fix the login test"), actor="lead")
    item = current(store)
    assert (item["number"], item["owner"], item["state"]) == ("OI-001", "lead", "open")
    assert datetime.fromisoformat(item["expected_by"]) - in_days(7) < timedelta(minutes=1)
    assert store.recall(NS, "login test", tags_any=["kind:open-item"])["count"] == 1


def test_the_life_of_an_item(store: MemoryStore) -> None:
    item = opened(store, brief="It fails one run in ten", expected_by="2031-05-02")
    item = changed(store, item, "bob", state="blocked", blocked_reason="no access to CI")
    assert current(store)["blocked_reason"] == "no access to CI"
    item = changed(store, item, "bob", state="open")
    assert current(store)["blocked_reason"] is None
    item = returned(store, item)
    item = changed(store, item, "lead", state="open")  # Sent back: the next return needs new evidence.
    assert current(store)["evidence"] is None
    closed(store, returned(store, item))

    item_now = current(store)
    assert (item_now["number"], item_now["state"], item_now["checked_by"]) == ("OI-001", "done", "lead")
    fields = parse_structured_content(text(store, item_now["id"]))
    assert fields.first("brief") == "It fails one run in ten"
    assert fields.first("expected_by") == "2031-05-02T23:59:59+00:00"


@pytest.mark.parametrize(
    ("actor", "fields", "why"),
    [
        ("lead", {"state": "done"}, "check"),
        ("lead", {"state": "done", "check": "fine", "evidence": "https://example.com/other"}, "not what was returned"),
        ("bob", {"state": "done", "check": "fine"}, "cannot close it"),
        (" BOB ", {"state": "done", "check": "fine"}, "cannot close it"),
        (None, {"state": "done", "check": "fine"}, "pass `actor`"),
        ("lead", {"state": "done", "check": "fine", "claim": "Skip the login test"}, "only while its state is open"),
        ("lead", {"state": "finished"}, "state of an open item"),
        ("lead", {"state": "blocked"}, "blocked_reason"),
        ("lead", {"status": "done", "check": "fine"}, "not `status:`"),
    ],
)
def test_closing_needs_evidence_and_someone_else(
    store: MemoryStore, actor: str | None, fields: dict[str, str], why: str
) -> None:
    item = returned(store, opened(store))
    with pytest.raises(ValueError, match=why):
        changed(store, item, actor, **fields)
    assert current(store)["state"] == "returned"


@pytest.mark.parametrize("evidence", ["", "I ran it", "tests/login.py", f"{URL} | trust me"])
def test_a_return_needs_evidence_that_can_be_checked(store: MemoryStore, evidence: str) -> None:
    item = opened(store)
    with pytest.raises(ValueError, match="evidence"):
        changed(store, item, "bob", state="returned", evidence=evidence)


def test_handing_the_item_over_does_not_let_the_author_close_it(store: MemoryStore) -> None:
    item = changed(store, opened(store), "bob", owner="carol")
    item = returned(store, item, actor="dave")
    for name in ("bob", "carol", "dave"):
        with pytest.raises(ValueError, match="cannot close it"):
            closed(store, item, actor=name)
    # What a caller writes about who worked on it is not used.
    with pytest.raises(ValueError, match="cannot close it"):
        changed(store, item, "bob", state="done", check="fine", worked_by="nobody", number="OI-900")
    closed(store, item)
    assert current(store)["number"] == "OI-001"


def test_whoever_swaps_the_evidence_cannot_close_the_item(store: MemoryStore) -> None:
    item = changed(store, returned(store, opened(store)), "lead", evidence="https://example.com/better")
    assert current(store)["returned_by"] == "lead"
    with pytest.raises(ValueError, match="cannot close it"):
        closed(store, item)
    closed(store, item, actor="carol")


def test_there_is_no_way_round_the_rules(store: MemoryStore) -> None:
    item = opened(store)
    with pytest.raises(ValueError, match="starts as"):
        store.store(NS, lines(claim="Other", state="done"), actor="bob")
    with pytest.raises(ValueError, match="change it with `revise`"):
        store.store(NS, f"The login test is fixed.\nsupersedes: {item}", actor="bob")
    with pytest.raises(ValueError, match="change it with `revise`"):
        store.store(NS, lines(claim="Other", supersedes=item), actor="bob")
    note = store.store(NS, "Login notes")["id"]
    with pytest.raises(ValueError, match="change it with `revise`"):
        store.revise(note, replacement_content=f"Login notes, all done.\nsupersedes: {item}")
    with pytest.raises(ValueError, match="stays a record of type"):
        store.revise(item, replacement_content="record_type: note\nclaim: done", actor="bob")
    with pytest.raises(ValueError, match="store a new record"):
        store.revise(note, replacement_content=lines(claim="Notes"), actor="bob")
    newer = returned(store, item)
    with pytest.raises(ValueError, match=f"revise {newer}"):
        closed(store, item)
    with pytest.raises(ValueError, match="is done"):
        changed(store, closed(store, newer), "bob", owner="bob")


def test_the_text_below_the_fields_is_kept(store: MemoryStore) -> None:
    body = "\nSteps to repeat:\n\nstate: this line is prose, not a field"
    item = str(store.store(NS, lines(claim="Fix it", pr="12") + "\n" + body, actor="bob")["id"])
    item = changed(store, item, "bob", state="returned", evidence=URL, ticket="7")
    after = text(store, item)
    assert after.endswith(body)
    fields = parse_structured_content(after)
    assert [fields.first(name) for name in ("state", "pr", "ticket")] == ["returned", "12", "7"]
    # An agent may also send the whole record back, as it recalled it, with new text.
    whole = set_header_fields(after, {"state": "open"}).replace("Steps to repeat", "How to repeat")
    assert "How to repeat" in text(store, str(store.revise(item, replacement_content=whole)["successor_id"]))


def test_numbers_are_unique_and_never_used_again(store: MemoryStore) -> None:
    with ThreadPoolExecutor(8) as pool:
        ids = list(pool.map(lambda index: opened(store, f"Item {index}"), range(16)))
    with store._connect() as conn:
        items = {item["id"]: item["number"] for item in list_items(conn, NS)}
    assert sorted(items.values()) == [f"OI-{number:03d}" for number in range(1, 17)]
    store.forget(next(one for one in ids if items[one] == "OI-016"))
    with store._connect() as conn:
        opened(store, "One more")
        assert "OI-017" in {item["number"] for item in list_items(conn, NS)}
    assert parse_structured_content(text(store, store.store("project:other", lines(claim="x"), actor="a")["id"])).first(
        "number"
    ) == ("OI-001")


def test_the_same_open_work_is_one_item(store: MemoryStore) -> None:
    first = opened(store)
    again = store.store(NS, lines(claim="fix the  Login test", owner="carol"), actor="carol")
    assert (again["stored"], again["id"]) == (False, first)
    closed(store, returned(store, first))
    assert store.store(NS, lines(claim="Fix the login test"), actor="carol")["stored"] is True


def test_the_digest_lists_stale_items_and_leaves_out_the_rest(store: MemoryStore) -> None:
    opened(store, "Late", expected_by="2026-01-01")
    blocked = opened(store, "Stuck", expected_by="2026-01-01")
    changed(store, blocked, "bob", state="blocked", blocked_reason="no key")
    returned(store, opened(store, "Unchecked"))
    closed(store, returned(store, opened(store, "Closed", expected_by="2026-01-01")))
    opened(store, "In time", expected_by="2099-01-01")
    before = list(sqlite3.connect(store.db_path).iterdump())

    now = digest(store.db_path, NS)
    assert {item["claim"]: item["why"] for item in now["stale"]} == {
        "Late": "past its date",
        "Stuck": "blocked and past its date",
    }
    later = digest(store.db_path, NS, now=in_days(3))
    assert {item["claim"] for item in later["stale"]} == {"Late", "Stuck", "Unchecked"}
    assert (later["unfinished"], later["mode"]) == (4, "dry-run")
    assert "returned, not checked for 1 day" in render_digest(later)
    assert digest(store.db_path, "project:other")["stale"] == []
    assert list(sqlite3.connect(store.db_path).iterdump()) == before


def test_escalation_moves_one_step_a_day_and_each_step_is_kept(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    opened(store, expected_by="2026-01-01", alternate_owner="carol")
    clock = datetime.now(UTC)

    class Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            return clock

    monkeypatch.setattr("agent_mem_bridge.managed_records.datetime", Clock)
    seen = []
    for _day in range(5):
        report = digest(store.db_path, NS, apply=True, now=clock)
        assert digest(store.db_path, NS, apply=True, now=clock)["escalated"] == []
        seen.append((report["escalated"] or [{"step": None}])[0]["step"])
        clock += timedelta(days=1)
    assert seen == ["reminder", "alternate", "person", None, None]
    item = current(store)
    assert (item["owner"], item["alternate_owner"], item["escalation"]) == ("carol", None, "person")
    with pytest.raises(ValueError, match="cannot close it"):
        closed(store, returned(store, item["id"], actor="carol"), actor="bob")

    assert main(["memory", "trail", "oi-001", "--namespace", NS]) == 0
    trail = capsys.readouterr().out
    assert trail.count("escalated:") == 3
    assert "past its date" in trail


def test_escalation_without_an_alternate_goes_to_a_person(store: MemoryStore) -> None:
    item = changed(store, opened(store, expected_by="2026-01-01"), "amb-items", escalation="reminder")
    with pytest.raises(ValueError, match="one escalation step a day"):
        changed(store, item, "amb-items", escalation="person")
    (stale,) = digest(store.db_path, NS, now=in_days(1.01))["stale"]
    assert stale["next_step"] == "person"
    # A new date starts again, and the digest says how often that happened.
    changed(store, item, "bob", expected_by="2026-01-02")
    (stale,) = digest(store.db_path, NS)["stale"]
    assert (stale["escalation"], stale["postponed"], stale["next_step"]) == (None, 1, "reminder")


def test_the_session_start_says_it_only_when_something_is_stale(store: MemoryStore, tmp_path: Path) -> None:
    from agent_mem_bridge.triggers import _session_start_text

    assert startup_notice(NS, db_path=store.db_path) is None
    item = opened(store, expected_by="2026-01-01")
    said = _session_start_text(NS, store.db_path.parent, str(tmp_path))
    assert "[amb-items] 1 open items" in said and "OI-001 Fix the login test (bob)" in said
    changed(store, item, "amb-items", escalation="person")
    assert "Ask the user" in str(startup_notice(NS, db_path=store.db_path))


def test_the_night_run_reports_and_escalates_only_when_told_to(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened(store, expected_by="2026-01-01")
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_UPKEEP_HOUR", "0")
    report = run_nightly(store.db_path)
    assert report is not None and report["open_items"]["mode"] == "dry-run"
    (page,) = (store.db_path.parent / "upkeep").glob("20*.md")
    assert "OI-001 Fix the login test" in page.read_text(encoding="utf-8")
    assert current(store)["escalation"] is None
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_UPKEEP_NIGHTLY", "apply")
    run_nightly(store.db_path, now=in_days(1))
    assert current(store)["escalation"] == "reminder"


def test_finished_work_leaves_recall_and_the_index(store: MemoryStore) -> None:
    item = returned(store, opened(store))
    assert "OI" not in compile_memory_index(store, namespace="project:other")
    assert "## Open Items" in compile_memory_index(store, namespace=NS)
    closed(store, item)
    assert store.recall(NS, "login test")["items"] == []
    assert store.recall(NS, "login test", eligibility="historical")["count"] > 0
    assert "login test" not in compile_memory_index(store, namespace=NS)


def test_consolidation_leaves_open_items_alone(store: MemoryStore) -> None:
    opened(store, "Update the docs", brief="for the shop")
    opened(store, "Update the docs", brief="for the api")
    report = consolidate(store.db_path, namespace=NS, layer=2, apply=True)
    assert (report["archived"], report["may_disagree"], report["funnel"][0]["count"]) == ([], [], 0)


def test_the_command_line_hashes_files_and_sees_that_one_changed(
    store: MemoryStore, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def items(*args: str) -> int:
        return main(["items", *args, "--namespace", NS])

    result = tmp_path / "result.txt"
    result.write_text("50 passed", encoding="utf-8")
    assert items("add", "Fix the login test", "--by", "lead", "--owner", "bob", "--expected-by", "2026-01-01") == 0
    assert items("update", "OI-001", "--state", "returned", "--evidence", "missing.txt", "--by", "bob") == 2
    assert items("update", "OI-001", "--state", "returned", "--evidence", "result.txt", "--by", "bob") == 0
    result.write_text("49 passed", encoding="utf-8")
    assert items("update", "OI-001", "--state", "done", "--check", "ok", "--by", "lead") == 2
    assert "result.txt" in capsys.readouterr().err
    result.write_text("50 passed", encoding="utf-8")
    assert items("update", "OI-9", "--state", "done", "--by", "lead") == 2
    assert items("update", "OI-001", "--by", "lead") == 2
    assert items("update", "oi-1", "--state", "done", "--check", "ok", "--by", "lead", "--reason", "seen") == 0
    capsys.readouterr()
    assert items("list") == 0
    assert capsys.readouterr().out.strip() == ""
    assert items("list", "--done", "--format", "json") == 0
    assert json.loads(capsys.readouterr().out)[0]["state"] == "done"
    assert items("digest", "--format", "json") == 0
    assert json.loads(capsys.readouterr().out)["schema"] == open_items.DIGEST_SCHEMA


def test_what_an_older_version_wrote_is_still_tracked(store: MemoryStore) -> None:
    """A 0.44.1 client can store the type and any state, without a number, a date or a check."""

    old = str(store.store(NS, "placeholder", actor="bob")["id"])
    with store._connect() as conn:
        content = lines(claim="Old", expected_by="Friday", postponed="twice", state="done")
        conn.execute("UPDATE memories SET content = ? WHERE id = ?", (content, old))
        conn.execute("UPDATE memory_metadata SET record_type = 'open-item' WHERE memory_id = ?", (old,))
        conn.commit()
    assert current(store)["state"] == "returned"
    (stale,) = digest(store.db_path, NS, now=in_days(9.5))["stale"]
    assert (stale["claim"], stale["number"], stale["owner"]) == ("Old", None, None)
    with pytest.raises(ValueError, match="cannot close it"):
        changed(store, old, "bob", state="done", evidence=URL, check="fine")
    changed(store, old, "lead", state="done", evidence=URL, check="fine")
    assert (current(store)["number"], current(store)["state"]) == ("OI-001", "done")
