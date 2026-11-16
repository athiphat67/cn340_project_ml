"""M3 exploration tests — the logic that produced the gate decisions.

The gates in ``registries/m3_hypotheses.json`` are only as trustworthy as the
four functions below: the grid walker that must stop at a session edge, the
snap that must not reach past its tolerance, and the two lattice summaries that
set K for V14. Each test fails if that specific behaviour breaks.
"""

from __future__ import annotations

from datetime import date

from src.task3.versions4.pipeline.m2.clock import SessionClock
from src.task3.versions4.pipeline.m3.eda import (Bars, _grid_points, _k_cover, _lattice_step,
                                                 _snapped, e7_target_shape)

# Morning 10:01-12:30, afternoon 14:31-16:30, cutoff 15:59 (FEATURES.md §3.1).
CLOCK = SessionClock.from_schedule(((601, 750), (871, 990)), 959)
THETA = 959


def _bars(minutes, price=100.0):
    return Bars("KBANK", date(2022, 1, 4), {minute: price for minute in minutes},
                {}, {}, {}, {}, {}, {})


def test_grid_walks_backwards_in_trading_minutes():
    points = _grid_points(CLOCK, THETA, 60, 10)
    assert points[0] == THETA
    assert points == [959, 949, 939, 929, 919, 909, 899]


def test_grid_never_crosses_the_midday_break():
    """A 120-minute window from 15:59 reaches back past the afternoon open.

    Every point must still be a scheduled minute, so the walk lands in the
    morning session rather than inventing minutes inside the break (FR-05).
    """
    points = _grid_points(CLOCK, THETA, 120, 10)
    scheduled = set(CLOCK.minutes)
    assert all(point in scheduled for point in points)
    assert not any(750 < point < 871 for point in points)


def test_grid_underflows_instead_of_wrapping():
    """An anchor near the front of the day yields a short list, never a wrap."""
    early = CLOCK.minutes[3]
    points = _grid_points(CLOCK, early, None, 10)
    assert points == [early]
    assert all(point <= early for point in points)


def test_snap_respects_its_tolerance():
    record = _bars({958})           # the grid point 959 itself is missing
    assert not _snapped(record, CLOCK, 959, 0)
    assert _snapped(record, CLOCK, 959, 1)

    far = _bars({956})              # three trading minutes away
    assert not _snapped(far, CLOCK, 959, 1)
    assert not _snapped(far, CLOCK, 959, 2)
    assert _snapped(far, CLOCK, 959, 3)


def test_snap_counts_in_trading_minutes_not_clock_minutes():
    """The bar before 14:31 is 12:30, one trading minute away, not 121."""
    record = _bars({750})
    assert _snapped(record, CLOCK, 871, 1)


def test_lattice_step_and_k_cover():
    assert _lattice_step([0.5, 1.0, 1.5, 2.0]) == 0.5
    assert _lattice_step([]) is None
    counts = {-2: 5, -1: 20, 0: 50, 1: 20, 2: 5}
    assert _k_cover(counts, 100, 0.99) == 2
    assert _k_cover(counts, 100, 0.90) == 1


def test_e7_measures_the_lattice_it_reports():
    """A synthetic 0.50 lattice must come back as 0.50, consistent, K covering."""
    bars, labels = {}, {}
    for index, gap in enumerate([0.0, 0.5, -0.5, 1.0, -1.0, 0.0, 0.0, 2.0, 0.0, 0.0]):
        day = date(2022, 1, 3 + index)
        bars[("KBANK", day)] = Bars("KBANK", day, {THETA: 100.0}, {}, {}, {}, {}, {}, {})
        labels[("KBANK", day)] = 100.0 + gap
    out = e7_target_shape(bars, labels, ("KBANK",))["KBANK"]
    assert out["measured_lattice_step"] == 0.5
    assert out["lattice_consistent"] is True
    assert out["zero_share"] == 0.5
    assert out["k_covering_99pct"] == 4       # the single 2.00 gap sits at class 4
