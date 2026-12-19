"""Decision recall: does memory return the current decision, and keep the replaced one out?

Each case is one project decision that changed over time ("use npm" on day 3,
"use pnpm, not npm" on day 41), plus chat-style notes that mention the topic,
some after the change. Every system gets the same notes in the same order and
uses the same AMB search engine. They differ only in how a changed decision is
written:

- ``amb_revise`` stores the first version and records each change with
  ``revise``, which marks the old version superseded (how AMB agents work).
- ``store_all`` stores every version as its own memory, like a memory layer
  that keeps adding notes.
- ``store_all_newest_first`` is ``store_all`` with the top 20 results
  re-ordered newest first, a cheap way to prefer the latest version.

Each question is scored on whether the current version is in the top k and
whether any replaced version is.
"""

from __future__ import annotations

import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CASES_PATH = ROOT / "benchmark" / "decision-recall-cases.json"
DEFAULT_REPORT_PATH = ROOT / "benchmark" / "latest-decision-recall-report.json"
NAMESPACE = "project:decision-recall"
KS = (1, 3, 5)
SYSTEMS = ("amb_revise", "store_all", "store_all_newest_first")


def decision_content(claim: str, reason: str) -> str:
    from agent_mem_bridge.structured_record import build_structured_content

    return build_structured_content({"record_type": "decision", "claim": claim, "reason": reason})


def _timeline(suite: dict[str, Any]) -> list[dict[str, Any]]:
    """Every note and decision version as one stream, oldest first."""
    events: list[dict[str, Any]] = []
    for case in suite["cases"]:
        for index, version in enumerate(case["versions"]):
            events.append({"day": version["day"], "case": case["id"], "version": index, **version})
        events.extend({"day": note["day"], "case": case["id"], "note": note["text"]} for note in case["noise"])
    events.extend({"day": note["day"], "case": None, "note": note["text"]} for note in suite["general_noise"])
    return sorted(events, key=lambda event: (event["day"], event.get("version", -1)))


def build_store(
    system: str, suite: dict[str, Any], workdir: Path
) -> tuple[Any, dict[str, tuple[str | None, Any, int]]]:
    """Write the timeline into a fresh store. Returns the store and memory id -> (case, version, day)."""
    from agent_mem_bridge.storage import MemoryStore

    store = MemoryStore(workdir / "bridge.db", log_dir=workdir / "logs")
    labels: dict[str, tuple[str | None, Any, int]] = {}
    latest_id: dict[str, str] = {}
    for event in _timeline(suite):
        if "note" in event:
            stored = store.store(NAMESPACE, event["note"])
            labels[str(stored["id"])] = (event["case"], "note", event["day"])
            continue
        content = decision_content(event["claim"], event["reason"])
        case_id = event["case"]
        if system == "amb_revise" and case_id in latest_id:
            revised = store.revise(latest_id[case_id], replacement_content=content, title=event["claim"])
            new_id = str(revised["successor_id"])
        else:
            new_id = str(store.store(NAMESPACE, content, title=event["claim"])["id"])
        latest_id[case_id] = new_id
        labels[new_id] = (case_id, event["version"], event["day"])
    return store, labels


def rank(system: str, store: Any, labels: dict[str, tuple[str | None, Any, int]], question: str) -> list[str]:
    limit = 20 if system == "store_all_newest_first" else max(KS)
    items = store.recall(NAMESPACE, query=question, limit=limit).get("items") or []
    ids = [str(item.get("id")) for item in items if str(item.get("id")) in labels]
    if system == "store_all_newest_first":
        ids = sorted(ids, key=lambda memory_id: -labels[memory_id][2])
    return ids[: max(KS)]


def score_question(
    case: dict[str, Any], ranked: list[str], labels: dict[str, tuple[str | None, Any, int]]
) -> dict[str, Any]:
    current = len(case["versions"]) - 1
    marks = [labels[memory_id] for memory_id in ranked]
    row: dict[str, Any] = {}
    for k in KS:
        top = marks[:k]
        has_current = any(label[0] == case["id"] and label[1] == current for label in top)
        has_stale = any(label[0] == case["id"] and isinstance(label[1], int) and label[1] < current for label in top)
        row[f"current@{k}"] = has_current
        row[f"stale@{k}"] = has_stale
        row[f"clean@{k}"] = has_current and not has_stale
    return row


def run_decision_recall_benchmark(cases_path: Path | None = None) -> dict[str, Any]:
    cases_file = cases_path or DEFAULT_CASES_PATH
    suite = json.loads(cases_file.read_text(encoding="utf-8"))
    results: dict[str, Any] = {}
    misses: dict[str, list[dict[str, str]]] = {}
    for system in SYSTEMS:
        rows: list[dict[str, Any]] = []
        misses[system] = []
        # SQLite may hold the file a moment after the last query; Windows then refuses the delete.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            store, labels = build_store(system, suite, Path(tmp))
            for case in suite["cases"]:
                for question in case["questions"]:
                    row = score_question(case, rank(system, store, labels, question), labels)
                    rows.append(row)
                    if not row["clean@1"]:
                        misses[system].append({"case": case["id"], "question": question})
        results[system] = {key: round(sum(1 for row in rows if row[key]) / len(rows), 4) for key in rows[0]}
        results[system]["questions"] = len(rows)
    from agent_mem_bridge.cli import _package_version

    return {
        "benchmark": "decision-recall",
        "generated_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "dataset": {
            "file": cases_file.name,
            "cases": len(suite["cases"]),
            "questions": sum(len(case["questions"]) for case in suite["cases"]),
            "decision_versions": sum(len(case["versions"]) for case in suite["cases"]),
        },
        "config": {"amb_version": _package_version(), "retrieval_mode": "lexical (default)", "k": list(KS)},
        "results": results,
        "misses_at_1": misses,
    }
