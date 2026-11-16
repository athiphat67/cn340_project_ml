"""Date-aware SET price ladder and training-only class support."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_FLOOR
from typing import Any, Iterable, Sequence

import numpy as np


class TickLadderError(ValueError):
    """A price or schedule cannot be represented on the configured ladder."""


@dataclass(frozen=True)
class TickBand:
    lower: Decimal
    upper: Decimal | None
    tick: Decimal


@dataclass(frozen=True)
class Schedule:
    schedule_id: str
    effective_from: date
    effective_to: date | None
    bands: tuple[TickBand, ...]

    def __post_init__(self) -> None:
        if not self.bands or self.bands[0].lower != 0:
            raise TickLadderError("a schedule must start at price zero")
        for index, band in enumerate(self.bands):
            if band.tick <= 0 or (band.upper is not None and band.upper <= band.lower):
                raise TickLadderError("tick bands must have positive width and tick")
            if band.upper is not None and (band.upper - band.lower) % band.tick != 0:
                raise TickLadderError("a finite band width must be divisible by its tick")
            if index + 1 < len(self.bands):
                if band.upper != self.bands[index + 1].lower:
                    raise TickLadderError("tick bands must be contiguous")
            elif band.upper is not None:
                raise TickLadderError("the last tick band must be open-ended")

    def contains(self, day: date) -> bool:
        return self.effective_from <= day and (self.effective_to is None or day <= self.effective_to)

    def price_to_index(self, price: Any) -> int:
        value = Decimal(str(price))
        if not value.is_finite() or value <= 0:
            raise TickLadderError(f"price must be positive and finite: {price!r}")
        total = 0
        for band in self.bands:
            if band.upper is not None and value >= band.upper:
                total += int((band.upper - band.lower) / band.tick)
                continue
            if value < band.lower:
                raise TickLadderError(f"price falls into a schedule gap: {value}")
            quotient = (value - band.lower) / band.tick
            if quotient != quotient.to_integral_value():
                raise TickLadderError(f"price is off the official tick grid: {value}")
            return total + int(quotient)
        raise TickLadderError(f"price is outside the tick schedule: {value}")

    def index_to_price(self, tick_index: int) -> Decimal:
        if tick_index <= 0:
            raise TickLadderError(f"tick index must map to a positive price: {tick_index}")
        remaining = int(tick_index)
        for band in self.bands:
            if band.upper is None:
                return band.lower + band.tick * remaining
            count = int((band.upper - band.lower) / band.tick)
            if remaining < count:
                return band.lower + band.tick * remaining
            remaining -= count
        raise TickLadderError(f"tick index is outside the tick schedule: {tick_index}")

    def nearest_index(self, price: Any) -> int:
        """Nearest valid point, used only for tick diagnostics of continuous forecasts."""
        value = Decimal(str(price))
        if not value.is_finite() or value <= 0:
            raise TickLadderError(f"price must be positive and finite: {price!r}")
        total = 0
        for band in self.bands:
            if band.upper is not None and value >= band.upper:
                total += int((band.upper - band.lower) / band.tick)
                continue
            offset = (value - band.lower) / band.tick
            floor = int(offset.to_integral_value(rounding=ROUND_FLOOR))
            candidates = [index for index in (total + floor, total + floor + 1) if index > 0]
            return min(
                candidates,
                key=lambda index: (abs(self.index_to_price(index) - value), index % 2, index),
            )
        raise TickLadderError(f"price is outside the tick schedule: {value}")


@dataclass(frozen=True)
class TickLadder:
    schedules: tuple[Schedule, ...]

    @classmethod
    def from_config(cls, raw: Sequence[dict[str, Any]]) -> "TickLadder":
        schedules = []
        for item in raw:
            bands = tuple(TickBand(
                lower=Decimal(str(band["lower"])),
                upper=(None if band.get("upper") is None else Decimal(str(band["upper"]))),
                tick=Decimal(str(band["tick"])),
            ) for band in item["bands"])
            schedules.append(Schedule(
                schedule_id=str(item["id"]),
                effective_from=date.fromisoformat(str(item["effective_from"])),
                effective_to=(None if item.get("effective_to") is None
                              else date.fromisoformat(str(item["effective_to"]))),
                bands=bands,
            ))
        ordered = tuple(sorted(schedules, key=lambda value: value.effective_from))
        for left, right in zip(ordered, ordered[1:]):
            if left.effective_to is None or left.effective_to >= right.effective_from:
                raise TickLadderError("tick schedule effective dates overlap")
        return cls(ordered)

    def schedule(self, day: date) -> Schedule:
        matches = [item for item in self.schedules if item.contains(day)]
        if len(matches) != 1:
            raise TickLadderError(f"expected one tick schedule for {day}, found {len(matches)}")
        return matches[0]

    def ticks_between(self, origin: Any, target: Any, day: date) -> int:
        schedule = self.schedule(day)
        return schedule.price_to_index(target) - schedule.price_to_index(origin)

    def step_price(self, origin: Any, ticks: int, day: date) -> float:
        schedule = self.schedule(day)
        index = schedule.price_to_index(origin) + int(ticks)
        return float(schedule.index_to_price(index))

    def nearest_tick_displacement(self, origin: Any, predicted_price: Any, day: date) -> int:
        schedule = self.schedule(day)
        return schedule.nearest_index(predicted_price) - schedule.price_to_index(origin)


@dataclass(frozen=True)
class ClassSupport:
    """Central tick classes plus two absorbing tails, frozen from training."""

    k: int
    lower_tail_ticks: tuple[int, ...]
    upper_tail_ticks: tuple[int, ...]

    @property
    def codes(self) -> tuple[int, ...]:
        return tuple(range(-self.k - 1, self.k + 2))

    def bucket(self, ticks: int) -> int:
        if ticks < -self.k:
            return -self.k - 1
        if ticks > self.k:
            return self.k + 1
        return int(ticks)

    def representative_ticks(self, code: int) -> float:
        if code == -self.k - 1:
            values = self.lower_tail_ticks or (code,)
            return float(np.mean(values))
        if code == self.k + 1:
            values = self.upper_tail_ticks or (code,)
            return float(np.mean(values))
        return float(code)

    def representative_price(self, ladder: TickLadder, origin: Any, day: date,
                             code: int) -> float:
        if code == -self.k - 1:
            ticks = self.lower_tail_ticks or (code,)
        elif code == self.k + 1:
            ticks = self.upper_tail_ticks or (code,)
        else:
            ticks = (code,)
        return float(np.mean([ladder.step_price(origin, value, day) for value in ticks]))


def support_from_training(ticks: Iterable[int], coverage: float) -> ClassSupport:
    values = np.asarray(list(ticks), dtype=int)
    if values.size == 0:
        raise TickLadderError("class support needs at least one training target")
    absolute = np.abs(values)
    k = next(candidate for candidate in range(int(absolute.max()) + 1)
             if float(np.mean(absolute <= candidate)) >= coverage)
    return ClassSupport(
        k=k,
        lower_tail_ticks=tuple(int(value) for value in values if value < -k),
        upper_tail_ticks=tuple(int(value) for value in values if value > k),
    )

