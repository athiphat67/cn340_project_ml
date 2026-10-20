"""Task 3 v8 round v8.2a: two-stage CNN (H3, H4, H5, cutoff A). Card: docs/06_EXPERIMENTS.md v8.2a.

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions8.pipeline.v82a tune --run-id v8-v82a-YYYYMMDD-tune

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions8.pipeline.v82a confirm --run-id v8-v82a-YYYYMMDD-a [--dry-run]

`tune` (K16) searches stage A (training) -> B (architecture) -> C (input) and the raw control on select-segment origins
only, fitting once a year (K17). Each config is scored by the mean QLIKE of the 5-seed mean g on the same rows.
The runner refuses any scored origin after 2022-12-31 (L04).
`confirm` refits the two tuned configs each quarter from 2019 and runs stage 2 (OLS (a) current, (b) + s_har,
(c) + s_cnn, each with s x atc_jump and s x r_cc; GBM on (c) as a sensitivity). H3: CNN vs log-HAR QLIKE on confirm;
H4: spectrogram vs raw; H5: (c) vs (b).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time
from dataclasses import asdict, replace
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd

from src.task3.versions8.pipeline import cnn, linear, load, r0, v80, v83
from src.task3.versions8.pipeline import evaluate as ev

SEEDS = [0, 1, 2, 3, 4]
SELECT = ("2019-01-01", "2022-12-31")
WORKERS = 4
STAGE_A = [cnn.Config(lr=lr, wd=wd, dropout=do) for lr in (3e-4, 1e-3, 3e-3) for wd in (0.0, 1e-4, 1e-3) for do in (0.0, 0.2)]
STAGE_C_INPUTS = [(1, 32), (1, 64), (5, 8), (5, 12), (15, 4), (15, 6)]
G_FLAT = 0.01                          # stop rule: SD(g) < 1% of SD(log v) means the CNN learned nothing


def stage_b(best_a: cnn.Config) -> list[cnn.Config]:
    return [replace(best_a, depth=d, width=w, pool=p) for d in (1, 2, 3) for w in (8, 16, 32) for p in (1, 2)]


def stage_c(best_b: cnn.Config) -> list[cnn.Config]:
    return [replace(best_b, delta=d, window=w, days=n) for d, w in STAGE_C_INPUTS for n in (1, 5)]


def raw_control(best_a: cnn.Config) -> list[cnn.Config]:
    return [replace(best_a, kind="raw", delta=5, depth=d, width=w, pool=1) for d in (2, 3) for w in (16, 32)]


# ---------------------------------------------------------------- one config (runs in a worker)

_ROWS: tuple[pd.DataFrame, np.ndarray] | None = None


def _init(rows: pd.DataFrame, calendar: np.ndarray) -> None:
    global _ROWS
    cnn.torch_single_thread()
    _ROWS = (rows, calendar)


def _run_config(cfg: cnn.Config) -> tuple[cnn.Config, pd.DataFrame, list[dict], float]:
    rows, calendar = _ROWS
    t0 = time.time()
    inputs = cnn.build_inputs(cfg, load.cfg()["symbols"])
    starts = cnn.fit_dates(rows, *SELECT, "Y")
    preds, log = cnn.walk_forward(rows, calendar, inputs, cfg, starts, pd.Timestamp(SELECT[1]), SEEDS)
    assert preds["date"].max() <= pd.Timestamp(SELECT[1]), "tuning scored an origin after the select segment (L04)"
    return cfg, preds, log, time.time() - t0


def score(rows: pd.DataFrame, preds: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    """Metrics of the seed-mean g on the scored rows, plus per-seed QLIKE."""
    g = preds.groupby(["stock", "date"])["g"].agg(["mean", "std"]).reset_index().rename(columns={"mean": "g", "std": "g_sd_seed"})
    r = rows.merge(g, on=["stock", "date"])
    logv = np.log(r["v"].to_numpy())
    vhat = np.exp(r["h_har"] + r["g"]).to_numpy()
    loss, base = ev.qlike(r["v"], vhat), ev.qlike(r["v"], np.exp(r["h_har"]))
    per_seed = rows.merge(preds, on=["stock", "date"]).assign(l=lambda d: ev.qlike(d["v"], np.exp(d["h_har"] + d["g"]))).groupby("seed")["l"].mean()
    m = {"rows": len(r), "qlike": float(loss.mean()), "qlike_har": float(base.mean()),
         "qlike_by_stock": {s: float(loss[(r["stock"] == s).to_numpy()].mean()) for s in sorted(r["stock"].unique())},
         "qlike_seed_mean": float(per_seed.mean()), "qlike_seed_sd": float(per_seed.std()),
         "sd_g_over_sd_logv": float(r["g"].std() / logv.std()), "g_sd_between_seeds": float(r["g_sd_seed"].mean()),
         "mse_v": float(np.mean((r["v"] - vhat) ** 2)), "mse_v_har": float(np.mean((r["v"] - np.exp(r["h_har"])) ** 2)),
         "mz_log_v": ev.mincer_zarnowitz(logv, np.log(vhat)),
         "dm_vs_har": ev.diebold_mariano(pd.Series(loss).groupby(r["date"].to_numpy()).sum().to_numpy(),
                                         pd.Series(base).groupby(r["date"].to_numpy()).sum().to_numpy())}
    return m, r


def run_stage(name: str, cfgs: list[cnn.Config], rows: pd.DataFrame, calendar: np.ndarray, out: Path) -> pd.DataFrame:
    with get_context("spawn").Pool(WORKERS, initializer=_init, initargs=(rows, calendar)) as pool:
        results = pool.map(_run_config, cfgs)
    return stage_table(name, results, rows, out)


def stage_table(name: str, results: list, rows: pd.DataFrame, out: Path) -> pd.DataFrame:
    """One row per (config, 5-seed predictions, fit log, seconds); writes each config's g to `out`."""
    table = []
    for cfg, preds, log, secs in results:
        m, _ = score(rows, preds)
        preds.assign(config=cfg.name()).to_parquet(out / f"g_{cfg.name()}.parquet", index=False)
        table.append({"stage": name, "config": cfg.name(), **asdict(cfg), **{k: v for k, v in m.items() if not isinstance(v, dict)},
                      "qlike_kbank": m["qlike_by_stock"].get("KBANK"), "qlike_advanc": m["qlike_by_stock"].get("ADVANC"),
                      "mz_slope": m["mz_log_v"]["slope"], "dm_stat": m["dm_vs_har"]["stat"], "dm_p": m["dm_vs_har"]["p"],
                      "mean_best_epoch": float(np.mean([x["best_epoch"] for x in log])), "seconds": round(secs, 1)})
        print(f"{name} {cfg.name():60s} qlike {m['qlike']:.4f} (HAR {m['qlike_har']:.4f}) sd_g {m['sd_g_over_sd_logv']:.3f} {secs:.0f}s", flush=True)
    return pd.DataFrame(table)


def tune(run_id: str, out_root: Path) -> pd.DataFrame:
    t0 = time.time()
    out = out_root / run_id
    out.mkdir(parents=True, exist_ok=True)
    rows, calendar = cnn.stage1_rows()
    rows = rows[rows["date"] <= pd.Timestamp(SELECT[1])]          # nothing after the select segment is even loaded into the search
    a = run_stage("A", STAGE_A, rows, calendar, out)
    best_a = cnn.Config(**{k: a.loc[a["qlike"].idxmin(), k] for k in ("lr", "wd", "dropout")})
    tables, flat = [a], bool((a["sd_g_over_sd_logv"] < G_FLAT).all())
    best_b = best_a
    if not flat:
        b = run_stage("B", stage_b(best_a), rows, calendar, out)
        best_b = replace(best_a, **{k: int(b.loc[b["qlike"].idxmin(), k]) for k in ("depth", "width", "pool")})
        c = run_stage("C", stage_c(best_b), rows, calendar, out)
        tables += [b, c]
    tables.append(run_stage("raw", raw_control(best_a), rows, calendar, out))
    table = pd.concat(tables, ignore_index=True)
    table.to_csv(out / "configs.csv", index=False)

    spec_rows = table[table["kind"] == "spec"]
    winner = spec_rows.loc[spec_rows["qlike"].idxmin()]
    raw_win = table[table["kind"] == "raw"].loc[lambda d: d["qlike"].idxmin()]
    # K16 multiple-testing haircut: the best gain over HAR minus sigma * sqrt(2 ln N), sigma = HAC SE of the mean daily gain
    best_preds = pd.read_parquet(out / f"g_{winner['config']}.parquet")
    _, r = score(rows, best_preds)
    d = pd.Series(ev.qlike(r["v"], np.exp(r["h_har"])) - ev.qlike(r["v"], np.exp(r["h_har"] + r["g"]))).groupby(r["date"].to_numpy()).mean()
    sigma = float(np.sqrt(ev.newey_west_var_of_mean(d.to_numpy())))
    n = len(table)
    summary = {"stop_rule_triggered": flat, "configs": n, "winner": winner["config"], "winner_qlike": float(winner["qlike"]),
               "har_qlike": float(winner["qlike_har"]), "raw_winner": raw_win["config"], "raw_qlike": float(raw_win["qlike"]),
               "gain_per_day": float(d.mean()), "gain_hac_se": sigma, "gain_after_haircut": float(d.mean() - sigma * np.sqrt(2 * np.log(n))),
               "seconds": round(time.time() - t0, 1)}
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=load.ROOT).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "src/task3/versions8"], capture_output=True, text=True, cwd=load.ROOT).stdout.strip()
    spec = {"seeds": SEEDS, "select": SELECT, "fit_every": "Y", "max_epochs": cnn.MAX_EPOCHS, "patience": cnn.PATIENCE,
            "batch": cnn.BATCH, "clip": cnn.CLIP, "val_share": cnn.VAL_SHARE, "val_gap": cnn.VAL_GAP, "grid": [list(g) for g in cnn.GRID]}
    (out / "run_manifest.json").write_text(json.dumps({
        "run_id": run_id, "git_commit": commit, "code_dirty": bool(dirty), "spec": spec,
        "spec_sha256": hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest(), "seconds": summary["seconds"]}, indent=1))
    print(json.dumps(summary, indent=1))
    return table


# ---------------------------------------------------------------- confirm: stage 1 quarterly + stage 2 (card v8.2a)

LAST_ORIGIN = pd.Timestamp(load.cfg()["last_origin"])
INTER = ("atc_jump", "r_cc")                        # DATA_SPEC §4: s x atc_jump, s x r_cc
GBM = dict(max_depth=3, n_estimators=200, learning_rate=0.05)


def cfg_from_row(row: pd.Series) -> cnn.Config:
    f = cnn.Config.__dataclass_fields__
    return cnn.Config(**{k: type(f[k].default)(row[k]) for k in f})


def _run_wf(args) -> tuple[str, pd.DataFrame, list[dict]]:
    cfg, starts, pred_rows, last = args
    rows, calendar = _ROWS
    inputs = cnn.build_inputs(cfg, load.cfg()["symbols"])
    preds, log = cnn.walk_forward(rows, calendar, inputs, cfg, starts, last, SEEDS, predict_rows=pred_rows)
    return cfg.kind, preds, log


def one_sided_dm(loss_m: np.ndarray, loss_b: np.ndarray, dates: np.ndarray) -> dict:
    """DM on day-summed losses; p is for 'M has the smaller loss'."""
    d = ev.diebold_mariano(pd.Series(loss_m).groupby(dates).sum().to_numpy(), pd.Series(loss_b).groupby(dates).sum().to_numpy())
    return {"stat": d["stat"], "p_one_sided": float(ev.norm.cdf(d["stat"]))}


def stage1_table(r: pd.DataFrame, cols: dict[str, str], ref: str) -> dict:
    out = {"rows": len(r), "models": {}}
    base = ev.qlike(r["v"], r[cols[ref]])
    for m, c in cols.items():
        loss = ev.qlike(r["v"], r[c])
        x = {"qlike": float(loss.mean()), "qlike_by_stock": {s: float(loss[(r["stock"] == s).to_numpy()].mean()) for s in sorted(r["stock"].unique())},
             "mse_v": float(np.mean((r["v"] - r[c]) ** 2)), "mz_log_v": ev.mincer_zarnowitz(np.log(r["v"].to_numpy()), np.log(r[c].to_numpy()))}
        if m != ref:
            x["dm_vs_" + ref] = one_sided_dm(loss, base, r["date"].to_numpy())
        out["models"][m] = x
    return out


def gbm_walk_forward(panel, feats: list[str], ok: str) -> pd.DataFrame:
    """Sensitivity only: GBM on stage-2 (c) features, refit each quarter, lambda by K20 like the OLS."""
    from sklearn.ensemble import GradientBoostingRegressor
    rows = panel.rows
    dates = sorted(rows.loc[rows[ok], "date"].unique())
    fit = lambda t: GradientBoostingRegressor(random_state=340, **GBM).fit(t[feats].to_numpy(), t["y"].to_numpy())
    oos, _ = linear.walk_forward(rows, panel.calendar, dates, fit, lambda m, g: m.predict(g[feats].to_numpy()), ok, "Q")
    oos = oos.merge(rows[["stock", "date", "y", "label_date"]], on=["stock", "date"])
    lam = {d: linear.choose_lambda(oos, linear.cut_date(panel.calendar, d)) for d in oos["date"].unique()}
    oos["y_hat"] = oos["date"].map(lam) * oos["pred"]
    return oos


def stage2(s1: pd.DataFrame, last: pd.Timestamp, segs: list[str]) -> tuple[dict, pd.DataFrame]:
    """Price layer on the current model of cutoff A (N0 + close_side, filled 0 before 2021 + has_book): (a) current,
    (b) + s_har terms, (c) + s_cnn terms, GBM on (c). `s1`: stock, date, s_har, s_cnn."""
    metrics = {"stage2": {}, "stage2_vs_a": {}, "stage2_vs_B0+XD": {}, "slopes": {}}
    panel = v80.add_close_side(linear.load_panel(cnn.TARGET_DELTA))
    p = panel.rows[panel.rows["date"] <= last].reset_index(drop=True)
    p["has_book"] = p["close_side"].notna().astype(float)
    p["close_side"] = p["close_side"].fillna(0.0)
    p = p.merge(s1[["stock", "date", "s_har", "s_cnn"]], on=["stock", "date"], how="left")
    for s in ("s_har", "s_cnn"):
        for f in INTER:
            p[f"{s}_x_{f}"] = p[s] * p[f]
    p["ok_s"] = p["ok_y"] & p["s_cnn"].notna() & p["s_har"].notna()
    panel = linear.Panel(p, panel.calendar, panel.returns)
    cur = linear.FEATS + ["close_side", "has_book"]
    with_s = lambda s: cur + [s] + [f"{s}_x_{f}" for f in INTER]
    fits = {"(a) current": linear.n0_ols(panel, r0.EVAL_FROM, feats=cur, ok="ok_y"),
            "(b) + s_har": linear.n0_ols(panel, r0.EVAL_FROM, feats=with_s("s_har"), ok="ok_s"),
            "(c) + s_cnn": linear.n0_ols(panel, r0.EVAL_FROM, feats=with_s("s_cnn"), ok="ok_s")}
    gbm = gbm_walk_forward(panel, with_s("s_cnn"), "ok_s")
    df = fits["(a) current"][0][["stock", "date", "segment", "C", "D_next", "C_next", "y"]].copy()
    for m, (sc, _, _) in fits.items():
        df = df.merge(sc[["stock", "date", "y_hat"]].rename(columns={"y_hat": "y_hat " + m}), on=["stock", "date"])
    df = df.merge(gbm[["stock", "date", "y_hat"]].rename(columns={"y_hat": "y_hat GBM (c)"}), on=["stock", "date"])
    tiers = p[p["ok_y"]].copy()
    tiers["tier"] = r0._tercile_label(tiers)
    df = df.merge(tiers[["stock", "date", "tier"]], on=["stock", "date"])
    df["B0+XD"] = df["C"] - df["D_next"]
    names = ["(a) current", "(b) + s_har", "(c) + s_cnn", "GBM (c)"]
    for m in names:
        df[m] = ev.price_forecast(df["C"], df["D_next"], df["y_hat " + m])
    cols = {m: m for m in ["B0+XD"] + names}
    for seg in segs:
        sp = df[df["segment"] == seg].reset_index(drop=True)
        metrics["stage2"][seg] = r0.price_metrics(sp, cols, "(b) + s_har")
        metrics["stage2_vs_a"][seg] = r0.price_metrics(sp, cols, "(a) current")
        metrics["stage2_vs_B0+XD"][seg] = r0.price_metrics(sp, cols, "B0+XD")
        hi = sp["date"].max()
        models = fits["(c) + s_cnn"][1]
        fit_day = max(d for d in models if d <= hi)
        train = p[p["ok_s"] & (p["label_date"] <= linear.cut_date(panel.calendar, fit_day))]
        metrics["slopes"][seg] = {"origin": str(fit_day.date()), **v83.hac_coef(models[fit_day], train, prefix="s_cnn")}
    return metrics, df


def confirm(run_id: str, out_root: Path, tune_run: str, last: pd.Timestamp = LAST_ORIGIN) -> dict:
    """Stage 1 refit each quarter 2019 -> `last` with the tuned spectrogram and raw configs, then stage 2. `last` earlier
    than LAST_ORIGIN is the dry run before the lock (no confirm row is read)."""
    t0 = time.time()
    out = out_root / run_id
    out.mkdir(parents=True, exist_ok=True)
    table = pd.read_csv(out_root / tune_run / "configs.csv")
    spec_cfg = cfg_from_row(table[table["kind"] == "spec"].loc[lambda d: d["qlike"].idxmin()])
    raw_cfg = cfg_from_row(table[table["kind"] == "raw"].loc[lambda d: d["qlike"].idxmin()])
    rows, calendar, pred_rows = cnn.stage1_rows(with_predict_rows=True)
    rows, pred_rows = rows[rows["date"] <= last], pred_rows[pred_rows["date"] <= last]
    starts = cnn.fit_dates(pred_rows, SELECT[0], str(last.date()), "Q")
    with get_context("spawn").Pool(2, initializer=_init, initargs=(rows, calendar)) as pool:
        res = pool.map(_run_wf, [(spec_cfg, starts, pred_rows, last), (raw_cfg, starts, pred_rows, last)])
    s1 = pred_rows[["stock", "date", "segment", "h_har"]].copy()
    logs = {}
    for kind, preds, log in res:
        preds.assign(kind=kind).to_parquet(out / f"stage1_predictions_{kind}.parquet", index=False)
        g = preds.groupby(["stock", "date"])["g"].agg(["mean", "std"]).reset_index()
        s1 = s1.merge(g.rename(columns={"mean": f"g_{kind}", "std": f"g_sd_{kind}"}), on=["stock", "date"], how="left")
        logs[kind] = log
    s1["s_har"] = s1["h_har"]
    s1["s_cnn"] = s1["h_har"] + s1["g_spec"]
    s1["s_raw"] = s1["h_har"] + s1["g_raw"]

    # stage 1 scoring: variance rows (ok_v), GARCH from R0 for reference
    var = rows[["stock", "date", "segment", "v"]].merge(s1[["stock", "date", "s_har", "s_cnn", "s_raw"]], on=["stock", "date"]).dropna()
    r0v = pd.read_parquet(out_root / "v8-r0-20261020-b" / "predictions_variance.parquet")[["stock", "date", "GARCH(1,1)"]]
    var = var.merge(r0v, on=["stock", "date"], how="left")
    for c in ("s_har", "s_cnn", "s_raw"):
        var["v_" + c] = np.exp(var[c])
    metrics = {"configs": {"spec": spec_cfg.name(), "raw": raw_cfg.name()}, "fit_starts": [str(d.date()) for d in starts],
               "stage1": {}, "stage1_garch": {}, "seed_sd_g": {}}
    segs = [s for s in ("select", "confirm", "reuse") if (var["segment"] == s).any()]
    for seg in segs:
        r = var[var["segment"] == seg].reset_index(drop=True)
        metrics["stage1"][seg] = stage1_table(r, {"log-HAR": "v_s_har", "CNN spectrogram": "v_s_cnn", "CNN raw 5m": "v_s_raw"}, "log-HAR")
        metrics["stage1"][seg]["H4 spectrogram vs raw"] = one_sided_dm(ev.qlike(r["v"], r["v_s_cnn"]), ev.qlike(r["v"], r["v_s_raw"]), r["date"].to_numpy())
        rg = r.dropna(subset=["GARCH(1,1)"])
        metrics["stage1_garch"][seg] = {"rows": len(rg), "qlike_garch": float(ev.qlike(rg["v"], rg["GARCH(1,1)"]).mean()),
                                        "qlike_cnn": float(ev.qlike(rg["v"], rg["v_s_cnn"]).mean())}
        metrics["seed_sd_g"][seg] = {k: float(s1.loc[s1["segment"] == seg, f"g_sd_{k}"].mean()) for k in ("spec", "raw")}

    st2, df = stage2(s1, last, segs)
    metrics.update(st2)

    s1.to_parquet(out / "stage1_by_row.parquet", index=False)
    df.to_parquet(out / "predictions_price.parquet", index=False)
    (out / "fit_log.json").write_text(json.dumps(logs, indent=1, default=str))
    (out / "metrics.json").write_text(json.dumps(metrics, indent=1, default=str))
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=load.ROOT).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "src/task3/versions8"], capture_output=True, text=True, cwd=load.ROOT).stdout.strip()
    spec = {"tune_run": tune_run, "last_origin": str(last.date()), "spec_config": spec_cfg.name(), "raw_config": raw_cfg.name(), "seeds": SEEDS, "fit_every": "Q",
            "stage2_current": cur, "interactions": list(INTER), "gbm": GBM, "lambdas": list(linear.LAMBDAS), "purge": linear.splits.PURGE}
    (out / "run_manifest.json").write_text(json.dumps({
        "run_id": run_id, "git_commit": commit, "code_dirty": bool(dirty), "spec": spec,
        "spec_sha256": hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest(), "seconds": round(time.time() - t0, 1)}, indent=1))
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["tune", "confirm"])
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--tune-run", default="v8-v82a-20261020-tune")
    parser.add_argument("--dry-run", action="store_true", help="confirm on origins up to 2022-12-31 only (before the lock)")
    parser.add_argument("--out", type=Path, default=load.ROOT / "artifacts" / "task3" / "v8")
    args = parser.parse_args()
    if args.command == "tune":
        tune(args.run_id, args.out)
    else:
        confirm(args.run_id, args.out, args.tune_run, pd.Timestamp(SELECT[1]) if args.dry_run else LAST_ORIGIN)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
