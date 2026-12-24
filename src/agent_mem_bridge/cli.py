from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import tomllib
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Sequence

from .cross_client_activation import build_activation_receipt_from_db, render_activation_receipt_markdown
from .database_maintenance import (
    backup_database,
    checkpoint_database,
    cleanup_signals,
    inspect_database,
    rebuild_database_projections,
    restore_database,
    verify_backup,
)
from .decision_check import DEFAULT_DECISIONS_FILE, run_decisions_check, run_decisions_export
from .decision_import import run_import
from .evidence_inspect import build_memory_inspect_report, render_memory_inspect_markdown
from .first_run import build_first_run_report, render_first_run_markdown
from .index_health import inspect_indexes, rebuild_embedding_index, rebuild_fts_index
from .knowledge_explorer import (
    _build_explorer,
    render_explorer_human_markdown,
    render_explorer_technical_markdown,
)
from .memory_cli import (
    run_compile_index,
    run_log_audit,
    run_memory_audit,
    run_memory_forget,
    run_memory_list,
    run_memory_revise,
    run_memory_show,
)
from .onboarding import render_report, render_verify_success_message, run_doctor, run_verify
from .paths import (
    resolve_bridge_db_path,
    resolve_bridge_home,
    resolve_bridge_log_dir,
    resolve_repository_snapshot_root,
)
from .project_init import (
    apply_project_init,
    plan_project_init,
    project_init_success_what_line,
    render_project_init_detection,
    render_project_init_preview,
    render_project_init_success,
)
from .project_resolution import namespace_for_host_adapter, resolution_exit_code, resolve_project_context
from .repository_bootstrap import compile_repository_snapshot, render_snapshot_markdown
from .repository_snapshot_store import RepositorySnapshotStore
from .review_queue import build_review_queue_report, render_review_queue_markdown
from .review_workflow import build_review_workflow_report, render_review_workflow_markdown
from .rule_scan import add_scan_parser, run_scan
from .run_consolidation import (
    build_run_consolidation_report,
    render_run_consolidation_markdown,
    stage_run_consolidation_report,
)
from .service_lock import ServiceFileLock, ServiceLockConflict
from .storage import MemoryStore
from .task_brief import build_task_brief_report, render_task_brief_markdown


def main(argv: Sequence[str] | None = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    if not args:
        from .server import main as serve_server

        serve_server()
        return 0
    if args[0] in {"-V", "--version"}:
        print(_package_version())
        return 0

    parser = _build_parser()
    namespace = parser.parse_args(args)

    if namespace.command == "serve":
        if namespace.transport == "streamable-http":
            from .deployment_config import config_from_namespace
            from .http_transport import run_http_server

            try:
                run_http_server(config_from_namespace(namespace))
            except (OSError, ValueError):
                print("agent-memory-bridge: HTTP configuration or authority startup failed", file=sys.stderr)
                return 2
            return 0
        if any(
            getattr(namespace, key, None) is not None
            for key in ("host", "port", "allowed_host", "allowed_origin", "token_file")
        ):
            parser.error("HTTP options require --transport streamable-http")
        from .server import main as serve_server

        serve_server()
        return 0
    if namespace.command == "service":
        return _run_service(namespace)
    if namespace.command == "first-run":
        return _run_first_run(namespace)
    if namespace.command == "bootstrap-repo":
        return _run_bootstrap_repo(namespace)
    if namespace.command == "project":
        return _run_project(namespace)
    if namespace.command == "unbind-repo":
        return _run_unbind_repo(namespace)
    if namespace.command == "inspect":
        return _run_inspect(namespace)
    if namespace.command == "explore":
        return _run_explore(namespace)
    if namespace.command == "doctor":
        return _run_doctor(namespace)
    if namespace.command == "verify":
        return _run_verify(namespace)
    if namespace.command == "index-health":
        return _run_index_health(namespace)
    if namespace.command == "index-rebuild":
        return _run_index_rebuild(namespace)
    if namespace.command == "review-queue":
        return _run_review_queue(namespace)
    if namespace.command == "review-workflow":
        return _run_review_workflow(namespace)
    if namespace.command == "task-brief":
        return _run_task_brief(namespace)
    if namespace.command == "activation-receipt":
        return _run_activation_receipt(namespace)
    if namespace.command == "lifecycle-hook":
        return _run_lifecycle_hook(namespace)
    if namespace.command == "mint-verification-receipt":
        return _run_mint_verification_receipt(namespace)
    if namespace.command == "signal-repair":
        return _run_signal_repair(namespace)
    if namespace.command == "db-health":
        return _run_db_health(namespace)
    if namespace.command == "backup":
        return _run_backup(namespace)
    if namespace.command == "verify-backup":
        return _run_verify_backup(namespace)
    if namespace.command == "restore":
        return _run_restore(namespace)
    if namespace.command == "wal-checkpoint":
        return _run_wal_checkpoint(namespace)
    if namespace.command == "signal-cleanup":
        return _run_signal_cleanup(namespace)
    if namespace.command == "consolidate-runs":
        return _run_consolidate_runs(namespace)
    if namespace.command == "memory":
        return _run_memory(parser, namespace)
    if namespace.command == "audit-memory":
        return run_memory_audit(namespace)
    if namespace.command == "compile-index":
        return run_compile_index(namespace)
    if namespace.command == "audit-logs":
        return run_log_audit(namespace)
    if namespace.command == "decisions":
        return _run_decisions(namespace)
    if namespace.command == "scan":
        return run_scan(namespace)
    if namespace.command == "connect":
        return _run_connect(namespace)
    if namespace.command == "triggers":
        return _run_triggers(namespace)
    if namespace.command == "trigger-hook":
        return _run_trigger_hook(namespace)

    parser.print_help()
    return 2


def _run_memory(parser: argparse.ArgumentParser, namespace: argparse.Namespace) -> int:
    command = getattr(namespace, "memory_command", None)
    if command == "list":
        return run_memory_list(namespace)
    if command == "show":
        return run_memory_show(namespace)
    if command == "forget":
        return run_memory_forget(namespace)
    if command == "revise":
        return run_memory_revise(namespace)
    if command == "audit":
        return run_memory_audit(namespace)
    if command == "compile-index":
        return run_compile_index(namespace)
    if command == "audit-logs":
        return run_log_audit(namespace)

    print(
        "usage: agent-memory-bridge memory {list,show,forget,revise,audit,compile-index,audit-logs} ...\n\n"
        "Inspect, forget, revise, audit, compile index views, or audit logs for review candidates.",
        file=sys.stderr,
    )
    return 2


def _run_decisions(namespace: argparse.Namespace) -> int:
    command = getattr(namespace, "decisions_command", None)
    if command == "import":
        return run_import(namespace)
    if command == "export":
        return run_decisions_export(namespace)
    if command == "check":
        return run_decisions_check(namespace)
    print("usage: agent-memory-bridge decisions {import,export,check} ...", file=sys.stderr)
    return 2


def _run_lifecycle_hook(_namespace: argparse.Namespace) -> int:
    raw = sys.stdin.read()
    if not raw.strip():
        print(json.dumps({"decision": "ignore", "context": ""}))
        return 0
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        print(json.dumps({"decision": "ignore", "context": ""}))
        return 0
    if not isinstance(payload, dict):
        print(json.dumps({"decision": "ignore", "context": ""}))
        return 0
    from .lifecycle_activation import run_hook_payload

    print(json.dumps(run_hook_payload(payload), ensure_ascii=False))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Agent Memory Bridge CLI")
    subparsers = parser.add_subparsers(dest="command")

    serve_parser = subparsers.add_parser("serve", help="Start the MCP server (stdio by default).")
    serve_parser.add_argument("--transport", choices=("stdio", "streamable-http"), default="stdio")
    from .deployment_config import add_http_arguments

    add_http_arguments(serve_parser)

    service_parser = subparsers.add_parser("service", help="Run reflex and consolidation service loop.")
    service_parser.add_argument("--once", action="store_true", help="Run one service cycle and exit.")
    service_parser.add_argument(
        "--allow-multiple-services",
        action="store_true",
        help="Explicitly bypass the bridge-home singleton service lock.",
    )

    project_parser = subparsers.add_parser(
        "project",
        help="Bind a repository to a project memory name (namespace) and refresh code facts.",
    )
    project_subparsers = project_parser.add_subparsers(dest="project_command")
    project_init_parser = project_subparsers.add_parser(
        "init",
        help="Detect a repository, confirm a project memory name, refresh code facts (WHAT), and show Explore.",
    )
    project_init_parser.add_argument(
        "path",
        type=Path,
        nargs="?",
        default=Path("."),
        help="Repository directory. Defaults to the current directory.",
    )
    project_init_parser.add_argument(
        "--namespace",
        help="Explicit project memory name (namespace). Shown before writing and never silently rewritten.",
    )
    project_init_parser.add_argument(
        "--yes",
        action="store_true",
        help="Confirm the shown project memory name non-interactively. Does not create decisions (WHY).",
    )
    project_init_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show the detected repository and project memory name without writing.",
    )
    project_resolve_parser = project_subparsers.add_parser(
        "resolve",
        help="Look up the bound project memory name (namespace) for this checkout without writing.",
    )
    project_resolve_parser.add_argument(
        "path",
        type=Path,
        nargs="?",
        default=Path("."),
        help="Repository directory. Defaults to the current directory. Read-only.",
    )

    bootstrap_parser = subparsers.add_parser(
        "bootstrap-repo",
        help="Refresh code facts (WHAT) from the current clean Git commit without changing stored decisions.",
    )
    bootstrap_parser.add_argument("path", type=Path, help="Repository directory to inspect locally.")
    bootstrap_parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format.")
    bootstrap_parser.add_argument("--namespace", help="Explicit project namespace to bind to this repository.")
    bootstrap_parser.add_argument(
        "--rebind", action="store_true", help="Allow explicit replacement of an existing different namespace binding."
    )

    unbind_parser = subparsers.add_parser(
        "unbind-repo",
        help="Remove one local repository binding without deleting snapshots or stored decisions.",
    )
    unbind_parser.add_argument("--namespace", required=True, help="Project namespace to unbind locally.")
    unbind_parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format.")

    first_run_parser = subparsers.add_parser(
        "first-run",
        help="Walk through a read-only example of storing and recalling a decision without changing memory.",
    )
    first_run_parser.add_argument(
        "--namespace",
        default=None,
        help="Project namespace for the durable-memory loop (defaults to the bound repository namespace or project:demo).",
    )
    first_run_parser.add_argument(
        "--query",
        default="What should I check before submitting changes to this project?",
        help="Realistic task question for durable-memory recall.",
    )
    first_run_parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format.",
    )
    inspect_parser = subparsers.add_parser(
        "inspect",
        help="Show why a decision or rule appeared or was left out for a question (read-only).",
    )
    inspect_parser.add_argument("--namespace", required=True, help="Project namespace to inspect.")
    inspect_parser.add_argument("--query", required=True, help="Task question used by governed task memory.")
    inspect_parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format.")
    inspect_parser.add_argument(
        "--technical", action="store_true", help="Include bounded ids, reason codes, and existing selection metadata."
    )
    explore_parser = subparsers.add_parser(
        "explore",
        help="Show what AMB knows about a project: code facts (WHAT), decisions and rules (WHY), and replacements.",
    )
    explore_parser.add_argument("--namespace", required=True, help="Project namespace to explore.")
    explore_parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format.")
    explore_parser.add_argument("--limit", type=int, default=100, help="Maximum source records to project (1..500).")
    explore_parser.add_argument(
        "--technical",
        action="store_true",
        help="Render the detailed graph/audit Markdown. Valid only with --format markdown.",
    )

    doctor_parser = subparsers.add_parser("doctor", help="Run non-invasive onboarding checks.")
    doctor_parser.add_argument("--json", action="store_true", help="Emit JSON instead of plain text.")
    doctor_parser.add_argument("--url", help="Check a remote HTTP authority without opening a local database.")
    doctor_parser.add_argument("--token-file", type=Path, help="Host-local bearer credential file for --url.")
    doctor_parser.add_argument(
        "--timeout", type=float, default=15.0, help="HTTP probe timeout in seconds (default: 15)."
    )
    doctor_parser.add_argument(
        "--include-stdio",
        action="store_true",
        help="Also run an isolated stdio verify check.",
    )
    doctor_parser.add_argument(
        "--project-root",
        type=Path,
        default=Path.cwd(),
        help="Project root used for the optional stdio verify check.",
    )

    verify_parser = subparsers.add_parser("verify", help="Run isolated stdio or read-only remote HTTP checks.")
    verify_parser.add_argument("--json", action="store_true", help="Emit JSON instead of plain text.")
    verify_parser.add_argument("--url", help="Check HTTP list/call parity without writing to the authority.")
    verify_parser.add_argument("--token-file", type=Path, help="Host-local bearer credential file for --url.")
    verify_parser.add_argument(
        "--timeout", type=float, default=15.0, help="HTTP probe timeout in seconds (default: 15)."
    )
    verify_parser.add_argument(
        "--project-root",
        type=Path,
        default=Path.cwd(),
        help="Project root used to launch `python -m agent_mem_bridge`.",
    )
    verify_parser.add_argument(
        "--runtime-dir",
        type=Path,
        default=None,
        help="Optional runtime directory. Defaults to an isolated temporary directory.",
    )

    index_health_parser = subparsers.add_parser("index-health", help="Inspect derived FTS and embedding index health.")
    index_health_parser.add_argument("--json", action="store_true", help="Emit JSON instead of plain text.")
    index_health_parser.add_argument(
        "--strict-embeddings",
        action="store_true",
        help="Also require the optional semantic sidecar to be fully populated.",
    )

    index_rebuild_parser = subparsers.add_parser(
        "index-rebuild", help="Rebuild derived indexes without changing memory rows."
    )
    index_rebuild_parser.add_argument("--json", action="store_true", help="Emit JSON instead of plain text.")
    index_rebuild_parser.add_argument("--fts", action="store_true", help="Rebuild the FTS5 derived index.")
    index_rebuild_parser.add_argument(
        "--embeddings", action="store_true", help="Rebuild the local semantic sidecar index."
    )

    review_queue_parser = subparsers.add_parser(
        "review-queue",
        help="Render a read-only operator review queue for staged and dispositioned memory records.",
    )
    review_queue_parser.add_argument("--namespace", required=True, help="Namespace to inspect.")
    review_queue_parser.add_argument("--limit", type=int, default=100, help="Maximum rows/items to scan and return.")
    review_queue_parser.add_argument(
        "--include-closed",
        action="store_true",
        help="Include closed review receipts in addition to open/actionable items.",
    )
    review_queue_parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format.",
    )
    review_workflow_parser = subparsers.add_parser(
        "review-workflow",
        help="Render a proposal-only human workflow plan from the operator review queue.",
    )
    review_workflow_parser.add_argument("--namespace", required=True, help="Namespace to inspect.")
    review_workflow_parser.add_argument("--limit", type=int, default=100, help="Maximum rows/items to scan and return.")
    review_workflow_parser.add_argument(
        "--include-closed",
        action="store_true",
        help="Include closed review receipts in addition to open/actionable items.",
    )
    review_workflow_parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format.",
    )
    task_brief_parser = subparsers.add_parser(
        "task-brief",
        help="Render a read-only Task Brief from task memory, review queue, and active signals.",
    )
    task_brief_parser.add_argument("--namespace", required=True, help="Project namespace to inspect.")
    task_brief_parser.add_argument("--query", required=True, help="Task query used to assemble task memory.")
    task_brief_parser.add_argument(
        "--global-namespace",
        default="global",
        help="Global namespace used for supporting task memory.",
    )
    task_brief_parser.add_argument(
        "--review-limit",
        type=int,
        default=100,
        help="Maximum review-queue rows/items to scan.",
    )
    task_brief_parser.add_argument(
        "--signal-limit",
        type=int,
        default=20,
        help="Maximum active signals to include.",
    )
    task_brief_parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format.",
    )
    activation_receipt_parser = subparsers.add_parser(
        "activation-receipt",
        help="Render a read-only cross-client activation receipt for a correlation id.",
    )
    subparsers.add_parser(
        "lifecycle-hook",
        help="Evaluate one optional lifecycle event from stdin.",
    )
    activation_receipt_parser.add_argument("--namespace", required=True, help="Namespace to inspect.")
    activation_receipt_parser.add_argument("--correlation-id", required=True, help="Correlation id to inspect.")
    activation_receipt_parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format.",
    )
    verification_receipt_parser = subparsers.add_parser(
        "mint-verification-receipt",
        help="Mint one bounded human/operator governed-run verification receipt.",
    )
    verification_receipt_parser.add_argument(
        "--workspace-key", required=True, help="Declared workspace that owns the run."
    )
    verification_receipt_parser.add_argument("--run-id", required=True, help="Server-minted governed run id.")
    verification_receipt_parser.add_argument(
        "--preflight-event-id", required=True, help="Approved same-run governed preflight_review event id."
    )
    verification_receipt_parser.add_argument(
        "--evaluator-digest", required=True, help="Lowercase SHA-256 digest of the human review protocol."
    )
    verification_receipt_parser.add_argument(
        "--evaluator-version", required=True, help="Bounded human review protocol version."
    )
    verification_receipt_parser.add_argument(
        "--criterion-results-json",
        required=True,
        help="JSON array with one passed/failed result and evidence_refs for every criterion.",
    )
    verification_receipt_parser.add_argument(
        "--evidence-json", required=True, help="JSON array of bounded human review evidence references."
    )
    verification_receipt_parser.add_argument(
        "--result",
        default="verified_success",
        choices=("verified_success", "failed", "partial_success"),
        help="Receipt result; verified_success requires every criterion to pass.",
    )
    verification_receipt_parser.add_argument(
        "--actor", required=True, help="Human/operator identity recorded on the receipt."
    )
    verification_receipt_parser.add_argument(
        "--json", action="store_true", help="Emit JSON instead of a compact receipt line."
    )
    signal_repair_parser = subparsers.add_parser(
        "signal-repair",
        help="Reset one stuck claimed handoff message (signal) back to pending with an audit receipt.",
    )
    signal_repair_parser.add_argument("--id", required=True, help="Exact malformed Signal id to repair.")
    signal_repair_parser.add_argument("--reason", required=True, help="Required operator repair reason.")
    signal_repair_parser.add_argument("--actor", default=None, help="Optional operator identity for the receipt.")
    signal_repair_parser.add_argument("--json", action="store_true", help="Emit JSON instead of plain text.")

    db_health_parser = subparsers.add_parser(
        "db-health",
        help="Inspect SQLite integrity, foreign keys, persisted JSON/vector state, and capacity metrics.",
    )
    db_health_parser.add_argument(
        "--full", action="store_true", help="Run full integrity_check instead of quick_check."
    )
    db_health_parser.add_argument(
        "--repair-projections",
        action="store_true",
        help="Rebuild content hashes, typed projections, edges, tags, and FTS before inspection.",
    )
    db_health_parser.add_argument("--json", action="store_true", help="Emit JSON instead of plain text.")

    backup_parser = subparsers.add_parser("backup", help="Create a consistent SQLite backup using the backup API.")
    backup_parser.add_argument("--output", type=Path, required=True, help="Backup database output path.")
    backup_parser.add_argument("--force", action="store_true", help="Allow replacing an existing backup file.")
    backup_parser.add_argument("--full-verify", action="store_true", help="Run full integrity_check on the backup.")
    backup_parser.add_argument("--json", action="store_true", help="Emit JSON instead of plain text.")

    verify_backup_parser = subparsers.add_parser("verify-backup", help="Verify a backup without restoring it.")
    verify_backup_parser.add_argument("--input", type=Path, required=True, help="Backup database path.")
    verify_backup_parser.add_argument(
        "--quick", action="store_true", help="Use quick_check instead of full integrity_check."
    )
    verify_backup_parser.add_argument("--json", action="store_true", help="Emit JSON instead of plain text.")

    restore_parser = subparsers.add_parser("restore", help="Restore a verified backup to the configured database path.")
    restore_parser.add_argument("--input", type=Path, required=True, help="Backup database path.")
    restore_parser.add_argument(
        "--target",
        type=Path,
        default=resolve_bridge_db_path(),
        help="Target database path. Defaults to the configured bridge database.",
    )
    restore_parser.add_argument("--force", action="store_true", help="Replace an existing target after preserving it.")
    restore_parser.add_argument("--json", action="store_true", help="Emit JSON instead of plain text.")

    checkpoint_parser = subparsers.add_parser("wal-checkpoint", help="Run an explicit SQLite WAL checkpoint.")
    checkpoint_parser.add_argument(
        "--mode",
        choices=("passive", "full", "restart", "truncate"),
        default="passive",
        help="SQLite checkpoint mode.",
    )
    checkpoint_parser.add_argument("--json", action="store_true", help="Emit JSON instead of plain text.")

    cleanup_parser = subparsers.add_parser(
        "signal-cleanup",
        help="Preview or delete old completed and expired handoff messages (signals).",
    )
    cleanup_parser.add_argument("--acked-older-than-days", type=float, default=30.0)
    cleanup_parser.add_argument("--expired-older-than-days", type=float, default=7.0)
    cleanup_parser.add_argument("--limit", type=int, default=1_000)
    cleanup_parser.add_argument("--apply", action="store_true", help="Delete matching Signals; default is dry-run.")
    cleanup_parser.add_argument("--json", action="store_true", help="Emit JSON instead of plain text.")

    run_consolidation_parser = subparsers.add_parser(
        "consolidate-runs",
        help="Scan completed tracked work runs (episodes) and propose review-inbox lesson candidates.",
    )
    run_consolidation_parser.add_argument("--shadow", action="store_true", help="Required safety acknowledgement.")
    run_consolidation_parser.add_argument("--workspace-key", required=True, help="Workspace key to inspect.")
    run_consolidation_parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Internal read-only page size (1..500); the command scans the full workspace.",
    )
    run_consolidation_parser.add_argument(
        "--stage",
        action="store_true",
        help="Stage eligible results only in the hidden learning-candidate review lane.",
    )
    run_consolidation_parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format.",
    )

    memory_parser = subparsers.add_parser(
        "memory",
        help="List, show, forget, revise, or audit durable memories directly from the terminal.",
    )
    memory_subparsers = memory_parser.add_subparsers(dest="memory_command")

    memory_list_parser = memory_subparsers.add_parser(
        "list",
        help="List durable memories in a namespace or across all namespaces.",
    )
    memory_list_parser.add_argument(
        "--namespace",
        help="Namespace to list. Defaults to the bound repository namespace or project:demo.",
    )
    memory_list_parser.add_argument(
        "--all",
        action="store_true",
        help="List memories across all namespaces.",
    )
    memory_list_parser.add_argument(
        "--kind",
        choices=("memory", "signal"),
        default=None,
        help="Filter by kind (default: memory).",
    )
    memory_list_parser.add_argument(
        "--query",
        "-q",
        default="",
        help="Optional text filter.",
    )
    memory_list_parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Maximum number of memories to return (default: 20).",
    )
    memory_list_parser.add_argument(
        "--include-superseded",
        action="store_true",
        help="Include superseded predecessor records in the listing.",
    )
    memory_list_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON instead of formatted text.",
    )
    memory_list_parser.add_argument(
        "--url",
        help="Connect to a remote HTTP authority instead of local database.",
    )
    memory_list_parser.add_argument(
        "--token-file",
        type=Path,
        help="Host-local bearer credential file for --url.",
    )

    memory_show_parser = memory_subparsers.add_parser(
        "show",
        help="Show a single memory by ID.",
    )
    memory_show_parser.add_argument(
        "id",
        help="Memory ID to display.",
    )
    memory_show_parser.add_argument(
        "--namespace",
        help="Namespace to search for memory ID. Defaults to bound repository namespace or project:demo.",
    )
    memory_show_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON instead of formatted text.",
    )
    memory_show_parser.add_argument(
        "--url",
        help="Connect to a remote HTTP authority instead of local database.",
    )
    memory_show_parser.add_argument(
        "--token-file",
        type=Path,
        help="Host-local bearer credential file for --url.",
    )

    memory_forget_parser = memory_subparsers.add_parser(
        "forget",
        help="Forget and tombstone a memory by ID.",
    )
    memory_forget_parser.add_argument(
        "id",
        help="Memory ID to forget.",
    )
    memory_forget_parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Confirm deletion without prompting.",
    )
    memory_forget_parser.add_argument(
        "--reason",
        default="cli",
        help="Reason for deletion.",
    )
    memory_forget_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON receipt instead of formatted text.",
    )
    memory_forget_parser.add_argument(
        "--url",
        help="Connect to a remote HTTP authority instead of local database.",
    )
    memory_forget_parser.add_argument(
        "--token-file",
        type=Path,
        help="Host-local bearer credential file for --url.",
    )

    memory_revise_parser = memory_subparsers.add_parser(
        "revise",
        help="Revise an existing memory with successor content.",
    )
    memory_revise_parser.add_argument(
        "id",
        help="Target memory ID to supersede.",
    )
    memory_revise_parser.add_argument(
        "--content",
        required=True,
        help="New replacement content.",
    )
    memory_revise_parser.add_argument(
        "--title",
        help="Optional replacement title.",
    )
    memory_revise_parser.add_argument(
        "--tag",
        action="append",
        dest="tags",
        help="Optional tags (repeatable).",
    )
    memory_revise_parser.add_argument(
        "--reason",
        default="cli revision",
        help="Optional reason for the revision.",
    )
    memory_revise_parser.add_argument(
        "--actor",
        default="operator",
        help="Actor recording the revision (default: operator).",
    )
    memory_revise_parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Confirm revision without prompting.",
    )
    memory_revise_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON instead of formatted text.",
    )
    memory_revise_parser.add_argument(
        "--url",
        help="Connect to a remote HTTP authority instead of local database.",
    )
    memory_revise_parser.add_argument(
        "--token-file",
        type=Path,
        help="Host-local bearer credential file for --url.",
    )

    memory_audit_parser = memory_subparsers.add_parser(
        "audit",
        help="Audit durable memories against live repository state and dependencies.",
    )
    memory_audit_parser.add_argument(
        "--namespace",
        help="Namespace to audit (defaults to bound repository namespace).",
    )
    memory_audit_parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Maximum candidates to inspect/stage (default: 20).",
    )
    memory_audit_parser.add_argument(
        "--stage",
        action="store_true",
        help="Stage eligible candidates with candidate_status=needs_review in the hidden review queue.",
    )
    memory_audit_parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format.",
    )
    memory_audit_parser.add_argument(
        "--path",
        type=Path,
        default=None,
        help="Repository root path to compare against (defaults to current checkout).",
    )

    memory_compile_index_parser = memory_subparsers.add_parser(
        "compile-index",
        help="Compile an operator-visible, compact Markdown index (<=200 lines / <=25KB).",
    )
    memory_compile_index_parser.add_argument(
        "--namespace",
        help="Namespace to index (defaults to bound repository namespace).",
    )
    memory_compile_index_parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output file path (defaults to stdout).",
    )
    memory_compile_index_parser.add_argument(
        "--max-lines",
        type=int,
        default=200,
        help="Hard ceiling on output lines (default: 200, min: 10, max: 200).",
    )
    memory_compile_index_parser.add_argument(
        "--max-bytes",
        type=int,
        default=25600,
        help="Hard ceiling on output bytes (default: 25600, min: 1024, max: 25600).",
    )
    memory_compile_index_parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format.",
    )
    memory_compile_index_parser.add_argument(
        "--no-fail-open",
        action="store_false",
        dest="fail_open",
        default=True,
        help="Exit with error on missing store instead of failing open.",
    )

    memory_audit_logs_parser = memory_subparsers.add_parser(
        "audit-logs",
        help="Audit an operator-provided session log and stage candidate lessons.",
    )
    memory_audit_logs_parser.add_argument("log_file", type=Path, help="Path to transcript or log file.")
    memory_audit_logs_parser.add_argument(
        "--namespace", help="Target namespace (defaults to bound repository namespace)."
    )
    memory_audit_logs_parser.add_argument(
        "--limit", type=int, default=10, help="Maximum candidates to extract/stage (default: 10)."
    )
    memory_audit_logs_parser.add_argument(
        "--stage",
        action="store_true",
        help="Stage candidates into the review queue with candidate_status=needs_review.",
    )
    memory_audit_logs_parser.add_argument(
        "--format", choices=("markdown", "json"), default="markdown", help="Output format."
    )

    audit_memory_parser = subparsers.add_parser(
        "audit-memory",
        help="Audit durable memories against live repository state and dependencies.",
    )
    audit_memory_parser.add_argument(
        "--namespace",
        help="Namespace to audit (defaults to bound repository namespace).",
    )
    audit_memory_parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Maximum candidates to inspect/stage (default: 20).",
    )
    audit_memory_parser.add_argument(
        "--stage",
        action="store_true",
        help="Stage eligible candidates with candidate_status=needs_review in the hidden review queue.",
    )
    audit_memory_parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format.",
    )
    audit_memory_parser.add_argument(
        "--path",
        type=Path,
        default=None,
        help="Repository root path to compare against (defaults to current checkout).",
    )

    compile_index_parser = subparsers.add_parser(
        "compile-index",
        help="Compile an operator-visible, compact Markdown index (<=200 lines / <=25KB).",
    )
    compile_index_parser.add_argument(
        "--namespace",
        help="Namespace to index (defaults to bound repository namespace).",
    )
    compile_index_parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output file path (defaults to stdout).",
    )
    compile_index_parser.add_argument(
        "--max-lines",
        type=int,
        default=200,
        help="Hard ceiling on output lines (default: 200, min: 10, max: 200).",
    )
    compile_index_parser.add_argument(
        "--max-bytes",
        type=int,
        default=25600,
        help="Hard ceiling on output bytes (default: 25600, min: 1024, max: 25600).",
    )
    compile_index_parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format.",
    )
    compile_index_parser.add_argument(
        "--no-fail-open",
        action="store_false",
        dest="fail_open",
        default=True,
        help="Exit with error on missing store instead of failing open.",
    )

    audit_logs_parser = subparsers.add_parser(
        "audit-logs",
        help="Audit an operator-provided session log and stage candidate lessons.",
    )
    audit_logs_parser.add_argument("log_file", type=Path, help="Path to transcript or log file.")
    audit_logs_parser.add_argument("--namespace", help="Target namespace (defaults to bound repository namespace).")
    audit_logs_parser.add_argument(
        "--limit", type=int, default=10, help="Maximum candidates to extract/stage (default: 10)."
    )
    audit_logs_parser.add_argument(
        "--stage",
        action="store_true",
        help="Stage candidates into the review queue with candidate_status=needs_review.",
    )
    audit_logs_parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format.")

    add_scan_parser(subparsers)

    decisions_parser = subparsers.add_parser(
        "decisions",
        help="Import decisions from CLAUDE.md/AGENTS.md/ADRs, export them for the repo, or check a change against them.",
    )
    decisions_subparsers = decisions_parser.add_subparsers(dest="decisions_command")

    import_parser = decisions_subparsers.add_parser(
        "import",
        help="Turn rules in CLAUDE.md, AGENTS.md and ADRs into decisions (preview first, save what you pick).",
    )
    import_parser.add_argument(
        "paths",
        nargs="*",
        help="Files or ADR folders to read (default: CLAUDE.md, AGENTS.md and docs/adr or docs/decisions here).",
    )
    import_parser.add_argument(
        "--namespace", help="Target namespace (default: bound namespace, else project:<folder>)."
    )
    import_choice = import_parser.add_mutually_exclusive_group()
    import_choice.add_argument("--yes", action="store_true", help="Save every rule found.")
    import_choice.add_argument("--only", metavar="1,3,5-7", help="Save only these numbers from the preview.")
    import_parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format.")

    export_parser = decisions_subparsers.add_parser(
        "export",
        help="Write the current decisions to a Markdown file to commit (default: .amb/decisions.md).",
    )
    export_parser.add_argument(
        "--namespace", help="Source namespace (default: bound namespace, else project:<folder>)."
    )
    export_parser.add_argument("--output", default=DEFAULT_DECISIONS_FILE, help="File to write.")

    check_parser = decisions_subparsers.add_parser(
        "check",
        help="Report changed files that a decision forbids or applies to.",
    )
    check_source = check_parser.add_mutually_exclusive_group(required=True)
    check_source.add_argument("--base", help="Compare HEAD with this git ref, e.g. origin/main.")
    check_source.add_argument(
        "--changes", help="File of `git diff --name-status` lines, or - for stdin (used by the GitHub Action)."
    )
    check_parser.add_argument("--file", default=DEFAULT_DECISIONS_FILE, help="Exported decisions file.")
    check_parser.add_argument(
        "--fail-on-conflict", action="store_true", help="Exit 1 when a change adds or edits a forbidden file."
    )
    check_parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format.")

    connect_parser = subparsers.add_parser(
        "connect",
        help="Connect Claude Code, Cursor, Codex, Cline, or VS Code and verify MCP store/recall.",
    )
    connect_parser.add_argument(
        "client",
        nargs="?",
        default=None,
        help="Target client: claude-code, cursor, codex, cline, or vscode.",
    )
    connect_parser.add_argument(
        "--scope",
        choices=("project", "user"),
        default="project",
        help="Write/check project-local or user-level client config (default: project).",
    )
    connect_parser.add_argument("--home", type=Path, default=None, help="Shared AGENT_MEMORY_BRIDGE_HOME directory.")
    connect_parser.add_argument("--config-path", type=Path, default=None, help="Explicit client config file path.")
    connect_parser.add_argument("--url", default=None, help="Optional remote HTTP authority URL.")
    connect_parser.add_argument("--token-file", type=Path, default=None, help="Bearer token file for --url.")
    connect_parser.add_argument(
        "--allow-project-token",
        action="store_true",
        help="Allow writing a bearer token from --token-file into a project-scoped config file (ensure it is gitignored).",
    )
    connect_parser.add_argument(
        "--vscode-format",
        choices=("servers", "copilot"),
        default="servers",
        help="VS Code config format: workspace .vscode/mcp.json (`servers`) or Copilot `.mcp.json` (`copilot`).",
    )
    connect_parser.add_argument("--check", action="store_true", help="Run the 3-tier connection check without writing.")
    connect_parser.add_argument(
        "--bridge-check",
        action="store_true",
        help="Run the two-client bridge acceptance test (store in Client A, recall in Client B).",
    )
    connect_parser.add_argument("--from-client", default="claude-code", help="Writer client for --bridge-check.")
    connect_parser.add_argument("--to-client", default="cursor", help="Reader client for --bridge-check.")
    connect_parser.add_argument("--namespace", default="project:bridge-check", help="Namespace for --bridge-check.")
    connect_parser.add_argument("--force", action="store_true", help="Allow replacing an existing HTTP/stdio entry.")
    connect_parser.add_argument(
        "--dry-run", action="store_true", help="Preview the merged client config without writing."
    )
    connect_parser.add_argument("--yes", "-y", action="store_true", help="Apply non-interactively.")
    connect_parser.add_argument("--json", action="store_true", help="Emit JSON instead of Markdown.")

    triggers_parser = subparsers.add_parser(
        "triggers",
        help="Inspect the 6x6 client trigger matrix, install trigger reminders, or run self-tests.",
    )
    triggers_subparsers = triggers_parser.add_subparsers(dest="triggers_command")
    triggers_matrix_parser = triggers_subparsers.add_parser(
        "matrix",
        help="Show the 6x6 per-client trigger capability matrix (native, deferred, trust-gated, instruction).",
    )
    triggers_matrix_parser.add_argument("--client", default=None, help="Optional single client filter.")
    triggers_matrix_parser.add_argument("--json", action="store_true", help="Emit JSON instead of Markdown.")

    triggers_install_parser = triggers_subparsers.add_parser(
        "install",
        help="Install per-client trigger hooks or managed instruction rules.",
    )
    triggers_install_parser.add_argument(
        "client",
        help="Client: claude-code, cursor, codex, cline, vscode, or opencode.",
    )
    triggers_install_parser.add_argument(
        "--scope",
        choices=("project", "user"),
        default="project",
        help="Target project-local or user-level hooks/rules (default: project).",
    )
    triggers_install_parser.add_argument("--dry-run", action="store_true", help="Preview without writing files.")
    triggers_install_parser.add_argument("--yes", "-y", action="store_true", help="Apply non-interactively.")
    triggers_install_parser.add_argument("--json", action="store_true", help="Emit JSON instead of plain text.")

    triggers_test_parser = triggers_subparsers.add_parser(
        "test",
        help="Run the synthetic multi-turn trigger self-test for a client.",
    )
    triggers_test_parser.add_argument(
        "client",
        help="Client: claude-code, cursor, codex, cline, vscode, or opencode.",
    )
    triggers_test_parser.add_argument(
        "--scope",
        choices=("project", "user"),
        default="project",
        help="Target project-local or user-level installed triggers (default: project).",
    )
    triggers_test_parser.add_argument("--json", action="store_true", help="Emit JSON instead of plain text.")

    trigger_hook_parser = subparsers.add_parser(
        "trigger-hook",
        help="Translate one client hook event on stdin into a host-specific reminder response.",
    )
    trigger_hook_parser.add_argument(
        "--client",
        required=True,
        help="Host client: claude-code, cursor, codex, cline, vscode, or opencode.",
    )
    return parser


def _confirm_setup_mutation(prompt: str) -> bool:
    try:
        return input(prompt).strip().lower() in {"y", "yes"}
    except EOFError:
        return False


def _resolve_first_run_namespace(explicit_namespace: str | None) -> str:
    if explicit_namespace is not None:
        return explicit_namespace
    resolved = resolve_project_context(Path.cwd(), snapshot_root=resolve_repository_snapshot_root())
    return namespace_for_host_adapter(resolved) or "project:demo"


def _run_first_run(namespace: argparse.Namespace) -> int:
    store = MemoryStore.from_env()
    report = build_first_run_report(
        store,
        namespace=_resolve_first_run_namespace(namespace.namespace),
        query=namespace.query,
    )
    if namespace.format == "json":
        print(json.dumps(report, indent=2))
    else:
        print(render_first_run_markdown(report))
    return 0


def _run_doctor(namespace: argparse.Namespace) -> int:
    if namespace.url and namespace.include_stdio:
        print("agent-memory-bridge: --url cannot be combined with --include-stdio", file=sys.stderr)
        return 2
    report = run_doctor(
        include_stdio=namespace.include_stdio,
        project_root=namespace.project_root,
        url=namespace.url,
        token_file=namespace.token_file,
        timeout=namespace.timeout,
    )
    if namespace.json:
        print(json.dumps(report, indent=2))
    else:
        print(render_report(report))
    return 0 if report["ok"] else 1


def _run_verify(namespace: argparse.Namespace) -> int:
    if namespace.url and namespace.runtime_dir:
        print("agent-memory-bridge: --url cannot be combined with --runtime-dir", file=sys.stderr)
        return 2
    report = run_verify(
        project_root=namespace.project_root,
        runtime_dir=namespace.runtime_dir,
        url=namespace.url,
        token_file=namespace.token_file,
        timeout=namespace.timeout,
    )
    if namespace.json:
        print(json.dumps(report, indent=2))
    else:
        print(render_verify_success_message(report))
        print(render_report(report))
    return 0 if report["ok"] else 1


def _run_service(namespace: argparse.Namespace) -> int:
    from .service import run_service

    try:
        result = run_service(
            once=namespace.once,
            allow_multiple_services=namespace.allow_multiple_services,
        )
    except ServiceLockConflict as exc:
        print(f"agent-memory-bridge: {exc}", file=sys.stderr)
        return 3
    except ValueError as exc:
        print(f"agent-memory-bridge: service configuration error: {exc}", file=sys.stderr)
        return 2
    if namespace.once and result is not None and any(item.get("status") == "failed" for item in result.values()):
        return 1
    return 0


def _run_index_health(namespace: argparse.Namespace) -> int:
    store = MemoryStore.from_env()
    with store._connect() as conn:
        report = inspect_indexes(conn)
    if namespace.json:
        print(json.dumps(report, indent=2))
    else:
        print(_render_index_health(report))
    healthy = _index_health_ok(report, strict_embeddings=namespace.strict_embeddings)
    return 0 if healthy else 1


def _run_index_rebuild(namespace: argparse.Namespace) -> int:
    rebuild_fts = bool(namespace.fts)
    rebuild_embeddings = bool(namespace.embeddings)
    if not rebuild_fts and not rebuild_embeddings:
        rebuild_fts = True
        rebuild_embeddings = True
    try:
        with ServiceFileLock(resolve_bridge_home() / "service.lock"):
            store = MemoryStore.from_env()
            with store._connect() as conn:
                if rebuild_fts:
                    report = rebuild_fts_index(conn)
                else:
                    report = inspect_indexes(conn)
                conn.commit()
            if rebuild_embeddings:
                with store._connect() as conn:
                    report = rebuild_embedding_index(conn)
                    conn.commit()
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(f"agent-memory-bridge: index rebuild failed: {exc}", file=sys.stderr)
        return 1
    if namespace.json:
        print(json.dumps(report, indent=2))
    else:
        print(_render_index_health(report))
    healthy = bool(report["fts"]["healthy"])
    if rebuild_embeddings:
        healthy = healthy and bool(report["embeddings"]["healthy"])
    return 0 if healthy else 1


def _run_project(namespace: argparse.Namespace) -> int:
    command = getattr(namespace, "project_command", None)
    if command == "init":
        return _run_project_init(namespace)
    if command == "resolve":
        return _run_project_resolve(namespace)
    print(
        "usage: agent-memory-bridge project init [path] [--namespace NAME] [--yes] [--dry-run]\n"
        "       agent-memory-bridge project resolve [path]",
        file=sys.stderr,
    )
    return 2


def _run_project_resolve(namespace: argparse.Namespace) -> int:
    result = resolve_project_context(namespace.path, snapshot_root=resolve_repository_snapshot_root())
    print(json.dumps(result, indent=2, sort_keys=True))
    return resolution_exit_code(result)


def _run_project_init(namespace: argparse.Namespace) -> int:
    snapshot_root = resolve_repository_snapshot_root()
    try:
        plan = plan_project_init(namespace.path, namespace=namespace.namespace, snapshot_root=snapshot_root)
    except ValueError as exc:
        print(f"agent-memory-bridge: project init failed: {exc}", file=sys.stderr)
        return 2
    if plan.blocking_error:
        print(render_project_init_preview(plan) if namespace.dry_run else render_project_init_detection(plan), end="")
        return 1
    if namespace.dry_run:
        print(render_project_init_preview(plan), end="")
        return 0
    print(render_project_init_detection(plan), end="")
    if not namespace.yes:
        if not _confirm_setup_mutation("Use this namespace? [y/N] "):
            print("No changes were made.")
            return 0
    try:
        result = apply_project_init(plan, snapshot_root=snapshot_root)
    except ValueError as exc:
        print(f"agent-memory-bridge: project init failed: {exc}", file=sys.stderr)
        return 1
    applied_action = str(result.get("action") or "bootstrap")
    try:
        print(
            render_project_init_success(plan, snapshot_root=snapshot_root, action=applied_action),
            end="",
        )
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(project_init_success_what_line(applied_action))
        print(f"Human-first Explore could not be rendered: {exc}", file=sys.stderr)
        return 0
    return 0


def _run_bootstrap_repo(namespace: argparse.Namespace) -> int:
    snapshot = compile_repository_snapshot(namespace.path)
    if namespace.namespace:
        store = RepositorySnapshotStore(resolve_repository_snapshot_root())
        stored = store.save_snapshot(snapshot)
        if snapshot.get("binding") != "git_commit":
            stored["binding_action"] = "not_bound"
        else:
            stored["binding_action"] = store.bind_namespace(
                namespace.namespace,
                str(stored["repository_id"]),
                allow_rebind=namespace.rebind,
            )
        snapshot = stored
    if namespace.format == "json":
        print(json.dumps(snapshot, indent=2, sort_keys=True))
    else:
        print(render_snapshot_markdown(snapshot), end="")
        if namespace.namespace:
            action = snapshot.get("binding_action")
            print(f"Namespace binding: {json.dumps(action, sort_keys=True)}")
    return 0


def _run_unbind_repo(namespace: argparse.Namespace) -> int:
    store = RepositorySnapshotStore(resolve_repository_snapshot_root())
    removed = store.unbind_namespace(namespace.namespace)
    result = {"namespace": namespace.namespace.strip(), "unbound": removed, "memory_unchanged": True}
    if namespace.format == "json":
        print(json.dumps(result, sort_keys=True))
    else:
        print(f"Namespace: {result['namespace']}\nUnbound: {str(removed).lower()}\nMemory unchanged: true")
    return 0


def _run_explore(namespace: argparse.Namespace) -> int:
    if getattr(namespace, "technical", False) and namespace.format == "json":
        print("--technical is only valid with --format markdown", file=sys.stderr)
        return 2
    try:
        build = _build_explorer(
            namespace=namespace.namespace,
            snapshot_root=resolve_repository_snapshot_root(),
            limit=namespace.limit,
        )
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(f"agent-memory-bridge: explore failed: {exc}", file=sys.stderr)
        return 1
    if namespace.format == "json":
        print(json.dumps(build.projection, indent=2, sort_keys=True))
    elif getattr(namespace, "technical", False):
        print(render_explorer_technical_markdown(build.projection), end="")
    else:
        print(render_explorer_human_markdown(build), end="")
    return 0


def _run_inspect(namespace: argparse.Namespace) -> int:
    store = MemoryStore.from_env()
    repository_store = RepositorySnapshotStore(resolve_repository_snapshot_root())
    repository_snapshot = repository_store.load_bound_snapshot(namespace.namespace)
    report = build_memory_inspect_report(
        store,
        namespace=namespace.namespace,
        query=namespace.query,
        technical=namespace.technical,
        repository_snapshot=repository_snapshot,
    )
    if namespace.format == "json":
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(render_memory_inspect_markdown(report), end="")
    return 0


def _run_review_queue(namespace: argparse.Namespace) -> int:
    store = MemoryStore.from_env()
    report = build_review_queue_report(
        store,
        namespace=namespace.namespace,
        limit=namespace.limit,
        include_closed=namespace.include_closed,
    )
    if namespace.format == "json":
        print(json.dumps(report, indent=2))
    else:
        print(render_review_queue_markdown(report))
    return 0


def _run_review_workflow(namespace: argparse.Namespace) -> int:
    store = MemoryStore.from_env()
    report = build_review_workflow_report(
        store,
        namespace=namespace.namespace,
        limit=namespace.limit,
        include_closed=namespace.include_closed,
    )
    if namespace.format == "json":
        print(json.dumps(report, indent=2))
    else:
        print(render_review_workflow_markdown(report))
    return 0


def _run_task_brief(namespace: argparse.Namespace) -> int:
    store = MemoryStore.from_env()
    report = build_task_brief_report(
        store,
        query=namespace.query,
        namespace=namespace.namespace,
        global_namespace=namespace.global_namespace,
        review_limit=namespace.review_limit,
        signal_limit=namespace.signal_limit,
    )
    if namespace.format == "json":
        print(json.dumps(report, indent=2))
    else:
        print(render_task_brief_markdown(report))
    return 0


def _run_activation_receipt(namespace: argparse.Namespace) -> int:
    receipt = build_activation_receipt_from_db(
        resolve_bridge_db_path(),
        namespace=namespace.namespace,
        correlation_id=namespace.correlation_id,
    )
    if namespace.format == "json":
        print(json.dumps(receipt, indent=2))
    else:
        print(render_activation_receipt_markdown(receipt))
    return 0 if receipt["status"] == "pass" else 1


def _run_mint_verification_receipt(namespace: argparse.Namespace) -> int:
    try:
        criterion_results = json.loads(namespace.criterion_results_json)
        evidence = json.loads(namespace.evidence_json)
    except json.JSONDecodeError as exc:
        print(f"agent-memory-bridge: invalid receipt JSON: {exc.msg}", file=sys.stderr)
        return 2
    if not isinstance(criterion_results, list) or not isinstance(evidence, list):
        print("agent-memory-bridge: receipt JSON inputs must be arrays", file=sys.stderr)
        return 2
    try:
        receipt = MemoryStore.from_env().mint_operator_verification_receipt(
            workspace_key=namespace.workspace_key,
            run_id=namespace.run_id,
            preflight_event_id=namespace.preflight_event_id,
            evaluator_digest=namespace.evaluator_digest,
            evaluator_version=namespace.evaluator_version,
            criterion_results=criterion_results,
            result=namespace.result,
            evidence=evidence,
            actor=namespace.actor,
        )
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(f"agent-memory-bridge: verification receipt minting failed: {exc}", file=sys.stderr)
        return 1
    if namespace.json:
        print(json.dumps(receipt, indent=2))
    else:
        print(
            f"verification_receipt_id={receipt['verification_receipt_id']} "
            f"run_id={receipt['run_id']} result={receipt['result']}"
        )
    return 0


def _run_signal_repair(namespace: argparse.Namespace) -> int:
    store = MemoryStore.from_env()
    report = store.repair_signal(namespace.id, reason=namespace.reason, actor=namespace.actor)
    if namespace.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"signal_id={report['id']} repaired={str(report['repaired']).lower()} reason={report['reason']}")
    return 0 if report["repaired"] or report["reason"] == "no-repair-needed" else 1


def _run_db_health(namespace: argparse.Namespace) -> int:
    repair_report = None
    if namespace.repair_projections:
        try:
            repair_report = rebuild_database_projections(
                resolve_bridge_db_path(),
                service_lock_path=resolve_bridge_home() / "service.lock",
            )
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
            print(f"agent-memory-bridge: projection repair failed: {exc}", file=sys.stderr)
            return 1
    report = inspect_database(
        resolve_bridge_db_path(),
        full=namespace.full,
        log_dir=resolve_bridge_log_dir(),
    )
    if repair_report is not None:
        report["projection_repair"] = {
            "rebuilt_count": repair_report["rebuilt_count"],
            "service_lock_path": repair_report["service_lock_path"],
        }
    _print_maintenance_report(report, as_json=namespace.json)
    return 0 if report["ok"] else 1


def _run_backup(namespace: argparse.Namespace) -> int:
    try:
        report = backup_database(
            resolve_bridge_db_path(),
            namespace.output,
            force=namespace.force,
            full_verify=namespace.full_verify,
        )
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(f"agent-memory-bridge: backup failed: {exc}", file=sys.stderr)
        return 1
    _print_maintenance_report(report, as_json=namespace.json)
    return 0


def _run_verify_backup(namespace: argparse.Namespace) -> int:
    report = verify_backup(namespace.input, full=not namespace.quick)
    _print_maintenance_report(report, as_json=namespace.json)
    return 0 if report["ok"] else 1


def _run_restore(namespace: argparse.Namespace) -> int:
    try:
        report = restore_database(
            namespace.input,
            namespace.target,
            force=namespace.force,
            service_lock_path=resolve_bridge_home() / "service.lock",
        )
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(f"agent-memory-bridge: restore failed: {exc}", file=sys.stderr)
        return 1
    _print_maintenance_report(report, as_json=namespace.json)
    return 0


def _run_wal_checkpoint(namespace: argparse.Namespace) -> int:
    try:
        report = checkpoint_database(resolve_bridge_db_path(), mode=namespace.mode)
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(f"agent-memory-bridge: WAL checkpoint failed: {exc}", file=sys.stderr)
        return 1
    _print_maintenance_report(report, as_json=namespace.json)
    return 0 if report["ok"] else 1


def _run_signal_cleanup(namespace: argparse.Namespace) -> int:
    try:
        report = cleanup_signals(
            resolve_bridge_db_path(),
            acked_older_than_days=namespace.acked_older_than_days,
            expired_older_than_days=namespace.expired_older_than_days,
            limit=namespace.limit,
            apply=namespace.apply,
        )
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(f"agent-memory-bridge: signal cleanup failed: {exc}", file=sys.stderr)
        return 1
    _print_maintenance_report(report, as_json=namespace.json)
    if not namespace.json:
        print(f"candidate_count={report['candidate_count']}")
        print(f"deleted_count={report['deleted_count']}")
        print(f"applied={str(bool(report['applied'])).lower()}")
    return 0


def _run_consolidate_runs(namespace: argparse.Namespace) -> int:
    if namespace.stage and not namespace.shadow:
        print("agent-memory-bridge: --stage requires --shadow", file=sys.stderr)
        return 2
    if not namespace.shadow:
        print("agent-memory-bridge: consolidate-runs requires --shadow", file=sys.stderr)
        return 2
    try:
        connection = _open_existing_database_read_only(resolve_bridge_db_path())
        try:
            report = build_run_consolidation_report(
                None,
                workspace_key=namespace.workspace_key,
                limit=namespace.limit,
                connection=connection,
            )
        finally:
            connection.close()
        if namespace.stage:
            stage_run_consolidation_report(MemoryStore.from_env(), report)
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        print(f"agent-memory-bridge: run consolidation failed: {exc}", file=sys.stderr)
        return 2
    if namespace.format == "json":
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(render_run_consolidation_markdown(report))
    return 0


def _open_existing_database_read_only(db_path: Path) -> sqlite3.Connection:
    if not db_path.is_file():
        raise FileNotFoundError(f"run consolidation requires an existing database: {db_path}")
    connection = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only=ON")
    except BaseException:
        connection.close()
        raise
    return connection


def _print_maintenance_report(report: dict[str, object], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(report, indent=2))
        return
    print(f"ok={str(bool(report.get('ok'))).lower()}")
    for key in ("db_path", "source_db", "output", "source_backup", "target_db", "recovery_backup", "mode"):
        if report.get(key) is not None:
            print(f"{key}={report[key]}")


def _index_health_ok(report: dict[str, object], *, strict_embeddings: bool = False) -> bool:
    fts = report["fts"]
    embeddings = report["embeddings"]
    assert isinstance(fts, dict)
    assert isinstance(embeddings, dict)
    if not bool(fts["healthy"]):
        return False
    if strict_embeddings and not bool(embeddings["healthy"]):
        return False
    return True


def _render_index_health(report: dict[str, object]) -> str:
    fts = report["fts"]
    embeddings = report["embeddings"]
    assert isinstance(fts, dict)
    assert isinstance(embeddings, dict)
    lines = [
        "# AMB Index Health",
        "",
        f"- memory_count: `{report['memory_count']}`",
        f"- fts_index_count: `{fts['index_count']}`",
        f"- fts_missing_count: `{fts['missing_count']}`",
        f"- fts_orphan_count: `{fts['orphan_count']}`",
        f"- fts_stale_count: `{fts['stale_count']}`",
        f"- embedding_count: `{embeddings['embedding_count']}`",
        f"- missing_embedding_count: `{embeddings['missing_embedding_count']}`",
        f"- stale_embedding_count: `{embeddings['stale_embedding_count']}`",
        f"- orphan_embedding_count: `{embeddings['orphan_embedding_count']}`",
        "",
        "Derived indexes can be rebuilt without changing `memories` rows.",
    ]
    return "\n".join(lines)


def _package_version() -> str:
    # A source checkout's manifest is authoritative during release preparation.
    # Installed editable metadata can lag after a local version bump.
    pyproject_path = Path(__file__).resolve().parents[2] / "pyproject.toml"
    if pyproject_path.exists():
        with pyproject_path.open("rb") as handle:
            return str(tomllib.load(handle)["project"]["version"])
    try:
        return version("agent-memory-bridge")
    except PackageNotFoundError:
        return "0.0.0"


def _run_connect(namespace: argparse.Namespace) -> int:
    from .connectors import (
        check_client_connection,
        connect_client,
        render_connector_report_markdown,
        run_bridge_check,
    )

    try:
        if namespace.bridge_check:
            report = run_bridge_check(
                from_client=namespace.from_client,
                to_client=namespace.to_client,
                namespace=namespace.namespace,
                bridge_home=namespace.home,
            )
            if namespace.json:
                print(json.dumps(report, indent=2, sort_keys=True))
            else:
                print(render_connector_report_markdown(report))
            return 0 if report["ok"] else 1

        if not namespace.client:
            print(
                "usage: agent-memory-bridge connect <claude-code|cursor|codex|cline|vscode> [--check] ...\n"
                "       agent-memory-bridge connect --bridge-check --from-client <A> --to-client <B>",
                file=sys.stderr,
            )
            return 2

        if namespace.check:
            report = check_client_connection(
                namespace.client,
                scope=namespace.scope,
                config_path=namespace.config_path,
                vscode_format=namespace.vscode_format,
            )
        else:
            report = connect_client(
                namespace.client,
                scope=namespace.scope,
                config_path=namespace.config_path,
                bridge_home=namespace.home,
                url=namespace.url,
                token_file=namespace.token_file,
                vscode_format=namespace.vscode_format,
                allow_project_token=namespace.allow_project_token,
                force=namespace.force,
                dry_run=namespace.dry_run,
            )
    except (OSError, ValueError) as exc:
        print(f"agent-memory-bridge: connect failed: {exc}", file=sys.stderr)
        return 2

    if namespace.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(render_connector_report_markdown(report))
        if report["ok"] and not namespace.check and not namespace.dry_run:
            _print_skill_hint()
    return 0 if report["ok"] else 1


def _print_skill_hint() -> None:
    from .agent_guidance import skill_hint

    try:
        hint = skill_hint()
    except (OSError, RuntimeError):
        return  # an unreadable skills folder must not fail the install that just succeeded
    if hint:
        print(hint)


def _run_triggers(namespace: argparse.Namespace) -> int:
    from .triggers import (
        build_trigger_matrix_report,
        install_client_triggers,
        render_trigger_matrix_markdown,
        verify_client_triggers,
    )

    subcmd = getattr(namespace, "triggers_command", None)
    try:
        if subcmd == "matrix":
            report = build_trigger_matrix_report(namespace.client)
            if namespace.json:
                print(json.dumps(report, indent=2, sort_keys=True))
            else:
                print(render_trigger_matrix_markdown(report))
            return 0
        if subcmd == "install":
            report = install_client_triggers(
                namespace.client,
                scope=namespace.scope,
                dry_run=namespace.dry_run,
            )
            if namespace.json:
                print(json.dumps(report, indent=2, sort_keys=True))
            else:
                print(f"client={report['client']} delivery_mode={report['delivery_mode']} files={len(report['files'])}")
                for written_path in report.get("files") or []:
                    print(f"file={written_path}")
                if report.get("scope") == "project" and not report.get("dry_run") and report.get("files"):
                    print(
                        "note: new untracked project files mark the Git worktree dirty for `explore`/`inspect` "
                        "until committed or gitignored."
                    )
                for warn in report.get("warnings") or []:
                    print(f"warning: {warn}")
                if not report.get("dry_run"):
                    _print_skill_hint()
            return 0
        if subcmd == "test":
            report = verify_client_triggers(namespace.client, scope=namespace.scope)
            if namespace.json:
                print(json.dumps(report, indent=2, sort_keys=True))
            else:
                print(f"client={report['client']} ok={str(bool(report['ok'])).lower()}")
                for check in report["checks"]:
                    if not check["ok"]:
                        print(f"failed={check['moment']} {check.get('error') or ''}".rstrip())
            return 0 if report["ok"] else 1
    except (OSError, ValueError) as exc:
        print(f"agent-memory-bridge: triggers failed: {exc}", file=sys.stderr)
        return 2

    print("usage: agent-memory-bridge triggers {matrix,install,test} ...", file=sys.stderr)
    return 2


def _run_trigger_hook(namespace: argparse.Namespace) -> int:
    from .triggers import run_trigger_hook

    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            payload = {}
    except ValueError:
        payload = {}
    try:
        out = run_trigger_hook(namespace.client, payload)
    except Exception:
        out = {}
    print(json.dumps(out, ensure_ascii=False))
    return 0
