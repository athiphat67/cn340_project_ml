"""Formula and clock tests for M2 (FEATURES.md §12, T-01..T-13, T-20).

Expected values come from FEATURES.md §11, which was produced by an independent
oracle (``research/worked_examples.py``), never by this implementation.
Tolerances are the ones pinned in §12 and are not loosened here.
"""

from __future__ import annotations

import math
from datetime import date

import numpy as np
import pytest

from src.task3.versions4.pipeline.m2 import features as F
from src.task3.versions4.pipeline.m2.clock import SessionClock
from src.task3.versions4.pipeline.m2.features import DailyRow, IntradayView, Value
from src.task3.versions4.pipeline.m2.frames import IntradayDay

RTOL, ATOL = 1e-12, 1e-15

# The synthetic schedule of FEATURES.md §3.1: morning 10:01-12:30, afternoon
# 14:31-16:30, |M_t| = 239 with theta at 15:59.
SYNTHETIC = SessionClock.from_schedule(((601, 750), (871, 990)), 959)
# The approved SET schedule (S26).
APPROVED = SessionClock.from_schedule(((600, 750), (870, 990)), 959)


def _day(closes: dict[int, float], opens: dict[int, float] | None = None,
         high: float | None = None, low: float | None = None) -> IntradayDay:
    record = IntradayDay("AAA", date(2023, 1, 4))
    record.closes = dict(closes)
    record.opens = dict(opens or {min(closes): closes[min(closes)]}) if closes else {}
    record.high = high if high is not None else (max(closes.values()) if closes else None)
    record.low = low if low is not None else (min(closes.values()) if closes else None)
    return record


def _view(record: IntradayDay, clock: SessionClock = APPROVED,
          coverage: float = 0.0, thresholds: dict | None = None) -> IntradayView:
    return IntradayView(record, clock, coverage, thresholds)


# --------------------------------------------------------------------- T-09..T-13

def test_t09_clock_walks_the_schedule_not_the_rows():
    assert SYNTHETIC.scheduled_count == 239
    theta = 959
    assert SYNTHETIC.at(theta, 1) == 958          # 15:58
    assert SYNTHETIC.at(theta, 10) == 949         # 15:49
    assert SYNTHETIC.at(theta, 30) == 929         # 15:29
    assert SYNTHETIC.at(theta, 60) == 899         # 14:59
    assert SYNTHETIC.at(theta, 88) == 871         # first afternoon minute
    assert SYNTHETIC.at(theta, 89) == 750         # 12:30, across the break
    assert SYNTHETIC.at(theta, 120) == 719        # 11:59


def test_t13_underflow_never_wraps():
    assert SYNTHETIC.at(959, 238) == 601
    assert SYNTHETIC.at(959, 239) is None  # must fail, not wrap to the tail


def test_t12_a_stale_origin_moves_every_endpoint():
    record = _day({minute: 100.0 for minute in APPROVED.minutes if minute <= 952})
    view = _view(record)
    assert view.theta == 952
    assert record.origin_age_tm(APPROVED) == 7
    assert APPROVED.at(952, 30) == 922
    assert APPROVED.at(952, 120) == 713   # every endpoint slides with the anchor (FR-02)
    assert APPROVED.at(959, 120) == 720


def test_t10_a_missing_endpoint_is_not_the_nearest_bar():
    record = _day({959: 101.0, 928: 99.0})  # 15:29 is absent, 15:28 is not a substitute
    view = _view(record)
    assert view.close_at(30) == (None, F.MISSING_ENDPOINT)
    assert view.ret(30).reason == F.MISSING_ENDPOINT


def test_t11_no_grid_return_crosses_the_midday_break():
    for start, end in APPROVED.grid_pairs(959):
        assert APPROVED.segment_of(start) == APPROVED.segment_of(end)
    assert len(APPROVED.grid_pairs(959)) == 23  # 15 morning + 8 afternoon


# ------------------------------------------------------------------- T-01, T-02

def test_t01_log_returns_match_the_oracle():
    prev = DailyRow(day=date(2023, 1, 3), label=99.0, origin=99.0, high=None, low=None,
                    dividend=0.0, xd_known=True)
    record = _day({959: 101.0}, opens={959: 100.0}, high=102.0, low=98.0)
    values = F.build_f0(_view(record), prev, dividend_today=0.50, xd_known_today=True)
    assert values["f0_ret_prev_open"].value == pytest.approx(0.015037877364540502, rel=RTOL)
    assert values["f0_ret_open_L"].value == pytest.approx(0.009950330853168092, rel=RTOL)
    assert values["f0_range_intraday"].value == pytest.approx(0.039603960396039604, rel=RTOL)


def test_t01_a_dividend_that_cancels_the_drop_gives_zero():
    assert F._log_ratio(99.0 + 1.0, 100.0) == pytest.approx(0.0, abs=ATOL)


def test_t02_rms_is_not_rv_rvol_or_sd():
    returns = [0.01, -0.01]
    rv = sum(r * r for r in returns)
    rvol = math.sqrt(rv)
    rms = math.sqrt(rv / len(returns))
    assert rv == pytest.approx(0.0002, rel=RTOL)
    assert rvol == pytest.approx(0.01414213562373095, rel=RTOL)
    assert rms == pytest.approx(0.01, rel=RTOL)
    assert F._sd(returns) == pytest.approx(0.01414213562373095, rel=RTOL)
    assert rms != pytest.approx(rvol, rel=1e-6)


# ------------------------------------------------------------------------- T-03

def test_t03_ols_runs_on_trading_minutes_not_row_index():
    x = [0, 1, 2, 4, 5]
    y = [2 + 0.01 * value for value in x]
    slope, r2 = F._ols(x, y)
    assert slope == pytest.approx(0.01, rel=1e-9)
    assert r2 == pytest.approx(1.0, rel=RTOL)
    wrong, _ = F._ols(range(len(x)), y)
    assert wrong == pytest.approx(0.012999999999999989, rel=1e-9)
    assert abs(wrong - slope) > 0.002  # the ban list exists because of this gap


# ------------------------------------------------------------------- T-04, T-05

def test_t04_parkinson_matches_the_oracle():
    history = [DailyRow(day=date(2023, 1, day), label=100.0, origin=100.0,
                        high=100.0 * math.exp(0.02), low=100.0, dividend=0.0, xd_known=True)
               for day in range(1, 6)]
    value = F._parkinson(history).value
    assert value ** 2 == pytest.approx(0.00014426950408889634, rel=1e-9)
    assert value == pytest.approx(0.012011224087864498, rel=1e-9)


def test_t05_location_edges_and_zero_denominator():
    low_end = _day({959: 98.0}, high=102.0, low=98.0)
    high_end = _day({959: 102.0}, high=102.0, low=98.0)
    flat = _day({959: 100.0}, high=100.0, low=100.0)
    empty = {}

    def loc(record):
        return F.build_f1(_view(record), [], None, [], [], lambda days: True,
                          Value.missing(F.WINDOW_UNDERFLOW), False)["f1_loc_day"]

    assert loc(low_end).value == pytest.approx(0.0, abs=ATOL)
    assert loc(high_end).value == pytest.approx(1.0, rel=RTOL)
    assert loc(flat).reason == F.UNDEFINED_ZERO_DENOM
    numbers, reasons = F.impute({"f1_loc_day": loc(flat)})
    assert numbers["f1_loc_day"] == 0.5 and reasons["f1_loc_day"] == F.UNDEFINED_ZERO_DENOM
    assert empty == {}


# ------------------------------------------------------------------------- T-06

def test_t06_z_score_uses_ddof_one():
    closes = [100.0, 101.0, 102.0, 101.0, 100.5]
    origin = 102.0
    mean = sum(closes) / len(closes)
    correct = (origin - mean) / F._sd(closes)
    wrong = (origin - mean) / float(np.std(np.asarray(closes), ddof=0))
    assert correct == pytest.approx(1.4832396974191249, rel=RTOL)
    assert wrong == pytest.approx(1.6583123951776912, rel=RTOL)


# ------------------------------------------------------------------------- T-07

def test_t07_db2_filters_and_fixture():
    import pywt

    assert pywt.__version__ == "1.8.0"  # pinned; a different build needs a new cross-check
    wavelet = pywt.Wavelet("db2")
    h, g = wavelet.dec_lo, wavelet.dec_hi
    assert sum(h) == pytest.approx(math.sqrt(2), abs=1e-15)
    assert sum(g) == pytest.approx(0.0, abs=1e-15)
    assert sum(value ** 2 for value in h) == pytest.approx(1.0, abs=1e-15)
    assert sum(a * b for a, b in zip(h, g)) == pytest.approx(0.0, abs=1e-15)

    fixture = [3, 7, 1, 1, -2, 5, 4, 6] * 2
    record = _day({minute: 1.0 for minute in APPROVED.minutes})
    view = _view(record)
    a2, d2, d1 = pywt.wavedec(np.asarray(fixture, dtype=float), "db2",
                              mode="symmetric", level=2)
    assert (len(d1), len(d2), len(a2)) == (9, 6, 6)
    total = float((a2 ** 2).sum() + (d2 ** 2).sum() + (d1 ** 2).sum())
    assert total == pytest.approx(471.55320323027524, rel=1e-12)
    assert total != pytest.approx(sum(value ** 2 for value in fixture), rel=1e-6)
    assert float(a2[-1]) == pytest.approx(10.982050807568873, rel=RTOL)
    assert F._ols(range(6), a2.tolist())[0] == pytest.approx(0.07782058738203322, rel=1e-11)
    assert float((d1 ** 2).sum()) / total == pytest.approx(0.12705013554028544, rel=RTOL)
    assert float((d2 ** 2).sum()) / total == pytest.approx(0.07806966999204687, rel=RTOL)
    assert F._sd(d1.tolist()) == pytest.approx(1.8797329197725505, rel=RTOL)
    assert view.theta == 959


def test_t07_relative_energy_is_scale_invariant():
    import pywt

    fixture = np.asarray([3, 7, 1, 1, -2, 5, 4, 6] * 2, dtype=float)
    def re_d1(x):
        a2, d2, d1 = pywt.wavedec(x, "db2", mode="symmetric", level=2)
        return float((d1 ** 2).sum()) / float((a2 ** 2).sum() + (d2 ** 2).sum() + (d1 ** 2).sum())
    assert re_d1(fixture * 3) == pytest.approx(re_d1(fixture), rel=RTOL)


def test_t07_vanishing_moments_kill_a_linear_input():
    import pywt

    linear = np.asarray([0.5 + 0.001 * i for i in range(16)], dtype=float)
    _, _, d1 = pywt.wavedec(linear, "db2", mode="symmetric", level=2)
    interior = np.abs(d1[1:-1])
    assert interior.max() < 1e-16  # atol 1e-12 would pass a broken filter bank


def test_f3_needs_sixteen_returns_and_fails_closed():
    record = _day({minute: 100.0 + minute for minute in APPROVED.minutes if minute >= 900})
    values = F.build_f3(_view(record))
    assert {value.reason for value in values.values()} == {F.WINDOW_UNDERFLOW}
    numbers, reasons = F.impute(values)
    assert numbers["f3_wav_re_d1"] == 0.0 and reasons["f3_wav_re_d1"] == F.WINDOW_UNDERFLOW


# ------------------------------------------------------------------------- T-20

def test_t20_low_coverage_fires_and_records_the_counts():
    dense = _day({minute: 100.0 + 0.01 * minute for minute in APPROVED.minutes})
    sparse = _day({minute: 100.0 for minute in APPROVED.minutes if minute % 10 == 9})
    covered = F.build_f0(_view(dense, coverage=0.7647058823529411), None, 0.0, True)
    assert covered["f0_rms_intraday"].reason is None
    assert covered["f0_rms_intraday"].n_sched == 23

    thin = F.build_f0(_view(sparse, coverage=0.7647058823529411), None, 0.0, True)
    assert thin["f0_rms_intraday"].reason == F.LOW_COVERAGE
    assert thin["f0_rms_intraday"].n_obs is not None


def test_imputation_constants_cover_every_registered_feature():
    assert set(F.IMPUTATION) >= set(F.ALL_FEATURES)
    # 44 through F3 (S25), plus the twenty F4 formulas and the eight snapped IDs
    # registered by S30. FSQ swaps IDs in place, so it stays the size of FS1.
    assert len(F.ALL_FEATURES) == 72
    assert len(F.F4) == 20 and len(F.F4Q) == 8
    assert len(F.FEATURE_SETS["FS0"]) == 11
    assert len(F.FEATURE_SETS["FS1"]) == 32
    assert len(F.FEATURE_SETS["FS2"]) == 39
    assert len(F.FEATURE_SETS["FS3"]) == 37
    assert len(F.FEATURE_SETS["FS4"]) == 44
    assert len(F.FEATURE_SETS["FS5"]) == 36
    assert len(F.FEATURE_SETS["FS6"]) == 35
    assert len(F.FEATURE_SETS["FS7"]) == 38
    assert len(F.FEATURE_SETS["FS8"]) == 36
    assert len(F.FEATURE_SETS["FS9"]) == 35
    assert len(F.FEATURE_SETS["FSQ"]) == 32
    assert set(F.FEATURE_SETS["FSQ"]).isdisjoint(F.SNAP_REPLACES)


def test_peer_regression_is_rolling_and_matches_the_oracle():
    # Sixty daily returns on the line y = 2x + 0.001, the §11.6 relationship.
    peer_steps = [(-0.01, 0.0, 0.01)[index % 3] for index in range(60)]
    own, peer = [1.0], [1.0]
    for step in peer_steps:
        peer.append(peer[-1] * math.exp(step))
        own.append(own[-1] * math.exp(2 * step + 0.001))

    short = F._peer_regression({"BBL": peer[:4]}, own[:4])
    assert short[0].reason == F.WINDOW_UNDERFLOW  # 61 origins are required

    beta, corr = F._peer_regression({"BBL": peer}, own)
    assert beta.value == pytest.approx(2.0, rel=1e-9)
    assert corr.value == pytest.approx(1.0, rel=1e-9)
    # FR-07: the hedged move is not the OLS residual — it keeps the intercept.
    hedged = (2 * 0.01 + 0.001) - beta.value * 0.01
    assert hedged == pytest.approx(0.001, abs=1e-12)


def test_per_window_coverage_floors_override_the_single_ratio():
    """The calibrated rule gives each window family its own floor (D06)."""
    # Four interior morning endpoints missing: 15 of the 23 grid returns survive,
    # which is 0.652 — under the single 0.7647 floor, over the calibrated 0.5652.
    absent = {610, 640, 670, 700}
    thin = _day({minute: 100.0 + 0.01 * minute for minute in APPROVED.minutes
                 if minute not in absent})
    single = F.build_f0(_view(thin, coverage=0.7647058823529411), None, 0.0, True)
    assert single["f0_rms_intraday"].reason == F.LOW_COVERAGE
    assert single["f0_rms_intraday"].n_obs == 15

    calibrated = F.build_f0(
        _view(thin, coverage=0.7647058823529411,
              thresholds={F.DAY_GRID: 0.5652, F.GRID_60M: 0.5, F.BARS_120M: 0.7521}),
        None, 0.0, True)
    assert calibrated["f0_rms_intraday"].reason is None
    assert calibrated["f0_rms_intraday"].n_sched == 23
