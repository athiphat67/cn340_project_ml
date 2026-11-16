"""Folds, fit blocks and the fit-as-of rule (protocol §4.2, S05/S06).

Expanding walk-forward: one fit per prediction block, frozen for the whole
block, which is how the deployment window is actually used. The training pool
of a block that starts on ``s`` ends at the last trading day before ``s`` minus
``label_lag`` — no separate embargo, because the target is a one-day horizon
and no two rows share a label (S06).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Sequence

from .config import M2Config
from .dataset import Row


@dataclass(frozen=True)
class FitBlock:
    fold: str
    index: int
    days: tuple[date, ...]        # the validation days predicted from this fit
    train_label_end: date | None  # last trade_date whose label may be fitted

    @property
    def start(self) -> date:
        return self.days[0]

    @property
    def end(self) -> date:
        return self.days[-1]

    @property
    def block_id(self) -> str:
        return f"{self.fold}-B{self.index:02d}"


def fit_blocks(cfg: M2Config, calendar: Sequence[date]) -> list[FitBlock]:
    """Cut each fold into blocks of the pinned length; the last one takes the rest."""
    ordered = list(calendar)
    position = {day: index for index, day in enumerate(ordered)}
    length = cfg.block_length
    blocks: list[FitBlock] = []
    for fold, start, end in cfg.folds.spans:
        fold_days = [day for day in ordered if start <= day <= end]
        chunks: list[list[date]] = []
        for offset in range(0, len(fold_days), length):
            chunks.append(fold_days[offset:offset + length])
        if len(chunks) > 1 and len(chunks[-1]) < length:
            chunks[-2].extend(chunks.pop())  # the last block of a fold absorbs the remainder
        for index, chunk in enumerate(chunks, start=1):
            first = position[chunk[0]]
            last_before = first - 1
            label_index = last_before - cfg.label_lag
            blocks.append(FitBlock(
                fold=fold, index=index, days=tuple(chunk),
                train_label_end=ordered[label_index] if label_index >= 0 else None,
            ))
    return blocks


def training_rows(rows: Sequence[Row], block: FitBlock) -> list[Row]:
    """Rows whose label had arrived when this block was fitted."""
    if block.train_label_end is None:
        return []
    return [row for row in rows
            if row.day <= block.train_label_end and row.status == "OK" and row.y_train is not None]


def validation_rows(rows: Sequence[Row], block: FitBlock) -> list[Row]:
    days = set(block.days)
    return [row for row in rows if row.day in days]


def minimum_training_rows(feature_count: int) -> int:
    """``N_min >= 12 |F_s|`` (FEATURES.md §10)."""
    return 12 * feature_count
