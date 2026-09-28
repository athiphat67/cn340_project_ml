"""Export the explicitly authorized v5.3 deployment override from development only."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path

import numpy as np
import yaml
from sklearn.linear_model import Ridge

from src.task3.versions5.pipeline.models import transform_target
from src.task3.versions5.pipeline.models_m4 import Scaler
from src.task3.versions5_3.pipeline.m1 import _load_context, _load_pinned


CONFIG = Path("src/task3/versions5_3/configs/phase4_v53.yaml")
EXCEPTION = Path("src/task3/versions5_3/registries/provisional_deployment_exception_v53.json")
DECISION = Path("src/task3/versions5_3/registries/m4_decision_v53.json")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_bundle() -> dict:
    exception = json.loads(EXCEPTION.read_text(encoding="utf-8"))
    decision = json.loads(DECISION.read_text(encoding="utf-8"))
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    protocol_path = Path(config["base_config"])
    protocol = yaml.safe_load(protocol_path.read_text(encoding="utf-8"))
    registry = _load_pinned(config["feature_registry"])
    information = _load_pinned(config["accepted_information_set"])
    parameters = config["settings"]["candidates"]["A01_RIDGE"]["parameters"]
    symbols = protocol["data"]["symbols"]
    features = config["features"]["f0"]
    if (exception["research_status"] != "DEPLOYMENT_OVERRIDE_NOT_M5_R_OR_FINALIST"
            or exception["fixed_parameters"] != parameters
            or decision["terminal_reason"] != "NO_ELIGIBLE_FINALIST"
            or any(decision["finalists"][symbol] for symbol in symbols)
            or config["target"] != "T1_GAP"
            or registry["status"] != "FROZEN"
            or information["status"] != "FROZEN"
            or any(registry["ordered_features_by_symbol"][symbol] != features
                   for symbol in symbols)
            or any(information["accepted_information_set"][symbol] != "D0_TARGET_STOCK_ONLY"
                   for symbol in symbols)):
        raise ValueError("provisional deployment approval or frozen M4 input changed")
    datasets, dates, _, loaded, scoring, _, targets = _load_context(config, protocol)
    if (len(dates) != 1118 or any("sealed" in Path(path).parts for path in loaded)
            or scoring["origin_target_pair_sha256"] != registry["origin_target_pair_sha256"]
            or any(targets["frozen_targets"][symbol] != "T1_GAP" for symbol in symbols)):
        raise ValueError("development population or sealed isolation changed")
    development_end = date.fromisoformat(protocol["periods"]["development_end"])
    final_test_start = date.fromisoformat(protocol["periods"]["final_test_start"])
    if not dates[-1] <= development_end < final_test_start:
        raise ValueError("development period touches final test")

    states = {}
    for symbol in symbols:
        frame = datasets[symbol]
        if (len(frame) != 1118 or frame["target_trade_date"].max() > development_end):
            raise ValueError(f"{symbol} has unexpected training dates")
        x = frame[features].to_numpy(dtype=np.float64)
        y = transform_target("T1_GAP", frame["target_close"].to_numpy(dtype=np.float64),
                             frame["cutoff_price"].to_numpy(dtype=np.float64))
        if not np.isfinite(x).all() or not np.isfinite(y).all():
            raise ValueError(f"{symbol} has nonfinite training values")
        x_scaler, y_scaler = Scaler(x), Scaler(y.reshape(-1, 1))
        estimator = Ridge(**parameters).fit(
            x_scaler.apply(x), y_scaler.apply(y.reshape(-1, 1)).reshape(-1))
        states[symbol] = {
            "training_rows": len(frame),
            "first_origin_trade_date": str(frame["origin_trade_date"].min()),
            "last_origin_trade_date": str(frame["origin_trade_date"].max()),
            "last_target_trade_date": str(frame["target_trade_date"].max()),
            "x_mean": x_scaler.stats()["mean"],
            "x_scale": x_scaler.stats()["scale"],
            "y_mean": y_scaler.stats()["mean"][0],
            "y_scale": y_scaler.stats()["scale"][0],
            "intercept": float(estimator.intercept_),
            "coefficients": estimator.coef_.tolist(),
        }
    return {
        "bundle_id": "task3-v5.3-next-day-provisional-ridge-20260928",
        "version": "v5.3",
        "kind": "provisional_forced_model",
        "procedure": "A01_RIDGE",
        "target": "next_set_session_official_raw_close",
        "target_representation": "T1_GAP",
        "formula": "predicted_close = cutoff_price + inverse_standardized_ridge_gap",
        "origin_cutoff": "15:59:00",
        "timezone": "Asia/Bangkok",
        "requires_official_set_calendar": True,
        "feature_names": features,
        "parameters": parameters,
        "symbols": states,
        "training_population": "frozen_development_only_1118_pairs_per_symbol",
        "origin_target_pair_sha256": scoring["origin_target_pair_sha256"],
        "research_status": exception["research_status"],
        "ml_finalist_status": "NO_ELIGIBLE_FINALIST",
        "final_test_status": "SEALED_NOT_LOADED",
        "source_sha256": {
            "phase4_config": _sha256(CONFIG),
            "protocol_config": _sha256(protocol_path),
            "feature_registry": config["feature_registry"]["sha256"],
            "accepted_information_set": config["accepted_information_set"]["sha256"],
            "m4_decision": _sha256(DECISION),
            "deployment_exception": _sha256(EXCEPTION),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.write_text(json.dumps(build_bundle(), indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
