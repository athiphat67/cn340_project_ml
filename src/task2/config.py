"""Configuration loading for Task 2 (Up/Down classification)."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv


class ConfigError(KeyError):
    """Raised when a required configuration key is missing."""

    def __init__(self, key: str) -> None:
        super().__init__(f"Missing required config key: {key}")


def _resolve_paths(cfg: dict, base_dir: Path) -> dict:
    resolved = {}
    for key, value in cfg.items():
        if isinstance(value, dict):
            resolved[key] = _resolve_paths(value, base_dir)
        elif isinstance(value, str) and (key.endswith("_dir") or key.endswith("_path")):
            candidate = Path(value)
            if not candidate.is_absolute():
                candidate = (base_dir / candidate).resolve()
            resolved[key] = str(candidate)
        else:
            resolved[key] = value
    return resolved


def load_config(path: str | Path) -> dict:
    """Load a YAML config file and merge the sibling ``.env`` if present.

    Relative values of keys ending in ``_dir``/``_path`` are resolved against
    the directory containing the YAML file. No experiment value is hard-coded
    here; everything must come from the YAML file.
    """
    path = Path(path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Config file not found: {path}")
    env_path = path.parent / ".env"
    if env_path.is_file():
        load_dotenv(env_path)
    with open(path, "r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    cfg = _resolve_paths(raw, path.parent)
    cfg["_config_path"] = str(path)
    return cfg


def get_section(cfg: dict, key: str) -> dict:
    section = cfg.get(key)
    if not isinstance(section, dict):
        raise ConfigError(key)
    return section


def require(cfg: dict, key: str) -> Any:
    if key not in cfg:
        raise ConfigError(key)
    return cfg[key]


def env_value(name: str, default: str | None = None) -> str | None:
    return os.environ.get(name, default)


def config_hash(cfg: dict) -> str:
    """Stable SHA-256 of the config content, used in experiment records."""
    payload = json.dumps(_strip_meta(cfg), sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _strip_meta(cfg: dict) -> dict:
    return {k: v for k, v in cfg.items() if not k.startswith("_")}
