from __future__ import annotations

import sqlite3
from pathlib import Path

from agent_mem_bridge.storage import MemoryStore


def _fts_sql(db_path: Path) -> str:
    with sqlite3.connect(db_path) as conn:
        return str(conn.execute("SELECT sql FROM sqlite_master WHERE name = 'memories_fts'").fetchone()[0])


def test_recall_matches_other_forms_of_a_word(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "bridge.db", log_dir=tmp_path / "logs")
    stored = store.store("project:demo", "We moved the API gateway to Fly.io last spring.", title="Gateway hosting")

    result = store.recall("project:demo", query="where did we move the gateway", limit=3)

    assert [item["id"] for item in result["items"]] == [stored["id"]]
    assert "porter" in _fts_sql(tmp_path / "bridge.db")


def test_an_older_index_without_stemming_is_rebuilt_on_open(tmp_path: Path) -> None:
    db_path = tmp_path / "bridge.db"
    stored = MemoryStore(db_path, log_dir=tmp_path / "logs").store(
        "project:demo", "Releases are cut from tagged commits.", title="Release process"
    )
    with sqlite3.connect(db_path) as conn:
        conn.execute("DROP TABLE memories_fts")
        conn.execute("CREATE VIRTUAL TABLE memories_fts USING fts5(memory_id UNINDEXED, title, content)")
        conn.execute(
            "INSERT INTO memories_fts(memory_id, title, content) SELECT id, COALESCE(title, ''), content FROM memories"
        )
    assert "porter" not in _fts_sql(db_path)

    reopened = MemoryStore(db_path, log_dir=tmp_path / "logs")
    result = reopened.recall("project:demo", query="how do we release a tag", limit=3)

    assert "porter" in _fts_sql(db_path)
    assert [item["id"] for item in result["items"]] == [stored["id"]]
