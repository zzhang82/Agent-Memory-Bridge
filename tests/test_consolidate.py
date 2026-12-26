"""Consolidation: what it finds, what it leaves alone, and that a run can be undone (#162)."""

from __future__ import annotations

import json
import sqlite3
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from agent_mem_bridge import consolidate as consolidate_module
from agent_mem_bridge.cli import main
from agent_mem_bridge.consolidate import consolidate, render_markdown, run_nightly, startup_notice, undo
from agent_mem_bridge.schema import CURRENT_SCHEMA_VERSION
from agent_mem_bridge.storage import MemoryStore
from agent_mem_bridge.upkeep import loose_text_key, text_key, word_key

NS = "project:shop"
CASES = Path(__file__).resolve().parents[1] / "benchmark" / "decision-recall-cases.json"


def decision(claim: str, reason: str = "", **fields: str) -> str:
    lines = ["record_type: decision", f"claim: {claim}"]
    if reason:
        lines.append(f"reason: {reason}")
    lines.extend(f"{key}: {value}" for key, value in fields.items())
    return "\n".join(lines)


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MemoryStore:
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_HOME", str(tmp_path))
    return MemoryStore(tmp_path / "bridge.db")


def rows(store: MemoryStore) -> list[tuple[Any, ...]]:
    with sqlite3.connect(store.db_path) as conn:
        return [
            row
            for table in ("memories", "memory_revisions", "memory_annotations", "memory_tags", "memory_edges")
            for row in conn.execute(f"SELECT '{table}', * FROM {table} ORDER BY 2, 3")
        ]


def recalled(store: MemoryStore, query: str) -> list[str]:
    return [item["id"] for item in store.recall(NS, query, kind="memory", limit=20)["items"]]


def seed_copies(store: MemoryStore) -> tuple[str, str, str]:
    kept = store.store(
        NS,
        decision("Use pnpm, not npm.", "Lockfile drift broke CI.", source="user-direction"),
        source_client="codex",
        session_id="one",
    )["id"]
    same_text = store.store(
        NS,
        decision("Use pnpm, not npm", "Lockfile drift  broke CI"),
        source_client="claude-code",
        session_id="two",
        tags=["domain:build"],
    )["id"]
    same_words = store.store(
        NS, decision("Use the pnpm, not npm.", "Lockfile drift broke the CI."), source_client="cursor"
    )["id"]
    return kept, same_text, same_words


def test_dry_run_reports_and_writes_nothing(store: MemoryStore) -> None:
    kept, same_text, same_words = seed_copies(store)
    before = rows(store)
    report = consolidate(store.db_path, namespace=NS)
    assert rows(store) == before
    assert report["mode"] == "dry-run"
    assert {(fold["copy"]["id"], fold["kept"]["id"], fold["layer"]) for fold in report["would_archive"]} == {
        (same_text, kept, 1),
        (same_words, kept, 2),
    }
    assert report["layers"]["1"]["copies_across_clients"] == 2
    assert report["tokens_saved"] > 0


def test_apply_archives_layer_one_only_unless_asked(store: MemoryStore) -> None:
    kept, same_text, same_words = seed_copies(store)
    report = consolidate(store.db_path, namespace=NS, apply=True)
    assert [fold["copy"]["id"] for fold in report["archived"]] == [same_text]
    assert set(recalled(store, "pnpm npm")) == {kept, same_words}
    # The labels of the copy move to the record that is kept.
    assert [item["id"] for item in store.recall(NS, "pnpm", tags_any=["domain:build"])["items"]] == [kept]

    second = consolidate(store.db_path, namespace=NS, apply=True, layer=2)
    assert [fold["copy"]["id"] for fold in second["archived"]] == [same_words]
    assert recalled(store, "pnpm npm") == [kept]

    third = consolidate(store.db_path, namespace=NS, apply=True, layer=2)
    assert third["archived"] == [] and third["run_id"] is None


def test_recall_check_shows_copies_leaving_and_the_rest_staying(store: MemoryStore) -> None:
    seed_copies(store)
    for index in range(12):
        store.store(NS, decision(f"Service number{index} listens on port 80{index:02d}."))
    check = consolidate(store.db_path, namespace=NS)["recall_check"]
    assert check["before"]["copies_shown"] == 2 and check["after"]["copies_shown"] == 0
    assert check["before"]["kept_found"] == check["after"]["kept_found"] == 1
    assert check["before"]["untouched_found"] == check["after"]["untouched_found"] == check["untouched_asked"]


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Use pnpm, not npm.", "Use npm, not pnpm."),
        ("The API timeout is 30 seconds.", "The API timeout is 60 seconds."),
        ("Deploy on Friday.", "Do not deploy on Friday."),
        ("Write the parser in C.", "Write the parser in C++."),
        ("Commit the env file.", "Commit the .env file."),
        ("Offset the grid by 5.", "Offset the grid by -5."),
        ("部署前先跑测试。", "部署后再跑测试。"),
        ("Build Src/Widget.py.", "Build src/widget.py."),
        ("Set the `retryLimit` option.", "Set the retrylimit option."),
        ("Build src/A.py.", "Build src/\uff21.py."),
        ("Build src/\u00e9.py.", "Build src/e\u0301.py."),
        ("Open my\u3000notes.md.", "Open my notes.md."),
        ("Call save! in the job.", "Call save in the job."),
        ("Lint docs/** first.", "Lint docs/ first."),
        ("Install with pip install -e .", "Install with pip install -e"),
        ("Return [1] when empty.", "Return 1 when empty."),
        ("Build `src/widget.py`", "Build `src/widget.py\u3002`"),
        ("Build src/widget.py", "Build src/widget.py\u3002"),
        ("Match `a  b` only.", "Match `a b` only."),
        ("Call f(**a, b**) first.", "Call f(a, b) first."),
        ("Start at\n- 5 degrees.", "Start at\n5 degrees."),
        ("Keep this:\n```yaml\na:\n  b: 1\n```", "Keep this:\n```yaml\na:\nb: 1\n```"),
        ("Keep this:\n```yaml\nsource: a\n```", "Keep this:\n```yaml\nsource: b\n```"),
        ("Deploy to region A.", "Deploy to region."),
        ("The owner was Ann.", "The owner is Ann."),
    ],
)
def test_records_that_differ_in_meaning_are_never_archived(store: MemoryStore, left: str, right: str) -> None:
    ids = {store.store(NS, decision(text))["id"] for text in (left, right)}
    report = consolidate(store.db_path, namespace=NS, apply=True, layer=2, threshold=0.1)
    assert report["archived"] == []
    assert {item["id"] for item in store.browse(NS)["items"]} == ids


@pytest.mark.parametrize("paths", [("Src/Widget.py", "src/widget.py"), ("src/A.py", "src/\uff21.py")])
def test_almost_the_same_text_is_reported_and_never_archived(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch, paths: tuple[str, str]
) -> None:
    """#171, #181: these are two files. The night run used to hide one."""
    ids = [store.store(NS, f"Build {path}.")["id"] for path in paths]
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_UPKEEP_NIGHTLY", "apply")
    report = run_nightly(store.db_path, now=night(4))
    assert report is not None and report["archived"] == [] and report["run_id"] is None
    assert {item["id"] for item in store.browse(NS)["items"]} == set(ids)
    assert [(pair["kept"]["id"], pair["copy"]["id"]) for pair in report["almost_the_same"]] == [tuple(ids)]
    assert report["may_disagree"] == []
    assert "Almost the same" in render_markdown(report)

    store.annotate(ids[0], tags=[f"distinct_from:{ids[1]}"])
    settled = consolidate(store.db_path, namespace=NS)
    assert settled["almost_the_same"] == [] and settled["may_disagree"] == []


def test_text_key_ignores_layout_and_bookkeeping_only() -> None:
    left = "record_type: decision\nclaim: **Use** `pnpm`.\nsource: user\nconfidence: validated"
    right = "record_type: decision\n\nclaim:  Use pnpm\nevidence_refs: package.json:3"
    assert text_key(left) == text_key(right)
    assert word_key("Run the tests.") == word_key("Run tests")
    assert text_key("Run the tests.") != text_key("Run tests")
    assert text_key("- **Use pnpm, not npm.**") == text_key("Use pnpm, not npm")
    # A full stop after a sentence is layout, also behind code. In the code it is part of the name.
    assert text_key("Build `src/widget.py`.") == text_key("Build `src/widget.py`") == text_key("Build src/widget.py")
    assert word_key("Rename `a` to b") != word_key("Rename to b")
    assert loose_text_key("Call \u201cSave!\u201d") == loose_text_key("call save")


def test_disagreements_are_listed_and_can_be_settled(store: MemoryStore) -> None:
    old = store.store(NS, decision("Use npm for installing dependencies.", "It ships with Node."))["id"]
    new = store.store(NS, decision("Use pnpm, not npm, for installing dependencies.", "Lockfile drift."))["id"]
    report = consolidate(store.db_path, namespace=NS)
    assert [[item["id"] for item in cluster] for cluster in report["may_disagree"]] == [[old, new]]
    assert report["would_archive"] == []

    store.annotate(old, tags=[f"distinct_from:{new}"])
    assert consolidate(store.db_path, namespace=NS)["may_disagree"] == []


def test_words_find_most_rewritten_decisions_and_no_unrelated_pair(store: MemoryStore) -> None:
    """The threshold is measured on the public decision benchmark, both versions stored side by side."""

    topic_of: dict[str, str] = {}
    for case in json.loads(CASES.read_text(encoding="utf-8"))["cases"]:
        for version in case["versions"]:
            stored = store.store(NS, decision(version["claim"], version["reason"]))
            topic_of[stored["id"]] = case["id"]
    clusters = consolidate(store.db_path, namespace=NS)["may_disagree"]
    topics = [{topic_of[item["id"]] for item in cluster} for cluster in clusters]
    assert all(len(topic) == 1 for topic in topics)
    assert len(clusters) >= 19


def test_a_copy_that_another_record_points_at_stays(store: MemoryStore) -> None:
    kept, same_text, _ = seed_copies(store)
    also = store.store(NS, decision("Use  pnpm, not npm", "Lockfile drift broke CI"))["id"]
    for target in (kept, same_text):
        store.store(NS, f"claim: The install script calls {target[-8:]}\ndepends_on: {target}")
    report = consolidate(store.db_path, namespace=NS, apply=True)
    assert [fold["copy"]["id"] for fold in report["archived"]] == [also]
    assert [fold["copy"]["id"] for fold in report["left_in_place"]] == [same_text]


def test_expired_and_replaced_records_fall_out_of_the_funnel(store: MemoryStore) -> None:
    store.store(NS, decision("Freeze deploys.", valid_until="2020-01-01"))
    first = store.store(NS, decision("Ship on Tuesday."))["id"]
    store.revise(first, replacement_content=decision("Ship on Thursday."), reason="team moved")
    store.store(NS, "handoff", kind="signal", expires_at="2020-01-01T00:00:00+00:00")
    report = consolidate(store.db_path, namespace=NS)
    steps = {step["step"]: step for step in report["funnel"]}
    assert [step["count"] for step in report["funnel"]][:3] == [3, 1, 1]
    assert {item["reason"]: item["count"] for item in steps["current"]["dropped"]} == {
        "replaced by a newer record": 1,
        "expired": 1,
    }
    assert report["layers"]["1"]["expired_signals"] == 1


def test_namespaces_are_never_mixed(store: MemoryStore) -> None:
    for namespace in ("project:a", "project:b"):
        store.store(namespace, decision("Use pnpm."))
    report = consolidate(store.db_path, namespace=None, apply=True, layer=2)
    assert report["archived"] == []
    assert report["layers"]["1"]["same_text_in_other_namespaces"] == 1


def test_undo_brings_back_every_copy(store: MemoryStore) -> None:
    kept, same_text, same_words = seed_copies(store)
    before = set(recalled(store, "pnpm npm"))
    report = consolidate(store.db_path, namespace=NS, apply=True, layer=2)
    assert recalled(store, "pnpm npm") == [kept]
    result = undo(store.db_path, report["run_id"])
    assert set(result["restored"]) == {same_text, same_words}
    assert set(recalled(store, "pnpm npm")) == before
    assert undo(store.db_path, report["run_id"])["found"] is False
    assert undo(store.db_path, "no-such-run")["found"] is False


def everything(store: MemoryStore) -> list[tuple[Any, ...]]:
    """What a reader can find. The notes about what was done and undone stay."""
    return [row for row in rows(store) if row[0] != "memory_annotations"]


def tags_of(store: MemoryStore, memory_id: str) -> list[str]:
    return next(item["tags"] for item in store.browse(NS, limit=50)["items"] if item["id"] == memory_id)


def test_a_failed_label_transfer_leaves_the_copy_in_place(store: MemoryStore, monkeypatch: pytest.MonkeyPatch) -> None:
    """#172: the copy was archived first, so a failure hid it and lost its label."""
    seed_copies(store)
    before = rows(store)

    def fail(*args: Any, **kwargs: Any) -> None:
        raise OSError("tag transfer failed")

    monkeypatch.setattr(consolidate_module, "annotate_in_transaction", fail)
    with pytest.raises(OSError, match="tag transfer failed"):
        consolidate(store.db_path, namespace=NS, apply=True)
    assert rows(store) == before


def test_undo_takes_off_the_labels_that_the_run_added(store: MemoryStore) -> None:
    kept, same_text, _ = seed_copies(store)
    before = tags_of(store, kept)
    report = consolidate(store.db_path, namespace=NS, apply=True)
    assert "domain:build" in tags_of(store, kept)
    store.annotate(kept, tags=["domain:mine"])
    result = undo(store.db_path, report["run_id"])
    assert result["removed_tags"] == [{"id": kept, "tags": ["domain:build"]}]
    assert tags_of(store, kept) == [*before, "domain:mine"]
    assert [item["id"] for item in store.recall(NS, "pnpm", tags_any=["domain:build"])["items"]] == [same_text]


def test_undo_keeps_a_label_that_someone_asked_for_since(store: MemoryStore) -> None:
    kept, _, _ = seed_copies(store)
    report = consolidate(store.db_path, namespace=NS, apply=True)
    store.annotate(kept, tags=["domain:build"])  # It is there already, from the copy.
    assert undo(store.db_path, report["run_id"])["removed_tags"] == []
    assert "domain:build" in tags_of(store, kept)


def test_undo_keeps_a_label_that_another_archived_copy_needs(store: MemoryStore) -> None:
    kept, _, same_words = seed_copies(store)
    store.annotate(same_words, tags=["domain:build"])
    first = consolidate(store.db_path, namespace=NS, apply=True)
    consolidate(store.db_path, namespace=NS, apply=True, layer=2)
    assert undo(store.db_path, first["run_id"])["removed_tags"] == []
    assert "domain:build" in tags_of(store, kept)


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
@pytest.mark.parametrize("had_it_before", [False, True])
def test_two_runs_can_be_undone_in_any_order(store: MemoryStore, order: tuple[int, int], had_it_before: bool) -> None:
    """#172: the label stayed for good when the first run was undone before the second."""
    kept, _, same_words = seed_copies(store)
    store.annotate(same_words, tags=["domain:build"])
    if had_it_before:
        store.annotate(kept, tags=["domain:build"])
    before = everything(store)
    runs = [consolidate(store.db_path, namespace=NS, apply=True, layer=layer)["run_id"] for layer in (1, 2)]
    for index in order:
        assert undo(store.db_path, runs[index])["skipped"] == []
    assert everything(store) == before
    assert [undo(store.db_path, run)["found"] for run in runs] == [False, False]


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_a_copy_of_a_copy_can_be_undone_in_any_order(store: MemoryStore, order: tuple[int, int]) -> None:
    """The record that the first run kept is itself archived by the second, and hands its new label on."""
    first = store.store(NS, decision("Use the pnpm, not npm"))["id"]
    store.store(NS, decision("Use the  pnpm, not npm"), tags=["domain:build"])
    runs = [consolidate(store.db_path, namespace=NS, apply=True)["run_id"]]
    before_second = everything(store)
    best = store.store(NS, decision("Use pnpm, not npm", source="user-direction"), session_id="two")["id"]
    runs.append(consolidate(store.db_path, namespace=NS, apply=True, layer=2)["run_id"])
    assert [item["id"] for item in store.browse(NS)["items"]] == [best] and "domain:build" in tags_of(store, best)
    for index in order:
        assert undo(store.db_path, runs[index])["skipped"] == []
    assert len(store.browse(NS)["items"]) == 3
    assert "domain:build" not in [*tags_of(store, best), *tags_of(store, first)]
    assert before_second != everything(store)


def test_undo_brings_back_the_rest_when_a_copy_was_forgotten(store: MemoryStore) -> None:
    kept, same_text, same_words = seed_copies(store)
    before = tags_of(store, kept)
    report = consolidate(store.db_path, namespace=NS, apply=True, layer=2)
    store.forget(same_text)
    assert undo(store.db_path, report["run_id"])["restored"] == [same_words]
    assert tags_of(store, kept) == before


def test_a_label_goes_when_the_last_copy_that_had_it_was_forgotten(store: MemoryStore) -> None:
    """#172: the first run was undone, so nothing pointed at the label once the second copy was gone."""
    kept, _, same_words = seed_copies(store)
    store.annotate(same_words, tags=["domain:build"])
    before = tags_of(store, kept)
    runs = [consolidate(store.db_path, namespace=NS, apply=True, layer=layer)["run_id"] for layer in (1, 2)]
    undo(store.db_path, runs[0])
    assert "domain:build" in tags_of(store, kept)
    store.forget(same_words)
    assert undo(store.db_path, runs[1])["removed_tags"] == [{"id": kept, "tags": ["domain:build"]}]
    assert tags_of(store, kept) == before
    assert undo(store.db_path, runs[1])["found"] is False


def test_undo_does_not_bring_back_a_rule_that_was_replaced_since(store: MemoryStore) -> None:
    kept, same_text, same_words = seed_copies(store)
    report = consolidate(store.db_path, namespace=NS, apply=True, layer=2)
    newer = store.revise(kept, replacement_content=decision("Use bun."), reason="faster")["successor_id"]
    result = undo(store.db_path, report["run_id"])
    assert result["restored"] == []
    assert {item["id"] for item in result["skipped"]} == {same_text, same_words}
    assert {item["id"] for item in store.browse(NS)["items"]} == {newer}


def test_forgetting_the_kept_record_forgets_its_copies(store: MemoryStore) -> None:
    kept, same_text, same_words = seed_copies(store)
    consolidate(store.db_path, namespace=NS, apply=True, layer=2)
    assert set(store.forget(kept)["cascade_deleted_ids"]) == {same_text, same_words}
    with sqlite3.connect(store.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0] == 0


def test_schema_is_unchanged(store: MemoryStore) -> None:
    seed_copies(store)
    consolidate(store.db_path, namespace=NS, apply=True, layer=2)
    with sqlite3.connect(store.db_path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION == 12


def use_model(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, answer: str) -> None:
    program = tmp_path / "model.py"
    program.write_text(
        "import json, sys\nrecords = json.load(sys.stdin)['records']\nids = [r['id'] for r in records]\n"
        f"print(json.dumps({answer}))\n",
        encoding="utf-8",
    )
    command = " ".join(f"'{part}'" for part in (Path(sys.executable).as_posix(), program.as_posix()))
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_UPKEEP_MODEL_COMMAND", command)


def seed_notes(store: MemoryStore) -> set[str]:
    return {
        store.store(NS, f"claim: {text}")["id"]
        for text in ("The checkout cache expires after an hour", "The checkout cache expires after an hour, not a day")
    }


def test_layer_three_is_off_without_a_model(store: MemoryStore, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGENT_MEMORY_BRIDGE_UPKEEP_MODEL_COMMAND", raising=False)
    seed_notes(store)
    with pytest.raises(ValueError, match="model_command"):
        consolidate(store.db_path, namespace=NS, apply=True, layer=3)


def test_layer_three_merges_without_deleting_and_can_be_undone(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    sources = seed_notes(store)
    use_model(monkeypatch, tmp_path, "{'answer': 'merge', 'content': 'claim: Checkout cache: one hour.'}")
    asked = consolidate(store.db_path, namespace=NS, layer=3)
    assert asked["layers"]["3"]["answers"][0]["answer"] == "merge"
    assert set(recalled(store, "checkout cache")) == sources

    report = consolidate(store.db_path, namespace=NS, apply=True, layer=3)
    merged = report["layers"]["3"]["applied"][0]["keeper"]
    assert recalled(store, "checkout cache") == [merged]
    trust = consolidate(store.db_path, namespace=NS)["funnel"][-1]
    assert trust["count"] == 0, "a model's text does not count as trusted"

    result = undo(store.db_path, report["run_id"])
    assert result["removed_merges"] == [merged]
    assert set(recalled(store, "checkout cache")) == sources


def test_layer_three_remembers_that_two_records_differ(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seed_notes(store)
    use_model(monkeypatch, tmp_path, "{'answer': 'different'}")
    report = consolidate(store.db_path, namespace=NS, apply=True, layer=3)
    assert consolidate(store.db_path, namespace=NS)["may_disagree"] == []

    # The answer changed what later reports show, so the run has an id and can be undone (#172).
    result = undo(store.db_path, report["run_id"])
    assert result["found"] and result["restored"] == []
    assert len(consolidate(store.db_path, namespace=NS)["may_disagree"]) == 1
    assert undo(store.db_path, report["run_id"])["found"] is False


def test_a_run_that_stops_partway_names_its_id(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed_copies(store)
    seed_notes(store)
    before = everything(store)
    use_model(monkeypatch, tmp_path, "{'answer': 'merge', 'content': 'claim: Checkout cache: one hour.'}")
    archive = consolidate_module._archive

    def fail_on_merge(*args: Any) -> None:
        if args[-1][0][1] == 3:
            raise OSError("disk full")
        archive(*args)

    monkeypatch.setattr(consolidate_module, "_archive", fail_on_merge)
    assert main(["consolidate", "--apply", "--layer", "3", "--namespace", NS]) == 2
    error = capsys.readouterr().err
    assert "disk full" in error and "--undo" in error
    run_id = error.rsplit("--undo ", 1)[1].split("`")[0]

    # The first layers were done. The merge that failed left nothing (#172).
    assert not any("one hour" in item["content"] for item in store.browse(NS)["items"])
    result = undo(store.db_path, run_id)
    assert len(result["restored"]) == 2 and result["removed_merges"] == []
    assert everything(store) == before


def test_a_merge_that_fails_leaves_its_records_as_they_were(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """#172: the merged text was committed first, so all three were current."""
    store.annotate(sorted(seed_notes(store))[0], tags=["domain:cache"])
    before = rows(store)
    use_model(monkeypatch, tmp_path, "{'answer': 'merge', 'content': 'claim: Checkout cache: one hour.'}")

    def fail(*args: Any, **kwargs: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(consolidate_module, "annotate_in_transaction", fail)
    with pytest.raises(OSError, match="^disk full$"):
        consolidate(store.db_path, namespace=NS, apply=True, layer=3)
    assert rows(store) == before


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
@pytest.mark.parametrize("merge_is_kept", [False, True])
def test_a_merge_goes_when_its_run_is_undone(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, order: tuple[int, int], merge_is_kept: bool
) -> None:
    """Also when a later run archived the merged text, or archived a copy under it."""
    sources = seed_notes(store)
    use_model(monkeypatch, tmp_path, "{'answer': 'merge', 'content': 'claim: Checkout cache: one hour.'}")
    runs = [consolidate(store.db_path, namespace=NS, apply=True, layer=3)["run_id"]]
    source = "" if merge_is_kept else "\nsource: user-direction"
    later = store.store(NS, f"claim: Checkout cache:  one hour{source}\nconfidence: candidate", tags=["domain:cache"])
    second = consolidate(store.db_path, namespace=NS, apply=True)
    assert (second["archived"][0]["copy"]["id"] == later["id"]) is merge_is_kept
    runs.append(second["run_id"])
    for index in order:
        assert undo(store.db_path, runs[index])["skipped"] == []
    assert {item["id"] for item in store.browse(NS)["items"]} == {*sources, later["id"]}
    assert "merged-by-model" not in tags_of(store, later["id"])


def test_undo_brings_back_the_sources_of_a_forgotten_merge(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    sources = seed_notes(store)
    use_model(monkeypatch, tmp_path, "{'answer': 'merge', 'content': 'claim: Checkout cache: one hour.'}")
    report = consolidate(store.db_path, namespace=NS, apply=True, layer=3)
    store.forget(report["layers"]["3"]["applied"][0]["keeper"])
    assert store.browse(NS)["items"] == []
    assert set(undo(store.db_path, report["run_id"])["restored"]) == sources
    assert {item["id"] for item in store.browse(NS)["items"]} == sources


def test_undo_takes_a_merge_back_when_a_source_was_forgotten(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    first, second = seed_notes(store)
    use_model(monkeypatch, tmp_path, "{'answer': 'merge', 'content': 'claim: Checkout cache: one hour.'}")
    report = consolidate(store.db_path, namespace=NS, apply=True, layer=3)
    store.forget(first)
    undo(store.db_path, report["run_id"])
    assert [item["id"] for item in store.browse(NS)["items"]] == [second]


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_a_merge_of_a_merge_goes_as_well(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, order: tuple[int, int]
) -> None:
    ids = seed_notes(store)
    use_model(monkeypatch, tmp_path, "{'answer': 'merge', 'content': 'claim: The checkout cache expires hourly.'}")
    runs = [consolidate(store.db_path, namespace=NS, apply=True, layer=3)["run_id"]]
    ids.add(store.store(NS, "claim: The checkout cache expires hourly, not daily")["id"])
    use_model(monkeypatch, tmp_path, "{'answer': 'merge', 'content': 'claim: Checkout cache: one hour.'}")
    runs.append(consolidate(store.db_path, namespace=NS, apply=True, layer=3)["run_id"])
    assert len(store.browse(NS)["items"]) == 1
    for index in order:
        undo(store.db_path, runs[index])
    assert {item["id"] for item in store.browse(NS)["items"]} == ids


def test_a_merge_is_dropped_when_a_record_changed_meanwhile(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    first, second = sorted(seed_notes(store))
    use_model(monkeypatch, tmp_path, "{'answer': 'merge', 'content': 'claim: Checkout cache: one hour.'}")
    ask = consolidate_module.ask_model

    def slow(survey: Any) -> Any:
        answer = ask(survey)
        store.revise(first, replacement_content="claim: The checkout cache is gone")
        return answer

    monkeypatch.setattr(consolidate_module, "ask_model", slow)
    report = consolidate(store.db_path, namespace=NS, apply=True, layer=3)
    assert report["layers"]["3"]["applied"] == [] and report["run_id"] is None
    assert second in {item["id"] for item in store.browse(NS)["items"]}


def test_a_model_cannot_touch_what_the_user_decided(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ids = {
        store.store(NS, decision(text))["id"]
        for text in ("Use npm for installing dependencies.", "Use pnpm, not npm, for installing dependencies.")
    }
    for answer in ("{'answer': 'same'}", "{'answer': 'different'}", "{'answer': 'merge', 'content': 'Use yarn'}"):
        use_model(monkeypatch, tmp_path, answer)
        report = consolidate(store.db_path, namespace=NS, apply=True, layer=3)
        assert report["layers"]["3"]["applied"] == []
        assert report["layers"]["3"]["answers"][0]["advice_only"] is True
        assert len(report["may_disagree"]) == 1
    assert {item["id"] for item in store.browse(NS)["items"]} == ids


# A merged text may not retire another record or pass for a decision.
SUPERSEDES = "{'answer': 'merge', 'content': 'claim: One hour.\\nsupersedes: ' + ids[0]}"
DECIDES = "{'answer': 'merge', 'content': 'record_type: decision\\nclaim: One hour.'}"


@pytest.mark.parametrize(
    "answer", ["{'answer': 'maybe'}", "['same']", "{'answer': 'merge', 'content': ''}", SUPERSEDES, DECIDES]
)
def test_a_bad_model_answer_changes_nothing(
    store: MemoryStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, answer: str
) -> None:
    seed_copies(store)
    seed_notes(store)
    use_model(monkeypatch, tmp_path, answer)
    before = rows(store)
    with pytest.raises(RuntimeError):
        consolidate(store.db_path, namespace=NS, apply=True, layer=3)
    assert rows(store) == before


def night(hour: int, day: int = 25) -> datetime:
    return datetime(2026, 12, day, hour, 30).astimezone().astimezone(UTC)


def test_nightly_report_runs_once_a_day_and_changes_nothing(store: MemoryStore, tmp_path: Path) -> None:
    seed_copies(store)
    before = rows(store)
    assert run_nightly(store.db_path, now=night(1)) is None
    report = run_nightly(store.db_path, now=night(9))
    assert report is not None and report["mode"] == "dry-run"
    assert run_nightly(store.db_path, now=night(10)) is None
    assert run_nightly(store.db_path, now=night(4, day=26)) is not None
    assert rows(store) == before
    folder = tmp_path / "upkeep"
    assert (folder / "2026-12-25.md").read_text(encoding="utf-8").startswith("# Memory upkeep")
    (folder / "2026-11-01.md").write_text("old", encoding="utf-8")
    run_nightly(store.db_path, now=night(4, day=27))
    assert not (folder / "2026-11-01.md").exists()


def test_nightly_can_archive_or_be_turned_off(store: MemoryStore, monkeypatch: pytest.MonkeyPatch) -> None:
    kept, _, same_words = seed_copies(store)
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_UPKEEP_NIGHTLY", "off")
    assert run_nightly(store.db_path, now=night(9)) is None
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_UPKEEP_NIGHTLY", "apply")
    report = run_nightly(store.db_path, now=night(9))
    assert report is not None and len(report["archived"]) == 1
    assert set(recalled(store, "pnpm npm")) == {kept, same_words}


def test_nightly_does_not_create_a_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_HOME", str(tmp_path))
    assert run_nightly(tmp_path / "bridge.db", now=night(9)) is None
    assert list(tmp_path.iterdir()) == []


def test_session_start_names_a_disagreement_until_it_is_settled(store: MemoryStore, tmp_path: Path) -> None:
    def notice(namespace: str = NS) -> str | None:
        return startup_notice(namespace, bridge_home=tmp_path, db_path=store.db_path)

    assert notice() is None
    old = store.store(NS, decision("Use npm for installing dependencies."))["id"]
    store.store(NS, decision("Use pnpm, not npm, for installing dependencies."))
    seed_notes(store)
    run_nightly(store.db_path, now=night(9))
    text = notice()
    assert text is not None and "Use npm for installing dependencies." in text and "more" not in text
    assert notice("project:other") is None
    store.revise(old, replacement_content=decision("Use node 24."), reason="settled")
    assert notice() is None


def test_command_line(store: MemoryStore, capsys: pytest.CaptureFixture[str]) -> None:
    seed_copies(store)
    assert main(["consolidate", "--dry-run", "--namespace", NS]) == 0
    out = capsys.readouterr().out
    assert "Nothing was changed" in out and "--apply --layer 2" in out
    assert main(["consolidate", "--apply", "--namespace", NS, "--format", "json"]) == 0
    run_id = json.loads(capsys.readouterr().out)["run_id"]
    assert main(["consolidate", "--undo", run_id]) == 0
    assert "Brought back 1" in capsys.readouterr().out
    assert main(["consolidate", "--undo", "nope"]) == 1
    assert main(["consolidate", "--similarity", "7"]) == 2
    assert main(["consolidate", "--all"]) == 0


def test_command_line_without_a_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_HOME", str(tmp_path / "empty"))
    assert main(["consolidate"]) == 2
    assert "no memory store" in capsys.readouterr().err
    assert not (tmp_path / "empty" / "bridge.db").exists()


def test_report_reads_as_markdown(store: MemoryStore) -> None:
    seed_copies(store)
    applied = consolidate(store.db_path, namespace=NS, apply=True)
    page = render_markdown(applied)
    assert f"consolidate --undo {applied['run_id']}" in page
    assert consolidate_module.REPORT_SCHEMA == applied["schema"]


def test_a_running_server_writes_the_report(
    store: MemoryStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The loop keeps going when one night fails, and never takes the server down."""

    calls: list[Path] = []
    finished = threading.Event()

    def nightly(db_path: Path) -> None:
        calls.append(db_path)
        if len(calls) == 1:
            raise RuntimeError("disk full")
        finished.set()
        time.sleep(60)

    monkeypatch.setattr(consolidate_module, "FIRST_CHECK_SECONDS", 0)
    monkeypatch.setattr(consolidate_module, "CHECK_SECONDS", 0)
    monkeypatch.setattr(consolidate_module, "run_nightly", nightly)
    thread = consolidate_module.start_nightly(store.db_path)
    assert finished.wait(10)
    assert thread.daemon and calls == [store.db_path, store.db_path]
    assert "nightly upkeep failed (RuntimeError)" in capsys.readouterr().err
