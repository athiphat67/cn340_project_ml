"""Task 3 v7 M2: build the reuse rows, train the final models (E9-b), H1 on reuse (E10-c).

    build   origins 2025-08-25 .. 2026-09-03 from the development + sealed partitions (E16: M2-a), same
            labels, F0-v7 and images as M0; H1 (B0+XD against B0) on these rows
    train   every final model on all origins up to 2026-09-03 (pre2021 + dev + reuse): 20% time-tail
            inner-val, one session gap, scalers on inner-train, 10 seeds, no refit; lambda and the variant
            come from E15 and are never re-estimated

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions7.pipeline.m2 \
        --config src/task3/versions7/configs/m2.yaml --run-id v7-m2-YYYYMMDD-a --stage build

Only this module may read `sealed/` (E16: M2-a). No model is scored on the reuse rows: they are training
rows of the final model (E10-c). The reuse population uses the E13-c rule of `m0.extension_population`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from datetime import date, time, timedelta
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
import yaml

from src.task3.versions7.pipeline.features import FEATURE_NAMES
from src.task3.versions7.pipeline.images import ImageSpec
from src.task3.versions7.pipeline.m0 import build_dataset, build_images, extension_population, log_rmse_pooled, score
from src.task3.versions7.pipeline.m1 import IMAGE_VARIANTS, fit_predict, inner_split, load_data
from src.task3.versions7.pipeline.xd import load_ledger


def _read(path: Path) -> pd.DataFrame:
    return pd.read_parquet(path)  # sealed allowed here only (E16: M2-a)


def reuse_population(bars: pd.DataFrame, close: pd.Series, first: date, last: date) -> tuple[pd.DataFrame, dict]:
    """E13-c rule on [first, last]: daily and 1m calendars agree, ATC close = daily close on t and t+1."""
    pop, dropped = extension_population(bars, close, last + timedelta(days=1))
    keep = pop[(pop["origin"] >= first) & (pop["origin"] <= last)].reset_index(drop=True)
    return keep, {d: r for d, r in dropped.items() if first <= date.fromisoformat(d) <= last}


def build(config: dict[str, Any], out: Path) -> dict[str, Any]:
    dev, sealed = Path(config["data"]["development_root"]), Path(config["data"]["sealed_root"])
    daily = pd.concat([_read(dev / "official_daily.parquet"), _read(sealed / "official_daily.parquet")],
                      ignore_index=True)
    ledger = load_ledger(Path(config["data"]["xd_ledger"]))
    cutoff, rho = time.fromisoformat(config["image"]["cutoff"]), config["xd"]["rho"]
    first, last = (date.fromisoformat(config["reuse"][k]) for k in ("first_origin", "last_origin"))
    out.mkdir(parents=True)
    frames, summary = {}, {"symbols": {}}
    for symbol in config["symbols"]:
        bars = pd.concat([_read(dev / f"intraday_{symbol}.parquet"), _read(sealed / f"intraday_{symbol}.parquet")],
                         ignore_index=True)
        close = daily.loc[daily["symbol"] == symbol].set_index("trade_date")["close"].astype(float).sort_index()
        pop, dropped = reuse_population(bars, close, first, last)
        population = pop.assign(validation_fold=-2, segment="reuse")
        data = build_dataset(symbol, population, bars, daily, ledger, cutoff, rho)
        data.to_parquet(out / f"dataset_{symbol}.parquet", index=False)
        for variant in IMAGE_VARIANTS:
            images, facts = build_images(bars, population, ImageSpec(variant=variant, cutoff=cutoff,
                                                                     eps=config["image"]["eps"]))
            np.save(out / f"images_{variant}_{symbol}.npy", images)
            facts.assign(segment="reuse").to_parquet(out / f"facts_{variant}_{symbol}.parquet", index=False)
            if not np.isfinite(images).all():
                raise ValueError(f"{symbol}/{variant}: non-finite image")
        frames[symbol] = data
        summary["symbols"][symbol] = {"origins": len(data), "first": str(data["origin"].min()),
                                      "last": str(data["origin"].max()), "dropped": dropped,
                                      "h1_b0_vs_b0_xd": score(data, rho)}
    same_days = len({tuple(f["origin"]) for f in frames.values()}) == 1
    summary["h1_pooled_log"] = log_rmse_pooled(frames, rho) if same_days else "stocks differ in days"
    (out / "build_summary.json").write_text(json.dumps(summary, indent=1, default=str))
    return summary


def final_data(config: dict[str, Any], build_dir: Path) -> dict[str, Any]:
    """M0 rows (pre2021 + dev) and the reuse rows stacked, same layout as `m1.load_data`."""
    parts = [load_data({"m0_run": config["m0_run"], "symbols": config["symbols"]}),
             load_data({"m0_run": str(build_dir), "symbols": config["symbols"]})]
    frame = pd.concat([p["frame"] for p in parts], ignore_index=True)
    if frame.duplicated(["symbol", "origin"]).any():
        raise ValueError("an origin appears in both the M0 and the reuse rows")
    if frame["target"].max() > config["reuse"]["last_target"]:
        raise ValueError("a target is after the last label of the final model (E9-b)")
    return {"frame": frame, "image": {v: np.concatenate([p["image"][v] for p in parts]) for v in IMAGE_VARIANTS},
            "numbers": np.concatenate([p["numbers"] for p in parts]), "f0": np.concatenate([p["f0"] for p in parts])}


def final_rows(frame: pd.DataFrame, cfg: dict[str, Any]) -> dict[str, np.ndarray]:
    """E9-b: every row trains; inner-val = last 20% of dates, one session gap; nothing is held out."""
    parts = inner_split(sorted(set(frame["origin"])), cfg["val_share"], cfg["gap_sessions"])
    pick = lambda dates: np.flatnonzero(frame["origin"].isin(dates).to_numpy())
    return {"train": np.arange(len(frame)), "inner_train": pick(parts["inner_train"]), "gap": pick(parts["gap"]),
            "inner_val": pick(parts["inner_val"]), "val": np.array([], dtype=int)}


_STATE: dict[str, Any] = {}


def _init_worker(config: dict[str, Any], build_dir: str) -> None:
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(1)
    data = final_data(config, Path(build_dir))
    _STATE.update(config=config, data=data, rows=final_rows(data["frame"], config["inner_split"]))


def _job(spec: tuple[str, str, str, int]) -> dict[str, Any]:
    kind, variant, label, seed = spec
    result = fit_predict(_STATE["data"], _STATE["rows"], kind, variant, label, seed, _STATE["config"]["train"])
    return {"spec": spec, "y_hat": result["y_hat"], "state": result["state"],
            "info": {k: result[k] for k in ("epochs_run", "best_epoch", "inner_val_mse", "inner_val_zero_mse")}}


def model_specs(config: dict[str, Any]) -> dict[str, tuple[str, str, str]]:
    """Name -> (kind, variant, label) of every CNN the final model needs (M2 step 1)."""
    v, other = config["variant"], [x for x in config["variants"] if x != config["variant"]]
    specs = {f"image_{v}": ("image", v, "y_adj"), f"hybrid_{v}": ("hybrid", v, "y_adj"),
             f"hybrid_{config['sensitivity_image']}": ("hybrid", config["sensitivity_image"], "y_adj"),
             f"hybrid_{v}_nodiv": ("hybrid", v, "y")}
    specs.update({f"hybrid_{o}": ("hybrid", o, "y_adj") for o in other})
    return specs


def train(config: dict[str, Any], out: Path, build_dir: Path) -> dict[str, Any]:
    weights = Path(config["final_models"])
    if weights.exists():
        raise FileExistsError(f"{weights} already exists")
    lam_doc = json.loads(Path(config["m1_lambda"]).read_text())
    if lam_doc["chosen_variant"] != config["variant"]:
        raise ValueError("config variant differs from the M1 lock (E15)")
    lambdas = {name: m["lambda"] for name, m in lam_doc["models"].items()}

    _init_worker(config, str(build_dir))
    data, rows, frame = _STATE["data"], _STATE["rows"], _STATE["data"]["frame"]
    specs = model_specs(config)
    jobs = [(*spec, seed) for spec in specs.values() for seed in config["seeds"]]
    pool = ProcessPoolExecutor(config["workers"], mp_context=get_context("spawn"),
                               initializer=_init_worker, initargs=(config, str(build_dir)))
    results = {}
    for n, r in enumerate(pool.map(_job, jobs), 1):
        results[r["spec"]] = r
        i = r["info"]
        print(f"[{n}/{len(jobs)}] {r['spec']}: epochs {i['epochs_run']} best {i['best_epoch']} "
              f"val {i['inner_val_mse']:.4f} (zero {i['inner_val_zero_mse']:.4f})", flush=True)
    pool.shutdown()

    models, runs = {}, []
    for name, (kind, variant, label) in specs.items():
        seeds = [results[(kind, variant, label, s)] for s in config["seeds"]]
        ens = np.mean([r["y_hat"] for r in seeds], axis=0)  # every row is a training row (E5-b)
        models[name] = {"kind": kind, "variant": variant, "label": label, "lambda": lambdas[name],
                        "mean_train": float(ens.mean()), "states": [r["state"] for r in seeds]}
        runs += [{"model": name, "seed": s, **r["info"]} for s, r in zip(config["seeds"], seeds)]

    x = data["f0"]
    mu, sd = x.mean(axis=0), x.std(axis=0) + 1e-8
    a = np.column_stack([np.ones(len(x)), (x - mu) / sd])
    beta = np.linalg.lstsq(a, frame["y_adj"].to_numpy(), rcond=None)[0]
    bundle = {
        "symbols": config["symbols"], "feature_names": FEATURE_NAMES, "variant": config["variant"],
        "rho": config["xd"]["rho"], "rho_sensitivity": config["xd"]["rho_sensitivity"],
        "models": models,
        "f0_linear": {"beta": beta, "mu": mu, "sd": sd, "mean_train": float((a @ beta).mean()),
                      "lambda": lambdas["f0_linear"]},
        "drift": {s: float(frame.loc[frame["symbol"] == s, "y_adj"].mean()) for s in config["symbols"]},
        "train_rows": {s: int((frame["symbol"] == s).sum()) for s in config["symbols"]},
        "last_target": config["reuse"]["last_target"],
    }
    weights.parent.mkdir(parents=True, exist_ok=True)
    torch.save(bundle, weights)
    sha = hashlib.sha256(weights.read_bytes()).hexdigest()
    split = {k: int(len(v)) for k, v in rows.items()}
    summary = {"final_models": str(weights), "sha256": sha, "rows": split,
               "inner_val_first": str(frame["origin"].iloc[rows["inner_val"]].min()),
               "train_origin_range": [str(frame["origin"].min()), str(frame["origin"].max())],
               "lambda": {n: m["lambda"] for n, m in models.items()} | {"f0_linear": lambdas["f0_linear"]},
               "mean_train": {n: m["mean_train"] for n, m in models.items()} | {"f0_linear": bundle["f0_linear"]["mean_train"]},
               "drift": bundle["drift"], "f0_coefficients": dict(zip(FEATURE_NAMES, map(float, beta[1:]))), "runs": runs}
    (out / "train_summary.json").write_text(json.dumps(summary, indent=1, default=str))
    return summary


def run(config_path: Path, run_id: str, stage: str) -> None:
    config = yaml.safe_load(config_path.read_text())
    out = Path(config["artifacts"]["root"]) / run_id / "m2"
    build_dir = out / "reuse_rows"
    if stage == "build":
        print(json.dumps(build(config, build_dir), indent=1, default=str))
    else:
        s = train(config, out, build_dir)
        print(json.dumps({k: v for k, v in s.items() if k != "runs"}, indent=1, default=str))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--stage", choices=["build", "train"], required=True)
    args = parser.parse_args()
    run(args.config, args.run_id, args.stage)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
