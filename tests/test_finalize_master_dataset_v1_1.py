import tempfile
import unittest
from datetime import UTC, date, datetime, time
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as parquet

from src.data_ingestion.master.finalize_master_dataset_v1_1 import (
    acceptance_gates,
    compare_with_baseline,
    default_supersedes,
    release_names,
    set_tick_size,
    tick_index,
)
from src.data_ingestion.daily.normalize_yahoo_daily import parquet_schema


BANGKOK = ZoneInfo("Asia/Bangkok")
SEAM = date(2021, 1, 1)
WINDOW_END = date(2021, 1, 6)
REPRODUCIBILITY = {
    "status": "PASS",
    "canonical_sha256": "abc",
    "rebuilt_sha256": "abc",
}


def final_schema() -> pa.Schema:
    return pa.schema(
        [field for field in parquet_schema() if field.name != "adjusted_close"]
    )


def row(symbol: str, trade_date: str, source: str, close: str) -> dict:
    day = date.fromisoformat(trade_date)
    price = Decimal(close)
    return {
        "timestamp": datetime.combine(day, time(10, 0), tzinfo=BANGKOK),
        "trade_date": day,
        "symbol": symbol,
        "source": source,
        "source_symbol": symbol,
        "market": "SET",
        "currency": "THB",
        "interval": "1d",
        "open": price,
        "high": price,
        "low": price,
        "close": price,
        "volume": Decimal("1000"),
        "is_complete": True,
        "retrieved_at": datetime(2026, 8, 29, tzinfo=UTC),
        "raw_record_id": f"{source}:{symbol}:1d:{trade_date}:sha",
        "raw_file": f"data/raw/{source}/{symbol}.json",
        "raw_sha256": "sha",
    }


def table(rows: list[dict]) -> pa.Table:
    return pa.Table.from_pylist(rows, schema=final_schema())


def default_rows() -> list[dict]:
    rows = []
    for symbol in ("ADVANC", "KBANK"):
        rows.append(row(symbol, "2020-12-30", "yahoo_chart", "100.00"))
        rows.append(row(symbol, "2021-01-04", "setsmart_eod", "100.50"))
        rows.append(row(symbol, "2021-01-05", "setsmart_eod", "101.00"))
    return rows


def run_gates(rows: list[dict], **overrides):
    arguments = {
        "expected_rows": len(rows),
        "seam": SEAM,
        "window_end": WINDOW_END,
        "calendar": {date(2021, 1, 4), date(2021, 1, 5)},
        "reproducibility": REPRODUCIBILITY,
        "parquet_sha256": "abc",
        "licence_untracked": True,
    }
    arguments.update(overrides)
    return acceptance_gates(table(rows), **arguments)


class TickSizeTests(unittest.TestCase):
    def test_official_set_bands_map_to_their_tick(self):
        self.assertEqual(set_tick_size(Decimal("1.99")), Decimal("0.01"))
        self.assertEqual(set_tick_size(Decimal("2")), Decimal("0.02"))
        self.assertEqual(set_tick_size(Decimal("9.95")), Decimal("0.05"))
        self.assertEqual(set_tick_size(Decimal("24.9")), Decimal("0.10"))
        self.assertEqual(set_tick_size(Decimal("99.75")), Decimal("0.25"))
        self.assertEqual(set_tick_size(Decimal("100")), Decimal("0.50"))
        self.assertEqual(set_tick_size(Decimal("200")), Decimal("1.00"))
        self.assertEqual(set_tick_size(Decimal("404")), Decimal("2.00"))

    def test_tick_index_is_exact_and_never_rounds_the_price(self):
        self.assertEqual(tick_index(Decimal("129.5")), Decimal("259"))
        self.assertEqual(tick_index(Decimal("130.0")), Decimal("260"))
        # A price off the tick grid must stay fractional so gate 12 can catch it.
        self.assertNotEqual(
            tick_index(Decimal("129.3")), tick_index(Decimal("129.3")).to_integral_value()
        )


class ReleaseNamingTests(unittest.TestCase):
    def test_release_names_follow_the_requested_dataset_version(self):
        names = release_names("master-prices-v1-2")

        self.assertEqual(names.prefix, "master_prices_v1_2")
        self.assertEqual(names.dataset, "master_prices_v1_2.parquet")
        self.assertEqual(names.statistics, "master_prices_v1_2_statistics.parquet")
        self.assertEqual(names.report, "FINAL_REPORT_V1_2.md")

    def test_release_names_preserve_the_v1_1_defaults(self):
        names = release_names("master-prices-v1-1")

        self.assertEqual(names.prefix, "master_prices_v1_1")
        self.assertEqual(names.dataset, "master_prices_v1_1.parquet")
        self.assertEqual(names.report, "FINAL_REPORT_V1_1.md")

    def test_default_supersedes_preserves_v1_1_history(self):
        self.assertEqual(default_supersedes("master-prices-v1-1"), "master-prices-v1")
        self.assertEqual(default_supersedes("master-prices-v1-2"), "master-prices-v1-1")


class AcceptanceGateTests(unittest.TestCase):
    def test_a_clean_release_passes_all_fourteen_gates(self):
        quality = run_gates(default_rows())

        self.assertEqual(quality["status"], "PASS")
        self.assertEqual(len(quality["gates"]), 14)
        self.assertTrue(all(quality["gates"].values()))
        # 100.00 and 101.00 sit on even tick indices 200 and 202; 100.50 is 201.
        self.assertEqual(quality["task1_label_counts"], {"even": 4, "odd": 2})

    def test_a_backfill_row_after_the_seam_fails_precedence_and_seam_gates(self):
        rows = default_rows()
        rows[1] = row("ADVANC", "2021-01-04", "yahoo_chart", "100.50")

        quality = run_gates(rows)

        self.assertEqual(quality["status"], "FAIL")
        self.assertFalse(quality["gates"]["7_source_precedence"])
        self.assertFalse(quality["gates"]["8_seam_contiguous"])

    def test_a_missing_official_session_fails_the_continuity_gate(self):
        quality = run_gates(
            default_rows(), calendar={date(2021, 1, 4), date(2021, 1, 5), date(2021, 1, 6)}
        )

        self.assertEqual(quality["status"], "FAIL")
        self.assertFalse(quality["gates"]["9_calendar_continuity"])
        self.assertEqual(quality["missing_sessions"]["KBANK"], ["2021-01-06"])

    def test_unequal_symbol_counts_fail_the_balance_gate(self):
        rows = [item for item in default_rows() if item["symbol"] != "KBANK"]
        rows.append(row("KBANK", "2021-01-04", "setsmart_eod", "100.50"))

        quality = run_gates(rows)

        self.assertEqual(quality["status"], "FAIL")
        self.assertFalse(quality["gates"]["2_symbol_counts_equal"])

    def test_a_price_off_the_tick_grid_fails_the_task1_label_gate(self):
        rows = default_rows()
        rows[0] = row("ADVANC", "2020-12-30", "yahoo_chart", "100.30")

        quality = run_gates(rows)

        self.assertEqual(quality["status"], "FAIL")
        self.assertFalse(quality["gates"]["12_task1_label"])
        self.assertEqual(len(quality["non_integer_tick_rows"]), 1)

    def test_a_blind_test_row_fails_the_leakage_gate(self):
        rows = default_rows()
        rows.append(row("ADVANC", "2026-09-28", "setsmart_eod", "100.50"))
        rows.append(row("KBANK", "2026-09-28", "setsmart_eod", "100.50"))

        quality = run_gates(rows, calendar={date(2021, 1, 4), date(2021, 1, 5), date(2026, 9, 28)})

        self.assertEqual(quality["status"], "FAIL")
        self.assertFalse(quality["gates"]["11_no_blind_test_leakage"])
        self.assertFalse(quality["gates"]["10_point_in_time"])

    def test_a_tracked_dataset_fails_the_licence_gate(self):
        quality = run_gates(default_rows(), licence_untracked=False)

        self.assertEqual(quality["status"], "FAIL")
        self.assertFalse(quality["gates"]["14_licence_recorded_and_untracked"])

    def test_a_row_count_that_drifts_from_the_contract_fails_gate_one(self):
        quality = run_gates(default_rows(), expected_rows=8)

        self.assertEqual(quality["status"], "FAIL")
        self.assertFalse(quality["gates"]["1_row_count"])


class BaselineComparisonTests(unittest.TestCase):
    def test_diff_reports_added_rows_and_flipped_task1_labels(self):
        with tempfile.TemporaryDirectory() as directory:
            baseline_path = Path(directory) / "baseline.parquet"
            baseline_rows = [
                row("ADVANC", "2020-12-30", "yahoo_chart", "100.00"),
                row("ADVANC", "2021-01-04", "yahoo_chart", "100.00"),
                row("KBANK", "2020-12-30", "yahoo_chart", "100.00"),
                row("KBANK", "2021-01-04", "yahoo_chart", "100.00"),
            ]
            parquet.write_table(table(baseline_rows), baseline_path)

            diff = compare_with_baseline(baseline_path, table(default_rows()))

            self.assertEqual(diff["added_rows"], 2)
            self.assertEqual(diff["removed_rows"], 0)
            self.assertEqual(diff["rows_with_changed_values"], 2)
            # 100.00 -> 100.50 moves the tick index from 200 to 201.
            self.assertEqual(diff["rows_with_changed_task1_label"], 2)


if __name__ == "__main__":
    unittest.main()
