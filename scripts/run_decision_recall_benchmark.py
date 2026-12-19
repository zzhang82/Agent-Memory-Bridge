from __future__ import annotations
# ruff: noqa: E402, I001

import argparse
import json
from pathlib import Path

from _source_imports import ensure_source_root

ensure_source_root()


from tools.evidence.decision_recall_benchmark import (
    DEFAULT_CASES_PATH,
    DEFAULT_REPORT_PATH,
    run_decision_recall_benchmark,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Decision recall benchmark: current decision in, replaced one out.")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES_PATH)
    parser.add_argument("--report-path", type=Path, default=DEFAULT_REPORT_PATH)
    args = parser.parse_args()
    report = run_decision_recall_benchmark(args.cases)
    rendered = json.dumps(report, indent=2)
    args.report_path.parent.mkdir(parents=True, exist_ok=True)
    args.report_path.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
