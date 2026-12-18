"""Create pre-open parity predictions with the per-symbol v2 bundle."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from ..preopen_v1.predict import load_bundle, predict_preopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, help="Directory produced by preopen_v2.train")
    parser.add_argument("--snapshot", required=True, help="Previous completed-session feature snapshot Parquet")
    parser.add_argument("--date", required=True, help="Target session YYYY-MM-DD")
    parser.add_argument("--output", required=True, help="New JSON output path; existing files are preserved")
    args = parser.parse_args()
    result = predict_preopen(load_bundle(args.bundle), pd.read_parquet(args.snapshot), args.date)
    with Path(args.output).open("x", encoding="utf-8") as handle:
        json.dump(result.to_dict("records"), handle, indent=2, ensure_ascii=False)
    print(result.to_string(index=False))


if __name__ == "__main__":
    main()
