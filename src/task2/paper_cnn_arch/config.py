"""Explicit budgets and paths; existing project contracts are not changed."""
from __future__ import annotations

import copy
from pathlib import Path

from v3_arch.config import load_config
from next_day_arch.target import configured_target

MODELS = ("jia", "tatane", "proposed")


def default_config() -> dict:
    return load_config(Path(__file__).with_name("config_three_cnn.yaml"))


def smoke_config(cfg: dict) -> dict:
    cfg = copy.deepcopy(cfg)
    cfg["run_mode"] = "smoke"
    cfg["comparison"].update(n_trials=1, fold_limit=1)
    cfg["training"].update(max_epochs=2, patience=2)
    cfg["ensemble"]["seeds"] = [42]
    cfg["bootstrap"]["iterations"] = 100
    return cfg


def validate_config(cfg: dict) -> None:
    configured_target(cfg)
    for section, name, expected in [
        ("comparison", "n_folds", 8), ("comparison", "initial_fraction", 0.55),
        ("comparison", "outer_purge", 1), ("comparison", "inner_purge", 1),
        ("comparison", "inner_valid_fraction", 0.15), ("evaluation", "threshold", 0.5),
        ("training", "precision", "float32"), ("training", "loss", "unweighted_bce"),
    ]:
        if cfg[section][name] != expected:
            raise ValueError(f"{section}.{name} must remain {expected}")
    if cfg["comparison"]["architectures"] != list(MODELS):
        raise ValueError("the comparison must include all three architectures")
    if not cfg["data"]["symbols"] or set(cfg["data"]["symbols"]) - {"KBANK", "ADVANC"}:
        raise ValueError("unsupported stock universe")
    if cfg["representation"]["tatane"]["selected_features"] != 225:
        raise ValueError("Tatane requires 225 selected scalar features")
    if cfg["representation"]["proposed"]["periods"] != [3, 5, 10, 20, 40, 60]:
        raise ValueError("proposed grid must retain its six ordered lookbacks")
    for key in ("n_trials", "logreg_max_iter"):
        if cfg["comparison"][key] < 1:
            raise ValueError(f"{key} must be positive")
    if min(cfg["training"][key] for key in ("max_epochs", "patience", "inference_batch_size", "torch_threads")) < 1:
        raise ValueError("training budgets must be positive")
    seeds = cfg["ensemble"]["seeds"]
    if not seeds or len(seeds) != len(set(seeds)):
        raise ValueError("ensemble seeds must be nonempty and unique")
    limit = cfg["comparison"]["fold_limit"]
    if limit is not None and (cfg.get("run_mode") != "smoke" or not 1 <= limit <= 8):
        raise ValueError("partial folds are supported only in smoke mode")
    if cfg["training"]["device"] not in {"cuda", "cpu"}:
        raise ValueError("choose an explicit device; automatic CPU fallback is disabled")
    if not 0 < cfg["preprocessing"]["std_floor"]:
        raise ValueError("normalization floor must be positive")
    if cfg.get("run_mode", "full") == "full":
        if (set(cfg["data"]["symbols"]) != {"KBANK", "ADVANC"}
                or cfg["comparison"]["n_trials"] != 20 or seeds != [42, 43, 44]
                or cfg["training"]["max_epochs"] != 100 or cfg["training"]["patience"] != 10
                or cfg["bootstrap"]["iterations"] != 10000):
            raise ValueError("a full campaign must retain the declared trial, epoch, seed and bootstrap budgets")
