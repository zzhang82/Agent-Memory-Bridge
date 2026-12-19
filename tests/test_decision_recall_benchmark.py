from __future__ import annotations

import json
from pathlib import Path

from tools.evidence.decision_recall_benchmark import run_decision_recall_benchmark

SUITE = {
    "cases": [
        {
            "id": "package-manager",
            "versions": [
                {"day": 1, "claim": "Use npm for installing packages.", "reason": "It ships with Node."},
                {
                    "day": 9,
                    "claim": "Use pnpm, not npm, for installing packages.",
                    "reason": "npm lockfile drift broke CI.",
                },
            ],
            "questions": ["Which tool do we use for installing packages?"],
            "noise": [{"day": 12, "text": "Someone ran npm install on an old branch."}],
        }
    ],
    "general_noise": [{"day": 5, "text": "Team lunch is on Friday."}],
}


def test_revise_keeps_the_replaced_decision_out_while_store_all_returns_it(tmp_path: Path) -> None:
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps(SUITE), encoding="utf-8")

    report = run_decision_recall_benchmark(cases)

    amb, store_all = report["results"]["amb_revise"], report["results"]["store_all"]
    assert report["dataset"] == {
        "file": "cases.json",
        "cases": 1,
        "questions": 1,
        "decision_versions": 2,
    }
    assert amb["current@3"] == 1.0
    assert amb["stale@5"] == 0.0
    assert store_all["stale@5"] == 1.0
    assert store_all["clean@5"] == 0.0


def test_checked_in_cases_are_well_formed() -> None:
    suite = json.loads(Path("benchmark/decision-recall-cases.json").read_text(encoding="utf-8"))
    assert len(suite["cases"]) == 24
    for case in suite["cases"]:
        days = [version["day"] for version in case["versions"]]
        assert days == sorted(days) and len(days) >= 2, case["id"]
        assert len(case["questions"]) == 2, case["id"]
