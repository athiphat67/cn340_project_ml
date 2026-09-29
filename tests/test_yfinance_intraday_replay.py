from datetime import date, datetime
import unittest

import pandas as pd

from scripts.fetch_yfinance_intraday import build_ledger, normalize_history


class YahooIntradayReplayTests(unittest.TestCase):
    def test_gaps_are_not_filled_and_exact_b0_bar_is_used(self):
        index = pd.DatetimeIndex([
            pd.Timestamp("2026-09-28 15:56", tz="Asia/Bangkok"),
            pd.Timestamp("2026-09-28 15:57", tz="Asia/Bangkok"),
            pd.Timestamp("2026-09-28 15:58", tz="Asia/Bangkok"),
        ])
        frame = pd.DataFrame({
            "Open": [float("nan"), 100.0, 101.0], "High": [float("nan"), 100.5, 101.5],
            "Low": [float("nan"), 99.5, 100.5], "Close": [float("nan"), 100.0, 101.0],
            "Volume": [0.0, 10.0, 12.0],
        }, index=index)
        bars, report = normalize_history("ADVANC", frame, date(2026, 9, 28))
        self.assertEqual([bar["timestamp"] for bar in bars], [
            "2026-09-28T15:57:00+07:00", "2026-09-28T15:58:00+07:00"
        ])
        self.assertGreater(report["missing_m1_minutes_observed_grid_only_count"], 0)
        self.assertEqual(report["empty_rows_excluded_unknown_cause"], 1)

        all_rows = {symbol: [] for symbol in ("ADVANC", "KBANK", "BBL", "KTB", "SCB", "TRUE", "TTB")}
        all_rows["ADVANC"] = bars[:-1]
        all_rows["KBANK"] = [
            {**bars[-1], "symbol": "KBANK", "source_symbol": "KBANK.BK", "close": 200.0,
             "bar_end": "2026-09-28T15:59:00+07:00"},
            {**bars[-1], "timestamp": "2026-09-28T15:59:00+07:00", "bar_end": "2026-09-28T16:00:00+07:00",
             "symbol": "KBANK", "source_symbol": "KBANK.BK", "close": 201.0},
        ]
        ledger = build_ledger(date(2026, 9, 28), datetime.fromisoformat("2026-09-28T16:01:00+07:00"), all_rows, {})
        self.assertEqual(len(ledger), 12)
        b0 = next(row for row in ledger if row["task"] == "task3" and row["timing"] == "next_day" and row["symbol"] == "KBANK")
        self.assertEqual((b0["prediction"], b0["status"]), (200.0, "BASELINE"))
        self.assertEqual(b0["prediction_source"], "temporary_recovery_baseline")
        self.assertEqual(b0["baseline_method"], "task3_released_B0_no_change_last_eligible_1m_close")
        self.assertFalse(b0["include_in_model_accuracy"])
        self.assertEqual(b0["data_max_timestamp"], "2026-09-28T15:59:00+07:00")
        self.assertEqual(b0["feature_cutoff"], "2026-09-28T15:59:00+07:00")
        without_future_row = {**all_rows, "KBANK": all_rows["KBANK"][:1]}
        ledger_without_future = build_ledger(
            date(2026, 9, 28), datetime.fromisoformat("2026-09-28T16:01:00+07:00"), without_future_row, {}
        )
        same_b0 = next(row for row in ledger_without_future if row["task"] == "task3" and row["timing"] == "next_day" and row["symbol"] == "KBANK")
        self.assertEqual(b0["input_snapshot_hash"], same_b0["input_snapshot_hash"])
        advanc_b0 = next(row for row in ledger if row["task"] == "task3" and row["timing"] == "next_day" and row["symbol"] == "ADVANC")
        self.assertEqual((advanc_b0["prediction"], advanc_b0["status"]), (None, "BLOCKED"))

    def test_target_compatible_recovery_baselines_fill_numeric_slots(self):
        symbols = ("ADVANC", "KBANK", "BBL", "KTB", "SCB", "TRUE", "TTB")
        rows = {symbol: [] for symbol in symbols}
        for symbol in symbols:
            for minute, price in ((44, 100.5), (49, 101.0), (58, 102.0)):
                start = f"2026-09-28T15:{minute:02d}:00+07:00"
                rows[symbol].append({
                    "symbol": symbol,
                    "timestamp": start,
                    "bar_end": f"2026-09-28T15:{minute + 1:02d}:00+07:00",
                    "close": price,
                })

        ledger = build_ledger(
            date(2026, 9, 28), datetime.fromisoformat("2026-09-28T16:40:00+07:00"), rows, {}
        )
        self.assertEqual(len(ledger), 12)
        self.assertTrue(all(row["prediction"] is not None for row in ledger))
        self.assertTrue(all(row["prediction_source"] == "temporary_recovery_baseline" for row in ledger))
        self.assertTrue(all(row["execution_mode"] == "replay" for row in ledger))
        self.assertTrue(all(row["input_source"] == "yfinance" for row in ledger))
        self.assertTrue(all(row["include_in_model_accuracy"] is False for row in ledger))

        task1 = next(row for row in ledger if row["task"] == "task1" and row["symbol"] == "ADVANC")
        self.assertEqual((task1["prediction"], task1["prediction_label"]), (1, "Odd"))
        self.assertEqual(task1["baseline_method"], "persistence_last_valid_price_then_official_set_tick_parity")
        task2 = next(row for row in ledger if row["task"] == "task2" and row["symbol"] == "KBANK")
        self.assertEqual((task2["prediction"], task2["prediction_label"]), (0, "Not Up (Down)"))
        task3_intraday = next(row for row in ledger if row["task"] == "task3" and row["timing"] == "intraday")
        self.assertEqual(task3_intraday["prediction"], 102.0)
        task3_nextday = next(row for row in ledger if row["task"] == "task3" and row["timing"] == "next_day")
        self.assertEqual(task3_nextday["prediction"], 102.0)


if __name__ == "__main__":
    unittest.main()
