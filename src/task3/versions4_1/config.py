"""Configuration for the isolated v4.1 tick-classification PoC."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from src.task3.versions4.pipeline.m2.config import M2Config, load_config as load_m2_config
from src.task3.versions4.pipeline.snapshot.spec import SnapshotError

from .ladder import TickLadder


@dataclass(frozen=True)
class DecisionRule:
    fold_wins_required: int
    maximum_fold_regression_thb: float
    mae_non_inferiority_thb: float
    tail_tick_mae_non_inferiority: float
    bootstrap_replicates: int
    bootstrap_seed: int


@dataclass(frozen=True)
class PocConfig:
    base: M2Config
    training_prefix_start: date
    training_prefix_end: date
    feature_set: str
    k_coverage: float
    logistic_c: float
    logistic_max_iter: int
    ladder: TickLadder
    decision: DecisionRule

    def __getattr__(self, name: str) -> Any:
        return getattr(self.base, name)


def _as_date(value: Any, field: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise SnapshotError("v4_1_config", "date is not ISO-8601", field=field) from exc


def load_config(path: Path) -> PocConfig:
    """Load M2's governed data/split wiring plus the PoC-only decisions."""
    path = Path(path)
    base = load_m2_config(path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if "tick_experiment" not in raw:
        raise SnapshotError("v4_1_config", "tick_experiment is absent")
    exp = raw["tick_experiment"]
    required = {
        "training_prefix_start", "training_prefix_end", "feature_set", "k_coverage",
        "logistic", "tick_schedules", "decision",
    }
    missing = sorted(required - set(exp))
    if missing:
        raise SnapshotError("v4_1_config", "required experiment keys are absent", keys=missing)

    start = _as_date(exp["training_prefix_start"], "training_prefix_start")
    end = _as_date(exp["training_prefix_end"], "training_prefix_end")
    if not base.dev_start <= start <= end < base.folds.start:
        raise SnapshotError(
            "v4_1_config", "training prefix must end before the first validation fold",
            start=start, end=end, first_fold=base.folds.start,
        )
    coverage = float(exp["k_coverage"])
    if not 0.0 < coverage < 1.0:
        raise SnapshotError("v4_1_config", "k_coverage must lie strictly between zero and one")
    feature_set = str(exp["feature_set"])
    if feature_set not in base.feature_sets:
        raise SnapshotError("v4_1_config", "feature_set is not enabled by the base config",
                            feature_set=feature_set)

    decision = exp["decision"]
    logistic = exp["logistic"]
    return PocConfig(
        base=base,
        training_prefix_start=start,
        training_prefix_end=end,
        feature_set=feature_set,
        k_coverage=coverage,
        logistic_c=float(logistic["C"]),
        logistic_max_iter=int(logistic["max_iter"]),
        ladder=TickLadder.from_config(exp["tick_schedules"]),
        decision=DecisionRule(
            fold_wins_required=int(decision["fold_wins_required"]),
            maximum_fold_regression_thb=float(decision["maximum_fold_regression_thb"]),
            mae_non_inferiority_thb=float(decision["mae_non_inferiority_thb"]),
            tail_tick_mae_non_inferiority=float(
                decision["tail_tick_mae_non_inferiority"]),
            bootstrap_replicates=int(decision["bootstrap_replicates"]),
            bootstrap_seed=int(decision["bootstrap_seed"]),
        ),
    )

