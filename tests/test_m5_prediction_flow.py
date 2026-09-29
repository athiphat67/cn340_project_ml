from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path
import unittest
from zoneinfo import ZoneInfo

from src.live_fetcher.manual.mt5_import import MT5_SOURCE
from src.live_fetcher.prediction.model_adapters import FailedModelProvider, Task3JsonAdapter
from src.live_fetcher.prediction.prediction_runner import run_prediction_batch
from src.live_fetcher.prediction.trading_calendar import load_calendar


ROOT = Path(__file__).resolve().parents[1]
THAI = ZoneInfo("Asia/Bangkok")
ORIGIN = date(2026, 9, 28)


class FlowStorage:
    """Minimal M4 storage seam backed only by deterministic test rows."""

    def __init__(
        self, *, prior_closes: bool = True, quote: bool = False, complete: bool = True,
        last_bar_end: time = time(15, 59), bad_close: bool = False,
        malformed_end: bool = False, malformed_source_time: bool = False,
        circular_snapshot: bool = False, timezone_verified: bool = True,
        include_tick_volume: bool = True,
    ):
        calendar = load_calendar()
        dates = []
        day = ORIGIN - timedelta(days=1)
        while len(dates) < 20:
            if calendar.is_trading_day(day):
                dates.append(day)
            day -= timedelta(days=1)
        dates.sort()
        self.outcomes = {
            symbol: [
                {"symbol": symbol, "trade_date": day.isoformat(), "close": 100 + index * 0.1}
                for index, day in enumerate(dates)
            ] if prior_closes else []
            for symbol in ("ADVANC", "KBANK")
        }
        self.bars = {
            symbol: [
                {**row, "timezone_verified": timezone_verified}
                for row in self._bars(symbol, complete, include_tick_volume)
                if datetime.fromisoformat(row["bar_end"]).time() <= last_bar_end
            ]
            for symbol in ("ADVANC", "KBANK")
        }
        self.quote = quote
        self.bad_close = bad_close
        self.malformed_end = malformed_end
        self.malformed_source_time = malformed_source_time
        self.circular_snapshot = circular_snapshot

    @staticmethod
    def _bars(symbol: str, complete: bool, include_tick_volume: bool) -> list[dict]:
        ends = [
            datetime.combine(ORIGIN, time(10, 1), THAI) + timedelta(minutes=i)
            for i in range(150)
        ] + [
            datetime.combine(ORIGIN, time(14, 31), THAI) + timedelta(minutes=i)
            for i in range(89)
        ]
        rows = []
        for index, end in enumerate(ends):
            price = 100 + index * 0.001
            row = {
                "symbol": symbol,
                "trade_date": ORIGIN.isoformat(),
                "timestamp": (end - timedelta(minutes=1)).isoformat(),
                "bar_end": end.isoformat(),
                "open": price,
                "high": price + 0.01,
                "low": price - 0.01,
                "close": price,
                "volume": 100.0,
                "session": "morning" if end.time() <= time(12, 30) else "afternoon",
                "is_set_trading_window": True,
                "is_complete": complete,
                "timezone_verified": True,
            }
            if include_tick_volume:
                row["tick_volume"] = 10.0
            rows.append(row)
        return rows

    def latest_manual_mt5_bar(self, symbol, *, trade_date, cutoff_at):
        rows = self.manual_mt5_bars(symbol, "1m", trade_date=trade_date, before=cutoff_at, limit=1)
        if not rows:
            return None
        latest = dict(rows[0])
        if self.bad_close:
            latest["close"] = 0.0
        if self.malformed_end:
            latest["bar_end"] = "not-a-timestamp"
        return latest

    def manual_mt5_bars(self, symbol, interval, *, trade_date, before=None, limit=500):
        rows = self.bars[symbol]
        if before:
            cutoff = datetime.fromisoformat(before)
            rows = [row for row in rows if datetime.fromisoformat(row["bar_end"]) <= cutoff]
        return list(reversed(rows[-limit:]))

    def outcome_rows(self, symbol, *, limit=120, before_date=None, retrieved_before=None):
        rows = self.outcomes[symbol]
        if before_date:
            rows = [row for row in rows if row["trade_date"] < before_date]
        return list(reversed(rows[-limit:]))

    def latest_observation(self, symbol, *, cutoff_at=None, received_before=None, source="oanor_set"):
        if not self.quote:
            return None
        row = {
            "symbol": symbol,
            "price": 100.0,
            "observation_time": f"{ORIGIN.isoformat()}T15:58:00+07:00",
            "source_data_time": (
                "not-a-timestamp" if self.malformed_source_time
                else f"{ORIGIN.isoformat()}T15:58:00+07:00"
            ),
            "received_time": f"{ORIGIN.isoformat()}T15:58:30+07:00",
        }
        if self.circular_snapshot:
            row["cycle"] = row
        return row

    def candle_rows(self, *_args, **_kwargs):
        return []

    def latest_prediction(self, *_args, **_kwargs):
        return None


class M5PredictionFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.calendar = load_calendar()
        self.adapter = Task3JsonAdapter(ROOT)

    def run_task3(self, storage, horizon, now, provider=None):
        return run_prediction_batch(
            storage,
            now=datetime.fromisoformat(now),
            origin_trade_date=ORIGIN,
            calendar=self.calendar,
            providers={("task3", horizon): provider or self.adapter},
            dry_run=True,
            horizons=(horizon,),
            tasks=("task3",),
            input_source=MT5_SOURCE,
        )

    def test_verified_bars_flow_through_frozen_same_day_model(self) -> None:
        result = self.run_task3(
            FlowStorage(last_bar_end=time(15, 55)), "intraday", "2026-09-28T15:59:00+07:00",
        )
        self.assertEqual(result["status_counts"], {"PREDICTED": 2})
        self.assertEqual({row["model_version"] for row in result["predictions"]}, {"v5.2-M5_RIDGE"})
        self.assertTrue(all(row["input_quality_details"]["execution_mode"] == "REPLAY"
                            for row in result["predictions"]))
        self.assertTrue(all(row["prediction_source"] == "peer_model" for row in result["predictions"]))
        self.assertTrue(all(row["input_quality"] == "healthy" for row in result["predictions"]))

    def test_manual_intraday_bars_do_not_require_optional_tick_volume(self) -> None:
        result = self.run_task3(
            FlowStorage(include_tick_volume=False), "intraday", "2026-09-28T15:59:00+07:00",
        )
        self.assertEqual(result["status_counts"], {"PREDICTED": 2})

    def test_verified_saved_cutoff_bar_flows_to_next_session_baseline(self) -> None:
        result = self.run_task3(
            FlowStorage(), "next_day", "2026-09-28T17:00:00+07:00",
        )
        self.assertEqual(result["status_counts"], {"PREDICTED": 2})
        self.assertEqual({row["target_trade_date"] for row in result["predictions"]}, {"2026-09-29"})
        self.assertEqual({row["model_version"] for row in result["predictions"]}, {"v5.3-B0_NO_CHANGE"})
        self.assertTrue(all(row["prediction_source"] == "baseline" for row in result["predictions"]))
        self.assertTrue(all(row["feature_cutoff_at"] == "2026-09-28T15:59:00+07:00"
                            for row in result["predictions"]))

    def test_provider_artifact_setup_failure_is_audited_per_slot(self) -> None:
        result = self.run_task3(
            FlowStorage(), "next_day", "2026-09-28T17:00:00+07:00",
            provider=FailedModelProvider("ImportError"),
        )
        self.assertEqual(result["status_counts"], {"BLOCKED": 2})
        self.assertTrue(all(
            row["input_quality_details"]["model_failure_category"] == "provider_factory_failure"
            and row["input_quality_details"]["execution_mode"] == "REPLAY"
            for row in result["predictions"]
        ))

    def test_next_session_baseline_requires_frozen_anchor_and_scorer_valid_close(self) -> None:
        valid = self.run_task3(
            FlowStorage(), "next_day", "2026-09-28T17:00:00+07:00",
        )
        self.assertEqual(valid["status_counts"], {"PREDICTED": 2})

        cases = (
            (FlowStorage(complete=False), "manual_bar_incomplete"),
            (FlowStorage(timezone_verified=False), "manual_bar_timezone_unverified"),
            (FlowStorage(last_bar_end=time(15, 55)), "task3_next_day_anchor_not_at_15_59"),
            (FlowStorage(last_bar_end=time(15, 43)), "task3_bar_stale_over_15_minutes"),
            (FlowStorage(bad_close=True), "task3_bar_close_not_positive"),
        )
        for storage, reason in cases:
            with self.subTest(reason=reason):
                calls = []
                result = self.run_task3(
                    storage, "next_day", "2026-09-28T17:00:00+07:00",
                    provider=lambda context: calls.append(context),
                )
                self.assertEqual(calls, [])
                self.assertEqual(result["status_counts"], {"BLOCKED": 2})
                for row in result["predictions"]:
                    self.assertIsNone(row["prediction_value"])
                    self.assertEqual(row["input_quality"], "invalid")
                    self.assertIn(reason, row["input_quality_details"]["reason"])

    def test_incomplete_bars_or_missing_history_block_task3_and_explain_feature_failure(self) -> None:
        cases = (
            (FlowStorage(complete=False), "only accepts complete bars"),
            (FlowStorage(prior_closes=False), "20 prior official closes"),
        )
        for storage, reason in cases:
            with self.subTest(reason=reason):
                result = self.run_task3(
                    storage, "intraday", "2026-09-28T15:59:00+07:00",
                )
                self.assertEqual(result["status_counts"], {"BLOCKED": 2})
                for row in result["predictions"]:
                    self.assertEqual(row["prediction_source"], "fallback")
                    self.assertIn(reason, row["input_quality_details"]["feature_snapshot_error"])

    def test_quote_snapshots_never_reach_task3_inference(self) -> None:
        calls = []
        result = run_prediction_batch(
            FlowStorage(quote=True),
            now=datetime.fromisoformat("2026-09-28T15:59:00+07:00"),
            origin_trade_date=ORIGIN,
            calendar=self.calendar,
            providers={("task3", "intraday"): lambda context: calls.append(context)},
            dry_run=True,
            horizons=("intraday",),
            tasks=("task3",),
        )
        self.assertEqual(calls, [])
        self.assertEqual(result["status_counts"], {"BLOCKED": 2})

    def test_task1_and_task2_remain_blocked_without_release_features(self) -> None:
        calls = []
        result = run_prediction_batch(
            FlowStorage(),
            now=datetime.fromisoformat("2026-09-28T17:00:00+07:00"),
            origin_trade_date=ORIGIN,
            calendar=self.calendar,
            providers={
                ("task1", "intraday"): lambda context: calls.append(context),
                ("task2", "next_day"): lambda context: calls.append(context),
            },
            dry_run=True,
            horizons=("intraday", "next_day"),
            tasks=("task1", "task2"),
        )
        self.assertEqual(calls, [])
        self.assertEqual(result["status_counts"], {"BLOCKED": 8})
        self.assertTrue(all(row["prediction_value"] is None for row in result["predictions"]))

    def test_malformed_context_and_snapshot_inputs_block_each_slot_without_stopping_batch(self) -> None:
        cases = (
            (MT5_SOURCE, FlowStorage(malformed_end=True)),
            ("oanor_set", FlowStorage(quote=True, malformed_source_time=True)),
            ("oanor_set", FlowStorage(quote=True, circular_snapshot=True)),
        )
        for source, storage in cases:
            with self.subTest(source=source, storage=storage):
                result = run_prediction_batch(
                    storage,
                    now=datetime.fromisoformat("2026-09-28T15:56:00+07:00"),
                    origin_trade_date=ORIGIN,
                    calendar=self.calendar,
                    dry_run=True,
                    input_source=source,
                )
                self.assertEqual(result["expected_slots"], 12)
                self.assertEqual(result["rows_created"], 12)
                self.assertEqual(result["status_counts"], {"BLOCKED": 12})
                for row in result["predictions"]:
                    self.assertEqual(row["status"], "BLOCKED")
                    self.assertIsNone(row["prediction_value"])
                    self.assertIsNone(row["input_snapshot_id"])
                    self.assertLessEqual(len(row["error_message"]), 500)
                    self.assertIn("error", row["input_quality_details"])


if __name__ == "__main__":
    unittest.main()
