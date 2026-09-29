"""Verify V3.6 labels, chronology, exact control, ensembles, and gate."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from ..minute_research.data import sha256, write_json
from .validation import choose_candidate


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="configs/task1_movement_target_v36.yaml")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    config_path = root / args.config
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    output = root / config["run_output"]
    manifest = json.loads((output / "run_manifest.json").read_text(encoding="utf-8"))
    checks = []

    def check(condition: bool, name: str) -> None:
        if not condition:
            raise AssertionError(name)
        checks.append(name)

    check(sha256(config_path) == manifest["config_sha256"], "config checksum")
    for name, expected in manifest["source_sha256"].items():
        check(sha256(Path(__file__).parent / name) == expected, f"source {name}")
    check(sha256(root / config["daily_reference"])
          == config["daily_reference_sha256"], "daily reference pin")
    oof = pd.read_csv(output / "oof_predictions.csv", parse_dates=["trade_date"])
    check((oof.trade_date < pd.Timestamp(config["sealed_start"])).all(),
          "OOF is pre-sealed")
    reconstructed = (
        oof.cutoff_parity.astype(int)
        ^ (oof.signed_movement_target.abs().astype(int) % 2))
    check(reconstructed.equals(oof.target.astype(int)),
          "movement exactly reconstructs final target")
    keys = ["symbol", "fold", "trade_date", "target", "cutoff_parity"]
    v3 = pd.read_csv(root / config["reference_v3_run"] / "oof_predictions.csv",
                     parse_dates=["trade_date"])
    v3 = v3.loc[v3.scenario == "nested_joint"].sort_values(keys[:3])
    control = oof.loc[oof.scenario == "control"].sort_values(keys[:3])
    check(control[keys].reset_index(drop=True).equals(v3[keys].reset_index(drop=True)),
          "control keys equal V3")
    control_error = float(np.max(np.abs(
        control.probability_odd.to_numpy() - v3.probability_odd.to_numpy())))
    check(control_error < 1e-12, "control exactly replays V3")

    for ensemble, components in config["candidates"].items():
        if len(components) == 1:
            continue
        expected = None
        for component in components:
            values = oof.loc[oof.scenario == component].sort_values(keys[:3]).probability_odd.to_numpy()
            expected = values.copy() if expected is None else expected + values
        expected /= len(components)
        actual = oof.loc[oof.scenario == ensemble].sort_values(keys[:3]).probability_odd.to_numpy()
        check(np.max(np.abs(actual - expected)) < 1e-12,
              f"{ensemble} exact arithmetic ensemble")

    inner = pd.read_csv(output / "inner_movement_ablation.csv",
                        parse_dates=["inner_train_end", "inner_valid_start"])
    check((inner.inner_train_end < inner.inner_valid_start).all(),
          "inner chronology")
    gates = pd.read_csv(output / "movement_gate_selections.csv")
    for gate in gates.to_dict("records"):
        candidates = inner.loc[
            (inner.symbol == gate["symbol"])
            & (inner.fold == gate["fold"])].groupby("candidate", as_index=False).agg(
                inner_balanced_accuracy=("balanced_accuracy", "mean"),
                inner_accuracy=("accuracy", "mean"), inner_auc=("roc_auc", "mean"),
                inner_brier=("brier_score", "mean"), converged=("converged", "all"),
            ).to_dict("records")
        expected = choose_candidate(candidates, config["candidate_order"])
        check(gate["candidate"] == expected["candidate"],
              f"{gate['symbol']}/{gate['fold']} inner-only gate")
        selected = oof.loc[
            (oof.symbol == gate["symbol"]) & (oof.fold == gate["fold"])
            & (oof.scenario == gate["candidate"])].sort_values("trade_date")
        gated = oof.loc[
            (oof.symbol == gate["symbol"]) & (oof.fold == gate["fold"])
            & (oof.scenario == "movement_gate")].sort_values("trade_date")
        check(np.array_equal(selected.probability_odd.to_numpy(),
                             gated.probability_odd.to_numpy()),
              f"{gate['symbol']}/{gate['fold']} gate copy")
    for symbol in config["primary_symbols"]:
        for scenario, part in oof.loc[oof.symbol == symbol].groupby("scenario"):
            check(len(part) == 300 and part.trade_date.nunique() == 300,
                  f"{symbol}/{scenario} paired full coverage")
    decision = json.loads((output / "decision.json").read_text(encoding="utf-8"))
    check(not decision["sealed_test_scored"] and not decision["model_promoted"],
          "no sealed score or promotion")
    write_json(output / "verification.json", {
        "passed": True, "check_count": len(checks), "checks": checks,
        "maximum_control_replay_error": control_error,
        "sealed_test_scored": False, "audit_source_sha256": sha256(Path(__file__)),
    })
    print(f"{len(checks)} V3.6 checks passed; control error={control_error:.3g}")


if __name__ == "__main__":
    main()
