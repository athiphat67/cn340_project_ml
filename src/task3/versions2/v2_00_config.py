"""Configuration and repository paths for Task 3 experiment version 2."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class V2Paths:
    repo_root: Path
    config_path: Path
    intraday_dir: Path
    label_dir: Path
    acceptance_dir: Path
    artifact_root: Path

    @property
    def label_path(self) -> Path:
        return self.label_dir / "master_prices_v1_1.parquet"


def repository_paths(repo_root: Path) -> V2Paths:
    """Return canonical V2 input and artifact paths relative to the repo root."""
    repo_root = Path(repo_root).resolve()
    return V2Paths(
        repo_root=repo_root,
        config_path=repo_root / "configs" / "default.yaml",
        intraday_dir=repo_root / "data" / "final_data" / "master-prices-30m-v1-1",
        label_dir=repo_root / "data" / "final_data" / "master-prices-v1-1",
        acceptance_dir=repo_root
        / "data"
        / "final_data"
        / "master-prices-30m-v1-1-acceptance",
        artifact_root=repo_root
        / "data"
        / "processed"
        / "task3_30m"
        / "f0_prerequisites",
    )


def load_config(config_path: Path) -> dict[str, Any]:
    with Path(config_path).open("r", encoding="utf-8") as handle:
        loaded = yaml.safe_load(handle)
    if not isinstance(loaded, dict):
        raise ValueError(f"Expected mapping in config: {config_path}")
    return loaded


def utc_run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
