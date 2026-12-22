import sqlite3
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agent_mem_bridge import query as query_module
from agent_mem_bridge import storage as storage_module
from agent_mem_bridge.lineage import parse_lineage
from agent_mem_bridge.poll_cursor import decode_poll_cursor
from agent_mem_bridge.provenance import PROVENANCE_LENGTH_LIMITS, normalize_provenance_mapping
from agent_mem_bridge.schema import rotate_database_epoch
from agent_mem_bridge.signals import fair_claim_offset
from agent_mem_bridge.storage import MemoryStore


def test_store_and_recall_round_trip(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")

    first = store.store(
        namespace="agent-memory-bridge",
        content="Use SQLite WAL mode for concurrent readers.",
        kind="memory",
        tags=["project:agent-memory-bridge", "topic:storage"],
        session_id="session-1",
        actor="operator",
        title="Storage decision",
        correlation_id="task-123",
        source_app="codex",
        source_client="codex",
        source_model="gpt-5.4",
        client_session_id="client-session-1",
        client_workspace="project:agent-memory-bridge",
        client_transport="stdio",
    )

    duplicate = store.store(
        namespace="agent-memory-bridge",
        content="Use SQLite WAL mode for concurrent readers.",
        kind="memory",
        tags=["project:agent-memory-bridge", "topic:storage"],
        session_id="session-1",
        actor="operator",
        source_app="codex",
    )

    recall = store.recall(
        namespace="agent-memory-bridge",
        query="SQLite WAL",
        limit=5,
        actor="operator",
    )

    assert first["stored"] is True
    assert duplicate["stored"] is False
    assert duplicate["duplicate_of"] == first["id"]
    assert recall["count"] == 1
    assert recall["items"][0]["kind"] == "memory"
    assert recall["items"][0]["correlation_id"] == "task-123"
    assert recall["items"][0]["source_client"] == "codex"
    assert recall["items"][0]["source_model"] == "gpt-5.4"
    assert recall["items"][0]["client_session_id"] == "client-session-1"
    assert recall["items"][0]["client_workspace"] == "project:agent-memory-bridge"
    assert recall["items"][0]["client_transport"] == "stdio"


def test_store_retries_a_transient_sqlite_lock_before_acknowledging(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    actual_store_entry = storage_module.store_entry
    attempts = 0

    def locked_once(*args, **kwargs):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise sqlite3.OperationalError("database is locked")
        return actual_store_entry(*args, **kwargs)

    monkeypatch.setattr(storage_module, "store_entry", locked_once)

    result = store.store(
        namespace="project:store-retry",
        content="A transient lock must not produce a false negative store acknowledgement.",
    )

    assert attempts == 2
    assert result["stored"] is True
    assert result["duplicate"] is False
    assert store.stats("project:store-retry")["total_count"] == 1


@pytest.mark.parametrize(("field", "limit"), sorted(PROVENANCE_LENGTH_LIMITS.items()))
def test_store_rejects_oversized_declared_provenance(tmp_path: Path, field: str, limit: int) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    kwargs = {field: "x" * (limit + 1)}

    with pytest.raises(ValueError, match=rf"{field} must be at most {limit} characters"):
        store.store(namespace="bridge", content=f"Oversized provenance field {field}.", **kwargs)

    assert store.stats("bridge")["total_count"] == 0


def test_provenance_limits_accept_exact_boundary_and_cover_audited_mutations(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    created = store.store(
        namespace="bridge",
        content="Exact provenance limits remain accepted.",
        actor="a" * PROVENANCE_LENGTH_LIMITS["actor"],
        source_client="c" * PROVENANCE_LENGTH_LIMITS["source_client"],
        client_workspace="w" * PROVENANCE_LENGTH_LIMITS["client_workspace"],
    )

    with pytest.raises(ValueError, match="source_model must be at most 128 characters"):
        store.annotate(
            str(created["id"]),
            provenance={"source_model": "m" * 129},
        )
    with pytest.raises(ValueError, match="actor must be at most 128 characters"):
        store.revise(
            str(created["id"]),
            replacement_content="Revised provenance limit proof.",
            actor="a" * 129,
        )
    with pytest.raises(ValueError, match="source_app must be at most 128 characters"):
        store.feedback(
            namespace="bridge",
            recall_receipt="invalid-but-not-reached",
            memory_id=str(created["id"]),
            result_rank=1,
            outcome="helpful",
            source_app="s" * 129,
        )

    with store._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM memory_annotations").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM memory_revisions").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM retrieval_feedback").fetchone()[0] == 0


def test_provenance_mapping_rejects_unknown_fields_without_dropping_known_fields() -> None:
    assert normalize_provenance_mapping({"source_app": "pytest", "actor": None}) == {"source_app": "pytest"}
    assert normalize_provenance_mapping({"source_app": None}) is None
    with pytest.raises(ValueError, match="unsupported provenance fields"):
        normalize_provenance_mapping({"source_app": "pytest", "identity_claim": "unrecognized"})


def test_store_and_recall_relation_metadata_and_validity_window(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    valid_from = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    valid_until = (datetime.now(UTC) + timedelta(days=7)).isoformat()

    created = store.store(
        namespace="agent-memory-bridge",
        content=(
            "record_type: belief\n"
            "claim: Prefer bundle-first startup.\n"
            "supports: mem-1 | mem-2\n"
            "contradicts: mem-legacy\n"
            "depends_on: policy-core\n"
            f"valid_from: {valid_from}\n"
            f"valid_until: {valid_until}\n"
        ),
        kind="memory",
        tags=["domain:retrieval"],
        title="Startup relation metadata",
    )

    recall = store.recall(
        namespace="agent-memory-bridge",
        tags_any=["relation:supports"],
        limit=5,
    )

    assert created["stored"] is True
    assert recall["count"] == 1
    item = recall["items"][0]
    assert item["id"] == created["id"]
    assert item["relations"]["supports"] == ["mem-1", "mem-2"]
    assert item["relations"]["contradicts"] == ["mem-legacy"]
    assert item["relations"]["depends_on"] == ["policy-core"]
    assert item["relations"]["supersedes"] == []
    assert item["valid_from"] == valid_from
    assert item["valid_until"] == valid_until
    assert item["validity_status"] == "current"
    assert "relation:supports" in item["tags"]
    assert "relation:contradicts" in item["tags"]
    assert "relation:depends_on" in item["tags"]
    assert "validity:bounded" in item["tags"]


def test_recall_flags_superseded_dependency_for_recheck(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    original = store.store(
        namespace="project:recheck",
        content="record_type: decision\nclaim: Use fixture-old-port-1111.\n",
        kind="memory",
        title="Old port decision",
    )
    store.revise(
        original["id"],
        replacement_content="record_type: decision\nclaim: Use fixture-current-port-2222.\n",
        reason="The fixture port changed.",
    )
    dependent = store.store(
        namespace="project:recheck",
        content=f"record_type: decision\ndepends_on: {original['id']}\nclaim: Keep the old port.\n",
        kind="memory",
        title="Dependent port decision",
    )

    recalled = store.recall(namespace="project:recheck", limit=10)
    item = next(candidate for candidate in recalled["items"] if candidate["id"] == dependent["id"])

    assert item["recheck_status"] == "needs_recheck"
    assert item["recheck_reasons"] == [f"depends_on:superseded:{original['id']}"]


def test_recall_flags_changed_repository_dependency(tmp_path: Path, monkeypatch) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    note = repository / "NOTES.md"
    note.write_text("fixture-old-port-1111\n", encoding="utf-8")
    _git(repository, "init")
    _git(repository, "config", "user.email", "recheck@example.test")
    _git(repository, "config", "user.name", "Recheck Test")
    _git(repository, "add", "NOTES.md")
    _git(repository, "commit", "-m", "old port")
    old_commit = _git(repository, "rev-parse", "HEAD").strip()
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    created = store.store(
        namespace="project:recheck",
        content=(f"record_type: decision\ndepends_on_repo: NOTES.md@{old_commit}\nclaim: Use fixture-old-port-1111.\n"),
        kind="memory",
        title="Repository port decision",
    )
    monkeypatch.chdir(repository)

    unchanged = store.recall(namespace="project:recheck", query="fixture-old-port", limit=5)
    assert unchanged["items"][0]["recheck_status"] == "current"

    note.write_text("fixture-current-port-2222\n", encoding="utf-8")
    _git(repository, "add", "NOTES.md")
    _git(repository, "commit", "-m", "new port")
    changed = store.recall(namespace="project:recheck", query="fixture-old-port", limit=5)
    assert changed["items"][0]["id"] == created["id"]
    assert changed["items"][0]["recheck_status"] == "needs_recheck"
    assert changed["items"][0]["recheck_reasons"] == ["depends_on_repo:changed:NOTES.md"]
    divs = changed["items"][0].get("repo_divergence") or []
    assert len(divs) == 1
    assert divs[0]["path"] == "NOTES.md"
    assert divs[0]["recorded_commit"] == old_commit
    assert divs[0]["stored_claim"] == "Use fixture-old-port-1111."
    assert "fixture-current-port-2222" in divs[0]["live_content_preview"]
    assert "revise" in divs[0]["offer_revise"]


def test_recheck_surfaces_stored_claim_and_live_repo_divergence_in_show(tmp_path: Path, monkeypatch) -> None:
    from agent_mem_bridge.memory_cli import get_memory, render_memory_show

    repository = tmp_path / "repository"
    repository.mkdir()
    config_file = repository / "CONFIG.txt"
    config_file.write_text("port: 8080\n", encoding="utf-8")
    _git(repository, "init")
    _git(repository, "config", "user.email", "recheck@example.test")
    _git(repository, "config", "user.name", "Recheck Test")
    _git(repository, "add", "CONFIG.txt")
    _git(repository, "commit", "-m", "initial config")
    init_commit = _git(repository, "rev-parse", "HEAD").strip()

    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    created = store.store(
        namespace="project:drift-test",
        kind="memory",
        title="Server port config",
        content=f"record_type: decision\ndepends_on_repo: CONFIG.txt@{init_commit}\nclaim: Service binds to port 8080.",
    )
    monkeypatch.chdir(repository)

    # Initial: no drift
    initial = store.recall(namespace="project:drift-test", query="port", limit=1)
    assert initial["items"][0]["recheck_status"] == "current"
    assert initial["items"][0].get("repo_divergence") == []

    # Modify file in repository and commit
    config_file.write_text("port: 9090\n", encoding="utf-8")
    _git(repository, "add", "CONFIG.txt")
    _git(repository, "commit", "-m", "update port")
    new_commit = _git(repository, "rev-parse", "HEAD").strip()

    # Drifted: recheck surfaces stored claim vs live repo
    drifted = store.recall(namespace="project:drift-test", query="port", limit=1)
    item = drifted["items"][0]
    assert item["recheck_status"] == "needs_recheck"
    assert item["recheck_reasons"] == ["depends_on_repo:changed:CONFIG.txt"]
    assert len(item["repo_divergence"]) == 1
    divergence = item["repo_divergence"][0]
    assert divergence["path"] == "CONFIG.txt"
    assert divergence["recorded_commit"] == init_commit
    assert divergence["current_commit"] == new_commit
    assert divergence["stored_claim"] == "Service binds to port 8080."
    assert "port: 9090" in divergence["live_content_preview"]
    assert "revise" in divergence["offer_revise"]

    # Verify render_memory_show formats Live Repo Drift section
    lookup = get_memory(store, created["id"])
    rendered = render_memory_show(lookup)
    assert "Live Repo Drift:" in rendered
    assert "Path:            CONFIG.txt" in rendered
    assert f"Recorded Commit: {init_commit}" in rendered
    assert f"Current Commit:  {new_commit}" in rendered
    assert "Stored Claim:    Service binds to port 8080." in rendered
    assert "Live State:      port: 9090" in rendered
    assert "Offer Revise:" in rendered


def test_annotate_records_dependency_confirmation_without_rewriting_content(tmp_path: Path, monkeypatch) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    note = repository / "NOTES.md"
    note.write_text("fixture-old-port-1111\n", encoding="utf-8")
    _git(repository, "init")
    _git(repository, "config", "user.email", "recheck@example.test")
    _git(repository, "config", "user.name", "Recheck Test")
    _git(repository, "add", "NOTES.md")
    _git(repository, "commit", "-m", "old port")
    old_commit = _git(repository, "rev-parse", "HEAD").strip()
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    content = f"record_type: decision\ndepends_on_repo: NOTES.md@{old_commit}\nclaim: Use fixture-old-port-1111."
    created = store.store(
        namespace="project:recheck",
        content=content,
        kind="memory",
        title="Repository port decision",
    )
    monkeypatch.chdir(repository)
    note.write_text("fixture-current-port-2222\n", encoding="utf-8")
    _git(repository, "add", "NOTES.md")
    _git(repository, "commit", "-m", "new port")
    confirmation_commit = _git(repository, "rev-parse", "HEAD").strip()

    annotated = store.annotate(
        created["id"],
        tags=[f"confirmed_against:{confirmation_commit}"],
        actor="reviewer",
    )
    confirmed = store.recall(namespace="project:recheck", query="fixture-old-port", limit=5)

    assert annotated["changed"] is True
    assert annotated["item"]["content"] == content
    assert confirmed["items"][0]["content"] == content
    assert confirmed["items"][0]["recheck_status"] == "current"
    assert confirmed["items"][0]["recheck_reasons"] == []

    note.write_text("fixture-later-port-3333\n", encoding="utf-8")
    _git(repository, "add", "NOTES.md")
    _git(repository, "commit", "-m", "later port")
    drifted = store.recall(namespace="project:recheck", query="fixture-old-port", limit=5)
    assert drifted["items"][0]["recheck_status"] == "needs_recheck"
    assert drifted["items"][0]["recheck_reasons"] == ["depends_on_repo:changed:NOTES.md"]


def test_dirty_repository_dependency_reports_unknown(tmp_path: Path, monkeypatch) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    note = repository / "NOTES.md"
    note.write_text("fixture-old-port-1111\n", encoding="utf-8")
    _git(repository, "init")
    _git(repository, "config", "user.email", "recheck@example.test")
    _git(repository, "config", "user.name", "Recheck Test")
    _git(repository, "add", "NOTES.md")
    _git(repository, "commit", "-m", "old port")
    recorded_commit = _git(repository, "rev-parse", "HEAD").strip()
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    store.store(
        namespace="project:recheck",
        content=(
            f"record_type: decision\ndepends_on_repo: NOTES.md@{recorded_commit}\nclaim: Use fixture-old-port-1111.\n"
        ),
        kind="memory",
        title="Repository port decision",
    )
    monkeypatch.chdir(repository)
    note.write_text("fixture-uncommitted-port-9999\n", encoding="utf-8")

    dirty = store.recall(namespace="project:recheck", query="fixture-old-port", limit=5)

    assert dirty["items"][0]["recheck_status"] == "unknown"
    assert dirty["items"][0]["recheck_reasons"] == []
    assert "fixture-uncommitted-port-9999" in note.read_text(encoding="utf-8")


def _git(repository: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def test_signal_entries_are_not_deduplicated(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")

    first = store.store(
        namespace="bridge",
        content="Reviewer needed for API handoff.",
        kind="signal",
        tags=["handoff", "review"],
        actor="operator",
    )
    second = store.store(
        namespace="bridge",
        content="Reviewer needed for API handoff.",
        kind="signal",
        tags=["handoff", "review"],
        actor="operator",
    )

    assert first["stored"] is True
    assert second["stored"] is True
    assert second["id"] != first["id"]
    assert first["signal_status"] == "pending"


@pytest.mark.parametrize(
    ("left", "right"),
    [
        (
            "def build():\n    value = 1\n    return value",
            "def build():\n  value = 1\n  return value",
        ),
        (
            "services:\n  api:\n    image: bridge",
            "services:\n    api:\n      image: bridge",
        ),
        (
            "Plan:\n- parent\n  - child",
            "Plan:\n- parent\n    - child",
        ),
    ],
)
def test_memory_dedup_uses_exact_content_identity_for_whitespace_sensitive_formats(
    tmp_path: Path,
    left: str,
    right: str,
) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")

    first = store.store(namespace="bridge", content=left, kind="memory")
    second = store.store(namespace="bridge", content=right, kind="memory")

    with store._connect() as conn:
        rows = conn.execute(
            """
            SELECT content_hash, exact_content_hash
            FROM memories
            WHERE id IN (?, ?)
            ORDER BY id
            """,
            (first["id"], second["id"]),
        ).fetchall()

    assert first["stored"] is True
    assert second["stored"] is True
    assert second["id"] != first["id"]
    assert {row["content_hash"] for row in rows} == {rows[0]["content_hash"]}
    assert len({row["exact_content_hash"] for row in rows}) == 2


def test_exact_content_identity_normalizes_line_endings_but_preserves_unicode_codepoints(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")

    precomposed = store.store(namespace="bridge", content="Caf\u00e9\nline two", kind="memory")
    decomposed = store.store(namespace="bridge", content="Cafe\u0301\nline two", kind="memory")
    first = store.store(namespace="bridge", content="Caf\u00e9\r\nline two\rline three", kind="memory")
    duplicate = store.store(namespace="bridge", content="Caf\u00e9\nline two\nline three", kind="memory")
    first_signal = store.store(namespace="bridge", content="Caf\u00e9\r\nline two", kind="signal")
    second_signal = store.store(namespace="bridge", content="Caf\u00e9\nline two", kind="signal")

    assert precomposed["stored"] is True
    assert decomposed["stored"] is True
    assert decomposed["id"] != precomposed["id"]
    assert first["stored"] is True
    assert duplicate["stored"] is False
    assert duplicate["duplicate_of"] == first["id"]
    assert first_signal["stored"] is True
    assert second_signal["stored"] is True
    assert second_signal["id"] != first_signal["id"]


def test_special_character_query_falls_back_safely(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    store.store(
        namespace="agent-memory-bridge",
        content="The sanitizer must handle values.yaml without crashing FTS.",
        kind="memory",
        tags=["topic:fts"],
    )

    recall = store.recall(
        namespace="agent-memory-bridge",
        query="values.yaml",
        limit=5,
    )

    assert recall["count"] == 1
    assert "values.yaml" in recall["items"][0]["content"]


def test_store_extracts_obsidian_tags_and_wikilinks(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    store.store(
        namespace="bridge",
        title="[[Memory Bridge]] planning",
        content="Use #memory/bridge with [[Codex]] and [[Obsidian Vault|Vault]].",
        kind="memory",
        tags=["manual:seed"],
        actor="operator",
    )

    by_tag = store.recall(
        namespace="bridge",
        tags_any=["tag:memory/bridge"],
        limit=5,
    )
    by_link = store.recall(
        namespace="bridge",
        tags_any=["link:Codex", "link:Memory Bridge"],
        limit=5,
    )

    assert by_tag["count"] == 1
    assert by_link["count"] == 1
    assert "manual:seed" in by_link["items"][0]["tags"]
    assert "tag:memory/bridge" in by_link["items"][0]["tags"]
    assert "link:Codex" in by_link["items"][0]["tags"]
    assert "link:Memory Bridge" in by_link["items"][0]["tags"]
    assert "link:Obsidian Vault" in by_link["items"][0]["tags"]


def test_polling_with_since_returns_only_new_items(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    first = store.store(
        namespace="bridge",
        content="Task ready for review.",
        kind="signal",
        tags=["review"],
        actor="operator",
    )
    second = store.store(
        namespace="bridge",
        content="Security review also needed.",
        kind="signal",
        tags=["review", "security"],
        actor="operator",
    )

    polled = store.recall(
        namespace="bridge",
        kind="signal",
        tags_any=["review"],
        since=first["id"],
        limit=10,
    )

    assert polled["count"] == 1
    assert polled["items"][0]["id"] == second["id"]
    decoded = decode_poll_cursor(polled["next_since"])
    assert decoded is not None
    assert decoded.namespace == "bridge"


def test_poll_cursor_uses_query_snapshot_when_latest_item_is_forgotten(tmp_path: Path, monkeypatch) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    first = store.store(
        namespace="bridge",
        content="Transient handoff.",
        kind="signal",
        tags=["review"],
    )
    original_poll_cursor = store._poll_cursor

    def forget_before_cursor(items, *, current, database_epoch):
        store.forget(first["id"])
        return original_poll_cursor(items, current=current, database_epoch=database_epoch)

    monkeypatch.setattr(store, "_poll_cursor", forget_before_cursor)
    polled = store.recall(namespace="bridge", kind="signal", limit=10)
    monkeypatch.setattr(store, "_poll_cursor", original_poll_cursor)

    assert polled["items"][0]["id"] == first["id"]
    cursor = decode_poll_cursor(polled["next_since"])
    assert cursor is not None

    second = store.store(
        namespace="bridge",
        content="Later handoff.",
        kind="signal",
        tags=["review"],
    )
    resumed = store.recall(
        namespace="bridge",
        kind="signal",
        since=polled["next_since"],
        limit=10,
    )

    assert [item["id"] for item in resumed["items"]] == [second["id"]]


def test_poll_cursor_keeps_page_epoch_when_generation_changes_before_encoding(
    tmp_path: Path,
    monkeypatch,
) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    stored = store.store(namespace="bridge", content="pre-rotation page", kind="signal")
    original_poll_page = storage_module.recall_signal_poll_page

    def rotate_after_page(*args, **kwargs):
        items, snapshot_epoch = original_poll_page(*args, **kwargs)
        with store._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rotate_database_epoch(conn)
            conn.commit()
        return items, snapshot_epoch

    monkeypatch.setattr(storage_module, "recall_signal_poll_page", rotate_after_page)
    page = store.recall(namespace="bridge", kind="signal", limit=10)

    assert [item["id"] for item in page["items"]] == [stored["id"]]
    with pytest.raises(ValueError, match="database epoch mismatch"):
        store.recall(namespace="bridge", kind="signal", since=page["next_since"], limit=10)


def test_poll_cursor_validation_and_rows_share_one_database_snapshot(
    tmp_path: Path,
    monkeypatch,
) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    anchor = store.store(namespace="bridge", content="cursor anchor", kind="signal")
    anchor_page = store.recall(namespace="bridge", kind="signal", limit=1)
    assert anchor_page["items"][0]["id"] == anchor["id"]
    later = store.store(namespace="bridge", content="same snapshot result", kind="signal")
    original_read_epoch = query_module.read_database_epoch
    rotated = False

    def rotate_after_epoch_read(conn):
        nonlocal rotated
        snapshot_epoch = original_read_epoch(conn)
        if not rotated:
            rotated = True
            with store._connect() as writer:
                writer.execute("BEGIN IMMEDIATE")
                rotate_database_epoch(writer)
                writer.commit()
        return snapshot_epoch

    monkeypatch.setattr(query_module, "read_database_epoch", rotate_after_epoch_read)
    page = store.recall(
        namespace="bridge",
        kind="signal",
        since=anchor_page["next_since"],
        limit=10,
    )

    assert [item["id"] for item in page["items"]] == [later["id"]]
    with pytest.raises(ValueError, match="database epoch mismatch"):
        store.recall(namespace="bridge", kind="signal", since=page["next_since"], limit=10)


def test_claim_signal_sets_lease_and_ack_marks_completion(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    created = store.store(
        namespace="project:bridge",
        content="Reviewer needed for release note pass.",
        kind="signal",
        tags=["handoff:review"],
        actor="codex",
        ttl_seconds=600,
    )

    claimed = store.claim_signal(
        namespace="project:bridge",
        consumer="reviewer-a",
        lease_seconds=120,
        signal_id=created["id"],
    )
    acked = store.ack_signal(created["id"], consumer="reviewer-a")
    recalled = store.recall(namespace="project:bridge", kind="signal", limit=5)

    assert claimed["claimed"] is True
    assert claimed["item"]["signal_status"] == "claimed"
    assert claimed["item"]["claimed_by"] == "reviewer-a"
    assert claimed["item"]["lease_expires_at"] is not None
    assert acked["acked"] is True
    assert acked["item"]["signal_status"] == "acked"
    assert recalled["count"] == 1
    assert recalled["items"][0]["signal_status"] == "acked"


def test_extend_signal_lease_allows_current_owner_to_renew(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    created = store.store(
        namespace="project:bridge",
        content="Keep the review lease alive.",
        kind="signal",
        tags=["handoff:review"],
        ttl_seconds=600,
    )

    claimed = store.claim_signal(
        namespace="project:bridge",
        consumer="reviewer-a",
        lease_seconds=60,
        signal_id=created["id"],
    )
    previous = datetime.fromisoformat(claimed["lease_expires_at"])

    extended = store.extend_signal_lease(created["id"], consumer="reviewer-a", lease_seconds=120)

    assert extended["extended"] is True
    assert extended["item"]["signal_status"] == "claimed"
    assert datetime.fromisoformat(extended["lease_expires_at"]) > previous


def test_extend_signal_lease_rejects_wrong_consumer(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    created = store.store(
        namespace="project:bridge",
        content="Wrong worker should not renew.",
        kind="signal",
        tags=["handoff:review"],
        ttl_seconds=600,
    )
    store.claim_signal(
        namespace="project:bridge",
        consumer="reviewer-a",
        lease_seconds=60,
        signal_id=created["id"],
    )

    extended = store.extend_signal_lease(created["id"], consumer="reviewer-b", lease_seconds=120)

    assert extended["extended"] is False
    assert extended["reason"] == "claimed-by-other"


def test_extend_signal_lease_rejects_expired_lease_and_allows_reclaim(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    created = store.store(
        namespace="project:bridge",
        content="Expired lease should be reclaimed, not renewed.",
        kind="signal",
        tags=["handoff:triage"],
        ttl_seconds=600,
    )
    store.claim_signal(
        namespace="project:bridge",
        consumer="worker-a",
        lease_seconds=60,
        signal_id=created["id"],
    )

    with store._connect() as conn:
        conn.execute(
            "UPDATE memories SET claimed_at = ?, lease_expires_at = ? WHERE id = ?",
            ("1999-01-01T00:00:00+00:00", "2000-01-01T00:00:00+00:00", created["id"]),
        )
        conn.commit()

    extended = store.extend_signal_lease(created["id"], consumer="worker-a", lease_seconds=120)
    reclaimed = store.claim_signal(
        namespace="project:bridge",
        consumer="worker-b",
        lease_seconds=120,
        signal_id=created["id"],
    )

    assert extended["extended"] is False
    assert extended["reason"] == "lease-expired"
    assert reclaimed["claimed"] is True
    assert reclaimed["item"]["claimed_by"] == "worker-b"


def test_extend_signal_lease_cannot_outrun_signal_expiry(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    hard_expiry = datetime.now(UTC) + timedelta(seconds=90)
    created = store.store(
        namespace="project:bridge",
        content="Lease cap should stop at signal expiry.",
        kind="signal",
        tags=["handoff:review"],
        expires_at=hard_expiry.isoformat(),
    )
    store.claim_signal(
        namespace="project:bridge",
        consumer="reviewer-a",
        lease_seconds=30,
        signal_id=created["id"],
    )

    extended = store.extend_signal_lease(created["id"], consumer="reviewer-a", lease_seconds=600)

    assert extended["extended"] is True
    assert datetime.fromisoformat(extended["lease_expires_at"]) <= hard_expiry


def test_extend_signal_lease_rejects_acked_signal(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    created = store.store(
        namespace="project:bridge",
        content="Done work should not keep renewing.",
        kind="signal",
        tags=["handoff:done"],
        ttl_seconds=600,
    )
    store.claim_signal(
        namespace="project:bridge",
        consumer="worker-a",
        lease_seconds=60,
        signal_id=created["id"],
    )
    store.ack_signal(created["id"], consumer="worker-a")

    extended = store.extend_signal_lease(created["id"], consumer="worker-a", lease_seconds=120)

    assert extended["extended"] is False
    assert extended["reason"] == "already-acked"


def test_claim_signal_reuses_stale_lease(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    created = store.store(
        namespace="project:bridge",
        content="Pending triage work.",
        kind="signal",
        tags=["handoff:triage"],
    )
    store.claim_signal(
        namespace="project:bridge",
        consumer="worker-a",
        lease_seconds=1,
        signal_id=created["id"],
    )

    import time

    time.sleep(1.1)

    reclaimed = store.claim_signal(
        namespace="project:bridge",
        consumer="worker-b",
        lease_seconds=60,
        signal_id=created["id"],
    )

    assert reclaimed["claimed"] is True
    assert reclaimed["item"]["claimed_by"] == "worker-b"
    assert reclaimed["item"]["signal_status"] == "claimed"


def test_claim_signal_does_not_renew_active_same_consumer_claim(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    created = store.store(
        namespace="project:bridge",
        content="Active claims should be renewed through extend, not claim.",
        kind="signal",
        tags=["handoff:review"],
    )
    first_claim = store.claim_signal(
        namespace="project:bridge",
        consumer="worker-a",
        lease_seconds=60,
        signal_id=created["id"],
    )

    second_claim = store.claim_signal(
        namespace="project:bridge",
        consumer="worker-a",
        lease_seconds=60,
        signal_id=created["id"],
    )
    extended = store.extend_signal_lease(created["id"], consumer="worker-a", lease_seconds=60)

    assert first_claim["claimed"] is True
    assert second_claim["claimed"] is False
    assert second_claim["reason"] == "already-claimed"
    assert extended["extended"] is True


def test_claim_signal_prefers_other_pending_work_before_reclaiming_same_consumer_stale_item(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    stale = store.store(
        namespace="project:bridge",
        content="Previously claimed work that went stale.",
        kind="signal",
        tags=["handoff:review"],
    )
    fresh = store.store(
        namespace="project:bridge",
        content="Fresh pending review work.",
        kind="signal",
        tags=["handoff:review"],
    )
    store.claim_signal(
        namespace="project:bridge",
        consumer="worker-a",
        lease_seconds=60,
        signal_id=stale["id"],
    )

    with store._connect() as conn:
        conn.execute(
            "UPDATE memories SET claimed_at = ?, lease_expires_at = ? WHERE id = ?",
            ("1999-01-01T00:00:00+00:00", "2000-01-01T00:00:00+00:00", stale["id"]),
        )
        conn.commit()

    claimed = store.claim_signal(
        namespace="project:bridge",
        consumer="worker-a",
        lease_seconds=60,
        tags_any=["handoff:review"],
    )

    assert claimed["claimed"] is True
    assert claimed["signal_id"] == fresh["id"]
    assert claimed["item"]["claimed_by"] == "worker-a"


def test_claim_signal_filters_claimable_rows_before_contention_limit(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    for index in range(55):
        active = store.store(
            namespace="project:bridge",
            content=f"Active claimed handoff {index}.",
            kind="signal",
            tags=["handoff:contention"],
        )
        store.claim_signal(
            namespace="project:bridge",
            consumer=f"other-worker-{index}",
            lease_seconds=600,
            signal_id=active["id"],
        )
    pending = store.store(
        namespace="project:bridge",
        content="Pending handoff should not be starved by active claims.",
        kind="signal",
        tags=["handoff:contention"],
    )

    claimed = store.claim_signal(
        namespace="project:bridge",
        consumer="worker-ready",
        lease_seconds=60,
        tags_any=["handoff:contention"],
    )

    assert claimed["claimed"] is True
    assert claimed["signal_id"] == pending["id"]


def test_contention_claims_assign_unique_active_signals(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    for index in range(6):
        store.store(
            namespace="project:bridge",
            content=f"Parallel review item {index}.",
            kind="signal",
            tags=["handoff:contention"],
        )

    claimed_ids = []
    for index in range(6):
        claimed = store.claim_signal(
            namespace="project:bridge",
            consumer=f"worker-{index}",
            lease_seconds=60,
            tags_any=["handoff:contention"],
        )
        assert claimed["claimed"] is True
        claimed_ids.append(claimed["signal_id"])

    exhausted = store.claim_signal(
        namespace="project:bridge",
        consumer="worker-extra",
        lease_seconds=60,
        tags_any=["handoff:contention"],
    )

    assert len(set(claimed_ids)) == 6
    assert exhausted["claimed"] is False
    assert exhausted["reason"] == "no-eligible-signal"


def test_claim_signal_caps_initial_lease_at_hard_expiry(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    hard_expiry = datetime.now(UTC) + timedelta(seconds=30)
    created = store.store(
        namespace="project:bridge",
        content="Initial claim should not outrun hard expiry.",
        kind="signal",
        tags=["handoff:capped"],
        expires_at=hard_expiry.isoformat(),
    )

    claimed = store.claim_signal(
        namespace="project:bridge",
        consumer="worker-a",
        lease_seconds=600,
        signal_id=created["id"],
    )

    assert claimed["claimed"] is True
    assert datetime.fromisoformat(claimed["lease_expires_at"]) <= hard_expiry


def test_stale_owner_cannot_ack_after_lease_expiry(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    created = store.store(
        namespace="project:bridge",
        content="A stale owner should reclaim before acknowledging.",
        kind="signal",
        tags=["handoff:contention"],
    )
    store.claim_signal(
        namespace="project:bridge",
        consumer="worker-a",
        lease_seconds=60,
        signal_id=created["id"],
    )
    with store._connect() as conn:
        conn.execute(
            "UPDATE memories SET claimed_at = ?, lease_expires_at = ? WHERE id = ?",
            ("1999-01-01T00:00:00+00:00", "2000-01-01T00:00:00+00:00", created["id"]),
        )
        conn.commit()

    stale_ack = store.ack_signal(created["id"], consumer="worker-a")
    reclaimed = store.claim_signal(
        namespace="project:bridge",
        consumer="worker-b",
        lease_seconds=60,
        signal_id=created["id"],
    )
    acked = store.ack_signal(created["id"], consumer="worker-b")

    assert stale_ack["acked"] is False
    assert stale_ack["reason"] == "lease-expired"
    assert reclaimed["claimed"] is True
    assert acked["acked"] is True


def test_fair_claim_offset_is_deterministic_and_consumer_specific() -> None:
    alpha = fair_claim_offset("worker-alpha", 5)
    beta = fair_claim_offset("worker-beta", 5)

    assert fair_claim_offset("worker-alpha", 5) == alpha
    assert 0 <= alpha < 5
    assert 0 <= beta < 5
    assert alpha != beta


def test_recall_can_filter_by_effective_signal_status(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    pending = store.store(
        namespace="project:bridge",
        content="Open handoff.",
        kind="signal",
        tags=["handoff:open"],
    )
    claimed = store.store(
        namespace="project:bridge",
        content="Claim me.",
        kind="signal",
        tags=["handoff:claimed"],
    )
    acked = store.store(
        namespace="project:bridge",
        content="Already done.",
        kind="signal",
        tags=["handoff:acked"],
    )

    store.claim_signal(namespace="project:bridge", consumer="worker-a", lease_seconds=60, signal_id=claimed["id"])
    store.ack_signal(acked["id"])

    pending_hits = store.recall(namespace="project:bridge", kind="signal", signal_status="pending", limit=10)
    claimed_hits = store.recall(namespace="project:bridge", kind="signal", signal_status="claimed", limit=10)
    acked_hits = store.recall(namespace="project:bridge", kind="signal", signal_status="acked", limit=10)

    assert [item["id"] for item in pending_hits["items"]] == [pending["id"]]
    assert [item["id"] for item in claimed_hits["items"]] == [claimed["id"]]
    assert [item["id"] for item in acked_hits["items"]] == [acked["id"]]


def test_signal_status_filter_applies_before_limit(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    pending = store.store(
        namespace="project:bridge",
        content="Old pending handoff.",
        kind="signal",
        tags=["handoff:open"],
    )
    for index in range(5):
        acked = store.store(
            namespace="project:bridge",
            content=f"Newer completed handoff {index}.",
            kind="signal",
            tags=["handoff:done"],
        )
        store.ack_signal(acked["id"])

    pending_hits = store.recall(namespace="project:bridge", kind="signal", signal_status="pending", limit=1)

    assert pending_hits["count"] == 1
    assert pending_hits["items"][0]["id"] == pending["id"]


def test_filter_only_recall_returns_newest_first(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    first = store.store(
        namespace="bridge",
        content="Older checkpoint.",
        kind="memory",
        tags=["auto-checkpoint"],
    )
    second = store.store(
        namespace="bridge",
        content="Newer checkpoint.",
        kind="memory",
        tags=["auto-checkpoint"],
    )

    recall = store.recall(
        namespace="bridge",
        tags_any=["auto-checkpoint"],
        limit=2,
    )

    assert recall["count"] == 2
    assert recall["items"][0]["id"] == second["id"]
    assert recall["items"][1]["id"] == first["id"]


def test_store_rejects_unknown_kind(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")

    with pytest.raises(ValueError, match="kind must be one of"):
        store.store(
            namespace="bridge",
            content="This should fail.",
            kind="note",
        )


def test_browse_lists_recent_items_and_can_filter_by_domain(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    older = store.store(
        namespace="project:bridge",
        content="Older storage note.",
        kind="memory",
        tags=["domain:storage"],
    )
    newer = store.store(
        namespace="project:bridge",
        content="Newer orchestration note.",
        kind="memory",
        tags=["domain:orchestration"],
    )

    browse_all = store.browse(namespace="project:bridge", limit=10)
    browse_domain = store.browse(namespace="project:bridge", domain="orchestration", limit=10)

    assert browse_all["count"] == 2
    assert browse_all["items"][0]["id"] == newer["id"]
    assert browse_all["items"][1]["id"] == older["id"]
    assert browse_domain["count"] == 1
    assert browse_domain["items"][0]["id"] == newer["id"]


def test_stats_returns_kind_counts_and_top_domains(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    first = store.store(
        namespace="project:bridge",
        content="Storage claim one.",
        kind="memory",
        tags=["domain:storage"],
    )
    store.store(
        namespace="project:bridge",
        content="Storage claim two.",
        kind="memory",
        tags=["domain:storage", "domain:retrieval"],
    )
    signal = store.store(
        namespace="project:bridge",
        content="Reviewer ready.",
        kind="signal",
        tags=["domain:orchestration"],
    )

    stats = store.stats(namespace="project:bridge")

    assert stats["total_count"] == 3
    assert stats["kind_counts"]["memory"] == 2
    assert stats["kind_counts"]["signal"] == 1
    assert stats["signal_status_counts"]["pending"] == 1
    assert stats["top_domains"][0] == {"domain": "storage", "count": 2}
    assert stats["oldest_entry_at"] == first["created_at"]
    assert stats["newest_entry_at"] == signal["created_at"]


def test_stats_surface_relation_counts_and_validity_statuses(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    current_from = (datetime.now(UTC) - timedelta(days=2)).isoformat()
    current_until = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    future_from = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    expired_until = (datetime.now(UTC) - timedelta(days=2)).isoformat()

    store.store(
        namespace="project:bridge",
        content=(
            "claim: Current retrieval rule.\n"
            "supports: mem-1 | mem-2\n"
            f"valid_from: {current_from}\n"
            f"valid_until: {current_until}\n"
        ),
        kind="memory",
        tags=["domain:retrieval"],
    )
    store.store(
        namespace="project:bridge",
        content=(f"claim: Future orchestration dependency.\ndepends_on: signal-policy\nvalid_from: {future_from}\n"),
        kind="memory",
        tags=["domain:orchestration"],
    )
    store.store(
        namespace="project:bridge",
        content=(f"claim: Expired superseded note.\nsupersedes: mem-old\nvalid_until: {expired_until}\n"),
        kind="memory",
        tags=["domain:retrieval"],
    )

    stats = store.stats(namespace="project:bridge")

    assert stats["relation_counts"]["supports"] == 2
    assert stats["relation_counts"]["depends_on"] == 1
    assert stats["relation_counts"]["supersedes"] == 1
    assert stats["validity_counts"]["current"] == 1
    assert stats["validity_counts"]["future"] == 1
    assert stats["validity_counts"]["expired"] == 1


def test_forget_removes_existing_item_and_returns_deleted_metadata(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    created = store.store(
        namespace="project:bridge",
        content="Wrong durable memory.",
        kind="memory",
        tags=["domain:storage"],
        title="Bad record",
    )

    removed = store.forget(created["id"])
    recall = store.recall(namespace="project:bridge", query="Wrong durable memory", limit=5)

    assert removed["deleted"] is True
    assert removed["item"]["id"] == created["id"]
    assert removed["item"]["title"] == "Bad record"
    assert recall["count"] == 0


def test_forget_returns_deleted_false_for_missing_id(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")

    removed = store.forget("missing-id")

    assert removed == {"id": "missing-id", "deleted": False, "item": None}


def test_promote_reclassifies_memory_in_place(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    created = store.store(
        namespace="project:bridge",
        content=("record_type: learn\nclaim: Use one shared bridge DB.\nscope: global\nconfidence: observed\n"),
        kind="memory",
        tags=["kind:learn", "domain:memory-bridge", "topic:runtime-path"],
        title="[[Learn]] Use one shared bridge DB.",
    )

    promoted = store.promote(created["id"], "gotcha")
    browse = store.browse(namespace="project:bridge", kind="memory", limit=10)

    assert promoted["changed"] is True
    assert promoted["id"] == created["id"]
    assert promoted["record_type"] == "gotcha"
    assert promoted["previous_record_type"] == "learn"
    assert "kind:gotcha" in promoted["item"]["tags"]
    assert "promoted-from:learn" in promoted["item"]["tags"]
    assert "record_type: gotcha" in promoted["item"]["content"]
    assert browse["count"] == 1
    assert browse["items"][0]["id"] == created["id"]
    assert browse["items"][0]["title"].startswith("[[Gotcha]]")


def test_promote_rederives_relation_tags_after_content_rewrite(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    created = store.store(
        namespace="project:bridge",
        content=(
            "record_type: learn\n"
            "claim: Keep startup relation metadata explicit.\n"
            "supports: mem-a | mem-b\n"
            'supports_record_ids_json: ["mem-b", "mem-json"]\n'
            "contradicts: mem-c\n"
            "supersedes: mem-old\n"
            "depends_on: policy-core\n"
            "derived_from_candidate_id: candidate-a\n"
            "evidence_refs: evidence-a\n"
            'evidence_refs_json: ["evidence-a", "evidence-b"]\n'
            "valid_from: 2020-01-01T00:00:00+00:00\n"
            "valid_until: 2099-01-01T00:00:00+00:00\n"
        ),
        kind="memory",
        tags=["kind:learn", "domain:retrieval"],
        title="[[Learn]] Keep startup relation metadata explicit.",
    )
    with store._connect() as conn:
        conn.execute(
            "UPDATE memories SET lineage_status = ?, lineage_issues_json = ? WHERE id = ?",
            (
                "degraded",
                '[{"missing_record_id":"source-record","type":"missing_dependency"}]',
                created["id"],
            ),
        )
        conn.commit()

    before = store.recall(namespace="project:bridge", tags_any=["relation:supports"], limit=10)
    promoted = store.promote(created["id"], "gotcha")
    after = store.recall(namespace="project:bridge", tags_any=["relation:supports"], limit=10)

    assert before["count"] == 1
    assert promoted["changed"] is True
    assert promoted["record_type"] == "gotcha"
    assert "relation:supports" in promoted["item"]["tags"]
    assert "relation:contradicts" in promoted["item"]["tags"]
    assert "relation:supersedes" in promoted["item"]["tags"]
    assert "relation:depends_on" in promoted["item"]["tags"]
    assert "validity:bounded" in promoted["item"]["tags"]
    assert promoted["item"]["relations"] == {
        "supports": ["mem-a", "mem-b", "mem-json"],
        "contradicts": ["mem-c"],
        "supersedes": ["mem-old"],
        "depends_on": ["policy-core"],
    }
    assert promoted["item"]["valid_from"] == "2020-01-01T00:00:00+00:00"
    assert promoted["item"]["valid_until"] == "2099-01-01T00:00:00+00:00"
    promoted_lineage = parse_lineage(promoted["item"]["content"])
    assert promoted_lineage.derived_from_candidate_id == "candidate-a"
    assert promoted_lineage.evidence_refs == ("evidence-a", "evidence-b")
    assert promoted["item"]["lineage_status"] == "degraded"
    assert promoted["item"]["lineage_issues"] == [{"missing_record_id": "source-record", "type": "missing_dependency"}]
    assert after["count"] == 1


def test_promote_returns_changed_false_when_already_target_kind(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    created = store.store(
        namespace="project:bridge",
        content="record_type: gotcha\nclaim: Bad path split.\n",
        kind="memory",
        tags=["kind:gotcha"],
        title="[[Gotcha]] Bad path split.",
    )

    promoted = store.promote(created["id"], "gotcha")

    assert promoted["changed"] is False
    assert promoted["record_type"] == "gotcha"
    assert promoted["item"]["id"] == created["id"]


def test_export_returns_markdown_json_and_text(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    store.store(
        namespace="project:bridge",
        content="record_type: learn\nclaim: Keep one bridge DB.\n",
        kind="memory",
        tags=["kind:learn", "domain:memory-bridge"],
        title="[[Learn]] Keep one bridge DB.",
        source_client="antigravity",
        source_model="gemini-2.5-pro",
        client_session_id="ag-session-1",
        client_workspace="project_demo_workspace",
        client_transport="stdio",
    )

    markdown_export = store.export(namespace="project:bridge", format="markdown")
    json_export = store.export(namespace="project:bridge", format="json")
    text_export = store.export(namespace="project:bridge", format="text")

    assert markdown_export["format"] == "markdown"
    assert "# Memory Export: project:bridge" in markdown_export["content"]
    assert "- Source Client: `antigravity`" in markdown_export["content"]
    assert json_export["format"] == "json"
    assert '"namespace": "project:bridge"' in json_export["content"]
    assert '"source_model": "gemini-2.5-pro"' in json_export["content"]
    assert text_export["format"] == "text"
    assert "namespace: project:bridge" in text_export["content"]
    assert "client_transport: stdio" in text_export["content"]


def test_export_includes_relation_metadata_and_validity_status(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")
    valid_from = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    valid_until = (datetime.now(UTC) + timedelta(days=7)).isoformat()
    store.store(
        namespace="project:bridge",
        content=(
            "claim: Relation-aware startup memory.\n"
            "supports: mem-a | mem-b\n"
            "contradicts: mem-c\n"
            f"valid_from: {valid_from}\n"
            f"valid_until: {valid_until}\n"
        ),
        kind="memory",
        tags=["domain:retrieval"],
        title="Relation-aware startup",
    )

    markdown_export = store.export(namespace="project:bridge", format="markdown")
    json_export = store.export(namespace="project:bridge", format="json")
    text_export = store.export(namespace="project:bridge", format="text")

    assert "- Relations: `supports` -> `mem-a`, `mem-b`; `contradicts` -> `mem-c`" in markdown_export["content"]
    assert f"- Valid From: `{valid_from}`" in markdown_export["content"]
    assert '"validity_status": "current"' in json_export["content"]
    assert "relations: supports=mem-a, mem-b; contradicts=mem-c" in text_export["content"]
    assert "validity_status: current" in text_export["content"]


def test_store_rejects_signal_expiry_for_memory_kind(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.db", log_dir=tmp_path / "logs")

    with pytest.raises(ValueError, match="only valid for kind='signal'"):
        store.store(
            namespace="project:bridge",
            content="This is durable memory.",
            kind="memory",
            ttl_seconds=30,
        )


def test_browse_leaves_out_replaced_records(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "bridge.db", log_dir=tmp_path / "logs")
    first = store.store(namespace="project:app", kind="memory", content="record_type: decision\nclaim: Use pnpm.")
    second = store.revise(first["id"], replacement_content="record_type: decision\nclaim: Use bun.")

    assert [item["id"] for item in store.browse("project:app", limit=1)["items"]] == [second["successor_id"]]
    assert store.browse("project:app")["count"] == 1
    assert store.browse("project:app", eligibility="historical")["count"] == 2
