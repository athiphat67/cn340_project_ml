"""Task 3 v8 data segments and the purge rule (PROTOCOL §4, K08). Walk-forward step schedules arrive in M2."""

from __future__ import annotations

from datetime import date

# Origins t, inclusive. The one-shot test origins start the day after the last dev origin.
SEGMENTS = {
    "warmup": (date(2017, 4, 1), date(2018, 12, 31)),
    "select": (date(2019, 1, 1), date(2022, 12, 31)),
    "confirm": (date(2023, 1, 1), date(2025, 8, 22)),
    "reuse": (date(2025, 8, 25), date(2026, 9, 3)),
    "test": (date(2026, 9, 4), date(2026, 11, 19)),
}
PURGE = 5   # sessions


def segment(origin: date) -> str | None:
    return next((name for name, (lo, hi) in SEGMENTS.items() if lo <= origin <= hi), None)


def train_origins(origins: list[date], label_dates: list[date], calendar: list[date], t0: date, purge: int = PURGE) -> list[date]:
    """Training window of the step that starts predicting at origin t0: every origin s whose label day (s+1) is at or
    before the session `purge` sessions before t0. `origins` and `label_dates` are aligned lists."""
    i = calendar.index(t0) - purge
    if i < 0:   # a negative index would wrap to the end of the calendar and put every label in the training window
        raise ValueError(f"{t0} is fewer than {purge} sessions after the calendar start {calendar[0]}")
    cut = calendar[i]
    return [s for s, lab in zip(origins, label_dates) if lab <= cut]
