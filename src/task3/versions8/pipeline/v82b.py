"""Task 3 v8 round v8.2b (H7, exploratory): other image types for stage 1. Card: docs/06_EXPERIMENTS.md v8.2b.

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions8.pipeline.v82b select --run-id v8-v82b-YYYYMMDD-select
    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions8.pipeline.v82b confirm --run-id v8-v82b-YYYYMMDD-b

Variants (declared in the card before any run), all with v8.2a's winning training settings and no further tuning:
  1. spectrogram + phase (cos, sin of the STFT phase as extra channels), v8.2a's input and architecture
  2. 20-day black-and-white OHLC chart 64 x 60 (Jiang-Kelly-Xiu style, price + volume, no moving average), Conv2d 5x3 32->64
  3. Morlet scalogram instead of the STFT, v8.2a's input interval/window and architecture
`select` scores them on select-segment origins with yearly fits (as the v8.2a search did); `confirm` refits the best
of the three each quarter and reports it on every dev segment next to v8.2a's spectrogram CNN and log-HAR, once.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time
from dataclasses import replace
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd

from src.task3.versions8.pipeline import cnn, load, v82a
from src.task3.versions8.pipeline import evaluate as ev

V82A_RUN = "v8-v82a-20261020-b"
V82A_TUNE = "v8-v82a-20261020-tune"
N_BEFORE = 52                          # configs already tried in v8.2a; the haircut is reported with and without them


def variants(out_root: Path) -> list[cnn.Config]:
    table = pd.read_csv(out_root / V82A_TUNE / "configs.csv")
    best = v82a.cfg_from_row(table[table["kind"] == "spec"].loc[lambda d: d["qlike"].idxmin()])
    return [replace(best, kind="phase"), cnn.Config(kind="ohlc", lr=best.lr, wd=best.wd, dropout=best.dropout), replace(best, kind="scalo")]


def manifest(out: Path, run_id: str, spec: dict, t0: float) -> None:
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=load.ROOT).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "src/task3/versions8"], capture_output=True, text=True, cwd=load.ROOT).stdout.strip()
    (out / "run_manifest.json").write_text(json.dumps({
        "run_id": run_id, "git_commit": commit, "code_dirty": bool(dirty), "spec": spec,
        "spec_sha256": hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest(), "seconds": round(time.time() - t0, 1)}, indent=1))


def _run_seed(args) -> tuple[pd.DataFrame, list[dict], float]:
    """One seed of one config on the select segment (yearly fits); lets a slow config use every worker."""
    cfg, seed = args
    rows, calendar = v82a._ROWS
    t0 = time.time()
    inputs = cnn.build_inputs(cfg, load.cfg()["symbols"])
    starts = cnn.fit_dates(rows, *v82a.SELECT, "Y")
    preds, log = cnn.walk_forward(rows, calendar, inputs, cfg, starts, pd.Timestamp(v82a.SELECT[1]), [seed])
    assert preds["date"].max() <= pd.Timestamp(v82a.SELECT[1]), "scored an origin after the select segment (L04)"
    return preds, log, time.time() - t0


def select(run_id: str, out_root: Path, part: str) -> pd.DataFrame | None:
    """part "fast": phase and scalogram, one worker each · "ohlc": the chart CNN, one worker per seed (2-D input is
    ~50x slower; K17). The summary is written once all three variants have predictions."""
    t0 = time.time()
    out = out_root / run_id
    out.mkdir(parents=True, exist_ok=True)
    rows, calendar = cnn.stage1_rows()
    rows = rows[rows["date"] <= pd.Timestamp(v82a.SELECT[1])]
    cfgs = variants(out_root)
    if part == "fast":
        part_table = v82a.run_stage("v8.2b", [c for c in cfgs if c.kind != "ohlc"], rows, calendar, out)
    else:
        cfg = next(c for c in cfgs if c.kind == "ohlc")
        with get_context("spawn").Pool(v82a.WORKERS, initializer=v82a._init, initargs=(rows, calendar)) as pool:
            res = pool.map(_run_seed, [(cfg, s) for s in v82a.SEEDS])
        preds = pd.concat([p for p, _, _ in res], ignore_index=True)
        part_table = v82a.stage_table("v8.2b", [(cfg, preds, [x for _, l, _ in res for x in l], sum(t for _, _, t in res))], rows, out)
    part_table.to_csv(out / f"configs_{part}.csv", index=False)
    parts = [out / f"configs_{p}.csv" for p in ("fast", "ohlc")]
    if not all(p.exists() for p in parts):
        return None
    table = pd.concat([pd.read_csv(p) for p in parts], ignore_index=True)
    table.to_csv(out / "configs.csv", index=False)
    best = table.loc[table["qlike"].idxmin()]
    _, r = v82a.score(rows, pd.read_parquet(out / f"g_{best['config']}.parquet"))
    d = pd.Series(ev.qlike(r["v"], np.exp(r["h_har"])) - ev.qlike(r["v"], np.exp(r["h_har"] + r["g"]))).groupby(r["date"].to_numpy()).mean()
    sigma = float(np.sqrt(ev.newey_west_var_of_mean(d.to_numpy())))
    summary = {"best": best["config"], "best_qlike": float(best["qlike"]), "har_qlike": float(best["qlike_har"]),
               "gain_per_day": float(d.mean()), "gain_hac_se": sigma,
               "gain_after_haircut_n3": float(d.mean() - sigma * np.sqrt(2 * np.log(len(table)))),
               "gain_after_haircut_n55": float(d.mean() - sigma * np.sqrt(2 * np.log(len(table) + N_BEFORE)))}
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    manifest(out, run_id, {"variants": [c.name() for c in cfgs], "select": v82a.SELECT, "fit_every": "Y", "seeds": v82a.SEEDS, "parts": ["fast", "ohlc"],
                           "ohlc": [cnn.OHLC_DAYS, cnn.OHLC_PRICE_ROWS, cnn.OHLC_VOL_ROWS], "scalo_scales": cnn.SCALO_SCALES.tolist()}, t0)
    print(json.dumps(summary, indent=1))
    return table


def confirm(run_id: str, out_root: Path, select_run: str) -> dict:
    t0 = time.time()
    out = out_root / run_id
    out.mkdir(parents=True, exist_ok=True)
    best_name = json.loads((out_root / select_run / "summary.json").read_text())["best"]
    cfg = next(c for c in variants(out_root) if c.name() == best_name)
    rows, calendar, pred_rows = cnn.stage1_rows(with_predict_rows=True)
    last = v82a.LAST_ORIGIN
    starts = cnn.fit_dates(pred_rows, v82a.SELECT[0], str(last.date()), "Q")
    with get_context("spawn").Pool(1, initializer=v82a._init, initargs=(rows, calendar)) as pool:
        (_, preds, log), = pool.map(v82a._run_wf, [(cfg, starts, pred_rows, last)])
    preds.to_parquet(out / "stage1_predictions.parquet", index=False)
    g = preds.groupby(["stock", "date"])["g"].agg(["mean", "std"]).reset_index().rename(columns={"mean": "g_new", "std": "g_sd_new"})
    two = pd.read_parquet(out_root / V82A_RUN / "stage1_by_row.parquet")[["stock", "date", "s_har", "s_cnn"]]
    var = rows[["stock", "date", "segment", "v", "h_har"]].merge(g, on=["stock", "date"]).merge(two, on=["stock", "date"]).dropna()
    assert np.allclose(var["s_har"], var["h_har"]), "log-HAR differs from the v8.2a run"
    var["v_s_har"], var["v_s_cnn"], var["v_new"] = np.exp(var["s_har"]), np.exp(var["s_cnn"]), np.exp(var["h_har"] + var["g_new"])
    metrics = {"config": cfg.name(), "stage1": {}, "seed_sd_g": {}}
    for seg in ("select", "confirm", "reuse"):
        r = var[var["segment"] == seg].reset_index(drop=True)
        metrics["stage1"][seg] = v82a.stage1_table(r, {"log-HAR": "v_s_har", "CNN spectrogram (v8.2a)": "v_s_cnn", cfg.kind: "v_new"}, "log-HAR")
        metrics["stage1"][seg]["new vs spectrogram"] = v82a.one_sided_dm(ev.qlike(r["v"], r["v_new"]), ev.qlike(r["v"], r["v_s_cnn"]), r["date"].to_numpy())
        metrics["seed_sd_g"][seg] = float(r["g_sd_new"].mean())
    fl = pd.DataFrame(log)
    metrics["share_epoch0_by_year"] = fl.groupby(fl["fit_date"].str[:4])["best_epoch"].apply(lambda x: float((x == 0).mean())).to_dict()
    (out / "fit_log.json").write_text(json.dumps(log, indent=1, default=str))
    (out / "metrics.json").write_text(json.dumps(metrics, indent=1, default=str))
    manifest(out, run_id, {"select_run": select_run, "config": cfg.name(), "fit_every": "Q", "seeds": v82a.SEEDS,
                           "last_origin": str(last.date()), "comparator": V82A_RUN}, t0)
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["select", "confirm"])
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--select-run", default="v8-v82b-20261020-select")
    parser.add_argument("--part", choices=["fast", "ohlc"], default="fast", help="select only: which variants to run")
    parser.add_argument("--out", type=Path, default=load.ROOT / "artifacts" / "task3" / "v8")
    args = parser.parse_args()
    if args.command == "select":
        select(args.run_id, args.out, args.part)
    else:
        confirm(args.run_id, args.out, args.select_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
