"""A rule file that still states a replaced decision is named: in scan, in import and when a session starts."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from agent_mem_bridge.cli import main
from agent_mem_bridge.consolidate import consolidate
from agent_mem_bridge.replaced_rules import old_rules, replaced_decisions
from agent_mem_bridge.storage import MemoryStore
from agent_mem_bridge.triggers import run_trigger_hook

NS = "project:shop"
RULES = """# Rules

- **API errors** return `{error: message}` JSON.
- Merge feature branches into develop.
"""
OLD = "API errors return {error: message} JSON."
NEW = "API errors return RFC 9457 problem+json."


def decision(claim: str) -> str:
    return f"record_type: decision\nclaim: {claim}\nreason: It was agreed."


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MemoryStore:
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_DB_PATH", str(tmp_path / "home" / "bridge.db"))
    monkeypatch.delenv("AGENT_MEMORY_BRIDGE_AUTHORITY_URL", raising=False)
    return MemoryStore(tmp_path / "home" / "bridge.db")


@pytest.fixture
def shop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "shop"
    folder.mkdir()
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    (folder / "CLAUDE.md").write_text(RULES, encoding="utf-8")
    monkeypatch.chdir(folder)
    return folder


def change(store: MemoryStore, old: str = OLD, new: str = NEW) -> str:
    first = store.store(NS, decision(old))["id"]
    return str(store.revise(first, replacement_content=decision(new))["successor_id"])


def lines(store: MemoryStore, text: str) -> list[int]:
    with store._connect() as conn:
        return [rule.line for rule in old_rules(text, replaced_decisions(conn, NS))]


def started(store: MemoryStore, cwd: Path) -> str:
    payload = {"hook_event_name": "SessionStart", "session_id": "s", "cwd": str(cwd)}
    return str(run_trigger_hook("claude-code", payload, bridge_home=store.db_path.parent))


def test_scan_names_the_line_and_what_holds_now(
    store: MemoryStore, shop: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store.store(NS, decision(OLD))
    assert main(["scan"]) == 0
    assert "0 findings" in capsys.readouterr().out
    current = change(store)
    assert main(["scan", "--json", "--fail-on-findings"]) == 1
    (finding,) = json.loads(capsys.readouterr().out)["findings"]
    assert (finding["kind"], finding["file"], finding["line"]) == ("replaced_decision", "CLAUDE.md", 3)
    assert NEW in finding["detail"] and finding["current_id"] == current
    assert main(["scan"]) == 0
    output = capsys.readouterr().out
    assert "CLAUDE.md:3" in output and NEW in output and "already saved" in output
    assert (shop / "CLAUDE.md").read_text(encoding="utf-8") == RULES


def test_scan_still_works_without_a_store_or_with_a_broken_one(
    shop: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_DB_PATH", str(tmp_path / "bridge.db"))
    assert main(["scan"]) == 0
    assert not (tmp_path / "bridge.db").exists()
    (tmp_path / "bridge.db").write_text("not a database", encoding="utf-8")
    assert main(["scan"]) == 0
    captured = capsys.readouterr()
    assert "0 findings" in captured.out and "was not read" in captured.err
    assert main(["decisions", "import"]) == 0


def test_import_does_not_offer_a_rule_that_was_replaced(
    store: MemoryStore, shop: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["decisions", "import", "--yes"]) == 0
    saved = {item["content"].split("claim: ")[1].split("\n")[0]: item["id"] for item in store.browse(NS)["items"]}
    store.revise(saved["**API errors** return `{error: message}` JSON."], replacement_content=decision(NEW))
    capsys.readouterr()
    assert main(["decisions", "import"]) == 0
    output = capsys.readouterr().out
    assert "1. Merge feature branches" in output and "2." not in output
    assert "not offered" in output and "CLAUDE.md:3" in output and NEW in output
    assert main(["decisions", "import", "--yes", "--format", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert [item["claim"] for item in report["decisions"]] == ["Merge feature branches into develop."]
    assert [item["source"] for item in report["replaced"]] == ["CLAUDE.md:3"]


def test_a_session_starts_with_one_line_about_it(
    store: MemoryStore, shop: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (shop / "src").mkdir()
    assert "[amb-rules]" not in started(store, shop)
    change(store)
    notice = started(store, shop / "src")
    assert "[amb-rules]" in notice and "CLAUDE.md:3" in notice and NEW in notice
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_AUTHORITY_URL", "http://127.0.0.1:9/mcp")
    assert "[amb-rules]" not in started(store, shop)
    monkeypatch.delenv("AGENT_MEMORY_BRIDGE_AUTHORITY_URL")
    (shop / "CLAUDE.md").write_text(RULES.replace("`{error: message}` JSON", "RFC 9457 problem+json"), encoding="utf-8")
    assert "[amb-rules]" not in started(store, shop)


def test_only_a_whole_rule_or_sentence_counts(store: MemoryStore) -> None:
    change(store, "Use npm for installing dependencies.", "Use pnpm for installing dependencies.")
    stated = [
        "- use npm for installing dependencies",
        "1. Use npm for\n   installing dependencies.",
        "Node 22 is required. Use npm for installing dependencies. Ask before adding one.",
    ]
    for text in stated:
        assert lines(store, f"# Setup\n\n{text}\n") == [3], text
    others = [
        "- Do not use npm for installing dependencies.",
        "- Use npm for installing dependencies of the old app.",
        "- Use pnpm for installing dependencies.",
        "```\nUse npm for installing dependencies.\n```",
        "## No longer true\n\n- Use npm for installing dependencies.",
    ]
    for text in others:
        assert lines(store, f"# Setup\n\n{text}\n") == [], text


def test_chinese_rules_are_found_by_sentence(store: MemoryStore) -> None:
    change(store, "部署前先跑测试。", "部署前先跑冒烟测试。")
    assert lines(store, "- 周五不部署。部署前先跑测试。\n- 部署前先跑冒烟测试。\n") == [1]


def test_a_decision_that_was_made_again_holds(store: MemoryStore) -> None:
    current = change(store, "Use npm.", "Use pnpm.")
    back = store.revise(current, replacement_content=f"{decision('Use npm.')}\nnote: pnpm broke the image")
    with store._connect() as conn:
        assert {item.claim: item.current_id for item in replaced_decisions(conn, NS).values()} == {
            "Use pnpm.": back["successor_id"]
        }


def test_an_archived_copy_replaces_nothing_until_the_rule_changes(store: MemoryStore) -> None:
    kept = store.store(NS, decision("Use pnpm."))["id"]
    store.store(NS, decision("Use the pnpm."))
    assert consolidate(store.db_path, namespace=NS, apply=True, layer=2)["archived"]
    assert lines(store, "- Use the pnpm.\n") == []
    store.revise(kept, replacement_content=decision("Use bun."))
    assert lines(store, "- Use the pnpm.\n- Use pnpm.\n") == [1, 2]


def test_a_forgotten_or_foreign_decision_says_nothing(store: MemoryStore) -> None:
    current = change(store, "Use npm.", "Use pnpm.")
    store.store("project:other", decision("Use yarn."))
    assert lines(store, "- Use npm.\n- Use yarn.\n") == [1]
    store.forget(current)
    assert lines(store, "- Use npm.\n") == []


def test_a_decision_replaced_through_store_counts_too(store: MemoryStore) -> None:
    old = store.store(NS, decision("Use npm."))["id"]
    store.store(NS, f"{decision('Use pnpm.')}\nsupersedes: {old}")
    assert lines(store, "- Use npm.\n") == [1]
