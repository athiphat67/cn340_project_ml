"""Task 3 v7 M3: score the frozen final models once on targets 2026-09-07 .. 2026-11-20 (E10).

Written and tested in M2, run once in M3 after the market closes on 2026-11-20. Input: the new 1m bars
of KBANK / ADVANC (master-dataset column contract, MT5 source) and the official daily closes (SETSMART
EOD, `official_daily` schema), both covering at least the evaluation window. History for the daily
features comes from the development + sealed partitions.

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions7.pipeline.m3 \
        --config src/task3/versions7/configs/m3.yaml --run-id v7-m3-YYYYMMDD-a

`--smoke` runs the same code on a window that ends by 2026-09-04 (the reuse rows, which are training rows
of the final model), writes to the given directory and is never reported (E10-c). Without `--smoke`
the code refuses to run before 2026-11-20 16:40 Bangkok time.

Rules fixed here before the window is opened:
- population = E13-c rule (`m0.extension_population`) on origins [first_origin, last_origin], then only
  the days where both stocks pass, so the pooled E11-b series has one value per day
- price p = C_t * exp(lambda * (y-hat_ens - mean_train)) - rho * offset; lambda, mean_train, rho from M2
- H2: hybrid(V-C) + XD < B0 + XD · H3: hybrid(V-C) + XD < F0-linear + XD · pooled daily squared log
  error, DM one-sided, Newey-West lag 3, HLN, t_{n-1}, Holm alpha 0.05 over H2 and H3 (E11)
- verdict by E12-a
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import torch
import yaml

from src.task3.versions7.pipeline.features import FEATURE_NAMES
from src.task3.versions7.pipeline.images import ImageSpec
from src.task3.versions7.pipeline.m0 import atc_jump_corr, block_indices, build_dataset, build_images
from src.task3.versions7.pipeline.m1 import Grid, compare, predict_state, table_rows
from src.task3.versions7.pipeline.m2 import reuse_population
from src.task3.versions7.pipeline.xd import load_ledger

OPEN_AFTER = datetime(2026, 11, 20, 16, 40, tzinfo=ZoneInfo("Asia/Bangkok"))
NEW_INTRADAY_COLUMNS = {"timestamp", "bar_end", "trade_date", "open", "high", "low", "close", "session", "is_complete"}


def holm(p_values: dict[str, float], alpha: float) -> dict[str, bool]:
    """Holm step-down: reject in increasing p order while p <= alpha / (m - rank); stop at the first failure."""
    order = sorted(p_values, key=lambda k: 1.0 if p_values[k] is None else p_values[k])
    reject, m = {k: False for k in p_values}, len(p_values)
    for rank, key in enumerate(order):
        if p_values[key] is None or p_values[key] > alpha / (m - rank):
            break
        reject[key] = True
    return reject


def verdict(lam_hybrid: float, rmse_step5: list[float], rmse_step1: list[float], discovered: bool) -> dict[str, Any]:
    """E12-a. 'no information' if the locked lambda is 0; otherwise 'harms' if step 5 is worse than step 1 on
    any stock, else 'does not harm'; 'discovery' is reported on top when H2 or H3 passes Holm."""
    if lam_hybrid == 0:
        base = "ไม่มีข้อมูล"
    elif any(a > b for a, b in zip(rmse_step5, rmse_step1)):
        base = "ทำร้าย"
    else:
        base = "ไม่ทำร้าย"
    return {"verdict": base, "discovery": discovered}


def load_inputs(config: dict[str, Any]) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    """History (development + sealed) plus the new files; the new rows win where a date repeats."""
    dev, sealed = Path(config["data"]["development_root"]), Path(config["data"]["sealed_root"])
    as_date = lambda f: f.assign(trade_date=pd.to_datetime(f["trade_date"]).dt.date)
    daily = pd.concat([pd.read_parquet(dev / "official_daily.parquet"), pd.read_parquet(sealed / "official_daily.parquet"),
                       as_date(pd.read_parquet(config["new_data"]["official_daily"]))], ignore_index=True)
    daily = as_date(daily).drop_duplicates(["symbol", "trade_date"], keep="last").sort_values(["symbol", "trade_date"])
    bars = {}
    for symbol in config["symbols"]:
        new = as_date(pd.read_parquet(config["new_data"]["intraday"][symbol]))
        missing = NEW_INTRADAY_COLUMNS - set(new.columns)
        if missing:
            raise ValueError(f"{symbol}: new 1m file lacks {sorted(missing)}")
        old = as_date(pd.read_parquet(sealed / f"intraday_{symbol}.parquet"))
        old = old[~old["trade_date"].isin(set(new["trade_date"]))]
        bars[symbol] = pd.concat([old, new], ignore_index=True)
    return bars, daily


def build_rows(config: dict[str, Any], bars: dict[str, pd.DataFrame], daily: pd.DataFrame,
               variants: set[str]) -> tuple[pd.DataFrame, dict[str, np.ndarray], dict]:
    """Rows of the window for both stocks on the common days, images per variant, and what was dropped."""
    w = config["window"]
    first, last = date.fromisoformat(w["first_origin"]), date.fromisoformat(w["last_origin"])
    ledger = load_ledger(Path(config["data"]["xd_ledger"]))
    cutoff = time.fromisoformat(config["image"]["cutoff"])
    pops, dropped = {}, {}
    for symbol in config["symbols"]:
        close = daily.loc[daily["symbol"] == symbol].set_index("trade_date")["close"].astype(float).sort_index()
        pops[symbol], dropped[symbol] = reuse_population(bars[symbol], close, first, last)
    common = sorted(set.intersection(*(set(p["origin"]) for p in pops.values())))
    dropped["not_on_both_stocks"] = sorted(str(d) for p in pops.values() for d in set(p["origin"]) - set(common))
    frames, images = [], {v: [] for v in variants}
    for flag, symbol in enumerate(config["symbols"]):
        pop = pops[symbol][pops[symbol]["origin"].isin(common)].reset_index(drop=True).assign(
            validation_fold=0, segment="evaluation")
        if pop["target"].max() > date.fromisoformat(w["last_target"]):
            raise ValueError("a target is after the end of the window (E10-b)")
        data = build_dataset(symbol, pop, bars[symbol], daily, ledger, cutoff, config["xd"]["rho"])
        for v in variants:
            images[v].append(build_images(bars[symbol], pop, ImageSpec(variant=v, cutoff=cutoff,
                                                                      eps=config["image"]["eps"]))[0])
        frames.append(data.assign(symbol=symbol, flag=float(flag)))
    frame = pd.concat(frames, ignore_index=True)
    frame["origin"], frame["target"] = frame["origin"].astype(str), frame["target"].astype(str)
    return frame, {v: np.concatenate(a).astype(np.float32) for v, a in images.items()}, dropped


def predictions(bundle: dict[str, Any], frame: pd.DataFrame, images: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Final y-hat per model on the frame rows: lambda * (seed mean - mean_train). Drift is raw, B0 is 0."""
    numbers = np.column_stack([frame[FEATURE_NAMES].to_numpy(dtype=np.float64), frame["flag"]])
    out = {}
    for name, m in bundle["models"].items():
        ens = np.mean([predict_state(s, images[m["variant"]], numbers) for s in m["states"]], axis=0)
        out[name] = m["lambda"] * (ens - m["mean_train"])
    f = bundle["f0_linear"]
    x = (frame[FEATURE_NAMES].to_numpy(dtype=np.float64) - f["mu"]) / f["sd"]
    out["f0_linear"] = f["lambda"] * (f["beta"][0] + x @ f["beta"][1:] - f["mean_train"])
    out["drift"] = frame["symbol"].map(bundle["drift"]).to_numpy(dtype=np.float64)
    return out


def score(config: dict[str, Any], frame: pd.DataFrame, y_hat: dict[str, np.ndarray], bundle: dict[str, Any]) -> dict[str, Any]:
    days = sorted(set(frame["origin"]))
    grid = Grid(frame, [{"fold_id": 0, "validation_dates": days}], config["symbols"])
    on_grid = {n: v[grid.idx] for n, v in y_hat.items()}  # frame row -> (stock, day)
    st, rho, rho_alt, v = config["stats"], bundle["rho"], bundle["rho_sensitivity"], bundle["variant"]
    boot = block_indices(len(days), st["block"], st["resamples"], st["seed"])
    b0, b0_xd = grid.log_loss(grid.price(0.0, 0.0)), grid.log_loss(grid.price(0.0, rho))
    refs = {"b0": b0, "b0xd": b0_xd}
    lam = lambda n: bundle["models"][n]["lambda"] if n in bundle["models"] else bundle["f0_linear"]["lambda"]
    steps = [("drift", "2"), ("f0_linear", "3"), (f"image_{v}", "4"), (f"hybrid_{v}", "5")]
    steps += [(n, "5-sens") for n in bundle["models"] if n.startswith("hybrid_") and n != f"hybrid_{v}"]
    rows = (table_rows("b0", "0", grid, grid.price(0.0, 0.0), {"b0xd": b0_xd}, st, boot, None)
            + table_rows("b0_xd", "1", grid, grid.price(0.0, rho), refs, st, boot, None))
    for name, step in steps:
        rows += table_rows(name, step, grid, grid.price(on_grid[name], rho), refs, st, boot,
                           None if name == "drift" else lam(name))
    rows += table_rows(f"b0_xd_rho{rho_alt}", "sens", grid, grid.price(0.0, rho_alt), refs, st, boot, None)
    rows += table_rows(f"hybrid_{v}_rho{rho_alt}", "sens", grid, grid.price(on_grid[f"hybrid_{v}"], rho_alt),
                       refs, st, boot, lam(f"hybrid_{v}"))
    table = pd.DataFrame(rows)

    hybrid = grid.log_loss(grid.price(on_grid[f"hybrid_{v}"], rho)).mean(axis=0)
    f0 = grid.log_loss(grid.price(on_grid["f0_linear"], rho)).mean(axis=0)
    h2, h3 = compare(hybrid, b0_xd.mean(axis=0), st, boot), compare(hybrid, f0, st, boot)
    rejected = holm({"H2": h2["dm_p"], "H3": h3["dm_p"]}, config["holm_alpha"])
    rmse = lambda name: table[(table["model"] == name) & (table["scope"] != "pooled")]["rmse_thb"].tolist()
    return {
        "table": table, "days": len(days),
        "xd_events": {s: int((grid.xd_all[k] > 0).sum()) for k, s in enumerate(grid.symbols)},
        "H1_calendar": {"b0_xd_vs_b0_pooled_log": compare(b0_xd.mean(axis=0), b0.mean(axis=0), st, boot)},
        "H2_hybrid_vs_b0_xd": h2, "H3_hybrid_vs_f0_linear": h3, "holm_rejected": rejected,
        "E12": verdict(lam(f"hybrid_{v}"), rmse(f"hybrid_{v}"), rmse("b0_xd"), any(rejected.values())),
        "atc_jump": atc_jump_corr({s: frame[frame["symbol"] == s].reset_index(drop=True) for s in config["symbols"]},
                                  st),
    }


def run(config_path: Path, run_id: str, smoke_dir: Path | None = None) -> dict[str, Any]:
    config = yaml.safe_load(config_path.read_text())
    if smoke_dir is None:
        if datetime.now(ZoneInfo("Asia/Bangkok")) < OPEN_AFTER:
            raise RuntimeError("M3 opens after the market closes on 2026-11-20 (E10)")
        out = Path(config["artifacts"]["root"]) / run_id / "m3"
    else:
        if config["window"]["last_target"] > "2026-09-04":
            raise ValueError("--smoke runs only on data that ends by 2026-09-04")
        out = smoke_dir
    out.mkdir(parents=True, exist_ok=False)
    weights = Path(config["final_models"])
    sha = hashlib.sha256(weights.read_bytes()).hexdigest()
    if sha != config["final_models_sha256"]:
        raise ValueError("final model weights differ from the pre-registration")
    bundle = torch.load(weights, weights_only=False)  # our own file, hash checked above
    bars, daily = load_inputs(config)
    variants = {m["variant"] for m in bundle["models"].values()}
    frame, images, dropped = build_rows(config, bars, daily, variants)
    y_hat = predictions(bundle, frame, images)
    result = score(config, frame, y_hat, bundle)
    result["table"].to_csv(out / "decomposition.csv", index=False)
    frame.assign(**{f"y_hat_{n}": v for n, v in y_hat.items()}).to_parquet(out / "predictions.parquet", index=False)
    summary = {k: v for k, v in result.items() if k != "table"} | {
        "run_id": run_id, "smoke": smoke_dir is not None, "final_models_sha256": sha, "dropped": dropped,
        "inputs_sha256": {str(p): hashlib.sha256(Path(p).read_bytes()).hexdigest()
                          for p in [config["new_data"]["official_daily"], *config["new_data"]["intraday"].values()]}}
    (out / "m3_summary.json").write_text(json.dumps(summary, indent=1, default=str))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--smoke", type=Path, help="output directory of a smoke run on data ending by 2026-09-04")
    args = parser.parse_args()
    summary = run(args.config, args.run_id, args.smoke)
    print(json.dumps({k: summary[k] for k in ("days", "xd_events", "holm_rejected", "E12")}, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
