"""Task 3 v8 round v8.2c (H6, exploratory): stage-1 CNN trained on KBANK, ADVANC and 16 peers together.

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions8.pipeline.v82c --run-id v8-v82c-YYYYMMDD-a [--dry-run]

Card: docs/06_EXPERIMENTS.md v8.2c. Same spectrogram config, fit schedule (each quarter from 2019), seeds and early
stopping as the v8.2a confirm run; training rows come from all 18 stocks, batch 256, inputs normalised per stock with
that stock's fit rows. No stock embedding: each stock's own log-HAR sets its level. Only KBANK/ADVANC rows are scored.
Comparator: the 2-stock CNN of run v8-v82a-20261020-b and log-HAR. If the panel CNN has the lower QLIKE on confirm,
`s_cnn_panel` goes through the v8.2a stage 2 as a secondary report (card).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd

from src.task3.versions8.pipeline import cnn, linear, load, peers, splits, v82a
from src.task3.versions8.pipeline import evaluate as ev

V82A_RUN = "v8-v82a-20261020-b"
BATCH = 256
WORKERS = 4


def peer_stage1_rows() -> tuple[pd.DataFrame, np.ndarray]:
    """Peer rows with their own walk-forward daily log-HAR forecast (h_har), on the peer store's union calendar."""
    store = load.ROOT / peers.STORE
    cal = np.array(sorted(pd.to_datetime(json.loads((store / "calendar.json").read_text()))), dtype="datetime64[ns]")
    r = pd.concat([pd.read_parquet(store / f"rows_{s}.parquet") for s in peers.PEERS], ignore_index=True)
    r = r.sort_values(["date", "stock"]).reset_index(drop=True)
    # one walk-forward per peer: peers start in different years, so each needs its own MIN_TRAIN_ROWS before it forecasts
    har = pd.concat([linear.walk_forward(g, cal, sorted(g.loc[g["ok_v"], "date"].unique()), linear.fit_har, linear.predict_har, "ok_v", "D")[0]
                     for _, g in r.groupby("stock")], ignore_index=True)
    r = r[r["ok_v"]].merge(har.rename(columns={"pred": "har"}), on=["stock", "date"])
    r["h_har"] = np.log(r["har"])
    r["segment"] = [splits.segment(d.date()) for d in r["date"]]
    r["y"] = np.nan
    return r[["stock", "date", "label_date", "segment", "y", "v", "h_har"]], cal


_STATE = None


def _init(state) -> None:
    global _STATE
    cnn.torch_single_thread()
    _STATE = state


def _run_seed(seed: int) -> tuple[pd.DataFrame, list[dict]]:
    rows, calendar, inputs, cfg, starts, pred_rows, last = _STATE
    return cnn.walk_forward(rows, calendar, inputs, cfg, starts, last, [seed], predict_rows=pred_rows, batch=BATCH, norm_by_stock=True)


def run(run_id: str, out_root: Path, last: pd.Timestamp) -> dict:
    t0 = time.time()
    out = out_root / run_id
    out.mkdir(parents=True, exist_ok=True)
    table = pd.read_csv(out_root / "v8-v82a-20261020-tune" / "configs.csv")
    cfg = v82a.cfg_from_row(table[table["kind"] == "spec"].loc[lambda d: d["qlike"].idxmin()])

    main, main_cal, pred_rows = cnn.stage1_rows(with_predict_rows=True)
    peer, peer_cal = peer_stage1_rows()
    calendar = np.unique(np.concatenate([main_cal, peer_cal]))
    rows = pd.concat([main, peer], ignore_index=True)
    rows, pred_rows = rows[rows["date"] <= last], pred_rows[pred_rows["date"] <= last]
    inputs = {**cnn.build_inputs(cfg, load.cfg()["symbols"]), **cnn.build_inputs(cfg, peers.PEERS, load.ROOT / peers.STORE)}
    starts = cnn.fit_dates(pred_rows, v82a.SELECT[0], str(last.date()), "Q")
    state = (rows, calendar, inputs, cfg, starts, pred_rows, last)
    with get_context("spawn").Pool(WORKERS, initializer=_init, initargs=(state,)) as pool:
        res = pool.map(_run_seed, v82a.SEEDS)
    preds = pd.concat([p for p, _ in res], ignore_index=True)
    log = [x for _, l in res for x in l]
    preds.to_parquet(out / "stage1_predictions_panel.parquet", index=False)

    g = preds.groupby(["stock", "date"])["g"].agg(["mean", "std"]).reset_index().rename(columns={"mean": "g_panel", "std": "g_sd_panel"})
    two = pd.read_parquet(out_root / V82A_RUN / "stage1_by_row.parquet")[["stock", "date", "s_har", "s_cnn"]]
    s1 = pred_rows[["stock", "date", "segment", "h_har"]].merge(g, on=["stock", "date"], how="left").merge(two, on=["stock", "date"], how="left")
    s1["s_cnn_panel"] = s1["h_har"] + s1["g_panel"]
    assert np.allclose(s1["s_har"].dropna(), s1.loc[s1["s_har"].notna(), "h_har"]), "log-HAR differs from the v8.2a run"
    var = main[["stock", "date", "segment", "v"]].merge(s1[["stock", "date", "s_har", "s_cnn", "s_cnn_panel"]], on=["stock", "date"]).dropna()
    for c in ("s_har", "s_cnn", "s_cnn_panel"):
        var["v_" + c] = np.exp(var[c])

    segs = [s for s in ("select", "confirm", "reuse") if (var["segment"] == s).any()]
    metrics = {"config": cfg.name(), "fit_starts": [str(d.date()) for d in starts],
               "train_rows_last_fit": max(x["fit_rows"] for x in log), "stage1": {}, "seed_sd_g": {}}
    for seg in segs:
        r = var[var["segment"] == seg].reset_index(drop=True)
        metrics["stage1"][seg] = v82a.stage1_table(r, {"log-HAR": "v_s_har", "CNN 2 stocks": "v_s_cnn", "CNN 18 stocks": "v_s_cnn_panel"}, "log-HAR")
        metrics["stage1"][seg]["H6 panel vs 2 stocks"] = v82a.one_sided_dm(ev.qlike(r["v"], r["v_s_cnn_panel"]), ev.qlike(r["v"], r["v_s_cnn"]), r["date"].to_numpy())
        metrics["seed_sd_g"][seg] = float(s1.loc[s1["segment"] == seg, "g_sd_panel"].mean())
    fl = pd.DataFrame(log)
    fl["year"] = fl["fit_date"].str[:4]
    metrics["share_epoch0_by_year"] = fl.groupby("year")["best_epoch"].apply(lambda x: float((x == 0).mean())).to_dict()

    conf = metrics["stage1"].get("confirm", {}).get("models", {})
    if conf and conf["CNN 18 stocks"]["qlike"] < conf["CNN 2 stocks"]["qlike"]:
        st2, df = v82a.stage2(s1[["stock", "date", "s_har"]].assign(s_cnn=s1["s_cnn_panel"]), last, segs)
        metrics["stage2_panel"] = st2
        df.to_parquet(out / "predictions_price_panel.parquet", index=False)

    s1.to_parquet(out / "stage1_by_row.parquet", index=False)
    (out / "fit_log.json").write_text(json.dumps(log, indent=1, default=str))
    (out / "metrics.json").write_text(json.dumps(metrics, indent=1, default=str))
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=load.ROOT).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "src/task3/versions8"], capture_output=True, text=True, cwd=load.ROOT).stdout.strip()
    spec = {"config": cfg.name(), "peers": peers.PEERS, "batch": BATCH, "norm_by_stock": True, "min_norm_rows": cnn.MIN_NORM_ROWS,
            "seeds": v82a.SEEDS, "fit_every": "Q", "last_origin": str(last.date()), "comparator": V82A_RUN,
            "peer_dividends": str(peers.DIVIDENDS)}
    (out / "run_manifest.json").write_text(json.dumps({
        "run_id": run_id, "git_commit": commit, "code_dirty": bool(dirty), "spec": spec,
        "spec_sha256": hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest(),
        "peer_store_manifest_sha256": hashlib.sha256((load.ROOT / peers.STORE / "manifest.json").read_bytes()).hexdigest(),
        "seconds": round(time.time() - t0, 1)}, indent=1))
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--dry-run", action="store_true", help="origins up to 2022-12-31 only (before the lock)")
    parser.add_argument("--out", type=Path, default=load.ROOT / "artifacts" / "task3" / "v8")
    args = parser.parse_args()
    m = run(args.run_id, args.out, pd.Timestamp(v82a.SELECT[1]) if args.dry_run else v82a.LAST_ORIGIN)
    print(json.dumps({k: m[k] for k in ("config", "train_rows_last_fit", "share_epoch0_by_year")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
