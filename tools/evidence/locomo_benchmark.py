"""LoCoMo evidence-retrieval benchmark for AMB.

LoCoMo (Maharana et al., ACL 2024) is a set of 10 long, multi-session
conversations with question/answer pairs. Each answer cites the dialog turns
that hold its evidence. This benchmark stores every turn as an AMB memory,
asks each question through ``MemoryStore.recall``, and checks whether the
evidence turns come back in the top k.

It measures retrieval only. It does not generate answers or use an LLM judge,
so its numbers are not comparable to answer-accuracy scores such as LoCoMo
"J" scores. Categories 1-4 are scored; category 5 (adversarial, no answer) is
left out, as in most published LoCoMo evaluations.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import tempfile
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REPORT_PATH = ROOT / "benchmark" / "latest-locomo-report.json"
LOCOMO_URL = "https://raw.githubusercontent.com/snap-research/locomo/main/data/locomo10.json"
CATEGORIES = {1: "multi-hop", 2: "temporal", 3: "open-domain", 4: "single-hop"}
KS = (1, 5, 10)
NAMESPACE = "benchmark:locomo"
_WORD_RE = re.compile(r"[a-z0-9]+")


def conversation_turns(conversation: dict[str, Any]) -> list[dict[str, str]]:
    """Flatten one LoCoMo conversation into turns with their dialog id."""
    turns: list[dict[str, str]] = []
    session = 1
    while f"session_{session}" in conversation:
        date = str(conversation.get(f"session_{session}_date_time") or "")
        for turn in conversation[f"session_{session}"]:
            text = str(turn["text"])
            if turn.get("blip_caption"):
                text += f" [shares a photo of {turn['blip_caption']}]"
            turns.append({"id": str(turn["dia_id"]), "date": date, "speaker": str(turn["speaker"]), "text": text})
        session += 1
    return turns


def scored_questions(sample: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        qa
        for qa in sample["qa"]
        if qa.get("category") in CATEGORIES and [e for e in qa.get("evidence") or [] if str(e).strip()]
    ]


def rank_with_amb(turns: list[dict[str, str]], questions: list[dict[str, Any]], workdir: Path) -> list[list[str]]:
    from agent_mem_bridge.storage import MemoryStore

    store = MemoryStore(workdir / "bridge.db", log_dir=workdir / "logs")
    turn_for_memory: dict[str, str] = {}
    for turn in turns:
        stored = store.store(
            NAMESPACE,
            content=f"{turn['speaker']}: {turn['text']}",
            title=f"{turn['date']} · {turn['speaker']}",
        )
        turn_for_memory[str(stored["id"])] = turn["id"]
    ranked: list[list[str]] = []
    for qa in questions:
        result = store.recall(NAMESPACE, query=str(qa["question"]), limit=max(KS))
        ranked.append([turn_for_memory.get(str(item.get("id")), "") for item in result.get("items") or []])
    return ranked


def rank_with_bm25(turns: list[dict[str, str]], questions: list[dict[str, Any]]) -> list[list[str]]:
    """Okapi BM25 (k1=1.5, b=0.75) over the same turn text: the plain baseline."""
    docs = [_words(f"{t['date']} {t['speaker']}: {t['text']}") for t in turns]
    average_length = sum(len(doc) for doc in docs) / max(len(docs), 1)
    frequencies = [Counter(doc) for doc in docs]
    document_frequency: Counter[str] = Counter(word for doc in docs for word in set(doc))
    total = len(docs)
    idf = {word: math.log((total - df + 0.5) / (df + 0.5) + 1) for word, df in document_frequency.items()}
    ranked: list[list[str]] = []
    for qa in questions:
        query = _words(str(qa["question"]))
        scores = []
        for index, (doc, freq) in enumerate(zip(docs, frequencies, strict=True)):
            norm = 1.5 * (1 - 0.75 + 0.75 * len(doc) / average_length)
            score = sum(idf.get(w, 0.0) * freq[w] * 2.5 / (freq[w] + norm) for w in query if w in freq)
            scores.append((-score, index))
        scores.sort()
        ranked.append([turns[index]["id"] for _, index in scores[: max(KS)]])
    return ranked


def rank_with_fts5_porter(turns: list[dict[str, str]], questions: list[dict[str, Any]]) -> list[list[str]]:
    """SQLite FTS5 bm25 with the Porter stemmer, every question word OR-ed: a stronger lexical baseline."""
    import sqlite3

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE VIRTUAL TABLE turns USING fts5(turn_id UNINDEXED, body, tokenize='porter unicode61')")
    conn.executemany(
        "INSERT INTO turns(turn_id, body) VALUES (?, ?)",
        [(t["id"], f"{t['date']} {t['speaker']}: {t['text']}") for t in turns],
    )
    ranked: list[list[str]] = []
    for qa in questions:
        words = _words(str(qa["question"]))
        if not words:
            ranked.append([])
            continue
        match = " OR ".join(f'"{word}"' for word in words)
        rows = conn.execute(
            "SELECT turn_id FROM turns WHERE turns MATCH ? ORDER BY bm25(turns) LIMIT ?", (match, max(KS))
        ).fetchall()
        ranked.append([row[0] for row in rows])
    conn.close()
    return ranked


def score(questions: list[dict[str, Any]], ranked: list[list[str]]) -> dict[str, dict[str, float]]:
    totals: dict[str, dict[str, float]] = {}
    for qa, top in zip(questions, ranked, strict=True):
        evidence = {str(e).strip() for e in qa["evidence"] if str(e).strip()}
        for bucket in ("all", CATEGORIES[int(qa["category"])]):
            row = totals.setdefault(bucket, {"questions": 0.0})
            row["questions"] += 1
            for k in KS:
                found = set(top[:k]) & evidence
                row[f"recall@{k}"] = row.get(f"recall@{k}", 0.0) + len(found) / len(evidence)
                row[f"hit@{k}"] = row.get(f"hit@{k}", 0.0) + (1.0 if found else 0.0)
    for row in totals.values():
        count = row["questions"]
        for key in [key for key in row if key != "questions"]:
            row[key] = round(row[key] / count, 4)
        row["questions"] = int(count)
    return totals


def run_locomo_benchmark(data_path: Path) -> dict[str, Any]:
    raw = data_path.read_bytes()
    samples = json.loads(raw)
    started = time.perf_counter()
    all_questions: list[dict[str, Any]] = []
    ranked: dict[str, list[list[str]]] = {"amb": [], "bm25": [], "fts5_porter": []}
    turn_count = 0
    for sample in samples:
        turns = conversation_turns(sample["conversation"])
        questions = scored_questions(sample)
        turn_count += len(turns)
        all_questions += questions
        # SQLite may hold the file a moment after the last query; Windows then refuses the delete.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            ranked["amb"] += rank_with_amb(turns, questions, Path(tmp))
        ranked["bm25"] += rank_with_bm25(turns, questions)
        ranked["fts5_porter"] += rank_with_fts5_porter(turns, questions)
    from agent_mem_bridge.cli import _package_version

    return {
        "benchmark": "locomo-evidence-retrieval",
        "generated_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "dataset": {
            "source": LOCOMO_URL,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "conversations": len(samples),
            "turns": turn_count,
            "scored_questions": len(all_questions),
            "categories": CATEGORIES,
        },
        "config": {
            "amb_version": _package_version(),
            "retrieval_mode": "lexical (default, no embeddings), FTS5 with Porter stemming",
            "memory_per_turn": "content = 'speaker: text', title = 'date · speaker'",
            "k": list(KS),
            "baselines": {
                "bm25": "Okapi BM25, k1=1.5, b=0.75, no stemming, same text",
                "fts5_porter": "SQLite FTS5 bm25 with the Porter stemmer, all question words OR-ed",
            },
            "llm": "none",
        },
        "results": {system: score(all_questions, lists) for system, lists in ranked.items()},
        "seconds": round(time.perf_counter() - started, 1),
    }


def _words(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower())
