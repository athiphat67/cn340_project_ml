"""Explicit versioned configuration and manifest for the new experiment."""
from __future__ import annotations

import copy
from pathlib import Path

import numpy as np
import yaml

from noon_arch.config import ROOT, default_config as reference_config, INTERVALS

PROFILE = "morning-dual-v1"
STAGE_VARIANTS = {"original": ("tatane", "proposed"), "heads": ("tatane16", "tatane32"),
                  "temporal": ("temporal",), "blends": ()}


def load_config(path: str | Path) -> dict:
    """Resolve this profile over the preserved original morning data contract."""
    cfg = reference_config()
    cfg.update(yaml.safe_load(Path(path).read_text(encoding="utf-8")))
    cfg["models"] = list(cfg["variants"])
    return cfg


def default_config() -> dict:
    return load_config(ROOT / "src/task2/campaigns/noon_dual_20261030/config.yaml")


def smoke_config(cfg: dict, device: str = "cuda") -> dict:
    from noon_arch.config import smoke_config as bounded
    return bounded(copy.deepcopy(cfg), device)


def threshold_grid(cfg: dict) -> list[float]:
    grid = cfg["threshold_grid"]
    count = round((grid["stop"] - grid["start"]) / grid["step"])
    return sorted(set([round(grid["start"] + i * grid["step"], 10) for i in range(count + 1)] + [.5]))


def manifest(cfg: dict) -> list[dict]:
    """Declare every stage/stock/duration/variant result before any fitting."""
    rows = []
    for stage in cfg["stages"]:
        variants = (["blend_" + v for v in cfg["variants"]] if stage == "blends"
                    else [v for v in STAGE_VARIANTS[stage] if v in cfg["variants"]])
        rows.extend({"stage": stage, "interval": t, "symbol": s, "model": v}
                    for t in cfg["timeframes"] for s in cfg["symbols"] for v in variants)
    return rows


def validate_config(cfg: dict) -> None:
    """Reject incompatible contracts and reduced full budgets before outputs."""
    if cfg.get("profile") != PROFILE or cfg["target"] != "next_session_morning_close_gt_open":
        raise ValueError("incompatible dual-metric profile/target")
    if cfg["information_boundary"] != "completed_session" or cfg["mode"] not in {"full", "smoke"}:
        raise ValueError("invalid information boundary or mode")
    if cfg["timeframes"] != sorted(set(cfg["timeframes"]), reverse=True) or not cfg["timeframes"]:
        raise ValueError("durations must be unique and descending")
    if set(cfg["timeframes"]) - set(INTERVALS) or set(cfg["symbols"]) - {"ADVANC", "KBANK"}:
        raise ValueError("unsupported symbols/durations")
    if len(cfg["symbols"]) != len(set(cfg["symbols"])):
        raise ValueError("symbols must be unique")
    if not cfg["symbols"] or set(cfg["variants"]) - set(sum(STAGE_VARIANTS.values(), ())):
        raise ValueError("unsupported variants")
    if not cfg["variants"] or cfg["stages"] != [s for s in STAGE_VARIANTS if s in cfg["stages"]]:
        raise ValueError("stages must be unique and ordered")
    if "blends" in cfg["stages"]:
        required = {s for s, variants in STAGE_VARIANTS.items() if set(variants) & set(cfg["variants"])}
        if not required.issubset(cfg["stages"]):
            raise ValueError("blends require their declared base stages in this run")
    if not manifest(cfg) or len(cfg["variants"]) != len(set(cfg["variants"])):
        raise ValueError("empty manifest or duplicate variants")
    entries = manifest(cfg)
    if len({(r["stage"], r["symbol"], r["interval"], r["model"]) for r in entries}) != len(entries):
        raise ValueError("manifest identities must be unique")
    g = cfg["threshold_grid"]
    if not 0 < g["start"] <= g["stop"] < 1 or g["step"] <= 0:
        raise ValueError("invalid threshold grid")
    if not 0 < cfg["decision_fraction"] < .5 or not 0 < cfg["inner_valid_fraction"] < .5:
        raise ValueError("invalid inner partition fractions")
    if (cfg["n_folds"], cfg["initial_fraction"], cfg["purge_rows"], cfg["warmup_minutes"], cfg["coverage"]) != (8, .55, 1, 3360, .8):
        raise ValueError("inherited outer/data contract differs")
    if cfg["paper"]["training"]["loss"] != "unweighted_bce":
        raise ValueError("neural loss must be unweighted BCE")
    if cfg["paper"]["training"]["device"] not in {"cuda", "cpu"}:
        raise ValueError("choose an explicit device")
    if any(not 0 < a < 1 for a in cfg["blend_weights"]) or not cfg["blend_weights"]:
        raise ValueError("invalid blend weights")
    temporal = cfg["temporal"]
    if temporal["history_minutes"] != 1800 or temporal["kernel_size"] != 3:
        raise ValueError("temporal history/kernel contract differs")
    if len(temporal["dilation_minutes"]) < max(temporal["depths"]) or any(d <= 0 for d in temporal["dilation_minutes"]):
        raise ValueError("invalid temporal dilations")
    if any(d % t for d in temporal["dilation_minutes"] for t in cfg["timeframes"]):
        raise ValueError("dilation offsets must align with all candle durations")
    if cfg["bootstrap"]["iterations"] < 1 or any(b < 1 for b in cfg["bootstrap"]["block_lengths"]):
        raise ValueError("invalid bootstrap budget")
    if cfg["mode"] == "full":
        paper = cfg["paper"]
        if (paper["comparison"]["n_trials"] != 20 or paper["training"]["max_epochs"] != 100
                or paper["training"]["patience"] != 10 or paper["ensemble"]["seeds"] != [42, 43, 44]
                or paper["seed"] != 42 or cfg["fold_limit"] is not None
                or cfg["bootstrap"]["iterations"] != 10000 or cfg["bootstrap"]["block_lengths"] != [5, 10, 20]
                or cfg["decision_fraction"] != .15 or cfg["inner_valid_fraction"] != .15
                or cfg["threshold_grid"] != {"start": .1, "stop": .9, "step": .02}
                or cfg["blend_weights"] != [.25, .5, .75] or cfg["head_widths"] != {"tatane16": 16, "tatane32": 32}
                or paper["comparison"]["logreg_C"] != [.01, .1, 1., 10.]
                or paper["models"]["tatane"]["dense"] != 100 or paper["models"]["proposed"]["dense"] != 16
                or temporal["widths"] != [16, 32] or temporal["depths"] != [2, 3]):
            raise ValueError("full experiment budget differs; use smoke mode for bounded verification")
    if not np.isfinite(threshold_grid(cfg)).all():
        raise ValueError("thresholds must be finite")
