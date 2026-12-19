from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from agent_mem_bridge.cli import main
from agent_mem_bridge.rule_scan import render_scan, scan_repository


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    _write(root, "pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    _write(root, ".gitignore", "dist/\n")
    _write(
        root,
        "package.json",
        json.dumps({"scripts": {"test": "vitest", "db:migrate": "x"}, "devDependencies": {"tsx": "4"}}),
    )
    _write(root, "Makefile", ".PHONY: lint\nlint:\n\truff check .\ntest-py-3.12:\n\tpytest\n")
    _write(root, "src/core/runtime/manager.ts", "export {}\n")
    _write(root, "shared/access-control.ts", "export {}\n")
    _write(
        root,
        "CLAUDE.md",
        "\n".join(
            [
                "# Rules",
                "- Runtime code lives in `src/runtime/` and checks in `shared/access-control.ee.ts`.",
                "- Build output goes to `dist/`.",
                "- Do not create files like `src/legacy/old.ts`.",
                "- Install with `npm install` before running tests.",
                "- Install pnpm with `npm install -g pnpm`. The package is published to npm.",
                "- Migrate with `pnpm run db:migrate:dev`, run examples with `pnpm tsx src/x.ts`.",
                "- Pin Python with `make test-py-3.9`. Make the change small.",
                "- Use Node 18 for local development and CI.",
                "",
                "```bash",
                "make lint",
                "yarn add zod",
                "```",
            ]
        ),
    )
    _write(root, "AGENTS.md", "# Agents\n\n- Use Node 20 for local development and CI.\n")
    _write(root, "packages/web/AGENTS.md", "# Web\n\n- Use Node 22 for local development and CI.\n")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
    return root


def _kinds(report: dict) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for finding in report["findings"]:
        grouped.setdefault(finding["kind"], []).append(finding)
    return grouped


def test_scan_reports_moved_and_missing_paths_with_a_suggestion(repo: Path) -> None:
    missing = {f["detail"]: f for f in _kinds(scan_repository(repo))["missing_path"]}
    runtime = missing["`src/runtime/` does not exist in the repository."]
    assert runtime["file"] == "CLAUDE.md"
    assert runtime["line"] == 2
    assert runtime["suggestion"] == "src/core/runtime/"
    assert missing["`shared/access-control.ee.ts` does not exist in the repository."]["suggestion"] == (
        "shared/access-control.ts"
    )
    assert not any("dist/" in detail for detail in missing), "gitignored build output is not a stale path"
    assert not any("src/legacy" in detail for detail in missing), "a rule that forbids a path names it on purpose"


def test_scan_reports_package_manager_commands_that_do_not_match_the_lockfile(repo: Path) -> None:
    mismatches = _kinds(scan_repository(repo))["package_manager_mismatch"]
    assert [(f["line"], f["detail"]) for f in mismatches] == [
        (5, "Says `npm`, but the project is locked with pnpm (`pnpm-lock.yaml`)."),
        (13, "Says `yarn`, but the project is locked with pnpm (`pnpm-lock.yaml`)."),
    ]


def test_scan_reports_undefined_scripts_and_make_targets_but_not_prose_or_binaries(repo: Path) -> None:
    kinds = _kinds(scan_repository(repo))
    scripts = kinds["missing_script"]
    assert [(f["detail"], f["suggestion"]) for f in scripts] == [
        ("`db:migrate:dev` is not a script in `package.json`.", "db:migrate")
    ]
    targets = kinds["missing_make_target"]
    assert [(f["line"], f["suggestion"]) for f in targets] == [(8, "test-py-3.12")]


def test_scan_reports_values_that_differ_between_files_for_the_same_folder(repo: Path) -> None:
    diverging = _kinds(scan_repository(repo))["diverging_rule"]
    assert len(diverging) == 1
    pair = diverging[0]
    assert {pair["file"], pair["other_file"]} == {"AGENTS.md", "CLAUDE.md"}
    assert "Node 22" not in pair["text"] + pair["other_text"], "a sub-package may set its own rule"


def test_scan_counts_a_symlinked_rule_file_once(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _write(root, "AGENTS.md", "- Keep handlers in `src/handlers/`.\n")
    try:
        os.symlink("AGENTS.md", root / "CLAUDE.md")
    except OSError:
        pytest.skip("this platform cannot create symlinks without extra privileges")
    report = scan_repository(root)
    assert report["rule_files"] == ["AGENTS.md"]
    assert len(report["findings"]) == 1


def test_scan_cli_prints_findings_and_fails_only_when_asked(repo: Path, capsys) -> None:
    assert main(["scan", str(repo)]) == 0
    printed = capsys.readouterr().out
    assert printed.startswith("Scanned 3 rule files:")
    assert "CLAUDE.md:2  `src/runtime/` does not exist in the repository." in printed
    assert "closest match: src/core/runtime/" in printed
    assert main(["scan", str(repo), "--fail-on-findings", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["findings"]


def test_scan_of_a_folder_without_rule_files_says_so(tmp_path: Path) -> None:
    report = scan_repository(tmp_path)
    assert report["findings"] == []
    assert render_scan(report).startswith("No agent rule files found")
