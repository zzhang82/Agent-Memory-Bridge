from __future__ import annotations

import json
import os
import sqlite3
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

from .dynamic_state import DynamicStateStore
from .exporters import render_export
from .filesystem_safety import ensure_private_directory, ensure_private_file, inspect_filesystem, require_local_database
from .learning_candidates import (
    store_learning_candidate as store_learning_candidate_entry,
)
from .learning_candidates import (
    store_learning_review as store_learning_review_entry,
)
from .log_maintenance import rotate_log_if_needed
from .namespaces import canonical_namespace
from .paths import (
    resolve_bridge_db_path,
    resolve_bridge_home,
    resolve_bridge_log_dir,
    resolve_log_backup_count,
    resolve_log_max_bytes,
    resolve_operating_profile,
    resolve_recall_receipt_secret_path,
    resolve_require_claim_before_ack,
)
from .poll_cursor import encode_poll_cursor
from .promotion import promote_entry
from .provenance import normalize_provenance_mapping, normalize_provenance_value
from .query import build_tag_filter, linked_postmortems, recall_candidates, recall_signal_poll_page
from .recall_eligibility import (
    DEFAULT_RECALL_ELIGIBILITY,
    HISTORICAL_RECALL_ELIGIBILITY,
    filter_default_recall_candidates,
    normalize_recall_eligibility,
    recall_eligibility_suppresses_procedures,
    recall_eligibility_suppresses_relation_targets,
)
from .relation_metadata import parse_relation_metadata
from .repository import (
    ALLOWED_KINDS,
    MEMORY_ROW_SELECT,
    MemoryRow,
    fetch_row_by_id,
    forget_entry,
    stats_for_namespace,
    store_entry,
)
from .retrieval_feedback import (
    FEEDBACK_OUTCOMES,
    issue_recall_receipt,
    load_or_create_recall_receipt_secret,
    record_retrieval_feedback,
    should_issue_recall_receipt,
)
from .revisions import annotate_entry, revise_entry
from .run_ledger import begin_run_entry, complete_run_entry, get_run_entry, record_run_event_entry
from .run_verification_receipts import mint_operator_verification_receipt
from .schema import database_epoch, init_db
from .signals import (
    ack_signal_entry,
    claim_signal_entry,
    extend_signal_lease_entry,
    normalize_signal_status_filter,
    repair_signal_entry,
)
from .skill_use_rules import RECORD_TYPE as SKILL_USE
from .telemetry import Telemetry, hash_label


def _optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _optional_list(value: list[str] | None) -> list[str] | None:
    if value is None:
        return None
    cleaned = [str(item).strip() for item in value if str(item).strip()]
    return cleaned or None


def _safe_feedback_outcome_category(value: str) -> str:
    cleaned = str(value).strip().lower()
    return cleaned if cleaned in FEEDBACK_OUTCOMES else "invalid"


def _safe_transport_category(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().lower()
    return cleaned if cleaned in {"stdio", "http", "sse"} else "other"


def _recall_candidate_limit(limit: int, *, eligibility: str) -> int:
    if eligibility == HISTORICAL_RECALL_ELIGIBILITY:
        return limit
    return max(limit, min(max(limit * 5, 20), 100))


def _collect_default_recall_items(
    store: Any,
    fetch_candidates: Callable[[set[str]], list[dict[str, Any]]],
    *,
    candidate_limit: int,
    limit: int,
    eligibility: str,
    diagnostics: dict[str, Any],
    connection: sqlite3.Connection | None = None,
    wants_skill_uses: bool = False,
) -> list[dict[str, Any]]:
    if eligibility == HISTORICAL_RECALL_ELIGIBILITY:
        return fetch_candidates(set())[:limit]

    suppress_ineligible_procedures = recall_eligibility_suppresses_procedures(eligibility)
    suppress_relation_targets = recall_eligibility_suppresses_relation_targets(eligibility)
    eligible: list[dict[str, Any]] = []
    excluded_ids: set[str] = set()
    suppression_reason_counts: dict[str, int] = {}
    while len(eligible) < limit:
        candidates = fetch_candidates(excluded_ids)
        if not candidates:
            break

        eligible_batch, batch_reason_counts = filter_default_recall_candidates(
            store,
            candidates,
            connection=connection,
            suppress_ineligible_procedures=suppress_ineligible_procedures,
            suppress_relation_targets=suppress_relation_targets,
            wants_skill_uses=wants_skill_uses,
        )
        for reason, count in batch_reason_counts.items():
            suppression_reason_counts[reason] = suppression_reason_counts.get(reason, 0) + count
        candidate_ids = {str(item.get("id") or "").strip() for item in candidates}
        candidate_ids.discard("")
        if not candidate_ids - excluded_ids:
            break
        excluded_ids.update(candidate_ids)
        eligible.extend(eligible_batch)
        if len(candidates) < candidate_limit:
            break

    if suppression_reason_counts:
        diagnostics["suppressed_count"] = sum(suppression_reason_counts.values())
        diagnostics["suppression_reason_counts"] = dict(sorted(suppression_reason_counts.items()))
    return eligible[:limit]


def _add_linked_postmortems(conn: sqlite3.Connection, items: list[dict[str, Any]]) -> None:
    linked = linked_postmortems(conn, [str(item["id"]) for item in items if item.get("kind") == "memory"])
    for item in items:
        if item["id"] in linked:
            item["postmortems"] = linked[item["id"]]


class MemoryStore:
    def __init__(
        self,
        db_path: Path,
        log_dir: Path | None = None,
        telemetry: Telemetry | None = None,
        *,
        require_local_filesystem: bool = False,
    ) -> None:
        self.db_path = Path(db_path)
        if require_local_filesystem:
            require_local_database(self.db_path)
        elif resolve_operating_profile() == "hardened-local":
            # Keep existing macOS/Windows local use compatible when mount
            # metadata is unavailable, while still refusing known unsafe
            # network filesystems for hardened-local construction.
            if inspect_filesystem(self.db_path)["classification"] == "network":
                require_local_database(self.db_path)
        self.log_dir = Path(log_dir) if log_dir is not None else self.db_path.parent / "logs"
        self.log_max_bytes = resolve_log_max_bytes()
        self.log_backup_count = resolve_log_backup_count()
        self.recall_receipt_secret_path = resolve_recall_receipt_secret_path(default_parent=self.db_path.parent)
        if self.log_max_bytes <= 0 or self.log_backup_count < 0:
            raise ValueError("log rotation limits must use max_bytes > 0 and backup_count >= 0")
        self.telemetry = telemetry or Telemetry.from_env()
        self._run_event_write_lock = threading.RLock()
        bridge_home = resolve_bridge_home()
        ensure_private_directory(
            self.db_path.parent,
            tighten_existing=self.db_path.parent == bridge_home,
        )
        ensure_private_directory(
            self.log_dir,
            tighten_existing=self.log_dir == bridge_home or self.log_dir.is_relative_to(bridge_home),
        )
        self._init_db()
        ensure_private_file(self.db_path)
        self.dynamic_state = DynamicStateStore(self)
        self.recall_receipt_secret = load_or_create_recall_receipt_secret(self.recall_receipt_secret_path)

    @classmethod
    def from_env(cls, *, require_local_filesystem: bool = False) -> "MemoryStore":
        return cls(
            db_path=resolve_bridge_db_path(),
            log_dir=resolve_bridge_log_dir(),
            telemetry=Telemetry.from_env(),
            require_local_filesystem=require_local_filesystem,
        )

    def begin_run(
        self,
        *,
        workspace_key: str,
        goal: str,
        idempotency_key: str,
        agent_id: str | None = None,
        thread_id: str | None = None,
        model_digest: str | None = None,
        harness_digest: str | None = None,
        chat_template_digest: str | None = None,
        tool_schema_digest: str | None = None,
        memory_scopes: list[str] | None = None,
        budget: dict[str, Any] | None = None,
        evidence_profile: str = "observational",
        acceptance_criteria: list[dict[str, Any]] | None = None,
        constraints: list[str] | None = None,
        non_goals: list[str] | None = None,
        risk_level: str = "medium",
        continuation_of_run_id: str | None = None,
        provenance: dict[str, str | None] | None = None,
    ) -> dict[str, Any]:
        return begin_run_entry(
            self,
            workspace_key=workspace_key,
            goal=goal,
            idempotency_key=idempotency_key,
            agent_id=agent_id,
            thread_id=thread_id,
            model_digest=model_digest,
            harness_digest=harness_digest,
            chat_template_digest=chat_template_digest,
            tool_schema_digest=tool_schema_digest,
            memory_scopes=memory_scopes,
            budget=budget,
            evidence_profile=evidence_profile,
            acceptance_criteria=acceptance_criteria,
            constraints=constraints,
            non_goals=non_goals,
            risk_level=risk_level,
            continuation_of_run_id=continuation_of_run_id,
            provenance=provenance,
        )

    def record_run_event(
        self,
        *,
        workspace_key: str,
        run_id: str,
        event_type: str,
        summary: str,
        idempotency_key: str,
        event_schema_version: int = 1,
        expected_database_epoch: str | None = None,
        expected_run_generation: int | None = None,
        expected_last_sequence: int | None = None,
        expected_work_item_status: str | None = None,
        work_item_id: str | None = None,
        parent_work_item_id: str | None = None,
        work_item_goal: str | None = None,
        owner_agent_id: str | None = None,
        payload: dict[str, Any] | None = None,
        evidence: list[Any] | None = None,
        memory_attribution: dict[str, Any] | None = None,
        agent_id: str | None = None,
        thread_id: str | None = None,
        provenance: dict[str, str | None] | None = None,
    ) -> dict[str, Any]:
        # SQLite permits one writer at a time. Serializing callers sharing this
        # MemoryStore avoids same-process BEGIN IMMEDIATE contention while the
        # run-ledger transaction and retry contract continue to handle other
        # processes and store instances.
        with self._run_event_write_lock:
            return record_run_event_entry(
                self,
                workspace_key=workspace_key,
                run_id=run_id,
                event_type=event_type,
                summary=summary,
                idempotency_key=idempotency_key,
                event_schema_version=event_schema_version,
                expected_database_epoch=expected_database_epoch,
                expected_run_generation=expected_run_generation,
                expected_last_sequence=expected_last_sequence,
                expected_work_item_status=expected_work_item_status,
                work_item_id=work_item_id,
                parent_work_item_id=parent_work_item_id,
                work_item_goal=work_item_goal,
                owner_agent_id=owner_agent_id,
                payload=payload,
                evidence=evidence,
                memory_attribution=memory_attribution,
                agent_id=agent_id,
                thread_id=thread_id,
                provenance=provenance,
            )

    def get_run(
        self,
        *,
        workspace_key: str,
        run_id: str,
        since_sequence: int = 0,
        event_limit: int = 100,
    ) -> dict[str, Any]:
        return get_run_entry(
            self,
            workspace_key=workspace_key,
            run_id=run_id,
            since_sequence=since_sequence,
            event_limit=event_limit,
        )

    def complete_run(
        self,
        *,
        workspace_key: str,
        run_id: str,
        outcome: str,
        evaluator_type: str,
        idempotency_key: str,
        evidence: list[Any] | None = None,
        metrics: dict[str, Any] | None = None,
        evaluator_digest: str | None = None,
        evaluator_version: str | None = None,
        termination_reason: str | None = None,
        supersedes_outcome_id: str | None = None,
        regression_of_run_id: str | None = None,
        verification_receipt_id: str | None = None,
        expected_database_epoch: str | None = None,
        expected_run_generation: int | None = None,
        expected_last_sequence: int | None = None,
        provenance: dict[str, str | None] | None = None,
    ) -> dict[str, Any]:
        return complete_run_entry(
            self,
            workspace_key=workspace_key,
            run_id=run_id,
            outcome=outcome,
            evaluator_type=evaluator_type,
            idempotency_key=idempotency_key,
            evidence=evidence,
            metrics=metrics,
            evaluator_digest=evaluator_digest,
            evaluator_version=evaluator_version,
            termination_reason=termination_reason,
            supersedes_outcome_id=supersedes_outcome_id,
            regression_of_run_id=regression_of_run_id,
            verification_receipt_id=verification_receipt_id,
            expected_database_epoch=expected_database_epoch,
            expected_run_generation=expected_run_generation,
            expected_last_sequence=expected_last_sequence,
            provenance=provenance,
        )

    def mint_operator_verification_receipt(
        self,
        *,
        workspace_key: str,
        run_id: str,
        preflight_event_id: str,
        evaluator_digest: str,
        evaluator_version: str,
        criterion_results: list[dict[str, Any]],
        result: str,
        evidence: list[Any],
        actor: str,
    ) -> dict[str, Any]:
        """Operator-only receipt minting boundary; intentionally not an MCP method."""

        return mint_operator_verification_receipt(
            self,
            workspace_key=workspace_key,
            run_id=run_id,
            preflight_event_id=preflight_event_id,
            evaluator_digest=evaluator_digest,
            evaluator_version=evaluator_version,
            criterion_results=criterion_results,
            result=result,
            evidence=evidence,
            actor=actor,
        )

    def store(
        self,
        namespace: str,
        content: str,
        kind: str = "memory",
        tags: list[str] | None = None,
        session_id: str | None = None,
        actor: str | None = None,
        title: str | None = None,
        correlation_id: str | None = None,
        source_app: str | None = None,
        source_client: str | None = None,
        source_model: str | None = None,
        client_session_id: str | None = None,
        client_workspace: str | None = None,
        client_transport: str | None = None,
        expires_at: str | None = None,
        ttl_seconds: int | None = None,
    ) -> dict[str, Any]:
        kind = kind.strip()
        tags = _optional_list(tags)
        session_id = normalize_provenance_value("session_id", session_id)
        actor = normalize_provenance_value("actor", actor)
        title = _optional_text(title)
        correlation_id = normalize_provenance_value("correlation_id", correlation_id)
        source_app = normalize_provenance_value("source_app", source_app)
        source_client = normalize_provenance_value("source_client", source_client)
        source_model = normalize_provenance_value("source_model", source_model)
        client_session_id = normalize_provenance_value("client_session_id", client_session_id)
        client_workspace = normalize_provenance_value("client_workspace", client_workspace)
        client_transport = normalize_provenance_value("client_transport", client_transport)
        expires_at = _optional_text(expires_at)
        if kind == "memory":
            if ttl_seconds is not None:
                raise ValueError("expires_at and ttl_seconds are only valid for kind='signal'")
            expires_at = None
        relation_metadata = parse_relation_metadata(content)
        cleaned_namespace = canonical_namespace(namespace)
        with self.telemetry.span(
            "amb.store.write",
            {
                "namespace": cleaned_namespace,
                "kind": kind,
                "tags_count": len(tags or []),
                "has_session_id": bool(session_id),
                "has_actor": bool(actor),
                "has_correlation_id": bool(correlation_id),
                "has_source_app": bool(source_app),
                "has_source_client": bool(source_client),
                "has_source_model": bool(source_model),
                "has_client_session_id": bool(client_session_id),
                "has_client_workspace": bool(client_workspace),
                "client_transport": client_transport,
                "has_expires_at": bool(expires_at),
                "has_ttl_seconds": ttl_seconds is not None,
                "has_relation_metadata": relation_metadata["has_relation_metadata"],
                "has_validity_window": relation_metadata["has_validity_window"],
            },
        ) as span:
            for attempt in range(3):
                try:
                    payload = store_entry(
                        self,
                        namespace=cleaned_namespace,
                        content=content,
                        kind=kind,
                        tags=tags,
                        session_id=session_id,
                        actor=actor,
                        title=title,
                        correlation_id=correlation_id,
                        source_app=source_app,
                        source_client=source_client,
                        source_model=source_model,
                        client_session_id=client_session_id,
                        client_workspace=client_workspace,
                        client_transport=client_transport,
                        expires_at=expires_at,
                        ttl_seconds=ttl_seconds,
                    )
                    break
                except sqlite3.OperationalError as exc:
                    retryable = "locked" in str(exc).casefold() or "busy" in str(exc).casefold()
                    if not retryable or attempt == 2:
                        raise
                    time.sleep(0.05 * (attempt + 1))
            span.set_attributes(
                {
                    "stored": payload.get("stored"),
                    "duplicate": payload.get("duplicate_of") is not None,
                    "signal_status": payload.get("signal_status"),
                }
            )
            return payload

    def recall(
        self,
        namespace: str,
        query: str = "",
        limit: int = 5,
        kind: str | None = None,
        signal_status: str | None = None,
        tags_any: list[str] | None = None,
        session_id: str | None = None,
        actor: str | None = None,
        correlation_id: str | None = None,
        since: str | None = None,
        evidence_context: dict[str, str] | None = None,
        eligibility: str = "default",
    ) -> dict[str, Any]:
        cleaned_namespace = canonical_namespace(namespace)
        if not cleaned_namespace:
            raise ValueError("namespace must not be empty")

        query_text = query.strip()
        cleaned_since = _optional_text(since)
        if cleaned_since is not None:
            if query_text:
                raise ValueError("since requires an empty query")
            if kind != "signal":
                raise ValueError("since requires kind='signal'")
        search_limit = max(1, min(limit, 100))
        normalized_signal_status = normalize_signal_status_filter(signal_status)
        eligibility_mode = normalize_recall_eligibility(eligibility)
        with self.telemetry.span(
            "amb.store.recall",
            {
                "namespace": cleaned_namespace,
                "query_present": bool(query_text),
                "query_length": len(query_text),
                "limit": search_limit,
                "kind": kind,
                "signal_status": normalized_signal_status,
                "tags_count": len(tags_any or []),
                "has_session_id": bool(session_id),
                "has_actor": bool(actor),
                "has_correlation_id": bool(correlation_id),
                "has_since": bool(cleaned_since),
                "has_evidence_context": bool(evidence_context),
                "eligibility": eligibility_mode,
            },
        ) as span:
            retrieval_diagnostics: dict[str, Any] = {}
            is_polling_recall = not query_text and kind == "signal"
            wants_skill_uses = f"kind:{SKILL_USE}" in (tags_any or [])
            is_receipt_recall = should_issue_recall_receipt(query=query_text, kind=kind)
            poll_snapshot_epoch: str | None = None
            recall_receipt: dict[str, Any] | None = None
            if is_polling_recall:
                items, poll_snapshot_epoch = recall_signal_poll_page(
                    self,
                    namespace=cleaned_namespace,
                    limit=search_limit,
                    signal_status=normalized_signal_status,
                    tags_any=tags_any,
                    session_id=session_id,
                    actor=actor,
                    correlation_id=correlation_id,
                    since=cleaned_since,
                )
            elif is_receipt_recall:
                with self._connect() as conn:
                    conn.execute("BEGIN")
                    snapshot_epoch = database_epoch(conn)
                    candidate_limit = _recall_candidate_limit(search_limit, eligibility=eligibility_mode)
                    items = _collect_default_recall_items(
                        self,
                        lambda excluded_ids: recall_candidates(
                            self,
                            namespace=cleaned_namespace,
                            query=query_text,
                            limit=candidate_limit,
                            kind=kind,
                            signal_status=normalized_signal_status,
                            tags_any=tags_any,
                            session_id=session_id,
                            actor=actor,
                            correlation_id=correlation_id,
                            since=cleaned_since,
                            diagnostics=retrieval_diagnostics,
                            include_rowid=False,
                            connection=conn,
                            current_database_epoch=snapshot_epoch,
                            exclude_ids=excluded_ids,
                        ),
                        candidate_limit=candidate_limit,
                        limit=search_limit,
                        eligibility=eligibility_mode,
                        diagnostics=retrieval_diagnostics,
                        connection=conn,
                        wants_skill_uses=wants_skill_uses,
                    )
                    recall_receipt = issue_recall_receipt(
                        secret=self.recall_receipt_secret,
                        database_epoch=snapshot_epoch,
                        namespace=cleaned_namespace,
                        query=query_text,
                        items=items,
                        retrieval_mode=str(retrieval_diagnostics.get("mode") or "lexical"),
                        limit=search_limit,
                        kind="memory",
                        signal_status=normalized_signal_status,
                        tags_any=tags_any,
                        session_id=session_id,
                        actor=actor,
                        correlation_id=correlation_id,
                        since=cleaned_since,
                        evidence_context=evidence_context,
                    )
                    _add_linked_postmortems(conn, items)
            else:
                candidate_limit = _recall_candidate_limit(search_limit, eligibility=eligibility_mode)
                items = _collect_default_recall_items(
                    self,
                    lambda excluded_ids: recall_candidates(
                        self,
                        namespace=cleaned_namespace,
                        query=query_text,
                        limit=candidate_limit,
                        kind=kind,
                        signal_status=normalized_signal_status,
                        tags_any=tags_any,
                        session_id=session_id,
                        actor=actor,
                        correlation_id=correlation_id,
                        since=cleaned_since,
                        diagnostics=retrieval_diagnostics,
                        include_rowid=False,
                        exclude_ids=excluded_ids,
                    ),
                    candidate_limit=candidate_limit,
                    limit=search_limit,
                    eligibility=eligibility_mode,
                    diagnostics=retrieval_diagnostics,
                    wants_skill_uses=wants_skill_uses,
                )
                with self._connect() as conn:
                    _add_linked_postmortems(conn, items)
            next_since = (
                self._poll_cursor(
                    items,
                    current=cleaned_since,
                    database_epoch=poll_snapshot_epoch,
                )
                if is_polling_recall
                else None
            )
            self._strip_internal_fields(items)
            payload = {"count": len(items), "items": items, "next_since": next_since}
            if recall_receipt is not None:
                payload["recall_receipt"] = recall_receipt
            if retrieval_diagnostics:
                payload["retrieval"] = retrieval_diagnostics
            span.set_attributes(
                {
                    "result_count": payload["count"],
                    "advanced_since": bool(items) and next_since != cleaned_since,
                }
            )
            self._log(
                "recall",
                {
                    "namespace": cleaned_namespace,
                    "query_present": bool(query_text),
                    "query_hash": hash_label(query_text),
                    "query_length": len(query_text),
                    "count": payload["count"],
                    "kind": kind,
                    "signal_status": normalized_signal_status,
                    "since": cleaned_since,
                },
            )
            return payload

    def browse(
        self,
        namespace: str,
        domain: str | None = None,
        kind: str | None = None,
        signal_status: str | None = None,
        limit: int = 10,
        eligibility: str = DEFAULT_RECALL_ELIGIBILITY,
    ) -> dict[str, Any]:
        """List recent items. Like recall, this leaves out replaced records unless ``eligibility="historical"``."""
        cleaned_namespace = canonical_namespace(namespace)
        if not cleaned_namespace:
            raise ValueError("namespace must not be empty")
        if kind is not None and kind not in ALLOWED_KINDS:
            raise ValueError(f"kind must be one of {sorted(ALLOWED_KINDS)}")

        search_limit = max(1, min(limit, 100))
        normalized_signal_status = normalize_signal_status_filter(signal_status)
        eligibility_mode = normalize_recall_eligibility(eligibility)
        tags_any = [f"domain:{domain.strip()}"] if domain and domain.strip() else None
        with self.telemetry.span(
            "amb.store.browse",
            {
                "namespace": cleaned_namespace,
                "domain": domain.strip() if domain and domain.strip() else None,
                "kind": kind,
                "signal_status": normalized_signal_status,
                "limit": search_limit,
            },
        ) as span:
            candidate_limit = _recall_candidate_limit(search_limit, eligibility=eligibility_mode)
            items = _collect_default_recall_items(
                self,
                lambda excluded_ids: recall_candidates(
                    self,
                    namespace=cleaned_namespace,
                    query="",
                    limit=candidate_limit,
                    kind=kind,
                    signal_status=normalized_signal_status,
                    tags_any=tags_any,
                    session_id=None,
                    actor=None,
                    correlation_id=None,
                    since=None,
                    exclude_ids=excluded_ids,
                ),
                candidate_limit=candidate_limit,
                limit=search_limit,
                eligibility=eligibility_mode,
                diagnostics={},
            )
            self._strip_internal_fields(items)
            payload = {
                "count": len(items),
                "items": items,
                "namespace": cleaned_namespace,
                "domain": domain.strip() if domain and domain.strip() else None,
                "kind": kind,
                "signal_status": normalized_signal_status,
            }
            span.set_attribute("result_count", payload["count"])
            self._log(
                "browse",
                {
                    "namespace": cleaned_namespace,
                    "count": payload["count"],
                    "kind": kind,
                    "domain": payload["domain"],
                    "signal_status": normalized_signal_status,
                },
            )
            return payload

    def forget(self, memory_id: str) -> dict[str, Any]:
        with self.telemetry.span(
            "amb.store.forget",
            {
                "has_memory_id": bool(memory_id),
            },
        ) as span:
            payload = forget_entry(self, memory_id)
            span.set_attribute("deleted", payload.get("deleted"))
            return payload

    def stats(self, namespace: str) -> dict[str, Any]:
        cleaned_namespace = canonical_namespace(namespace)
        with self.telemetry.span(
            "amb.store.stats",
            {
                "namespace": cleaned_namespace,
            },
        ) as span:
            payload = stats_for_namespace(self, cleaned_namespace)
            span.set_attributes(
                {
                    "total_count": payload.get("total_count"),
                    "namespace_kind_count": len(payload.get("kind_counts", {})),
                }
            )
            return payload

    def feedback(
        self,
        namespace: str,
        recall_receipt: str,
        memory_id: str,
        result_rank: int,
        outcome: str | None = None,
        reason: str | None = None,
        feedback_type: str = "vote",
        supersedes_feedback_id: int | None = None,
        source_app: str | None = None,
        source_client: str | None = None,
        source_model: str | None = None,
        client_session_id: str | None = None,
        client_workspace: str | None = None,
        client_transport: str | None = None,
        actor: str | None = None,
    ) -> dict[str, Any]:
        cleaned_namespace = canonical_namespace(namespace)
        reason = _optional_text(reason)
        source_app = normalize_provenance_value("source_app", source_app)
        source_client = normalize_provenance_value("source_client", source_client)
        source_model = normalize_provenance_value("source_model", source_model)
        client_session_id = normalize_provenance_value("client_session_id", client_session_id)
        client_workspace = normalize_provenance_value("client_workspace", client_workspace)
        client_transport = normalize_provenance_value("client_transport", client_transport)
        actor = normalize_provenance_value("actor", actor)
        feedback_type_category = str(feedback_type).strip().lower()
        if feedback_type_category not in {"vote", "correction", "retraction"}:
            feedback_type_category = "invalid"
        with self.telemetry.span(
            "amb.feedback.record",
            {
                "namespace_hash": hash_label(cleaned_namespace),
                "memory_id_hash": hash_label(memory_id),
                "result_rank": result_rank,
                "outcome": _safe_feedback_outcome_category(outcome or ""),
                "feedback_type": feedback_type_category,
                "supersedes_feedback": supersedes_feedback_id is not None,
                "has_reason": reason is not None,
                "receipt_present": bool(str(recall_receipt).strip()),
                "has_source_app": source_app is not None,
                "has_source_client": source_client is not None,
                "source_client_hash": hash_label(source_client),
                "has_source_model": source_model is not None,
                "has_client_session_id": client_session_id is not None,
                "client_session_hash": hash_label(client_session_id),
                "has_client_workspace": client_workspace is not None,
                "client_transport": _safe_transport_category(client_transport),
                "has_actor": actor is not None,
                "provenance": "caller_declared_not_authenticated",
                "authenticated_origin": False,
            },
        ) as span:
            payload = record_retrieval_feedback(
                self,
                secret_path=self.recall_receipt_secret_path,
                namespace=cleaned_namespace,
                recall_receipt=recall_receipt,
                memory_id=memory_id,
                result_rank=result_rank,
                outcome=outcome,
                reason=reason,
                feedback_type=feedback_type,
                supersedes_feedback_id=supersedes_feedback_id,
                source_app=source_app,
                source_client=source_client,
                source_model=source_model,
                client_session_id=client_session_id,
                client_workspace=client_workspace,
                client_transport=client_transport,
                actor=actor,
            )
            span.set_attributes(
                {
                    "stored": payload.get("stored"),
                    "duplicate": payload.get("duplicate"),
                    "feedback_mode": payload.get("feedback_mode"),
                    "ordering_unchanged": payload.get("ordering_unchanged"),
                }
            )
            return payload

    def claim_signal(
        self,
        namespace: str,
        consumer: str,
        lease_seconds: int,
        signal_id: str | None = None,
        tags_any: list[str] | None = None,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        cleaned_namespace = canonical_namespace(namespace)
        signal_id = _optional_text(signal_id)
        tags_any = _optional_list(tags_any)
        correlation_id = _optional_text(correlation_id)
        with self.telemetry.span(
            "amb.signal.claim",
            {
                "namespace": cleaned_namespace,
                "consumer_hash": hash_label(consumer),
                "lease_seconds": lease_seconds,
                "has_signal_id": bool(signal_id),
                "tags_count": len(tags_any or []),
                "has_correlation_id": bool(correlation_id),
            },
        ) as span:
            payload = claim_signal_entry(
                store=self,
                namespace=cleaned_namespace,
                consumer=consumer,
                lease_seconds=lease_seconds,
                signal_id=signal_id,
                tags_any=tags_any,
                correlation_id=correlation_id,
                row_select_sql=MEMORY_ROW_SELECT,
                build_tag_filter=build_tag_filter,
                fetch_row_by_id=fetch_row_by_id,
                row_to_item=lambda row: MemoryRow.from_sqlite(row).as_dict(),
            )
            span.set_attributes(
                {
                    "claimed": payload.get("claimed"),
                    "reason": payload.get("reason"),
                    "signal_status": (payload.get("item") or {}).get("signal_status"),
                }
            )
            return payload

    def ack_signal(self, memory_id: str, consumer: str | None = None) -> dict[str, Any]:
        with self.telemetry.span(
            "amb.signal.ack",
            {
                "has_memory_id": bool(memory_id),
                "consumer_hash": hash_label(consumer),
            },
        ) as span:
            payload = ack_signal_entry(
                store=self,
                memory_id=memory_id,
                consumer=consumer,
                fetch_row_by_id=fetch_row_by_id,
                row_to_item=lambda row: MemoryRow.from_sqlite(row).as_dict(),
                require_claim_before_ack=resolve_require_claim_before_ack(),
            )
            span.set_attributes(
                {
                    "acked": payload.get("acked"),
                    "reason": payload.get("reason"),
                    "signal_status": (payload.get("item") or {}).get("signal_status"),
                }
            )
            return payload

    def extend_signal_lease(self, memory_id: str, consumer: str, lease_seconds: int) -> dict[str, Any]:
        with self.telemetry.span(
            "amb.signal.extend",
            {
                "has_memory_id": bool(memory_id),
                "consumer_hash": hash_label(consumer),
                "lease_seconds": lease_seconds,
            },
        ) as span:
            payload = extend_signal_lease_entry(
                store=self,
                memory_id=memory_id,
                consumer=consumer,
                lease_seconds=lease_seconds,
                fetch_row_by_id=fetch_row_by_id,
                row_to_item=lambda row: MemoryRow.from_sqlite(row).as_dict(),
            )
            span.set_attributes(
                {
                    "extended": payload.get("extended"),
                    "reason": payload.get("reason"),
                    "signal_status": (payload.get("item") or {}).get("signal_status"),
                }
            )
            return payload

    def repair_signal(self, memory_id: str, *, reason: str, actor: str | None = None) -> dict[str, Any]:
        actor = normalize_provenance_value("actor", actor)
        with self.telemetry.span(
            "amb.signal.repair",
            {"has_memory_id": bool(memory_id), "has_reason": bool(reason), "has_actor": bool(actor)},
        ) as span:
            payload = repair_signal_entry(
                store=self,
                memory_id=memory_id,
                reason=reason,
                actor=actor,
                fetch_row_by_id=fetch_row_by_id,
                row_to_item=lambda row: MemoryRow.from_sqlite(row).as_dict(),
            )
            span.set_attributes({"repaired": payload.get("repaired"), "reason": payload.get("reason")})
            return payload

    def promote(self, memory_id: str, to_kind: str) -> dict[str, Any]:
        with self.telemetry.span(
            "amb.memory.promote",
            {
                "has_memory_id": bool(memory_id),
                "to_kind": to_kind,
            },
        ) as span:
            payload = promote_entry(self, memory_id, to_kind)
            span.set_attributes(
                {
                    "changed": payload.get("changed"),
                    "record_type": payload.get("record_type"),
                }
            )
            return payload

    def annotate(
        self,
        memory_id: str,
        *,
        tags: list[str] | None = None,
        title: str | None = None,
        provenance: dict[str, str | None] | None = None,
        actor: str | None = None,
    ) -> dict[str, Any]:
        cleaned_provenance = normalize_provenance_mapping(provenance)
        cleaned_actor = normalize_provenance_value("actor", actor)
        with self.telemetry.span(
            "amb.memory.annotate",
            {
                "has_memory_id": bool(memory_id),
                "tags_count": len(tags or []),
                "has_title": bool(title),
                "provenance_field_count": len(cleaned_provenance or {}),
            },
        ) as span:
            payload = annotate_entry(
                self,
                memory_id,
                tags=tags,
                title=title,
                provenance=(dict[str, str | None](cleaned_provenance) if cleaned_provenance is not None else None),
                actor=cleaned_actor,
            )
            span.set_attribute("changed", payload.get("changed"))
            return payload

    def revise(
        self,
        memory_id: str,
        *,
        replacement_content: str,
        title: str | None = None,
        tags: list[str] | None = None,
        actor: str | None = None,
        reason: str | None = None,
        provenance: dict[str, str | None] | None = None,
    ) -> dict[str, Any]:
        cleaned_provenance = normalize_provenance_mapping(provenance)
        cleaned_actor = normalize_provenance_value("actor", actor)
        with self.telemetry.span(
            "amb.memory.revise",
            {
                "has_memory_id": bool(memory_id),
                "replacement_length": len(replacement_content),
                "tags_count": len(tags or []),
                "has_reason": bool(reason),
            },
        ) as span:
            payload = revise_entry(
                self,
                memory_id,
                replacement_content=replacement_content,
                title=title,
                tags=tags,
                actor=cleaned_actor,
                reason=reason,
                provenance=(dict[str, str | None](cleaned_provenance) if cleaned_provenance is not None else None),
            )
            span.set_attribute("revised", payload.get("revised"))
            return payload

    def store_learning_candidate(
        self,
        candidate: dict[str, Any],
        decision: dict[str, Any],
        candidate_status: str = "pending",
    ) -> dict[str, Any]:
        with self.telemetry.span(
            "amb.learning_candidate.store",
            {
                "namespace": str(candidate.get("namespace", "")).strip(),
                "candidate_status": candidate_status,
                "decision": str(decision.get("decision", "")).strip(),
            },
        ) as span:
            payload = store_learning_candidate_entry(
                self,
                candidate,
                decision,
                candidate_status=candidate_status,
            )
            span.set_attributes(
                {
                    "stored": payload.get("stored"),
                    "candidate_status": payload.get("candidate_status"),
                    "decision": payload.get("decision"),
                }
            )
            return payload

    def store_learning_review(
        self,
        review: dict[str, Any],
    ) -> dict[str, Any]:
        with self.telemetry.span(
            "amb.learning_review.store",
            {
                "namespace": str(review.get("namespace", "")).strip(),
                "review_decision": str(review.get("review_decision", "")).strip(),
                "has_source_candidate_id": bool(str(review.get("source_candidate_id", "")).strip()),
                "has_target_record_id": bool(str(review.get("target_record_id", "")).strip()),
            },
        ) as span:
            payload = store_learning_review_entry(self, review)
            span.set_attributes(
                {
                    "stored": payload.get("stored"),
                    "candidate_status": payload.get("candidate_status"),
                    "review_decision": payload.get("review_decision"),
                }
            )
            return payload

    def export(
        self,
        namespace: str,
        format: str = "markdown",
        query: str = "",
        kind: str | None = None,
        signal_status: str | None = None,
        tags_any: list[str] | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        cleaned_namespace = canonical_namespace(namespace)
        export_format = format.strip().lower()
        if not cleaned_namespace:
            raise ValueError("namespace must not be empty")
        if export_format not in {"markdown", "json", "text"}:
            raise ValueError("format must be one of ['json', 'markdown', 'text']")
        if kind is not None and kind not in ALLOWED_KINDS:
            raise ValueError(f"kind must be one of {sorted(ALLOWED_KINDS)}")
        normalized_signal_status = normalize_signal_status_filter(signal_status)
        query_text = query.strip()
        export_limit = max(1, min(limit, 500))

        with self.telemetry.span(
            "amb.store.export",
            {
                "namespace": cleaned_namespace,
                "format": export_format,
                "query_present": bool(query_text),
                "query_length": len(query_text),
                "kind": kind,
                "signal_status": normalized_signal_status,
                "tags_count": len(tags_any or []),
                "limit": export_limit,
            },
        ) as span:
            items = recall_candidates(
                self,
                namespace=cleaned_namespace,
                query=query_text,
                limit=export_limit,
                kind=kind,
                signal_status=normalized_signal_status,
                tags_any=tags_any,
                session_id=None,
                actor=None,
                correlation_id=None,
                since=None,
            )
            self._strip_internal_fields(items)
            rendered = render_export(items, namespace=cleaned_namespace, format=export_format)
            payload = {
                "namespace": cleaned_namespace,
                "format": export_format,
                "count": len(items),
                "content": rendered,
            }
            span.set_attribute("result_count", len(items))
            self._log(
                "export",
                {
                    "namespace": cleaned_namespace,
                    "format": export_format,
                    "count": len(items),
                    "kind": kind,
                    "signal_status": normalized_signal_status,
                },
            )
            return payload

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
        except BaseException:
            conn.close()
            raise
        return conn

    def database_epoch(self) -> str:
        with self._connect() as conn:
            return database_epoch(conn)

    def _init_db(self) -> None:
        for attempt in range(3):
            try:
                with self._connect() as conn:
                    init_db(conn)
                return
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc).casefold() or attempt == 2:
                    raise
                time.sleep(0.05 * (attempt + 1))

    def _log(self, event_type: str, payload: dict[str, Any]) -> None:
        log_path = self.log_dir / f"{event_type}.log"
        entry = {"ts": self._utc_now(), **payload}
        try:
            encoded = json.dumps(entry, ensure_ascii=True) + "\n"
            rotate_log_if_needed(
                log_path,
                incoming_bytes=len(encoded.encode("utf-8")),
                max_bytes=self.log_max_bytes,
                backup_count=self.log_backup_count,
            )
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write(encoded)
            ensure_private_file(log_path)
        except OSError:
            try:
                print("agent-memory-bridge: operational log write failed", file=sys.stderr)
            except OSError:
                pass

    def _poll_cursor(
        self,
        items: list[dict[str, Any]],
        *,
        current: str | None,
        database_epoch: str | None,
    ) -> str | None:
        if not items:
            return current
        if not database_epoch:
            raise RuntimeError("poll cursor requires the database epoch from the query snapshot")
        latest = max(items, key=lambda item: int(item.get("_cursor_sequence") or 0))
        return encode_poll_cursor(
            namespace=str(latest["namespace"]),
            sequence=int(latest["_cursor_sequence"]),
            database_epoch=database_epoch,
        )

    @staticmethod
    def _strip_internal_fields(items: list[dict[str, Any]]) -> None:
        for item in items:
            item.pop("_cursor_sequence", None)
            item.pop("_exact_content_hash", None)

    @staticmethod
    def _utc_now() -> str:
        return datetime.now(UTC).isoformat()

    @staticmethod
    def _new_id() -> str:
        return f"{datetime.now(UTC):%Y%m%d%H%M%S%f}-{os.urandom(4).hex()}"
