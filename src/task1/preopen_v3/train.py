"""Reproduce the registered pre-open integer-baht feature experiment."""
from __future__ import annotations

import argparse
import json
import platform
import subprocess
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from threadpoolctl import threadpool_limits

from .config import CONFIG_PATH, load_config
from .data import read_development, read_minutes, sha256, write_json
from .evaluate import nested_validation, paired_block_interval, select_candidate
from .features import build_features, feature_columns, training_rows
from .models import candidates, fit_candidate, retained_columns


def train(config_path=CONFIG_PATH, output="result/task1/task1-preopen-v3-integer-baht-v1-final", *, include_minutes=True):
    output = Path(output)
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite experiment: {output}")
    config = load_config(config_path)
    if config.get("feature_mode") in ("compact", "balanced"):
        include_minutes = False
    code_files = sorted(Path(__file__).parent.glob("*.py"))
    code_hashes = {path.name: sha256(path) for path in code_files}
    config_hash = sha256(config_path)
    daily, audit = read_development(config)
    minutes = read_minutes(config) if include_minutes else None
    frame, catalog = build_features(daily, config, sessions=audit["session_dates"], minutes=minutes)
    rows = training_rows(daily, frame, config)
    if rows.empty:
        raise ValueError("No eligible rows after history and cutoff gates")
    specs = candidates(config, catalog)
    # The complete search space is saved before any candidate is scored.
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "experiment_config.json", {**config, "include_minutes": include_minutes, "candidates": specs})
    write_json(output / "cleaning_report.json", audit)
    pd.DataFrame(catalog).to_csv(output / "feature_dictionary.csv", index=False)
    frame.to_parquet(output / "features.parquet", index=False)
    rows.to_parquet(output / "training_rows.parquet", index=False)
    write_json(output / "feature_quality.json", {
        "eligible_rows": len(rows),
        "missing_fraction": {row["feature"]: float(rows[row["feature"]].isna().mean()) for row in catalog},
        "unique_nonmissing_values": {row["feature"]: int(rows[row["feature"]].nunique()) for row in catalog},
        "minutes_input_rows": len(minutes) if minutes is not None else 0,
        "sessions_after_cleaning": int(daily.trade_date.nunique()),
    })
    result, models, summary_records, regimes = {}, {}, [], []
    with threadpool_limits(limits=1):
        for symbol in config["symbols"]:
            print(f"Evaluating {symbol}: {len(specs)} prespecified candidates", flush=True)
            stock = rows.loc[rows.symbol == symbol].copy()
            evaluation = nested_validation(stock, specs, catalog, config)
            selected, scores = select_candidate(stock, specs, catalog, config)
            columns = feature_columns(catalog, selected["profile"])
            model, failure = fit_candidate(selected, stock, columns, config)
            if failure:
                raise ValueError(f"Final selected model failed: {symbol}: {failure}")
            models[symbol] = {"model": model, "features": columns, "selected_candidate": selected,
                              "retained_features": retained_columns(model, columns)}
            for key in ("predictions", "fold_metrics", "inner_scores", "importance"):
                evaluation[key].to_csv(output / f"{symbol}_{key}.csv", index=False)
            pd.DataFrame(scores).to_csv(output / f"{symbol}_final_inner_scores.csv", index=False)
            result[symbol] = {
                "development_rows": len(stock),
                "development_start": str(stock.target_date.min().date()),
                "development_end": str(stock.target_date.max().date()),
                "development_even_share": float(stock.target.eq(0).mean()),
                "selected_candidate": selected, "retained_features": models[symbol]["retained_features"],
                "outer_selections": evaluation["selections"],
                "comparison_group_selections": evaluation["group_selections"],
                "nested_metrics": next(item for item in evaluation["summary"] if item["candidate"] == "selected_workflow"),
                "paired_accuracy_comparisons": evaluation["paired_comparisons"],
            }
            summary_records.extend({"symbol": symbol, **item} for item in evaluation["summary"])
            observed = evaluation["predictions"].loc[lambda x: x.candidate.eq("selected_workflow")].copy()
            observed["target_date"] = pd.to_datetime(observed.target_date)
            observed = observed.merge(stock[["target_date", "close"]], on="target_date", validate="one_to_one")
            observed["price_band"] = np.where(observed.close >= 400, "400_plus", np.where(observed.close >= 200, "200_to_400", "below_200"))
            for band, group in observed.groupby("price_band"):
                regimes.append({"symbol": symbol, "actual_close_band_for_analysis_only": band,
                                "rows": len(group), "actual_even_share": float(group.target.eq(0).mean()),
                                "accuracy": float(((group.probability_odd >= config["threshold"]).astype(int) == group.target).mean())})
            print(f"{symbol}: nested accuracy={result[symbol]['nested_metrics']['accuracy']:.4f}; final={selected['id']}", flush=True)

    summary = pd.DataFrame(summary_records)
    summary.to_csv(output / "candidate_summary.csv", index=False)
    if config.get("comparison_groups"):
        comparisons = []
        for symbol in config["symbols"]:
            predictions = pd.read_csv(output / f"{symbol}_predictions.csv")
            for profile in config["feature_profiles"]:
                unscaled = predictions.loc[predictions.candidate.eq(f"workflow/{profile}/none")]
                for scaler in [value for value in config["normalizations"] if value != "none"]:
                    normalized = predictions.loc[predictions.candidate.eq(f"workflow/{profile}/{scaler}")]
                    paired = normalized.merge(unscaled, on=["fold", "target_date", "target"],
                                              suffixes=("_normalized", "_unscaled"), validate="one_to_one").sort_values("target_date")
                    if len(paired) != config["outer_splits"] * config["outer_test_size"]:
                        raise ValueError("Incomplete normalization comparison; a selected group model failed outer convergence")
                    comparisons.append({"symbol": symbol, "profile": profile, "normalization": scaler,
                                        **paired_block_interval(paired.target, paired.probability_odd_normalized,
                                                                 paired.probability_odd_unscaled, config)})
        pd.DataFrame(comparisons).to_csv(output / "normalization_paired_comparisons.csv", index=False)
        grouped_summary = summary.loc[summary.candidate.str.startswith("workflow/")].copy()
        grouped_summary["profile"] = grouped_summary.candidate.str.split("/").str[1]
        profile_sizes = {profile: len(feature_columns(catalog, profile)) for profile in config["feature_profiles"]}
        grouped_summary["feature_count"] = grouped_summary.profile.map(profile_sizes)
        grouped_summary["normalization"] = grouped_summary.candidate.str.split("/").str[2]
        grouped_summary.to_csv(output / "normalization_summary.csv", index=False)
    if config.get("reference_run"):
        reference = Path(config["reference_run"])
        reference_scores = {}
        for symbol in config["symbols"]:
            old = pd.read_csv(reference / f"{symbol}_predictions.csv").loc[lambda x: x.candidate.eq("selected_workflow")]
            new = pd.read_csv(output / f"{symbol}_predictions.csv").loc[lambda x: x.candidate.eq("selected_workflow")]
            paired = new.merge(old, on=["fold", "target_date", "target"], suffixes=("_new", "_old"), validate="one_to_one").sort_values("target_date")
            if len(paired) != len(old) or len(paired) != len(new):
                raise ValueError("Reference evaluation dates/labels differ; comparison would be invalid")
            reference_scores[symbol] = {
                "reference_predictions_sha256": sha256(reference / f"{symbol}_predictions.csv"),
                **paired_block_interval(paired.target, paired.probability_odd_new, paired.probability_odd_old, config),
            }
        write_json(output / "reference_comparisons.json", reference_scores)
    pd.DataFrame(regimes).to_csv(output / "price_band_diagnostics.csv", index=False)
    if code_hashes != {path.name: sha256(path) for path in code_files} or config_hash != sha256(config_path):
        raise RuntimeError("Source or config changed during training; use a new run with frozen files")
    metadata = {
        "release_id": config["release_id"], "status": "EXPLORATORY_DEVELOPMENT_NOT_TEST_VALIDATED",
        "target_definition": config["target_definition"], "class_mapping": {"0": "Even", "1": "Odd"},
        "deadline_exclusive": config["deadline_exclusive"], "timezone": config["timezone"],
        "train_end": str(rows.target_date.max().date()), "sealed_start": config["sealed_start"],
        "sealed_rows_materialized_or_scored": False, "whole_source_files_hashed": True,
        "config_sha256": config_hash,
        "daily_sha256": audit["input_sha256"],
        "minute_sha256": config["minute_sha256"] if include_minutes else None,
        "code_sha256": code_hashes,
        "git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "environment": {"python": platform.python_version(), "sklearn": sklearn.__version__,
                        "pandas": pd.__version__, "numpy": np.__version__, "joblib": joblib.__version__},
        "availability": audit["availability"], "symbols": result,
        "research_decision": "NO_PROMOTION_WITHOUT_INDEPENDENT_VALIDATION",
        "limitations": [
            "New target; legacy tick-parity scores are not directly comparable.",
            "Development history was reused in prior research. This is not independent test evidence.",
            "Historical daily publication time is assumed 18:00; retrieved_at is a backfill audit timestamp.",
            "Two-stock raw-price context is not a broad-market or sector index.",
            "Optional minute input is provisional, observed-only and stops at previous-session 15:45; no closing auction input.",
            "Permutation importance is exploratory and correlated features can mask one another. It never changes candidate selection.",
            "Daily raw price changes can include corporate actions; no unverified adjustment series is used.",
            "Live inference requires explicit available_at and a caller-verified previous trading session.",
        ],
    }
    bundle_path = output / "task1_preopen_bundle.joblib"
    joblib.dump({"metadata": metadata, "config": config, "models": models, "catalog": catalog}, bundle_path, compress=3)
    write_json(output / "manifest.json", {**metadata, "bundle_sha256": sha256(bundle_path)})
    write_json(output / "feature_schema.json", {
        "target_definition": config["target_definition"], "features_by_symbol": {s: m["features"] for s, m in models.items()},
        "retained_features_by_symbol": {s: m["retained_features"] for s, m in models.items()},
        "live_daily_required": ["symbol", "trade_date", "source", "interval", "open", "high", "low", "close", "volume", "is_complete", "available_at"],
    })
    report = ["# Pre-open V3 integer-baht research results", "",
              "Target: floor(raw official closing price in baht) % 2. Deadline: strictly before 08:30 Asia/Bangkok.", "",
              "Nested expanding Development validation; 4 outer x 100 sessions, selection only in inner folds. No sealed Test score.", "",
              "| Symbol | Selected workflow Accuracy | Majority | Previous parity | Balanced accuracy | Final refit |", "|---|---:|---:|---:|---:|---|"]
    for symbol, item in result.items():
        table = summary.loc[summary.symbol == symbol].set_index("candidate")
        report.append(f"| {symbol} | {item['nested_metrics']['accuracy']:.2%} | {table.loc['position/majority','accuracy']:.2%} | {table.loc['position/previous_parity','accuracy']:.2%} | {item['nested_metrics']['balanced_accuracy']:.2%} | {item['selected_candidate']['id']} |")
    if config.get("comparison_groups"):
        report.extend(["", "## Fixed feature-count and normalization comparisons", "",
                       "Each condition selects the model using inner folds only; all conditions use identical outer dates.", "",
                       "| Features | Normalization | ADVANC Accuracy | KBANK Accuracy |",
                       "|---:|---|---:|---:|"])
        for group in config["comparison_groups"]:
            name = f"workflow/{group['profile']}/{group['normalization']}"
            scores = summary.loc[summary.candidate.eq(name)].set_index("symbol")
            count = len(feature_columns(catalog, group["profile"]))
            report.append(f"| {count} | {group['normalization']} | {scores.loc['ADVANC','accuracy']:.2%} | {scores.loc['KBANK','accuracy']:.2%} |")
        report.extend(["", "Normalization deltas and paired moving-block intervals are in normalization_paired_comparisons.csv.",
                       "Fixed-model/scaler candidates are also reported in candidate_summary.csv; these comparisons do not constitute independent Test evidence."])
    report.extend(["", "Feature groups were registered before scoring; candidate_summary.csv is a diagnostic comparison, not an independent winner-selection test.", "", *[f"- {value}" for value in metadata["limitations"]]])
    with (output / "REPORT.md").open("x", encoding="utf-8") as handle:
        handle.write("\n".join(report) + "\n")
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(CONFIG_PATH))
    parser.add_argument("--output", default="result/task1/task1-preopen-v3-integer-baht-v1-final")
    parser.add_argument("--without-minutes", action="store_true")
    args = parser.parse_args()
    train(args.config, args.output, include_minutes=not args.without_minutes)


if __name__ == "__main__":
    main()
