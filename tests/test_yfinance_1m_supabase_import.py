from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import tempfile
import unittest
from zoneinfo import ZoneInfo

from src.data_ingestion.intraday_1m.supabase_import import (
    ImportValidationError,
    import_to_supabase,
    prepare_import,
    validate_csv,
)

THAI = ZoneInfo("Asia/Bangkok")
SOURCE = "Yahoo Finance via yfinance"
FIELDS = ["symbol", "source_symbol", "source", "interval", "timestamp", "timestamp_utc",
          "trade_date", "open", "high", "low", "close", "volume"]


class AlwaysTradingCalendar:
    def is_trading_day(self, day: date) -> bool:
        return True


def csv_row(stamp: datetime, *, symbol="ADVANC", open_=100, high=101, low=99, close=100, volume=10):
    return {
        "symbol": symbol, "source_symbol": f"{symbol}.BK", "source": SOURCE, "interval": "1m",
        "timestamp": stamp.isoformat(), "timestamp_utc": stamp.astimezone(ZoneInfo("UTC")).isoformat(),
        "trade_date": stamp.date().isoformat(), "open": str(open_), "high": str(high), "low": str(low),
        "close": str(close), "volume": str(volume),
    }


def write_csv(path: Path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def manifest_payload():
    return {
        "run_id": "cached-test-run", "source": SOURCE, "interval": "1m", "timezone": "Asia/Bangkok",
        "retrieved_at": "2026-10-16T10:05:00+07:00", "requested_start": "2026-10-16",
        "requested_end_inclusive": "2026-10-16", "rows_are_provider_candles_only": True,
        "gaps_synthesized": False,
        "symbols": {
            "ADVANC": {"ticker": "ADVANC.BK", "valid_session_bars": 2},
            "KBANK": {"ticker": "KBANK.BK", "valid_session_bars": 1},
        },
    }


class YahooHistoricalSupabaseImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.csv_dir = self.root / "csv"
        self.csv_dir.mkdir()
        self.manifest = self.root / "manifest.json"
        self.manifest.write_text(json.dumps(manifest_payload()), encoding="utf-8")
        self.first = datetime(2026, 10, 16, 10, 0, tzinfo=THAI)
        self.rows = [csv_row(self.first), csv_row(self.first + timedelta(minutes=1), volume=0)]
        write_csv(self.csv_dir / "ADVANC_M1.csv", self.rows)
        write_csv(self.csv_dir / "KBANK_M1.csv", [csv_row(self.first, symbol="KBANK")])

    def tearDown(self):
        self.temp.cleanup()

    def test_prepare_import_preserves_provider_provenance_and_source_time(self):
        rows, report = prepare_import(self.manifest, self.csv_dir, calendar=AlwaysTradingCalendar())
        self.assertEqual(report["source"], "yahoo_chart_1m")
        self.assertEqual(report["total_rows"], 3)
        advanc = next(row for row in rows if row["symbol"] == "ADVANC")
        self.assertEqual(advanc["source"], "yahoo_chart_1m")
        self.assertEqual(advanc["data_kind"], "provider_1m_bar")
        self.assertEqual(advanc["quality"], "degraded")
        self.assertEqual(advanc["received_at"], "2026-10-16T03:05:00+00:00")
        self.assertEqual(advanc["timestamp"], "2026-10-16T10:00:00+07:00")
        self.assertEqual(advanc["volume"], 10)
        self.assertEqual(len(advanc["content_hash"]), 64)

    def test_zero_volume_is_valid_but_invalid_ohlcv_fails_closed(self):
        rows, _ = validate_csv(self.csv_dir / "ADVANC_M1.csv", "ADVANC", manifest_payload(),
                               datetime(2026, 10, 16, 10, 5, tzinfo=THAI), calendar=AlwaysTradingCalendar())
        self.assertEqual(rows[1]["volume"], 0)
        write_csv(self.csv_dir / "ADVANC_M1.csv", [csv_row(self.first, low=102)])
        with self.assertRaisesRegex(ImportValidationError, "inconsistent OHLCV"):
            validate_csv(self.csv_dir / "ADVANC_M1.csv", "ADVANC", manifest_payload(),
                         datetime(2026, 10, 16, 10, 5, tzinfo=THAI), calendar=AlwaysTradingCalendar())

    def test_duplicate_off_session_nontrading_and_timezone_mismatch_are_rejected(self):
        duplicate = [csv_row(self.first), csv_row(self.first)]
        write_csv(self.csv_dir / "ADVANC_M1.csv", duplicate)
        with self.assertRaisesRegex(ImportValidationError, "duplicate timestamp"):
            validate_csv(self.csv_dir / "ADVANC_M1.csv", "ADVANC", manifest_payload(),
                         datetime(2026, 10, 16, 10, 5, tzinfo=THAI), calendar=AlwaysTradingCalendar())
        write_csv(self.csv_dir / "ADVANC_M1.csv", [csv_row(datetime(2026, 10, 16, 12, 30, tzinfo=THAI))])
        with self.assertRaisesRegex(ImportValidationError, "outside SET"):
            validate_csv(self.csv_dir / "ADVANC_M1.csv", "ADVANC", manifest_payload(),
                         datetime(2026, 10, 16, 12, 35, tzinfo=THAI), calendar=AlwaysTradingCalendar())
        row = csv_row(self.first)
        row["timestamp_utc"] = "2026-10-16T04:00:00+00:00"
        write_csv(self.csv_dir / "ADVANC_M1.csv", [row])
        with self.assertRaisesRegex(ImportValidationError, "UTC timestamp mismatch"):
            validate_csv(self.csv_dir / "ADVANC_M1.csv", "ADVANC", manifest_payload(),
                         datetime(2026, 10, 16, 10, 5, tzinfo=THAI), calendar=AlwaysTradingCalendar())

    def test_bars_after_retrieval_nontrading_day_and_bad_source_manifest_are_rejected(self):
        write_csv(self.csv_dir / "ADVANC_M1.csv", [csv_row(self.first + timedelta(minutes=10))])
        with self.assertRaisesRegex(ImportValidationError, "after source retrieval"):
            validate_csv(self.csv_dir / "ADVANC_M1.csv", "ADVANC", manifest_payload(),
                         datetime(2026, 10, 16, 10, 5, tzinfo=THAI), calendar=AlwaysTradingCalendar())
        row = csv_row(self.first)
        write_csv(self.csv_dir / "ADVANC_M1.csv", [row])
        with self.assertRaisesRegex(ImportValidationError, "non-trading date"):
            validate_csv(self.csv_dir / "ADVANC_M1.csv", "ADVANC", manifest_payload(),
                         datetime(2026, 10, 16, 10, 5, tzinfo=THAI), calendar=type("Closed", (), {"is_trading_day": lambda *_: False})())
        invalid_manifest = manifest_payload()
        invalid_manifest["gaps_synthesized"] = True
        with self.assertRaisesRegex(ImportValidationError, "does not certify"):
            validate_csv(self.csv_dir / "ADVANC_M1.csv", "ADVANC", invalid_manifest,
                         datetime(2026, 10, 16, 10, 5, tzinfo=THAI), calendar=AlwaysTradingCalendar())

    def test_supabase_import_is_chunked_by_symbol_and_day_for_resume(self):
        rows, _ = prepare_import(self.manifest, self.csv_dir, calendar=AlwaysTradingCalendar())

        class Storage:
            def __init__(self):
                self.calls = []

            def append_provider_bars(self, chunk):
                self.calls.append(chunk)
                return len(chunk)

        storage = Storage()
        self.assertEqual(import_to_supabase(rows, storage=storage), 3)
        self.assertEqual(len(storage.calls), 2)
        self.assertTrue(all(len({(row["symbol"], row["trade_date"]) for row in chunk}) == 1
                            for chunk in storage.calls))

    def test_manifest_count_must_match_selected_csv(self):
        payload = manifest_payload()
        payload["symbols"]["ADVANC"]["valid_session_bars"] = 3
        self.manifest.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaisesRegex(ImportValidationError, "row count does not match"):
            prepare_import(self.manifest, self.csv_dir, calendar=AlwaysTradingCalendar())

    def test_peer_only_manifest_is_accepted(self):
        payload = manifest_payload()
        payload["symbols"] = {"TISCO": {"ticker": "TISCO.BK", "valid_session_bars": 1}}
        self.manifest.write_text(json.dumps(payload), encoding="utf-8")
        write_csv(self.csv_dir / "TISCO_M1.csv", [csv_row(self.first, symbol="TISCO")])
        rows, report = prepare_import(self.manifest, self.csv_dir, calendar=AlwaysTradingCalendar())
        self.assertEqual({row["symbol"] for row in rows}, {"TISCO"})
        self.assertEqual(set(report["symbols"]), {"TISCO"})

    def test_unsupported_or_empty_symbol_sets_fail_closed(self):
        payload = manifest_payload()
        payload["symbols"]["PTT"] = {"ticker": "PTT.BK", "valid_session_bars": 1}
        self.manifest.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaisesRegex(ImportValidationError, "unsupported symbols: PTT"):
            prepare_import(self.manifest, self.csv_dir, calendar=AlwaysTradingCalendar())
        payload["symbols"] = {}
        self.manifest.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaisesRegex(ImportValidationError, "no supported symbols"):
            prepare_import(self.manifest, self.csv_dir, calendar=AlwaysTradingCalendar())


if __name__ == "__main__":
    unittest.main()
