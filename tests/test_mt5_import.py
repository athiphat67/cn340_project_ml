from __future__ import annotations

from datetime import datetime
import tempfile
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

from src.live_fetcher.prediction.model_adapters import Task3JsonAdapter
from src.live_fetcher.manual.mt5_import import MT5_SOURCE, Mt5ImportError, load_mt5_bars
from src.live_fetcher.prediction.prediction_runner import run_prediction_batch
from src.live_fetcher.market_data.supabase_storage import SupabaseStorage
from src.live_fetcher.prediction.trading_calendar import load_calendar


THAI = ZoneInfo("Asia/Bangkok")
ROOT = Path(__file__).resolve().parents[1]


def _csv(rows: list[str]) -> Path:
    directory = Path(tempfile.mkdtemp(prefix="cn340-mt5-"))
    path = directory / "today.csv"
    path.write_text(
        "symbol,timeframe,timestamp,timezone,open,high,low,close,volume\n" + "\n".join(rows) + "\n",
        encoding="utf-8",
    )
    return path


class ManualStorage:
    def __init__(self, bar_end: str = "2026-09-28T15:59:00+07:00") -> None:
        self.predictions: list[dict] = []
        self.audits: list[dict] = []
        self.bar_end = bar_end

    def latest_manual_mt5_bar(self, symbol, *, trade_date, cutoff_at):
        return {
            "symbol": symbol, "close": 210.5 if symbol == "ADVANC" else 170.25,
            "bar_end": self.bar_end, "is_complete": True,
            "timezone_verified": True, "is_set_trading_window": True, "raw_sha256": "a" * 64,
        }

    def latest_prediction(self, *_args, **_kwargs):
        return None

    def prediction_rows(self, **_kwargs):
        return []

    def insert_prediction(self, row):
        self.predictions.append(row)

    def insert_prediction_audit(self, row):
        self.audits.append(row)


class Mt5ImportTests(unittest.TestCase):
    def test_validates_open_time_and_marks_a_gap_without_filling_it(self) -> None:
        path = _csv([
            "ADVANC,1m,2026-09-28T15:56:00,Asia/Bangkok,210,211,209,210.5,100",
            "ADVANC,1m,2026-09-28T15:58:00,Asia/Bangkok,210.5,211,210,210.75,120",
        ])
        bars, report = load_mt5_bars(path, timestamp_role="open")
        self.assertEqual(report.rows, 2)
        self.assertEqual(report.gaps, 1)
        self.assertEqual(bars[0]["bar_end"], "2026-09-28T15:57:00+07:00")
        self.assertIn("gap_before_2m", bars[1]["quality_flags"])
        self.assertFalse(bars[0]["is_live"])
        self.assertEqual(bars[0]["provider"], "mt5")

    def test_normal_set_lunch_is_not_reported_as_a_gap(self) -> None:
        path = _csv([
            "ADVANC,1m,2026-09-28T12:29:00,Asia/Bangkok,210,211,209,210.5,100",
            "ADVANC,1m,2026-09-28T14:30:00,Asia/Bangkok,210.5,211,210,210.75,120",
        ])
        bars, report = load_mt5_bars(path, timestamp_role="open")
        self.assertEqual(report.gaps, 0)
        self.assertFalse(any(flag.startswith("gap_before_") for bar in bars for flag in bar["quality_flags"]))

    def test_sparse_or_late_session_boundary_is_still_reported_as_a_gap(self) -> None:
        for morning, afternoon in (("10:00", "14:30"), ("12:29", "14:31")):
            with self.subTest(morning=morning, afternoon=afternoon):
                path = _csv([
                    f"ADVANC,1m,2026-09-28T{morning}:00,Asia/Bangkok,210,211,209,210.5,100",
                    f"ADVANC,1m,2026-09-28T{afternoon}:00,Asia/Bangkok,210.5,211,210,210.75,120",
                ])
                bars, report = load_mt5_bars(path, timestamp_role="open")
                self.assertEqual(report.gaps, 1)
                self.assertTrue(any(flag.startswith("gap_before_") for flag in bars[1]["quality_flags"]))

    def test_refuses_unknown_symbols_and_an_undeclared_timestamp_role(self) -> None:
        path = _csv(["PTT,1m,2026-09-28T15:58:00,Asia/Bangkok,1,1,1,1,1"])
        with self.assertRaisesRegex(Mt5ImportError, "unsupported symbol"):
            load_mt5_bars(path, timestamp_role="open")
        path = _csv(["ADVANC,1m,2026-09-28T15:58:00,Asia/Bangkok,1,1,1,1,1"])
        with self.assertRaisesRegex(Mt5ImportError, "declare timestamp_role"):
            load_mt5_bars(path)

    def test_storage_upsert_is_source_isolated(self) -> None:
        requests = []

        class Response:
            def __enter__(self): return self
            def __exit__(self, *_args): return None
            def read(self): return b""

        storage = SupabaseStorage("https://project.supabase.co", "test", opener=lambda request, **_kw: (requests.append(request) or Response()))
        storage.upsert_manual_mt5_bars([{"provider": "mt5", "symbol": "ADVANC", "interval": "1m", "timestamp": "2026-09-28T15:58:00+07:00"}])
        self.assertIn("manual_market_bars", requests[0].full_url)
        self.assertIn("on_conflict=provider%2Csymbol%2Cinterval%2Ctimestamp", requests[0].full_url)

    def test_task3_next_day_uses_only_a_validated_1559_mt5_anchor(self) -> None:
        result = run_prediction_batch(
            ManualStorage(), now=datetime(2026, 9, 28, 17, 5, tzinfo=THAI),
            calendar=load_calendar(), horizons=("next_day",), tasks=("task3",), dry_run=True,
            input_source=MT5_SOURCE, providers={("task3", "next_day"): Task3JsonAdapter(ROOT)},
        )
        self.assertEqual(result["status_counts"], {"PREDICTED": 2})
        self.assertTrue(all(row["source"] == MT5_SOURCE for row in result["predictions"]))
        self.assertTrue(all(row["prediction_source"] == "baseline" for row in result["predictions"]))

    def test_task3_next_day_blocks_an_anchor_that_does_not_end_at_1559(self) -> None:
        result = run_prediction_batch(
            ManualStorage("2026-09-28T15:58:00+07:00"), now=datetime(2026, 9, 28, 17, 5, tzinfo=THAI),
            calendar=load_calendar(), horizons=("next_day",), tasks=("task3",), dry_run=True,
            input_source=MT5_SOURCE, providers={("task3", "next_day"): Task3JsonAdapter(ROOT)},
        )
        self.assertEqual(result["status_counts"], {"BLOCKED": 2})
        self.assertTrue(all(row["prediction_value"] is None for row in result["predictions"]))
