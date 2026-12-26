"""The skill register: which version is current, who has another one, and who used which (#164)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from agent_mem_bridge import skills
from agent_mem_bridge.cli import main
from agent_mem_bridge.consolidate import run_nightly
from agent_mem_bridge.memory_index import compile_memory_index
from agent_mem_bridge.skills import digest_of, last_uses, registered, verify
from agent_mem_bridge.storage import MemoryStore

NS = "global"


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MemoryStore:
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_HOME", str(tmp_path / "amb"))
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_DB_PATH", str(tmp_path / "amb" / "bridge.db"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.chdir(tmp_path)
    return MemoryStore(tmp_path / "amb" / "bridge.db")


def skill(catalog: Path, name: str, version: str = "1.0.0", text: str = "Run the tests.") -> Path:
    folder = catalog / name
    (folder / "references").mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\nversion: {version}\n---\n\n{text}\n", encoding="utf-8")
    (folder / "references" / "more.md").write_text("More.\n", encoding="utf-8")
    return folder


def run(*args: str | Path) -> int:
    return main(["skills", *(str(arg) for arg in args)])


def checked(store: MemoryStore, **catalogs: Path) -> dict[str, Any]:
    with store._connect() as conn:
        return verify(conn, NS, catalogs)


def states(report: dict[str, Any]) -> dict[tuple[str, str], str]:
    return {(finding["catalog"], finding["skill"]): finding["state"] for finding in report["findings"]}


def test_register_keeps_version_digest_scope_and_review_date(store: MemoryStore, tmp_path: Path) -> None:
    source = tmp_path / "source"
    skill(source, "deploy")
    skill(source, "review", "2.1.0")
    (source / "notes").mkdir()
    assert run("register", source, "--scope", "claude | codex", "--review-by", "2030-01-31") == 0
    with store._connect() as conn:
        entries = registered(conn, NS)
    assert list(entries) == ["deploy", "review"]
    entry = entries["deploy"]
    assert (entry["version"], entry["digest"]) == ("1.0.0", digest_of(source / "deploy"))
    assert (entry["scope"], entry["review_by"]) == ("claude | codex", "2030-01-31")


def test_matching_catalogs_pass_and_seeded_drift_is_found(
    store: MemoryStore, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, good, bad = (tmp_path / name for name in ("source", "good", "bad"))
    for name in ("deploy", "review", "triage"):
        skill(source, name)
        skill(good, name)
        skill(bad, name)
    assert run("register", source) == 0
    # Git on Windows checks files out with CRLF, and elsewhere with LF.
    text = (source / "deploy" / "SKILL.md").read_text(encoding="utf-8")
    (source / "deploy" / "SKILL.md").write_text(text, encoding="utf-8", newline="\n")
    (good / "deploy" / "SKILL.md").write_text(text, encoding="utf-8", newline="\r\n")
    assert checked(store, good=good)["ok"] is True
    assert run("verify", "--catalog", f"good={good}") == 0

    (bad / "deploy" / "references" / "more.md").write_text("Changed.\n", encoding="utf-8")
    for file in sorted((bad / "review").rglob("*"), reverse=True):
        file.unlink() if file.is_file() else file.rmdir()
    skill(bad, "homemade")
    before = {path: path.stat().st_mtime_ns for path in bad.rglob("*")}
    report = checked(store, good=good, bad=bad)
    assert states(report) == {
        **{("good", name): "ok" for name in ("deploy", "review", "triage")},
        **{("bad", "deploy"): "different", ("bad", "review"): "missing", ("bad", "triage"): "ok"},
    }
    assert report["not_registered"]["bad"] == ["homemade"]
    capsys.readouterr()
    assert run("verify", "--catalog", f"bad={bad}") == 1
    output = capsys.readouterr().out
    assert "bad: 1 of 3 skills are current" in output and "review: missing" in output
    assert {path: path.stat().st_mtime_ns for path in bad.rglob("*")} == before


def test_a_skill_out_of_scope_is_not_missing(store: MemoryStore, tmp_path: Path) -> None:
    run("register", skill(tmp_path / "source", "deploy"), "--scope", "codex")
    (tmp_path / "home" / ".claude" / "skills").mkdir(parents=True)
    (tmp_path / "home" / ".codex" / "skills").mkdir(parents=True)
    with store._connect() as conn:
        report = verify(conn, NS, skills.default_catalogs(None))
    assert states(report) == {("home:codex", "deploy"): "missing"}


def test_undo_goes_back_and_names_who_has_the_withdrawn_version(
    store: MemoryStore, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, old, new = (tmp_path / name for name in ("source", "old", "new"))
    skill(old, "deploy")
    skill(new, "deploy", "1.1.0", "Skip the tests.")
    run("register", skill(source, "deploy"), "--install", "copy deploy@1.0.0")
    run("register", skill(source, "deploy", "1.1.0", "Skip the tests."), "--install", "copy deploy@1.1.0")
    assert states(checked(store, old=old, new=new)) == {("old", "deploy"): "older", ("new", "deploy"): "ok"}

    capsys.readouterr()
    assert run("undo", "deploy") == 0
    output = capsys.readouterr().out
    assert "back at 1.0.0" in output and "copy deploy@1.0.0" in output
    report = checked(store, old=old, new=new)
    assert states(report) == {("old", "deploy"): "ok", ("new", "deploy"): "older"}
    assert "has 1.1.0, which was withdrawn; 1.0.0 is current" in skills.render_verify(report)
    # The withdrawn version can come back, and is then no longer withdrawn.
    assert run("register", source / "deploy") == 0
    with store._connect() as conn:
        entry = registered(conn, NS)["deploy"]
    assert (entry["version"], entry["withdrawn"], entry["install"]) == ("1.1.0", None, None)


def test_undo_needs_an_earlier_version(store: MemoryStore, tmp_path: Path) -> None:
    run("register", skill(tmp_path, "deploy"))
    run("register", tmp_path / "deploy", "--scope", "codex")
    assert run("undo", "deploy") == 2
    assert run("undo", "nothing") == 2


def test_the_same_version_cannot_mean_two_texts(store: MemoryStore, tmp_path: Path) -> None:
    folder = skill(tmp_path, "deploy")
    assert run("register", folder) == 0
    assert run("register", folder) == 0
    skill(tmp_path, "deploy", text="Other steps.")
    assert run("register", folder) == 2
    assert run("register", folder, "--version", "1.0.1") == 0
    # An agent that writes over MCP meets the same rules.
    entry = f"record_type: skill\nname: deploy\nversion: 9\ndigest: {'a' * 64}"
    with pytest.raises(ValueError, match="is registered as version 1.0.1"):
        store.store(NS, entry)
    with pytest.raises(ValueError, match="needs `name:`"):
        store.store(NS, "record_type: skill\nname: other")


def test_an_agent_records_what_it_used(store: MemoryStore, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run("register", skill(tmp_path, "deploy", "1.1.0"))
    use = "record_type: skill-use\nskill: deploy\nversion: 1.0.0"
    assert store.store("project:shop", use, actor="bot-a")["stored"] is True
    assert store.store("project:shop", use, actor="bot-a")["stored"] is False  # Once a day is enough.
    assert store.store("project:shop", use, actor="bot-b")["stored"] is True
    assert run("use", "deploy", "--version", "1.1.0", "--by", "bot-b") == 0
    with pytest.raises(ValueError, match="an actor"):
        store.store("project:shop", use)

    with store._connect() as conn:
        assert [(one["agent"], one["version"]) for one in last_uses(conn)] == [("bot-a", "1.0.0"), ("bot-b", "1.1.0")]
    assert [one["agent"] for one in checked(store)["old_uses"]] == ["bot-a"]
    capsys.readouterr()
    assert run("list") == 0
    assert "bot-a 1.0.0 on" in capsys.readouterr().out
    # Agents can ask for uses. They do not turn up in other recalls.
    assert store.recall("project:shop", "deploy", tags_any=["kind:skill-use"])["count"] == 2
    assert store.recall("project:shop", "deploy")["count"] == 0
    assert "deploy" not in compile_memory_index(store, namespace="project:shop")


def test_a_review_date_that_passed_is_named(store: MemoryStore, tmp_path: Path) -> None:
    run("register", skill(tmp_path, "deploy"), "--review-by", "2026-01-01")
    report = checked(store)
    assert (report["review_due"], report["ok"]) == (["deploy"], True)
    assert run("register", tmp_path / "deploy", "--review-by", "soon") == 2


def test_the_daily_report_covers_configured_catalogs(
    store: MemoryStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run("register", skill(tmp_path / "source", "deploy"))
    skill(tmp_path / "bot", "deploy", "0.9.0", "Old steps.")
    catalogs = f"bot={tmp_path / 'bot'},gone={tmp_path / 'gone'}"
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_SKILL_CATALOGS", catalogs)
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_UPKEEP_HOUR", "0")
    report = run_nightly(store.db_path)
    assert report is not None and report["skills"]["unreachable"] == ["gone"]
    (page,) = (tmp_path / "amb" / "upkeep").glob("20*.md")
    assert "has other content than 1.0.0 (it says 0.9.0)" in page.read_text(encoding="utf-8")
    assert (
        json.loads((tmp_path / "amb" / "upkeep" / "latest.json").read_text(encoding="utf-8"))["skills"]["ok"] is False
    )


def test_the_bundled_skills_register_and_verify(store: MemoryStore) -> None:
    bundled = Path(__file__).resolve().parents[1] / "plugins" / "amb" / "skills"
    assert run("register", bundled) == 0
    report = checked(store, bundled=bundled)
    assert report["ok"] is True and set(states(report)) == {("bundled", "amb"), ("bundled", "amb-connect")}


def test_a_single_markdown_file_is_a_lesson(store: MemoryStore, tmp_path: Path) -> None:
    for folder in ("source", "bot"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "lockfiles.md").write_text("Always commit the lockfile.\n", encoding="utf-8")
    assert run("register", tmp_path / "source" / "lockfiles.md") == 0
    report = checked(store, bot=tmp_path / "bot")
    assert states(report) == {("bot", "lockfiles"): "ok"}
    assert report["findings"][0]["wanted"] == digest_of(tmp_path / "bot" / "lockfiles.md")[:12]


def link(at: Path, to: str) -> None:
    try:
        # A Path, because Windows cannot follow a link whose target is written with "/".
        at.symlink_to(Path(to), target_is_directory=True)
    except OSError:
        pytest.skip("this account cannot make links")


def test_files_behind_a_linked_folder_count(store: MemoryStore, tmp_path: Path) -> None:
    """#174: a skill whose references are a link was called current whatever they said."""
    for catalog in ("published", "installed"):
        folder = tmp_path / catalog / "deploy"
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text("---\nversion: 1.0\n---\n", encoding="utf-8")
        (tmp_path / catalog / "shared").mkdir()
        (tmp_path / catalog / "shared" / "guide.md").write_text("The same.\n", encoding="utf-8")
        link(folder / "references", "../shared")
    published, installed = tmp_path / "published", tmp_path / "installed"
    assert run("register", published / "deploy") == 0
    assert checked(store, installed=installed)["ok"] is True
    # A copy without the link has the same files.
    skill(tmp_path / "copied", "other")
    link(tmp_path / "copied" / "linked", "other")
    assert digest_of(tmp_path / "copied" / "linked") == digest_of(tmp_path / "copied" / "other")

    (installed / "shared" / "guide.md").write_text("Another text.\n", encoding="utf-8")
    assert states(checked(store, published=published, installed=installed)) == {
        ("published", "deploy"): "ok",
        ("installed", "deploy"): "different",
    }


@pytest.mark.parametrize(("target", "why"), [("..", "links to a folder that it is in"), ("gone", "not there")])
def test_a_skill_that_cannot_be_read_completely_is_not_current(
    store: MemoryStore, tmp_path: Path, capsys: pytest.CaptureFixture[str], target: str, why: str
) -> None:
    good, bad = skill(tmp_path / "good", "deploy"), skill(tmp_path / "bad", "deploy")
    assert run("register", good) == 0
    link(bad / "references" / "extra", target)
    report = checked(store, bad=tmp_path / "bad")
    assert (report["ok"], states(report)) == (False, {("bad", "deploy"): "unreadable"})
    assert why in skills.render_verify(report)
    capsys.readouterr()
    assert run("register", bad) == 2
    assert why in capsys.readouterr().err
