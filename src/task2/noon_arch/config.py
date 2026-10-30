"""Frozen campaign contracts and explicit bounded verification mode."""
from __future__ import annotations

import copy
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
TARGET = "next_session_morning_close_gt_open"
MODELS = ("mlp", "logreg", "histgb", "tatane", "proposed")
INTERVALS = (30, 15, 10, 5, 1)


def default_config() -> dict:
    return load_config(ROOT / "src/task2/campaigns/noon_20261027/config.yaml")


def load_config(path: str | Path) -> dict:
    cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if cfg.get("profile") == "morning-dual-v1":
        from dual_metric_arch.config import load_config as load_experiment
        return load_experiment(path)
    # These retain the existing estimators' family-specific recipes. Copies are
    # embedded in every new bundle so later edits cannot change restoration.
    for name, source in cfg.pop("inherit", {}).items():
        cfg[name] = yaml.safe_load((ROOT / source).read_text(encoding="utf-8"))
    return cfg


def smoke_config(cfg: dict, device: str = "cuda") -> dict:
    result = copy.deepcopy(cfg)
    result.update(mode="smoke", fold_limit=1, selection_enabled=False)
    result["tabular"]["comparison"]["n_trials"] = 1
    result["tabular"]["training"].update(device=device, max_epochs=2, patience=2)
    result["paper"]["comparison"]["n_trials"] = 1
    result["paper"]["training"].update(device=device, max_epochs=2, patience=2)
    result["tabular"]["ensemble"]["seeds"] = [42]
    result["paper"]["ensemble"]["seeds"] = [42]
    return result


def validate_config(cfg: dict) -> None:
    if cfg["target"] != TARGET or cfg["information_boundary"] != "completed_session":
        raise ValueError("target and after-close information boundary must match")
    if cfg.get("mode") not in {"full", "smoke"}:
        raise ValueError("mode must be full or smoke")
    if not cfg["timeframes"] or any(t not in INTERVALS for t in cfg["timeframes"]):
        raise ValueError("unsupported candle duration")
    if cfg["timeframes"] != sorted(set(cfg["timeframes"]), reverse=True):
        raise ValueError("candle durations must be unique and descending")
    if not cfg["models"] or set(cfg["models"]) - set(MODELS):
        raise ValueError("unsupported model")
    if not cfg["symbols"] or set(cfg["symbols"]) - {"KBANK", "ADVANC"}:
        raise ValueError("unsupported symbol")
    if not 0 < cfg["coverage"] <= 1 or cfg["warmup_minutes"] < 3360:
        raise ValueError("coverage or common warm-up is invalid")
    if cfg["n_folds"] != 8 or cfg["initial_fraction"] != .55 or cfg["purge_rows"] != 1:
        raise ValueError("development fold contract differs")
    for symbol in cfg["symbols"]:
        bounds = cfg["split_boundaries"][symbol]
        if bounds["train_end"] >= bounds["valid_end"]:
            raise ValueError("split boundaries must be chronological")
    if cfg["mode"] == "full":
        if (cfg["timeframes"] != list(INTERVALS) or cfg["models"] != list(MODELS)
                or set(cfg["symbols"]) != {"KBANK", "ADVANC"}
                or cfg["fold_limit"] is not None or not cfg["selection_enabled"]
                or cfg["tabular"]["comparison"]["n_trials"] != 50
                or cfg["paper"]["comparison"]["n_trials"] != 20
                or cfg["tabular"]["ensemble"]["seeds"] != [42, 43, 44]
                or cfg["paper"]["ensemble"]["seeds"] != [42, 43, 44]
                or cfg["tabular"]["training"]["max_epochs"] != 200
                or cfg["paper"]["training"]["max_epochs"] != 100
                or cfg["tabular"]["training"]["patience"] != 20
                or cfg["paper"]["training"]["patience"] != 10
                or cfg["tabular"]["training"]["focal_gamma"] != 2
                or cfg["tabular"]["seed"] != 42 or cfg["paper"]["seed"] != 42
                or cfg["tabular"]["comparison"]["logreg_grid"] != {
                    "scalers": ["standard", "quantile"], "C": [.001, .01, .1, 1., 10., 100.]}
                or cfg["paper"]["representation"]["tatane"]["periods"] != list(range(6, 27))
                or cfg["paper"]["representation"]["proposed"]["periods"] != [3, 5, 10, 20, 40, 60]
                or cfg["inner_valid_fraction"] != .15 or cfg["coverage"] != .8
                or cfg["warmup_minutes"] != 3360):
            raise ValueError("full campaign budget or requested universe differs")
    if cfg["paper"]["evaluation"]["threshold"] != .5:
        raise ValueError("CNN threshold must remain 0.5")
    if not 1 <= cfg["tabular"]["comparison"]["min_features"] <= 15:
        raise ValueError("invalid minimum tabular feature count")
    sweep = cfg["tabular"]["evaluation"]["threshold_sweep"]
    if not 0 < sweep["start"] <= sweep["stop"] < 1 or sweep["step"] <= 0:
        raise ValueError("invalid threshold sweep")
    if cfg["paper"]["training"]["loss"] != "unweighted_bce":
        raise ValueError("CNN default loss must remain unweighted BCE")
    for family in ["tabular", "paper"]:
        if cfg[family]["training"]["device"] not in {"cpu", "cuda"}:
            raise ValueError("choose an explicit device")
