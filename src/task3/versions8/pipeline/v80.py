"""Task 3 v8 round v8.0 (H2, cutoff A): does the side of the book the official close sits on help?

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions8.pipeline.v80 --run-id v8-v80-YYYYMMDD-a [--segments select]

Card: docs/06_EXPERIMENTS.md v8.0. `close_side` = +1 when the close equals the bid left after the closing auction,
-1 at the offer (S5, 2021-01-04 on; known at cutoff A per L08). Candidate = N0-OLS at Δ = 30 plus `close_side`, one
slope for both stocks; comparator = N0-OLS fitted on the same rows (2021 on) so both see the same window. The
parameter-free comparator is the mid price `(bid + offer) / 2 - D`. R0's N0-OLS (2017 on) is reported for reference.
Same walk-forward, purge, daily refit and lambda rule (K20) as R0. Origins stop at 2026-09-03; the test is never read.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time
from pathlib import Path

import numpy as np
import pandas as pd

from src.task3.versions8.pipeline import evaluate as ev
from src.task3.versions8.pipeline import linear, load, r0, v83

DELTA = 30                                   # R0 choice (run v8-r0-20261020-b)
CAND = linear.FEATS + ["close_side"]
REF = "N0-OLS same window"


def add_close_side(panel: linear.Panel) -> linear.Panel:
    """close_side from the feature store plus bid/offer for the mid price; checks the book is day t's own (card)."""
    d = load.ROOT / load.cfg()["store"]
    parts = []
    for s in load.cfg()["symbols"]:
        f = pd.read_parquet(d / f"features_A_{s}.parquet")[["close_side"]]
        f.index = pd.to_datetime(f.index)
        ss = load.load_setsmart(s)
        ss = ss.set_index(pd.to_datetime(ss["trade_date"]))[["close", "bid", "offer"]].rename(columns={"close": "ss_close"})
        parts.append(f.join(ss).assign(stock=s, date=f.index).reset_index(drop=True))
    rows = panel.rows.merge(pd.concat(parts), on=["stock", "date"], how="left")
    have = rows["ok_y"] & rows["close_side"].notna()
    r = rows[have]
    # the book is day t's: its close is C_t on every row, and C_t is one of bid/offer on every row
    assert np.allclose(r["ss_close"], r["C"]), "SETSMART close differs from the official close"
    assert (np.isclose(r["C"], r["bid"]) | np.isclose(r["C"], r["offer"])).all(), "close is not at bid or offer"
    assert r["close_side"].isin([-1.0, 1.0]).all()
    rows["ok_a"] = have
    return linear.Panel(rows, panel.calendar, panel.returns)


def describe(rows: pd.DataFrame) -> dict:
    """Card step 1: mean y by side on select origins 2021-2022 (basis points)."""
    g = rows[rows["ok_a"] & (rows["segment"] == "select")]
    out = {}
    for s, h in g.groupby("stock"):
        t = h.groupby("close_side")["y"].agg(["count", "mean", "std"])
        out[s] = {str(int(k)): {"rows": int(v["count"]), "mean_bp": float(v["mean"] * 1e4), "se_bp": float(v["std"] / np.sqrt(v["count"]) * 1e4)}
                  for k, v in t.iterrows()}
        out[s]["corr"] = float(h["close_side"].corr(h["y"]))
    return out


def run(run_id: str, out_root: Path, segments: tuple[str, ...]) -> dict:
    t0 = time.time()
    panel = add_close_side(linear.load_panel(DELTA))
    rows = panel.rows
    full, _, _ = linear.n0_ols(panel, r0.EVAL_FROM)
    same, _, _ = linear.n0_ols(panel, r0.EVAL_FROM, ok="ok_a")
    cand, cand_models, cand_lam = linear.n0_ols(panel, r0.EVAL_FROM, feats=CAND, ok="ok_a")

    df = full.merge(same[["stock", "date", "y_hat"]].rename(columns={"y_hat": "y_hat_same"}), on=["stock", "date"])
    df = df.merge(cand[["stock", "date", "y_hat"]].rename(columns={"y_hat": "y_hat_cand"}), on=["stock", "date"])
    tiers = rows[rows["ok_y"]].copy()
    tiers["tier"] = r0._tercile_label(tiers)
    df = df.merge(tiers[["stock", "date", "tier", "close_side", "bid", "offer"]], on=["stock", "date"])
    df["B0+XD"] = df["C"] - df["D_next"]
    df["N0-OLS"] = ev.price_forecast(df["C"], df["D_next"], df["y_hat"])
    df[REF] = ev.price_forecast(df["C"], df["D_next"], df["y_hat_same"])
    df["+ close_side"] = ev.price_forecast(df["C"], df["D_next"], df["y_hat_cand"])
    df["mid price"] = (df["bid"] + df["offer"]) / 2 - df["D_next"]
    cols = {m: m for m in ("B0+XD", "N0-OLS", REF, "+ close_side", "mid price")}

    metrics = {"describe_select_2021_2022": describe(rows),
               "lambda_candidate": pd.Series(cand_lam).value_counts(normalize=True).sort_index().to_dict(),
               "price": {}, "price_vs_B0+XD": {}, "slope_path": {}, "slope_last_refit": {}}
    for seg in segments:
        sp = df[df["segment"] == seg].reset_index(drop=True)
        lo, hi = sp["date"].min(), sp["date"].max()
        metrics["price"][seg] = r0.price_metrics(sp, cols, REF)
        metrics["price_vs_B0+XD"][seg] = r0.price_metrics(sp, cols, "B0+XD")
        metrics["slope_path"][seg] = v83.slope_path(cand_models, CAND, lo, hi, prefix="close_side")
        last = max(d for d in cand_models if d <= hi)
        train = rows[rows["ok_a"] & (rows["label_date"] <= linear.cut_date(panel.calendar, last))]
        metrics["slope_last_refit"][seg] = {"origin": str(last.date()), **v83.hac_coef(cand_models[last], train, prefix="close_side")}

    out = out_root / run_id
    out.mkdir(parents=True, exist_ok=True)
    keep = ["stock", "date", "segment", "C", "D_next", "C_next", "y", "close_side", "bid", "offer", "y_hat", "y_hat_same", "y_hat_cand", *cols]
    df[df["segment"].isin(segments)][keep].to_parquet(out / "predictions_price.parquet", index=False)
    (out / "metrics.json").write_text(json.dumps(metrics, indent=1, default=str))
    spec = {"round": "v8.0", "delta": DELTA, "feats_candidate": CAND, "comparator": REF + " (rows with close_side, 2021 on)",
            "parameter_free": "mid price", "eval_from": str(r0.EVAL_FROM.date()), "lambdas": list(linear.LAMBDAS),
            "purge": linear.splits.PURGE, "min_train_rows": linear.MIN_TRAIN_ROWS, "min_lambda_rows": linear.MIN_LAMBDA_ROWS,
            "bootstrap": [ev.BOOT_BLOCK, ev.BOOT_DRAWS, ev.BOOT_SEED]}
    store_manifest = json.loads((load.ROOT / load.cfg()["store"] / "manifest.json").read_text())
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=load.ROOT).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "src/task3/versions8"], capture_output=True, text=True, cwd=load.ROOT).stdout.strip()
    (out / "run_manifest.json").write_text(json.dumps({
        "run_id": run_id, "git_commit": commit, "code_dirty": bool(dirty), "segments": list(segments), "spec": spec,
        "spec_sha256": hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest(),
        "feature_store_code_sha256": store_manifest["code_sha256"], "seconds": round(time.time() - t0, 1)}, indent=1))
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--segments", nargs="+", default=list(r0.SEGMENTS), choices=r0.SEGMENTS)
    parser.add_argument("--out", type=Path, default=load.ROOT / "artifacts" / "task3" / "v8")
    args = parser.parse_args()
    run(args.run_id, args.out, tuple(args.segments))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
