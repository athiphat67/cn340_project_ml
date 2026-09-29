from __future__ import annotations

from datetime import date, datetime
import tempfile
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

from src.live_fetcher.manual.mt5_replay import build_run_a_records, load_mt5_directory


THAI = ZoneInfo("Asia/Bangkok")
HEADER = "<DATE>\t<TIME>\t<OPEN>\t<HIGH>\t<LOW>\t<CLOSE>\t<TICKVOL>\t<VOL>\t<SPREAD>\n"


def _write(path: Path, symbol: str, times: list[str]) -> None:
    rows = [f"2026.09.28\t{stamp}\t10\t11\t9\t10.5\t2\t20\t1" for stamp in times]
    path.write_text(HEADER + "\n".join(rows) + "\n", encoding="utf-8")


class Mt5ReplayTests(unittest.TestCase):
    def test_seven_native_exports_make_twelve_pending_or_blocked_slots_without_predictions(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / "mt5"
            folder.mkdir()
            for symbol in ("ADVANC", "KBANK", "BBL", "KTB", "SCB", "TRUE", "TTB"):
                _write(folder / f"{symbol}_M1_202609280958_202609281530.csv", symbol, ["10:00:00", "10:01:00", "15:30:00"])
            report = load_mt5_directory(folder, date(2026, 9, 28))
            records = build_run_a_records(Path.cwd(), date(2026, 9, 28), report,
                                          generated_at=datetime(2026, 9, 28, 15, 32, tzinfo=THAI))
            self.assertEqual(len(records), 12)
            self.assertTrue(all(row["prediction"] is None for row in records))
            self.assertEqual(sum(row["status"] == "BLOCKED" for row in records), 4)
            self.assertEqual(sum(row["status"] == "PENDING_CUTOFF" for row in records), 8)
            self.assertEqual(report["quality_by_symbol"]["ADVANC"]["missing_m1_minutes_observed_grid_only_count"], 208)
            self.assertEqual(report["quality_by_symbol"]["ADVANC"]["m30"]["complete_bars"], 0)

    def test_conflicting_incremental_duplicate_is_not_silently_selected(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            _write(folder / "ADVANC_M1_part1.csv", "ADVANC", ["10:00:00"])
            path = folder / "ADVANC_M1_part2.csv"
            path.write_text(HEADER + "2026.09.28\t10:00:00\t10\t12\t9\t11\t2\t20\t1\n", encoding="utf-8")
            report = load_mt5_directory(folder, date(2026, 9, 28))
            self.assertIn("conflicting incremental rows", report["symbol_errors"]["ADVANC"])
            self.assertEqual(report["max_end_by_symbol"]["ADVANC"], None)


if __name__ == "__main__":
    unittest.main()
