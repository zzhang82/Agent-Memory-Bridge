"""``agent-memory-bridge consolidate``: report what a store needs, archive copies, and undo a run.

Archiving adds one revision link from a copy to the record that is kept, signed with the run id. Recall,
browse and the listings already leave out a record with such a link, so nothing is deleted and a run can
be undone by removing its links.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import threading
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .command_provider import CommandProviderError, run_json_command
from .filesystem_safety import ensure_private_file
from .memory_cli import resolve_default_namespace, truncate_on_word
from .open_items import digest, render_digest
from .paths import (
    resolve_bridge_db_path,
    resolve_upkeep_dir,
    resolve_upkeep_hour,
    resolve_upkeep_model_command,
    resolve_upkeep_model_env_allowlist,
    resolve_upkeep_model_timeout_seconds,
    resolve_upkeep_nightly,
)
from .repository import ARCHIVE_REASON, MemoryRow, delete_entry_in_transaction
from .revisions import RESERVED_POLICY_TAG_PREFIXES, annotate_entry
from .service_lock import ServiceFileLock, ServiceLockConflict
from .skills import DEFAULT_NAMESPACE, default_catalogs, render_verify, verify
from .state_io import load_json_state, open_database_read_only, write_json_state_atomic
from .storage import MemoryStore
from .trust import origin
from .upkeep import (
    DISTINCT_TAG,
    Fold,
    Survey,
    check_recall,
    funnel,
    known_apart,
    label,
    read_current,
    survey_store,
    tokens,
)

REPORT_SCHEMA = "memory.consolidate.v1"
UNDO_SCHEMA = "memory.consolidate_undo.v1"
ACTOR = "amb-consolidate"
SOURCE_APP = "agent-memory-bridge-consolidate"
UNDO_SOURCE_APP = "agent-memory-bridge-consolidate-undo"

# The user's own words. A model may comment on these and may not merge, archive or silence them.
PROTECTED_TYPES = frozenset({"decision", "constraint", "postmortem"})
STATED_TYPES = PROTECTED_TYPES - {"postmortem"}
MODEL_CLUSTER_LIMIT = 20
MAX_MERGED_CHARS = 4_000
KEPT_REPORTS = 14
LATEST_REPORT = "latest.json"
FIRST_CHECK_SECONDS = 60
CHECK_SECONDS = 3600


@dataclass(frozen=True, slots=True)
class Verdict:
    """What the configured model said about one cluster."""

    members: tuple[MemoryRow, ...]
    answer: str
    keep: str = ""
    content: str = ""
    reason: str = ""
    advice_only: bool = False


def consolidate(
    db_path: Path,
    *,
    namespace: str | None,
    layer: int | None = None,
    apply: bool = False,
    threshold: float | None = None,
    repository_root: Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Survey the store, and archive copies when ``apply`` is set. ``namespace`` None means all of them."""

    generated_at = now or datetime.now(UTC)
    apply_layer = layer or 1
    conn = open_database_read_only(db_path)
    try:
        survey = survey_store(conn, namespace=namespace, threshold=threshold, repository_root=repository_root)
        planned = survey.archivable(apply_layer if apply else 2)
        recall_check = check_recall(conn, db_path, survey, planned)
    finally:
        conn.close()
    verdicts = ask_model(survey) if layer == 3 else []

    run_id = ""
    folds = planned
    merged: list[dict[str, Any]] = []
    if apply:
        run_id = f"{generated_at:%Y%m%dT%H%M%SZ}-{os.urandom(3).hex()}"
        store = MemoryStore(db_path)
        folds = _archive_copies(store, run_id, apply_layer, namespace, threshold, repository_root)
        merged = _apply_verdicts(store, run_id, verdicts)
        if not folds and not merged:
            run_id = ""
    return _report(
        survey,
        folds,
        verdicts,
        merged,
        namespace=namespace,
        apply=apply,
        run_id=run_id,
        recall_check=recall_check,
        generated_at=generated_at,
    )


def _archive_copies(
    store: MemoryStore,
    run_id: str,
    layer: int,
    namespace: str | None,
    threshold: float | None,
    repository_root: Path | None,
) -> list[Fold]:
    """Look again inside the write transaction, so that only what is still true is archived."""

    with store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            survey = survey_store(conn, namespace=namespace, threshold=threshold, repository_root=repository_root)
            folds = survey.archivable(layer)
            for fold in folds:
                _link(store, conn, run_id, fold.layer, fold.copy.id, fold.keeper.id)
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
    # The kept record takes over the copy's labels, so a filter that found the copy still finds the text.
    labels: dict[str, list[str]] = {}
    for fold in folds:
        extra = [
            tag
            for tag in fold.copy.tags
            if tag not in fold.keeper.tags and not tag.startswith((*RESERVED_POLICY_TAG_PREFIXES, DISTINCT_TAG))
        ]
        if extra:
            labels.setdefault(fold.keeper.id, []).extend(extra)
    for keeper_id, tags in labels.items():
        annotate_entry(store, keeper_id, tags=tags, provenance=_signature(run_id), actor=ACTOR)
    return folds


def _link(store: MemoryStore, conn: sqlite3.Connection, run_id: str, layer: int, copy_id: str, keeper_id: str) -> None:
    why = {1: "same text", 2: "same words in the same order", 3: "settled by the configured model"}[layer]
    conn.execute(
        "INSERT OR IGNORE INTO memory_revisions (predecessor_id, successor_id, actor, reason, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (copy_id, keeper_id, ACTOR, f"{ARCHIVE_REASON}{run_id} layer={layer}: {why}", store._utc_now()),
    )


def _signature(run_id: str, source_app: str = SOURCE_APP) -> dict[str, str | None]:
    return {"correlation_id": f"consolidate:{run_id}", "source_app": source_app}


def ask_model(survey: Survey) -> list[Verdict]:
    """Layer 3: put clusters that the words could not settle to the command the user configured."""

    command = resolve_upkeep_model_command()
    if not command:
        raise ValueError(
            "layer 3 needs a model: set [upkeep] model_command to a program that reads JSON and answers JSON"
        )
    verdicts: list[Verdict] = []
    for cluster in survey.disagreements[:MODEL_CLUSTER_LIMIT]:
        members = tuple(cluster)
        payload = {
            "schema": "amb.consolidate_cluster.v1",
            "question": "Do these records say the same thing? Answer same, different or merge.",
            "records": [
                {
                    "id": memory.id,
                    "created_at": memory.created_at,
                    "content": memory.content,
                    "trust": survey.trust[memory.id].score,
                }
                for memory in members
            ],
        }
        result = run_json_command(
            command,
            payload,
            timeout_seconds=resolve_upkeep_model_timeout_seconds(),
            env_allowlist=resolve_upkeep_model_env_allowlist(),
        )
        if result.returncode != 0:
            raise CommandProviderError(f"the upkeep model command exited with {result.returncode}")
        stated = {memory.id for memory in members if _is_stated(memory, survey)}
        verdicts.append(_parse_verdict(result.stdout, members, advice_only=bool(stated)))
    return verdicts


def _is_stated(memory: MemoryRow, survey: Survey) -> bool:
    return memory.record_type in PROTECTED_TYPES or any(
        reason.startswith("stated by the user") for reason, _ in survey.trust[memory.id].reasons
    )


def _parse_verdict(raw: str, members: tuple[MemoryRow, ...], *, advice_only: bool) -> Verdict:
    try:
        answer = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CommandProviderError("the upkeep model command did not answer with JSON") from exc
    if not isinstance(answer, dict) or answer.get("answer") not in {"same", "different", "merge"}:
        raise CommandProviderError('the upkeep model must answer {"answer": "same" | "different" | "merge"}')
    keep = str(answer.get("keep") or "")
    if keep not in {memory.id for memory in members}:
        keep = members[0].id
    content = str(answer.get("content") or "").strip()
    if answer["answer"] == "merge" and not 0 < len(content) <= MAX_MERGED_CHARS:
        raise CommandProviderError(f"a merge needs a content of 1 to {MAX_MERGED_CHARS} characters")
    return Verdict(members, answer["answer"], keep, content, str(answer.get("reason") or "")[:280], advice_only)


def _apply_verdicts(store: MemoryStore, run_id: str, verdicts: list[Verdict]) -> list[dict[str, Any]]:
    done: list[dict[str, Any]] = []
    for verdict in verdicts:
        if verdict.advice_only:
            continue
        ids = [memory.id for memory in verdict.members]
        if verdict.answer == "different":
            for index, memory_id in enumerate(ids[:-1]):
                tags = [f"{DISTINCT_TAG}{other}" for other in ids[index + 1 :]]
                annotate_entry(store, memory_id, tags=tags, provenance=_signature(run_id), actor=ACTOR)
            continue
        keeper_id = verdict.keep
        if verdict.answer == "merge":
            confidence = "" if "confidence:" in verdict.content.lower() else "\nconfidence: candidate"
            stored = store.store(
                namespace=verdict.members[0].namespace,
                content=f"{verdict.content}{confidence}",
                title=verdict.members[0].title,
                tags=["merged-by-model"],
                actor=ACTOR,
                source_app=SOURCE_APP,
                correlation_id=f"consolidate:{run_id}",
            )
            keeper_id = str(stored["id"])
        with store._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            # Skip a member that changed while the model was thinking.
            copies = [memory_id for memory_id in ids if memory_id != keeper_id and read_current(conn, memory_id)]
            if read_current(conn, keeper_id) is None:
                conn.rollback()
                continue
            for copy_id in copies:
                _link(store, conn, run_id, 3, copy_id, keeper_id)
            conn.commit()
        done.append({"answer": verdict.answer, "keeper": keeper_id, "archived": copies})
    return done


def undo(db_path: Path, run_id: str) -> dict[str, Any]:
    """Bring back what one run archived, except a copy whose kept record has been replaced since."""

    open_database_read_only(db_path).close()
    store = MemoryStore(db_path)
    restored: list[str] = []
    skipped: list[dict[str, str]] = []
    removed: list[str] = []
    signed = f"{ARCHIVE_REASON}{run_id} "
    with store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            links = {
                str(row["predecessor_id"]): str(row["successor_id"])
                for row in conn.execute(
                    "SELECT predecessor_id, successor_id FROM memory_revisions WHERE substr(reason, 1, ?) = ?",
                    (len(signed), signed),
                )
            }
            for copy_id, keeper_id in links.items():
                final = keeper_id
                while final in links:
                    final = links[final]
                if read_current(conn, final) is None:
                    skipped.append({"id": copy_id, "kept": final, "reason": "the kept record was replaced or deleted"})
                    continue
                restored.append(copy_id)
            for copy_id in restored:
                conn.execute(
                    "DELETE FROM memory_revisions WHERE predecessor_id = ? AND successor_id = ?",
                    (copy_id, links[copy_id]),
                )
                conn.execute(
                    "INSERT INTO memory_annotations (memory_id, provenance_json, actor, created_at) VALUES (?, ?, ?, ?)",
                    (
                        copy_id,
                        json.dumps(_signature(run_id, UNDO_SOURCE_APP), sort_keys=True),
                        ACTOR,
                        store._utc_now(),
                    ),
                )
            for row in conn.execute(
                "SELECT id FROM memories WHERE source_app = ? AND correlation_id = ?",
                (SOURCE_APP, f"consolidate:{run_id}"),
            ).fetchall():
                merged_id = str(row["id"])
                if merged_id in {links[copy_id] for copy_id in restored} and read_current(conn, merged_id):
                    delete_entry_in_transaction(
                        conn, root_id=merged_id, deleted_at=store._utc_now(), root_cause="consolidate_undo"
                    )
                    removed.append(merged_id)
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
    return {
        "schema": UNDO_SCHEMA,
        "run_id": run_id,
        "found": bool(links),
        "restored": restored,
        "skipped": skipped,
        "removed_merges": removed,
    }


def _report(
    survey: Survey,
    folds: list[Fold],
    verdicts: list[Verdict],
    merged: list[dict[str, Any]],
    *,
    namespace: str | None,
    apply: bool,
    run_id: str,
    recall_check: dict[str, Any],
    generated_at: datetime,
) -> dict[str, Any]:
    def brief(memory: MemoryRow) -> dict[str, Any]:
        return {
            "id": memory.id,
            "namespace": memory.namespace,
            "label": label(memory),
            "created_at": memory.created_at,
            "client": memory.source_client,
            "trust": survey.trust[memory.id].as_dict(),
        }

    disputed = {memory.id for cluster in survey.disagreements for memory in cluster}
    copies = {fold.copy.id for fold in survey.folds}
    low = [
        memory
        for memory_id, memory in survey.current.items()
        if memory_id not in disputed | copies and survey.trust[memory_id].level == "needs a look"
    ]
    clients = [{origin(asdict(memory)).split("|")[0] for memory in (fold.copy, fold.keeper)} for fold in survey.folds]
    return {
        "schema": REPORT_SCHEMA,
        "mode": "applied" if apply else "dry-run",
        "run_id": run_id or None,
        "generated_at": generated_at.isoformat(),
        "namespace": namespace,
        "funnel": funnel(survey),
        "layers": {
            "1": {
                "copies": sum(fold.layer == 1 for fold in survey.folds),
                "expired": len(survey.expired),
                "replaced": survey.replaced,
                "expired_signals": survey.finished_signals,
                "copies_across_clients": sum(len(names - {""}) > 1 for names in clients),
                "same_text_in_other_namespaces": len(survey.shared),
            },
            "2": {
                **survey.similarity,
                "copies": sum(fold.layer == 2 for fold in survey.folds),
                "may_disagree": len(survey.disagreements),
            },
            "3": {
                "asked": len(verdicts),
                "applied": merged,
                "answers": [
                    {
                        "ids": [memory.id for memory in verdict.members],
                        "answer": verdict.answer,
                        "reason": verdict.reason,
                        "advice_only": verdict.advice_only,
                    }
                    for verdict in verdicts
                ],
            },
        },
        "archived" if apply else "would_archive": [
            {"copy": brief(fold.copy), "kept": brief(fold.keeper), "layer": fold.layer} for fold in folds
        ],
        "left_in_place": [
            {"copy": brief(fold.copy), "kept": brief(fold.keeper), "referenced_by": fold.held_by}
            for fold in survey.folds
            if fold.held_by
        ],
        "may_disagree": [[brief(memory) for memory in cluster] for cluster in survey.disagreements],
        "needs_a_look": [brief(memory) for memory in low],
        "tokens_saved": sum(tokens(fold.copy.content) for fold in folds),
        "recall_check": recall_check,
    }


def render_markdown(report: dict[str, Any], *, limit: int = 5) -> str:
    applied = report["mode"] == "applied"
    folds = report["archived"] if applied else report["would_archive"]
    lines = ["# Memory upkeep", ""]
    where = report["namespace"] or "all namespaces"
    if applied:
        run = report["run_id"]
        lines.append(f"Archived {len(folds)} in {where}. " + (f"Undo: `consolidate --undo {run}`" if run else ""))
    else:
        lines.append(f"Report for {where}. Nothing was changed.")
    lines.extend(["", "Before this run:" if applied else "How far each record gets:", ""])
    for step in report["funnel"]:
        dropped = "; ".join(f"{item['count']} {item['reason']}" for item in step["dropped"])
        lines.append(f"- {step['step']}: {step['count']}" + (f" ({dropped})" if dropped else ""))
    if folds:
        title = "Archived copies" if applied else "Copies"
        lines.extend(["", f"## {title}", ""])
        for fold in folds[:limit]:
            lines.append(f"- {fold['copy']['label']} (`{fold['copy']['id']}`, keeps `{fold['kept']['id']}`)")
        lines.extend(_more(folds, limit))
        if not applied:
            second = sum(fold["layer"] == 2 for fold in folds)
            lines.append(
                "\n`--apply` archives the copies with the same text."
                + (f" {second} more, with the same words, need `--apply --layer 2`." if second else "")
            )
        lines.append(f"\nAbout {report['tokens_saved']} tokens of repeated text.")
        check = report["recall_check"]
        before, after = check["before"], check["after"]
        lines.append(
            f"Recall check, top {check['limit']}: kept records found {before['kept_found']} -> {after['kept_found']}"
            f" of {check['kept_asked']}, copies shown {before['copies_shown']} -> {after['copies_shown']},"
            f" other records found {before['untouched_found']} -> {after['untouched_found']}"
            f" of {check['untouched_asked']}."
        )
    if report["may_disagree"]:
        lines.extend(["", "## May disagree", "", "Settle each with `revise`, or tag one `distinct_from:<id>`.", ""])
        for cluster in report["may_disagree"][:limit]:
            lines.append("- " + " | ".join(f"{item['label']} (`{item['id']}`)" for item in cluster))
        lines.extend(_more(report["may_disagree"], limit))
    if report["needs_a_look"]:
        lines.extend(["", "## Needs a look", ""])
        for item in report["needs_a_look"][:limit]:
            reasons = ", ".join(f"{reason['reason']} {reason['points']:+d}" for reason in item["trust"]["reasons"])
            lines.append(f"- {item['label']} (`{item['id']}`): trust {item['trust']['score']}, {reasons}")
        lines.extend(_more(report["needs_a_look"], limit))
    if report["left_in_place"]:
        lines.append(f"\n{len(report['left_in_place'])} copies stay because another record points at them.")
    signals = report["layers"]["1"]["expired_signals"]
    if signals:
        lines.append(f"\n{signals} expired signals: see `signal-cleanup`.")
    return "\n".join(lines)


def _more(items: list[Any], limit: int) -> list[str]:
    return [f"- and {len(items) - limit} more (`--format json` lists all)"] if len(items) > limit else []


def run_nightly(db_path: Path, *, now: datetime | None = None) -> dict[str, Any] | None:
    """Once a day: write the report. In apply mode, also archive layer 1 copies and escalate stale items. None when not due."""

    mode = resolve_upkeep_nightly()
    local = (now or datetime.now(UTC)).astimezone()
    today = local.date().isoformat()
    folder = resolve_upkeep_dir()

    def due() -> bool:
        # A night that was missed because the machine slept runs at the next chance.
        ran_today = load_json_state(folder / "state.json").get("last_run") == today
        return mode != "off" and not ran_today and local.hour >= resolve_upkeep_hour()

    if not due() or not db_path.is_file():
        return None
    with ServiceFileLock(folder / "upkeep.lock"):
        if not due():
            return None
        report = consolidate(db_path, namespace=None, apply=mode == "apply", now=now)
        report["open_items"] = digest(db_path, None, apply=mode == "apply", now=now)
        report["skills"] = skills = _verify_skills(db_path)
        write_json_state_atomic(folder / LATEST_REPORT, report)
        page = folder / f"{today}.md"
        text = f"{render_markdown(report, limit=20)}\n\n## Open items\n\n{render_digest(report['open_items'])}\n"
        if skills["skills"]:
            text += f"\n## Skills\n\n{render_verify(skills)}\n"
        page.write_text(text, encoding="utf-8")
        ensure_private_file(page)
        oldest = (local.date() - timedelta(days=KEPT_REPORTS)).isoformat()
        for old in folder.glob("20??-??-??.md"):
            if old.stem < oldest:
                old.unlink(missing_ok=True)
        write_json_state_atomic(folder / "state.json", {"last_run": today})
    return report


def _verify_skills(db_path: Path) -> dict[str, Any]:
    # A server runs in the folder of one project, so the daily report covers the home folder and the configuration.
    conn = open_database_read_only(db_path)
    try:
        return verify(conn, DEFAULT_NAMESPACE, default_catalogs(None))
    finally:
        conn.close()


def start_nightly(db_path: Path) -> threading.Thread:
    """Run the nightly report from a server that is already up, so that nobody has to set up a scheduler."""

    def loop() -> None:
        time.sleep(FIRST_CHECK_SECONDS)
        while True:
            try:
                run_nightly(db_path)
            except ServiceLockConflict:
                pass  # Another server is doing it.
            except Exception as exc:  # A report must never take the server down.
                print(f"agent-memory-bridge: nightly upkeep failed ({type(exc).__name__})", file=sys.stderr)
            time.sleep(CHECK_SECONDS)

    thread = threading.Thread(target=loop, name="amb-upkeep", daemon=True)
    thread.start()
    return thread


def startup_notice(namespace: str, *, bridge_home: Path, db_path: Path) -> str | None:
    """One line for the start of a session when the last report found records that still disagree."""

    report = load_json_state(bridge_home / "upkeep" / LATEST_REPORT)
    clusters = [
        cluster
        for cluster in report.get("may_disagree") or []
        if all(item.get("namespace") == namespace for item in cluster)
    ]
    if not clusters or not db_path.is_file():
        return None
    conn = open_database_read_only(db_path)
    try:
        # Someone may have settled a pair since the report was written.
        open_clusters = []
        for cluster in clusters:
            members = [memory for item in cluster if (memory := read_current(conn, str(item["id"]))) is not None]
            stated = all(memory.record_type in STATED_TYPES for memory in members)
            if len(members) > 1 and stated and not any(known_apart(members[0], other) for other in members[1:]):
                open_clusters.append(members)
    finally:
        conn.close()
    if not open_clusters:
        return None
    first = " / ".join(f'"{truncate_on_word(label(memory), 80)}"' for memory in open_clusters[0][:2])
    more = f" and {len(open_clusters) - 1} more" if len(open_clusters) > 1 else ""
    return (
        f"[amb-upkeep] Current records in `{namespace}` may disagree: {first}{more}. If your task touches one, "
        "recall both, ask the user once which holds, and `revise` the other. "
        "The full list: `agent-memory-bridge consolidate`."
    )


def add_consolidate_parser(subparsers: Any) -> None:
    parser = subparsers.add_parser(
        "consolidate",
        help="Show copies, expired records, disagreements and trust; archive copies with --apply; undo a run.",
        description="Reports by default and changes nothing. Run it on the machine that holds the store.",
    )
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--namespace", help="Namespace to read (default: bound namespace, else project:<folder>).")
    scope.add_argument("--all", action="store_true", help="Read all namespaces.")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--dry-run", action="store_true", help="Report only. This is the default.")
    action.add_argument("--apply", action="store_true", help="Archive copies. Nothing is deleted.")
    action.add_argument("--undo", metavar="RUN_ID", help="Bring back what one run archived.")
    parser.add_argument(
        "--layer",
        type=int,
        choices=(1, 2, 3),
        help="How far --apply goes: 1 same text (default), 2 also same words, 3 also ask the configured model.",
    )
    parser.add_argument(
        "--similarity", type=float, help="Cosine from 0 to 1 above which two records are compared as one topic."
    )
    parser.add_argument("--limit", type=int, default=5, help="Examples per section in the Markdown report.")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="Output format.")


def run_consolidate(args: argparse.Namespace) -> int:
    db_path = resolve_bridge_db_path()
    try:
        if args.undo:
            result = undo(db_path, args.undo)
            if args.format == "json":
                print(json.dumps(result, indent=2, ensure_ascii=False))
            elif result["found"]:
                print(f"Brought back {len(result['restored'])} archived by {args.undo}.")
                for item in result["skipped"]:
                    print(f"Left archived: {item['id']} ({item['reason']}: {item['kept']})")
            else:
                print(f"No run {args.undo} in this store.", file=sys.stderr)
            return 0 if result["found"] else 1
        if args.similarity is not None and not 0 < args.similarity <= 1:
            raise ValueError("--similarity must be above 0 and at most 1")
        report = consolidate(
            db_path,
            namespace=None if args.all else resolve_default_namespace(args.namespace),
            layer=args.layer,
            apply=args.apply,
            threshold=args.similarity,
            repository_root=None if args.all else Path.cwd(),
        )
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(f"agent-memory-bridge consolidate: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(render_markdown(report, limit=max(1, args.limit)))
    return 0
