"""Replay the selected historical workflows and check the integration adapter."""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from ..minute_research.data import sha256, write_json
from ..pooled_flip_v3.features import profile_columns
from .predict import component_probability, load_bundle, predict_features
from .snapshot import build_snapshot
from .train import SELECTION, fit_advanc, fit_kbank, read_inputs


def verify(root, bundle_dir):
    config = json.loads(SELECTION.read_text(encoding="utf-8"))
    data = root / "data/processed/task1-pooled-flip-v3"
    frame = read_inputs(data / "features.parquet", data / "daily_reference.parquet", config)
    ref = root / "result/task1/task1-pooled-flip-v3"
    if sha256(ref / "selections.csv") != config["reference_selection_sha256"]:
        raise ValueError("V3 selection evidence changed")
    frozen = json.loads((ref / "frozen_config.json").read_text(encoding="utf-8"))
    selection = pd.read_csv(ref / "selections.csv")
    outer = pd.read_csv(ref / "locked_outer_folds.csv")
    gate_selections = pd.read_csv(root / "result/task1/task1-adaptive-history-v341/history_gate_selections.csv")
    evidence = {}
    with threadpool_limits(limits=1):
        for symbol in config["symbols"]:
            expected = config["evidence"][symbol]
            source = root / "result/task1" / expected["run"] / "oof_predictions.csv"
            if sha256(source) != expected["oof_sha256"]:
                raise ValueError("OOF evidence checksum changed")
            predictions = pd.read_csv(source, parse_dates=["trade_date"])
            predictions = predictions.loc[(predictions.symbol == symbol)
                                          & (predictions.scenario == expected["scenario"])]
            errors, correct, counts = [], 0, 0
            for boundary in outer.loc[outer.symbol == symbol].itertuples():
                fold = int(boundary.fold)
                print(f"Replay {symbol} fold {fold}", flush=True)
                rows = predictions.loc[predictions.fold == fold].sort_values("trade_date")
                stock = frame.loc[frame.symbol == symbol].set_index("trade_date", drop=False)
                test = stock.loc[pd.DatetimeIndex(rows.trade_date)]
                if symbol == "ADVANC":
                    chosen = selection.loc[(selection.symbol == symbol) & (selection.fold == fold)
                                           & (selection.selection == "nested_joint")].iloc[0].to_dict()
                    local = copy.deepcopy(config)
                    local["advanc"]["model"] = next(m for m in frozen["models"] if m["name"] == chosen["model"])
                    model, _ = fit_advanc(frame, local, selected=chosen, end=boundary.train_end)
                    recorded = gate_selections.loc[(gate_selections.symbol == symbol)
                                                    & (gate_selections.fold == fold)].iloc[0]
                    if model["policy"] != recorded["policy"]:
                        raise AssertionError("History selection replay mismatch")
                else:
                    model, _ = fit_kbank(frame, config, end=boundary.train_end)
                p = component_probability(model, test)
                error = float(np.max(np.abs(p - rows.probability_odd.to_numpy())))
                if error > 1e-10:
                    raise AssertionError(f"Historical probability replay mismatch: {error}")
                errors.append(error)
                correct += int(((p >= .5).astype(int) == rows.target.to_numpy()).sum())
                counts += len(rows)
            if counts != 300 or correct != expected["correct"]:
                raise AssertionError("Historical metric replay mismatch")
            evidence[symbol] = {"rows": counts, "correct": correct,
                                "accuracy": correct/counts, "max_probability_error": max(errors)}
    # Real pre-sealed bars, no target-day label: exact feature equivalence on several dates.
    daily = pd.read_parquet(data / "daily_reference.parquet")
    errors = []
    for date in sorted(frame.trade_date.unique())[-3:]:
        date = pd.Timestamp(date)
        bars = pd.read_parquet(data / "bars_1m.parquet", filters=[("trade_date", "==", date)])
        snapshot = build_snapshot(bars, frame.loc[frame.trade_date < date],
                                  daily.loc[daily.trade_date < date], date)
        reference = frame.loc[frame.trade_date == date].sort_values("symbol")
        columns = profile_columns("pooled")
        a, b = snapshot[columns].to_numpy(float), reference[columns].to_numpy(float)
        np.testing.assert_allclose(a, b, atol=1e-12, rtol=0, equal_nan=True)
        errors.append(float(np.nanmax(np.abs(a-b))))
    bundle = load_bundle(bundle_dir)
    # Synthetic future input is an API check, never a forecast or a sealed Test score.
    sample = snapshot.loc[snapshot.symbol.isin(config["symbols"])].copy()
    for column in ["trade_date", "cutoff", "max_used_end"]:
        sample[column] += pd.Timedelta(days=1)
    result = predict_features(bundle, sample)
    if len(result) != 2 or not result.probability_odd.between(0, 1).all():
        raise AssertionError("Integration inference failed")
    report = {"passed": True, "historical_workflow_replay": evidence,
              "label_free_snapshot_max_error": max(errors), "snapshot_dates_checked": len(errors),
              "saved_bundle_inference": "PASS_ON_SYNTHETIC_FUTURE_INPUT_NOT_AN_ACCURACY_SCORE",
              "sealed_test_scored": False}
    write_json(Path(bundle_dir) / "verification.json", report)
    print(json.dumps(report, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    parser.add_argument("--bundle", default="result/task1/task1-coursework-v1")
    args = parser.parse_args()
    verify(Path(args.root), Path(args.bundle))


if __name__ == "__main__":
    main()
