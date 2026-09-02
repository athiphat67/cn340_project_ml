"""P4.5 bake-off runner and P5 experiment records for Task 2.

Usage::

    python -m task2.run_experiment --config config_task2_v1.yaml --model mlp --symbol KBANK --seed 42
    python -m task2.run_experiment --config config_task2.yaml    --model mlp --symbol KBANK --seed 42

Every run trains on the **train split only**, selects the decision threshold
on validation (fixed ``evaluation.threshold`` when no ``threshold_sweep`` is
configured; swept on validation otherwise), and evaluates **train and
validation only** -- the test split is excluded from the pipeline since the
2026-08-27 bake-off restart to prevent test leakage.  Each run appends one row
to ``reports/leaderboard_v{version}.csv`` and writes an experiment JSON plus a
joblib model bundle, both tagged with the config ``pipeline_version``
(``v1`` or ``v2``).  Implemented models: ``mlp``, ``gru``.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import subprocess
from pathlib import Path

import numpy as np

from v2_arch.config import config_hash, get_section, load_config
from v2_arch.evaluate import evaluate, select_threshold
from v2_arch.models import torch_training as tt
from v2_arch.models.torch_gru import load_model_from_bundle as load_gru_bundle
from v2_arch.models.torch_gru import train_gru
from v2_arch.models.torch_mlp import load_model_from_bundle as load_mlp_bundle
from v2_arch.models.torch_mlp import train_mlp
from v2_arch.pipeline import assemble_symbol_dataset, gru_window_dataset

LEADERBOARD_COLUMNS = [
    "run_ts",
    "symbol",
    "model",
    "pipeline_version",
    "train_balanced_accuracy",
    "train_accuracy",
    "train_f1_up",
    "val_balanced_accuracy",
    "val_accuracy",
    "val_f1_up",
    "val_threshold",
    "pos_weight",
    "seed",
    "config_hash",
    "commit",
]
MODEL_CHOICES = ["majority", "logreg", "svm", "rf", "hgb", "lgbm", "xgb", "knn", "mlp", "gru"]
IMPLEMENTED_MODELS = ("mlp", "gru")
LEADERBOARD_FILE = "leaderboard_v2.csv"


def git_commit() -> str:
    """Short HEAD hash; ``unknown`` outside a git worktree."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        return out.stdout.strip()
    except Exception:
        return "unknown"


def _build_threshold_grid(cfg: dict) -> list[float]:
    """Build the sweep grid from evaluation.threshold_sweep config."""
    sweep = get_section(cfg, "evaluation").get("threshold_sweep", {})
    start = float(sweep.get("start", 0.30))
    stop = float(sweep.get("stop", 0.70))
    step = float(sweep.get("step", 0.02))
    grid = np.arange(start, stop + step * 0.5, step).round(4).tolist()
    return grid


def _select_threshold(cfg: dict, y_true, proba) -> tuple[float, dict]:
    """Return (threshold, metrics-at-threshold).

    When ``evaluation.threshold_sweep`` is configured the grid is swept on
    validation only; otherwise the fixed ``evaluation.threshold`` is used.
    """
    eval_cfg = get_section(cfg, "evaluation")
    if "threshold_sweep" in eval_cfg:
        grid = _build_threshold_grid(cfg)
        thr_metric = eval_cfg.get("threshold_metric", "balanced_accuracy")
        selected = select_threshold(y_true, proba, grid, primary_metric=thr_metric)
        return float(selected["threshold"]), selected["metrics"]
    threshold = float(eval_cfg.get("threshold", 0.5))
    return threshold, evaluate(y_true, proba, threshold=threshold)


def _run_torch_candidate(model_name: str, symbol: str, cfg: dict, seed: int, device: str | None):
    ds = assemble_symbol_dataset(cfg, symbol)
    training_cfg = get_section(cfg, "training")
    model_cfg = dict(get_section(get_section(cfg, "models"), model_name))
    resolved = tt.resolve_device(device)
    tt.set_all_seeds(seed)

    if model_name == "mlp":
        model, bundle = train_mlp(
            ds["train"]["X"], ds["train"]["y"],
            ds["valid"]["X"], ds["valid"]["y"],
            {"training": training_cfg, **model_cfg},
            seed, feature_names=ds["feature_names"], device=str(resolved),
        )
        scaler = tt.Standardizer.from_state(bundle["scaler"])

        def proba_of(X):
            return tt.predict_proba_up(model, scaler.transform(X), resolved)

        train_X, train_y, valid_X = ds["train"]["X"], ds["train"]["y"], ds["valid"]["X"]
    else:
        windows = gru_window_dataset(ds, seq_len=int(model_cfg.get("seq_len", 20)))
        model, bundle = train_gru(
            windows["train"]["X"], windows["train"]["y"],
            windows["valid"]["X"], windows["valid"]["y"],
            {"training": training_cfg, **model_cfg},
            seed, feature_names=ds["feature_names"], device=str(resolved),
        )
        scaler = tt.Standardizer.from_state(bundle["scaler"])

        def proba_of(Xw):
            scaled = scaler.transform(Xw.reshape(-1, Xw.shape[-1])).reshape(Xw.shape)
            return tt.predict_proba_up(model, scaled, resolved)

        train_X, train_y, valid_X = (
            windows["train"]["X"], windows["train"]["y"], windows["valid"]["X"]
        )

    threshold, val_metrics = _select_threshold(cfg, ds["valid"]["y"], proba_of(valid_X))
    train_metrics = evaluate(train_y, proba_of(train_X), threshold=threshold)

    pw = bundle.get("pos_weight")

    return model, bundle, ds, train_metrics, val_metrics, str(resolved), threshold, pw


def get_symbol(cfg: dict) -> str:
    return str(cfg["data"]["symbols"][0])


def append_leaderboard_row(path: Path, row: dict) -> None:
    """Append one run to the CSV leaderboard; creates the file with a header."""
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        if is_new:
            writer.writerow(LEADERBOARD_COLUMNS)
        writer.writerow([row[column] for column in LEADERBOARD_COLUMNS])


def run_experiment(config_path: str, symbol: str, model: str, seed: int | None, device: str | None) -> dict:
    """Train one candidate on one symbol; write bundle + JSON + leaderboard row."""
    if model not in IMPLEMENTED_MODELS:
        raise NotImplementedError(
            f"model '{model}' is not implemented yet (implemented: {IMPLEMENTED_MODELS}); "
            "P3 sklearn builders are pending team scope approval"
        )
    cfg = load_config(config_path)
    symbols = [str(s) for s in get_section(cfg, "data")["symbols"]]
    if symbol not in symbols:
        raise ValueError(f"symbol '{symbol}' not in configured symbols {symbols}")
    seed = int(seed if seed is not None else cfg["seed"])
    version = str(cfg.get("pipeline_version", "v2"))

    paths = get_section(cfg, "paths")
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    artifacts_dir = Path(paths["artifacts_dir"])
    experiments_dir = Path(paths["experiments_dir"])
    reports_dir = Path(paths["reports_dir"])

    _, bundle, ds, train_metrics, val_metrics, device_used, threshold, pw = _run_torch_candidate(
        model, symbol, cfg, seed, device,
    )

    bundle["threshold"] = threshold
    if ds.get("winsorizer_state") is not None:
        bundle["winsorizer"] = ds["winsorizer_state"]
    bundle_path = tt.save_bundle(bundle, artifacts_dir / f"{stamp}_{symbol}_{model}_{version}.joblib")

    features_cfg = get_section(cfg, "features")
    record = {
        "task": "task2",
        "pipeline_version": version,
        "symbol": symbol,
        "model": model,
        "seed": seed,
        "device": device_used,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "interval": ds["interval"],
        "feature_groups_enabled": ds["feature_groups_enabled"],
        "feature_names": ds["feature_names"],
        "split_windows": ds["windows"],
        "split_counts": {label: int(len(ds[label]["y"])) for label in ds["splits"]},
        "train_up_share": ds["train_up_share"],
        "threshold": threshold,
        "threshold_sweep": get_section(cfg, "evaluation").get("threshold_sweep"),
        "threshold_metric": get_section(cfg, "evaluation").get("threshold_metric", "balanced_accuracy"),
        "pos_weight": pw,
        "winsorize_config": features_cfg.get("winsorize"),
        "rolling_zscore_config": features_cfg.get("rolling_zscore"),
        "hyperparameters": {
            "training": get_section(cfg, "training"),
            "model": dict(get_section(get_section(cfg, "models"), model)),
        },
        "train_metrics": train_metrics,
        "val_metrics": val_metrics,
        "config_hash": config_hash(cfg),
        "git_commit": git_commit(),
        "bundle_path": str(bundle_path),
    }
    experiments_dir.mkdir(parents=True, exist_ok=True)
    json_path = experiments_dir / f"{stamp}_{symbol}_{model}_{version}.json"
    json_path.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")

    pw_str = f"{pw:.6f}" if pw is not None else ""
    append_leaderboard_row(
        reports_dir / f"leaderboard_{version}.csv",
        {
            "run_ts": record["created_at"],
            "symbol": symbol,
            "model": model,
            "pipeline_version": version,
            "train_balanced_accuracy": f"{train_metrics['balanced_accuracy']:.6f}",
            "train_accuracy": f"{train_metrics['accuracy']:.6f}",
            "train_f1_up": f"{train_metrics['f1_up']:.6f}",
            "val_balanced_accuracy": f"{val_metrics['balanced_accuracy']:.6f}",
            "val_accuracy": f"{val_metrics['accuracy']:.6f}",
            "val_f1_up": f"{val_metrics['f1_up']:.6f}",
            "val_threshold": f"{threshold:.6f}",
            "pos_weight": pw_str,
            "seed": seed,
            "config_hash": record["config_hash"],
            "commit": record["git_commit"],
        },
    )
    return {"record": record, "json_path": json_path, "bundle_path": bundle_path}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Task 2 single-candidate experiment runner")
    parser.add_argument("--config", default=None, help="path to task2 YAML config")
    parser.add_argument("--symbol", required=True, help="KBANK or ADVANC")
    parser.add_argument("--model", required=True, choices=MODEL_CHOICES)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--device", default=None, help="force 'cpu' or 'cuda'")
    args = parser.parse_args(argv)

    if args.model not in IMPLEMENTED_MODELS:
        parser.error(f"model '{args.model}' is listed in the guide but not built yet "
                     f"(implemented: {', '.join(IMPLEMENTED_MODELS)})")
    config_path = args.config or str(Path(__file__).with_name("config_task2.yaml"))
    result = run_experiment(config_path, args.symbol, args.model, args.seed, args.device)
    record = result["record"]
    train = record["train_metrics"]
    val = record["val_metrics"]
    print(
        f"[{args.symbol}/{args.model}/{record['pipeline_version']}] threshold={record['threshold']:.4f} "
        f"| train_balanced_accuracy={train['balanced_accuracy']:.4f} train_accuracy={train['accuracy']:.4f} | "
        f"val_balanced_accuracy={val['balanced_accuracy']:.4f} val_accuracy={val['accuracy']:.4f}"
    )
    print(f"experiment: {result['json_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())