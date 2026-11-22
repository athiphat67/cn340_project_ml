"""Load a versioned experiment contract; no hidden search parameters."""
from __future__ import annotations

import json
from pathlib import Path

CONFIG_PATH = Path(__file__).with_name("config.json")


def load_config(path: str | Path = CONFIG_PATH) -> dict:
    config = json.loads(Path(path).read_text(encoding="utf-8"))
    if config["target_definition"] != "floor(raw_official_close_in_baht) % 2":
        raise ValueError("Unsupported target definition")
    if config["selection_metric"] != "accuracy":
        raise ValueError("This version selects on accuracy, with balanced accuracy as tie-break")
    return config
