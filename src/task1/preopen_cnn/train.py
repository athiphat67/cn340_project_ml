"""Register, evaluate and package a reproducible pre-open CNN experiment."""
from __future__ import annotations

import argparse
import json
import platform
import subprocess
from importlib import metadata as package_metadata
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
import torch
from threadpoolctl import threadpool_limits

from .data import CONFIG_PATH, load_config, read_development, sha256, write_json
from .evaluate import candidates, nested_evaluation, select_candidates
from .features import feature_frame, make_sequences
from .features import window_positions
from .model import device_for, fit_candidate

ROOT = Path(__file__).resolve().parents[3]


def source_hashes(config_path):
    paths = [*Path(__file__).parent.glob("*.py"), Path(config_path),
             ROOT / "src/task1/requirements_task1.txt", ROOT / "requirements.txt"]
    paths.extend(ROOT / "src/task1" / name for name in (
        "preopen_v3/data.py", "preopen_v3/features.py", "preopen_v3/models.py",
        "preopen_v3/evaluate.py", "preopen_v3/target.py", "target.py"))
    return {str(path.resolve().relative_to(ROOT)).replace("\\", "/"): sha256(path) for path in paths}


def score_rows(scores):
    return [{key: value for key, value in score.items() if key not in ("fits", "candidate")}
            | {"candidate": score["candidate"]["id"]} for score in scores]


def train(config_path=CONFIG_PATH, output=None):
    config = load_config(config_path)
    output = Path(output or config["output"])
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite experiment: {output}")
    hashes = source_hashes(config_path)
    daily, audit = read_development(config)
    frame, catalog = feature_frame(daily, config, sessions=audit["session_dates"])
    packs = make_sequences(daily, frame, catalog, config)
    specs = candidates(config)
    if any(len(pack) < config["outer_splits"] * config["outer_test_size"] + 2 * config["inner_test_size"] + 100
           for pack in packs.values()):
        raise ValueError("Insufficient chronological samples")
    quality = {symbol: {"rows": len(pack), "start": str(pack.target_dates[0].date()),
                        "end": str(pack.target_dates[-1].date()), "even_share": float(np.mean(pack.y == 0))}
               for symbol, pack in packs.items()}
    # Complete search is captured before the first fit or validation score.
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "experiment_config.json", {**config, "registered_candidates": specs,
                                                  "source_hashes": hashes, "eligible_rows": quality})
    write_json(output / "cleaning_report.json", audit)
    feature_quality = {}
    for symbol, pack in packs.items():
        positions = np.unique(window_positions(pack, np.arange(len(pack)), max(config["lookbacks"])))
        observed = pack.observations[positions]
        feature_quality[symbol] = {
            "unique_input_session_rows": len(positions),
            "missing_fraction": {column: float(np.isnan(observed[:, i]).mean()) for i, column in enumerate(pack.columns)},
            "unique_nonmissing_values": {column: int(len(np.unique(observed[np.isfinite(observed[:, i]), i])))
                                         for i, column in enumerate(pack.columns)},
        }
    write_json(output / "feature_quality.json", feature_quality)
    pd.DataFrame(catalog).to_csv(output / "feature_dictionary.csv", index=False)
    frame.to_parquet(output / "features.parquet", index=False)
    tables = [pd.DataFrame({"symbol": symbol, "target_date": pack.target_dates,
                            "target": pack.y, "previous_integer_parity": pack.previous}) for symbol, pack in packs.items()]
    pd.concat(tables, ignore_index=True).to_parquet(output / "eligible_labels.parquet", index=False)
    results, models, summaries, final_baselines = {}, {}, [], {}
    with threadpool_limits(limits=config["training"]["cpu_threads"]):
        for symbol, pack in packs.items():
            print(f"START {symbol}: {len(pack)} common samples; {len(specs)} registered candidates; device={device_for(config)}", flush=True)

            def checkpoint(fold, predictions, selections, scores):
                predictions.to_csv(output / f"{symbol}_through_outer{fold}_predictions.csv", index=False)
                write_json(output / f"{symbol}_outer{fold}_diagnostics.json", {"selections": selections, "inner_scores": scores})

            evaluation = nested_evaluation(pack, specs, config, on_fold=checkpoint)
            evaluation["predictions"].to_csv(output / f"{symbol}_predictions.csv", index=False)
            pd.DataFrame(score_rows(evaluation["inner_scores"])).to_csv(output / f"{symbol}_inner_scores.csv", index=False)
            selected, scores = select_candidates(pack, np.arange(len(pack)), specs, config, progress=f"{symbol} final")
            write_json(output / f"{symbol}_final_inner_scores.json", scores)
            pd.DataFrame(score_rows(scores)).to_csv(output / f"{symbol}_final_inner_scores.csv", index=False)
            cnn = fit_candidate(pack, np.arange(len(pack)), selected["cnn"]["candidate"], config)
            tabular = fit_candidate(pack, np.arange(len(pack)), selected["tabular"]["candidate"], config)
            models[symbol], final_baselines[symbol] = cnn, tabular
            results[symbol] = {**quality[symbol], "outer_selections": evaluation["selections"],
                               "final_cnn": {"candidate": cnn.spec, "retained_channels": cnn.normalizer.retained_columns,
                                             **cnn.diagnostics},
                               "final_tabular": {"candidate": tabular.spec, "retained_channels": tabular.normalizer.retained_columns},
                               "paired_accuracy_comparisons": evaluation["paired_comparisons"]}
            summaries.extend(evaluation["summary"])
            cnn_score = next(row["accuracy"] for row in evaluation["summary"] if row["workflow"] == "selected_cnn")
            print(f"COMPLETE {symbol}: nested CNN accuracy={cnn_score:.4f}; final={cnn.spec['id']}", flush=True)
    if source_hashes(config_path) != hashes:
        raise RuntimeError("Source/config changed during training; use a new output with frozen source")
    summary = pd.DataFrame(summaries)
    summary.to_csv(output / "summary.csv", index=False)
    metadata = {
        "release_id": config["release_id"], "status": "EXPLORATORY_CNN_NOT_TEST_VALIDATED",
        "target_definition": config["target_definition"], "class_mapping": {"0": "Even", "1": "Odd"},
        "timezone": config["timezone"], "deadline_exclusive": config["deadline_exclusive"],
        "train_end": max(item["end"] for item in quality.values()), "sealed_start": config["sealed_start"],
        "sealed_rows_materialized_or_scored": False, "whole_source_files_hashed": True,
        "daily_sha256": audit["input_sha256"], "source_hashes": hashes,
        "git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "environment": {"python": platform.python_version(), "torch": str(torch.__version__),
                        "cuda_runtime": torch.version.cuda, "cudnn": torch.backends.cudnn.version(),
                        "device": device_for(config),
                        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
                        "numpy": np.__version__, "pandas": pd.__version__, "sklearn": sklearn.__version__,
                        "joblib": joblib.__version__,
                        "packages": {dist.metadata["Name"]: dist.version for dist in package_metadata.distributions()}},
        "symbols": results, "metrics": summaries,
        "research_decision": "NO_PROMOTION_WITHOUT_INDEPENDENT_VALIDATION",
        "limitations": [
            "Development history was reused in prior research; nested validation is not an independent Test.",
            "Daily publication time is assumed 18:00, not independently proven historical availability.",
            "Raw corporate actions are not replaced with unverified adjusted prices.",
            "Only two-stock official daily history is used; no unverified minute, market-index or sector series.",
            "CNN feature counts are input channels; each window contains multiple past sessions and learned filters.",
            "All seeds are averaged, never selected by outer accuracy. Bootstrap intervals do not remove research reuse bias.",
            "Live use requires real available_at and a caller-verified previous exchange session.",
            "Cross-device or cross-version bitwise reproduction is not guaranteed.",
        ],
    }
    bundle_path = output / "task1_preopen_cnn.joblib"
    joblib.dump({"metadata": metadata, "config": config, "models": models,
                 "baseline_models": final_baselines, "catalog": catalog}, bundle_path, compress=3)
    write_json(output / "manifest.json", {**metadata, "bundle_sha256": sha256(bundle_path)})
    write_json(output / "feature_schema.json", {
        "target_definition": config["target_definition"], "tensor_layout": "batch, channels, past_sessions",
        "by_symbol": {s: {"input_channels": model.normalizer.input_columns,
                          "retained_channels": model.normalizer.retained_columns,
                          "lookback": model.spec["lookback"], "normalization": model.spec["normalization"],
                          "seeds": config["seeds"]} for s, model in models.items()},
        "live_daily_required": ["symbol", "trade_date", "source", "interval", "open", "high", "low", "close",
                                "volume", "is_complete", "available_at"],
    })
    report = ["# Pre-open 1D CNN: integer-baht parity", "",
              "Nested chronological Development only. No sealed Test score; no automatic promotion.", "",
              "| Symbol | CNN Accuracy | Balanced Accuracy | Inner-selected tabular | Majority | Previous parity |",
              "|---|---:|---:|---:|---:|---:|"]
    for symbol in config["symbols"]:
        table = summary.loc[summary.symbol == symbol].set_index("workflow")
        report.append(f"| {symbol} | {table.loc['selected_cnn','accuracy']:.2%} | {table.loc['selected_cnn','balanced_accuracy']:.2%} | {table.loc['selected_tabular','accuracy']:.2%} | {table.loc['majority','accuracy']:.2%} | {table.loc['previous_integer_parity','accuracy']:.2%} |")
    report.extend(["", *[f"- {item}" for item in metadata["limitations"]]])
    with (output / "REPORT.md").open("x", encoding="utf-8") as handle:
        handle.write("\n".join(report) + "\n")
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(CONFIG_PATH))
    parser.add_argument("--output", help="New output directory; never overwrites an experiment")
    args = parser.parse_args()
    train(args.config, args.output)


if __name__ == "__main__":
    main()
