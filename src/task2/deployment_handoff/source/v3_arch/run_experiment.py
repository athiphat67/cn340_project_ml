"""v3 run seam (Seam B): train MLP/GRU, write bundle + experiment JSON + leaderboard.

Every run trains on the **train split only**, selects the decision threshold on
validation, and evaluates **train and validation only** (no test split; the v3
splitter never creates one). Each run appends a row to ``leaderboard_v3.csv`` and
writes a joblib bundle plus an experiment JSON, tagged with ``pipeline_version v3``.

``--ensemble-size N`` trains N members on sequential seeds (default 42,43,44)
whose state dicts share one train-fitted scaler in a single bundle; prediction
averages raw sigmoid probabilities. ``--optimize`` delegates to Optuna HPO.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import subprocess
from pathlib import Path

import numpy as np

from v3_arch import feature_selection as fsel
from v3_arch.config import config_hash, get_section, load_config
from v3_arch.evaluate import evaluate, select_threshold
from v3_arch.models import torch_training as tt
from v3_arch.models.torch_gru import build_gru_from_bundle, train_gru
from v3_arch.models.torch_mlp import build_mlp_from_bundle, train_mlp
from v3_arch.pipeline import assemble_symbol_dataset, gru_window_dataset, restrict_feature_subset

LEADERBOARD_COLUMNS = [
    "run_ts",
    "symbol",
    "model",
    "pipeline_version",
    "ensemble_size",
    "train_balanced_accuracy",
    "train_accuracy",
    "train_f1_up",
    "val_balanced_accuracy",
    "val_accuracy",
    "val_f1_up",
    "val_threshold",
    "seed",
    "config_hash",
    "commit",
    "n_features",
    "selection_method",
]
MODEL_CHOICES = ["mlp", "gru"]
IMPLY_MODELS = ("mlp", "gru")
LEADERBOARD_FILE = "leaderboard_v3.csv"
DEFAULT_ENSEMBLE_SEEDS = [42, 43, 44]


def git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        )
        return out.stdout.strip()
    except Exception:
        return "unknown"


def _build_threshold_grid(cfg: dict) -> list[float]:
    sweep = get_section(cfg, "evaluation").get("threshold_sweep", {})
    start = float(sweep.get("start", 0.30))
    stop = float(sweep.get("stop", 0.70))
    step = float(sweep.get("step", 0.02))
    return np.arange(start, stop + step * 0.5, step).round(4).tolist()


def _choose_threshold(cfg: dict, y_true, proba) -> tuple[float, dict]:
    eval_cfg = get_section(cfg, "evaluation")
    if "threshold_sweep" in eval_cfg:
        grid = _build_threshold_grid(cfg)
        metric = eval_cfg.get("threshold_metric", "balanced_accuracy")
        selected = select_threshold(y_true, proba, grid, primary_metric=metric)
        return float(selected["threshold"]), selected["metrics"]
    threshold = float(eval_cfg.get("threshold", 0.5))
    return threshold, evaluate(y_true, proba, threshold=threshold)


def _resolve_selection(cfg: dict, symbol: str, model: str, ds: dict, device: str | None) -> dict:
    """Run (or load a scoped cache of) backward feature selection.

    The cached record is reused only when its embedded scoped key still matches
    the current config; otherwise selection is re-run and the cache refreshed.
    """
    sel = fsel.selection_config(cfg)
    cache_enabled = bool(sel.get("cache", True))
    key = fsel.scoped_cache_key(cfg, symbol, model, device=device)
    path = fsel.selection_cache_path(cfg, symbol, model)
    if cache_enabled:
        cached = fsel.load_selection_cache(path, expected_key=key)
        if cached is not None:
            cached = dict(cached)
            cached["cache_hit"] = True
            return cached
    record = fsel.run_selection(cfg, ds, symbol, model, device=device)
    record["cache_hit"] = False
    if cache_enabled:
        fsel.write_selection_cache(path, key, record)
    return record


def _selection_method(record: dict) -> str:
    sel = record.get("feature_selection")
    return sel.get("method", "none") if sel else "none"


def _train_members(model_name: str, ds: dict, model_cfg: dict, training_cfg: dict, seeds: list[int], device: str | None, report_step=None):
    """Train ensemble members; returns (members[csv], bundles[list], scaler_state)."""
    members = []
    bundles = []
    scaler_state = None
    for seed in seeds:
        if model_name == "mlp":
            Xtr, ytr, wtr = ds["train"]["X"], ds["train"]["y"], ds["train"]["weight"]
            Xva, yva, wva = ds["valid"]["X"], ds["valid"]["y"], ds["valid"]["weight"]
            model, bundle = train_mlp(
                Xtr, ytr, wtr, Xva, yva, wva,
                {"training": training_cfg, **model_cfg},
                seed, feature_names=ds["feature_names"], device=device, report_step=report_step,
            )
            scaler_state = bundle["scaler"]
        else:
            seq_len = int(model_cfg.get("seq_len", 20))
            windows = gru_window_dataset(ds, seq_len)
            model, bundle = train_gru(
                windows["train"]["X"], windows["train"]["y"], windows["train"]["weight"],
                windows["valid"]["X"], windows["valid"]["y"], windows["valid"]["weight"],
                {"training": training_cfg, **model_cfg},
                seed, feature_names=ds["feature_names"], device=device, report_step=report_step,
            )
            scaler_state = bundle["scaler"]
        members.append(model)
        bundles.append(bundle)
    return members, bundles, scaler_state


def run_experiment(
    config_path: str,
    symbol: str,
    model: str,
    seed: int | None = None,
    device: str | None = None,
    ensemble_size: int = 1,
    report_step=None,
) -> dict:
    """Train one symbol/model and write bundle + JSON + leaderboard row."""
    if model not in IMPLY_MODELS:
        raise NotImplementedError(f"model '{model}' is not implemented (implemented: {IMPLY_MODELS})")
    cfg = load_config(config_path)
    symbols = [str(s) for s in get_section(cfg, "data")["symbols"]]
    if symbol not in symbols:
        raise ValueError(f"symbol '{symbol}' not in configured symbols {symbols}")
    version = str(cfg.get("pipeline_version", "v3"))

    ens_cfg = get_section(cfg, "ensemble")
    base_seed = seed if seed is not None else int(cfg.get("seed", 42))
    if ensemble_size > 1:
        seeds = list(ens_cfg.get("seeds", DEFAULT_ENSEMBLE_SEEDS))[:ensemble_size]
        if seed is not None:
            seeds = [seed + i for i in range(ensemble_size)]
    else:
        seeds = [base_seed]
    if not seeds:
        raise ValueError("no ensemble seeds resolved")

    paths = get_section(cfg, "paths")
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    artifacts_dir = Path(paths["artifacts_dir"])
    experiments_dir = Path(paths["experiments_dir"])
    reports_dir = Path(paths["reports_dir"])

    ds = assemble_symbol_dataset(cfg, symbol)

    selection_record = None
    if bool(fsel.selection_config(cfg).get("enabled", False)):
        selection_record = _resolve_selection(cfg, symbol, model, ds, device)
        ds = restrict_feature_subset(ds, selection_record["selected_features"])

    training_cfg = dict(get_section(cfg, "training"))
    model_cfg = dict(get_section(get_section(cfg, "models"), model))

    members, bundles, scaler_state = _train_members(model, ds, model_cfg, training_cfg, seeds, device, report_step=report_step)
    resolved = str(tt.resolve_device(device))

    # ---- selection + metrics on averaged probabilities ----
    if model == "mlp":
        scaler = tt.QuantileScaler.from_state(scaler_state)
        train_X, valid_X = ds["train"]["X"], ds["valid"]["X"]
        ensemble_scaled = lambda Xa: np.stack(
            [tt.predict_proba_up(m, scaler.transform(Xa), tt.resolve_device(device)) for m in members]
        ).mean(axis=0)
        train_proba = ensemble_scaled(train_X)
        valid_proba = ensemble_scaled(valid_X)
    else:
        seq_len = int(model_cfg.get("seq_len", 20))
        windows = gru_window_dataset(ds, seq_len)
        scaler = tt.QuantileScaler.from_state(scaler_state)
        train_proba = np.stack(
            [tt.predict_proba_up(m, scaler.transform(windows["train"]["X"].reshape(-1, windows["train"]["X"].shape[-1])).reshape(windows["train"]["X"].shape), tt.resolve_device(device)) for m in members]
        ).mean(axis=0)
        valid_proba = np.stack(
            [tt.predict_proba_up(m, scaler.transform(windows["valid"]["X"].reshape(-1, windows["valid"]["X"].shape[-1])).reshape(windows["valid"]["X"].shape), tt.resolve_device(device)) for m in members]
        ).mean(axis=0)
        train_y, valid_y = windows["train"]["y"], windows["valid"]["y"]

    train_y = ds["train"]["y"] if model == "mlp" else windows["train"]["y"]
    valid_y = ds["valid"]["y"] if model == "mlp" else windows["valid"]["y"]

    threshold, val_metrics = _choose_threshold(cfg, valid_y, valid_proba)
    train_metrics = evaluate(train_y, train_proba, threshold=threshold)

    bundle = _make_ensemble_bundle(
        model, bundles, scaler_state, feature_names=ds["feature_names"],
        seeds=seeds, symbols=[symbol], ensemble_size=len(members),
        threshold=threshold, seed=seeds[0], device=resolved, model_cfg=model_cfg,
    )
    bundle_path = tt.save_bundle(bundle, artifacts_dir / f"{stamp}_{symbol}_{model}_{version}.joblib")

    record = _make_record(
        cfg, symbol, model, seeds, version, ds, train_metrics, val_metrics,
        threshold, resolved, bundle_path, model_cfg, bundles,
    )
    record["feature_selection"] = selection_record
    experiments_dir.mkdir(parents=True, exist_ok=True)
    json_path = experiments_dir / f"{stamp}_{symbol}_{model}_{version}.json"
    json_path.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")

    append_leaderboard_row(reports_dir / f"leaderboard_{version}.csv", _leaderboard_row(record, train_metrics, val_metrics, threshold, seeds))
    return {"record": record, "json_path": json_path, "bundle_path": bundle_path, "members": members}


def _make_ensemble_bundle(model, bundles, scaler_state, feature_names, seeds, symbols, ensemble_size, threshold, seed, device, model_cfg):
    return {
        "model_name": f"torch_{model}",
        "ensemble_size": ensemble_size,
        "seeds": seeds,
        "state_dicts": [b["state_dict"] for b in bundles],
        "scaler": scaler_state,
        "feature_names": feature_names,
        "symbol": symbols[0],
        "seed": seed,
        "device": device,
        "threshold": threshold,
        "best_val_losses": [b["best_val_loss"] for b in bundles],
        "epochs_trained": [b["epochs_trained"] for b in bundles],
        "histories": [b["history"] for b in bundles],
        "focal_gamma": bundles[0].get("focal_gamma"),
        "model_cfg": model_cfg,
        **{k: v for k, v in {
            "hidden_size": model_cfg.get("hidden_size"), "seq_len": model_cfg.get("seq_len"),
            "num_layers": model_cfg.get("num_layers"), "hidden_units": model_cfg.get("hidden_units"),
            "dropout": model_cfg.get("dropout"), "n_features": len(feature_names),
        }.items() if v is not None},
    }


def _make_record(cfg, symbol, model, seeds, version, ds, train_metrics, val_metrics, threshold, device, bundle_path, model_cfg, bundles):
    return {
        "task": "task2",
        "pipeline_version": version,
        "symbol": symbol,
        "model": model,
        "ensemble_size": len(seeds),
        "seeds": seeds,
        "device": device,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "interval": ds["interval"],
        "feature_names": ds["feature_names"],
        "split_counts": {label: int(len(ds["combine"].splits[label])) for label in ds["splits"]},
        "threshold": threshold,
        "focal_gamma": bundles[0].get("focal_gamma"),
        "scheduler_enabled": get_section(cfg, "training").get("scheduler", {}).get("enabled", True),
        "hyperparameters": {"training": get_section(cfg, "training"), "model": model_cfg},
        "train_metrics": train_metrics,
        "val_metrics": val_metrics,
        "config_hash": config_hash(cfg),
        "git_commit": git_commit(),
        "bundle_path": str(bundle_path),
    }


def _leaderboard_row(record, train_metrics, val_metrics, threshold, seeds):
    return {
        "run_ts": record["created_at"],
        "symbol": record["symbol"],
        "model": record["model"],
        "pipeline_version": record["pipeline_version"],
        "ensemble_size": record["ensemble_size"],
        "train_balanced_accuracy": f"{train_metrics['balanced_accuracy']:.6f}",
        "train_accuracy": f"{train_metrics['accuracy']:.6f}",
        "train_f1_up": f"{train_metrics['f1_up']:.6f}",
        "val_balanced_accuracy": f"{val_metrics['balanced_accuracy']:.6f}",
        "val_accuracy": f"{val_metrics['accuracy']:.6f}",
        "val_f1_up": f"{val_metrics['f1_up']:.6f}",
        "val_threshold": f"{threshold:.6f}",
        "seed": seeds[0],
        "config_hash": record["config_hash"],
        "commit": record["git_commit"],
        "n_features": int(len(record["feature_names"])),
        "selection_method": _selection_method(record),
    }


def append_leaderboard_row(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        if is_new:
            writer.writerow(LEADERBOARD_COLUMNS)
        writer.writerow([row[column] for column in LEADERBOARD_COLUMNS])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="v3 experiment runner")
    parser.add_argument("--config", default=None)
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--model", required=True, choices=MODEL_CHOICES)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--device", default=None)
    parser.add_argument("--ensemble-size", type=int, default=None, help="number of ensemble members (default 1)")
    parser.add_argument("--optimize", action="store_true", help="run Optuna HPO instead of a single run")
    args = parser.parse_args(argv)

    config_path = args.config or str(Path(__file__).with_name("config_task2_v3.yaml"))
    if args.optimize:
        from v3_arch.optimize import run_optimize
        return run_optimize(config_path, args.symbol, args.model, args.seed, args.device, args.ensemble_size)

    result = run_experiment(config_path, args.symbol, args.model, args.seed, args.device, args.ensemble_size or 1)
    record = result["record"]
    train = record["train_metrics"]
    val = record["val_metrics"]
    print(
        f"[{args.symbol}/{record['model']}/v3/ens={record['ensemble_size']}] threshold={record['threshold']:.4f} "
        f"| train_balanced_accuracy={train['balanced_accuracy']:.4f} | "
        f"val_balanced_accuracy={val['balanced_accuracy']:.4f}"
    )
    print(f"experiment: {result['json_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())