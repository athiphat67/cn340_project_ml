"""Task 3 v7 secondary check (E17): models that never saw the reuse window, scored on it.

Same models, lambda, variant, rho and seeds as the M2 final models (E15), but trained only on the
rows up to origin 2025-08-22 (pre2021 + dev, last label 2025-08-25, like v6). They are scored on the
reuse rows built in M2 (origin 2025-08-25 .. 2026-09-03). Not clean: v5.2 and v6 opened this window
and the v7 design was fixed after seeing the v6 result. Not in Holm, changes no locked value.

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions7.analysis.reuse_secondary \
        --config src/task3/versions7/analysis/reuse_secondary.yaml --run-id v7-secondary-reuse-YYYYMMDD-a

Lives outside pipeline/, configs/ and registries/ so `git diff v7-m2-prereg` of those stays empty.
Training and scoring reuse `m1.fit_predict`, `m2.final_rows` / `model_specs` and `m3.predictions` / `score`.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
import yaml

from src.task3.versions7.pipeline.features import FEATURE_NAMES
from src.task3.versions7.pipeline.m1 import fit_predict, load_data
from src.task3.versions7.pipeline.m2 import final_rows, model_specs
from src.task3.versions7.pipeline.m3 import predictions, score


def check_split(train: pd.DataFrame, test: pd.DataFrame) -> None:
    """The training rows must end before the first test origin and never include reuse rows."""
    if set(train["segment"]) - {"pre2021", "dev"}:
        raise ValueError(f"training rows contain segments {set(train['segment'])}")
    if train["target"].max() > test["origin"].min():
        raise ValueError("a training label is after the first test origin")
    if train["origin"].max() >= test["origin"].min():
        raise ValueError("a training origin is not before the first test origin")


_STATE: dict[str, Any] = {}


def _init_worker(config: dict[str, Any]) -> None:
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(1)
    data = load_data({"m0_run": config["m0_run"], "symbols": config["symbols"]})
    _STATE.update(config=config, data=data, rows=final_rows(data["frame"], config["inner_split"]))


def _job(spec: tuple[str, str, str, int]) -> dict[str, Any]:
    kind, variant, label, seed = spec
    r = fit_predict(_STATE["data"], _STATE["rows"], kind, variant, label, seed, _STATE["config"]["train"])
    return {"spec": spec, "y_hat": r["y_hat"], "state": r["state"],
            "info": {k: r[k] for k in ("epochs_run", "best_epoch", "inner_val_mse", "inner_val_zero_mse")}}


def run(config_path: Path, run_id: str) -> dict[str, Any]:
    config = yaml.safe_load(config_path.read_text())
    out = Path(config["artifacts"]["root"]) / run_id / "secondary"
    out.mkdir(parents=True)
    train_data = load_data({"m0_run": config["m0_run"], "symbols": config["symbols"]})
    test = load_data({"m0_run": config["reuse_rows"], "symbols": config["symbols"]})
    check_split(train_data["frame"], test["frame"])
    frame = train_data["frame"]

    lam_doc = json.loads(Path(config["m1_lambda"]).read_text())
    if lam_doc["chosen_variant"] != config["variant"]:
        raise ValueError("config variant differs from the M1 lock (E15)")
    lambdas = {name: m["lambda"] for name, m in lam_doc["models"].items()}

    specs = model_specs(config)
    jobs = [(*spec, seed) for spec in specs.values() for seed in config["seeds"]]
    pool = ProcessPoolExecutor(config["workers"], mp_context=get_context("spawn"),
                               initializer=_init_worker, initargs=(config,))
    results = {}
    for n, r in enumerate(pool.map(_job, jobs), 1):
        results[r["spec"]] = r
        i = r["info"]
        print(f"[{n}/{len(jobs)}] {r['spec']}: epochs {i['epochs_run']} best {i['best_epoch']}", flush=True)
    pool.shutdown()

    models = {}
    for name, (kind, variant, label) in specs.items():
        seeds = [results[(kind, variant, label, s)] for s in config["seeds"]]
        ens = np.mean([r["y_hat"] for r in seeds], axis=0)  # every row is a training row (E5-b)
        models[name] = {"kind": kind, "variant": variant, "label": label, "lambda": lambdas[name],
                        "mean_train": float(ens.mean()), "states": [r["state"] for r in seeds]}
    x = train_data["f0"]
    mu, sd = x.mean(axis=0), x.std(axis=0) + 1e-8
    a = np.column_stack([np.ones(len(x)), (x - mu) / sd])
    beta = np.linalg.lstsq(a, frame["y_adj"].to_numpy(), rcond=None)[0]
    bundle = {"variant": config["variant"], "rho": config["xd"]["rho"], "rho_sensitivity": config["xd"]["rho_sensitivity"],
              "models": models,
              "f0_linear": {"beta": beta, "mu": mu, "sd": sd, "mean_train": float((a @ beta).mean()),
                            "lambda": lambdas["f0_linear"]},
              "drift": {s: float(frame.loc[frame["symbol"] == s, "y_adj"].mean()) for s in config["symbols"]}}
    torch.save(bundle, out / "secondary_models.pt")

    y_hat = predictions(bundle, test["frame"], test["image"])
    result = score(config, test["frame"], y_hat, bundle)
    result["table"].to_csv(out / "decomposition.csv", index=False)
    summary = {k: v for k, v in result.items() if k != "table"} | {
        "run_id": run_id, "status": "secondary, not clean, not in Holm (E17)",
        "train_rows": int(len(frame)), "train_origin_range": [frame["origin"].min(), frame["origin"].max()],
        "test_origin_range": [test["frame"]["origin"].min(), test["frame"]["origin"].max()],
        "lambda": {n: m["lambda"] for n, m in models.items()},
        "epochs": {f"{k[0]}_{k[1]}_{k[2]}": {"best_epoch_median": float(np.median(
            [results[(k[0], k[1], k[2], s)]["info"]["best_epoch"] for s in config["seeds"]]))} for k in set(specs.values())}}
    (out / "secondary_summary.json").write_text(json.dumps(summary, indent=1, default=str))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    s = run(args.config, args.run_id)
    print(json.dumps({k: s[k] for k in ("days", "train_rows", "xd_events", "holm_rejected")}, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
