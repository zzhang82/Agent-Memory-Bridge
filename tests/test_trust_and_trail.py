"""The trust score explains itself, and the trail shows how a record got here."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_mem_bridge.cli import main
from agent_mem_bridge.consolidate import consolidate, undo
from agent_mem_bridge.memory_trail import build_changes, build_trail, render_changes, render_trail
from agent_mem_bridge.repository import MemoryRow, fetch_row_by_id
from agent_mem_bridge.state_io import open_database_read_only
from agent_mem_bridge.storage import MemoryStore
from agent_mem_bridge.trust import Trust, load_trust_evidence, score_memory

NS = "project:shop"


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MemoryStore:
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_HOME", str(tmp_path))
    return MemoryStore(tmp_path / "bridge.db")


def trust(store: MemoryStore, memory_id: str) -> Trust:
    with store._connect() as conn:
        memory = MemoryRow.from_sqlite(fetch_row_by_id(conn, memory_id))
        return score_memory(memory, load_trust_evidence(conn, [memory]))


def vote(store: MemoryStore, query: str, outcome: str) -> None:
    result = store.recall(NS, query, kind="memory")
    store.feedback(
        namespace=NS,
        recall_receipt=result["recall_receipt"]["token"],
        memory_id=result["items"][0]["id"],
        result_rank=1,
        outcome=outcome,
        reason="checked" if outcome in ("outdated", "misleading") else None,
    )


def test_a_plain_note_is_usable_and_a_stated_decision_is_trusted(store: MemoryStore) -> None:
    note = trust(store, store.store(NS, "The staging box is slow.")["id"])
    assert (note.score, note.level, note.reasons) == (50, "usable", ())
    stated = trust(
        store,
        store.store(NS, "record_type: decision\nclaim: Use pnpm.\nreason: CI broke.\nsource: user-direction")["id"],
    )
    assert (stated.score, stated.level) == (75, "trusted")
    assert dict(stated.reasons) == {"stated by the user or reviewed": 20, "gives a reason": 5}


def test_every_point_has_a_reason(store: MemoryStore) -> None:
    stored = store.store(NS, "claim: Use pnpm.\nconfidence: tentative")["id"]
    result = trust(store, stored)
    assert result.score == 50 + sum(points for _, points in result.reasons) == 35
    assert result.level == "needs a look"


def test_feedback_moves_the_score_up_and_down(store: MemoryStore) -> None:
    memory_id = store.store(NS, "claim: The checkout cache expires hourly.")["id"]
    vote(store, "checkout cache", "helpful")
    vote(store, "checkout cache", "helpful")
    assert trust(store, memory_id).score == 55, "one recall counts once"
    vote(store, "checkout", "outdated")
    vote(store, "cache expires", "outdated")
    vote(store, "hourly", "misleading")
    assert trust(store, memory_id).score == 15, "bad reports count, up to a ceiling"


def test_a_changed_dependency_lowers_the_score(store: MemoryStore) -> None:
    base = store.store(NS, "claim: The API is v1.")["id"]
    memory_id = store.store(NS, f"claim: Clients send the v1 header.\ndepends_on: {base}")["id"]
    assert trust(store, memory_id).score == 50
    store.revise(base, replacement_content="claim: The API is v2.")
    assert trust(store, memory_id).score == 25


def test_archived_copies_still_count_as_other_sessions(store: MemoryStore) -> None:
    kept = store.store(NS, "claim: Use pnpm.", source_client="codex", session_id="a")["id"]
    store.store(NS, "claim: Use pnpm", source_client="cursor", session_id="b")
    consolidate(store.db_path, namespace=NS, apply=True)
    assert dict(trust(store, kept).reasons)["stored by another session"] == 5


def history(store: MemoryStore) -> list[str]:
    first = store.store(
        NS,
        "record_type: decision\nclaim: Use npm.\nreason: It ships with Node.",
        actor="frank",
        source_client="codex",
    )["id"]
    second = store.revise(
        first,
        replacement_content="record_type: decision\nclaim: Use pnpm.\nreason: Lockfile drift broke CI.",
        actor="frank",
        reason="CI broke twice",
    )["successor_id"]
    copy = store.store(NS, "record_type: decision\nclaim: Use pnpm\nreason: Lockfile drift broke CI")["id"]
    return [first, second, copy]


def test_trail_shows_every_version_from_any_of_them(store: MemoryStore) -> None:
    ids = history(store)
    run_id = consolidate(store.db_path, namespace=NS, apply=True)["run_id"]
    with store._connect() as conn:
        trails = [build_trail(conn, one) for one in ids]
    assert {trail["current_id"] for trail in trails} == {ids[1]}
    trail = trails[0]
    assert [step["id"] for step in trail["steps"]] == ids
    assert trail["steps"][1]["changed_because"] == "CI broke twice"
    assert trail["steps"][2]["archived_into"] == ids[1]
    page = render_trail(trail)
    assert page.startswith("# Use pnpm.\n")
    for text in (
        "## Why",
        "Lockfile drift broke CI.",
        "It ships with Node.",
        "Changed because: CI broke twice",
        run_id,
    ):
        assert text in page

    undo(store.db_path, run_id)
    with store._connect() as conn:
        alone = build_trail(conn, ids[2])
    assert "archive_undone_at" in alone["steps"][0]


def test_trail_marks_a_forgotten_version_without_its_text(store: MemoryStore) -> None:
    ids = history(store)
    store.forget(ids[0])
    with store._connect() as conn:
        trail = build_trail(conn, ids[1])
        assert build_trail(conn, "missing")["found"] is False
    assert trail["steps"][0]["forgotten"] is True
    page = render_trail(trail)
    assert "a version that was forgotten" in page and "Use npm" not in page


def test_changes_list_a_project_in_order(store: MemoryStore) -> None:
    ids = history(store)
    consolidate(store.db_path, namespace=NS, apply=True)
    gone = store.store(NS, "claim: A mistake.")["id"]
    store.forget(gone)
    with store._connect() as conn:
        report = build_changes(conn, NS, limit=30)
        assert len(build_changes(conn, NS, limit=2)["changes"]) == 2
    assert [(change["event"], change["id"]) for change in report["changes"]] == [
        ("stored", ids[0]),
        ("replaced", ids[1]),
        ("stored", ids[2]),
        ("archived", ids[2]),
        ("forgotten", gone),
    ]
    assert report["current_records"] == 1
    page = render_changes(report)
    assert "Use npm. -> Use pnpm. Because: CI broke twice" in page and "A mistake" not in page


def test_trail_command_reads_without_writing(store: MemoryStore, capsys: pytest.CaptureFixture[str]) -> None:
    ids = history(store)

    def dump() -> list[str]:
        with open_database_read_only(store.db_path) as conn:
            return list(conn.iterdump())

    before = dump()
    assert main(["memory", "trail", ids[0]]) == 0
    assert "How it got here" in capsys.readouterr().out
    assert main(["memory", "trail", "--namespace", NS, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["namespace"] == NS
    assert main(["memory", "trail", "nope"]) == 1
    assert dump() == before
