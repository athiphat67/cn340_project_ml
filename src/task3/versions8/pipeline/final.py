"""Task 3 v8 M4: freeze the final model of cutoff A (docs/06_EXPERIMENTS.md §โมเดลสุดท้าย, PROTOCOL §8).

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions8.pipeline.final

Final model = stage-2 spec (c) of v8.2a, the only spec with the CNN that has confirmation numbers:
N0 + close_side + has_book + s_cnn + s_cnn x atc_jump + s_cnn x r_cc -> pooled OLS refit daily -> lambda (K20).
s_cnn = log-HAR + g(spectrogram), g = seed mean of the tuned v8.2a spectrogram config. The CNN is in because the course
requires it, not because it helped (v8.2a: H3 p 0.59, H5 p 0.99). Cutoff B has no model of its own: v8.3 was not kept.

Writes to registries/ (tracked, small):
    final_s1_history.parquet  s_cnn of every price row up to 2026-09-03 from the quarterly walk-forward of v8.2a
    final_cnn.pt              the last CNN fit at origin 2026-09-04 (labels up to its purge cut), 5 seeds, the
                              normalising constants and the config; it never refits in the test (PROTOCOL §8)
    final_manifest.json       sha256 of both files, fit facts, and the check against the v8.2a confirm run
"""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from src.task3.versions8.pipeline import cnn, linear, load, v82a

FIT_ORIGIN = pd.Timestamp("2026-09-04")       # first test origin (K10)
LAST_DEV = pd.Timestamp("2026-09-03")
TUNE_RUN, CHECK_RUN = "v8-v82a-20261020-tune", "v8-v82a-20261020-b"
REG = Path(__file__).resolve().parents[1] / "registries"
ART = load.ROOT / "artifacts" / "task3" / "v8"


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def spec_config() -> cnn.Config:
    table = pd.read_csv(ART / TUNE_RUN / "configs.csv")
    return v82a.cfg_from_row(table[table["kind"] == "spec"].loc[lambda d: d["qlike"].idxmin()])


def history(rows, calendar, pred_rows, inputs, cfg) -> tuple[pd.DataFrame, list[dict]]:
    """Same walk-forward as the v8.2a confirm run (spectrogram branch): fit each quarter from 2019, predict to 2026-09-03."""
    starts = cnn.fit_dates(pred_rows, v82a.SELECT[0], str(LAST_DEV.date()), "Q")
    preds, log = cnn.walk_forward(rows, calendar, inputs, cfg, starts, LAST_DEV, v82a.SEEDS, predict_rows=pred_rows)
    g = preds.groupby(["stock", "date"])["g"].mean().rename("g").reset_index()
    s1 = pred_rows[["stock", "date", "segment", "h_har"]].merge(g, on=["stock", "date"], how="left")
    s1["s_har"] = s1["h_har"]
    s1["s_cnn"] = s1["h_har"] + s1["g"]
    return s1, log


def fit_last(rows, calendar, inputs, cfg) -> dict:
    """One fit at FIT_ORIGIN, the same steps as one block of cnn.walk_forward, keeping the nets instead of predictions."""
    rows = rows[[(s, d) in inputs for s, d in zip(rows["stock"], rows["date"])]]
    cut = linear.cut_date(calendar, FIT_ORIGIN)
    fit, val = cnn.split_fit_val(rows[rows["label_date"] <= cut], calendar)
    X = lambda r: np.stack([inputs[(s, d)] for s, d in zip(r["stock"], r["date"])])
    x_fit, x_val = X(fit), X(val)
    mu, sd = cnn.normaliser(x_fit, cfg.kind)
    nz = lambda a: ((a - mu) / sd).astype(np.float32)
    states, info = [], []
    for seed in v82a.SEEDS:
        net, i = cnn.train_one(nz(x_fit), fit["h_har"].to_numpy(), fit["v"].to_numpy(),
                               nz(x_val), val["h_har"].to_numpy(), val["v"].to_numpy(), cfg, seed)
        states.append(net.state_dict())
        info.append({"seed": seed, "fit_rows": len(fit), "val_rows": len(val), **i})
    return {"config": asdict(cfg), "fit_origin": str(FIT_ORIGIN.date()), "label_cut": str(pd.Timestamp(cut).date()),
            "mu": torch.from_numpy(np.asarray(mu)), "sd": torch.from_numpy(np.asarray(sd)), "states": states, "info": info}


def predict(payload: dict, inputs: dict, rows: pd.DataFrame) -> np.ndarray:
    """Seed-mean g of the frozen nets on `rows` (every row must have an input)."""
    cfg = cnn.Config(**payload["config"])
    x = np.stack([inputs[(s, d)] for s, d in zip(rows["stock"], rows["date"])])
    x = torch.from_numpy(((x - payload["mu"].numpy()) / payload["sd"].numpy()).astype(np.float32))
    g = np.zeros(len(rows))
    for st in payload["states"]:
        net = cnn.Net(x.shape[1], cfg)
        net.load_state_dict(st)
        net.eval()
        with torch.no_grad():
            g += net(x).numpy()
    return g / len(payload["states"])


def build() -> dict:
    cnn.torch_single_thread()
    cfg = spec_config()
    rows, calendar, pred_rows = cnn.stage1_rows(with_predict_rows=True)
    rows, pred_rows = rows[rows["date"] <= LAST_DEV], pred_rows[pred_rows["date"] <= LAST_DEV]
    inputs = cnn.build_inputs(cfg, load.cfg()["symbols"])
    s1, log = history(rows, calendar, pred_rows, inputs, cfg)
    payload = fit_last(rows, calendar, inputs, cfg)

    # the history must be the v8.2a confirm run's s_cnn (same code, same seeds, deterministic single thread)
    ref = pd.read_parquet(ART / CHECK_RUN / "stage1_by_row.parquet")[["stock", "date", "s_cnn"]]
    both = s1.merge(ref, on=["stock", "date"], suffixes=("", "_ref")).dropna(subset=["s_cnn", "s_cnn_ref"])
    diff = float((both["s_cnn"] - both["s_cnn_ref"]).abs().max())
    assert len(both) == ref["s_cnn"].notna().sum() and diff < 1e-6, f"history differs from {CHECK_RUN}: {diff}"

    REG.mkdir(exist_ok=True)
    s1.to_parquet(REG / "final_s1_history.parquet", index=False)
    buf = io.BytesIO()
    torch.save(payload, buf)
    (REG / "final_cnn.pt").write_bytes(buf.getvalue())
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=load.ROOT).stdout.strip()
    manifest = {"git_commit": commit, "config": cfg.name(), "fit_origin": payload["fit_origin"], "label_cut": payload["label_cut"],
                "fit_info": payload["info"], "history_rows": len(s1), "history_fits": len(log),
                "check_vs_" + CHECK_RUN: {"rows": len(both), "max_abs_diff_s_cnn": diff},
                "sha256": {f: sha256(REG / f) for f in ("final_s1_history.parquet", "final_cnn.pt")}}
    (REG / "final_manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
