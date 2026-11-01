"""Reuse the checked raw-price loader and freeze a distinct CNN experiment."""
from __future__ import annotations

import json
from pathlib import Path

from ..preopen_v3.data import clean_daily, date_value, read_daily, read_development, sha256, write_json

CONFIG_PATH = Path(__file__).with_name("config.json")


def load_config(path=CONFIG_PATH):
    config = json.loads(Path(path).read_text(encoding="utf-8"))
    if config["target_definition"] != "floor(raw_official_close_in_baht) % 2":
        raise ValueError("Only approved integer-baht parity is supported")
    if config["deadline_exclusive"] != "08:30:00" or config["selection_metric"] != "accuracy":
        raise ValueError("CNN release requires the approved deadline and selection metric")
    if len(set(config["seeds"])) != len(config["seeds"]) or not config["seeds"]:
        raise ValueError("Distinct prespecified training seeds required")
    if min(config["lookbacks"]) < 2 or config["gap_sessions"] < 1:
        raise ValueError("Invalid sequence length or chronology gap")
    return config
