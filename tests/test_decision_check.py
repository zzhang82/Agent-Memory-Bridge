from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from agent_mem_bridge.cli import main
from agent_mem_bridge.decision_check import (
    EMPTY_REPORT_MARKER,
    REPORT_MARKER,
    Decision,
    FileChange,
    check_changes,
    current_decisions,
    parse_decisions_file,
    parse_name_status,
    path_matches,
    render_decisions_file,
)
from agent_mem_bridge.storage import MemoryStore

PNPM = (
    "record_type: decision\n"
    "claim: Use pnpm, not npm.\n"
    "reason: Lockfile drift broke CI twice.\n"
    "applies_to: package.json\n"
    "forbids: package-lock.json | yarn.lock"
)
ERRORS = (
    "record_type: decision\n"
    "claim: API errors use our {code, message} JSON shape.\n"
    "reason: Mobile app v1 only parses that shape.\n"
    "applies_to: src/api/**"
)


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_HOME", str(tmp_path / "home"))
    return tmp_path


@pytest.mark.parametrize(
    ("pattern", "path", "expected"),
    [
        ("package-lock.json", "package-lock.json", True),
        ("package-lock.json", "web/package-lock.json", True),
        ("*.lock", "deep/yarn.lock", True),
        ("src/api/**", "src/api/v2/errors.ts", True),
        ("src/api/**", "src/apiary/x.ts", False),
        ("/src/api/", "src/api/errors.ts", True),
        ("docs/", "src/docs/x.md", False),
        ("Makefile", "makefile", False),
    ],
)
def test_path_matches_like_gitignore(pattern: str, path: str, expected: bool) -> None:
    assert path_matches(pattern, path) is expected


def test_parse_name_status_splits_renames() -> None:
    changes = parse_name_status("M\tsrc/a.py\nR087\told.py\tnew.py\nA\tb.py\nT\tlink\n\n")

    assert changes == [
        FileChange("M", "src/a.py"),
        FileChange("D", "old.py"),
        FileChange("R", "new.py"),
        FileChange("A", "b.py"),
        FileChange("M", "link"),
    ]


def test_export_keeps_only_live_current_decisions_and_round_trips(home: Path) -> None:
    store = MemoryStore.from_env()
    old = store.store("project:shop", PNPM.replace("pnpm, not npm", "yarn, not npm"), title="old")
    store.revise(old["id"], replacement_content=PNPM, reason="Moved to pnpm.")
    store.store("project:shop", ERRORS, title="errors")
    store.store("project:shop", "record_type: gotcha\nclaim: Port 5432 is taken on CI.", title="gotcha")
    store.store("project:other", ERRORS, title="other namespace")

    decisions = current_decisions(store, "project:shop")

    assert [d.claim for d in decisions] == [
        "Use pnpm, not npm.",
        "API errors use our {code, message} JSON shape.",
    ]
    pnpm = next(d for d in decisions if d.claim.startswith("Use pnpm"))
    assert pnpm.forbids == ("package-lock.json", "yarn.lock")
    assert pnpm.applies_to == ("package.json",)
    assert parse_decisions_file(render_decisions_file(decisions, "project:shop")) == decisions


def test_check_reports_conflicts_before_reminders() -> None:
    pnpm = Decision(claim="Use pnpm.", reason="Lockfile drift.", applies_to=("package.json",), forbids=("*.lock",))
    errors = Decision(claim="Error shape.", reason="Mobile v1.", applies_to=("src/api/**",))
    unrelated = Decision(claim="No network in tests.", reason="Flakes.")

    report = check_changes(
        [pnpm, errors, unrelated],
        [
            FileChange("A", "yarn.lock"),
            FileChange("M", "package.json"),
            FileChange("D", "src/api/old.ts"),
            FileChange("M", "src/api/errors.ts"),
            FileChange("M", "README.md"),
        ],
    )

    assert report["decisions_checked"] == 3
    assert report["files_changed"] == 5
    [conflict] = report["conflicts"]
    assert conflict["decision"]["claim"] == "Use pnpm."
    assert conflict["changes"] == [{"status": "A", "path": "yarn.lock"}]
    [reminder] = report["reminders"]
    assert reminder["decision"]["claim"] == "Error shape."
    assert reminder["paths"] == ["src/api/errors.ts", "src/api/old.ts"]


def test_deleting_a_forbidden_file_is_not_a_conflict() -> None:
    pnpm = Decision(claim="Use pnpm.", reason="", forbids=("package-lock.json",))

    report = check_changes([pnpm], [FileChange("D", "package-lock.json")])

    assert report["conflicts"] == [] and report["reminders"] == []


def test_export_then_check_against_a_git_branch(home: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    root = home / "shop"
    (root / "src" / "api").mkdir(parents=True)
    (root / "src" / "api" / "errors.ts").write_text("x\n", encoding="utf-8")
    _git(home, "init", "-q", "-b", "main", str(root))
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test")
    monkeypatch.chdir(root)

    store = MemoryStore.from_env()
    store.store("project:shop", PNPM, title="pnpm")
    store.store("project:shop", ERRORS, title="errors")

    assert main(["decisions", "export"]) == 0
    assert "Wrote 2 decisions from project:shop to .amb/decisions.md" in capsys.readouterr().out
    exported = (root / ".amb" / "decisions.md").read_text(encoding="utf-8")
    assert "## Use pnpm, not npm." in exported
    assert "- forbids: package-lock.json | yarn.lock" in exported

    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "init")
    _git(root, "checkout", "-qb", "feature")
    (root / "package-lock.json").write_text("{}\n", encoding="utf-8")
    (root / "src" / "api" / "errors.ts").write_text("y\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "change")

    assert main(["decisions", "check", "--base", "main"]) == 0
    out = capsys.readouterr().out
    assert out.startswith(REPORT_MARKER)
    assert "This change adds `package-lock.json`, but a decision forbids it:" in out
    assert "> Why: Lockfile drift broke CI twice." in out
    assert "- Applies to `src/api/errors.ts`:" in out

    assert main(["decisions", "check", "--base", "main", "--fail-on-conflict"]) == 1
    capsys.readouterr()

    assert main(["decisions", "check", "--base", "main", "--format", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["schema"] == "memory.decision_check.v1"
    assert len(report["conflicts"]) == 1


def test_check_from_changes_file_with_nothing_to_report(home: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    monkeypatch.chdir(home)
    decisions_file = home / "decisions.md"
    decisions_file.write_text(
        render_decisions_file([Decision(claim="Use pnpm.", reason="", forbids=("package-lock.json",))], "project:x"),
        encoding="utf-8",
    )
    changes = home / "changes.txt"
    changes.write_text("M\tREADME.md\n", encoding="utf-8")

    assert main(["decisions", "check", "--file", str(decisions_file), "--changes", str(changes)]) == 0
    out = capsys.readouterr().out
    assert EMPTY_REPORT_MARKER in out
    assert "No recorded decision applies to the 1 changed file(s) (1 decisions checked)." in out


def test_check_explains_a_missing_decisions_file(home: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    monkeypatch.chdir(home)

    assert main(["decisions", "check", "--changes", "-"]) == 2
    assert "run `agent-memory-bridge decisions export` and commit it" in capsys.readouterr().err


def test_check_reports_a_bad_base_ref(home: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    root = home / "repo"
    _git(home, "init", "-q", str(root))
    monkeypatch.chdir(root)
    (root / ".amb").mkdir()
    (root / ".amb" / "decisions.md").write_text("# Project decisions\n", encoding="utf-8")

    assert main(["decisions", "check", "--base", "no-such-ref"]) == 2
    assert "agent-memory-bridge decisions:" in capsys.readouterr().err


def test_github_action_uses_the_cli_markers_and_flags() -> None:
    action = (Path(__file__).resolve().parents[1] / "action.yml").read_text(encoding="utf-8")

    assert REPORT_MARKER in action
    assert EMPTY_REPORT_MARKER.removeprefix("<!-- ").removesuffix(" -->") in action
    assert "decisions check --file" in action and "--changes" in action and "--fail-on-conflict" in action
