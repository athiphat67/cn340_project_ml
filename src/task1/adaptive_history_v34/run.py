"""Run V3.4 adaptive-history evaluation and source audit."""
from __future__ import annotations

import argparse
import platform
from pathlib import Path

import pandas as pd
import sklearn
import yaml

from ..minute_research.data import sha256, write_json
from .audit import build as build_audit
from .report import build as build_report
from .validation import run as run_validation


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="configs/task1_adaptive_history_v34.yaml")
    parser.add_argument("--stage", required=True, choices=["train", "report", "all"])
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    config_path = root / args.config
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    output = root / config["run_output"]
    reference = root / config["reference_v3_run"]
    if config["sealed_start"] != "2026-06-12" or config["cutoff"] != "15:45":
        raise ValueError("V3.4 boundary is locked")
    if args.stage in {"train", "all"}:
        if sha256(root / config["dataset"] / "features.parquet") != config["features_sha256"]:
            raise ValueError("Frozen V3 features changed")
        if sha256(root / config["official_primary_daily"]) != config["official_primary_daily_sha256"]:
            raise ValueError("Official primary daily reference changed")
        pins = {"oof_predictions.csv": config["reference_v3_oof_sha256"],
                "selections.csv": config["reference_v3_selections_sha256"],
                "locked_evaluation_dates.csv": config["reference_v3_dates_sha256"],
                "locked_outer_folds.csv": config["reference_v3_folds_sha256"]}
        for name, expected in pins.items():
            if sha256(reference / name) != expected:
                raise ValueError(f"Frozen V3 pin changed: {name}")
        output.mkdir(parents=True, exist_ok=False)
        sources = list(Path(__file__).parent.glob("*.py"))
        write_json(output / "frozen_config.json", config)
        write_json(output / "run_manifest.json", {
            "python": platform.python_version(), "sklearn": sklearn.__version__,
            "config_sha256": sha256(config_path),
            "source_sha256": {p.name: sha256(p) for p in sources},
            "sealed_test_scored": False})
        frame = pd.read_parquet(root / config["dataset"] / "features.parquet")
        run_validation(frame, config, root, output)
        build_audit(config, root, output)
    if args.stage in {"report", "all"}:
        if not (output / "training_complete.json").exists():
            raise ValueError("V3.4 training incomplete")
        build_report(config, output)


if __name__ == "__main__":
    main()
