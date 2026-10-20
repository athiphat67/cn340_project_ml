"""Task 3 v8 round v8.3 (H1, cutoff B): does the S50 futures move after the stock close (16:45 -> 16:55) help?

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions8.pipeline.v83 --run-id v8-v83-YYYYMMDD-a [--segments select]

Card: docs/06_EXPERIMENTS.md v8.3. Candidate = the current model (N0-OLS at Δ = 30) plus `fut_post`, one slope shared
by both stocks; sensitivity = one slope per stock. Same walk-forward, purge, daily refit and lambda rule (K20) as R0.
The candidate trains only on rows where `fut_post` exists (S6 starts 2019-01-02, so no warm-up rows); the comparator
is the current model exactly as R0 fits it, scored on the same rows. Origins stop at 2026-09-03; the test is never read.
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
from src.task3.versions8.pipeline import linear, load, r0

DELTA = 30                                   # R0 choice (run v8-r0-20261020-b)
POOLED = linear.FEATS + ["fut_post"]
PER_STOCK = linear.FEATS + [f"fut_post_{s}" for s in load.cfg()["symbols"]]
EXPORT_END = pd.Timestamp("2026-08-28")      # last S6 day; origins after it must have no fut_post (L09)


def add_fut_post(panel: linear.Panel) -> linear.Panel:
    d = load.ROOT / load.cfg()["store"]
    parts = []
    for s in load.cfg()["symbols"]:
        f = pd.read_parquet(d / f"features_B_{s}.parquet")[["fut_post"]]
        f.index = pd.to_datetime(f.index)
        parts.append(f.assign(stock=s, date=f.index).reset_index(drop=True))
    rows = panel.rows.merge(pd.concat(parts), on=["stock", "date"], how="left")
    fut = load.load_futures_daily(DELTA)
    rows["near_quarter_expiry"] = rows["date"].map(dict(zip(pd.to_datetime(fut["trade_date"]), fut["near_quarter_expiry"]))).fillna(False)
    assert rows.loc[rows["date"] > EXPORT_END, "fut_post"].isna().all(), "fut_post after the S6 export end"
    for s in load.cfg()["symbols"]:
        rows[f"fut_post_{s}"] = rows["fut_post"] * (rows["stock"] == s)
    rows["ok_b"] = rows["ok_y"] & rows["fut_post"].notna()
    return linear.Panel(rows, panel.calendar, panel.returns)


def hac_coef(m: linear.OlsModel, train: pd.DataFrame, lag: int = ev.HAC_LAG, prefix: str = "fut_post") -> dict:
    """Raw-unit slope of every `prefix` column with a Newey-West SE on day-summed scores (both stocks share a day)."""
    x = linear._design(train, m.mu, m.sd, m.stocks)
    e = train["y"].to_numpy() - x @ m.beta
    g = pd.DataFrame(x * e[:, None]).groupby(train["date"].to_numpy()).sum().to_numpy()
    s = g.T @ g
    for k in range(1, lag + 1):
        c = g[k:].T @ g[:-k]
        s += (1 - k / (lag + 1)) * (c + c.T)
    xtx_inv = np.linalg.inv(x.T @ x)
    se = np.sqrt(np.diag(xtx_inv @ s @ xtx_inv))
    out = {}
    for i, f in enumerate(m.feats):
        if f.startswith(prefix):
            b, sb = m.beta[i] / m.sd[f], se[i] / m.sd[f]
            out[f] = {"slope": float(b), "se": float(sb), "ci95": [float(b - 1.96 * sb), float(b + 1.96 * sb)], "train_rows": len(train)}
    return out


def slope_path(models: dict, feats: list[str], lo: str, hi: str, prefix: str = "fut_post") -> dict:
    """Raw-unit `prefix` slopes of the daily refits whose origin is in [lo, hi]."""
    out = {}
    for f in [c for c in feats if c.startswith(prefix)]:
        v = np.array([m.beta[m.feats.index(f)] / m.sd[f] for d, m in models.items() if pd.Timestamp(lo) <= d <= pd.Timestamp(hi)])
        if len(v):
            out[f] = {"refits": len(v), "min": float(v.min()), "median": float(np.median(v)), "max": float(v.max()), "share_positive": float((v > 0).mean())}
    return out


def run(run_id: str, out_root: Path, segments: tuple[str, ...]) -> dict:
    t0 = time.time()
    panel = add_fut_post(linear.load_panel(DELTA))
    rows = panel.rows
    cur, _, _ = linear.n0_ols(panel, r0.EVAL_FROM)
    cand, cand_models, cand_lam = linear.n0_ols(panel, r0.EVAL_FROM, feats=POOLED, ok="ok_b")
    sens, sens_models, _ = linear.n0_ols(panel, r0.EVAL_FROM, feats=PER_STOCK, ok="ok_b")

    df = cur.merge(cand[["stock", "date", "y_hat"]].rename(columns={"y_hat": "y_hat_cand"}), on=["stock", "date"])
    df = df.merge(sens[["stock", "date", "y_hat"]].rename(columns={"y_hat": "y_hat_sens"}), on=["stock", "date"])
    tiers = rows[rows["ok_y"]].copy()
    tiers["tier"] = r0._tercile_label(tiers)
    df = df.merge(tiers[["stock", "date", "tier", "near_quarter_expiry", "fut_post"]], on=["stock", "date"])
    df["B0+XD"] = df["C"] - df["D_next"]
    df["N0-OLS"] = ev.price_forecast(df["C"], df["D_next"], df["y_hat"])
    df["N0 + fut_post"] = ev.price_forecast(df["C"], df["D_next"], df["y_hat_cand"])
    df["N0 + fut_post per stock"] = ev.price_forecast(df["C"], df["D_next"], df["y_hat_sens"])
    cols = {m: m for m in ("B0+XD", "N0-OLS", "N0 + fut_post", "N0 + fut_post per stock")}

    metrics = {"lambda_candidate": pd.Series({d: l for d, l in cand_lam.items()}).value_counts(normalize=True).sort_index().to_dict(),
               "price": {}, "near_quarter_expiry": {}, "slope_path": {}, "slope_last_refit": {}, "corr_fut_post_y": {}}
    for seg in segments:
        sp = df[df["segment"] == seg].reset_index(drop=True)
        lo, hi = sp["date"].min(), sp["date"].max()
        metrics["price"][seg] = r0.price_metrics(sp, cols, "N0-OLS")
        metrics["corr_fut_post_y"][seg] = {s: float(g["fut_post"].corr(g["y"])) for s, g in sp.groupby("stock")}
        for flag, g in sp.groupby("near_quarter_expiry"):
            g = g.reset_index(drop=True)
            e = {m: g["C_next"] - g[m] for m in ("N0-OLS", "N0 + fut_post")}
            cbar = {s: float(g.loc[g["stock"] == s, "C"].mean()) for s in g["stock"].unique()}
            metrics["near_quarter_expiry"].setdefault(seg, {})[str(bool(flag))] = {
                "rows": len(g), "skill_pooled_vs_N0-OLS": ev.pooled_skill(
                    {s: e["N0 + fut_post"][g["stock"] == s].to_numpy() for s in cbar}, {s: e["N0-OLS"][g["stock"] == s].to_numpy() for s in cbar}, cbar)}
        metrics["slope_path"][seg] = {"pooled": slope_path(cand_models, POOLED, lo, hi), "per_stock": slope_path(sens_models, PER_STOCK, lo, hi)}
        last = max(d for d in cand_models if d <= hi)
        train = rows[rows["ok_b"] & (rows["label_date"] <= linear.cut_date(panel.calendar, last))]
        metrics["slope_last_refit"][seg] = {"origin": str(last.date()), "pooled": hac_coef(cand_models[last], train),
                                            "per_stock": hac_coef(sens_models[last], train)}

    out = out_root / run_id
    out.mkdir(parents=True, exist_ok=True)
    keep = ["stock", "date", "segment", "C", "D_next", "C_next", "y", "fut_post", "near_quarter_expiry", "y_hat", "y_hat_cand", "y_hat_sens", *cols]
    df[df["segment"].isin(segments)][keep].to_parquet(out / "predictions_price.parquet", index=False)
    (out / "metrics.json").write_text(json.dumps(metrics, indent=1, default=str))
    spec = {"round": "v8.3", "delta": DELTA, "feats_candidate": POOLED, "feats_sensitivity": PER_STOCK, "comparator": "N0-OLS (R0)",
            "eval_from": str(r0.EVAL_FROM.date()), "lambdas": list(linear.LAMBDAS), "purge": linear.splits.PURGE,
            "min_train_rows": linear.MIN_TRAIN_ROWS, "min_lambda_rows": linear.MIN_LAMBDA_ROWS, "bootstrap": [ev.BOOT_BLOCK, ev.BOOT_DRAWS, ev.BOOT_SEED]}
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
