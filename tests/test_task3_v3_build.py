"""T1 unit tests for Task 3 v3 module M2 — point-in-time spine.

Coverage follows core_structure.md section 9 and protocol 4.2-4.5: destructive
cutoff, availability A1-A4, dynamic forecast origin, lag cap, completeness and
the common fallback ladder.

Run with ``python -m pytest tests/test_task3_v3_build.py``.
"""

from __future__ import annotations

import unittest
from datetime import date, datetime, time, timedelta

import pandas as pd

from src.task3.versions3.pipeline import schemas
from src.task3.versions3.pipeline.build import cutoff
from src.task3.versions3.pipeline.build.completeness import (
    FALLBACK_PREVCLOSE,
    FALLBACK_RW,
    CompletenessPolicy,
    build_spine_frame,
    completeness_verdict,
    expected_bars,
    minimum_required_bars,
)
from src.task3.versions3.pipeline.build.origin import ForecastOrigin, forecast_origin
from src.task3.versions3.pipeline.errors import ContractError
from src.task3.versions3.pipeline.io import calendar as trading_calendar

BANGKOK = "Asia/Bangkok"
SYMBOL = "KBANK"

#: The committed point-in-time schedule: both regimes close 16:30, nothing
#: published as short, so ``c_t`` is 15:59 on every day of these fixtures.
SCHEDULE = trading_calendar.regime_schedule(A="16:30:00", B="16:30:00")


def _schedule_with_published_short(day: date, close: time) -> trading_calendar.SessionSchedule:
    """The same schedule, plus one early close published a week in advance."""
    return trading_calendar.SessionSchedule(
        regime_close={"A": time(16, 30), "B": time(16, 30)},
        specials={
            day: trading_calendar.SpecialSession(
                trade_date=day,
                scheduled_close=close,
                as_of=day - timedelta(days=7),
                reason="published half-day",
                source="test",
            )
        },
    )


def _stamp(day: date, hour: int, minute: int) -> pd.Timestamp:
    return pd.Timestamp(
        year=day.year,
        month=day.month,
        day=day.day,
        hour=hour,
        minute=minute,
        tz=BANGKOK,
    )


def _bar(
    day: date,
    open_h: int,
    open_m: int,
    session: str,
    price: float,
) -> dict:
    start = _stamp(day, open_h, open_m)
    return {
        "symbol": SYMBOL,
        "trade_date": day,
        "timestamp": start,
        "bar_end": start + pd.Timedelta(minutes=10),
        "session": session,
        "open": price,
        "high": price + 0.25,
        "low": price - 0.25,
        "close": price,
    }


def _frame(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows).sort_values("bar_end").reset_index(drop=True)


def _normal_day(day: date) -> pd.DataFrame:
    return _frame(
        [
            _bar(day, 10, 0, "morning", 100.0),
            _bar(day, 15, 40, "afternoon", 101.0),
            # timestamp is before 16:00, but bar_end is after the 15:59 cutoff.
            _bar(day, 15, 50, "afternoon", 999.0),
            _bar(day, 16, 20, "afternoon", 102.0),
            _bar(day, 16, 30, "closing_label", 5000.0),
        ]
    )


def _outage_day(day: date) -> pd.DataFrame:
    return _frame(
        [
            _bar(day, 16, 20, "afternoon", 100.0),
            _bar(day, 16, 30, "closing_label", 5000.0),
        ]
    )


def _segment(start: time, count: int) -> tuple[time, ...]:
    cursor = datetime.combine(date(2000, 1, 1), start)
    return tuple((cursor + timedelta(minutes=10 * index)).time() for index in range(count))


def _policy() -> CompletenessPolicy:
    # A: 16 morning + 9 legacy-afternoon endpoints = modal 25.
    grid_a = (*_segment(time(10, 0), 16), *_segment(time(14, 30), 9))
    # B: 16 morning + intermission 14:00 + 11 afternoon endpoints = modal 28.
    grid_b = (*_segment(time(10, 0), 16), *_segment(time(14, 0), 12))
    return CompletenessPolicy(
        modal_expected_bars={"A": 25, "B": 28},
        expected_bar_ends={"A": grid_a, "B": grid_b},
        completeness_ratio="0.8",
        max_lag_bars=6,
    )


def _short_day(day: date) -> pd.DataFrame:
    rows: list[dict] = []
    for endpoint in _segment(time(10, 0), 16):
        end = datetime.combine(day, endpoint)
        start = end - timedelta(minutes=10)
        rows.append(_bar(day, start.hour, start.minute, "morning", 100.0))
    rows.append(_bar(day, 13, 50, "intermission", 101.0))  # bar_end 14:00
    rows.append(_bar(day, 14, 0, "afternoon", 102.0))  # establishes close 14:10
    return _frame(rows)


def _origin(*, n_bars: int, lag: int | None, price: float | None = 100.0) -> ForecastOrigin:
    day = date(2022, 4, 18)
    if lag is None:
        return ForecastOrigin(pd.NaT, None, pd.NaT, None, n_bars)
    end = _stamp(day, 15, 50) - pd.Timedelta(minutes=10 * lag)
    return ForecastOrigin(end - pd.Timedelta(minutes=10), price, end, lag, n_bars)


class CutoffAndAvailabilityTest(unittest.TestCase):
    day = date(2025, 3, 27)

    def test_step_four_drops_by_bar_end_not_timestamp(self) -> None:
        raw = _normal_day(self.day)
        mechanics = cutoff.day_cutoff(raw, SCHEDULE)
        visible = cutoff.available_bars(raw, mechanics.c_t)
        self.assertEqual(mechanics.c_t, _stamp(self.day, 15, 59))
        self.assertEqual(visible["bar_end"].max(), _stamp(self.day, 15, 50))
        self.assertNotIn(999.0, visible["close"].tolist())
        self.assertNotIn("closing_label", visible["session"].tolist())

    def test_off_grid_timestamp_stops_at_a2(self) -> None:
        raw = _normal_day(self.day)
        raw.loc[raw["timestamp"] == _stamp(self.day, 15, 40), "timestamp"] = _stamp(
            self.day, 15, 41
        )
        with self.assertRaises(ContractError) as caught:
            cutoff.available_bars(raw, cutoff.day_cutoff(raw, SCHEDULE).c_t)
        self.assertEqual(caught.exception.gate_id, "A2")

    def test_broken_ohlc_stops_at_a3(self) -> None:
        raw = _normal_day(self.day)
        raw.loc[raw["timestamp"] == _stamp(self.day, 15, 40), "high"] = 1.0
        with self.assertRaises(ContractError) as caught:
            cutoff.available_bars(raw, cutoff.day_cutoff(raw, SCHEDULE).c_t)
        self.assertEqual(caught.exception.gate_id, "A3")

    def test_zero_volume_bar_is_kept_and_counted(self) -> None:
        raw = _normal_day(self.day)
        raw["volume"] = 100.0
        raw.loc[raw["timestamp"] == _stamp(self.day, 15, 40), "volume"] = 0.0
        visible = cutoff.available_bars(raw, cutoff.day_cutoff(raw, SCHEDULE).c_t)
        self.assertEqual(cutoff.zero_volume_bars(visible), 1)


class ForecastOriginTest(unittest.TestCase):
    day = date(2025, 3, 27)

    def test_latest_available_bar_defines_tau_and_L(self) -> None:
        raw = _normal_day(self.day)
        mechanics = cutoff.day_cutoff(raw, SCHEDULE)
        origin = forecast_origin(cutoff.available_bars(raw, mechanics.c_t), mechanics.c_t)
        self.assertEqual(origin.tau_star, _stamp(self.day, 15, 40))
        self.assertEqual(origin.L, 101.0)
        self.assertEqual(origin.L_bar_end, _stamp(self.day, 15, 50))
        self.assertEqual(origin.L_lag_bars, 0)

    def test_missing_latest_slot_increments_lag(self) -> None:
        bars = _frame([_bar(self.day, 15, 30, "afternoon", 101.0)])
        origin = forecast_origin(bars, _stamp(self.day, 15, 59))
        self.assertEqual(origin.L_lag_bars, 1)

    def test_lag_is_recorded_even_beyond_the_policy_cap(self) -> None:
        bars = _frame([_bar(self.day, 14, 30, "afternoon", 101.0)])
        origin = forecast_origin(bars, _stamp(self.day, 15, 59))
        self.assertEqual(origin.L_lag_bars, 7)
        self.assertTrue(origin.has_origin)

    def test_zero_visible_bars_produces_no_origin(self) -> None:
        raw = _outage_day(date(2021, 4, 1))
        mechanics = cutoff.day_cutoff(raw, SCHEDULE)
        origin = forecast_origin(cutoff.available_bars(raw, mechanics.c_t), mechanics.c_t)
        self.assertFalse(origin.has_origin)
        self.assertEqual(origin.n_bars_before_cutoff, 0)
        self.assertIsNone(origin.L_lag_bars)

    def test_missing_cutoff_stops_even_when_the_frame_is_empty(self) -> None:
        empty = _normal_day(self.day).iloc[0:0]
        with self.assertRaises(ContractError):
            forecast_origin(empty, pd.NaT)

    def test_origin_rejects_a_raw_post_cutoff_frame(self) -> None:
        with self.assertRaises(ContractError) as caught:
            forecast_origin(_normal_day(self.day), _stamp(self.day, 15, 59))
        self.assertEqual(caught.exception.gate_id, "T10-G1_CUTOFF")


class CompletenessTest(unittest.TestCase):
    policy = _policy()

    def test_normal_expected_count_comes_from_the_injected_regime_policy(self) -> None:
        raw = _normal_day(date(2025, 3, 27))
        self.assertEqual(expected_bars(cutoff.day_cutoff(raw, SCHEDULE), self.policy), 28)
        self.assertEqual(minimum_required_bars(28, self.policy), 23)

    def test_published_short_session_uses_only_grid_endpoints_through_cutoff(self) -> None:
        """A half-day announced in advance keeps its moved cutoff and its row."""
        day = date(2025, 3, 28)
        schedule = _schedule_with_published_short(day, time(14, 10))
        raw = _short_day(day)
        mechanics = cutoff.day_cutoff(raw, schedule)
        visible = cutoff.available_bars(raw, mechanics.c_t)
        origin = forecast_origin(visible, mechanics.c_t)
        expected = expected_bars(mechanics, self.policy)
        verdict = completeness_verdict(
            origin,
            expected,
            self.policy,
            unscheduled_early_close=mechanics.unscheduled_early_close,
        )
        self.assertEqual(mechanics.c_t, _stamp(day, 14, 0))
        self.assertTrue(mechanics.short_session)
        self.assertFalse(mechanics.unscheduled_early_close)
        self.assertEqual(mechanics.flag, cutoff.SHORT_SESSION)
        self.assertEqual(origin.n_bars_before_cutoff, 17)
        self.assertEqual(expected, 17)
        self.assertEqual(verdict.minimum_bars, 14)
        self.assertTrue(verdict.uses_model)

    def test_unpublished_early_close_fails_closed_to_previous_close(self) -> None:
        """The same day with nothing published: c_t stays 15:59 and the row falls.

        Under the old rule the cutoff moved to 14:00 using a close nobody could
        know at 14:00. Now the cutoff does not move, so the last surviving bar is
        the session's own last bar — and the day is refused rather than modelled.
        """
        day = date(2025, 3, 28)
        raw = _short_day(day)
        mechanics = cutoff.day_cutoff(raw, SCHEDULE)
        visible = cutoff.available_bars(raw, mechanics.c_t)
        origin = forecast_origin(visible, mechanics.c_t)
        expected = expected_bars(mechanics, self.policy)
        verdict = completeness_verdict(
            origin,
            expected,
            self.policy,
            previous_close=99.0,
            unscheduled_early_close=mechanics.unscheduled_early_close,
        )
        self.assertEqual(mechanics.c_t, _stamp(day, 15, 59))
        self.assertFalse(mechanics.short_session)
        self.assertTrue(mechanics.unscheduled_early_close)
        self.assertEqual(mechanics.flag, cutoff.SHORT_SESSION_UNSCHEDULED)
        self.assertEqual(expected, 28)
        self.assertEqual(verdict.fallback_layer, 3)
        self.assertEqual(verdict.fallback_flag, FALLBACK_PREVCLOSE)
        self.assertEqual(verdict.fallback_prediction, 99.0)

    def test_fail_closed_refuses_the_origin_even_when_the_lag_is_inside_the_cap(
        self,
    ) -> None:
        """2021-03-31 ended at 15:40: lag 1, well inside the 6-bar cap.

        Without the explicit fail-closed branch this day would have passed every
        gate while its forecast origin carried the closing price.
        """
        verdict = completeness_verdict(
            _origin(n_bars=25, lag=1),
            25,
            self.policy,
            previous_close=99.0,
            unscheduled_early_close=True,
        )
        self.assertEqual(verdict.fallback_layer, 3)
        self.assertEqual(verdict.fallback_flag, FALLBACK_PREVCLOSE)

    def test_incomplete_row_with_usable_L_uses_random_walk(self) -> None:
        verdict = completeness_verdict(_origin(n_bars=16, lag=0), 25, self.policy)
        self.assertTrue(verdict.DATA_INCOMPLETE)
        self.assertEqual(verdict.fallback_layer, 2)
        self.assertEqual(verdict.fallback_flag, FALLBACK_RW)
        self.assertEqual(verdict.fallback_prediction, 100.0)

    def test_zero_bar_row_uses_previous_close(self) -> None:
        verdict = completeness_verdict(
            _origin(n_bars=0, lag=None), 25, self.policy, previous_close=99.5
        )
        self.assertEqual(verdict.fallback_layer, 3)
        self.assertEqual(verdict.fallback_flag, FALLBACK_PREVCLOSE)
        self.assertEqual(verdict.fallback_prediction, 99.5)

    def test_origin_beyond_lag_cap_uses_previous_close(self) -> None:
        verdict = completeness_verdict(
            _origin(n_bars=25, lag=7), 25, self.policy, previous_close=99.5
        )
        self.assertTrue(verdict.DATA_INCOMPLETE)
        self.assertEqual(verdict.fallback_layer, 3)

    def test_missing_both_origin_and_previous_close_stops(self) -> None:
        with self.assertRaises(ContractError):
            completeness_verdict(_origin(n_bars=0, lag=None), 25, self.policy)


class SpineFrameTest(unittest.TestCase):
    policy = _policy()

    def test_spine_has_one_schema_valid_row_per_symbol_day(self) -> None:
        bars = pd.concat(
            [
                _normal_day(date(2025, 3, 27)),
                _outage_day(date(2021, 4, 1)),
                _short_day(date(2025, 3, 28)),
            ],
            ignore_index=True,
        )
        spine = build_spine_frame(bars, self.policy, SCHEDULE)
        schemas.ORIGIN_INFO.validate(spine)
        self.assertEqual(len(spine), 3)
        self.assertEqual(tuple(spine.columns), schemas.ORIGIN_INFO.required_names)
        self.assertFalse(any(name.startswith("f0_") for name in spine.columns))
        self.assertNotIn("P", spine.columns)

    def test_spine_preserves_the_zero_bar_outage_without_inventing_L(self) -> None:
        spine = build_spine_frame(_outage_day(date(2021, 4, 1)), self.policy, SCHEDULE)
        row = spine.iloc[0]
        self.assertEqual(row["n_bars_before_cutoff"], 0)
        self.assertTrue(pd.isna(row["L"]))
        self.assertTrue(pd.isna(row["tau_star"]))
        self.assertTrue(pd.isna(row["L_lag_bars"]))

    def test_unpublished_early_close_row_is_flagged_and_measured_against_the_modal(
        self,
    ) -> None:
        day = date(2025, 3, 28)
        spine = build_spine_frame(_short_day(day), self.policy, SCHEDULE)
        row = spine.iloc[0]
        self.assertEqual(row["c_t"], _stamp(day, 15, 59))
        # 18, not the 17 of the published-short case: with the cutoff left at
        # 15:59 the session's own last bar (bar_end 14:10) survives A1. That is
        # precisely why the row must not be modelled.
        self.assertEqual(row["n_bars_before_cutoff"], 18)
        # The regime modal, not a cutoff the day's own bars defined.
        self.assertEqual(row["expected_bars"], 28)
        self.assertEqual(row["session_flag"], cutoff.SHORT_SESSION_UNSCHEDULED)
        self.assertEqual(row["L_bar_end"], _stamp(day, 14, 10))

    def test_published_short_session_row_keeps_its_moved_cutoff(self) -> None:
        day = date(2025, 3, 28)
        schedule = _schedule_with_published_short(day, time(14, 10))
        spine = build_spine_frame(_short_day(day), self.policy, schedule)
        row = spine.iloc[0]
        self.assertEqual(row["c_t"], _stamp(day, 14, 0))
        self.assertEqual(row["expected_bars"], 17)
        self.assertEqual(row["session_flag"], cutoff.SHORT_SESSION)

    def test_normal_day_row_carries_no_session_flag(self) -> None:
        spine = build_spine_frame(_normal_day(date(2025, 3, 27)), self.policy, SCHEDULE)
        self.assertEqual(spine.iloc[0]["session_flag"], "")


if __name__ == "__main__":
    unittest.main()
