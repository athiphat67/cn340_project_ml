"""Verify V3.4 chronology, policy gate, control replay, and source audit."""
from __future__ import annotations

import json
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from ..minute_research.data import sha256, write_json
from .validation import choose_policy


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="configs/task1_adaptive_history_v341.yaml")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    config_path = root / args.config
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    output = root / config["run_output"]
    reference = root / config["reference_v3_run"]
    manifest = json.loads((output / "run_manifest.json").read_text(encoding="utf-8"))
    checks = []

    def check(condition: bool, name: str) -> None:
        if not condition:
            raise AssertionError(name)
        checks.append(name)

    check(sha256(config_path) == manifest["config_sha256"], "config checksum")
    for name, expected in manifest["source_sha256"].items():
        check(sha256(Path(__file__).parent / name) == expected, f"source {name}")
    oof = pd.read_csv(output / "oof_predictions.csv", parse_dates=["trade_date"])
    check((oof.trade_date < pd.Timestamp(config["sealed_start"])).all(), "OOF pre-sealed")
    v3 = pd.read_csv(reference / "oof_predictions.csv", parse_dates=["trade_date"])
    v3 = v3.loc[v3.scenario == "nested_joint"].sort_values(["symbol", "fold", "trade_date"])
    control = oof.loc[oof.scenario == "control"].sort_values(["symbol", "fold", "trade_date"])
    keys = ["symbol", "fold", "trade_date", "target", "cutoff_parity"]
    check(control[keys].reset_index(drop=True).equals(v3[keys].reset_index(drop=True)),
          "control keys equal V3")
    error = float(np.max(np.abs(control.probability_odd.to_numpy()
                                - v3.probability_odd.to_numpy())))
    check(error < 1e-12, "control replays V3")
    inner = pd.read_csv(output / "inner_history_ablation.csv",
                        parse_dates=["inner_train_end", "inner_valid_start"])
    check((inner.inner_train_end < inner.inner_valid_start).all(), "inner chronology")
    gates = pd.read_csv(output / "history_gate_selections.csv")
    for gate in gates.to_dict("records"):
        candidates = inner.loc[(inner.symbol == gate["symbol"])
                               & (inner.fold == gate["fold"])].drop_duplicates("policy").to_dict("records")
        expected = choose_policy(candidates, config["policy_order"])
        check(gate["policy"] == expected["policy"],
              f"{gate['symbol']}/{gate['fold']} inner-only gate")
        selected = oof.loc[(oof.symbol == gate["symbol"]) & (oof.fold == gate["fold"])
                           & (oof.scenario == gate["policy"])].sort_values("trade_date")
        gated = oof.loc[(oof.symbol == gate["symbol"]) & (oof.fold == gate["fold"])
                        & (oof.scenario == "history_gate")].sort_values("trade_date")
        check(np.array_equal(selected.probability_odd.to_numpy(), gated.probability_odd.to_numpy()),
              f"{gate['symbol']}/{gate['fold']} gate copy")
    for symbol in config["primary_symbols"]:
        for scenario, part in oof.loc[oof.symbol == symbol].groupby("scenario"):
            check(len(part) == 300 and part.trade_date.nunique() == 300,
                  f"{symbol}/{scenario} paired cohort")
    audit = json.loads((output / "price_basis_audit.json").read_text(encoding="utf-8"))
    check(audit["official_close_exact_fraction"] == 1.0, "primary close exact")
    check(audit["sealed_reference_rows_loaded"] == 0,
          "official audit read is filtered before sealed boundary")
    check(not audit["sealed_test_materialized_or_scored"], "audit sealed false")
    decision = json.loads((output / "decision.json").read_text(encoding="utf-8"))
    check(not decision["sealed_test_scored"] and not decision["model_promoted"],
          "no sealed score or promotion")
    write_json(output / "verification.json", {
        "passed": True, "check_count": len(checks), "checks": checks,
        "maximum_control_replay_error": error, "sealed_test_scored": False,
        "audit_source_sha256": sha256(Path(__file__))})
    print(f"{len(checks)} V3.4 checks passed; control replay error={error:.3g}")


if __name__ == "__main__":
    main()
