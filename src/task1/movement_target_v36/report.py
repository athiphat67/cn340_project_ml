"""Paired inference and reporting for V3.6 latent movement targets."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..minute_research.data import write_json
from ..v2.statistics import (
    classification_metrics, holm_adjust, moving_block_bootstrap_difference,
)


KEYS = ["symbol", "fold", "trade_date", "target"]


def build(config: dict, output: Path) -> None:
    oof = pd.read_csv(output / "oof_predictions.csv", parse_dates=["trade_date"])
    metric_rows, fold_rows = [], []
    for (symbol, scenario), part in oof.groupby(["symbol", "scenario"]):
        metric_rows.append({
            "symbol": symbol, "scenario": scenario, "rows": len(part),
            **classification_metrics(
                part.target, part.probability_odd, threshold=part.threshold),
        })
        for fold, group in part.groupby("fold"):
            fold_rows.append({
                "symbol": symbol, "scenario": scenario, "fold": fold,
                **classification_metrics(
                    group.target, group.probability_odd, threshold=group.threshold),
            })
    metrics, folds = pd.DataFrame(metric_rows), pd.DataFrame(fold_rows)
    comparisons = []
    for symbol in config["primary_symbols"]:
        control = oof.loc[(oof.symbol == symbol)
                          & (oof.scenario == "control")].sort_values("trade_date")
        for candidate in [*config["candidate_order"][1:], "movement_gate"]:
            challenger = oof.loc[(oof.symbol == symbol)
                                 & (oof.scenario == candidate)].sort_values("trade_date")
            if len(control) != 300 or not challenger[KEYS].reset_index(drop=True).equals(
                    control[KEYS].reset_index(drop=True)):
                raise ValueError("V3.6 paired cohort mismatch")
            paired = challenger.merge(
                control, on=KEYS, suffixes=("_candidate", "_control"),
                validate="one_to_one")
            for metric in ["accuracy", "balanced_accuracy"]:
                result = moving_block_bootstrap_difference(
                    paired.target.to_numpy(), paired.probability_odd_candidate.to_numpy(),
                    paired.probability_odd_control.to_numpy(),
                    candidate_threshold=paired.threshold_candidate.to_numpy(),
                    baseline_threshold=paired.threshold_control.to_numpy(), metric=metric,
                    repeats=config["bootstrap_repeats"],
                    block_rows=config["bootstrap_block_rows"],
                    random_seed=config["seed"])
                delta = (
                    folds.loc[(folds.symbol == symbol)
                              & (folds.scenario == candidate)].set_index("fold")[metric]
                    - folds.loc[(folds.symbol == symbol)
                                & (folds.scenario == "control")].set_index("fold")[metric])
                comparisons.append({
                    "symbol": symbol, "candidate": candidate,
                    "baseline": "frozen_v3_control", "metric": metric,
                    "positive_folds": int((delta > 0).sum()), **result,
                })
    comparisons = pd.DataFrame(comparisons)
    comparisons["p_holm_all"] = holm_adjust(
        comparisons.p_value_one_sided.to_numpy())
    metrics.to_csv(output / "metrics.csv", index=False)
    folds.to_csv(output / "fold_metrics.csv", index=False)
    comparisons.to_csv(output / "paired_comparisons.csv", index=False)

    primary = metrics.loc[metrics.scenario == "movement_gate"].set_index("symbol")
    gate = comparisons.loc[
        (comparisons.candidate == "movement_gate")
        & (comparisons.metric == "balanced_accuracy")].set_index("symbol")
    better = bool(
        (gate.difference >= config["minimum_paired_ba_gain"]).all()
        and (gate.ci_lower_95 > 0).all()
        and (gate.positive_folds >= config["minimum_positive_folds"]).all()
        and (gate.p_holm_all <= config["maximum_holm_p"]).all())
    decision = {
        "status": "PASS" if better else "NO_GO_V36",
        "accuracy_70_reached_both_symbols": bool((primary.accuracy >= .70).all()),
        "accuracy_80_reached_both_symbols": bool((primary.accuracy >= .80).all()),
        "movement_gate_statistically_better_both_symbols": better,
        "sealed_test_scored": False, "model_promoted": False,
        "recommended_model": "movement_gate" if better else "frozen_v3",
    }
    write_json(output / "decision.json", decision)
    lines = [
        "# Task 1 V3.6: latent closing-movement target", "",
        "The final odd/even target is unchanged. Multiclass models predict signed "
        "or absolute tick movement from 15:45 to the official close, then project "
        "class probabilities exactly back to final odd probability.", "",
        "| Symbol | Candidate | Accuracy | Balanced accuracy | AUC | Brier |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for row in metrics.itertuples():
        lines.append(
            f"| {row.symbol} | {row.scenario} | {row.accuracy:.2%} | "
            f"{row.balanced_accuracy:.2%} | {row.roc_auc:.4f} | {row.brier_score:.4f} |")
    lines += [
        "", "For movement class k and cutoff parity c, final odd probability is "
        "the sum of P(k) over classes satisfying c XOR (|k| mod 2) = 1. "
        "The movement gate uses chronological inner folds only.", "",
        f"Decision: **{decision['status']}**; recommended model: "
        f"**{decision['recommended_model']}**. The sealed Test was not scored.",
    ]
    (output / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    thai = [
        "# ผล Task 1 V3.6: เรียนรู้ระยะเคลื่อนที่ของราคาปิด", "",
        "Target สุดท้ายยังเป็น odd/even เหมือนเดิม แต่โมเดลทดลองทำนายจำนวน tick "
        "จาก 15:45 ถึงราคาปิดก่อน แล้วรวม probability ของคลาสที่ให้ parity ตรงกัน", "",
        "| หุ้น | วิธี | Accuracy | Balanced accuracy | AUC |",
        "|---|---|---:|---:|---:|",
    ]
    for row in metrics.itertuples():
        thai.append(
            f"| {row.symbol} | {row.scenario} | {row.accuracy:.2%} | "
            f"{row.balanced_accuracy:.2%} | {row.roc_auc:.4f} |")
    thai += [
        "", "movement_gate เลือกจาก inner walk-forward เท่านั้น และไม่เปิด sealed Test", "",
        f"สถานะ **{decision['status']}**; โมเดลแนะนำคือ "
        f"**{decision['recommended_model']}**",
    ]
    (output / "RESULTS_TH.md").write_text("\n".join(thai) + "\n", encoding="utf-8")
