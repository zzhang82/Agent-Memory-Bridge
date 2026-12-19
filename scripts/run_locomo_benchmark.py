from __future__ import annotations
# ruff: noqa: E402, I001

import argparse
import json
import urllib.request
from pathlib import Path

from _source_imports import ensure_source_root

ensure_source_root()


from tools.evidence.locomo_benchmark import DEFAULT_REPORT_PATH, LOCOMO_URL, run_locomo_benchmark


def main() -> None:
    args = _parse_args()
    data_path: Path = args.data
    if not data_path.exists():
        data_path.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(LOCOMO_URL, data_path)  # noqa: S310 - fixed https URL
    report = run_locomo_benchmark(data_path)
    rendered = json.dumps(report, indent=2)
    args.report_path.parent.mkdir(parents=True, exist_ok=True)
    args.report_path.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="LoCoMo evidence-retrieval benchmark for AMB.")
    parser.add_argument("--data", type=Path, default=Path(".cache/locomo/locomo10.json"))
    parser.add_argument("--report-path", type=Path, default=DEFAULT_REPORT_PATH)
    return parser.parse_args()


if __name__ == "__main__":
    main()
