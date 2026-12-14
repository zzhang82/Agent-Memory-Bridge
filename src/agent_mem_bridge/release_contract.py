from __future__ import annotations

import ast
import binascii
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path, PureWindowsPath
from typing import Any, Callable

README_NAMES = ("README.md", "README.zh-CN.md")
VISUAL_CLAIMS_INVENTORY_PATH = Path("examples") / "diagrams" / "visual-claims.json"
VISUAL_ASSET_TYPES = ("png", "svg")
VISUAL_RELEASE_APPLICABILITY_STATUSES = (
    "current",
    "historical",
    "planned",
    "not_applicable",
)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PRIVATE_HOME_PATH_PATTERNS = (
    (
        "windows_home",
        re.compile(r"[A-Za-z]:[\\/](?:Users|Documents and Settings)[\\/][^\s\"'<>]+"),
    ),
    (
        "wsl_unc_home",
        re.compile(
            r"(?:\\\\wsl(?:\.localhost|\$)\\[^\\/\s\"'<>]+\\home\\[^\\/\s\"'<>]+"
            r"|//wsl(?:\.localhost|\$)/[^\\/\s\"'<>]+/home/[^\\/\s\"'<>]+)",
            re.IGNORECASE,
        ),
    ),
    ("wsl_home", re.compile(r"(?<![A-Za-z0-9_.-])/home/[A-Za-z0-9_.-]+(?:/|\\)")),
)
REQUIRED_BENCHMARK_KEYS = (
    "question_count",
    "memory_expected_top1_accuracy",
    "memory_mrr",
    "file_scan_expected_top1_accuracy",
    "file_scan_mrr",
)
REQUIRED_CALIBRATION_KEYS = (
    "sample_count",
    "classifier_exact_match_rate",
    "fallback_exact_match_rate",
    "classifier_better_count",
    "fallback_better_count",
    "classifier_filtered_low_confidence_count",
)
REQUIRED_PROCEDURE_KEYS = (
    "case_count",
    "flat_case_pass_rate",
    "governed_case_pass_rate",
    "flat_blocked_procedure_leak_rate",
    "governed_blocked_procedure_leak_rate",
    "governed_governance_field_completeness",
)
REQUIRED_SIGNAL_CONTENTION_KEYS = (
    "signal_contention_case_count",
    "signal_contention_case_pass_rate",
    "unique_active_claim_rate",
    "duplicate_active_claim_count",
    "active_reclaim_block_rate",
    "stale_ack_blocked_rate",
    "stale_reclaim_success_rate",
    "pending_under_pressure_claim_rate",
    "initial_hard_expiry_cap_rate",
)
REQUIRED_ADVERSARIAL_KEYS = (
    "adversarial_case_count",
    "adversarial_task_count",
    "adversarial_governed_task_pass_rate",
    "adversarial_governed_blocked_record_leak_rate",
)
REQUIRED_MEMORY_EVOLUTION_KEYS = (
    "memory_evolution_case_count",
    "memory_evolution_task_count",
    "memory_evolution_governed_task_pass_rate",
    "memory_evolution_governed_blocked_record_leak_rate",
    "memory_evolution_governed_disposition_reason_hit_rate",
)
REQUIRED_REVIEW_QUEUE_KEYS = (
    "review_queue_item_count",
    "review_queue_actionable_count",
    "review_queue_hidden_lane_count",
    "review_queue_writeback_plan_count",
    "review_queue_no_auto_mutation",
    "review_queue_public_mcp_surface_change",
    "review_queue_item_type_count",
)
REQUIRED_REVIEW_WORKFLOW_KEYS = (
    "review_workflow_source_queue_item_count",
    "review_workflow_item_count",
    "review_workflow_manual_step_count",
    "review_workflow_requires_human_count",
    "review_workflow_auto_write_count",
    "review_workflow_no_auto_writeback",
    "review_workflow_public_mcp_surface_change",
    "review_workflow_item_type_count",
)
REQUIRED_TASK_BRIEF_KEYS = (
    "task_brief_used_count",
    "task_brief_ignored_count",
    "task_brief_needs_review_count",
    "task_brief_review_queue_item_count",
    "task_brief_active_signal_count",
    "task_brief_no_auto_writeback",
    "task_brief_public_mcp_surface_change",
    "task_brief_needs_review_source_type_count",
)
REQUIRED_V019_ADOPTION_PROOF_KEYS = (
    "v019_case_count",
    "v019_pass_count",
    "v019_pass_rate",
    "v019_retrieval_case_count",
    "v019_retrieval_pass_rate",
    "v019_task_brief_case_count",
    "v019_task_brief_pass_rate",
    "v019_first_run_adoption_case_count",
    "v019_first_run_adoption_pass_rate",
    "v019_public_mcp_tool_count",
    "v019_public_mcp_surface_change",
    "v019_client_config_write_count",
    "v019_durable_writeback_count",
    "v019_amh_required",
    "v019_native_memory_comparison_required",
)
REQUIRED_V020_CLEAN_ROOM_PROOF_KEYS = (
    "v020_case_count",
    "v020_pass_count",
    "v020_pass_rate",
    "v020_import_sanity_pass",
    "v020_stdio_round_trip_pass",
    "v020_first_run_pass",
    "v020_task_brief_pass",
    "v020_public_mcp_tool_count",
    "v020_public_mcp_surface_change",
    "v020_client_config_write_count",
    "v020_explicit_demo_memory_write_count",
    "v020_explicit_demo_signal_write_count",
    "v020_non_demo_durable_writeback_count",
    "v020_amh_required",
    "v020_external_vendor_adoption_claim",
)
REQUIRED_V021_GOVERNED_CHANGE_KEYS = (
    "v021_case_count",
    "v021_category_count",
    "v021_flat_baseline_hazards",
    "v021_governed_case_pass_count",
    "v021_governed_failures",
    "v021_governed_checkpoint_passes",
    "v021_governed_checkpoint_result_count",
    "v021_useful_current_retention_pass",
    "v021_suppress_all_can_pass",
    "v021_public_mcp_tool_count",
    "v021_public_mcp_surface_change",
    "v021_auto_writeback_count",
    "v021_config_write_count",
    "v021_durable_live_writeback_count",
)
V021_RELEASE = "0.21.0"
V021_GOVERNED_CHANGE_REPORT = "latest-v0.21-governed-change-report.json"
V021_PATCH_PATTERN = re.compile(r"0\.21\.\d+")
V022_PATCH_PATTERN = re.compile(r"0\.22\.\d+")
V023_PATCH_PATTERN = re.compile(r"0\.23\.\d+")
V024_PATCH_PATTERN = re.compile(r"0\.24\.\d+")
V025_PATCH_PATTERN = re.compile(r"0\.25\.\d+")
V026_PATCH_PATTERN = re.compile(r"0\.26\.\d+")
V027_PATCH_PATTERN = re.compile(r"0\.27\.\d+")
V021_GOVERNED_CHANGE_FOUNDATION_PATTERNS = (
    V021_PATCH_PATTERN,
    V022_PATCH_PATTERN,
    V023_PATCH_PATTERN,
    V024_PATCH_PATTERN,
    V025_PATCH_PATTERN,
    V026_PATCH_PATTERN,
)
V027_EPISODE_RELEASE = "0.27.4"
CURRENT_SOURCE_RELEASE = "0.32.0"
V027_EPISODE_FOUNDATION_PATTERNS = (V027_PATCH_PATTERN,)
V027_SCHEMA_VERSION = 12
V027_PUBLIC_TOOL_ORDER = (
    "store",
    "recall",
    "browse",
    "stats",
    "forget",
    "feedback",
    "promote",
    "annotate",
    "revise",
    "export",
    "begin_run",
    "record_run_event",
    "get_run",
    "complete_run",
    "claim_signal",
    "extend_signal_lease",
    "ack_signal",
)
V027_PUBLIC_TOOL_SCHEMA_SHA256 = "24c5c52321d61b4b6f647c0d74e2d8304ca68716c403e08a274e9badfd8dc9f8"
SEMVER_PATTERN = re.compile(r"(?<![A-Za-z0-9-])v?(\d+\.\d+\.\d+)(?![A-Za-z0-9-])")
CURRENT_RELEASE_IDENTITY_PATTERNS = (
    re.compile(r"(?m)^Current source (?:release|version):\s*`?v?(\d+\.\d+\.\d+)`?\s*$"),
    re.compile(r"(?m)^当前源码(?:发布)?版本：\s*`?v?(\d+\.\d+\.\d+)`?\s*$"),
)
CURRENT_TEST_COLLECTION_PATTERNS = (
    re.compile(r"(?m)^Current source test collection:\s*`?(\d+) tests`?\s*$"),
    re.compile(r"(?m)^当前源码测试收集数：\s*`?(\d+) tests`?\s*$"),
)
KV_PATTERN = re.compile(
    r"(?P<key>[A-Za-z_][A-Za-z0-9_]+)\s*=\s*(?P<value>true|false|\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
PUBLIC_TOOL_COUNT_PATTERN = re.compile(r"`?(\d+)`?\s+public MCP tools", re.IGNORECASE)
TOOL_TOKEN_PATTERN = re.compile(r"`([a-z_][a-z0-9_]*)`")


def run_release_contract_check(
    root: Path,
    *,
    test_count_provider: Callable[[Path], int] | None = None,
    enforce_current_source_identity: bool = False,
    include_host_adoption_proofs: bool = True,
) -> dict[str, Any]:
    project_root = root.resolve()
    readme_paths = [project_root / name for name in README_NAMES if (project_root / name).exists()]
    if not readme_paths:
        raise FileNotFoundError("No release README files found.")

    pyproject_version = load_pyproject_version(project_root / "pyproject.toml")
    expected_facts = load_expected_facts(
        project_root,
        include_host_adoption_proofs=include_host_adoption_proofs,
    )
    current_status_path = project_root / "docs" / "PRODUCTION-STATUS.md"
    main_readme_path = project_root / "README.md"
    main_readme_text = main_readme_path.read_text(encoding="utf-8")
    server_tools = load_server_tool_names(project_root / "src" / "agent_mem_bridge" / "server.py")
    test_count = (
        test_count_provider(project_root) if test_count_provider is not None else collect_test_count(project_root)
    )

    checks: list[dict[str, Any]] = []

    checks.append(
        build_version_check(
            pyproject_version=pyproject_version,
            readme_paths=readme_paths,
        )
    )
    if enforce_current_source_identity:
        checks.append(build_current_source_release_identity_check(pyproject_version))
        checks.append(build_current_source_release_notes_check(project_root, pyproject_version))
    checks.append(
        build_fact_check(
            fact_paths=[current_status_path],
            expected_facts=expected_facts,
        )
    )
    proof_check = build_release_proof_check(
        project_root,
        pyproject_version,
        include_host_adoption_proofs=include_host_adoption_proofs,
    )
    if proof_check is not None:
        checks.append(proof_check)
    checks.append(
        build_test_count_check(
            evidence_paths=[current_status_path],
            expected_test_count=test_count,
        )
    )
    checks.append(
        build_tool_surface_check(
            readme_text=main_readme_text,
            server_tools=server_tools,
        )
    )
    checks.append(
        build_demo_assets_check(
            project_root=project_root,
        )
    )
    checks.append(
        build_visual_claim_inventory_check(
            project_root=project_root,
            pyproject_version=pyproject_version,
        )
    )

    return {
        "ok": all(check["ok"] for check in checks),
        "root": str(project_root),
        "pyproject_version": pyproject_version,
        "server_tool_count": len(server_tools),
        "test_count": test_count,
        "test_count_source": "pytest_collect_only",
        "checks": checks,
    }


def build_current_source_release_identity_check(pyproject_version: str) -> dict[str, Any]:
    return {
        "name": "current_source_release_matches_contract",
        "ok": pyproject_version == CURRENT_SOURCE_RELEASE,
        "expected_version": CURRENT_SOURCE_RELEASE,
        "actual_version": pyproject_version,
    }


def build_current_source_release_notes_check(project_root: Path, pyproject_version: str) -> dict[str, Any]:
    path = project_root / "docs" / "v0.32.0-announcement.md"
    required_markers = (
        "Project Learning UX",
        "Human-first Project Knowledge",
        "CODE / WHAT",
        "CONVERSATION / WHY",
        "project init",
        "Repository WHAT refreshed; existing project WHY is unchanged",
        "no MCP tool #18",
        "no `pip install agent-memory-bridge==0.32.0` route",
    )
    mismatches: list[dict[str, Any]] = []
    if pyproject_version != CURRENT_SOURCE_RELEASE:
        mismatches.append(
            {
                "field": "package_version",
                "expected": CURRENT_SOURCE_RELEASE,
                "actual": pyproject_version,
            }
        )
    if not path.exists():
        mismatches.append({"field": str(path), "expected": "present", "actual": "missing"})
        return {
            "name": "current_source_release_notes_match_v0320",
            "ok": False,
            "path": str(path),
            "mismatches": mismatches,
        }
    text = path.read_text(encoding="utf-8")
    missing = [marker for marker in required_markers if marker not in text]
    if missing:
        mismatches.append({"field": str(path), "expected_markers": missing, "actual": "missing"})
    return {
        "name": "current_source_release_notes_match_v0320",
        "ok": not mismatches,
        "path": str(path),
        "mismatches": mismatches,
    }


def build_version_check(pyproject_version: str, readme_paths: list[Path]) -> dict[str, Any]:
    mismatches: list[dict[str, Any]] = []
    readmes: list[dict[str, Any]] = []
    ok = True
    for path in readme_paths:
        versions = extract_current_release_versions(path.read_text(encoding="utf-8"))
        readmes.append({"path": str(path), "versions": versions})
        if not versions or versions != [pyproject_version]:
            ok = False
            mismatches.append(
                {
                    "path": str(path),
                    "expected_version": pyproject_version,
                    "actual_versions": versions,
                }
            )
    return {
        "name": "pyproject_version_matches_readmes",
        "ok": ok,
        "pyproject_version": pyproject_version,
        "readmes": readmes,
        "mismatches": mismatches,
    }


def extract_current_release_versions(text: str) -> list[str]:
    versions = {match.group(1) for pattern in CURRENT_RELEASE_IDENTITY_PATTERNS for match in pattern.finditer(text)}
    return sorted(versions)


def build_v020_proof_version_check(project_root: Path, pyproject_version: str) -> dict[str, Any]:
    report_path = project_root / "benchmark" / "latest-v0.20-clean-room-proof-report.json"
    if not report_path.exists():
        return {
            "name": "v020_proof_version_matches_pyproject",
            "ok": False,
            "expected_version": pyproject_version,
            "report_path": str(report_path),
            "actual_release": None,
            "actual_package_version": None,
            "mismatches": [{"field": "report", "expected": "present", "actual": "missing"}],
        }

    report = json.loads(report_path.read_text(encoding="utf-8"))
    actual_release = report.get("release")
    environment = report.get("environment") or {}
    actual_package_version = environment.get("package_version")
    entrypoint_cases = [
        case for case in (report.get("cases") or []) if case.get("id") == "v020-local-entrypoint-import"
    ]
    actual_cli_version = None
    mismatches = []
    for field, actual in (
        ("release", actual_release),
        ("environment.package_version", actual_package_version),
    ):
        if actual != pyproject_version:
            mismatches.append({"field": field, "expected": pyproject_version, "actual": actual})
    if len(entrypoint_cases) != 1:
        mismatches.append(
            {
                "field": "cases[v020-local-entrypoint-import]",
                "expected": "exactly one case",
                "actual": len(entrypoint_cases),
            }
        )
    else:
        actual_cli_version = (entrypoint_cases[0].get("evidence") or {}).get("version")
        if actual_cli_version != pyproject_version:
            mismatches.append(
                {
                    "field": "cases[v020-local-entrypoint-import].evidence.version",
                    "expected": pyproject_version,
                    "actual": actual_cli_version,
                }
            )
    return {
        "name": "v020_proof_version_matches_pyproject",
        "ok": not mismatches,
        "expected_version": pyproject_version,
        "report_path": str(report_path),
        "actual_release": actual_release,
        "actual_package_version": actual_package_version,
        "actual_cli_version": actual_cli_version,
        "mismatches": mismatches,
    }


def build_release_proof_check(
    project_root: Path,
    pyproject_version: str,
    *,
    include_host_adoption_proofs: bool = True,
) -> dict[str, Any] | None:
    if pyproject_version == CURRENT_SOURCE_RELEASE:
        result = build_v027_episode_release_check(project_root, V027_EPISODE_RELEASE)
        result["name"] = "historical_v027_episode_contract_retained_for_v028_candidate"
        result["candidate_version"] = pyproject_version
        return result
    if uses_v027_episode_foundation(pyproject_version):
        return build_v027_episode_release_check(project_root, pyproject_version)
    if uses_v021_governed_change_foundation(pyproject_version):
        return build_v021_governed_change_proof_check(project_root, pyproject_version)
    if not include_host_adoption_proofs:
        return None
    return build_v020_proof_version_check(project_root, pyproject_version)


def uses_v021_governed_change_foundation(pyproject_version: str) -> bool:
    return any(pattern.fullmatch(pyproject_version) for pattern in V021_GOVERNED_CHANGE_FOUNDATION_PATTERNS)


def uses_v027_episode_foundation(pyproject_version: str) -> bool:
    return any(pattern.fullmatch(pyproject_version) for pattern in V027_EPISODE_FOUNDATION_PATTERNS)


def build_v027_episode_release_check(
    project_root: Path,
    pyproject_version: str,
) -> dict[str, Any]:
    """Check the v0.27 episode contract without turning historical evidence current."""

    mismatches: list[dict[str, Any]] = []
    schema_version = load_literal_module_constant(
        project_root / "src" / "agent_mem_bridge" / "schema.py",
        "CURRENT_SCHEMA_VERSION",
    )
    tool_order = load_literal_module_constant(
        project_root / "src" / "agent_mem_bridge" / "mcp_boundary.py",
        "PUBLIC_TOOL_ORDER",
    )
    tool_digest = load_literal_module_constant(
        project_root / "src" / "agent_mem_bridge" / "mcp_boundary.py",
        "PUBLIC_TOOL_SCHEMA_SHA256",
    )
    server_tools = load_server_tool_names(project_root / "src" / "agent_mem_bridge" / "server.py")
    required_documents = {
        "docs/CLOSED-LOOP-EPISODE.md": (
            "begin_run",
            "record_run_event",
            "get_run",
            "complete_run",
            "receipt-bound memory attribution",
            "memory_utility_shadow",
            "durable episode authority",
            "downstream learning/consolidation effects are shadow-only",
            "receipt-shaped values",
            "fileBody",
        ),
        "docs/TRUST-BOUNDARY.md": (
            "durable episode authority",
            "downstream learning/consolidation effects are shadow-only",
            "receipt-shaped values",
            "fileBody",
        ),
        "docs/PRODUCTION-STATUS.md": (
            "durable episode authority",
            "downstream learning/consolidation effects are shadow-only",
            "receipt-shaped values",
            "fileBody",
        ),
        "docs/v0.27.2-announcement.md": (
            "governed-v2",
            "verification receipt",
            "explicit close",
            "continuation",
            "17 public MCP tools",
        ),
        "docs/v0.27.3-announcement.md": (
            "durable episode authority",
            "downstream learning/consolidation effects are shadow-only",
            "candidate_subject_id",
            "evidence_revision_id",
            "not_applicable",
            "not_used",
            "structured opposition",
            "verified independence",
        ),
        "docs/v0.27.4-announcement.md": (
            "Dynamic State authority MVP",
            "exact-key release state",
            "status_transition",
            "owner_assignment",
            "expected_version",
            "expected_database_epoch",
            "state_request_outcomes",
            "rebuildable state-head projection",
            "no new MCP public tools",
        ),
        "docs/RUN-CONSOLIDATION.md": (
            "consolidate-runs --shadow",
            "does not write",
            "needs_review",
        ),
        "tests/test_run_memory_attribution.py": (
            "test_memory_recalled_links_a_valid_receipt_without_persisting_the_token",
            "test_invalid_receipt_attribution_is_atomic_and_memory_events_require_it",
        ),
        "tests/test_run_consolidation.py": (
            "test_shadow_is_zero_write_and_observational_supports_stay_ineligible",
            "test_candidate_subject_id_is_stable_while_evidence_revision_changes",
            "test_governed_receipts_enable_verified_independence_and_exact_revision_dedupe",
            "test_procedure_structure_conflict_is_contested_and_never_selects_a_variant",
            "test_explicit_structured_opposition_contests_the_target_subject_only",
            "test_keyset_pagination_scans_large_workspaces_without_a_500_run_dead_end",
            "test_cli_requires_shadow_and_renders_json",
        ),
        "src/agent_mem_bridge/run_outcome_authority.py": (
            "is_strong_verified_outcome",
            "legacy_declared",
            "governed-v2",
        ),
        "tests/test_v027_episode_schema.py": (
            "test_v8_to_v10_backfills_terminal_times_without_mutating_episode_authority",
            "test_injected_v10_failure_rolls_back_additive_schema_and_ledger",
            "test_v10_run_identity_and_work_items_are_immutable_except_for_generation_increment",
        ),
        "tests/test_v0272_governed.py": (
            "test_governed_receipt_is_required_and_evaluator_mismatch_is_atomic",
            "test_governed_typed_events_preflight_blocked_resume_and_cas_replay",
            "test_operator_cli_mints_receipt_and_database_inverse_regression_guard",
        ),
        "tests/test_mcp_raw_wire.py": (
            "test_raw_wire_modern_and_legacy_contracts",
            "test_raw_wire_modern_and_legacy_memory_attribution_contracts",
            "server/discover",
            "legacy_initialize",
        ),
        "src/agent_mem_bridge/durable_data_policy.py": (
            "_RECEIPT_SHAPED_VALUE_RE",
            "require_durable_text",
            "normalize_durable_key",
        ),
        "src/agent_mem_bridge/run_ledger.py": (
            '"file_body"',
            '"filebody"',
            "normalize_durable_key",
            "_required_artifact_uri",
            "urlsplit",
        ),
        "tests/test_run_ledger.py": (
            "test_receipt_shaped_values_are_rejected_before_durable_run_writes",
            "test_work_item_fsm_rejections_are_atomic_and_terminal_items_cannot_reopen",
            "test_two_processes_competing_on_the_same_terminal_cas_allow_exactly_one_writer",
            "test_projection_drift_blocks_writes_but_get_run_returns_authority_snapshot",
            "test_get_run_uses_one_snapshot_during_a_concurrent_append",
            "test_legacy_declared_verified_success_is_readable_but_not_regression_authority",
            '"fileBody"',
            '"file/body"',
            '"data:text/plain;base64',
        ),
        "src/agent_mem_bridge/onboarding_contract.py": (
            "PINNED_INSTALL_VERSION",
            "RELEASE_INSTALL_GATE_NOTE",
            "release_install_tool_count",
            "versioned_install_tool_surface_is_explicit",
        ),
        "tests/test_onboarding_contract.py": (
            "test_release_install_tool_count_tracks_the_release_cut",
            "test_onboarding_contract_requires_source_checkout_wording_for_version_mismatch",
            "RELEASE_INSTALL_GATE_NOTE",
        ),
    }

    required_values = (
        ("pyproject.version", V027_EPISODE_RELEASE, pyproject_version),
        ("schema.CURRENT_SCHEMA_VERSION", V027_SCHEMA_VERSION, schema_version),
        (
            "mcp_boundary.PUBLIC_TOOL_ORDER",
            V027_PUBLIC_TOOL_ORDER,
            tuple(tool_order) if isinstance(tool_order, tuple | list) else tool_order,
        ),
        ("mcp_boundary.PUBLIC_TOOL_SCHEMA_SHA256", V027_PUBLIC_TOOL_SCHEMA_SHA256, tool_digest),
        ("server.public_tool_set", set(V027_PUBLIC_TOOL_ORDER), server_tools),
    )
    for field, expected, actual in required_values:
        if actual != expected:
            mismatches.append({"field": field, "expected": expected, "actual": actual})

    for relative_path, markers in required_documents.items():
        path = project_root / relative_path
        if not path.exists():
            mismatches.append({"field": relative_path, "expected": "present", "actual": "missing"})
            continue
        text = path.read_text(encoding="utf-8")
        missing_markers = [marker for marker in markers if marker not in text]
        if missing_markers:
            mismatches.append(
                {
                    "field": relative_path,
                    "expected": "required episode evidence markers",
                    "actual": {"missing_markers": missing_markers},
                }
            )

    for readme_name in README_NAMES:
        path = project_root / readme_name
        if not path.exists():
            mismatches.append(
                {"field": f"{readme_name}.current_diagram_applicability", "expected": "present", "actual": "missing"}
            )
            continue
        if "examples/diagrams/amb-overview.svg" in path.read_text(encoding="utf-8"):
            mismatches.append(
                {
                    "field": f"{readme_name}.current_diagram_applicability",
                    "expected": "historical overview omitted from current presentation",
                    "actual": "current overview reference present",
                }
            )

    return {
        "name": "v027_episode_release_contract",
        "ok": not mismatches,
        "package_version": pyproject_version,
        "schema_version": schema_version,
        "public_tool_order": tool_order,
        "public_tool_schema_sha256": tool_digest,
        "mismatches": mismatches,
    }


def build_v021_governed_change_proof_check(
    project_root: Path,
    pyproject_version: str,
) -> dict[str, Any]:
    report_path = project_root / "benchmark" / V021_GOVERNED_CHANGE_REPORT
    if not report_path.exists():
        return {
            "name": "v021_governed_change_proof_matches_release_gate",
            "ok": False,
            "expected_version": V021_RELEASE,
            "report_path": str(report_path),
            "mismatches": [{"field": "report", "expected": "present", "actual": "missing"}],
        }

    report = json.loads(report_path.read_text(encoding="utf-8"))
    summary = report.get("summary") or {}
    boundaries = report.get("boundaries") or {}
    required_values = (
        ("release", V021_RELEASE, report.get("release")),
        ("target_release", V021_RELEASE, report.get("target_release")),
        ("summary.gate_passed", True, summary.get("gate_passed")),
        ("summary.case_count", 20, summary.get("case_count")),
        (
            "summary.governed_checkpoint_result_count",
            40,
            summary.get("governed_checkpoint_result_count"),
        ),
        ("summary.governed_checkpoint_passes", 40, summary.get("governed_checkpoint_passes")),
        (
            "summary.governed_checkpoint_passes_target",
            "40/40",
            summary.get("governed_checkpoint_passes_target"),
        ),
        ("summary.governed_failures", 0, summary.get("governed_failures")),
        ("summary.flat_baseline_hazards", 17, summary.get("flat_baseline_hazards")),
        (
            "summary.flat_baseline_hazards_expected",
            "17/20",
            summary.get("flat_baseline_hazards_expected"),
        ),
        (
            "summary.useful_current_retention_pass",
            True,
            summary.get("useful_current_retention_pass"),
        ),
        (
            "summary.suppress_all_can_pass",
            False,
            summary.get("suppress_all_can_pass"),
        ),
        ("boundaries.public_mcp_tool_count", 10, boundaries.get("public_mcp_tool_count")),
        (
            "boundaries.public_mcp_surface_unchanged",
            True,
            boundaries.get("public_mcp_surface_unchanged"),
        ),
        ("boundaries.config_write_count", 0, boundaries.get("config_write_count")),
        (
            "boundaries.durable_live_writeback_count",
            0,
            boundaries.get("durable_live_writeback_count"),
        ),
        ("boundaries.auto_writeback_count", 0, boundaries.get("auto_writeback_count")),
    )
    mismatches = [
        {"field": field, "expected": expected, "actual": actual}
        for field, expected, actual in required_values
        if type(actual) is not type(expected) or actual != expected
    ]
    if not uses_v021_governed_change_foundation(pyproject_version):
        mismatches.append(
            {
                "field": "pyproject.version",
                "expected": "0.21.x, 0.22.x, 0.23.x, 0.24.x, 0.25.x, or 0.26.x",
                "actual": pyproject_version,
            }
        )
    return {
        "name": "v021_governed_change_proof_matches_release_gate",
        "ok": not mismatches,
        "expected_version": V021_RELEASE,
        "package_version": pyproject_version,
        "report_path": str(report_path),
        "actual_release": report.get("release"),
        "actual_target_release": report.get("target_release"),
        "mismatches": mismatches,
    }


def build_fact_check(fact_paths: list[Path], expected_facts: dict[str, int | float | bool]) -> dict[str, Any]:
    required_keys = (
        REQUIRED_BENCHMARK_KEYS
        + REQUIRED_CALIBRATION_KEYS
        + REQUIRED_PROCEDURE_KEYS
        + REQUIRED_SIGNAL_CONTENTION_KEYS
        + REQUIRED_ADVERSARIAL_KEYS
        + REQUIRED_MEMORY_EVOLUTION_KEYS
        + REQUIRED_REVIEW_QUEUE_KEYS
        + REQUIRED_REVIEW_WORKFLOW_KEYS
        + REQUIRED_TASK_BRIEF_KEYS
        + tuple(key for key in REQUIRED_V021_GOVERNED_CHANGE_KEYS if key in expected_facts)
        + tuple(key for key in REQUIRED_V019_ADOPTION_PROOF_KEYS if key in expected_facts)
        + tuple(key for key in REQUIRED_V020_CLEAN_ROOM_PROOF_KEYS if key in expected_facts)
    )
    mismatches: list[dict[str, Any]] = []
    ok = True
    for path in fact_paths:
        if not path.exists():
            ok = False
            mismatches.append(
                {
                    "path": str(path),
                    "key": "current_source_facts",
                    "expected": "canonical production-status document",
                    "actual": "missing",
                }
            )
            continue
        facts = extract_key_values(path.read_text(encoding="utf-8"))
        for key in required_keys:
            actual_values = facts.get(key, [])
            expected_value = expected_facts[key]
            if not actual_values or any(value != expected_value for value in actual_values):
                ok = False
                mismatches.append(
                    {
                        "path": str(path),
                        "key": key,
                        "expected": expected_value,
                        "actual": actual_values,
                    }
                )
    return {
        "name": "production_status_facts_match_snapshot_reports",
        "ok": ok,
        "expected_facts": expected_facts,
        "mismatches": mismatches,
    }


def build_test_count_check(evidence_paths: list[Path], expected_test_count: int) -> dict[str, Any]:
    mismatches: list[dict[str, Any]] = []
    ok = True
    for path in evidence_paths:
        counts = extract_current_test_counts(path.read_text(encoding="utf-8"))
        if not counts or any(count != expected_test_count for count in counts):
            ok = False
            mismatches.append(
                {
                    "path": str(path),
                    "expected": expected_test_count,
                    "actual": counts,
                }
            )
    return {
        "name": "production_status_test_count_matches_collected_suite",
        "ok": ok,
        "expected_test_count": expected_test_count,
        "source": "pytest --collect-only -q tests",
        "mismatches": mismatches,
    }


def build_tool_surface_check(readme_text: str, server_tools: set[str]) -> dict[str, Any]:
    public_tool_counts = extract_public_tool_counts(readme_text)
    readme_tool_names = extract_readme_tool_names(readme_text)
    expected_count = len(server_tools)
    ok = True
    mismatches: list[dict[str, Any]] = []

    if not public_tool_counts or any(count != expected_count for count in public_tool_counts):
        ok = False
        mismatches.append(
            {
                "kind": "count",
                "expected": expected_count,
                "actual": public_tool_counts,
            }
        )

    if readme_tool_names != server_tools:
        ok = False
        mismatches.append(
            {
                "kind": "tool_names",
                "expected": sorted(server_tools),
                "actual": sorted(readme_tool_names),
            }
        )

    return {
        "name": "public_mcp_tool_count_matches_server_surface",
        "ok": ok,
        "expected_count": expected_count,
        "server_tools": sorted(server_tools),
        "readme_tools": sorted(readme_tool_names),
        "mismatches": mismatches,
    }


def build_demo_assets_check(project_root: Path) -> dict[str, Any]:
    demo_dir = project_root / "examples" / "demo"
    required_assets = {
        demo_dir / "terminal-demo.cast",
        demo_dir / "terminal-demo.gif",
        project_root / "examples" / "diagrams" / "amb-overview.svg",
    }

    demo_readme = demo_dir / "README.md"
    if demo_readme.exists():
        text = demo_readme.read_text(encoding="utf-8")
        for asset_name in sorted(set(re.findall(r"terminal-demo\.[A-Za-z0-9]+", text))):
            required_assets.add(demo_dir / asset_name)

    missing = sorted(str(path) for path in required_assets if not path.exists())
    return {
        "name": "current_demo_assets_exist",
        "ok": not missing,
        "required_assets": [str(path) for path in sorted(required_assets)],
        "missing_assets": missing,
    }


def build_visual_claim_inventory_check(
    project_root: Path,
    pyproject_version: str,
) -> dict[str, Any]:
    inventory_path = project_root / VISUAL_CLAIMS_INVENTORY_PATH
    mismatches: list[dict[str, Any]] = []
    claim_reports: list[dict[str, Any]] = []
    asset_reports: list[dict[str, Any]] = []
    asset_refs: set[tuple[str, str]] = set()
    inventory_private_path_matches: list[dict[str, Any]] = []

    if not inventory_path.exists():
        mismatches.append(mismatch("inventory", "present", "missing"))
        return visual_claim_inventory_report(
            inventory_path,
            claim_reports,
            asset_reports,
            inventory_private_path_matches,
            mismatches,
        )

    inventory_text = inventory_path.read_text(encoding="utf-8")
    try:
        inventory = json.loads(inventory_text)
    except json.JSONDecodeError as exc:
        inventory_private_path_matches = scan_private_home_paths(inventory_text)
        if inventory_private_path_matches:
            mismatches.append(private_path_mismatch("inventory", inventory_private_path_matches))
        mismatches.append(mismatch("inventory.json", "valid JSON", str(exc)))
        return visual_claim_inventory_report(
            inventory_path,
            claim_reports,
            asset_reports,
            inventory_private_path_matches,
            mismatches,
        )

    inventory_private_path_matches = scan_private_home_paths_in_json_values(inventory)
    if inventory_private_path_matches:
        mismatches.append(private_path_mismatch("inventory", inventory_private_path_matches))

    if not isinstance(inventory, dict):
        mismatches.append(mismatch("inventory", "object", type(inventory).__name__))
        claims: list[Any] = []
    else:
        if inventory.get("semantic_validation") != "not_performed":
            mismatches.append(
                mismatch(
                    "inventory.semantic_validation",
                    "not_performed",
                    inventory.get("semantic_validation"),
                )
            )
        raw_claims = inventory.get("claims")
        if not isinstance(raw_claims, list) or not raw_claims:
            mismatches.append(mismatch("claims", "nonempty list", type(raw_claims).__name__))
            claims = []
        else:
            claims = raw_claims

    for index, claim in enumerate(claims):
        claim_report = validate_visual_claim_inventory_item(
            project_root,
            pyproject_version,
            claim,
            index,
        )
        claim_reports.append(claim_report)
        mismatches.extend(claim_report["mismatches"])
        asset_path = claim_report.get("asset_path")
        asset_type = claim_report.get("asset_type")
        if (
            isinstance(asset_path, str)
            and asset_type in VISUAL_ASSET_TYPES
            and claim_report.get("resolved_asset_path") is not None
        ):
            asset_refs.add((asset_path, asset_type))

    for asset_path, asset_type in sorted(asset_refs):
        asset_report = validate_inventoried_visual_asset(project_root, asset_path, asset_type)
        asset_reports.append(asset_report)
        mismatches.extend(asset_report["mismatches"])

    return visual_claim_inventory_report(
        inventory_path,
        claim_reports,
        asset_reports,
        inventory_private_path_matches,
        mismatches,
    )


def visual_claim_inventory_report(
    inventory_path: Path,
    claim_reports: list[dict[str, Any]],
    asset_reports: list[dict[str, Any]],
    inventory_private_path_matches: list[dict[str, Any]],
    mismatches: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "name": "visual_claim_inventory_is_release_hygienic",
        "ok": not mismatches,
        "inventory_path": str(inventory_path),
        "semantic_validation": "not_performed",
        "allowed_asset_types": list(VISUAL_ASSET_TYPES),
        "allowed_release_applicability_statuses": list(VISUAL_RELEASE_APPLICABILITY_STATUSES),
        "claims": claim_reports,
        "assets": asset_reports,
        "inventory_private_path_matches": inventory_private_path_matches,
        "mismatches": mismatches,
    }


def validate_visual_claim_inventory_item(
    project_root: Path,
    pyproject_version: str,
    claim: Any,
    index: int,
) -> dict[str, Any]:
    if not isinstance(claim, dict):
        return {
            "id": None,
            "asset_path": None,
            "asset_type": None,
            "resolved_asset_path": None,
            "release_applicability_status": None,
            "release_applicability_release": None,
            "evidence_paths": None,
            "missing_evidence_paths": [],
            "mismatches": [mismatch(f"claims[{index}]", "object", type(claim).__name__)],
        }

    claim_id = claim.get("id")
    claim_label = claim_id if isinstance(claim_id, str) and claim_id.strip() else str(index)
    asset_path = claim.get("asset_path")
    asset_type = claim.get("asset_type")
    evidence_paths = claim.get("evidence_paths")
    release_applicability = claim.get("release_applicability")
    release_status = release_applicability.get("status") if isinstance(release_applicability, dict) else None
    release_value = release_applicability.get("release") if isinstance(release_applicability, dict) else None
    resolved_asset_path: Path | None = None
    missing_evidence_paths: list[str] = []
    mismatches: list[dict[str, Any]] = []

    if not isinstance(claim_id, str) or not claim_id.strip():
        mismatches.append(mismatch(f"claims[{claim_label}].id", "nonempty string", claim_id))
    if not isinstance(asset_path, str) or not asset_path.strip():
        mismatches.append(mismatch(f"claims[{claim_label}].asset_path", "nonempty string", asset_path))
    else:
        resolved_asset_path, path_mismatches = resolve_project_relative_path(
            project_root,
            asset_path,
            f"claims[{claim_label}].asset_path",
        )
        mismatches.extend(path_mismatches)
    if asset_type not in VISUAL_ASSET_TYPES:
        mismatches.append(mismatch(f"claims[{claim_label}].asset_type", list(VISUAL_ASSET_TYPES), asset_type))
    if (
        not isinstance(evidence_paths, list)
        or not evidence_paths
        or not all(isinstance(path, str) and path.strip() for path in evidence_paths)
    ):
        mismatches.append(
            mismatch(
                f"claims[{claim_label}].evidence_paths",
                "nonempty list of nonempty strings",
                evidence_paths,
            )
        )
    else:
        for evidence_index, evidence_path in enumerate(evidence_paths):
            resolved_evidence_path, path_mismatches = resolve_project_relative_path(
                project_root,
                evidence_path,
                f"claims[{claim_label}].evidence_paths[{evidence_index}]",
            )
            mismatches.extend(path_mismatches)
            if path_mismatches:
                continue
            if resolved_evidence_path is not None and not resolved_evidence_path.exists():
                missing_evidence_paths.append(evidence_path)
        if missing_evidence_paths:
            mismatches.append(
                mismatch(
                    f"claims[{claim_label}].evidence_paths",
                    "all evidence paths exist",
                    missing_evidence_paths,
                )
            )
    if release_status not in VISUAL_RELEASE_APPLICABILITY_STATUSES:
        mismatches.append(
            mismatch(
                f"claims[{claim_label}].release_applicability.status",
                list(VISUAL_RELEASE_APPLICABILITY_STATUSES),
                release_status,
            )
        )
    elif release_status == "current":
        if release_value != pyproject_version:
            mismatches.append(
                mismatch(
                    f"claims[{claim_label}].release_applicability.release",
                    pyproject_version,
                    release_value,
                )
            )
    elif release_status in {"historical", "planned"}:
        if not isinstance(release_value, str) or SEMVER_PATTERN.fullmatch(release_value) is None:
            mismatches.append(
                mismatch(
                    f"claims[{claim_label}].release_applicability.release",
                    "semver string for historical/planned claims",
                    release_value,
                )
            )

    if asset_type == "png":
        mismatches.extend(validate_conceptual_png_claim_labels(claim, claim_label))

    return {
        "id": claim_id,
        "asset_path": asset_path,
        "resolved_asset_path": str(resolved_asset_path) if resolved_asset_path is not None else None,
        "asset_type": asset_type,
        "classification": claim.get("classification"),
        "semantic_validation": claim.get("semantic_validation"),
        "authenticated_claim": claim.get("authenticated_claim"),
        "product_evidence": claim.get("product_evidence"),
        "release_applicability_status": release_status,
        "release_applicability_release": release_value,
        "evidence_paths": evidence_paths,
        "missing_evidence_paths": missing_evidence_paths,
        "mismatches": mismatches,
    }


def validate_conceptual_png_claim_labels(
    claim: dict[str, Any],
    claim_label: str,
) -> list[dict[str, Any]]:
    required_values: tuple[tuple[str, Any], ...] = (
        ("classification", "conceptual"),
        ("semantic_validation", "not_performed"),
        ("authenticated_claim", False),
        ("product_evidence", False),
    )
    return [
        mismatch(f"claims[{claim_label}].{field}", expected, claim.get(field))
        for field, expected in required_values
        if claim.get(field) != expected
    ]


def validate_inventoried_visual_asset(
    project_root: Path,
    asset_path: str,
    asset_type: str,
) -> dict[str, Any]:
    if asset_type == "svg":
        return validate_inventoried_svg(project_root, asset_path)
    if asset_type == "png":
        return validate_inventoried_png(project_root, asset_path)
    return {
        "path": str(project_root / asset_path),
        "asset_path": asset_path,
        "asset_type": asset_type,
        "exists": (project_root / asset_path).exists(),
        "private_path_matches": [],
        "mismatches": [mismatch(f"assets[{asset_path}].asset_type", list(VISUAL_ASSET_TYPES), asset_type)],
    }


def validate_inventoried_svg(project_root: Path, asset_path: str) -> dict[str, Any]:
    svg_path, path_mismatches = resolve_project_relative_path(
        project_root,
        asset_path,
        f"assets[{asset_path}].path",
    )
    display_path = project_root / asset_path
    report: dict[str, Any] = {
        "path": str(display_path),
        "asset_path": asset_path,
        "asset_type": "svg",
        "exists": svg_path.exists() if svg_path is not None else False,
        "valid_xml_svg": False,
        "has_title": False,
        "has_desc": False,
        "private_path_matches": [],
        "mismatches": path_mismatches,
    }

    if path_mismatches or svg_path is None:
        return report

    if not svg_path.exists():
        report["mismatches"].append(mismatch(f"assets[{asset_path}].exists", True, False))
        return report

    try:
        svg_text = svg_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        report["mismatches"].append(mismatch(f"assets[{asset_path}].text", "UTF-8 SVG text", str(exc)))
        return report

    private_path_matches = scan_private_home_paths(svg_text)
    report["private_path_matches"] = private_path_matches
    if private_path_matches:
        report["mismatches"].append(private_path_mismatch(f"assets[{asset_path}]", private_path_matches))

    try:
        svg_root = ET.fromstring(svg_text)
    except ET.ParseError as exc:
        report["mismatches"].append(mismatch(f"assets[{asset_path}].xml", "valid XML", str(exc)))
        return report

    report["valid_xml_svg"] = xml_local_name(svg_root.tag) == "svg"
    report["has_title"] = has_nonempty_svg_child(svg_root, "title")
    report["has_desc"] = has_nonempty_svg_child(svg_root, "desc")
    if not report["valid_xml_svg"]:
        report["mismatches"].append(mismatch(f"assets[{asset_path}].root", "svg", xml_local_name(svg_root.tag)))
    if not report["has_title"]:
        report["mismatches"].append(mismatch(f"assets[{asset_path}].title", "nonempty title", "missing_or_empty"))
    if not report["has_desc"]:
        report["mismatches"].append(mismatch(f"assets[{asset_path}].desc", "nonempty desc", "missing_or_empty"))
    return report


def validate_inventoried_png(project_root: Path, asset_path: str) -> dict[str, Any]:
    png_path, path_mismatches = resolve_project_relative_path(
        project_root,
        asset_path,
        f"assets[{asset_path}].path",
    )
    display_path = project_root / asset_path
    report: dict[str, Any] = {
        "path": str(display_path),
        "asset_path": asset_path,
        "asset_type": "png",
        "exists": png_path.exists() if png_path is not None else False,
        "valid_png_signature": False,
        "valid_png_structure": False,
        "valid_png_crc": False,
        "valid_png_iend": False,
        "idat_zlib_decompressible": False,
        "width": None,
        "height": None,
        "private_path_matches": [],
        "mismatches": path_mismatches,
    }

    if path_mismatches or png_path is None:
        return report

    if not png_path.exists():
        report["mismatches"].append(mismatch(f"assets[{asset_path}].exists", True, False))
        return report

    png_bytes = png_path.read_bytes()
    private_path_matches = scan_private_home_paths(png_bytes.decode("latin-1"))
    report["private_path_matches"] = private_path_matches
    if private_path_matches:
        report["mismatches"].append(private_path_mismatch(f"assets[{asset_path}]", private_path_matches))

    png_validation = validate_png_bytes(png_bytes, f"assets[{asset_path}]")
    report.update(png_validation["properties"])
    report["mismatches"].extend(png_validation["mismatches"])
    return report


def validate_png_bytes(png_bytes: bytes, field_prefix: str) -> dict[str, Any]:
    properties: dict[str, Any] = {
        "valid_png_signature": False,
        "valid_png_structure": False,
        "valid_png_crc": False,
        "valid_png_iend": False,
        "idat_zlib_decompressible": False,
        "width": None,
        "height": None,
    }
    mismatches: list[dict[str, Any]] = []

    if not png_bytes.startswith(PNG_SIGNATURE):
        mismatches.append(mismatch(f"{field_prefix}.png_signature", "PNG signature", "missing_or_invalid"))
        return {"properties": properties, "mismatches": mismatches}

    properties["valid_png_signature"] = True
    offset = len(PNG_SIGNATURE)
    chunk_index = 0
    seen_ihdr = False
    seen_idat = False
    seen_iend = False
    valid_structure = True
    valid_crc = True
    idat_parts: list[bytes] = []

    while offset < len(png_bytes):
        remaining = len(png_bytes) - offset
        if remaining < 12:
            valid_structure = False
            mismatches.append(
                mismatch(
                    f"{field_prefix}.chunks[{chunk_index}]",
                    "complete PNG chunk header/data/crc",
                    f"{remaining} trailing bytes",
                )
            )
            break

        length = int.from_bytes(png_bytes[offset : offset + 4], "big")
        chunk_type = png_bytes[offset + 4 : offset + 8]
        data_start = offset + 8
        data_end = data_start + length
        crc_end = data_end + 4
        chunk_name = chunk_type.decode("latin-1")

        if crc_end > len(png_bytes):
            valid_structure = False
            mismatches.append(
                mismatch(
                    f"{field_prefix}.chunks[{chunk_index}]",
                    "complete PNG chunk header/data/crc",
                    {"chunk_type": chunk_name, "declared_length": length},
                )
            )
            break

        chunk_data = png_bytes[data_start:data_end]
        actual_crc = int.from_bytes(png_bytes[data_end:crc_end], "big")
        expected_crc = binascii.crc32(chunk_type + chunk_data) & 0xFFFFFFFF
        if actual_crc != expected_crc:
            valid_crc = False
            mismatches.append(
                mismatch(
                    f"{field_prefix}.chunks[{chunk_index}].crc",
                    "valid PNG chunk CRC",
                    {
                        "chunk_type": chunk_name,
                        "expected_crc": expected_crc,
                        "actual_crc": actual_crc,
                    },
                )
            )

        if not is_png_chunk_type(chunk_type):
            valid_structure = False
            mismatches.append(
                mismatch(
                    f"{field_prefix}.chunks[{chunk_index}].type",
                    "four ASCII letters",
                    chunk_name,
                )
            )

        if chunk_index == 0 and chunk_type != b"IHDR":
            valid_structure = False
            mismatches.append(mismatch(f"{field_prefix}.ihdr", "first PNG chunk", chunk_name))

        if chunk_type == b"IHDR":
            if seen_ihdr:
                valid_structure = False
                mismatches.append(mismatch(f"{field_prefix}.ihdr", "single IHDR chunk", "duplicate"))
            seen_ihdr = True
            if length != 13:
                valid_structure = False
                mismatches.append(mismatch(f"{field_prefix}.ihdr", "13-byte IHDR chunk", length))
            else:
                width = properties["width"] = int.from_bytes(chunk_data[0:4], "big")
                height = properties["height"] = int.from_bytes(chunk_data[4:8], "big")
                if width <= 0 or height <= 0:
                    valid_structure = False
                    mismatches.append(
                        mismatch(
                            f"{field_prefix}.dimensions",
                            "positive width and height",
                            {"width": width, "height": height},
                        )
                    )
        elif chunk_type == b"IDAT":
            seen_idat = True
            idat_parts.append(chunk_data)
        elif chunk_type == b"IEND":
            seen_iend = True
            if length != 0:
                valid_structure = False
                mismatches.append(mismatch(f"{field_prefix}.iend", "zero-length IEND", length))
            offset = crc_end
            chunk_index += 1
            break

        offset = crc_end
        chunk_index += 1

    if not seen_ihdr:
        valid_structure = False
        mismatches.append(mismatch(f"{field_prefix}.ihdr", "PNG IHDR chunk", "missing"))
    if not seen_idat:
        valid_structure = False
        mismatches.append(mismatch(f"{field_prefix}.idat", "at least one IDAT chunk", "missing"))
    if not seen_iend:
        valid_structure = False
        mismatches.append(mismatch(f"{field_prefix}.iend", "PNG IEND chunk", "missing"))
    elif offset != len(png_bytes):
        valid_structure = False
        mismatches.append(mismatch(f"{field_prefix}.trailing_data", "no bytes after IEND", len(png_bytes) - offset))

    properties["valid_png_crc"] = valid_crc
    properties["valid_png_iend"] = seen_iend
    if idat_parts:
        try:
            decompressor = zlib.decompressobj()
            decompressor.decompress(b"".join(idat_parts))
            decompressor.flush()
            if decompressor.eof and not decompressor.unused_data:
                properties["idat_zlib_decompressible"] = True
            else:
                mismatches.append(
                    mismatch(
                        f"{field_prefix}.idat_zlib",
                        "complete zlib-decodable IDAT stream",
                        "incomplete_or_trailing_data",
                    )
                )
        except zlib.error as exc:
            mismatches.append(mismatch(f"{field_prefix}.idat_zlib", "zlib-decodable IDAT stream", str(exc)))

    properties["valid_png_structure"] = (
        valid_structure and seen_ihdr and seen_idat and seen_iend and properties["idat_zlib_decompressible"]
    )
    return {"properties": properties, "mismatches": mismatches}


def is_png_chunk_type(chunk_type: bytes) -> bool:
    return len(chunk_type) == 4 and all(65 <= byte <= 90 or 97 <= byte <= 122 for byte in chunk_type)


def resolve_project_relative_path(
    project_root: Path,
    raw_path: str,
    field: str,
) -> tuple[Path | None, list[dict[str, Any]]]:
    mismatches: list[dict[str, Any]] = []
    stripped_path = raw_path.strip()
    path = Path(stripped_path)
    windows_path = PureWindowsPath(stripped_path)

    if (
        path.is_absolute()
        or windows_path.is_absolute()
        or path.drive
        or windows_path.drive
        or stripped_path.startswith(("/", "\\"))
    ):
        mismatches.append(mismatch(field, "project-relative path", raw_path))

    if any(part == ".." for part in stripped_path.replace("\\", "/").split("/")):
        mismatches.append(mismatch(field, "project-relative path without parent traversal", raw_path))

    if mismatches:
        return None, mismatches

    candidate = project_root / path
    try:
        resolved_root = project_root.resolve()
        resolved_candidate = candidate.resolve(strict=False)
    except OSError as exc:
        mismatches.append(mismatch(field, "resolvable project path", str(exc)))
        return None, mismatches

    if not resolved_candidate.is_relative_to(resolved_root):
        mismatches.append(mismatch(field, "path resolving inside project", str(resolved_candidate)))
        return None, mismatches

    return candidate, mismatches


def scan_private_home_paths_in_json_values(value: Any, path: str = "$") -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    if isinstance(value, str):
        for private_match in scan_private_home_paths(value):
            matches.append({"path": path, **private_match})
    elif isinstance(value, list):
        for index, item in enumerate(value):
            matches.extend(scan_private_home_paths_in_json_values(item, f"{path}[{index}]"))
    elif isinstance(value, dict):
        for key, item in value.items():
            matches.extend(
                scan_private_home_paths_in_json_values(
                    item,
                    f"{path}.{format_json_path_key(key)}",
                )
            )
    return matches


def format_json_path_key(key: Any) -> str:
    key_text = str(key)
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key_text):
        return key_text
    return json.dumps(key_text)


def scan_private_home_paths(text: str) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    for pattern_name, pattern in PRIVATE_HOME_PATH_PATTERNS:
        count = len(pattern.findall(text))
        if count:
            matches.append({"pattern": pattern_name, "count": count})
    return matches


def has_nonempty_svg_child(root: ET.Element, child_name: str) -> bool:
    for element in root.iter():
        if xml_local_name(element.tag) != child_name:
            continue
        if "".join(element.itertext()).strip():
            return True
    return False


def xml_local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def mismatch(field: str, expected: Any, actual: Any) -> dict[str, Any]:
    return {"field": field, "expected": expected, "actual": actual}


def private_path_mismatch(field_prefix: str, matches: list[dict[str, Any]]) -> dict[str, Any]:
    return mismatch(
        f"{field_prefix}.private_paths",
        "no private Windows/WSL home paths",
        matches,
    )


def load_pyproject_version(path: Path) -> str:
    with path.open("rb") as handle:
        data = tomllib.load(handle)
    return str(data["project"]["version"])


def load_expected_facts(
    project_root: Path,
    *,
    include_host_adoption_proofs: bool = True,
) -> dict[str, int | float | bool]:
    benchmark_report = json.loads((project_root / "benchmark" / "latest-report.json").read_text(encoding="utf-8"))
    calibration_report = json.loads(
        (project_root / "benchmark" / "latest-calibration-report.json").read_text(encoding="utf-8")
    )
    procedure_report = json.loads(
        (project_root / "benchmark" / "latest-procedure-governance-report.json").read_text(encoding="utf-8")
    )
    signal_contention_report = json.loads(
        (project_root / "benchmark" / "latest-signal-contention-report.json").read_text(encoding="utf-8")
    )
    adversarial_report = json.loads(
        (project_root / "benchmark" / "latest-adversarial-memory-report.json").read_text(encoding="utf-8")
    )
    memory_evolution_report = json.loads(
        (project_root / "benchmark" / "latest-memory-evolution-report.json").read_text(encoding="utf-8")
    )
    review_queue_report = json.loads(
        (project_root / "benchmark" / "latest-review-queue-report.json").read_text(encoding="utf-8")
    )
    review_workflow_report = json.loads(
        (project_root / "benchmark" / "latest-review-workflow-report.json").read_text(encoding="utf-8")
    )
    task_brief_report = json.loads(
        (project_root / "benchmark" / "latest-task-brief-report.json").read_text(encoding="utf-8")
    )
    v021_report_path = project_root / "benchmark" / V021_GOVERNED_CHANGE_REPORT
    v021_report = json.loads(v021_report_path.read_text(encoding="utf-8")) if v021_report_path.exists() else None
    benchmark_summary = benchmark_report["summary"]
    calibration_summary = calibration_report["summary"]
    procedure_summary = procedure_report["summary"]
    signal_contention_summary = signal_contention_report["summary"]
    adversarial_summary = adversarial_report["summary"]
    memory_evolution_summary = memory_evolution_report["summary"]
    review_queue_summary = review_queue_report["summary"]
    review_workflow_summary = review_workflow_report["summary"]
    task_brief_summary = task_brief_report["summary"]
    expected: dict[str, int | float | bool] = {}
    for key in REQUIRED_BENCHMARK_KEYS:
        expected[key] = benchmark_summary[key]
    for key in REQUIRED_CALIBRATION_KEYS:
        expected[key] = calibration_summary[key]
    for key in REQUIRED_PROCEDURE_KEYS:
        expected[key] = procedure_summary[key]
    expected["signal_contention_case_count"] = signal_contention_summary["case_count"]
    expected["signal_contention_case_pass_rate"] = signal_contention_summary["case_pass_rate"]
    for key in REQUIRED_SIGNAL_CONTENTION_KEYS:
        if key not in expected:
            expected[key] = signal_contention_summary[key]
    expected["adversarial_case_count"] = adversarial_summary["case_count"]
    expected["adversarial_task_count"] = adversarial_summary["task_count"]
    expected["adversarial_governed_task_pass_rate"] = adversarial_summary["governed_task_pass_rate"]
    expected["adversarial_governed_blocked_record_leak_rate"] = adversarial_summary["governed_blocked_record_leak_rate"]
    expected["memory_evolution_case_count"] = memory_evolution_summary["case_count"]
    expected["memory_evolution_task_count"] = memory_evolution_summary["task_count"]
    expected["memory_evolution_governed_task_pass_rate"] = memory_evolution_summary["governed_task_pass_rate"]
    expected["memory_evolution_governed_blocked_record_leak_rate"] = memory_evolution_summary[
        "governed_blocked_record_leak_rate"
    ]
    expected["memory_evolution_governed_disposition_reason_hit_rate"] = memory_evolution_summary[
        "governed_disposition_reason_hit_rate"
    ]
    for key in REQUIRED_REVIEW_QUEUE_KEYS:
        expected[key] = review_queue_summary[key]
    for key in REQUIRED_REVIEW_WORKFLOW_KEYS:
        expected[key] = review_workflow_summary[key]
    for key in REQUIRED_TASK_BRIEF_KEYS:
        expected[key] = task_brief_summary[key]
    if include_host_adoption_proofs:
        expected.update(load_historical_host_adoption_facts(project_root))
    if v021_report is not None:
        v021_summary = v021_report["summary"]
        v021_boundaries = v021_report["boundaries"]
        expected.update(
            {
                "v021_case_count": v021_summary["case_count"],
                "v021_category_count": v021_summary["category_count"],
                "v021_flat_baseline_hazards": v021_summary["flat_baseline_hazards"],
                "v021_governed_case_pass_count": v021_summary["governed_case_pass_count"],
                "v021_governed_failures": v021_summary["governed_failures"],
                "v021_governed_checkpoint_passes": v021_summary["governed_checkpoint_passes"],
                "v021_governed_checkpoint_result_count": v021_summary["governed_checkpoint_result_count"],
                "v021_useful_current_retention_pass": v021_summary["useful_current_retention_pass"],
                "v021_suppress_all_can_pass": v021_summary["suppress_all_can_pass"],
                "v021_public_mcp_tool_count": v021_boundaries["public_mcp_tool_count"],
                "v021_public_mcp_surface_change": not v021_boundaries["public_mcp_surface_unchanged"],
                "v021_auto_writeback_count": v021_boundaries["auto_writeback_count"],
                "v021_config_write_count": v021_boundaries["config_write_count"],
                "v021_durable_live_writeback_count": v021_boundaries["durable_live_writeback_count"],
            }
        )
    return expected


def load_historical_host_adoption_facts(project_root: Path) -> dict[str, int | float | bool]:
    """Read the frozen v0.19 and v0.20 proof reports. Not part of the current Core gate."""

    v019_summary = json.loads(
        (project_root / "benchmark" / "latest-v0.19-adoption-proof-report.json").read_text(encoding="utf-8")
    )["summary"]
    v020_summary = json.loads(
        (project_root / "benchmark" / "latest-v0.20-clean-room-proof-report.json").read_text(encoding="utf-8")
    )["summary"]
    facts: dict[str, int | float | bool] = {}
    for key in REQUIRED_V019_ADOPTION_PROOF_KEYS:
        facts[key] = v019_summary[key]
    for key in REQUIRED_V020_CLEAN_ROOM_PROOF_KEYS:
        facts[key] = v020_summary[key]
    return facts


def run_historical_host_adoption_proof_check(project_root: Path) -> dict[str, Any]:
    """Validate historical adoption reports without making them a current release gate."""

    root = project_root.resolve()
    mismatches: list[dict[str, Any]] = []
    reports = (
        root / "benchmark" / "latest-v0.19-adoption-proof-report.json",
        root / "benchmark" / "latest-v0.20-clean-room-proof-report.json",
    )
    for path in reports:
        if not path.is_file():
            mismatches.append({"field": path.name, "expected": "present", "actual": "missing"})
    facts: dict[str, int | float | bool] = {}
    if not mismatches:
        try:
            facts = load_historical_host_adoption_facts(root)
        except (OSError, KeyError, json.JSONDecodeError, TypeError) as exc:
            mismatches.append(
                {"field": "historical_reports", "expected": "readable summaries", "actual": type(exc).__name__}
            )
    status_path = root / "docs" / "PRODUCTION-STATUS.md"
    if facts and status_path.is_file():
        recorded = extract_key_values(status_path.read_text(encoding="utf-8"))
        for key, expected_value in facts.items():
            actual_values = recorded.get(key, [])
            if not actual_values or any(value != expected_value for value in actual_values):
                mismatches.append(
                    {"field": key, "expected": expected_value, "actual": actual_values, "path": str(status_path)}
                )
    return {
        "name": "historical_v019_v020_host_adoption_proofs",
        "ok": not mismatches,
        "historical_only": True,
        "required_by_current_core_gate": False,
        "mismatches": mismatches,
    }


def extract_key_values(text: str) -> dict[str, list[int | float | bool]]:
    values: dict[str, list[int | float | bool]] = {}
    for match in KV_PATTERN.finditer(text):
        key = match.group("key")
        value = coerce_value(match.group("value"))
        values.setdefault(key, []).append(value)
    return values


def extract_current_test_counts(text: str) -> list[int]:
    return [int(match.group(1)) for pattern in CURRENT_TEST_COLLECTION_PATTERNS for match in pattern.finditer(text)]


def extract_public_tool_counts(text: str) -> list[int]:
    return [int(match) for match in PUBLIC_TOOL_COUNT_PATTERN.findall(text)]


def extract_readme_tool_names(text: str) -> set[str]:
    section = slice_markdown_section(text, "## MCP Tools")
    tool_names: set[str] = set()
    for line in section.splitlines():
        if not line.lstrip().startswith("-"):
            continue
        for token in TOOL_TOKEN_PATTERN.findall(line):
            if "_" in token or token in {
                "store",
                "recall",
                "browse",
                "stats",
                "forget",
                "feedback",
                "promote",
                "annotate",
                "revise",
                "export",
            }:
                tool_names.add(token)
    return tool_names


def slice_markdown_section(text: str, heading: str) -> str:
    start = text.find(heading)
    if start == -1:
        return ""
    remainder = text[start + len(heading) :]
    next_heading = remainder.find("\n## ")
    if next_heading == -1:
        return remainder
    return remainder[:next_heading]


def load_server_tool_names(path: Path) -> set[str]:
    module = ast.parse(path.read_text(encoding="utf-8"))
    function_names = {node.name for node in module.body if isinstance(node, ast.FunctionDef)}
    tool_names: set[str] = set()
    for node in module.body:
        if isinstance(node, ast.FunctionDef) and any(
            is_mcp_tool_decorator(decorator) for decorator in node.decorator_list
        ):
            tool_names.add(node.name)
            continue
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == "_PUBLIC_TOOL_HANDLERS" for target in node.targets):
            continue
        if not isinstance(node.value, ast.Tuple | ast.List):
            raise ValueError("_PUBLIC_TOOL_HANDLERS must be a tuple or list of function names")
        for item in node.value.elts:
            if not isinstance(item, ast.Name) or item.id not in function_names:
                raise ValueError("_PUBLIC_TOOL_HANDLERS must contain only defined function names")
            tool_names.add(item.id)
    return tool_names


def load_literal_module_constant(path: Path, name: str) -> object:
    """Read one static top-level module constant without importing runtime code."""

    module = ast.parse(path.read_text(encoding="utf-8"))
    matches = [
        node.value
        for node in module.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)
    ]
    if len(matches) != 1:
        raise ValueError(f"{name} must have exactly one top-level assignment")
    try:
        return ast.literal_eval(matches[0])
    except ValueError as exc:
        raise ValueError(f"{name} must have a literal value") from exc


def is_mcp_tool_decorator(node: ast.expr) -> bool:
    target = node.func if isinstance(node, ast.Call) else node
    return (
        isinstance(target, ast.Attribute)
        and isinstance(target.value, ast.Name)
        and target.value.id == "mcp"
        and target.attr == "tool"
    )


def collect_test_count(project_root: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="amb-release-contract-") as temp_dir:
        runtime_dir = Path(temp_dir)
        env = dict(os.environ)
        env.update(
            {
                "AGENT_MEMORY_BRIDGE_HOME": str(runtime_dir),
                "AGENT_MEMORY_BRIDGE_DB_PATH": str(runtime_dir / "bridge.db"),
                "AGENT_MEMORY_BRIDGE_LOG_DIR": str(runtime_dir / "logs"),
            }
        )
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", "--collect-only", "-q", "tests"],
            cwd=project_root,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
    match = re.search(r"(\d+)\s+tests collected", completed.stdout)
    if match is None:
        raise ValueError("Could not determine collected test count from pytest output.")
    return int(match.group(1))


def coerce_value(raw: str) -> int | float | bool:
    lowered = raw.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if "." in raw:
        return float(raw)
    return int(raw)
