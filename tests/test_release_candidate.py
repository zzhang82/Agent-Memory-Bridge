from __future__ import annotations

import re
import shutil
import tomllib
from pathlib import Path

import agent_mem_bridge.release_contract as release_contract
from agent_mem_bridge.current_release_contract import run_current_source_release_contract_check
from agent_mem_bridge.mcp_boundary import PUBLIC_TOOL_ORDER, PUBLIC_TOOL_SCHEMA_SHA256
from agent_mem_bridge.schema import CURRENT_SCHEMA_VERSION

ROOT = Path(__file__).resolve().parents[1]
CURRENT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
PUBLIC_TOOL_DIGEST = "ebdd210df03076f92628db9ecdb8cb5e8e2f75f9cdb1f7aa56b70498c8870779"
# The frozen v0.35.0 contract records the digest as computed then, with schema titles included.
V035_TOOL_DIGEST = "24c5c52321d61b4b6f647c0d74e2d8304ca68716c403e08a274e9badfd8dc9f8"


def _copy_release_authorities(destination: Path) -> Path:
    """Copy only the authorities used by the current-source identity check."""

    (destination / "docs").mkdir()
    shutil.copy2(ROOT / "pyproject.toml", destination / "pyproject.toml")
    shutil.copy2(ROOT / "docs" / "PRODUCTION-STATUS.md", destination / "docs" / "PRODUCTION-STATUS.md")
    version = tomllib.loads((destination / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    shutil.copy2(ROOT / "docs" / f"v{version}-announcement.md", destination / "docs" / f"v{version}-announcement.md")
    return destination


def test_current_source_contract_ignores_readme_presentation(tmp_path: Path, monkeypatch) -> None:
    """README copy and heading changes are presentation, not release authority."""

    root = _copy_release_authorities(tmp_path)
    monkeypatch.setattr(
        release_contract, "run_release_contract_check", lambda *_args, **_kwargs: {"checks": [], "ok": True}
    )
    (root / "README.md").write_text("# A different headline\n\n## Start here\n", encoding="utf-8")

    report = run_current_source_release_contract_check(root)

    assert report["ok"] is True
    assert not any(
        check["name"]
        in {
            "pyproject_version_matches_readmes",
            "public_mcp_tool_count_matches_server_surface",
        }
        for check in report["checks"]
    )


def test_current_source_contract_rejects_version_identity_drift(tmp_path: Path, monkeypatch) -> None:
    root = _copy_release_authorities(tmp_path)
    monkeypatch.setattr(
        release_contract, "run_release_contract_check", lambda *_args, **_kwargs: {"checks": [], "ok": True}
    )
    status = root / "docs" / "PRODUCTION-STATUS.md"
    status.write_text(status.read_text(encoding="utf-8").replace(f"`{CURRENT}`", "`0.33.1`", 1), encoding="utf-8")

    report = run_current_source_release_contract_check(root)

    assert report["ok"] is False
    assert any(
        check["name"] == "current_source_identity_matches_status_and_announcement" and not check["ok"]
        for check in report["checks"]
    )


def test_current_source_contract_rejects_automatic_learning_claim_drift(tmp_path: Path, monkeypatch) -> None:
    root = _copy_release_authorities(tmp_path)
    monkeypatch.setattr(
        release_contract, "run_release_contract_check", lambda *_args, **_kwargs: {"checks": [], "ok": True}
    )
    announcement = root / "docs" / f"v{CURRENT}-announcement.md"
    announcement.write_text(
        announcement.read_text(encoding="utf-8").replace("no automatic learning", "automatic learning enabled"),
        encoding="utf-8",
    )

    report = run_current_source_release_contract_check(root)

    assert report["ok"] is False
    assert any(
        check["name"] == "current_source_release_notes_match_package_version" and not check["ok"]
        for check in report["checks"]
    )


def test_readmes_use_v0381_release_identity() -> None:
    import json

    english = (ROOT / "README.md").read_text(encoding="utf-8")
    chinese = (ROOT / "README.zh-CN.md").read_text(encoding="utf-8")
    server_json = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    assert CURRENT == "0.45.2"
    assert f"Current package/source version: `{CURRENT}`." in english
    assert f"当前包/源码版本：`{CURRENT}`。" in chinese
    assert f"agent-memory-bridge=={CURRENT}" in english
    assert f"agent-memory-bridge=={CURRENT}" in chinese
    assert "unreleased v0.34" not in english.casefold()
    assert "尚未发布的 **v0.34" not in chinese
    assert "release candidate" not in english.casefold()
    assert "发布候选版本" not in chinese
    assert "<venv-python> -m pip install -e ." in english
    assert "<venv-python> -m pip install -e ." in chinese
    assert "mcp-name: io.github.zzhang82/agent-memory-bridge" in english
    assert "mcp-name: io.github.zzhang82/agent-memory-bridge" in chinese
    assert server_json["version"] == CURRENT
    assert server_json["packages"][0]["version"] == CURRENT
    assert len(server_json["description"]) <= 100  # MCP Registry server.json maxLength


def test_readme_links_work_on_pypi() -> None:
    """PyPI shows README.md without the repository, so a relative link there is a 404."""

    # Inline links (with or without a title), reference definitions, and HTML in either quote style.
    link_pattern = re.compile(
        r"\]\(\s*<?([^)\s>]+)|^ {0,3}\[[^\]]+\]:\s*<?([^\s>]+)|\b(?:href|src)\s*=\s*[\"']([^\"']+)", re.MULTILINE
    )

    def prose(name: str) -> str:
        return re.sub(r"^(`{3,}).*?^\1", "", (ROOT / name).read_text(encoding="utf-8"), flags=re.MULTILINE | re.DOTALL)

    def anchors(name: str) -> set[str]:
        headings = re.findall(r"^#+ +(.+?) *$", prose(name), flags=re.MULTILINE)
        return {re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-") for heading in headings}

    assert link_pattern.findall("[a](b.md \"t\")\n[c]: d.md\n<a href='e.md'>") == [
        ("b.md", "", ""),
        ("", "d.md", ""),
        ("", "", "e.md"),
    ]
    links = ["".join(match) for match in link_pattern.findall(prose("README.md"))]
    assert [link for link in links if not link.startswith(("https://", "#"))] == []
    repository = "https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/"
    targets = [link.removeprefix(repository) for link in links if link.startswith((repository, "#"))]
    assert len(targets) > 20
    for target in targets:
        name, _, anchor = target.partition("#")
        assert (ROOT / (name or "README.md")).is_file(), target
        assert not anchor or anchor in anchors(name or "README.md"), target


def test_current_package_and_source_docs_use_published_identity() -> None:
    package_version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    status = (ROOT / "docs" / "PRODUCTION-STATUS.md").read_text(encoding="utf-8")
    announcement = (ROOT / f"docs/v{package_version}-announcement.md").read_text(encoding="utf-8")
    assert package_version == CURRENT
    assert f"| Package/source version | `{package_version}` |" in status
    assert "GitHub Releases" in status
    assert f"agent-memory-bridge=={package_version}" in announcement
    assert "schema remains v12" in announcement
    assert "13 public MCP tools by default" in announcement
    assert "no MCP tool #18" in announcement
    assert "no automatic learning" in announcement
    contract = (ROOT / "docs/evidence/v0.35.0-lifecycle/CONTRACT.md").read_text(encoding="utf-8")
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "v0.45.2 — Supersedes and Contradicts Inside One Namespace" in announcement
    assert "v0.45.2 — Supersedes and Contradicts Inside One Namespace" in changelog
    assert "v0.45.2 source/release line" in changelog
    assert "ghcr.io/zzhang82/agent-memory-bridge:0.45.2" in announcement
    assert "v0.45.1 — New README and Install Guides" in announcement
    assert "v0.45.1 — New README and Install Guides" in changelog
    assert "v0.45.1 source/release line" in changelog
    assert "v0.45.0 — Memory Upkeep, Open Items and Postmortems" in changelog
    assert "v0.45.0 source/release line" in changelog
    assert "v0.44.1 — First-Run Fixes and Worktrees" in changelog
    assert "v0.44.1 source/release line" in changelog
    assert "v0.44.0 — Bundled Skills and One Default Namespace" in changelog
    assert "v0.44.0 source/release line" in changelog
    assert "v0.42.0 — Store Without Asking, Smaller Tool Surface" in changelog
    assert "v0.42.0 source/release line" in changelog
    assert "v0.41.0 — Decision Import and Pull Request Decision Check" in changelog
    assert "v0.41.0 source/release line" in changelog
    assert "v0.40.0 — Claude Code Plugin, OpenCode Triggers, and uvx-Safe Connect" in changelog
    assert "v0.40.0 source/release line" in changelog
    assert "v0.39.1 — Connector, Trigger, and Operator CLI Fixes" in changelog
    assert "v0.39.1 source/release line" in changelog
    assert "v0.39.0 — Plain-Words Pass, Verified Client Connectors, and Per-Client Triggers" in changelog
    assert "v0.39.0 source/release line" in changelog
    assert "v0.38.10 — Session Index Compiler and Operator Log Audit" in changelog
    assert "v0.38.10 source/release line" in changelog
    assert "v0.38.9 — Reviewable Offline Memory Audit and Windows WAL Checkpoint Stability" in changelog
    assert "v0.38.9 source/release line" in changelog
    assert "v0.38.8 — Live Repo Claim Drift, Remote Operator Memory CLI, and Hero Walkthrough" in changelog
    assert "v0.38.8 source/release line" in changelog
    assert "v0.38.7 — Operator Memory CLI" in changelog
    assert "v0.38.7 source/release line" in changelog
    assert "v0.38.6 — First-Run Bound Namespace Default, Lock File Permissions, and Documentation Polish" in changelog
    assert "v0.38.6 source/release line" in changelog
    assert "v0.38.5 — First-Install Polish, Doctor Summary, and Record-Shape Guidance" in changelog
    assert "v0.38.5 source/release line" in changelog
    assert "v0.38.4 — Gateway Memory Ownership" in changelog
    assert "v0.38.4 source/release line" in changelog
    assert "v0.38.3 — Recall Lifecycle, Recheck Confirmation, and Record-Type Scope" in changelog
    assert "v0.38.3 source/release line" in changelog
    assert "v0.38.2 — Gateway Contract Wording" in changelog
    assert "v0.38.2 source/release line" in changelog
    assert "v0.38.1 — Documentation Accuracy and Evidence Hygiene" in changelog
    assert "v0.38.1 source/release line" in changelog
    assert "v0.38.0 — Optional HTTP gateway: per-client tokens, roles and audit logging" in changelog
    assert "v0.38.0 source/release line" in changelog
    assert "v0.37.0 — Documentation Stabilization & Adoption Simplification" in changelog
    assert "v0.37.0 source/release line" in changelog
    assert "v0.36.1 — Structure Over Prose & Memory Hygiene" in changelog
    assert "v0.36.1 source/release line" in changelog
    assert "v0.36.0 — Core Boundary Cleanup" in changelog
    assert "v0.36.0 source/release line" in changelog
    assert "Codex CLI 0.160.0" in contract
    assert "gpt-6-luna" in contract
    assert "10 PASS / 0 FAIL / 0 INCONCLUSIVE" in contract
    assert "codex-repo-read-v1" in contract
    assert "codex-cohort-v1" in contract
    assert V035_TOOL_DIGEST in contract
    assert "NOT_RUN" in contract
    assert "release merge SHA" in contract


_HISTORICAL_HOST_ADOPTION_REPORTS = (
    "latest-v0.19-adoption-proof-report.json",
    "latest-v0.20-clean-room-proof-report.json",
)


def test_current_source_gate_does_not_read_historical_host_adoption_reports(monkeypatch) -> None:
    """The canonical current-source gate must not open v0.19 or v0.20 host proofs."""

    read_names: list[str] = []
    original_read_text = Path.read_text

    def spy(self: Path, *args, **kwargs) -> str:
        read_names.append(self.name)
        return original_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", spy)
    counts = release_contract.extract_current_test_counts(
        (ROOT / "docs" / "PRODUCTION-STATUS.md").read_text(encoding="utf-8")
    )
    assert len(counts) == 1
    report = run_current_source_release_contract_check(ROOT, test_count_provider=lambda _root: counts[0])

    failed = [check["name"] for check in report["checks"] if not check["ok"]]
    assert report["ok"], failed
    assert set(_HISTORICAL_HOST_ADOPTION_REPORTS).isdisjoint(read_names)
    assert "v020_proof_version_matches_pyproject" not in {check["name"] for check in report["checks"]}


def test_historical_host_adoption_validator_fails_closed_without_its_reports(tmp_path: Path) -> None:
    """Historical proof checking remains available and is not a current Core gate."""

    present = release_contract.run_historical_host_adoption_proof_check(ROOT)
    assert present["historical_only"] is True
    assert present["required_by_current_core_gate"] is False
    assert present["ok"] is True

    missing = release_contract.run_historical_host_adoption_proof_check(tmp_path)
    assert missing["required_by_current_core_gate"] is False
    assert missing["ok"] is False
    assert set(_HISTORICAL_HOST_ADOPTION_REPORTS) <= {item["field"] for item in missing["mismatches"]}


def test_install_guides_use_publication_invariant_routes() -> None:
    for name in ("INSTALL_FOR_AGENTS.md", "llms-install.md", "docs/INTEGRATIONS.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "0.30.0" in text
        assert "GitHub Releases" in text
        assert "https://github.com/zzhang82/Agent-Memory-Bridge/archive/refs/tags/v0.30.0.zip" in text
        assert CURRENT in text
    assert "v0.27.0" in (ROOT / "INSTALL_FOR_AGENTS.md").read_text(encoding="utf-8")


def test_current_docs_record_published_source_without_hypothetical_wording() -> None:
    docs = (
        "INSTALL_FOR_AGENTS.md",
        "llms-install.md",
        "llms.txt",
        "docs/INTEGRATIONS.md",
        "docs/PRODUCTION-STATUS.md",
    )
    announcement = (ROOT / f"docs/v{CURRENT}-announcement.md").read_text(encoding="utf-8")
    hypothetical_phrases = (
        "if/when",
        "如果/当",
        "no release tag yet",
        "not yet tagged",
        "not yet tagged or published",
        "not yet released",
        "尚未创建标签",
        "candidate has no release tag",
        "After v0.30.0 is published",
        "This source is not a published GitHub Release yet",
        "此源码尚未作为 GitHub Release 发布",
        "release candidate",
        "发布候选版本",
    )
    for name in docs:
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "GitHub Releases" in text
        assert CURRENT in text
        assert "current unreleased source" not in text.casefold()
        assert "当前尚未发布的源码" not in text
        assert not any(phrase.casefold() in text.casefold() for phrase in hypothetical_phrases)
    assert CURRENT in announcement
    assert "current unreleased source" not in announcement.casefold()
    assert not any(phrase.casefold() in announcement.casefold() for phrase in hypothetical_phrases)
    first_run = (ROOT / "src/agent_mem_bridge/first_run.py").read_text(encoding="utf-8")
    assert 'RELEASE_INSTALL_GATE_NOTE = f"Current package/source version is `{RELEASE_VERSION}`."' in first_run
    assert "archive/refs/tags/v0.28.0.zip" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


def test_current_release_announcement_is_publication_invariant_and_bounded() -> None:
    current = (ROOT / f"docs/v{CURRENT}-announcement.md").read_text(encoding="utf-8")
    assert f"Agent Memory Bridge v{CURRENT}" in current
    assert f"pip install agent-memory-bridge=={CURRENT}" in current
    assert "Installing the package does not automatically connect every coding agent" in current
    assert "same persistent `AGENT_MEMORY_BRIDGE_HOME`" in current
    assert "PyPI Trusted Publishing" in current
    assert "GitHub OIDC" in current
    assert "schema remains v12" in current
    assert "13 public MCP tools by default" in current
    assert "no MCP tool #18" in current
    assert "no automatic learning" in current

    forbidden = (
        "not yet released",
        "release is pending",
        "github release is pending",
        "currently unreleased",
    )
    assert not any(phrase in current.casefold() for phrase in forbidden)


def test_project_knowledge_identity_documentation_matches_clone_isolation() -> None:
    text = (ROOT / "docs/PROJECT-KNOWLEDGE-ACTIVATION.md").read_text(encoding="utf-8")
    assert "local_repository_source_id" in text
    assert "two clones or worktrees of the same logical remote have distinct local source IDs" in text
    assert "Moving a local clone changes its local source identity" in text
    assert (
        "Multiple clones sharing a remote identity intentionally resolve to one logical local project source"
        not in text
    )


def test_changelog_durable_references_exist() -> None:
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "docs/REPOSITORY-BOOTSTRAP.md" not in changelog
    for relative in ("docs/ARCHITECTURE.md", "docs/PRODUCTION-STATUS.md"):
        assert (ROOT / relative).is_file()


def test_public_surface_and_schema_facts_remain_stable() -> None:
    status = (ROOT / "docs" / "PRODUCTION-STATUS.md").read_text(encoding="utf-8")
    boundary = (ROOT / "src" / "agent_mem_bridge" / "mcp_boundary.py").read_text(encoding="utf-8")
    assert CURRENT_SCHEMA_VERSION == 12
    assert len(PUBLIC_TOOL_ORDER) == 13
    assert PUBLIC_TOOL_SCHEMA_SHA256 == PUBLIC_TOOL_DIGEST
    assert "13 public MCP tools by default; 17 with the opt-in run ledger" in status
    assert "v12" in status
    assert PUBLIC_TOOL_DIGEST in status
    assert f'PUBLIC_TOOL_SCHEMA_SHA256 = "{PUBLIC_TOOL_DIGEST}"' in boundary


def test_v0274_compatible_schema12_database_remains_readable(tmp_path: Path, monkeypatch) -> None:
    import sqlite3

    from agent_mem_bridge import schema as schema_module
    from agent_mem_bridge.evidence_inspect import build_memory_inspect_report
    from agent_mem_bridge.first_run import build_first_run_report
    from agent_mem_bridge.schema import exact_content_hash, schema_version
    from agent_mem_bridge.storage import MemoryStore

    monkeypatch.setenv("AGENT_MEMORY_BRIDGE_HOME", str(tmp_path / "bridge-home"))
    db_path = tmp_path / "legacy-v0274.db"
    legacy_content = "Schema v7 durable memory remains byte-for-byte stable."
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        # v0.27.4 already used schema v12; v7→v12 migration behavior is covered by
        # the existing test_v027_episode_schema migration suite.
        for raw_migration in schema_module.MIGRATIONS[:12]:
            migration = schema_module._coerce_schema_migration(raw_migration)
            migration.apply(conn)
            conn.execute(f"PRAGMA user_version = {migration.version}")
        conn.execute(
            """
            INSERT INTO memories (
                id, namespace, kind, title, content, tags_json, content_hash,
                exact_content_hash, created_at
            ) VALUES (?, ?, 'memory', ?, ?, '[]', ?, ?, ?)
            """,
            (
                "legacy-memory",
                "project:bridge",
                "Legacy evidence",
                legacy_content,
                "semantic-hash",
                exact_content_hash(legacy_content),
                "2026-07-30T12:00:00+00:00",
            ),
        )
        legacy_columns = {row[1] for row in conn.execute("PRAGMA table_info(memories)").fetchall()}
        legacy_defaults = {
            "is_learning_candidate": 0,
            "lineage_status": "intact",
            "lineage_issues_json": "[]",
            "_insertion_sequence": 1,
        }
        updates = {column: value for column, value in legacy_defaults.items() if column in legacy_columns}
        if updates:
            assignments = ", ".join(f"{column} = ?" for column in updates)
            conn.execute(
                f"UPDATE memories SET {assignments} WHERE id = 'legacy-memory'",
                tuple(updates.values()),
            )
        conn.commit()

    store = MemoryStore(db_path, log_dir=tmp_path / "logs")
    with store._connect() as conn:
        assert schema_version(conn) == CURRENT_SCHEMA_VERSION == 12
        assert conn.execute("SELECT content FROM memories WHERE id = 'legacy-memory'").fetchone()[0] == legacy_content

    recall = store.recall("project:bridge", query="byte-for-byte stable", limit=5)
    assert any(item["id"] == "legacy-memory" for item in recall["items"])
    first_run = build_first_run_report(
        store,
        namespace="project:bridge",
        query="byte-for-byte stable",
    )
    assert first_run["schema"] == "memory.first_run.v2"
    inspect = build_memory_inspect_report(store, namespace="project:bridge", query="byte-for-byte stable")
    assert inspect["schema"] == "memory.inspect.v1"
    assert inspect["namespace"] == "project:bridge"
    assert inspect["query"] == "byte-for-byte stable"
