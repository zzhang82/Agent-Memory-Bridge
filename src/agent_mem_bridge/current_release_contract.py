from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

_CURRENT_RELEASE_MARKERS = (
    "PyPI Distribution",
    "pip install agent-memory-bridge==",
    "PyPI Trusted Publishing",
    "GitHub OIDC",
    "schema remains v12",
    "13 public MCP tools by default",
    "no MCP tool #18",
    "no automatic learning",
)


def run_current_source_release_contract_check(
    root: Path,
    *,
    test_count_provider: Callable[[Path], int] | None = None,
) -> dict[str, Any]:
    """Run the current-source release contract.

    Historical v0.19 and v0.20 host-adoption reports stay on
    `run_historical_host_adoption_proof_check`. This gate does not read them.
    """

    from . import release_contract

    project_root = root.resolve()
    version = release_contract.load_pyproject_version(project_root / "pyproject.toml")
    report = release_contract.run_release_contract_check(
        project_root,
        test_count_provider=test_count_provider,
        include_host_adoption_proofs=False,
    )

    checks = [
        check
        for check in report["checks"]
        if check["name"]
        not in {
            "pyproject_version_matches_readmes",
            "public_mcp_tool_count_matches_server_surface",
            "v020_proof_version_matches_pyproject",
            "v021_governed_change_proof_matches_release_gate",
        }
    ]

    checks.append(_current_source_identity_check(project_root, version))
    checks.append(_current_release_notes_check(project_root, version))

    report["checks"] = checks
    report["ok"] = all(check["ok"] for check in checks)
    return report


def _current_source_identity_check(project_root: Path, version: str) -> dict[str, Any]:
    """Verify current-source identity from release authorities, not README layout."""

    status_path = project_root / "docs" / "PRODUCTION-STATUS.md"
    announcement_path = project_root / "docs" / f"v{version}-announcement.md"
    mismatches: list[dict[str, Any]] = []

    for path, markers in (
        (status_path, (f"| Package/source version | `{version}` |", "GitHub Releases")),
        (announcement_path, (f"v{version}", f"agent-memory-bridge=={version}")),
    ):
        if not path.exists():
            mismatches.append({"field": str(path), "expected": "present", "actual": "missing"})
            continue
        missing = [marker for marker in markers if marker not in path.read_text(encoding="utf-8")]
        if missing:
            mismatches.append({"field": str(path), "expected_markers": missing, "actual": "missing"})

    return {
        "name": "current_source_identity_matches_status_and_announcement",
        "ok": not mismatches,
        "version": version,
        "mismatches": mismatches,
    }


def _current_release_notes_check(project_root: Path, version: str) -> dict[str, Any]:
    path = project_root / "docs" / f"v{version}-announcement.md"
    mismatches: list[dict[str, Any]] = []

    if not path.exists():
        mismatches.append({"field": str(path), "expected": "present", "actual": "missing"})
        return {
            "name": "current_source_release_notes_match_package_version",
            "ok": False,
            "version": version,
            "path": str(path),
            "mismatches": mismatches,
        }

    text = path.read_text(encoding="utf-8")
    required_markers = (f"v{version}", f"agent-memory-bridge=={version}", *_CURRENT_RELEASE_MARKERS)
    missing = [marker for marker in required_markers if marker not in text]
    if missing:
        mismatches.append(
            {
                "field": str(path),
                "expected_markers": missing,
                "actual": "missing",
            }
        )

    return {
        "name": "current_source_release_notes_match_package_version",
        "ok": not mismatches,
        "version": version,
        "path": str(path),
        "mismatches": mismatches,
    }
