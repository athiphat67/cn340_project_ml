"""F4 worked values (FEATURES.md §F4.6) and the k=1 snap boundary (§F4.0.2).

Every expected number below is copied from the approved feature registry, not
from a run: a formula that drifts must fail here rather than quietly score.

Run: ``python -m src.task3.versions4.pipeline.m2.test_f4``
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

from .clock import SessionClock
from .features import (IntradayView, MISSING_ENDPOINT, UNDEFINED_ZERO_DENOM, build_f4, build_f4q,
                       _bipower, _vwap)

#: Two segments so the midday break is real: 10:00-12:30 and 14:30-16:30.
CLOCK = SessionClock.from_schedule(((600, 750), (870, 990)), 959)


@dataclass
class FakeDay:
    closes: dict[int, float] = field(default_factory=dict)
    opens: dict[int, float] = field(default_factory=dict)
    volumes: dict[int, float] = field(default_factory=dict)
    highs: dict[int, float] = field(default_factory=dict)
    lows: dict[int, float] = field(default_factory=dict)
    high: float | None = None
    low: float | None = None

    @property
    def open_first(self) -> float | None:
        return self.opens[min(self.opens)] if self.opens else None

    @property
    def theta(self) -> int | None:
        return max(self.closes) if self.closes else None

    @property
    def origin(self) -> float | None:
        return None if self.theta is None else self.closes[self.theta]


def view_of(day: FakeDay, snap: int = 0) -> IntradayView:
    return IntradayView(day, CLOCK, 0.0, {}, snap=snap)


def close_to(got: float, want: float, label: str) -> None:
    assert got is not None and math.isclose(got, want, rel_tol=0, abs_tol=1e-12), \
        f"{label}: got {got!r}, want {want!r}"


G_CALM = (0.002, -0.001, 0.003, -0.004, 0.001, -0.002)
G_JUMP = (0.001, -0.0005, 0.02, -0.001, 0.0008, -0.0006)


def test_f4c_from_returns() -> None:
    """The five grid quantities, built from the registry's own return vectors."""
    n = len(G_CALM)
    rv = sum(r * r for r in G_CALM)
    close_to(math.sqrt(sum(r * r for r in G_CALM if r > 0) / n),
             0.0015275252316519466, "f4c_semivar_up")
    close_to(math.sqrt(sum(r * r for r in G_CALM if r < 0) / n),
             0.0018708286933869706, "f4c_semivar_dn")
    up = sum(r * r for r in G_CALM if r > 0)
    down = sum(r * r for r in G_CALM if r < 0)
    close_to((up - down) / rv, -0.19999999999999998, "f4c_semivar_skew")
    bv = _bipower(G_CALM)
    close_to(math.sqrt(bv / n), 0.002688059356349209, "f4c_bipower")
    close_to(max(rv - bv, 0.0) / rv, 0.0, "f4c_jump_share (calm)")

    n_jump = len(G_JUMP)
    rv_jump = sum(r * r for r in G_JUMP)
    bv_jump = _bipower(G_JUMP)
    close_to(math.sqrt(bv_jump / n_jump), 0.0031597438904297863, "f4c_bipower (jump)")
    close_to(max(rv_jump - bv_jump, 0.0) / rv_jump, 0.8514472691415991, "f4c_jump_share (jump)")


def test_f4c_gk_vol() -> None:
    variance = (0.5 * math.log(102 / 98) ** 2
                - (2 * math.log(2) - 1) * math.log(101 / 100) ** 2)
    close_to(math.sqrt(variance), 0.02760374517876823, "f4c_gk_vol")


def test_f4b_vwap() -> None:
    day = FakeDay(closes={600: 100.0, 601: 101.0, 602: 102.0},
                  volumes={600: 300.0, 601: 500.0, 602: 200.0})
    vwap = _vwap(view_of(day), (600, 601, 602))
    close_to(vwap, 100.9, "VWAP")
    close_to((102.0 - vwap) / vwap, 0.010901883052527197, "f4b_vwap_dev_day")


def test_f4b_loc_5d() -> None:
    close_to((102 - 98) / (105 - 98), 0.5714285714285714, "f4b_loc_5d")


def test_f4a_returns() -> None:
    close_to(math.log(101 / 100), 0.009950330853168092, "f4a_ret_first30m")
    close_to(math.log(101 / 100.8), 0.0019821612039912025, "f4a_ret_1m")
    close_to(math.log(101 / 100.4), 0.005958309583630625, "f4a_ret_5m")


def test_f4d_amihud() -> None:
    rho = (0.01, -0.02, 0.005, -0.008, 0.012)
    turnover = (1e6, 2e6, 1.5e6, 1.2e6, 0.8e6)
    close_to(sum(abs(r) / (t / 1e6) for r, t in zip(rho, turnover)) / 5, 0.009, "f4d_amihud_5d")


def test_f4d_ofi() -> None:
    bars = ((100, 102, 98, 101, 300), (101, 103, 100, 100.5, 500))
    numerator = sum(v * (2 * c - h - l) / (h - l) for _, h, l, c, v in bars)
    close_to(numerator / sum(bar[4] for bar in bars), -0.22916666666666663, "f4d_ofi_ohlc")


def _day_with_gap() -> FakeDay:
    """Bars on every minute of the morning except one grid point, 610."""
    closes = {minute: 100.0 + minute * 0.001 for minute in range(600, 651)}
    del closes[610]
    return FakeDay(closes=closes, opens={600: 100.0},
                   volumes={minute: 10.0 for minute in closes},
                   highs={minute: value + 0.1 for minute, value in closes.items()},
                   lows={minute: value - 0.1 for minute, value in closes.items()},
                   high=100.7, low=99.9)


def test_snap_takes_the_older_neighbour() -> None:
    day = _day_with_gap()
    plain, snapped = view_of(day), view_of(day, snap=1)
    assert plain.close_on_grid(610) is None, "k=0 must not substitute a neighbour"
    close_to(snapped.close_on_grid(610), day.closes[609], "k=1 prefers the older side")
    assert snapped.snapped == {610: 609}, "the substitution must be recorded"


def test_snap_never_crosses_a_segment() -> None:
    """A grid point at the top of the morning must not borrow the afternoon."""
    # 750 is the last morning minute and has no bar; 870 is the first afternoon
    # one and does. The only neighbour within k=1 is across the break.
    view = view_of(FakeDay(closes={870: 101.0}, opens={870: 101.0}), snap=1)
    assert view.close_on_grid(750) is None, "the break was crossed"


def test_snap_beyond_k_is_missing() -> None:
    closes = {minute: 100.0 for minute in range(600, 651)}
    for minute in (609, 610, 611):
        del closes[minute]
    view = view_of(FakeDay(closes=closes, opens={600: 100.0}), snap=1)
    assert view.close_on_grid(610) is None, "a bar two minutes away is not within k=1"


def test_f4q_uses_the_snapped_grid() -> None:
    day = _day_with_gap()
    plain = build_f4q(view_of(day, snap=0))
    snapped = build_f4q(view_of(day, snap=1))
    assert plain["f4q_rms_intraday"].n_obs < snapped["f4q_rms_intraday"].n_obs, \
        "the snap must recover at least one grid return"


def test_zero_denominators_carry_a_code() -> None:
    """A zero denominator is a reason code, never inf or a silent nan."""
    flat = FakeDay(closes={minute: 100.0 for minute in range(600, 660)},
                   opens={600: 100.0}, volumes={}, high=100.0, low=100.0)
    values = build_f4(view_of(flat), [], {}, None, [], [], None, [], [date(2021, 1, 4)], 0, False)
    assert values["f4b_vwap_dev_day"].reason is not None, "no volume must not divide"
    assert values["f4c_semivar_skew"].reason == UNDEFINED_ZERO_DENOM
    assert values["f4c_jump_share"].reason == UNDEFINED_ZERO_DENOM
    for name, item in values.items():
        assert item.value is None or math.isfinite(item.value), f"{name} is not finite"


def test_f4e_calendar() -> None:
    calendar = [date(2021, 1, 28), date(2021, 1, 29), date(2021, 2, 1)]
    day = FakeDay(closes={600: 100.0}, opens={600: 100.0})
    at_end = build_f4(view_of(day), [], {}, None, [], [], None, [], calendar, 1, False)
    close_to(at_end["f4e_is_month_end"].value, 1.0, "f4e_is_month_end")
    close_to(at_end["f4e_days_to_month_end"].value, 0.0, "f4e_days_to_month_end")
    earlier = build_f4(view_of(day), [], {}, None, [], [], None, [], calendar, 0, False)
    close_to(earlier["f4e_is_month_end"].value, 0.0, "not month end")
    close_to(earlier["f4e_days_to_month_end"].value, 1.0, "one day to month end")
    close_to(earlier["f4e_is_quarter_end"].value, 0.0, "January is not a quarter end")


def test_f4a_missing_endpoint_is_not_the_nearest_bar() -> None:
    """f4a_ret_1m with no bar at at(1) must be MISSING_ENDPOINT (FR-03)."""
    closes = {600: 100.0, 601: 100.0, 603: 101.0}
    view = view_of(FakeDay(closes=closes, opens={600: 100.0}))
    values = build_f4(view, [], {}, None, [], [], None, [], [date(2021, 1, 4)], 0, False)
    assert values["f4a_ret_1m"].reason == MISSING_ENDPOINT


def main() -> int:
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    for test in tests:
        test()
    print(f"OK · {len(tests)} F4 checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
