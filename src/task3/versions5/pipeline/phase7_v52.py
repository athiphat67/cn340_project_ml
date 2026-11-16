"""Frozen static inference and one-time final evaluation for Task 3 v5.2."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import sklearn
import yaml

from .evaluation import regression_metrics
from .features_m3 import build_m3_feature_families
from .features_v52 import FEATURE_NAMES_V52, derive_population_v52
from .models import inverse_target
from .peer_snapshot import sha256, write_json

F1_FEATURES = [
    "opening30_return", "last30m_return", "close_position_20d",
    "cutoff_position_in_session_range",
]
PROCEDURES = ("FROZEN_M5_RIDGE", "B0_NO_CHANGE")


def eligible_dates_digest(dates: list[date]) -> str:
    return hashlib.sha256("\n".join(day.isoformat() for day in dates).encode()).hexdigest()


def mix_with_b0(cutoff: np.ndarray, base: np.ndarray, weight: float) -> np.ndarray:
    cutoff = np.asarray(cutoff, dtype=np.float64)
    base = np.asarray(base, dtype=np.float64)
    if not 0.0 <= weight <= 1.0:
        raise ValueError("shrinkage weight must be inside [0, 1]")
    return cutoff + weight * (base - cutoff)


def tick_size(price: np.ndarray | float) -> np.ndarray:
    values = np.asarray(price, dtype=np.float64)
    if np.any(~np.isfinite(values)) or np.any(values < 0):
        raise ValueError("tick-size inputs must be finite nonnegative prices")
    return np.select(
        [
            values < 2,
            values < 5,
            values < 10,
            values < 25,
            values < 100,
            values < 200,
            values < 400,
        ],
        [0.01, 0.02, 0.05, 0.10, 0.25, 0.50, 1.00],
        default=2.00,
    ).astype(np.float64)


def is_sealed_path(path: Path) -> bool:
    return any(part.lower() == "sealed" for part in path.parts)


def read_partition(path: Path, *, allow_sealed: bool) -> pa.Table:
    """The only Parquet entry point; sealed reads require the authorized final mode."""
    if is_sealed_path(path) and not allow_sealed:
        raise PermissionError(f"sealed partition is locked: {path}")
    return pq.read_table(path)


def current_environment() -> dict[str, str]:
    return {
        "python": platform.python_version(), "platform": platform.platform(),
        "numpy": np.__version__, "pandas": pd.__version__,
        "scikit_learn": sklearn.__version__, "pyarrow": pa.__version__,
    }


def load_manifest(path: Path, *, mode: str) -> dict[str, Any]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    allowed = {"FROZEN"} if mode == "final" else {"AWAITING_OWNER_FREEZE", "FROZEN"}
    if manifest.get("status") not in allowed:
        raise ValueError(f"manifest status {manifest.get('status')!r} is not valid for {mode}")
    if manifest.get("final_test_status") != "LOCKED_NOT_READ":
        raise ValueError("manifest does not preserve the final-test lock")
    return manifest


def verify_frozen_files(manifest: dict[str, Any]) -> dict[str, str]:
    observed = {}
    for item in manifest["frozen_files"]:
        path = Path(item["path"])
        if is_sealed_path(path):
            raise ValueError("sealed inputs belong in source_hashes, not frozen_files")
        observed[str(path)] = sha256(path)
        if observed[str(path)] != item["sha256"]:
            raise ValueError(f"frozen file hash mismatch: {path}")
    return observed


def validate_authorization(
    path: Path, manifest_path: Path, output_dir: Path
) -> dict[str, Any]:
    authorization = json.loads(path.read_text(encoding="utf-8"))
    required = {
        "status": "AUTHORIZED", "single_use": True,
        "scope": "ONE_M7_FINAL_TEST_OPENING", "final_test_status": "OPEN_ONCE",
        "manifest_path": str(manifest_path), "manifest_sha256": sha256(manifest_path),
        "run_id": output_dir.name,
    }
    mismatches = {key: (authorization.get(key), value) for key, value in required.items()
                  if authorization.get(key) != value}
    if mismatches:
        raise PermissionError(f"authorization does not match the frozen run: {mismatches}")
    if not authorization.get("authorized_by") or not authorization.get("authorized_at"):
        raise PermissionError("authorization lacks owner and timestamp")
    if not output_dir.name.startswith("final-test-"):
        raise PermissionError("authorized final run ID must start with final-test-")
    return authorization


def authorization_was_used(artifact_root: Path, authorization_sha256: str) -> bool:
    evidence = [
        *artifact_root.glob("final-test-*/access_record.json"),
        *artifact_root.glob("final-test-*/run_manifest.json"),
    ]
    for path in evidence:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if record.get("authorization_sha256") == authorization_sha256:
            return True
    return False


def _combine_daily(development: pa.Table, evaluation: pa.Table | None) -> pd.DataFrame:
    frames = [development.to_pandas()]
    if evaluation is not None:
        frames.append(evaluation.to_pandas())
    daily = pd.concat(frames, ignore_index=True)
    return daily.sort_values(["symbol", "trade_date"]).drop_duplicates(
        ["symbol", "trade_date"], keep="last"
    ).reset_index(drop=True)


def build_inputs(
    config: dict[str, Any], *, mode: str
) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame], dict[str, Any], list[str]]:
    """Build feature-only inputs and isolated labels from one declared partition."""
    allow_sealed = mode == "final"
    snapshot = config["snapshot"]
    development = snapshot["development"]
    evaluation = snapshot["sealed"] if allow_sealed else development
    loaded = []

    development_daily_path = Path(development["official_daily"]["path"])
    development_daily = read_partition(development_daily_path, allow_sealed=False)
    loaded.append(str(development_daily_path))
    evaluation_daily = None
    if allow_sealed:
        evaluation_daily_path = Path(evaluation["official_daily"]["path"])
        evaluation_daily = read_partition(evaluation_daily_path, allow_sealed=True)
        loaded.append(str(evaluation_daily_path))
    daily = _combine_daily(development_daily, evaluation_daily)

    intraday: dict[str, pa.Table] = {}
    for symbol in config["candidate"]["symbols"]:
        path = Path(evaluation[f"intraday_{symbol}"]["path"])
        intraday[symbol] = read_partition(path, allow_sealed=allow_sealed)
        loaded.append(str(path))

    base = yaml.safe_load(Path(config["base_config"]).read_text(encoding="utf-8"))
    cutoff = time.fromisoformat(config["prediction"]["cutoff_inclusive"])
    window = (
        date.fromisoformat(config["periods"]["final_test_start" if allow_sealed else "dry_run_start"]),
        date.fromisoformat(config["periods"]["final_test_end" if allow_sealed else "dry_run_end"]),
    )
    facts, dates, datasets, dropped = derive_population_v52(
        base, intraday, daily, cutoff=cutoff, window=window
    )
    if not dates:
        raise ValueError("evaluation population is empty")

    features = list(config["candidate"]["features"])
    if features != [*FEATURE_NAMES_V52, *F1_FEATURES]:
        raise ValueError("candidate feature order differs from the registered F0+F1 order")
    inputs, labels = {}, {}
    for symbol, table in intraday.items():
        f1 = build_m3_feature_families(
            table.to_pandas(), daily, symbol=symbol, cutoff=cutoff, dates=dates
        )["F1_MOMENTUM_REVERSAL"]
        base_frame = datasets[symbol].reset_index(drop=True)
        frame = pd.concat([base_frame, f1.reset_index(drop=True)], axis=1)
        if len(frame) != len(dates) or list(frame.trade_date) != dates:
            raise AssertionError("feature rows do not match the frozen common population")
        if frame[features].isna().any().any():
            raise ValueError("final feature matrix contains missing values")
        labels[symbol] = frame[["trade_date", "official_close"]].rename(
            columns={"official_close": "actual_close"}
        ).copy()
        labels[symbol]["actual_close"] = labels[symbol]["actual_close"].astype(np.float64)
        inputs[symbol] = frame[["trade_date", "cutoff_price", *features]].copy()

    population = {
        "mode": mode, "window": [window[0].isoformat(), window[1].isoformat()],
        "eligible_dates": [day.isoformat() for day in dates],
        "eligible_dates_sha256": eligible_dates_digest(dates),
        "eligible_rows_per_symbol": len(dates),
        "dropped_incomplete_features": [day.isoformat() for day in dropped],
        "pit_class_counts": {
            symbol: {str(key): int(value) for key, value in group.pit_class.value_counts().items()}
            for symbol, group in facts.groupby("symbol")
        },
    }
    return inputs, labels, population, loaded


def static_predict(model: dict[str, Any], x: np.ndarray, cutoff: np.ndarray, target: str) -> np.ndarray:
    scaled_x = model["x_scaler"].apply(x) if model["x_scaler"] is not None else x
    scaled_target = model["estimator"].predict(scaled_x)
    target_prediction = model["y_scaler"].undo(np.asarray(scaled_target).reshape(-1, 1)).ravel()
    base = inverse_target(target, target_prediction, cutoff)
    return mix_with_b0(cutoff, base, float(model["lambda"]))


def make_predictions(
    inputs: dict[str, pd.DataFrame], models: dict[str, Any], config: dict[str, Any]
) -> pd.DataFrame:
    rows = []
    features = config["candidate"]["features"]
    for symbol, frame in inputs.items():
        expected = config["candidate"]["symbols"][symbol]
        model = models[symbol]
        if model["procedure"] != "M5_RIDGE":
            raise ValueError(f"unexpected calibrated family for {symbol}")
        if (float(model["setting"]["alpha"]), float(model["lambda"])) != (
            float(expected["alpha"]), float(expected["lambda"])
        ):
            raise ValueError(f"calibrated settings differ for {symbol}")
        cutoff = frame.cutoff_price.to_numpy(float)
        candidate = static_predict(
            model, frame[features].to_numpy(float), cutoff, config["candidate"]["target"]
        )
        if not np.isfinite(candidate).all():
            raise FloatingPointError(f"nonfinite candidate prediction for {symbol}")
        for procedure, values in ((PROCEDURES[0], candidate), (PROCEDURES[1], cutoff)):
            for index, value in enumerate(values):
                rows.append({
                    "symbol": symbol, "trade_date": frame.trade_date.iloc[index],
                    "procedure": procedure, "cutoff_price": float(cutoff[index]),
                    "predicted_close": float(value),
                })
    return pd.DataFrame(rows).sort_values(["symbol", "procedure", "trade_date"]).reset_index(drop=True)


def _metric_with_ticks(frame: pd.DataFrame) -> dict[str, Any]:
    result = regression_metrics(frame.actual_close, frame.predicted_close, frame.cutoff_price)
    result["mean_absolute_error_in_cutoff_ticks"] = float(np.mean(
        np.abs(frame.predicted_close.to_numpy(float) - frame.actual_close.to_numpy(float))
        / tick_size(frame.cutoff_price.to_numpy(float))
    ))
    return result


def evaluate(
    predictions: pd.DataFrame, labels: dict[str, pd.DataFrame], config: dict[str, Any]
) -> tuple[pd.DataFrame, dict[str, Any], list[dict[str, Any]]]:
    joined = []
    for symbol, label in labels.items():
        part = predictions.loc[predictions.symbol == symbol].merge(
            label, on="trade_date", how="left", validate="many_to_one"
        )
        if part.actual_close.isna().any():
            raise ValueError(f"missing evaluation label for {symbol}")
        part["actual_close"] = part["actual_close"].astype(np.float64)
        joined.append(part)
    evaluated = pd.concat(joined, ignore_index=True).sort_values(
        ["symbol", "procedure", "trade_date"]
    ).reset_index(drop=True)
    metrics: dict[str, Any] = {}
    for (symbol, procedure), group in evaluated.groupby(["symbol", "procedure"], sort=True):
        metrics.setdefault(symbol, {})[procedure] = _metric_with_ticks(group)
    for symbol in metrics:
        candidate = metrics[symbol][PROCEDURES[0]]
        baseline = metrics[symbol][PROCEDURES[1]]
        candidate["rmse_improvement_vs_b0"] = 1.0 - candidate["rmse"] / baseline["rmse"]

    slices = []
    for symbol in config["candidate"]["symbols"]:
        pair = evaluated.loc[evaluated.symbol == symbol].pivot(
            index=["trade_date", "cutoff_price", "actual_close"], columns="procedure",
            values="predicted_close"
        ).reset_index()
        thresholds = config["slices"]["volatility_thresholds"][symbol]
        # Regime features are joined from the feature-only inputs by the caller through
        # the temporary column placed on predictions before evaluation.
        feature_values = predictions.loc[
            (predictions.symbol == symbol) & (predictions.procedure == PROCEDURES[0]),
            ["trade_date", "volatility_20d"],
        ]
        pair = pair.merge(feature_values, on="trade_date", validate="one_to_one")
        volatility = pair.volatility_20d.to_numpy(float)
        pair["volatility"] = np.where(
            volatility <= thresholds["q25"], "LOW",
            np.where(volatility >= thresholds["q75"], "HIGH", "MIDDLE"),
        )
        pair["cutoff_band"] = np.where(
            pair.cutoff_price < config["slices"]["cutoff_price_boundary"], "LT_200", "GE_200"
        )
        pair["calendar_year"] = pd.to_datetime(pair.trade_date).dt.year.astype(str)
        gap = pair.actual_close - pair.cutoff_price
        pair["zero_move"] = np.where(gap == 0, "ZERO", "MOVING")
        pair["move_direction"] = np.where(gap < 0, "NEGATIVE", np.where(gap > 0, "POSITIVE", "ZERO"))
        for column in ("calendar_year", "cutoff_band", "volatility", "zero_move", "move_direction"):
            for value, cell in pair.groupby(column, sort=True):
                for procedure in PROCEDURES:
                    metric_frame = pd.DataFrame({
                        "actual_close": cell.actual_close,
                        "predicted_close": cell[procedure],
                        "cutoff_price": cell.cutoff_price,
                    })
                    slices.append({"symbol": symbol, "slice": column, "value": str(value),
                                   "procedure": procedure, "rows": len(cell),
                                   "metrics": _metric_with_ticks(metric_frame), "role": "REPORT_ONLY"})
    return evaluated, metrics, slices


def _attach_regime_feature(predictions: pd.DataFrame, inputs: dict[str, pd.DataFrame]) -> pd.DataFrame:
    values = pd.concat([
        frame[["trade_date", "volatility_20d"]].assign(symbol=symbol)
        for symbol, frame in inputs.items()
    ], ignore_index=True)
    return predictions.merge(values, on=["symbol", "trade_date"], validate="many_to_one")


def _git_state() -> dict[str, Any]:
    head = subprocess.run(["git", "rev-parse", "HEAD"], check=True, text=True,
                          capture_output=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain"], check=True, text=True,
                           capture_output=True).stdout
    return {"head": head, "clean": dirty == ""}


def run(
    manifest_path: Path, output_dir: Path, *, mode: str,
    authorization_path: Path | None = None,
) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(output_dir)
    manifest = load_manifest(manifest_path, mode=mode)
    observed_hashes = verify_frozen_files(manifest)
    config_path = Path(manifest["config"]["path"])
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if sha256(config_path) != manifest["config"]["sha256"]:
        raise ValueError("final config hash differs from manifest")
    if current_environment() != manifest["environment"]:
        raise RuntimeError("execution environment differs from the frozen manifest")
    model_path = Path(config["model_bundle"])
    if sha256(model_path) != config["model_bundle_sha256"]:
        raise ValueError("model bundle hash mismatch")
    calibration_path = Path(config["calibration"])
    if sha256(calibration_path) != config["calibration_sha256"]:
        raise ValueError("calibration record hash mismatch")
    declared_sources = {
        name: {"path": item["path"], "sha256": item["sha256"]}
        for name, item in config["snapshot"]["sealed"].items()
    }
    if manifest["source_hashes"] != declared_sources:
        raise ValueError("sealed source metadata differs between config and manifest")

    authorization, authorization_hash = None, None
    authorization_previously_used = False
    if mode == "final":
        if output_dir.name != config["output"]["final_run_id"]:
            raise PermissionError("output directory does not match the frozen one-time run ID")
        if authorization_path is None:
            raise PermissionError("final mode requires explicit authorization")
        authorization = validate_authorization(authorization_path, manifest_path, output_dir)
        authorization_hash = sha256(authorization_path)
        artifact_root = Path(config["output"]["artifact_root"])
        authorization_previously_used = authorization_was_used(
            artifact_root, authorization_hash
        )
        if authorization_previously_used:
            raise PermissionError("this single-use authorization was already consumed")
        git_state = _git_state()
        if not git_state["clean"]:
            raise RuntimeError("final execution requires a clean worktree")
    else:
        if authorization_path is not None:
            raise PermissionError("development dry run must not accept an authorization")
        git_state = _git_state()

    started_at = datetime.now(timezone.utc).isoformat()
    output_dir.mkdir(parents=True)
    write_json(
        output_dir / "access_record.json",
        {
            "mode": mode,
            "started_at": started_at,
            "manifest_sha256": sha256(manifest_path),
            "authorization_sha256": authorization_hash,
            "sealed_access_authorized": mode == "final",
        },
    )
    if mode == "final":
        for item in config["snapshot"]["sealed"].values():
            if sha256(Path(item["path"])) != item["sha256"]:
                raise ValueError(f"sealed source hash mismatch: {item['path']}")
    else:
        for item in config["snapshot"]["development"].values():
            if is_sealed_path(Path(item["path"])):
                raise AssertionError("dry-run source unexpectedly points to sealed data")
            if sha256(Path(item["path"])) != item["sha256"]:
                raise ValueError(f"development source hash mismatch: {item['path']}")

    inputs, labels, population, loaded_paths = build_inputs(config, mode=mode)
    if mode == "development" and any(is_sealed_path(Path(path)) for path in loaded_paths):
        raise AssertionError("development dry run touched a sealed path")
    models = joblib.load(model_path)
    predictions = _attach_regime_feature(make_predictions(inputs, models, config), inputs)
    prediction_path = output_dir / "predictions.parquet"
    pq.write_table(pa.Table.from_pandas(predictions, preserve_index=False), prediction_path)
    prediction_seal = {
        "sha256": sha256(prediction_path), "sealed_at": datetime.now(timezone.utc).isoformat(),
        "labels_joined_before_write": False, "rows": len(predictions),
    }
    write_json(output_dir / "prediction_seal.json", prediction_seal)

    evaluated, metrics, slices = evaluate(predictions, labels, config)
    pq.write_table(pa.Table.from_pandas(evaluated, preserve_index=False), output_dir / "evaluated_predictions.parquet")
    write_json(output_dir / "metrics.json", metrics)
    write_json(output_dir / "slice_metrics.json", slices)
    write_json(output_dir / "population.json", population)
    technical_failures: list[dict[str, Any]] = []
    write_json(output_dir / "technical_failures.json", technical_failures)

    counts = predictions.groupby(["symbol", "procedure"]).size().to_dict()
    dates_by_cell = {
        (symbol, procedure): tuple(group.trade_date.astype(str))
        for (symbol, procedure), group in predictions.groupby(["symbol", "procedure"], sort=True)
    }
    expected_cells = len(config["candidate"]["symbols"]) * len(PROCEDURES)
    gates = {
        "FROZEN_FILES_MATCH": bool(observed_hashes),
        "ENVIRONMENT_MATCH": current_environment() == manifest["environment"],
        "AUTHORIZATION_VALID_FOR_FINAL": authorization is not None if mode == "final" else True,
        "SINGLE_USE_AUTHORIZATION": not authorization_previously_used,
        "MODE_PATH_ISOLATION": (
            all(is_sealed_path(Path(path)) for path in loaded_paths if "development" not in Path(path).parts)
            if mode == "final" else not any(is_sealed_path(Path(path)) for path in loaded_paths)
        ),
        "CUTOFF_IS_1559": config["prediction"]["cutoff_inclusive"] == "15:59:00",
        "STATIC_NO_REFIT_POLICY": config["candidate"]["refit_policy"]
        == "static_full_development_model_no_final_label_updates",
        "EXACT_FEATURE_ORDER": list(config["candidate"]["features"])
        == [*FEATURE_NAMES_V52, *F1_FEATURES],
        "PREDICTIONS_WRITTEN_BEFORE_LABEL_JOIN": not prediction_seal["labels_joined_before_write"],
        "EXPECTED_CELL_COUNT": len(counts) == expected_cells,
        "COMMON_POPULATION": len(set(dates_by_cell.values())) == 1,
        "FINITE_PREDICTIONS": bool(np.isfinite(predictions.predicted_close).all()),
        "NO_TECHNICAL_FAILURES": not technical_failures,
        "NO_FALLBACK_ROUNDING_CLIPPING_OR_IMPUTATION": (
            config["candidate"]["technical_fallback"] == "none"
            and config["candidate"]["rounding"] == "none"
            and config["candidate"]["clipping"] == "none"
            and config["candidate"]["missing_policy"]
            == "fail_closed_no_imputation_no_population_change"
        ),
        "FINAL_MANIFEST_FROZEN": manifest["status"] == "FROZEN" if mode == "final" else True,
        "EXACT_FINAL_RUN_ID": output_dir.name == config["output"]["final_run_id"]
        if mode == "final" else True,
        "FINAL_WORKTREE_CLEAN": git_state["clean"] if mode == "final" else True,
    }
    failed = sorted(name for name, passed in gates.items() if not passed)
    verification = {"status": "PASS" if not failed else "FAIL", "gates": gates,
                    "failed": failed, "loaded_paths": loaded_paths,
                    "prediction_sha256": prediction_seal["sha256"]}
    write_json(output_dir / "verification.json", verification)
    artifacts = ["access_record.json", "predictions.parquet", "prediction_seal.json", "evaluated_predictions.parquet",
                 "metrics.json", "slice_metrics.json", "population.json",
                 "technical_failures.json", "verification.json"]
    run_manifest = {
        "status": verification["status"], "mode": mode, "run_id": output_dir.name,
        "started_at": started_at, "completed_at": datetime.now(timezone.utc).isoformat(),
        "frozen_manifest": str(manifest_path), "frozen_manifest_sha256": sha256(manifest_path),
        "authorization_sha256": authorization_hash, "implementation_commit": manifest["implementation_commit"],
        "git_state": git_state, "environment": current_environment(), "population": population,
        "prediction_sha256": prediction_seal["sha256"],
        "artifact_sha256": {name: sha256(output_dir / name) for name in artifacts},
        "failed_gates": failed,
        "final_test_status": "OPENED_ONCE" if mode == "final" else "LOCKED_NOT_READ",
    }
    write_json(output_dir / "run_manifest.json", run_manifest)
    if failed:
        raise RuntimeError(f"phase7 {mode} verification failed: {failed}")
    return run_manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--authorization", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--mode", choices=("development", "final"), default="final")
    args = parser.parse_args()
    try:
        result = run(
            args.manifest,
            args.output_dir,
            mode=args.mode,
            authorization_path=args.authorization,
        )
    except Exception as error:
        access_record = args.output_dir / "access_record.json"
        if access_record.exists():
            failure = {
                "status": "FAIL",
                "mode": args.mode,
                "error_type": type(error).__name__,
                "error": str(error),
                "recorded_at": datetime.now(timezone.utc).isoformat(),
                "final_test_status": (
                    "OPENED_OR_ATTEMPTED" if args.mode == "final" else "LOCKED_NOT_READ"
                ),
                "automatic_retry_permitted": False,
            }
            write_json(args.output_dir / "technical_failures.json", [failure])
            write_json(args.output_dir / "failure_manifest.json", failure)
        raise
    print(json.dumps({"status": result["status"], "mode": result["mode"],
                      "run_id": result["run_id"],
                      "final_test_status": result["final_test_status"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
