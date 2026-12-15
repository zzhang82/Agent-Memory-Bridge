from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from agent_mem_bridge.cli import main
from agent_mem_bridge.decision_import import extract_decisions, find_source_files, parse_selection
from agent_mem_bridge.storage import MemoryStore
from agent_mem_bridge.structured_record import parse_structured_content

CLAUDE_MD = """\
# My App

Intro paragraph, not a rule.

## Tooling
- Use pnpm, not npm; lockfile drift broke CI twice.
- [Docs](https://example.com)
- `make`
- Steps:
  - Run the migrations before seeding test data.

```bash
- a bullet inside a code fence is not a rule
```

## Project decisions (Agent Memory Bridge)
- Before starting a task, call `recall` with this project's namespace.
### Nested under the AMB section
- This line belongs to the AMB snippet and is skipped.

## API
1. API errors use our custom {code, message} JSON shape.

<!-- AMB-TRIGGERS:START -->
## Agent Memory Bridge (AMB) Trigger Rules
1. **Start of a task**: call recall on the namespace first.
<!-- AMB-TRIGGERS:END -->
"""

NYGARD_ADR = """\
# ADR-0001: Use Postgres for storage

## Status

Accepted

## Context

We need transactions across orders and payments.
The team already runs Postgres.

## Decision

We will use Postgres 16 as the only database.

## Consequences

More ops work.
"""

SUPERSEDED_ADR = """\
# 2. Use Mongo

## Status

Superseded by ADR-0001

## Decision

Use Mongo for everything.
"""

MADR = """\
---
status: accepted
---
# Choose a queue

## Context and Problem Statement

Jobs pile up during peak hours.

## Decision Drivers

* cost of running another service

## Decision Outcome

Chosen option: "Redis Streams", because we already run Redis.
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "Checkout App"
    adr_dir = root / "docs" / "adr"
    adr_dir.mkdir(parents=True)
    (root / "CLAUDE.md").write_text(CLAUDE_MD, encoding="utf-8")
    (root / "AGENTS.md").write_text(
        "- Use pnpm, not npm; lockfile drift broke CI twice.\n- Never commit generated files under dist/.\n",
        encoding="utf-8",
    )
    (adr_dir / "0001-use-postgres.md").write_text(NYGARD_ADR, encoding="utf-8")
    (adr_dir / "0002-use-mongo.md").write_text(SUPERSEDED_ADR, encoding="utf-8")
    (adr_dir / "0003-queue.md").write_text(MADR, encoding="utf-8")
    (adr_dir / "README.md").write_text("# ADRs\n\n- Index of decisions, not a decision itself.\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    monkeypatch.chdir(root)
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_HOME", str(tmp_path / "home"))
    return root


def test_rules_file_keeps_project_rules_and_skips_amb_snippets(project: Path) -> None:
    decisions = extract_decisions(project / "CLAUDE.md", project)

    assert [d.claim for d in decisions] == [
        "Use pnpm, not npm; lockfile drift broke CI twice.",
        "Run the migrations before seeding test data.",
        "API errors use our custom {code, message} JSON shape.",
    ]
    first = decisions[0]
    assert first.source == "CLAUDE.md:6"
    assert first.reason == "Written in CLAUDE.md under “Tooling”."


def test_adrs_give_one_decision_with_context_as_reason(project: Path) -> None:
    adr_dir = project / "docs" / "adr"

    [postgres] = extract_decisions(adr_dir / "0001-use-postgres.md", project)
    assert postgres.claim == "We will use Postgres 16 as the only database."
    assert postgres.reason == "We need transactions across orders and payments. The team already runs Postgres."
    assert postgres.source == "docs/adr/0001-use-postgres.md:14"

    assert extract_decisions(adr_dir / "0002-use-mongo.md", project) == []

    [queue] = extract_decisions(adr_dir / "0003-queue.md", project)
    assert queue.claim == 'Chosen option: "Redis Streams", because we already run Redis.'
    assert queue.reason == "Jobs pile up during peak hours."


def test_adr_without_decision_text_falls_back_to_its_title(tmp_path: Path) -> None:
    adr = tmp_path / "0004-api-versioning.md"
    adr.write_text("# ADR-4: Version the API in the URL path\n\n## Decision\n\n## Context\n\nClients cache.\n")

    [decision] = extract_decisions(adr, tmp_path)

    assert decision.claim == "Version the API in the URL path"
    assert decision.reason == "Clients cache."


def test_find_source_files_skips_adr_index(project: Path) -> None:
    names = [path.relative_to(project).as_posix() for path in find_source_files(project)]

    assert names == [
        "CLAUDE.md",
        "AGENTS.md",
        "docs/adr/0001-use-postgres.md",
        "docs/adr/0002-use-mongo.md",
        "docs/adr/0003-queue.md",
    ]


def test_parse_selection_reads_ranges_and_rejects_bad_numbers() -> None:
    assert parse_selection("1, 3,5-6", 6) == [0, 2, 4, 5]
    assert parse_selection("2,2", 3) == [1]
    for bad in ("0", "7", "2-1", "a", ""):
        with pytest.raises(ValueError):
            parse_selection(bad, 6)


def test_preview_saves_nothing_and_numbers_each_rule(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["decisions", "import"]) == 0
    out = capsys.readouterr().out

    assert "Found 6 rules" in out
    assert "Nothing is saved yet." in out
    assert "1. Use pnpm, not npm; lockfile drift broke CI twice.  (CLAUDE.md:6)" in out
    # The AGENTS.md copy of the pnpm rule is shown once.
    assert out.count("Use pnpm") == 1
    assert "project:checkout-app" in out
    assert not (project.parent / "home").exists()


def test_only_saves_picked_rules_as_decisions_and_rerun_is_idempotent(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["decisions", "import", "--only", "1,5", "--format", "json"]) == 0
    first = json.loads(capsys.readouterr().out)
    assert first["namespace"] == "project:checkout-app"
    assert [item["number"] for item in first["saved"]] == [1, 5]
    assert first["already_saved"] == []

    store = MemoryStore.from_env()
    rows = store.browse(namespace="project:checkout-app", limit=10)["items"]
    assert len(rows) == 2
    records = {parse_structured_content(row["content"]).first("claim"): row for row in rows}
    postgres = records["We will use Postgres 16 as the only database."]
    record = parse_structured_content(postgres["content"])
    assert record.first("record_type") == "decision"
    assert record.values("evidence_refs") == ("docs/adr/0001-use-postgres.md:14",)
    assert "imported" in postgres["tags"]

    assert main(["decisions", "import", "--yes"]) == 0
    out = capsys.readouterr().out
    assert "Saved 4 decisions to project:checkout-app. 2 were already there." in out
    assert len(store.browse(namespace="project:checkout-app", limit=10)["items"]) == 6


def test_explicit_paths_and_namespace(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["decisions", "import", "docs/adr", "--namespace", "Project:Payments", "--format", "json"]) == 0
    report = json.loads(capsys.readouterr().out)

    assert report["namespace"] == "project:payments"
    assert report["rerun"] == "agent-memory-bridge decisions import docs/adr --namespace project:payments"
    assert [d["number"] for d in report["decisions"]] == [1, 2]


def test_bad_input_fails_without_saving(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["decisions", "import", "--only", "99"]) == 2
    assert "outside 1-6" in capsys.readouterr().err
    assert main(["decisions", "import", "missing.md"]) == 2
    assert "file not found: missing.md" in capsys.readouterr().err
    assert not (project.parent / "home").exists()


def test_empty_folder_explains_what_it_looks_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_HOME", str(tmp_path / "home"))

    assert main(["decisions", "import"]) == 0
    assert "No CLAUDE.md, AGENTS.md or ADR folder" in capsys.readouterr().out
