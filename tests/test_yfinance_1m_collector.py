from datetime import date, datetime
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.data_ingestion.intraday_1m.collector import (
    _download_chunk,
    _contains_trading_date,
    collection_window,
    coverage_reports,
    normalize_bars,
    request_chunks,
)
from src.live_fetcher.prediction.trading_calendar import load_calendar
from src.live_fetcher.market_data.yfinance_source import (
    YahooSource,
    normalize_bars as normalize_live_yahoo_bars,
)


class YahooOneMinuteCollectorTests(unittest.TestCase):
    def test_live_yahoo_source_retries_transient_failure_once_with_bounded_backoff(self):
        stamp = pd.Timestamp("2026-11-09 10:00", tz="Asia/Bangkok")
        frame = pd.DataFrame({"Open": [100.], "High": [101.], "Low": [99.],
                              "Close": [100.5], "Volume": [12.]}, index=pd.DatetimeIndex([stamp]))
        calls, sleeps = [], []
        received = datetime.fromisoformat("2026-11-09T10:02:00+07:00")

        def history(ticker, **kwargs):
            calls.append((ticker, kwargs))
            if len(calls) == 1:
                raise TimeoutError("transient")
            return frame

        source = YahooSource(history=history, clock=lambda: received, sleeper=sleeps.append)
        result = source.fetch(("ADVANC",))
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0], "ADVANC.BK")
        self.assertEqual(sleeps, [0.5])
        self.assertEqual(len(result["bars"]["ADVANC"]), 1)
        self.assertEqual(result["bars"]["ADVANC"][0]["received_at"], "2026-11-09T03:02:00+00:00")

    def test_live_yahoo_rate_limit_stops_without_retry(self):
        class RateLimitError(Exception):
            response = type("Response", (), {"status_code": 429})()

        calls, sleeps = [], []

        def history(_ticker, **_kwargs):
            calls.append(True)
            raise RateLimitError()

        source = YahooSource(history=history, sleeper=sleeps.append)
        result = source.fetch(("ADVANC", "KBANK"))
        self.assertEqual(len(calls), 1)
        self.assertEqual(sleeps, [])
        self.assertEqual(result["batch_error"], "rate_limit")
        self.assertEqual(result["errors"], {"ADVANC": "rate_limit"})

    def test_live_yahoo_normalizer_accepts_batch_e_peer_symbols(self):
        stamp = pd.Timestamp("2026-11-09 10:00", tz="Asia/Bangkok")
        frame = pd.DataFrame({"Open": [100.], "High": [101.], "Low": [99.],
                              "Close": [100.5], "Volume": [12.]}, index=pd.DatetimeIndex([stamp]))
        received = datetime.fromisoformat("2026-11-09T10:02:00+07:00")
        for symbol in ("KKP", "TISCO"):
            rows, invalid = normalize_live_yahoo_bars(frame, symbol, received_at=received)
            self.assertEqual((len(rows), invalid), (1, 0))
            self.assertEqual(rows[0]["source_symbol"], symbol + ".BK")

    def test_window_is_30_calendar_days_and_requests_are_at_most_seven_days(self):
        start, end = collection_window(date(2026, 10, 18), today=date(2026, 10, 18))
        chunks = request_chunks(start, end)
        self.assertEqual((start, end), (date(2026, 9, 19), date(2026, 10, 19)))
        self.assertEqual(sum((stop - first).days for first, stop in chunks), 30)
        self.assertTrue(all(0 < (stop - first).days <= 7 for first, stop in chunks))
        self.assertEqual(chunks[0][0], start)
        self.assertEqual(chunks[-1][1], end)
        clipped_start, clipped_end = collection_window(date(2026, 10, 17), today=date(2026, 10, 18))
        self.assertEqual((clipped_start, clipped_end), (date(2026, 9, 19), date(2026, 10, 18)))

    def test_normalization_keeps_real_session_bars_and_counts_bad_rows(self):
        index = pd.DatetimeIndex([
            pd.Timestamp("2026-10-19 10:00", tz="Asia/Bangkok"),
            pd.Timestamp("2026-10-19 10:01", tz="Asia/Bangkok"),
            pd.Timestamp("2026-10-19 10:00", tz="Asia/Bangkok"),
            pd.Timestamp("2026-10-19 12:30", tz="Asia/Bangkok"),
            pd.Timestamp("2026-10-19 10:02", tz="Asia/Bangkok"),
        ])
        frame = pd.DataFrame({
            "Open": [100, 100, 100, 100, 100], "High": [101, 101, 101, 101, 101],
            "Low": [99, 99, 99, 99, 99], "Close": [100, 100, 100, 100, 100],
            "Volume": [10, -1, 10, 10, 10],
        }, index=index)
        rows, report = normalize_bars("ADVANC", frame)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["timestamp"], "2026-10-19T10:02:00+07:00")
        self.assertEqual(rows[0]["timestamp_utc"], "2026-10-19T03:02:00+00:00")
        self.assertEqual(report["invalid_rows"], 1)
        self.assertEqual(report["duplicate_timestamps"], 1)
        self.assertEqual(len(rows), 1)  # lunch/after-session timestamps are excluded

    def test_missing_minutes_are_reported_without_filling(self):
        calendar = load_calendar()
        trade_day = date(2026, 10, 19)
        self.assertTrue(calendar.is_trading_day(trade_day))
        rows = [{"symbol": "ADVANC", "trade_date": trade_day.isoformat(),
                 "timestamp": f"{trade_day.isoformat()}T10:00:00+07:00"}]
        reports, missing = coverage_reports(rows, trade_day, date(2026, 10, 20), calendar)
        advanc = next(item for item in reports if item["symbol"] == "ADVANC")
        self.assertEqual(advanc["observed_minutes"], 1)
        self.assertEqual(advanc["expected_minutes"], 300)
        self.assertEqual(len(missing), 599)  # ADVANC's remaining 299 plus KBANK's 300

    def test_afternoon_collection_includes_bars_from_fourteen_hundred(self):
        frame = pd.DataFrame({
            "Open": [100, 100], "High": [101, 101], "Low": [99, 99],
            "Close": [100, 100], "Volume": [10, 10],
        }, index=pd.DatetimeIndex([
            pd.Timestamp("2026-10-19 13:30", tz="Asia/Bangkok"),
            pd.Timestamp("2026-10-19 14:00", tz="Asia/Bangkok"),
        ]))
        rows, _ = normalize_bars("ADVANC", frame)
        self.assertEqual([row["timestamp"] for row in rows], ["2026-10-19T14:00:00+07:00"])

    def test_normalization_excludes_bars_on_set_special_holidays(self):
        frame = pd.DataFrame({
            "Open": [100], "High": [101], "Low": [99], "Close": [100], "Volume": [10],
        }, index=pd.DatetimeIndex([pd.Timestamp("2026-10-16 10:00", tz="Asia/Bangkok")]))
        rows, _ = normalize_bars("ADVANC", frame)
        self.assertEqual(rows, [])

    def test_weekend_only_chunk_is_not_requested(self):
        calendar = load_calendar()
        self.assertFalse(_contains_trading_date(date(2026, 10, 17), date(2026, 10, 19), calendar))
        self.assertFalse(_contains_trading_date(date(2026, 10, 16), date(2026, 10, 19), calendar))
        self.assertTrue(_contains_trading_date(date(2026, 10, 19), date(2026, 10, 20), calendar))

    def test_chunk_request_retries_and_keeps_provider_parameters_constrained(self):
        calls = []
        sleeps = []
        def downloader(ticker, **kwargs):
            calls.append((ticker, kwargs))
            if len(calls) == 1:
                raise TimeoutError("temporary")
            return pd.DataFrame()

        _download_chunk(downloader, "ADVANC.BK", date(2026, 10, 1), date(2026, 10, 8), sleeper=sleeps.append)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][1]["interval"], "1m")
        self.assertEqual(calls[1][1]["start"], "2026-10-01")
        self.assertEqual(calls[1][1]["end"], "2026-10-08")
        self.assertEqual(sleeps.__len__(), 1)


if __name__ == "__main__":
    unittest.main()
