"""Load experiment defaults and enforce the confirmed immutable contracts."""

from __future__ import annotations

from pathlib import Path

from v3_arch.config import load_config
from next_day_arch.target import configured_target


def default_config() -> dict:
    """Return a fresh config with paths resolved against its source file."""
    return load_config(Path(__file__).with_name("config_task2_cnn.yaml"))


def validate_config(cfg: dict) -> None:
    """Reject unsupported protocol changes before any fitting or output."""
    configured_target(cfg)
    if cfg['training']['device'] not in {'cuda', 'cpu'} or cfg['training']['inference_batch_size'] < 1:
        raise ValueError('choose an explicit CUDA or CPU device and a positive inference batch size')
    fixed = [(cfg["evaluation"]["threshold"], 0.5, "threshold"),
             (cfg["comparison"]["n_folds"], 8, "outer folds"),
             (cfg["comparison"]["initial_fraction"], 0.55, "initial fraction"),
             (cfg["comparison"]["outer_purge"], 1, "outer purge"),
             (cfg["comparison"]["inner_purge"], 1, "inner purge"),
             (cfg["comparison"]["inner_valid_fraction"], 0.15, "inner validation"),
             (cfg["training"]["focal_gamma"], 2.0, "focal gamma")]
    for value, expected, name in fixed:
        if value != expected:
            raise ValueError(f"confirmed {name} must remain {expected}")
    rep = cfg["representation"]
    if rep != {"lookbacks": [20, 60], "window": 32, "hop": 8, "padding": False, "demean": False, "power": "log1p"}:
        raise ValueError("confirmed spectrogram representation must remain unchanged")
    if cfg["comparison"]["n_trials"] < 1 or cfg["training"]["max_epochs"] < 1:
        raise ValueError("trial and epoch budgets must be positive")
    if not cfg["ensemble"]["seeds"] or len(set(cfg["ensemble"]["seeds"])) != len(cfg["ensemble"]["seeds"]):
        raise ValueError("ensemble seeds must be nonempty and unique")
