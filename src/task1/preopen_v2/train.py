"""Train the per-symbol best-validation pre-open Task 1 model bundle."""
from __future__ import annotations

import argparse
import json
import platform
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.metrics import accuracy_score, balanced_accuracy_score
from sklearn.model_selection import TimeSeriesSplit
from threadpoolctl import threadpool_limits

from ..minute_research.data import sha256, write_json
from ..pooled_flip_v3.features import profile_columns
from ..pooled_flip_v3.models import final_odd_probability, fit
from ..preopen_v1.data import (
    CONFIG as V1_CONFIG_PATH,
    PRIMARY_SYMBOLS,
    make_next_session_rows,
    read_frozen_inputs,
)
from .config import load_config


def _features(profile: str, training: pd.DataFrame, selector: str) -> list[str]:
    columns = profile_columns(profile)
    if selector == "none":
        return columns
    if selector != "nonconstant":
        raise ValueError(f"Unknown feature selector: {selector}")
    values = training[columns].to_numpy(dtype=float)
    medians = np.nanmedian(values, axis=0)
    medians = np.where(np.isfinite(medians), medians, 0.0)
    values = np.where(np.isfinite(values), values, medians)
    keep = np.nanvar(values, axis=0) > 0
    selected = [name for name, include in zip(columns, keep, strict=True) if include]
    if not selected:
        raise ValueError("Feature selector removed every feature")
    return selected


def _candidates(symbol: str, config: dict) -> list[dict]:
    policy = config["models"][symbol]
    return [
        {"profile": profile, "selector": selector, **estimator}
        for profile in policy["feature_profiles"]
        for selector in policy["feature_selectors"]
        for estimator in policy["estimators"]
    ]


def _fit_candidate(
    rows: pd.DataFrame,
    symbol: str,
    candidate: dict,
    end_date: pd.Timestamp,
    v1_config: dict,
    seed: int,
):
    training = rows.loc[(rows.symbol == symbol) & (rows.target_date <= end_date)].copy()
    if training.next_flip_target.nunique() != 2:
        return None
    features = _features(candidate["profile"], training, candidate["selector"])
    spec = v1_config["models"][symbol] if candidate["kind"] == "reference" else candidate
    model, converged = fit(spec, seed, training, features, "next_flip_target")
    if not converged:
        return None
    return model, features


def _select_candidate(
    rows: pd.DataFrame,
    symbol: str,
    dates: pd.DatetimeIndex,
    candidates: list[dict],
    config: dict,
    v1_config: dict,
) -> dict:
    splitter = TimeSeriesSplit(
        n_splits=config["inner_splits"], test_size=config["inner_test_size"]
    )
    splits = list(splitter.split(dates))
    scored = []
    for order, candidate in enumerate(candidates):
        truth, probability = [], []
        for train_idx, valid_idx in splits:
            end_date = pd.Timestamp(dates[train_idx[-1]])
            valid_dates = set(dates[valid_idx])
            valid = rows.loc[
                (rows.symbol == symbol) & rows.target_date.isin(valid_dates)
            ].sort_values("target_date")
            fitted = _fit_candidate(rows, symbol, candidate, end_date, v1_config, config["seed"])
            if fitted is None or valid.empty:
                truth = []
                break
            model, features = fitted
            probability.extend(final_odd_probability(model, valid, features, "flip").tolist())
            truth.extend(valid.next_target.astype(int).tolist())
        if not truth:
            continue
        y = np.asarray(truth, dtype=int)
        p = np.asarray(probability, dtype=float)
        prediction = (p >= config["threshold"]).astype(int)
        scored.append({
            "order": order,
            "candidate": candidate,
            "inner_rows": len(y),
            "inner_accuracy": float(accuracy_score(y, prediction)),
            "inner_balanced_accuracy": float(balanced_accuracy_score(y, prediction)),
        })
    if not scored:
        raise ValueError(f"No candidate could be fitted for {symbol}")
    return max(scored, key=lambda item: (
        item["inner_accuracy"], item["inner_balanced_accuracy"], -item["order"]
    ))


def _nested_validation(
    rows: pd.DataFrame,
    symbol: str,
    candidates: list[dict],
    config: dict,
    v1_config: dict,
) -> dict:
    primary = rows.loc[rows.symbol == symbol].sort_values("target_date")
    dates = pd.DatetimeIndex(primary.target_date.drop_duplicates().sort_values())
    outer = TimeSeriesSplit(
        n_splits=config["outer_splits"], test_size=config["outer_test_size"]
    )
    folds = []
    for fold, (train_idx, valid_idx) in enumerate(outer.split(dates)):
        train_dates, valid_dates = dates[train_idx], dates[valid_idx]
        train_end = pd.Timestamp(train_dates[-1])
        selected = _select_candidate(rows, symbol, train_dates, candidates, config, v1_config)
        fitted = _fit_candidate(
            rows, symbol, selected["candidate"], train_end, v1_config, config["seed"]
        )
        if fitted is None:
            raise ValueError(f"Selected candidate failed outer fit for {symbol}")
        model, features = fitted
        valid = primary.loc[primary.target_date.isin(valid_dates)].copy()
        prediction = (
            final_odd_probability(model, valid, features, "flip") >= config["threshold"]
        ).astype(int)

        reference_training = rows.loc[
            (rows.symbol == symbol) & (rows.target_date <= train_end)
        ].copy()
        reference_model, converged = fit(
            v1_config["models"][symbol], config["seed"], reference_training,
            profile_columns("pooled"), "next_flip_target",
        )
        if not converged:
            raise ValueError(f"V1 reference fit did not converge for {symbol}")
        reference_prediction = (
            final_odd_probability(reference_model, valid, profile_columns("pooled"), "flip")
            >= config["threshold"]
        ).astype(int)
        truth = valid.next_target.to_numpy(dtype=int)
        folds.append({
            "fold": fold,
            "train_start": str(train_dates[0].date()),
            "train_end": str(train_end.date()),
            "validation_start": str(valid.target_date.min().date()),
            "validation_end": str(valid.target_date.max().date()),
            "rows": len(valid),
            "selected": {
                "profile": selected["candidate"]["profile"],
                "selector": selected["candidate"]["selector"],
                "estimator": selected["candidate"]["name"],
                "selected_features": features,
                "inner_accuracy": selected["inner_accuracy"],
            },
            "accuracy": float(accuracy_score(truth, prediction)),
            "v1_accuracy": float(accuracy_score(truth, reference_prediction)),
            "candidate_only_correct": int(np.sum((prediction == truth) & (reference_prediction != truth))),
            "v1_only_correct": int(np.sum((reference_prediction == truth) & (prediction != truth))),
        })
    rows_count = sum(item["rows"] for item in folds)
    return {
        "protocol": "Nested expanding chronological validation; candidate selection occurs only inside each outer training window",
        "rows": rows_count,
        "accuracy": float(np.average([item["accuracy"] for item in folds], weights=[item["rows"] for item in folds])),
        "v1_accuracy": float(np.average([item["v1_accuracy"] for item in folds], weights=[item["rows"] for item in folds])),
        "folds": folds,
        "interpretation": "Development estimate only; not an independent test and not a guarantee of future accuracy.",
    }


def train(features_path: str | Path, daily_path: str | Path, output: str | Path) -> dict:
    output = Path(output)
    if output.exists():
        raise FileExistsError(f"Choose a new output directory; refusing to overwrite {output}")
    config = load_config()
    v1_config = json.loads(V1_CONFIG_PATH.read_text(encoding="utf-8"))
    features_frame, daily_frame, selection, frozen_config = read_frozen_inputs(features_path, daily_path)
    if config["sealed_start"] != frozen_config["sealed_start"]:
        raise ValueError("V2 sealed boundary differs from the frozen Task 1 contract")
    rows = make_next_session_rows(
        features_frame, daily_frame, sealed_start=config["sealed_start"],
        feature_cutoff=config["feature_cutoff"], timezone=config["timezone"],
    )
    models, chosen, validation = {}, {}, {}
    with threadpool_limits(limits=1):
        for symbol in PRIMARY_SYMBOLS:
            dates = pd.DatetimeIndex(
                rows.loc[rows.symbol == symbol, "target_date"].drop_duplicates().sort_values()
            )
            candidates = _candidates(symbol, config)
            validation[symbol] = _nested_validation(rows, symbol, candidates, config, v1_config)
            final_selection = _select_candidate(rows, symbol, dates, candidates, config, v1_config)
            final_end = pd.Timestamp(dates[-1])
            final_fit = _fit_candidate(
                rows, symbol, final_selection["candidate"], final_end,
                v1_config, config["seed"],
            )
            if final_fit is None:
                raise ValueError(f"Final candidate did not converge for {symbol}")
            model, selected_features = final_fit
            models[symbol] = {
                "model": model,
                "features": selected_features,
                "target_type": "next_flip",
            }
            chosen[symbol] = {
                "profile": final_selection["candidate"]["profile"],
                "selector": final_selection["candidate"]["selector"],
                "estimator": final_selection["candidate"]["name"],
                "features": selected_features,
                "inner_accuracy": final_selection["inner_accuracy"],
                "inner_rows": final_selection["inner_rows"],
                "train_start": str(rows.loc[(rows.symbol == symbol), "target_date"].min().date()),
                "train_end": str(final_end.date()),
            }

    metadata = {
        "release_id": config["release_id"],
        "status": config["status"],
        "prediction_contract": "Use the latest completed feature snapshot before target-day market open",
        "feature_cutoff": config["feature_cutoff"],
        "timezone": config["timezone"],
        "threshold": config["threshold"],
        "seed": config["seed"],
        "train_end": str(rows.target_date.max().date()),
        "sealed_start": config["sealed_start"],
        "python": platform.python_version(),
        "sklearn": sklearn.__version__,
        "features_sha256": sha256(Path(features_path)),
        "daily_sha256": sha256(Path(daily_path)),
        "selection_sha256": sha256(Path(__file__).resolve().parents[1] / "submission" / "selection.json"),
        "training_choices": chosen,
        "nested_chronological_development_validation": validation,
        "validation_note": "Research and model-family selection reused this frozen Development history; scores are exploratory and may be optimistic. Sealed Test was not used.",
    }
    output.mkdir(parents=True, exist_ok=False)
    bundle_path = output / "task1_preopen_bundle.joblib"
    joblib.dump({"metadata": metadata, "models": models}, bundle_path, compress=3)
    metadata["bundle_sha256"] = sha256(bundle_path)
    write_json(output / "manifest.json", metadata)
    write_json(output / "feature_schema.json", {
        "features_by_symbol": {symbol: model["features"] for symbol, model in models.items()},
        "class_mapping": {"0": "Even", "1": "Odd"},
        "prediction_date_is_after_feature_date": True,
        "required_input_metadata": ["symbol", "trade_date", "cutoff", "max_used_end", "cutoff_parity"],
    })
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--features", default="data/processed/task1-pooled-flip-v3/features.parquet")
    parser.add_argument("--daily", default="data/processed/task1-pooled-flip-v3/daily_reference.parquet")
    parser.add_argument("--output", default="result/task1/task1-preopen-v2-best")
    args = parser.parse_args()
    metadata = train(args.features, args.daily, args.output)
    print(json.dumps({
        "output": str(args.output),
        "train_end": metadata["train_end"],
        "training_choices": metadata["training_choices"],
        "nested_validation": {
            symbol: {
                "accuracy": result["accuracy"],
                "v1_accuracy": result["v1_accuracy"],
            }
            for symbol, result in metadata["nested_chronological_development_validation"].items()
        },
    }, indent=2))


if __name__ == "__main__":
    main()
