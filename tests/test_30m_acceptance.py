import json
import tempfile
import unittest
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as parquet

from src.data_ingestion.intraday_30m.normalize_itick_30m import session_for
from src.data_ingestion.intraday_30m.point_in_time_acceptance_30m import (
    DEFAULT_CONFIG,
    available_at_cutoff,
    load_contract,
    run,
)
from src.data_ingestion.intraday_30m.validate_30m_against_v1_1 import graded_dataset_name
from src.data_ingestion.intraday_30m.verify_30m_calendar_and_grid import required_labels, verify


BANGKOK = ZoneInfo("Asia/Bangkok")
SYMBOLS = ("KBANK", "ADVANC")
TRADE_DATES = (date(2026, 1, 5), date(2026, 1, 6))

INTRADAY_SCHEMA = pa.schema([
    pa.field("timestamp", pa.timestamp("us", tz="Asia/Bangkok"), nullable=False),
    pa.field("bar_end", pa.timestamp("us", tz="Asia/Bangkok"), nullable=False),
    pa.field("trade_date", pa.date32(), nullable=False),
    pa.field("symbol", pa.string(), nullable=False),
    pa.field("interval", pa.string(), nullable=False),
    pa.field("open", pa.decimal128(38, 15), nullable=False),
    pa.field("high", pa.decimal128(38, 15), nullable=False),
    pa.field("low", pa.decimal128(38, 15), nullable=False),
    pa.field("close", pa.decimal128(38, 15), nullable=False),
    pa.field("volume", pa.decimal128(38, 6), nullable=False),
    pa.field("session", pa.string(), nullable=False),
    pa.field("is_set_trading_window", pa.bool_(), nullable=False),
    pa.field("is_complete", pa.bool_(), nullable=False),
    pa.field("raw_record_id", pa.string(), nullable=False),
])
DAILY_SCHEMA = pa.schema([
    pa.field("trade_date", pa.date32(), nullable=False),
    pa.field("symbol", pa.string(), nullable=False),
    pa.field("close", pa.decimal128(38, 15), nullable=False),
])


def day_rows(symbol: str, trade_date: date) -> list[dict]:
    rows = []
    for label in required_labels():
        stamp = datetime.combine(trade_date, label, tzinfo=BANGKOK)
        session, _ = session_for(stamp)
        rows.append({
            "timestamp": stamp,
            "bar_end": stamp + timedelta(minutes=30),
            "trade_date": trade_date,
            "symbol": symbol,
            "interval": "30m",
            "open": Decimal("10.000000000000000"),
            "high": Decimal("10.000000000000000"),
            "low": Decimal("10.000000000000000"),
            "close": Decimal("10.000000000000000"),
            "volume": Decimal("100.000000"),
            "session": session,
            "is_set_trading_window": True,
            "is_complete": True,
            "raw_record_id": f"{symbol}:{stamp.isoformat()}",
        })
    return rows


def write_fixture(root: Path, *, mutate=None) -> tuple[Path, Path]:
    intraday_dir = root / "master-prices-30m-test"
    intraday_dir.mkdir(parents=True)
    daily_rows = []
    for symbol in SYMBOLS:
        rows = [row for trade_date in TRADE_DATES for row in day_rows(symbol, trade_date)]
        if mutate is not None:
            rows = mutate(symbol, rows)
        parquet.write_table(pa.Table.from_pylist(rows, schema=INTRADAY_SCHEMA),
                            intraday_dir / f"{symbol}.parquet")
        daily_rows.extend(
            {"trade_date": trade_date, "symbol": symbol, "close": Decimal("10.000000000000000")}
            for trade_date in TRADE_DATES
        )
    daily_path = root / "daily.parquet"
    parquet.write_table(pa.Table.from_pylist(daily_rows, schema=DAILY_SCHEMA), daily_path)
    return daily_path, intraday_dir


class CalendarAndGridGateTests(unittest.TestCase):
    def test_clean_release_closes_both_gates(self):
        with tempfile.TemporaryDirectory() as tmp:
            daily_path, intraday_dir = write_fixture(Path(tmp))
            report = verify(daily_path, intraday_dir)
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(all(report["checks"].values()))
        self.assertTrue(all(report["warning_checks"].values()))

    def test_holiday_gate_rejects_a_date_the_reference_calendar_does_not_know(self):
        holiday = date(2026, 1, 7)

        def add_holiday(symbol, rows):
            return rows + day_rows(symbol, holiday)

        with tempfile.TemporaryDirectory() as tmp:
            daily_path, intraday_dir = write_fixture(Path(tmp), mutate=add_holiday)
            report = verify(daily_path, intraday_dir)
        self.assertEqual(report["status"], "FAIL")
        self.assertFalse(report["checks"]["every_trade_date_recognised_by_reference_calendar"])
        self.assertIn(
            {"symbol": "KBANK", "trade_date": holiday.isoformat()},
            report["calendar_gate"]["trade_dates_not_in_reference_calendar"],
        )

    def test_label_gate_rejects_session_drift_from_the_normaliser_rule(self):
        def corrupt_session(symbol, rows):
            rows[0] = {**rows[0], "session": "afternoon"}
            return rows

        with tempfile.TemporaryDirectory() as tmp:
            daily_path, intraday_dir = write_fixture(Path(tmp), mutate=corrupt_session)
            report = verify(daily_path, intraday_dir)
        self.assertEqual(report["status"], "FAIL")
        self.assertFalse(report["checks"]["session_matches_normaliser_rule"])

    def test_label_gate_rejects_an_off_grid_label(self):
        def shift_label(symbol, rows):
            stamp = rows[3]["timestamp"] + timedelta(minutes=7)
            rows[3] = {**rows[3], "timestamp": stamp, "bar_end": stamp + timedelta(minutes=30)}
            return rows

        with tempfile.TemporaryDirectory() as tmp:
            daily_path, intraday_dir = write_fixture(Path(tmp), mutate=shift_label)
            report = verify(daily_path, intraday_dir)
        self.assertEqual(report["status"], "FAIL")
        self.assertFalse(report["checks"]["labels_on_30_minute_grid"])

    def test_a_day_short_of_a_required_label_warns_instead_of_failing(self):
        def drop_bar(symbol, rows):
            return [row for row in rows if row["timestamp"].time() != time(14, 0)]

        with tempfile.TemporaryDirectory() as tmp:
            daily_path, intraday_dir = write_fixture(Path(tmp), mutate=drop_bar)
            report = verify(daily_path, intraday_dir)
        self.assertEqual(report["status"], "PASS_WITH_WARNINGS")
        self.assertTrue(all(report["checks"].values()))
        self.assertEqual(report["label_gate"]["days_missing_required_labels"]["count"], 4)


class PointInTimeAcceptance30mTests(unittest.TestCase):
    def setUp(self):
        self.contract = load_contract(DEFAULT_CONFIG)
        self.cutoff = self.contract["scheduled_time"]
        self.tz = self.contract["timezone"]

    def test_the_cutoff_is_the_scheduled_prediction_time_not_the_delivery_deadline(self):
        self.assertEqual(self.contract["scheduled_time"], time(15, 45))
        self.assertEqual(self.contract["deadline_exclusive"], time(16, 0))

    def test_cutoff_replay_passes_on_a_clean_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            daily_path, intraday_dir = write_fixture(Path(tmp))
            bundle = run(daily_path, intraday_dir, self.contract)
        report = bundle["report"]
        self.assertEqual(report["status"], "PASS_WITH_WARNINGS")
        self.assertTrue(all(report["checks"].values()))
        self.assertTrue(report["next_phase_authorized"])
        self.assertFalse(report["final_release_authorized"])

    def test_bars_spanning_or_following_the_cutoff_are_excluded(self):
        rows = day_rows("KBANK", TRADE_DATES[0])
        available = available_at_cutoff(rows, TRADE_DATES[0], self.cutoff, self.tz)
        labels = {row["timestamp"].time() for row in available}
        self.assertNotIn(time(15, 30), labels, "15:30 ends at 16:00, after the 15:45 cutoff")
        self.assertNotIn(time(16, 0), labels)
        self.assertNotIn(time(16, 30), labels)
        self.assertEqual(max(labels), time(15, 0))

    def test_a_later_cutoff_admits_one_more_bar(self):
        rows = day_rows("KBANK", TRADE_DATES[0])
        contracted = available_at_cutoff(rows, TRADE_DATES[0], self.cutoff, self.tz)
        relaxed = available_at_cutoff(rows, TRADE_DATES[0], time(16, 0), self.tz)
        self.assertEqual(len(relaxed) - len(contracted), 1)
        self.assertIn(time(15, 30), {row["timestamp"].time() for row in relaxed})

    def test_a_delivery_lag_drops_the_bar_that_closes_on_the_cutoff(self):
        rows = day_rows("KBANK", TRADE_DATES[0])
        at_cutoff = available_at_cutoff(rows, TRADE_DATES[0], time(16, 0), self.tz)
        with_lag = available_at_cutoff(rows, TRADE_DATES[0], time(16, 0), self.tz, lag_minutes=5)
        self.assertEqual(len(at_cutoff) - len(with_lag), 1)
        self.assertNotIn(time(15, 30), {row["timestamp"].time() for row in with_lag})

    def test_prior_days_stay_available_and_future_days_never_are(self):
        rows = [row for trade_date in TRADE_DATES for row in day_rows("KBANK", trade_date)]
        available = available_at_cutoff(rows, TRADE_DATES[1], self.cutoff, self.tz)
        self.assertEqual({row["trade_date"] for row in available}, set(TRADE_DATES))
        earlier = available_at_cutoff(rows, TRADE_DATES[0], self.cutoff, self.tz)
        self.assertEqual({row["trade_date"] for row in earlier}, {TRADE_DATES[0]})

    def test_incomplete_bars_never_become_available(self):
        rows = day_rows("KBANK", TRADE_DATES[0])
        rows[0] = {**rows[0], "is_complete": False}
        available = available_at_cutoff(rows, TRADE_DATES[0], self.cutoff, self.tz)
        self.assertNotIn(time(9, 30), {row["timestamp"].time() for row in available})


class GradedDatasetLabelTests(unittest.TestCase):
    def test_graded_dataset_is_read_from_the_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            release = Path(tmp) / "master-prices-30m-v9"
            release.mkdir()
            (release / "manifest.json").write_text(
                json.dumps({"dataset_version": "master-prices-30m-v9"}), encoding="utf-8"
            )
            self.assertEqual(graded_dataset_name(release), "master-prices-30m-v9")

    def test_graded_dataset_falls_back_to_the_directory_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            release = Path(tmp) / "master-prices-30m-v9"
            release.mkdir()
            self.assertEqual(graded_dataset_name(release), "master-prices-30m-v9")


if __name__ == "__main__":
    unittest.main()
