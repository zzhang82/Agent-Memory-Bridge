"""``supersedes`` and ``contradicts`` take effect only between records of one namespace."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from agent_mem_bridge.cli import _print_maintenance_report
from agent_mem_bridge.database_maintenance import _relation_warnings, backup_database, inspect_database
from agent_mem_bridge.memory_cli import _successor_ids, get_memory, list_memories
from agent_mem_bridge.memory_trail import build_trail
from agent_mem_bridge.postmortems import export_folder, import_folder, list_postmortems
from agent_mem_bridge.recall_eligibility import _current_relation_targets
from agent_mem_bridge.replaced_rules import replaced_decisions
from agent_mem_bridge.repository import preview_forget
from agent_mem_bridge.storage import MemoryStore
from agent_mem_bridge.task_memory import assemble_task_memory
from agent_mem_bridge.upkeep import _referenced_ids, survey_store

HERE, THERE = "project:here", "project:there"
RELATIONS = ["supersedes", "contradicts"]
LATER = "20260101000000000000-0123abcd"


@pytest.fixture
def store(tmp_path: Path) -> MemoryStore:
    return MemoryStore(tmp_path / "bridge.db", log_dir=tmp_path / "logs")


def decide(store: MemoryStore, namespace: str, claim: str, *lines: str) -> str:
    content = "\n".join(["record_type: decision", f"claim: {claim}", *lines])
    return str(store.store(namespace=namespace, content=content)["id"])


def ids(payload: dict[str, Any]) -> set[str]:
    return {str(item["id"]) for item in payload["items"]}


@pytest.mark.parametrize("relation", RELATIONS)
def test_a_link_between_namespaces_has_no_effect_on_any_read(store: MemoryStore, relation: str) -> None:
    kept = decide(store, HERE, "Releases need two reviews.")
    old = decide(store, HERE, "Releases need one review.")
    new = decide(store, HERE, "Releases need a review and a test.", f"supersedes: {old}")
    source = decide(store, THERE, "Releases need nothing here.", f"{relation}: {kept} | {old}")

    current = {kept, new}
    assert ids(store.recall(HERE, "releases need")) == current
    assert ids(store.browse(HERE)) == current
    assert kept in {item["id"] for item in json.loads(store.export(HERE, format="json")["content"])["items"]}
    assert ids(list_memories(store, namespace=HERE)) == current
    assert get_memory(store, kept)["item"]["superseded_by"] == []
    assert get_memory(store, old)["item"]["superseded_by"] == [new]
    with store._connect() as conn:
        trail = build_trail(conn, kept)
        assert (trail["current_id"], len(trail["steps"]), trail["linked"]) == (kept, 1, [])
        assert {one.claim for one in replaced_decisions(conn, HERE).values()} == {"Releases need one review."}
        assert preview_forget(conn, source)["retained_dependent_ids"] == []
    for project, shared in ((HERE, THERE), (THERE, HERE)):
        report = assemble_task_memory(store, query="releases need", project_namespace=project, global_namespace=shared)
        assert kept not in {item["id"] for item in report["suppressed_items"]}
        assert source not in {item["id"] for item in report["suppressed_items"]}

    store.forget(source)
    assert get_memory(store, kept)["item"]["lineage_status"] == "intact"


@pytest.mark.parametrize("relation", RELATIONS)
def test_a_trail_ignores_the_link_also_when_its_target_was_forgotten(store: MemoryStore, relation: str) -> None:
    kept = decide(store, HERE, "Releases need two reviews.")
    source = decide(store, THERE, "Releases need nothing here.", f"{relation}: {kept}")
    store.forget(kept)
    with store._connect() as conn:
        for one in (kept, source):
            trail = build_trail(conn, one)
            assert (trail["current_id"], len(trail["steps"]), trail["linked"]) == (one, 1, [])


def test_a_trail_does_not_cross_namespaces_through_an_id_that_exists_nowhere(store: MemoryStore) -> None:
    here = decide(store, HERE, "Releases need two reviews.", f"supersedes: {LATER}")
    there = decide(store, THERE, "Other.", f"supersedes: {LATER}")
    decide(store, THERE, "Another.", f"contradicts: {LATER}")
    with store._connect() as conn:
        for asked, current in ((here, here), (there, there), (LATER, here)):
            trail = build_trail(conn, asked)
            assert [step["id"] for step in trail["steps"]] == [current]
            assert trail["current_id"] == current
        assert build_trail(conn, here)["linked"] == []


def test_db_health_names_the_links_and_stays_healthy(
    store: MemoryStore, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    kept = decide(store, HERE, "Releases need two reviews.", f"supersedes: {decide(store, HERE, 'Old.')}")
    assert inspect_database(store.db_path)["warnings"]["cross_namespace_relation_count"] == 0
    link = f"{decide(store, THERE, 'Other.', f'supersedes: {kept}', f'contradicts: {kept}')}->{kept}"

    health = inspect_database(store.db_path)
    assert health["ok"] is True
    assert health["warnings"] == {"cross_namespace_relation_count": 1, "cross_namespace_relations": [link]}
    _print_maintenance_report(health, as_json=False)
    assert link in capsys.readouterr().out
    assert backup_database(store.db_path, tmp_path / "copy.db")["ok"] is True

    for number in range(25):
        decide(store, THERE, f"More {number}.", f"contradicts: {kept}")
    warnings = inspect_database(store.db_path)["warnings"]
    assert warnings["cross_namespace_relation_count"] == 26
    assert len(warnings["cross_namespace_relations"]) == 20


def test_consolidation_keeps_the_same_copy_with_and_without_the_link(store: MemoryStore) -> None:
    first = decide(store, HERE, "Releases need two reviews.")
    second = decide(store, HERE, "Releases  need two reviews.")
    decide(store, THERE, "Other.", f"contradicts: {second}")
    with store._connect() as conn:
        folds = survey_store(conn, namespace=HERE).folds
    assert [(fold.copy.id, fold.keeper.id) for fold in folds] == [(second, first)]


@pytest.mark.parametrize("relation", RELATIONS)
def test_the_link_has_no_effect_in_any_order_of_events(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch, relation: str
) -> None:
    line = f"{relation}: {LATER}"
    source = decide(store, THERE, "Other.", line)  # Nobody has the id yet.
    assert ids(store.recall(THERE, "other")) == {source}

    with monkeypatch.context() as patch:
        patch.setattr(store, "_new_id", lambda: LATER)
        assert decide(store, HERE, "Releases need two reviews.") == LATER
    assert ids(store.recall(HERE, "releases")) == ids(store.browse(HERE)) == {LATER}

    text = f"record_type: decision\nclaim: Other, later.\n{line}"
    successor = str(store.revise(source, replacement_content=text)["successor_id"])
    assert ids(store.recall(HERE, "releases")) == ids(list_memories(store, namespace=HERE)) == {LATER}
    assert get_memory(store, LATER)["item"]["superseded_by"] == []
    assert ids(store.recall(THERE, "other")) == {successor}

    newer = str(
        store.revise(LATER, replacement_content="record_type: decision\nclaim: Releases need three.")["successor_id"]
    )
    store.forget(LATER)
    assert ids(store.recall(HERE, "releases")) == {newer}
    with store._connect() as conn:
        assert build_trail(conn, LATER)["current_id"] == newer
        assert build_trail(conn, successor)["current_id"] == successor
    store.forget(successor)
    assert ids(store.recall(HERE, "releases")) == {newer}


def test_a_link_to_a_numbered_record_elsewhere_is_only_text(store: MemoryStore) -> None:
    item = str(store.store(HERE, "record_type: open-item\nclaim: Fix the login test.\nowner: sam")["id"])
    line = f"supersedes: {item}"
    source = decide(store, THERE, "Other.", line)
    store.revise(source, replacement_content=f"record_type: decision\nclaim: Other, later.\n{line}")
    assert ids(store.recall(HERE, "login")) == {item}
    with pytest.raises(ValueError, match="change it with `revise`"):
        decide(store, HERE, "Mine.", line)


def test_a_postmortem_that_quotes_a_link_is_imported_as_it_is(store: MemoryStore, tmp_path: Path) -> None:
    kept = decide(store, THERE, "Releases need two reviews.")
    folder = tmp_path / "postmortems"
    folder.mkdir()
    for name, quoted in (("a", LATER), ("b", kept)):
        text = f"# Log format {name}\n\nDate: 2026-12-01\n\nAn example:\n\n```text\ncontradicts: {quoted}\n```\n"
        (folder / f"{name}.md").write_text(text, encoding="utf-8")
    assert import_folder(store, folder, HERE, "sam")["added"] == ["a.md", "b.md"]
    with store._connect() as conn:
        bodies = {str(item["body"]).strip() for item in list_postmortems(conn, HERE)}
    assert bodies == {path.read_text(encoding="utf-8").strip() for path in folder.glob("*.md")}
    assert ids(store.recall(THERE, "releases")) == {kept}


def test_postmortems_that_name_a_record_move_to_a_second_store(store: MemoryStore, tmp_path: Path) -> None:
    second = MemoryStore(tmp_path / "second.db", log_dir=tmp_path / "logs")
    note = decide(store, HERE, "Keep the observed baseline.")
    copy = decide(second, HERE, "Keep the observed baseline.")
    folder, moved = tmp_path / "postmortems", tmp_path / "moved"
    folder.mkdir()
    (folder / "a.md").write_text("# Earlier incident\n\nDate: 2026-12-01\n", encoding="utf-8")
    text = f"# It contradicted the baseline\n\nDate: 2026-12-02\ncontradicts: {note}\n"
    (folder / "b.md").write_text(text, encoding="utf-8")
    import_folder(store, folder, HERE, "sam")
    with store._connect() as conn:
        export_folder(conn, moved, HERE)

    assert import_folder(second, moved, HERE, "sam")["added"] == ["a.md", "b.md"]
    assert import_folder(second, moved, HERE, "sam")["unchanged"] == ["a.md", "b.md"]
    assert copy in ids(second.recall(HERE, "baseline"))


def test_every_query_on_links_starts_from_the_links(store: MemoryStore) -> None:
    """Look at the plan, not at the time: pairing all records of a namespace is fast here and slow in a large store.

    SQLite changes the order with the number of ids, so the test asks for few and for many. No ANALYZE was run.
    """

    kept = decide(store, HERE, "Releases need two reviews.")
    many = [kept, *(f"{number:020d}-0123abcd" for number in range(899))]
    seen: list[str] = []
    with store._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE name LIKE 'sqlite_stat%'").fetchone()[0] == 0
        conn.set_trace_callback(seen.append)
        for size in (1, 5, 15, 100, 900):
            _current_relation_targets(store, many[:size], connection=conn)
            _successor_ids(conn, many[:size])
        build_trail(conn, kept)
        build_trail(conn, LATER)
        replaced_decisions(conn, HERE)
        preview_forget(conn, kept)
        _referenced_ids(conn, {})
        _relation_warnings(conn, tables={"memories", "memory_edges"})
        conn.set_trace_callback(None)
        plans = [_plan(conn, sql) for sql in dict.fromkeys(seen) if "memory_edges e" in sql]
    with pytest.MonkeyPatch.context() as patch:
        listed: list[str] = []
        connect = store._connect

        def traced() -> Any:
            conn = connect()
            conn.set_trace_callback(listed.append)
            return conn

        patch.setattr(store, "_connect", traced)
        list_memories(store, namespace=HERE)
    with store._connect() as conn:
        plans += [_plan(conn, sql) for sql in dict.fromkeys(listed) if "memory_edges e" in sql]

    assert len(plans) >= 16
    for plan in plans:
        # ``memories`` without an alias is the outer query of a list, which reads one namespace on purpose.
        joined = [step for step in plan if re.match(r"(SCAN|SEARCH) (source|target|s|t|m)\b", step)]
        assert joined and all("(id=?)" in step for step in joined), plan


def _plan(conn: sqlite3.Connection, sql: str) -> list[str]:
    return [str(row["detail"]) for row in conn.execute(f"EXPLAIN QUERY PLAN {sql}")]
