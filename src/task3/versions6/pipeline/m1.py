"""Task 3 v6 M1: labels, inner splits, B0 and the v5.3 comparators, scored by the D7 rules.

No model is trained. The sealed partition is refused. Run:

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions6.pipeline.m1 \
        --config src/task3/versions6/configs/m1.yaml --run-id v6-m1-YYYYMMDD-a
"""

from __future__ import annotations

import argparse
import json
from datetime import time
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
import yaml

from src.task3.versions6.pipeline.images import eligible_bars
from src.task3.versions6.pipeline.m0 import _digest, _read_development, load_population

KEYS = ["symbol", "origin", "target", "fold"]


def last_close_at_cutoff(bars: pd.DataFrame, origins: Sequence, cutoff: time) -> pd.Series:
    """L_t: close of the last complete 1m bar ending at or before the cutoff (v5.3 protocol §2)."""
    by_day = {day: rows for day, rows in bars.groupby("trade_date", sort=False)}
    values = {}
    for origin in origins:
        rows = eligible_bars(by_day[origin], cutoff).sort_values("timestamp")
        values[origin] = float(rows["close"].astype(float).iloc[-1])
    return pd.Series(values)


def build_labels(bars: pd.DataFrame, daily: pd.DataFrame, population: pd.DataFrame,
                 symbol: str, cutoff: time) -> pd.DataFrame:
    """One row per origin: L_t, C_n(t) and y = log(C_n(t) / L_t). Fold 0 = train-only day."""
    close = daily.loc[daily["symbol"] == symbol].set_index("trade_date")["close"].astype(float)
    labels = population[["origin", "target", "validation_fold"]].rename(columns={"validation_fold": "fold"})
    labels["symbol"] = symbol
    labels["last_close"] = labels["origin"].map(last_close_at_cutoff(bars, population["origin"], cutoff))
    labels["target_close"] = labels["target"].map(close)
    if labels[["last_close", "target_close"]].isna().any().any():
        raise ValueError(f"{symbol}: missing last_close or target close")
    labels["y"] = np.log(labels["target_close"] / labels["last_close"])
    return labels[KEYS[:1] + ["origin", "target", "fold", "last_close", "target_close", "y"]]


def inner_split(train_dates: Sequence[str], val_share: float, gap: int) -> dict[str, list[str]]:
    """D8: last val_share of a fold's train (by time) is inner-val; `gap` sessions before it are dropped."""
    n_val = int(round(len(train_dates) * val_share))
    cut = len(train_dates) - n_val
    return {"inner_train": list(train_dates[:cut - gap]), "gap": list(train_dates[cut - gap:cut]),
            "inner_val": list(train_dates[cut:])}


def error_stats(error: np.ndarray) -> dict[str, float]:
    abs_error = np.abs(error)
    return {"rows": int(len(error)), "rmse": float(np.sqrt(np.mean(error ** 2))),
            "mae": float(abs_error.mean()), "median_ae": float(np.median(abs_error)),
            "p95_ae": float(np.quantile(abs_error, 0.95)), "mean_signed_error": float(error.mean())}


def score(frame: pd.DataFrame, pred: str = "predicted") -> dict[str, Any]:
    """Pooled and per-fold price errors in THB (D7: pooled row-level, never a mean of fold RMSEs)."""
    error = (frame[pred] - frame["target_close"]).to_numpy(dtype=float)
    if not np.isfinite(error).all():
        raise ValueError("non-finite prediction is a technical failure (D7)")
    folds = {int(f): error_stats(error[(frame["fold"] == f).to_numpy()]) for f in sorted(frame["fold"].unique())}
    return {"pooled": error_stats(error), "folds": folds}


def evaluate_gates(candidates: Sequence[Mapping[str, Any]], comparator: Mapping[str, Any],
                   cfg: Mapping[str, float]) -> dict[str, Any]:
    """D7 criteria 1-5 for one symbol. `candidates` = score() of each seed; one entry = deterministic model."""
    ref_p, ref_f = comparator["pooled"], comparator["folds"]
    rmse = np.array([c["pooled"]["rmse"] for c in candidates])
    mae = np.array([c["pooled"]["mae"] for c in candidates])
    fold_rmse = {f: np.mean([c["folds"][f]["rmse"] for c in candidates]) for f in ref_f}
    ratio = {f: fold_rmse[f] / ref_f[f]["rmse"] - 1 for f in ref_f}
    gates = {
        "1_pooled_rmse_below": bool(rmse.mean() < ref_p["rmse"]),
        "2_fold_wins": bool(sum(r < 0 for r in ratio.values()) >= cfg["min_fold_wins"]),
        "3_no_fold_much_worse": bool(max(ratio.values()) <= cfg["max_fold_regression"]),
        "4_mae_within_limit": bool(mae.mean() <= ref_p["mae"] * (1 + cfg["max_mae_regression"])),
        "5_every_seed_below": bool((rmse < ref_p["rmse"]).all()),
    }
    return {"pass": all(gates.values()), "gates": gates, "rmse_mean": float(rmse.mean()),
            "rmse_skill": float(1 - rmse.mean() / ref_p["rmse"]),
            "fold_rmse_ratio_minus_1": {int(f): float(v) for f, v in ratio.items()}}


def load_comparators(config: dict[str, Any], labels: pd.DataFrame) -> pd.DataFrame:
    """v5.3 M4 predictions joined to the v6 labels; every row must agree with the v6 L_t and C_n(t)."""
    cmp_cfg = config["comparators"]
    raw = pd.read_parquet(cmp_cfg["v53_predictions"])
    raw = raw.rename(columns={"origin_trade_date": "origin", "target_trade_date": "target", "fold_id": "fold"})
    for column in ("origin", "target"):
        raw[column] = pd.to_datetime(raw[column]).dt.date
    merged = raw.merge(labels, on=KEYS, how="left", validate="many_to_one")
    if merged["last_close"].isna().any():
        raise ValueError("v5.3 prediction rows not found in the v6 labels")
    if not (np.isclose(merged["cutoff_price"], merged["last_close"]).all()
            and np.isclose(merged["actual_close"], merged["target_close"]).all()):
        raise ValueError("v5.3 cutoff_price / actual_close disagree with the v6 labels")
    return merged.rename(columns={"predicted_close": "predicted"})


def run(config_path: Path, run_id: str) -> dict[str, Any]:
    config = yaml.safe_load(config_path.read_text())
    out = Path(config["artifacts"]["root"]) / run_id / "m1"
    if out.exists():
        raise FileExistsError(f"run output already exists: {out}")
    cutoff = time.fromisoformat(config["label"]["cutoff"])
    population = load_population(config)
    root = Path(config["data"]["snapshot_root"])
    daily = _read_development(root / "official_daily.parquet")
    labels = pd.concat([
        build_labels(_read_development(root / f"intraday_{s}.parquet"), daily, population, s, cutoff)
        for s in config["symbols"]], ignore_index=True)

    folds = json.loads(Path(config["population"]["fold_manifest"]).read_text())["folds"]
    splits = {}
    for fold in folds:
        parts = inner_split(fold["train_dates"], config["inner_split"]["val_share"],
                            config["inner_split"]["gap_sessions"])
        splits[fold["fold_id"]] = {**{k: len(v) for k, v in parts.items()},
                                   "inner_val_first": parts["inner_val"][0], "gap_date": parts["gap"][0],
                                   "outer_validation": len(fold["validation_dates"]),
                                   "inner_train_sha256": _digest(parts["inner_train"]),
                                   "inner_val_sha256": _digest(parts["inner_val"])}

    comparators = load_comparators(config, labels)
    oof = comparators[comparators["model"] == config["comparators"]["b0_model"]]
    b0 = oof.assign(predicted=oof["last_close"])  # B0 from the v6 L_t, not from the v5.3 file
    validation = labels[labels["fold"] > 0]
    gate_cfg = config["gates"]

    summary: dict[str, Any] = {"run_id": run_id, "population": {"sessions": len(population)},
                               "inner_splits": splits, "symbols": {}}
    out.mkdir(parents=True)
    labels.to_parquet(out / "labels.parquet", index=False)
    for symbol in config["symbols"]:
        sym_labels, sym_val = labels[labels["symbol"] == symbol], validation[validation["symbol"] == symbol]
        b0_score = score(b0[b0["symbol"] == symbol].assign(predicted=lambda x: x["last_close"]))
        v53_b0 = comparators[(comparators["symbol"] == symbol) & (comparators["model"] == "B0_NO_CHANGE")]
        v53 = {}
        for (track, model), rows in comparators[comparators["symbol"] == symbol].groupby(["track", "model"]):
            if track not in config["comparators"]["candidate_tracks"]:
                continue
            s = score(rows)
            v53[model] = {"score": s, "vs_b0": evaluate_gates([s], b0_score, gate_cfg)}
        y = sym_labels["y"].to_numpy()
        hl = config["label"]["hl_gauss_range"]
        summary["symbols"][symbol] = {
            "origins": len(sym_labels), "oof_rows": len(sym_val),
            "b0": b0_score,
            "b0_equals_v53_b0": bool(np.isclose(v53_b0["predicted"], v53_b0["last_close"]).all()),
            "label_y": {"mean": float(y.mean()), "std": float(y.std()), "min": float(y.min()),
                        "max": float(y.max()), "share_exactly_zero": float((y == 0).mean()),
                        "share_beyond_hl_range": float((np.abs(y) > hl).mean())},
            "v53_candidates": v53,
            "v53_candidates_passing_d7_vs_b0": sorted(m for m, r in v53.items() if r["vs_b0"]["pass"]),
        }
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.config, args.run_id), indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
