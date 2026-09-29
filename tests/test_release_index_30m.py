import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as parquet

from src.data_ingestion.intraday_30m.release_index_30m import _bar_grid, compare, reference_grid


BANGKOK = ZoneInfo("Asia/Bangkok")


def bar(day: date, hour: int, minute: int, volume: int = 0) -> dict:
    """One row shaped like the canonical 30m schema; bar_end is the label plus 30m."""
    start = datetime(day.year, day.month, day.day, hour, minute, tzinfo=BANGKOK)
    return {"timestamp": start, "bar_end": start + timedelta(minutes=30),
            "trade_date": day, "symbol": "SET", "volume": volume}


class ReleaseIndex30mTests(unittest.TestCase):
    def test_bar_grid_keeps_only_pre_cutoff_bars(self):
        day = date(2025, 6, 5)
        rows = [bar(day, 9, 30), bar(day, 15, 0), bar(day, 15, 30), bar(day, 16, 30)]
        # bar_end 10:00 and 15:30 are eligible; 16:00 and 17:00 close after 15:45
        self.assertEqual(_bar_grid(rows), {day: ("10:00", "15:30")})

    def test_compare_reports_gaps_extras_and_grid_mismatch_without_dropping(self):
        covered, missing, extra = date(2025, 6, 5), date(2025, 6, 6), date(2025, 6, 9)
        ref = {covered: ("10:00", "15:30"), missing: ("10:00", "15:30")}
        rows = [bar(covered, 9, 30), bar(extra, 9, 30), bar(extra, 15, 0)]
        summary, findings = compare(rows, ref, "SET")

        self.assertEqual(summary["rows"], 3)
        self.assertEqual(summary["reference_dates_covered"], 1)
        self.assertEqual(summary["reference_dates_missing"], 1)
        self.assertEqual(summary["dates_beyond_reference"], 1)
        self.assertEqual(summary["pre_cutoff_grid_missing_bar_days"], 1)
        self.assertEqual(summary["pre_cutoff_grid_superset_days"], 0)
        self.assertEqual(summary["anchor_bar_15_30_present_days"], 0)
        self.assertEqual(summary["zero_volume_rows"], 3)

        reasons = {item["reason"] for item in findings}
        self.assertEqual(reasons, {"REFERENCE_DATE_NOT_COVERED_BY_INDEX",
                                   "INDEX_DATE_BEYOND_REFERENCE_DATES",
                                   "INDEX_MISSING_REFERENCE_BARS"})
        # every finding records a non-destructive resolution
        self.assertEqual({item["resolution"] for item in findings},
                         {"gap_not_filled", "kept_as_causal_context_not_a_sample",
                          "reported_not_dropped_no_value_rewritten"})

    def test_superset_grid_is_not_counted_as_a_missing_bar(self):
        day = date(2025, 6, 5)
        # the index carries the 13:00 lunch-boundary bar that thin single stocks lack
        rows = [bar(day, 12, 0), bar(day, 12, 30), bar(day, 15, 0)]
        summary, findings = compare(rows, {day: ("12:30", "15:30")}, "SET")
        self.assertEqual(summary["pre_cutoff_grid_superset_days"], 1)
        self.assertEqual(summary["pre_cutoff_grid_missing_bar_days"], 0)
        self.assertEqual(summary["anchor_bar_15_30_present_days"], 1)
        self.assertEqual([item["reason"] for item in findings],
                         ["INDEX_GRID_IS_SUPERSET_OF_REFERENCE"])
        self.assertEqual(findings[0]["evidence"]["index_only"], ["13:00"])
        self.assertEqual(findings[0]["evidence"]["reference_only"], [])

    def test_reference_grid_unions_both_price_symbols(self):
        day = date(2025, 6, 5)
        with tempfile.TemporaryDirectory() as tmp:
            reference = Path(tmp)
            for symbol, hour, minute in (("KBANK", 15, 0), ("ADVANC", 14, 30)):
                start = datetime(2025, 6, 5, hour, minute, tzinfo=BANGKOK)
                table = pa.table({
                    "bar_end": pa.array([start + timedelta(minutes=30)],
                                        pa.timestamp("us", tz="Asia/Bangkok")),
                    "trade_date": pa.array([day], pa.date32()),
                })
                parquet.write_table(table, reference / f"{symbol}.parquet")
            grid, dates = reference_grid(reference)
        self.assertEqual(grid, {day: ("15:00", "15:30")})
        self.assertEqual(dates, {day})


if __name__ == "__main__":
    unittest.main()
