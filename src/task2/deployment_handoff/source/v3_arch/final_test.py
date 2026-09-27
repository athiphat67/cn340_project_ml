"""One-shot, validation-led final evaluation for the Task 2 v3 holdout.

The evaluator loads the six frozen development bundles, scores them as one
atomic batch, and writes its receipt last. It never selects or refits a model.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import dataset as dataset_mod
from .build_splits_30m import file_signature, row_signature
from .comparison import _output_root, adapter_for
from .config import config_hash, get_section, load_config
from .evaluate import evaluate, moving_block_bootstrap_interval

MODELS = ("mlp", "logreg", "histgb")
SIMPLICITY = {"logreg": 0, "histgb": 1, "mlp": 2}
PROTOCOL_PATH = Path(__file__).with_name("final_test_protocol.json")


def _consumed_marker_path(receipt_path: Path) -> Path:
    return receipt_path.with_name(f"{receipt_path.stem}.consumed.json")


def _claim_final_test(receipt_path: Path) -> Path:
    """Atomically claim the holdout before any labels or predictions are loaded."""
    if receipt_path.exists():
        raise RuntimeError(
            f"final test already consumed; verify the existing receipt instead: {receipt_path}"
        )
    marker_path = _consumed_marker_path(receipt_path)
    marker_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        {
            "status": "claimed",
            "claimed_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "receipt_path": str(receipt_path),
        },
        indent=2,
    )
    try:
        descriptor = os.open(
            marker_path,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        )
    except FileExistsError as exc:
        raise RuntimeError(
            f"final test already claimed; do not rescore: {marker_path}"
        ) from exc
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    return marker_path


def choose_development_winners(records: list[dict]) -> dict[str, str]:
    """Choose winners solely from expanding development-fold evidence."""
    rows = []
    for record in records:
        scores = [float(fold["balanced_accuracy"]) for fold in record["folds"]]
        rows.append(
            (
                str(record["symbol"]),
                -float(np.mean(scores)),
                float(np.std(scores)),
                SIMPLICITY[str(record["model"])],
                str(record["model"]),
            )
        )
    winners: dict[str, str] = {}
    for symbol, _, _, _, model in sorted(rows):
        winners.setdefault(symbol, model)
    return winners


def baseline_predictions(
    development_y: np.ndarray, test_y: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Return development-majority and previous-known-direction predictions."""
    development_y = np.asarray(development_y, dtype=int)
    test_y = np.asarray(test_y, dtype=int)
    if not len(development_y) or not len(test_y):
        raise ValueError("baseline construction requires development and test labels")
    counts = np.bincount(development_y, minlength=2)
    majority_class = int(np.argmax(counts))
    majority = np.full(len(test_y), majority_class, dtype=int)
    previous = np.concatenate([[development_y[-1]], test_y[:-1]]).astype(int)
    return majority, previous


def monthly_metrics(dates, y_true, proba, threshold: float) -> list[dict]:
    """Return chronological per-calendar-month metrics for diagnostic reporting."""
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(dates),
            "target": np.asarray(y_true, dtype=int),
            "proba": np.asarray(proba, dtype="float64"),
        }
    )
    frame["month"] = frame["date"].dt.to_period("M").astype(str)
    rows = []
    for month, group in frame.groupby("month", sort=True):
        rows.append(
            {
                "month": month,
                **evaluate(group["target"], group["proba"], threshold),
            }
        )
    return rows


def _git_commit() -> str:
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False
    )
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def _git_dirty() -> bool:
    result = subprocess.run(
        ["git", "status", "--short"], capture_output=True, text=True, check=False
    )
    return result.returncode != 0 or bool(result.stdout.strip())


def _source_code_hashes() -> dict[str, str]:
    task2_root = Path(__file__).resolve().parent.parent
    paths = sorted(
        path
        for package in ("v3_arch", "logreg_arch", "histgb_arch")
        for path in (task2_root / package).rglob("*.py")
        if "tests" not in path.parts and "__pycache__" not in path.parts
    )
    return {
        str(path.relative_to(task2_root)).replace("\\", "/"): file_signature(path)
        for path in paths
    }


def _load_protocol() -> dict:
    protocol = json.loads(PROTOCOL_PATH.read_text(encoding="utf-8"))
    boundaries = protocol.get("historical_test_boundaries")
    if not isinstance(boundaries, dict) or not boundaries:
        raise ValueError("final-test protocol has no historical test boundaries")
    return protocol


def _load_manifest(cfg: dict) -> tuple[dict, Path]:
    path = Path(cfg["data"]["manifest_path"])
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if "test" not in manifest.get("combined", {}):
        raise ValueError("split manifest does not contain a frozen combined test split")
    test_path = Path(cfg["data"]["split_dir"]) / cfg["data"]["reserved_test_file"]
    frame = pd.read_parquet(test_path)
    expected = manifest["combined"]["test"]["sha256"]
    actual = row_signature(frame)
    if actual != expected:
        raise ValueError(f"test split hash mismatch: expected {expected}, got {actual}")
    protocol = _load_protocol()
    for symbol, values in protocol["historical_test_boundaries"].items():
        expected_boundary = (values["start"], values["end"])
        row = next(
            (
                item
                for item in manifest.get("per_symbol", [])
                if item.get("symbol") == symbol and item.get("split") == "test"
            ),
            None,
        )
        actual_boundary = (
            (row.get("boundary_start"), row.get("boundary_end")) if row else None
        )
        if actual_boundary != expected_boundary:
            raise ValueError(
                f"{symbol} test boundary mismatch: expected {expected_boundary}, "
                f"got {actual_boundary}"
            )
    return manifest, test_path


def _load_frozen_inputs(cfg: dict) -> tuple[list[dict], dict[tuple[str, str], dict], dict[str, str]]:
    expected_config_hash = config_hash(cfg)
    records: list[dict] = []
    bundles: dict[tuple[str, str], dict] = {}
    hashes: dict[str, str] = {}
    for model in MODELS:
        root = _output_root(cfg, model)
        for symbol in cfg["data"]["symbols"]:
            record_path = root / "reports" / f"comparison_{symbol}_{model}.json"
            record = json.loads(record_path.read_text(encoding="utf-8"))
            bundle_path = Path(record["bundle_path"])
            adapter = adapter_for(model, cfg, device="cpu")
            bundle = adapter.load(bundle_path)
            metadata = bundle.get("metadata", {})
            if record.get("config_hash") != expected_config_hash:
                raise ValueError(f"{symbol}/{model} record was not built from the current config")
            if metadata.get("config_hash") != expected_config_hash:
                raise ValueError(f"{symbol}/{model} bundle was not built from the current config")
            if metadata.get("test_evaluated") is not False:
                raise ValueError(f"{symbol}/{model} bundle is not an untouched development bundle")
            if metadata.get("symbol") != symbol or metadata.get("model") != model:
                raise ValueError(f"{symbol}/{model} bundle identity mismatch")
            records.append(record)
            bundles[(symbol, model)] = bundle
            hashes[f"record:{symbol}:{model}"] = file_signature(record_path)
            hashes[f"bundle:{symbol}:{model}"] = file_signature(bundle_path)
    return records, bundles, hashes


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", newline="", delete=False, dir=path.parent
    ) as handle:
        handle.write(text)
        temporary = Path(handle.name)
    os.replace(temporary, path)


def _atomic_write_csv(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", newline="", delete=False, dir=path.parent
    ) as handle:
        frame.to_csv(handle, index=False)
        temporary = Path(handle.name)
    os.replace(temporary, path)


def _metric_interval(y_true, prediction, settings: dict) -> dict:
    return moving_block_bootstrap_interval(
        y_true,
        prediction,
        block_length=int(settings["block_length"]),
        iterations=int(settings["bootstrap_iterations"]),
        seed=int(settings["bootstrap_seed"]),
        confidence_level=float(settings["confidence_level"]),
    )


def _render_report(result: dict) -> str:
    lines = [
        "# Task 2 v3 Final Historical Test Report",
        "",
        f"Generated: {result['created_at']}",
        "",
        "This is a one-shot final evaluation. Development winners remain selected even when another "
        "model has a higher observed test score. The source is the local MT5-derived extension, not "
        "an approved official SET final feed.",
        "",
        "## Frozen protocol",
        "",
        f"- Git commit before evaluation: `{result['git_commit']}`",
        f"- Configuration SHA-256: `{result['config_hash']}`",
        "- Primary metric: balanced accuracy",
        "- Confidence interval: moving-block bootstrap, block length 5 trading days, 10,000 iterations",
        "- Baselines: development-majority class and previous known daily direction",
        "- Incomplete sessions: rejected before modeling; split date boundaries were not shifted",
        "- Missing close comparison behavior: unchanged (`NaN > previous_close` evaluates Down before filtering)",
        "",
        "## Test periods",
        "",
        "| Symbol | Fixed boundary | Scored days | Rejected incomplete test days |",
        "|---|---|---:|---:|",
    ]
    for symbol in sorted(result["periods"]):
        row = result["periods"][symbol]
        lines.append(
            f"| {symbol} | {row['boundary_start']} to {row['boundary_end']} | "
            f"{row['scored_days']} | {row['rejected_incomplete_days']} |"
        )

    lines.extend(
        [
            "",
            "## Model results",
            "",
            "| Symbol | Development winner | Highest observed test score | Model | Threshold | Balanced accuracy | 95% CI | Accuracy | Macro-F1 | F1-Up | TN/FP/FN/TP |",
            "|---|:---:|:---:|---|---:|---:|---|---:|---:|---:|---|",
        ]
    )
    for row in sorted(result["models"], key=lambda x: (x["symbol"], -x["metrics"]["balanced_accuracy"])):
        matrix = row["metrics"]["confusion_matrix"]
        ci = row["balanced_accuracy_interval"]
        lines.append(
            f"| {row['symbol']} | {'yes' if row['development_winner'] else ''} | "
            f"{'yes' if row['highest_observed_test_score'] else ''} | {row['model']} | "
            f"{row['threshold']:.2f} | {row['metrics']['balanced_accuracy']:.4f} | "
            f"[{ci['lower']:.4f}, {ci['upper']:.4f}] | {row['metrics']['accuracy']:.4f} | "
            f"{row['metrics']['f1_macro']:.4f} | {row['metrics']['f1_up']:.4f} | "
            f"{matrix[0][0]}/{matrix[0][1]}/{matrix[1][0]}/{matrix[1][1]} |"
        )

    lines.extend(
        [
            "",
            "## Baselines and acceptance",
            "",
            "| Symbol | Development winner | Winner balanced accuracy | Majority baseline | Previous-direction baseline | CI lower > 0.50 | Beats both baselines | Accepted |",
            "|---|---|---:|---:|---:|:---:|:---:|:---:|",
        ]
    )
    for row in sorted(result["acceptance"], key=lambda x: x["symbol"]):
        lines.append(
            f"| {row['symbol']} | {row['model']} | {row['balanced_accuracy']:.4f} | "
            f"{row['majority_balanced_accuracy']:.4f} | {row['previous_direction_balanced_accuracy']:.4f} | "
            f"{'yes' if row['ci_lower_above_chance'] else 'no'} | "
            f"{'yes' if row['beats_both_baselines'] else 'no'} | {'yes' if row['accepted'] else 'no'} |"
        )

    lines.extend(
        [
            "",
            "## Equal-weight cross-symbol summary",
            "",
            "| Model | Mean balanced accuracy | Mean accuracy | Mean macro-F1 |",
            "|---|---:|---:|---:|",
        ]
    )
    for row in result["aggregate"]:
        lines.append(
            f"| {row['model']} | {row['balanced_accuracy']:.4f} | "
            f"{row['accuracy']:.4f} | {row['f1_macro']:.4f} |"
        )

    lines.extend(
        [
            "",
            "## Interpretation constraint",
            "",
            "The test ranking is descriptive. It must not be used to replace either validation-selected "
            "winner. Any model or pipeline change retires this holdout from final-test status.",
            "",
        ]
    )
    return "\n".join(lines)


def evaluate_once(config_path: str | Path) -> dict:
    """Evaluate all six frozen candidates and publish the receipt last."""
    cfg = load_config(config_path)
    settings = get_section(cfg, "final_test")
    receipt_path = Path(settings["receipt_path"])
    marker_path = _claim_final_test(receipt_path)

    manifest, test_path = _load_manifest(cfg)
    records, bundles, frozen_hashes = _load_frozen_inputs(cfg)
    winners = choose_development_winners(records)
    split_files = {**cfg["data"]["split_files"], "test": cfg["data"]["reserved_test_file"]}
    combined = dataset_mod.load_combined(cfg["data"]["split_dir"], split_files)
    sample_weight_lambda = float(
        cfg["preprocessing"].get("sample_weight_lambda", 0.01)
    )

    model_rows: list[dict[str, Any]] = []
    prediction_rows: list[dict[str, Any]] = []
    baseline_rows: dict[str, dict[str, Any]] = {}
    periods: dict[str, dict[str, Any]] = {}
    for symbol in cfg["data"]["symbols"]:
        assembled = dataset_mod.assemble_symbol_dataset(
            combined,
            symbol,
            cfg["data"]["split_dir"],
            split_files,
            sample_weight_lambda,
        )
        development_indices = np.concatenate(
            [np.asarray(assembled.splits[name], dtype=int) for name in ("train", "valid")]
        )
        test_indices = np.asarray(assembled.splits["test"], dtype=int)
        y_development = assembled.target.iloc[development_indices].to_numpy(dtype=int)
        y_test = assembled.target.iloc[test_indices].to_numpy(dtype=int)
        dates = pd.to_datetime(assembled.daily.iloc[test_indices]["trade_date"]).reset_index(drop=True)
        majority_pred, previous_pred = baseline_predictions(y_development, y_test)
        majority_metrics = evaluate(y_test, majority_pred.astype(float), threshold=0.5)
        previous_metrics = evaluate(y_test, previous_pred.astype(float), threshold=0.5)
        baseline_rows[symbol] = {
            "majority": {
                "metrics": majority_metrics,
                "balanced_accuracy_interval": _metric_interval(y_test, majority_pred, settings),
            },
            "previous_direction": {
                "metrics": previous_metrics,
                "balanced_accuracy_interval": _metric_interval(y_test, previous_pred, settings),
            },
        }

        manifest_row = next(
            row for row in manifest["per_symbol"]
            if row["symbol"] == symbol and row["split"] == "test"
        )
        rejected = [
            row for row in manifest["quality"]["rejected_incomplete_sessions"]
            if row["symbol"] == symbol and row["split"] == "test"
        ]
        periods[symbol] = {
            "boundary_start": manifest_row["boundary_start"],
            "boundary_end": manifest_row["boundary_end"],
            "scored_start": str(dates.iloc[0].date()),
            "scored_end": str(dates.iloc[-1].date()),
            "scored_days": int(len(dates)),
            "rejected_incomplete_days": int(len(rejected)),
            "rejected_dates": [row["trade_date"] for row in rejected],
        }

        for model in MODELS:
            bundle = bundles[(symbol, model)]
            metadata = bundle["metadata"]
            features = list(metadata["features"])
            X_test = assembled.X.iloc[test_indices][features].to_numpy(dtype="float64", copy=True)
            adapter = adapter_for(model, cfg, device="cpu")
            probabilities = np.mean(
                [adapter.predict_proba(state, X_test) for state in bundle["states"]], axis=0
            )
            threshold = float(metadata["threshold"])
            prediction = (probabilities >= threshold).astype(int)
            metrics = evaluate(y_test, probabilities, threshold)
            row = {
                "symbol": symbol,
                "model": model,
                "development_winner": winners[symbol] == model,
                "threshold": threshold,
                "metrics": metrics,
                "balanced_accuracy_interval": _metric_interval(y_test, prediction, settings),
                "monthly": monthly_metrics(dates, y_test, probabilities, threshold),
            }
            model_rows.append(row)
            for date_value, truth, probability, predicted in zip(
                dates, y_test, probabilities, prediction, strict=True
            ):
                prediction_rows.append(
                    {
                        "trade_date": str(date_value.date()),
                        "symbol": symbol,
                        "model": model,
                        "actual": int(truth),
                        "probability_up": float(probability),
                        "prediction": int(predicted),
                        "threshold": threshold,
                        "development_winner": winners[symbol] == model,
                    }
                )

    for symbol in cfg["data"]["symbols"]:
        symbol_rows = [row for row in model_rows if row["symbol"] == symbol]
        observed = max(row["metrics"]["balanced_accuracy"] for row in symbol_rows)
        marked = False
        for row in sorted(symbol_rows, key=lambda x: SIMPLICITY[x["model"]]):
            is_highest = not marked and row["metrics"]["balanced_accuracy"] == observed
            row["highest_observed_test_score"] = is_highest
            marked = marked or is_highest

    acceptance = []
    for symbol, winner in winners.items():
        row = next(
            item for item in model_rows if item["symbol"] == symbol and item["model"] == winner
        )
        majority_ba = baseline_rows[symbol]["majority"]["metrics"]["balanced_accuracy"]
        previous_ba = baseline_rows[symbol]["previous_direction"]["metrics"]["balanced_accuracy"]
        lower = row["balanced_accuracy_interval"]["lower"]
        beats = row["metrics"]["balanced_accuracy"] > max(majority_ba, previous_ba)
        chance = lower > 0.5
        acceptance.append(
            {
                "symbol": symbol,
                "model": winner,
                "balanced_accuracy": row["metrics"]["balanced_accuracy"],
                "majority_balanced_accuracy": majority_ba,
                "previous_direction_balanced_accuracy": previous_ba,
                "ci_lower_above_chance": chance,
                "beats_both_baselines": beats,
                "accepted": bool(chance and beats),
            }
        )

    aggregate = []
    for model in MODELS:
        rows = [row for row in model_rows if row["model"] == model]
        aggregate.append(
            {
                "model": model,
                "balanced_accuracy": float(np.mean([r["metrics"]["balanced_accuracy"] for r in rows])),
                "accuracy": float(np.mean([r["metrics"]["accuracy"] for r in rows])),
                "f1_macro": float(np.mean([r["metrics"]["f1_macro"] for r in rows])),
            }
        )

    result = {
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "git_commit": _git_commit(),
        "git_dirty": _git_dirty(),
        "config_hash": config_hash(cfg),
        "test_evaluated": True,
        "consumed_marker_path": str(marker_path),
        "protocol_sha256": file_signature(PROTOCOL_PATH),
        "manifest_sha256": file_signature(cfg["data"]["manifest_path"]),
        "source_data_sha256": manifest["source_sha256"],
        "source_code_sha256": _source_code_hashes(),
        "test_split_sha256": manifest["combined"]["test"]["sha256"],
        "test_file_sha256": file_signature(test_path),
        "frozen_input_hashes": frozen_hashes,
        "development_winners": winners,
        "periods": periods,
        "baselines": baseline_rows,
        "models": model_rows,
        "acceptance": acceptance,
        "aggregate": aggregate,
    }
    report_path = Path(settings["report_path"])
    predictions_path = Path(settings["predictions_path"])
    report_text = _render_report(result)
    predictions = pd.DataFrame(prediction_rows).sort_values(
        ["symbol", "model", "trade_date"], kind="stable"
    )
    _atomic_write_text(report_path, report_text)
    _atomic_write_csv(predictions_path, predictions)
    receipt = {
        **result,
        "report_path": str(report_path),
        "report_sha256": file_signature(report_path),
        "predictions_path": str(predictions_path),
        "predictions_sha256": file_signature(predictions_path),
    }
    _atomic_write_text(receipt_path, json.dumps(receipt, indent=2, default=str))
    return receipt


def verify_existing(config_path: str | Path) -> dict:
    """Verify the immutable files named by the existing final-test receipt."""
    cfg = load_config(config_path)
    path = Path(get_section(cfg, "final_test")["receipt_path"])
    receipt = json.loads(path.read_text(encoding="utf-8"))
    manifest, test_path = _load_manifest(cfg)
    marker_path = _consumed_marker_path(path)
    try:
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        valid_marker = (
            marker.get("status") in {"claimed", "consumed"}
            and Path(marker.get("receipt_path", "")).resolve() == path.resolve()
        )
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        valid_marker = False
    checks = {
        "config_hash": receipt["config_hash"] == config_hash(cfg),
        "consumed_marker": valid_marker,
        "test_split_hash": (
            receipt["test_split_sha256"] == manifest["combined"]["test"]["sha256"]
        ),
        "test_file_hash": file_signature(test_path) == receipt["test_file_sha256"],
        "report_hash": file_signature(receipt["report_path"]) == receipt["report_sha256"],
        "predictions_hash": file_signature(receipt["predictions_path"]) == receipt["predictions_sha256"],
    }
    if "manifest_sha256" in receipt:
        checks["manifest_hash"] = (
            file_signature(cfg["data"]["manifest_path"]) == receipt["manifest_sha256"]
        )
    if "protocol_sha256" in receipt:
        checks["protocol_hash"] = (
            file_signature(PROTOCOL_PATH) == receipt["protocol_sha256"]
        )
    for symbol, expected in manifest.get("source_sha256", {}).items():
        checks[f"source_data_{symbol}"] = (
            file_signature(manifest["source"][symbol]) == expected
        )
    for relative_path, expected in receipt.get("source_code_sha256", {}).items():
        source_path = Path(__file__).resolve().parent.parent / relative_path
        checks[f"source_code_{relative_path}"] = file_signature(source_path) == expected
    for key, expected in receipt["frozen_input_hashes"].items():
        kind, symbol, model = key.split(":")
        root = _output_root(cfg, model)
        if kind == "record":
            artifact_path = root / "reports" / f"comparison_{symbol}_{model}.json"
        elif kind == "bundle":
            record_path = root / "reports" / f"comparison_{symbol}_{model}.json"
            record = json.loads(record_path.read_text(encoding="utf-8"))
            artifact_path = Path(record["bundle_path"])
        else:
            raise ValueError(f"unknown frozen input kind in receipt: {kind}")
        checks[f"frozen_{kind}_{symbol}_{model}"] = file_signature(artifact_path) == expected
    checks["pass"] = all(checks.values())
    return checks
