"""Task 3 v8 M5: score the one-shot test once with the frozen final model (docs/08_PREREGISTRATION.md, PROTOCOL §8).

    TASK3_V8_CONFIG=src/task3/versions8/configs/m5.yaml OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions8.pipeline.score_test --run-id v8-m5-YYYYMMDD-a

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions8.pipeline.score_test --run-id v8-m4-smoke-YYYYMMDD-a --smoke

The real run refuses before 2026-11-20 16:40 Bangkok and on any config that still blocks the test window. `--smoke`
runs the same code on the reuse segment with the dev config only: the frozen CNN was fitted on those rows, so its
numbers check the plumbing and mean nothing. Both refuse if a registry file differs from final_manifest.json.

Steps: frozen s_cnn history (origins before the window) + frozen CNN on the window's spectrograms (h_HAR from the daily
log-HAR refit) -> v8.2a stage 2 with daily OLS refits and lambda (K20) on labels known at each purge cut. Reported:
(c) final model, (a) without the CNN, (b) log-HAR instead of the CNN, GBM sensitivity, the mid price of v8.0, and the
fallback without the order book (primary only if SETSMART does not cover every window row, PREREGISTRATION §5).
"""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import torch

from src.task3.versions8.pipeline import cnn, final, linear, load, r0, v82a
from src.task3.versions8.pipeline import evaluate as ev

OPENS = datetime(2026, 11, 20, 16, 40, tzinfo=ZoneInfo("Asia/Bangkok"))
TEST = (pd.Timestamp("2026-09-04"), pd.Timestamp("2026-11-19"))     # origins (K10)
SMOKE = (pd.Timestamp("2025-08-25"), pd.Timestamp("2026-09-03"))    # reuse segment
DEV_BLOCK = date(2026, 9, 5)
PRIMARY, FALLBACK = "(c) + s_cnn", "fallback no book"


def check_gate(smoke: bool, now: datetime | None = None) -> None:
    if smoke:
        if load.blocked_from() != DEV_BLOCK:
            raise RuntimeError("--smoke runs on the dev config only (blocked_from 2026-09-05)")
        return
    if (now or datetime.now(OPENS.tzinfo)) < OPENS:
        raise RuntimeError(f"the test opens {OPENS.isoformat()} (K10); use --smoke before then")
    if load.blocked_from() <= date(2026, 11, 20):          # the last label day must be readable
        raise RuntimeError("the config still blocks the test window: set TASK3_V8_CONFIG to configs/m5.yaml")


def check_registry(reg: Path = final.REG) -> dict:
    m = json.loads((reg / "final_manifest.json").read_text())
    for f, h in m["sha256"].items():
        if final.sha256(reg / f) != h:
            raise RuntimeError(f"{f} differs from final_manifest.json: the frozen model changed")
    return m


def fallback_no_book(s1: pd.DataFrame, hi: pd.Timestamp) -> pd.DataFrame:
    """(c) without close_side and has_book, same rows, same refits."""
    panel = linear.load_panel(cnn.TARGET_DELTA)
    p = panel.rows[panel.rows["date"] <= hi].merge(s1[["stock", "date", "s_cnn"]], on=["stock", "date"], how="left")
    for f in v82a.INTER:
        p[f"s_cnn_x_{f}"] = p["s_cnn"] * p[f]
    p["ok_s"] = p["ok_y"] & p["s_cnn"].notna()
    feats = linear.FEATS + ["s_cnn"] + [f"s_cnn_x_{f}" for f in v82a.INTER]
    sc, _, _ = linear.n0_ols(linear.Panel(p, panel.calendar, panel.returns), r0.EVAL_FROM, feats=feats, ok="ok_s")
    return sc[["stock", "date", "y_hat"]].rename(columns={"y_hat": "y_hat " + FALLBACK})


def run(run_id: str, out_root: Path, smoke: bool) -> dict:
    check_gate(smoke)
    reg = check_registry()
    cnn.torch_single_thread()
    lo, hi = SMOKE if smoke else TEST
    seg = "reuse" if smoke else "test"
    payload = torch.load(final.REG / "final_cnn.pt")
    cfg = cnn.Config(**payload["config"])

    hist = pd.read_parquet(final.REG / "final_s1_history.parquet")
    hist = hist[hist["date"] < lo]
    _, _, pred_rows = cnn.stage1_rows(with_predict_rows=True)
    new = pred_rows[(pred_rows["date"] >= lo) & (pred_rows["date"] <= hi)].copy()
    inputs = cnn.build_inputs(cfg, load.cfg()["symbols"])
    missing = [(s, str(d.date())) for s, d in zip(new["stock"], new["date"]) if (s, d) not in inputs]
    new = new[[(s, d) in inputs for s, d in zip(new["stock"], new["date"])]]
    new["g"] = final.predict(payload, inputs, new)
    new["s_har"], new["s_cnn"] = new["h_har"], new["h_har"] + new["g"]
    s1 = pd.concat([hist, new[hist.columns]], ignore_index=True)

    metrics, df = v82a.stage2(s1, hi, [seg])
    df = df.merge(fallback_no_book(s1, hi), on=["stock", "date"], how="left")
    df[FALLBACK] = ev.price_forecast(df["C"], df["D_next"], df["y_hat " + FALLBACK])
    sp = df[df["segment"] == seg].reset_index(drop=True)
    book = v82a.v80.add_close_side(linear.load_panel(cnn.TARGET_DELTA)).rows
    sp = sp.merge(book[["stock", "date", "close_side", "bid", "offer"]], on=["stock", "date"], how="left")
    covered = sp["close_side"].notna()
    sp["mid price"] = (sp["bid"] + sp["offer"]) / 2 - sp["D_next"]       # v8.0 parameter-free comparator, reported only
    metrics["fallback_vs_B0+XD"] = r0.price_metrics(sp, {"B0+XD": "B0+XD", FALLBACK: FALLBACK}, "B0+XD")
    if covered.all():
        metrics["mid_price_vs_B0+XD"] = r0.price_metrics(sp, {"B0+XD": "B0+XD", "mid price": "mid price", PRIMARY: PRIMARY}, "B0+XD")
    primary = PRIMARY if covered.all() else FALLBACK
    hf = (metrics["stage2_vs_B0+XD"][seg]["models"][PRIMARY] if primary == PRIMARY
          else metrics["fallback_vs_B0+XD"]["models"][FALLBACK])
    metrics["HF"] = {"primary": primary, "rows_with_book": int(covered.sum()), "rows": len(sp),
                     "clark_west_vs_B0+XD": hf["clark_west_vs_B0+XD"], "skill_pooled": hf["skill_vs_B0+XD_pooled"],
                     "skill_ci95": hf["skill_pooled_ci95"], "rmse_baht": hf["rmse_baht"]}
    metrics["window"] = {"segment": seg, "first_origin": str(sp["date"].min().date()), "last_origin": str(sp["date"].max().date()),
                         "rows_without_cnn_input": missing, "smoke": smoke}

    out = out_root / run_id
    out.mkdir(parents=True, exist_ok=True)
    sp.to_parquet(out / "predictions_price.parquet", index=False)
    new.to_parquet(out / "stage1_window.parquet", index=False)
    (out / "metrics.json").write_text(json.dumps(metrics, indent=1, default=str))
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=load.ROOT).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "src/task3/versions8"], capture_output=True, text=True, cwd=load.ROOT).stdout.strip()
    (out / "run_manifest.json").write_text(json.dumps({
        "run_id": run_id, "git_commit": commit, "code_dirty": bool(dirty), "config": str(load.CONFIG.relative_to(load.ROOT)),
        "registry_sha256": reg["sha256"], "ran_at": datetime.now(OPENS.tzinfo).isoformat(), **load.manifest()}, indent=1, default=str))
    print(json.dumps(metrics["HF"], indent=1, default=str))
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--smoke", action="store_true", help="reuse segment, dev config: checks the code, not the model")
    parser.add_argument("--out", type=Path, default=load.ROOT / "artifacts" / "task3" / "v8")
    args = parser.parse_args()
    run(args.run_id, args.out, args.smoke)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
