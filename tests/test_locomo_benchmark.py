from __future__ import annotations

import json
from pathlib import Path

from tools.evidence.locomo_benchmark import conversation_turns, run_locomo_benchmark, score


def _sample() -> dict:
    return {
        "conversation": {
            "speaker_a": "Ana",
            "speaker_b": "Ben",
            "session_1_date_time": "1:00 pm on 3 May, 2023",
            "session_1": [
                {"speaker": "Ana", "dia_id": "D1:1", "text": "I adopted a grey cat named Pepper last week."},
                {"speaker": "Ben", "dia_id": "D1:2", "text": "Nice! I started learning the violin."},
            ],
            "session_2_date_time": "2:00 pm on 9 May, 2023",
            "session_2": [
                {
                    "speaker": "Ana",
                    "dia_id": "D2:1",
                    "text": "We moved to Lisbon for my new job.",
                    "blip_caption": "a tram",
                },
            ],
        },
        "qa": [
            {"question": "What is the name of Ana's cat?", "answer": "Pepper", "evidence": ["D1:1"], "category": 4},
            {"question": "Where did Ana go for her new job?", "answer": "Lisbon", "evidence": ["D2:1"], "category": 4},
            {"question": "What did Ben not do?", "evidence": ["D1:2"], "category": 5},
        ],
    }


def test_conversation_turns_flattens_sessions_with_captions() -> None:
    turns = conversation_turns(_sample()["conversation"])
    assert [turn["id"] for turn in turns] == ["D1:1", "D1:2", "D2:1"]
    assert "[shares a photo of a tram]" in turns[2]["text"]
    assert turns[2]["date"] == "2:00 pm on 9 May, 2023"


def test_score_counts_recall_and_hits_per_category() -> None:
    questions = [
        {"evidence": ["D1:1", "D1:2"], "category": 1},
        {"evidence": ["D2:1"], "category": 4},
    ]
    totals = score(questions, [["D1:1", "X"], ["X"] * 10 + ["D2:1"]])
    assert totals["all"]["questions"] == 2
    assert totals["multi-hop"]["recall@1"] == 0.5
    assert totals["multi-hop"]["hit@1"] == 1.0
    assert totals["single-hop"]["hit@10"] == 0.0


def test_run_locomo_benchmark_finds_evidence_and_skips_adversarial(tmp_path: Path) -> None:
    data = tmp_path / "locomo.json"
    data.write_text(json.dumps([_sample()]), encoding="utf-8")
    report = run_locomo_benchmark(data)
    assert report["dataset"]["scored_questions"] == 2
    assert report["config"]["llm"] == "none"
    for system in ("amb", "bm25", "fts5_porter"):
        assert report["results"][system]["all"]["hit@1"] == 1.0
