"""Run Task 1 V3.6 latent movement evaluation."""
from __future__ import annotations

import argparse
import platform
from pathlib import Path

import pandas as pd
import sklearn
import yaml

from ..minute_research.data import sha256, write_json
from .report import build as build_report
from .validation import attach_movement_labels, run as run_validation


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="configs/task1_movement_target_v36.yaml")
    parser.add_argument("--stage", required=True, choices=["train", "report", "all"])
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    config_path = root / args.config
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    output = root / config["run_output"]
    reference = root / config["reference_v3_run"]
    if config["sealed_start"] != "2026-06-12" or config["cutoff"] != "15:45":
        raise ValueError("V3.6 boundary is locked")
    if args.stage in {"train", "all"}:
        pins = {
            root / config["dataset"] / "features.parquet": config["features_sha256"],
            root / config["daily_reference"]: config["daily_reference_sha256"],
            reference / "oof_predictions.csv": config["reference_v3_oof_sha256"],
            reference / "selections.csv": config["reference_v3_selections_sha256"],
            reference / "locked_evaluation_dates.csv": config["reference_v3_dates_sha256"],
            reference / "locked_outer_folds.csv": config["reference_v3_folds_sha256"],
        }
        for path, expected in pins.items():
            if sha256(path) != expected:
                raise ValueError(f"Frozen input changed: {path}")
        output.mkdir(parents=True, exist_ok=False)
        sources = list(Path(__file__).parent.glob("*.py"))
        write_json(output / "frozen_config.json", config)
        write_json(output / "run_manifest.json", {
            "python": platform.python_version(), "sklearn": sklearn.__version__,
            "config_sha256": sha256(config_path),
            "source_sha256": {path.name: sha256(path) for path in sources},
            "sealed_test_scored": False,
        })
        frame = pd.read_parquet(root / config["dataset"] / "features.parquet")
        daily = pd.read_parquet(root / config["daily_reference"])
        sealed = pd.Timestamp(config["sealed_start"])
        if (frame.trade_date >= sealed).any() or (daily.trade_date >= sealed).any():
            raise ValueError("Sealed rows materialized")
        frame = attach_movement_labels(frame, daily)
        run_validation(frame, config, root, output)
    if args.stage in {"report", "all"}:
        if not (output / "training_complete.json").exists():
            raise ValueError("V3.6 training incomplete")
        build_report(config, output)


if __name__ == "__main__":
    main()
