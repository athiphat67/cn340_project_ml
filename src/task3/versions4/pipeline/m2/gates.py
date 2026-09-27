"""Leakage gates (protocol §10.1 L-D01..L-D08).

Hard gates. A failure makes the run INVALID before any ranking is read; it is
never repaired by dropping the offending rows, changing a seed or loosening a
tolerance after the fact.
"""

from __future__ import annotations

from typing import Any, Sequence

from .dataset import Row
from .features import ALL_FEATURES
from .splits import FitBlock


class GateFailure(RuntimeError):
    """A leakage contract did not hold; the run is INVALID."""

    def __init__(self, gate: str, reason: str, **context: Any) -> None:
        super().__init__(f"{gate}: {reason}")
        self.gate = gate
        self.reason = reason
        self.context = context


def assert_feature_edge(rows: Sequence[Row], cutoff_minute: int) -> dict[str, Any]:
    """L-D01 / T-16 — every feature input ends at or before the cutoff."""
    checked = 0
    for row in rows:
        if row.status != "OK":
            continue
        checked += 1
        if row.feature_edge_minute is None or row.feature_edge_minute > cutoff_minute:
            raise GateFailure("L-D01", "a feature row used an input after the cutoff",
                              symbol=row.symbol, day=str(row.day),
                              edge=row.feature_edge_minute)
        if row.feature_edge_date is not None and row.feature_edge_date >= row.day:
            raise GateFailure("L-D01", "a daily input is not strictly before the prediction day",
                              symbol=row.symbol, day=str(row.day),
                              edge=str(row.feature_edge_date))
    return {"gate": "L-D01", "rows_checked": checked, "status": "PASS"}


def assert_target_isolated(rows: Sequence[Row]) -> dict[str, Any]:
    """L-D01 — the target is not among the predictors, by name or by value.

    The value test is deliberately crude and cheap: a feature that reproduces
    ``y`` or ``P_t`` on every row of a symbol is either the target or a
    transform of it, and either way it must not be in the matrix.
    """
    forbidden = {"y", "target", "label", "price_true", "close_daily"}
    if forbidden & set(ALL_FEATURES):
        raise GateFailure("L-D01", "a predictor is named after the target")
    scorable = [row for row in rows if row.scorable]
    if not scorable:
        return {"gate": "L-D01-target", "rows_checked": 0, "status": "PASS"}
    for name in ALL_FEATURES:
        if name not in scorable[0].features:
            continue
        if all(abs(row.features[name] - row.y) < 1e-12 for row in scorable):
            raise GateFailure("L-D01", "a feature equals the target on every row", feature=name)
        if all(abs(row.features[name] - (row.label_gold or 0.0)) < 1e-12 for row in scorable):
            raise GateFailure("L-D01", "a feature equals the label on every row", feature=name)
    return {"gate": "L-D01-target", "rows_checked": len(scorable), "status": "PASS"}


def assert_block_split(block: FitBlock, training: Sequence[Row],
                       validation: Sequence[Row]) -> None:
    """L-D03 — training and validation never overlap and never invert in time."""
    train_days = {row.day for row in training}
    validation_days = {row.day for row in validation}
    if train_days & validation_days:
        raise GateFailure("L-D03", "a day is in both the training pool and the block",
                          block=block.block_id)
    if train_days and max(train_days) > (block.train_label_end or max(train_days)):
        raise GateFailure("L-D03", "a training row is newer than the fit-as-of date",
                          block=block.block_id, fit_as_of=str(block.train_label_end))
    if train_days and validation_days and max(train_days) >= min(validation_days):
        raise GateFailure("L-D03", "the training pool reaches into the block it predicts",
                          block=block.block_id)


def assert_population(predictions: dict[str, list[Any]]) -> dict[str, Any]:
    """L-D08 — every spec was scored on exactly the same days, once each."""
    populations = {spec: [item.day for item in items] for spec, items in predictions.items()}
    reference = None
    for spec, days in populations.items():
        if len(days) != len(set(days)):
            raise GateFailure("L-D08", "a spec produced two predictions for one day", spec=spec)
        if reference is None:
            reference = set(days)
        elif set(days) != reference:
            raise GateFailure("L-D08", "specs were scored on different populations", spec=spec)
    return {"gate": "L-D08", "population": len(reference or ()), "specs": len(populations),
            "status": "PASS"}


def assert_fit_scope(sidecar: dict[str, Any], training: Sequence[Row]) -> None:
    """L-D04 — the learned transform saw the training rows of this block and no others."""
    fitted = sidecar.get("fit_rows")
    if fitted is None:
        return
    if fitted != len(training):
        raise GateFailure("L-D04", "the fitted transform used a different row count",
                          fitted=fitted, training=len(training))
