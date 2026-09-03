"""Canonical SET intraday session grid for the v3 30-minute architecture.

The 10-minute extension masters carry bars that start on odd minutes (morning
opens 09:50, afternoon opens 14:20) with a closing-auction bar at 16:30. The v3
pipeline resamples those onto a regular canonical grid whose first morning bar
starts at 09:30 and whose last afternoon bar covers the closing auction so its
close equals the SET daily close at 16:30.

The grid has 11 bars per day:

- morning:    09:30 10:00 10:30 11:00 11:30 12:00
- afternoon:  14:00 14:30 15:00 15:30 16:00
"""

from __future__ import annotations

from datetime import time


MORNING_BAR_TIMES: tuple[time, ...] = tuple(
    time(hour=h, minute=m) for h, m in [(9, 30), (10, 0), (10, 30), (11, 0), (11, 30), (12, 0)]
)
AFTERNOON_BAR_TIMES: tuple[time, ...] = tuple(
    time(hour=h, minute=m) for h, m in [(14, 0), (14, 30), (15, 0), (15, 30), (16, 0)]
)
BAR_TIMES: tuple[time, ...] = MORNING_BAR_TIMES + AFTERNOON_BAR_TIMES

# Time (exclusive) at which the bar labelled ``time`` of a day begins.
# Bar ``t`` covers [t, next_bar_t) in trading time; lunch (12:00-14:00) is skipped.
_BOUNDARY_MINUTES: tuple[int, ...] = (
    9 * 60 + 30, 10 * 60, 10 * 60 + 30, 11 * 60, 11 * 60 + 30, 12 * 60,
    14 * 60, 14 * 60 + 30, 15 * 60, 15 * 60 + 30, 16 * 60, 16 * 60 + 40,
)

# The feature cutoff: bars at/before this timestamp are usable as features; the
# canonical 16:00 bar (16:00-16:30, close equals the daily SET close) is the label
# bar and is never a feature.
CUTOFF_TIME: time = time(16, 0)

# Minutes of the "lunch" gap that must be excluded by the resampler.
LUNCH_START_MINUTES: int = 12 * 60
LUNCH_END_MINUTES: int = 14 * 60


def bar_time_to_minutes(bar_time: time) -> int:
    return bar_time.hour * 60 + bar_time.minute


def afternoon_index(bar_time: time) -> int:
    """Return the 0-based index of ``bar_time`` within the afternoon grid."""
    return AFTERNOON_BAR_TIMES.index(bar_time)


def is_cutoff_bar(bar_time: time) -> bool:
    return bar_time == CUTOFF_TIME


def boundary_for_bar(bar_time: time) -> int:
    """Return the start minute (trading time) of the given canonical bar."""
    minutes = bar_time_to_minutes(bar_time)
    for i, boundary in enumerate(_BOUNDARY_MINUTES[:-1]):
        if minutes == boundary:
            return boundary
    raise ValueError(f"{bar_time} is not a canonical bar time")


def end_boundary_for_bar(bar_time: time) -> int:
    """Return the next boundary minute after ``bar_time`` (its [start, end) span)."""
    minutes = bar_time_to_minutes(bar_time)
    for i, boundary in enumerate(_BOUNDARY_MINUTES[:-1]):
        if minutes == boundary:
            return _BOUNDARY_MINUTES[i + 1]
    raise ValueError(f"{bar_time} is not a canonical bar time")