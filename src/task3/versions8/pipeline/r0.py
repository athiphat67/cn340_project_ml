"""Task 3 v8 round R0: baselines and the first current model (docs/06_EXPERIMENTS.md, M2).

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions8.pipeline.r0 --run-id v8-r0-YYYYMMDD-a

1. Interval: log-HAR at each of {1, 5, 10, 15, 30} min, daily refit, on origins 2019-2022 only. Every interval is
   scored against the same target, the next day's y^2, with the QLIKE-type loss `y^2/vhat + log vhat` on rows all
   intervals share; the smallest mean loss wins (DECISIONS 2026-10-20). QLIKE on each interval's own target is
   reported but not used: it picks 1 min, whose target is the easiest to forecast because bid-ask bounce is persistent.
2. At that interval: B0, B0+XD, N0-OLS (lambda by K20, and lambda = 1 for reference), log-HAR daily and quarterly, GARCH(1,1).
3. Metrics per segment (select / confirm / reuse), per stock and pooled, plus robustness cuts (PROTOCOL §5).
Origins stop at 2026-09-03 by construction; the test segment is never read.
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
from src.task3.versions8.pipeline import linear, load

DELTAS = (1, 5, 10, 15, 30)                        # K13
EVAL_FROM = pd.Timestamp("2019-01-01")            # first scored origin; before it is warm-up (train only)
SEGMENTS = ("select", "confirm", "reuse")


# ---------------------------------------------------------------- interval choice

def choose_interval(panels: dict[int, linear.Panel]) -> tuple[int, pd.DataFrame]:
    """Mean loss against y^2 of log-HAR on the select segment, rows common to all intervals. Never looks past 2022-12-31."""
    runs = {}
    for d, panel in panels.items():
        rows = panel.rows
        dates = sorted(rows.loc[rows["ok_v"] & (rows["date"] >= EVAL_FROM) & (rows["segment"] == "select"), "date"].unique())
        har, _ = linear.log_har(panel, dates)
        runs[d] = har.merge(rows[["stock", "date", "y", "v", "segment"]], on=["stock", "date"])
    keys = [set(zip(r["stock"], r["date"])) for r in runs.values()]
    common = set.intersection(*keys)
    table = []
    for d, r in runs.items():
        r = r[[(s, t) in common for s, t in zip(r["stock"], r["date"])]]
        assert (r["segment"] == "select").all()
        table.append({"delta": d, "rows": len(r), "qlike_own_target": float(ev.qlike(r["v"], r["pred"]).mean()),
                      "loss_on_y2": float((r["y"] ** 2 / r["pred"] + np.log(r["pred"])).mean())})
    table = pd.DataFrame(table).set_index("delta")
    return int(table["loss_on_y2"].idxmin()), table


# ---------------------------------------------------------------- price layer

def _tercile_label(rows: pd.DataFrame) -> pd.Series:
    """Volatility tercile of day t from thresholds computed on earlier rows of the same stock only (5 rows back)."""
    out = pd.Series(index=rows.index, dtype=object)
    for _, g in rows.sort_values("date").groupby("stock"):
        lo = g["lrv_d"].expanding(min_periods=100).quantile(1 / 3).shift(linear.splits.PURGE)
        hi = g["lrv_d"].expanding(min_periods=100).quantile(2 / 3).shift(linear.splits.PURGE)
        out[g.index] = np.where(g["lrv_d"] < lo, "low", np.where(g["lrv_d"] < hi, "mid", "high"))
        out[g.index[lo.isna()]] = None
    return out


def price_metrics(df: pd.DataFrame, models: dict[str, str], ref: str) -> dict:
    """df: stock, date, C, D_next, C_next, y and one baht forecast column per model. `ref` is the comparator column."""
    stocks = sorted(df["stock"].unique())
    cbar = {s: float(df.loc[df["stock"] == s, "C"].mean()) for s in stocks}
    err = {m: df["C_next"] - df[col] for m, col in models.items()}
    w = df["stock"].map(cbar).to_numpy()
    out = {"rows": {s: int((df["stock"] == s).sum()) for s in stocks}, "cbar": cbar, "models": {}}
    for m, col in models.items():
        e_m, e_r = err[m], err[ref]
        r = {"rmse_baht": {s: ev.rmse(e_m[df["stock"] == s].to_numpy()) for s in stocks},
             "mae_baht": {s: float(e_m[df["stock"] == s].abs().mean()) for s in stocks},
             "skill_vs_" + ref: {s: ev.skill(e_m[df["stock"] == s].to_numpy(), e_r[df["stock"] == s].to_numpy()) for s in stocks},
             "skill_vs_" + ref + "_pooled": ev.pooled_skill({s: e_m[df["stock"] == s].to_numpy() for s in stocks},
                                                            {s: e_r[df["stock"] == s].to_numpy() for s in stocks}, cbar)}
        if m != ref:
            cw = ev.clark_west(e_r.to_numpy() / w, e_m.to_numpy() / w, df[models[ref]].to_numpy() / w, df[col].to_numpy() / w)
            r["clark_west_vs_" + ref] = cw
            # day-level gain in squared-error units, price-normalised: how concentrated is it?
            gain = pd.Series((e_r / w) ** 2 - (e_m / w) ** 2).groupby(df["date"].to_numpy()).sum()
            if gain.sum() > 0:
                r["gain_share_best_7_days"] = float(gain.nlargest(7).sum() / gain.sum())
            keep = gain.rank(ascending=False) > max(1, int(round(0.01 * len(gain))))
            keep_days = set(gain.index[keep])
            sel = df["date"].isin(keep_days)
            r["skill_pooled_without_top1pct_gain_days"] = ev.pooled_skill(
                {s: e_m[sel & (df["stock"] == s)].to_numpy() for s in stocks}, {s: e_r[sel & (df["stock"] == s)].to_numpy() for s in stocks}, cbar)
            piv_m = pd.DataFrame({"d": df["date"], "s": df["stock"], "e": e_m}).pivot(index="d", columns="s", values="e")
            piv_r = pd.DataFrame({"d": df["date"], "s": df["stock"], "e": e_r}).pivot(index="d", columns="s", values="e")
            r["skill_pooled_ci95"] = ev.bootstrap_skill_ci(piv_m.to_numpy(), piv_r.reindex(piv_m.index).to_numpy(), np.array([cbar[s] for s in piv_m.columns]))
            by_year = {}
            for yr, g in df.groupby(df["date"].dt.year):
                by_year[int(yr)] = ev.pooled_skill({s: err[m][g.index][g["stock"] == s].to_numpy() for s in stocks},
                                                   {s: err[ref][g.index][g["stock"] == s].to_numpy() for s in stocks}, cbar)
            r["skill_pooled_by_year"] = by_year
            by_tier = {}
            for tier, g in df.groupby("tier"):
                by_tier[tier] = ev.pooled_skill({s: err[m][g.index][g["stock"] == s].to_numpy() for s in stocks},
                                                {s: err[ref][g.index][g["stock"] == s].to_numpy() for s in stocks}, cbar)
            r["skill_pooled_by_volatility_tercile"] = by_tier
            xd = df["D_next"] > 0
            r["skill_pooled_xd_days"] = ev.pooled_skill({s: err[m][xd & (df["stock"] == s)].to_numpy() for s in stocks},
                                                        {s: err[ref][xd & (df["stock"] == s)].to_numpy() for s in stocks}, cbar) if xd.any() else None
            r["share_forecast_differs_half_tick_from_" + ref] = ev.tick_share(df[col].to_numpy(), df[models[ref]].to_numpy(), df["C"].to_numpy())
        if "y_hat" in df and m.startswith("N0"):
            yh = df["y_hat"] if m == "N0-OLS" else df["pred"]
            r["mincer_zarnowitz_y"] = ev.mincer_zarnowitz(df["y"].to_numpy(), yh.to_numpy())
            r["direction_hit"] = ev.direction_hit(df["C"].to_numpy(), df["C_next"].to_numpy(), df[col].to_numpy())
        out["models"][m] = r
    return out


# ---------------------------------------------------------------- variance layer

def variance_metrics(df: pd.DataFrame, cols: dict[str, str], ref: str) -> dict:
    out = {"rows": len(df), "models": {}}
    base_loss = ev.qlike(df["v"].to_numpy(), df[cols[ref]].to_numpy())
    for m, col in cols.items():
        loss = ev.qlike(df["v"].to_numpy(), df[col].to_numpy())
        mz = ev.mincer_zarnowitz(np.log(df["v"].to_numpy()), np.log(df[col].to_numpy()))
        r = {"qlike_mean": float(loss.mean()), "qlike_by_stock": {s: float(loss[(df["stock"] == s).to_numpy()].mean()) for s in sorted(df["stock"].unique())},
             "mse_v": float(np.mean((df["v"] - df[col]) ** 2)), "mz_log_v": mz,
             "mean_bias_ratio": float(df[col].mean() / df["v"].mean())}
        if m != ref:
            r["dm_vs_" + ref] = ev.diebold_mariano(loss, base_loss)
        out["models"][m] = r
    return out


# ---------------------------------------------------------------- run

def run(run_id: str, out_root: Path) -> dict:
    t0 = time.time()
    panels = {d: linear.load_panel(d) for d in DELTAS}
    d_star, interval_table = choose_interval(panels)
    panel = panels[d_star]
    rows = panel.rows

    ols, ols_models, lam_by_date = linear.n0_ols(panel, EVAL_FROM)
    tiers = rows[rows["ok_y"]].copy()                   # thresholds see the warm-up rows too, as the training window does
    tiers["tier"] = _tercile_label(tiers)
    ols = ols.merge(tiers[["stock", "date", "tier"]], on=["stock", "date"])
    ols["B0"] = ols["C"]
    ols["B0+XD"] = ols["C"] - ols["D_next"]
    ols["N0-OLS"] = ev.price_forecast(ols["C"], ols["D_next"], ols["y_hat"])
    ols["N0-OLS lambda=1"] = ev.price_forecast(ols["C"], ols["D_next"], ols["pred"])

    dates_v = sorted(rows.loc[rows["ok_v"] & (rows["date"] >= EVAL_FROM), "date"].unique())
    har_d, _ = linear.log_har(panel, dates_v, "D")
    har_q, _ = linear.log_har(panel, dates_v, "Q")
    garch = linear.garch_forecasts(panel)
    var = rows.loc[rows["ok_v"] & (rows["date"] >= EVAL_FROM), ["stock", "date", "y", "v", "segment"]]
    for name, f in (("log-HAR daily", har_d), ("log-HAR quarterly", har_q), ("GARCH(1,1)", garch)):
        var = var.merge(f.rename(columns={"pred": name}), on=["stock", "date"])

    metrics = {"interval_choice": {"chosen_delta": d_star, "table": interval_table.reset_index().to_dict("records")},
               "lambda": {"share_by_value": pd.Series(lam_by_date).value_counts(normalize=True).sort_index().to_dict()},
               "price": {}, "variance": {}}
    price_cols = {"B0": "B0", "B0+XD": "B0+XD", "N0-OLS": "N0-OLS", "N0-OLS lambda=1": "N0-OLS lambda=1"}
    var_cols = {"log-HAR daily": "log-HAR daily", "log-HAR quarterly": "log-HAR quarterly", "GARCH(1,1)": "GARCH(1,1)"}
    for seg in SEGMENTS:
        sp = ols[ols["segment"] == seg].reset_index(drop=True)
        metrics["price"][seg] = price_metrics(sp, price_cols, "B0+XD")
        metrics["price"][seg + " vs B0"] = price_metrics(sp, price_cols, "B0")
        metrics["variance"][seg] = variance_metrics(var[var["segment"] == seg].reset_index(drop=True), var_cols, "log-HAR daily")

    out = out_root / run_id
    out.mkdir(parents=True, exist_ok=True)
    keep = ["stock", "date", "segment", "C", "D_next", "C_next", "y", "pred", "lam", "y_hat", "B0", "B0+XD", "N0-OLS", "N0-OLS lambda=1"]
    ols[keep].to_parquet(out / "predictions_price.parquet", index=False)
    var.to_parquet(out / "predictions_variance.parquet", index=False)
    (out / "metrics.json").write_text(json.dumps(metrics, indent=1, default=str))
    spec = {"deltas": list(DELTAS), "eval_from": str(EVAL_FROM.date()), "lambdas": list(linear.LAMBDAS), "purge": linear.splits.PURGE,
            "min_train_rows": linear.MIN_TRAIN_ROWS, "min_lambda_rows": linear.MIN_LAMBDA_ROWS, "bootstrap": [ev.BOOT_BLOCK, ev.BOOT_DRAWS, ev.BOOT_SEED],
            "chosen_delta": d_star}
    store_manifest = json.loads((load.ROOT / load.cfg()["store"] / "manifest.json").read_text())
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=load.ROOT).stdout.strip()
    (out / "run_manifest.json").write_text(json.dumps({
        "run_id": run_id, "git_commit": commit, "spec": spec, "spec_sha256": hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest(),
        "feature_store_code_sha256": store_manifest["code_sha256"], "feature_store_files": store_manifest["files"],
        "seconds": round(time.time() - t0, 1)}, indent=1))
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--out", type=Path, default=load.ROOT / "artifacts" / "task3" / "v8")
    args = parser.parse_args()
    m = run(args.run_id, args.out)
    print(json.dumps(m["interval_choice"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
