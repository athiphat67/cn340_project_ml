"""Paired V3.4 inference plus corrected train/validation decomposition."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..minute_research.data import write_json
from ..v2.statistics import classification_metrics, holm_adjust, moving_block_bootstrap_difference


KEYS = ["symbol", "fold", "trade_date", "target"]


def build(config: dict, output: Path) -> None:
    oof = pd.read_csv(output / "oof_predictions.csv", parse_dates=["trade_date"])
    metric_rows, fold_rows = [], []
    for (symbol, scenario), part in oof.groupby(["symbol", "scenario"]):
        metric_rows.append({"symbol": symbol, "scenario": scenario, "rows": len(part),
                            **classification_metrics(part.target, part.probability_odd,
                                                     threshold=part.threshold)})
        for fold, group in part.groupby("fold"):
            fold_rows.append({"symbol": symbol, "scenario": scenario, "fold": fold,
                              **classification_metrics(group.target, group.probability_odd,
                                                       threshold=group.threshold)})
    metrics, folds = pd.DataFrame(metric_rows), pd.DataFrame(fold_rows)
    comparisons = []
    for symbol in config["primary_symbols"]:
        baseline = oof.loc[(oof.symbol == symbol) & (oof.scenario == "control")].sort_values("trade_date")
        for candidate in [*config["policy_order"][1:], "history_gate"]:
            challenger = oof.loc[(oof.symbol == symbol) & (oof.scenario == candidate)].sort_values("trade_date")
            if len(challenger) != 300 or not challenger[KEYS].reset_index(drop=True).equals(
                    baseline[KEYS].reset_index(drop=True)):
                raise ValueError("V3.4 paired cohort mismatch")
            paired = challenger.merge(baseline, on=KEYS, suffixes=("_candidate", "_control"),
                                      validate="one_to_one")
            for metric in ["accuracy", "balanced_accuracy"]:
                result = moving_block_bootstrap_difference(
                    paired.target.to_numpy(), paired.probability_odd_candidate.to_numpy(),
                    paired.probability_odd_control.to_numpy(),
                    candidate_threshold=paired.threshold_candidate.to_numpy(),
                    baseline_threshold=paired.threshold_control.to_numpy(), metric=metric,
                    repeats=config["bootstrap_repeats"], block_rows=config["bootstrap_block_rows"],
                    random_seed=config["seed"])
                delta = (folds.loc[(folds.symbol == symbol) & (folds.scenario == candidate)].set_index("fold")[metric]
                         - folds.loc[(folds.symbol == symbol) & (folds.scenario == "control")].set_index("fold")[metric])
                comparisons.append({"symbol": symbol, "candidate": candidate,
                                    "baseline": "frozen_v3_control", "metric": metric,
                                    "positive_folds": int((delta > 0).sum()), **result})
    comparisons = pd.DataFrame(comparisons)
    comparisons["p_holm_all"] = holm_adjust(comparisons.p_value_one_sided.to_numpy())
    metrics.to_csv(output / "metrics.csv", index=False)
    folds.to_csv(output / "fold_metrics.csv", index=False)
    comparisons.to_csv(output / "paired_comparisons.csv", index=False)

    groups = pd.read_csv(output / "train_group_diagnostics.csv")
    inner = pd.read_csv(output / "inner_history_ablation.csv")
    control_inner = inner.loc[inner.policy == "control"].groupby(
        ["symbol", "fold"], as_index=False).balanced_accuracy.mean().rename(
            columns={"balanced_accuracy": "chronological_inner_ba"})
    train_group = groups.pivot_table(index=["symbol", "fold"], columns="group",
                                     values="balanced_accuracy").reset_index().rename(
        columns={"target": "target_in_sample_ba", "auxiliary": "auxiliary_in_sample_ba"})
    outer_control = folds.loc[folds.scenario == "control", ["symbol", "fold", "balanced_accuracy"]].rename(
        columns={"balanced_accuracy": "outer_ba"})
    diagnosis = train_group.merge(control_inner, on=["symbol", "fold"]).merge(
        outer_control, on=["symbol", "fold"])
    diagnosis["target_in_sample_minus_inner"] = (
        diagnosis.target_in_sample_ba - diagnosis.chronological_inner_ba)
    diagnosis.to_csv(output / "diagnostic_decomposition.csv", index=False)

    primary = metrics.loc[metrics.scenario == "history_gate"].set_index("symbol")
    gate_pairs = comparisons.loc[(comparisons.candidate == "history_gate")
                                 & (comparisons.metric == "balanced_accuracy")].set_index("symbol")
    better = bool((gate_pairs.difference >= config["minimum_paired_ba_gain"]).all()
                  and (gate_pairs.ci_lower_95 > 0).all()
                  and (gate_pairs.positive_folds >= config["minimum_positive_folds"]).all()
                  and (gate_pairs.p_holm_all <= config["maximum_holm_p"]).all())
    decision = {"status": "PASS" if better else "NO_GO_V34",
                "accuracy_80_reached_both_symbols": bool((primary.accuracy >= .80).all()),
                "history_gate_statistically_better_both_symbols": better,
                "sealed_test_scored": False, "model_promoted": False,
                "recommended_model": "history_gate" if better else "frozen_v3"}
    write_json(output / "decision.json", decision)
    lines = ["# Task 1 V3.4 adaptive-history experiment", "",
             "The exact V3 data, features, fold-specific scenario/model, dates, and threshold are frozen. Only training history policy changes.", "",
             "| Symbol | Policy | Accuracy | Balanced accuracy | AUC | Brier |",
             "|---|---|---:|---:|---:|---:|"]
    for row in metrics.itertuples():
        lines.append(f"| {row.symbol} | {row.scenario} | {row.accuracy:.2%} | {row.balanced_accuracy:.2%} | {row.roc_auc:.4f} | {row.brier_score:.4f} |")
    lines += ["", "## Corrected diagnostic", "",
              "Target-symbol and auxiliary in-sample scores are reported separately. Chronological inner and outer scores are not labeled as a pure learning curve because recency, regime, and model selection remain coupled.", "",
              "## Decision", "", f"**{decision['status']}**. Recommended model: **{decision['recommended_model']}**.",
              "The sealed Test was not scored and no model was promoted."]
    (output / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    thai = ["# ผล Task 1 V3.4: อายุข้อมูลและ Time Decay", "",
            "รอบนี้ตรึงข้อมูล Feature โมเดล scenario วันประเมินและ threshold ของ V3 แล้วเปลี่ยนเฉพาะวิธีเลือกอายุข้อมูลฝึก", "",
            "| หุ้น | V3 control | Rolling 120 | Rolling 250 | Rolling 500 | Decay 120 | Decay 250 | History gate |",
            "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for symbol in config["primary_symbols"]:
        v = metrics.loc[metrics.symbol == symbol].set_index("scenario")
        thai.append(f"| {symbol} | {v.loc['control'].accuracy:.2%} | {v.loc['rolling_120'].accuracy:.2%} | {v.loc['rolling_250'].accuracy:.2%} | {v.loc['rolling_500'].accuracy:.2%} | {v.loc['decay_120'].accuracy:.2%} | {v.loc['decay_250'].accuracy:.2%} | {v.loc['history_gate'].accuracy:.2%} |")
    thai += ["", "History gate เลือกนโยบายจาก inner chronological folds เท่านั้น ผล diagnosis ใหม่แยกคะแนนหุ้นเป้าหมายออกจากหุ้นช่วย และไม่ตีความช่องว่างเดิมว่าเป็น overfit ล้วน", "",
             f"สถานะ **{decision['status']}**; โมเดลแนะนำคือ **{decision['recommended_model']}** และ sealed Test ยังไม่ถูกเปิด"]
    (output / "RESULTS_TH.md").write_text("\n".join(thai) + "\n", encoding="utf-8")
