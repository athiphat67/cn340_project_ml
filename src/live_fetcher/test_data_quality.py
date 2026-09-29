from datetime import datetime, timedelta
import unittest
from zoneinfo import ZoneInfo

from .market_data.data_quality import assess_coverage, deduplicate_minute_observations, parse_timestamp, session_for_bar


THAI = ZoneInfo("Asia/Bangkok")


class DataQualityTests(unittest.TestCase):
    def test_naive_time_fails_closed(self) -> None:
        with self.assertRaisesRegex(ValueError, "no timezone"):
            parse_timestamp("2026-09-02T10:00:00")

    def test_same_minute_duplicate_picks_latest_received_deterministically(self) -> None:
        old = {"observation_time": "2026-09-02T10:00:00+07:00", "received_time": "2026-09-02T03:01:00Z", "response_hash": "a", "price": 10}
        new = {**old, "received_time": "2026-09-02T03:02:00Z", "response_hash": "b", "price": 11}
        first = deduplicate_minute_observations([old, new])
        reversed_result = deduplicate_minute_observations([new, old])
        self.assertEqual(first, reversed_result)
        self.assertEqual(first[0], [new])
        self.assertEqual(first[1], {datetime(2026, 9, 2, 10, 0, tzinfo=THAI)})

    def test_off_grid_time_is_reported_and_excluded(self) -> None:
        rows = [
            {"observation_time": "2026-09-02T10:00:00+07:00"},
            {"observation_time": "2026-09-02T10:00:30+07:00"},
        ]
        kept, duplicates, off_grid = deduplicate_minute_observations(rows)
        self.assertEqual(len(kept), 1)
        self.assertFalse(duplicates)
        self.assertEqual(off_grid, {datetime(2026, 9, 2, 10, 0, tzinfo=THAI)})

    def test_coverage_threshold_and_session_boundary(self) -> None:
        start = datetime(2026, 9, 2, 10, 0, tzinfo=THAI)
        result = assess_coverage(
            start, 10, {start + timedelta(minutes=i) for i in range(9)},
            max_missing_observations=1, minimum_coverage_ratio=0.8,
        )
        self.assertEqual((result[0], result[1], result[2], result[3], result[5]), (10, 9, 1, 0.9, "degraded"))
        self.assertEqual(session_for_bar(datetime(2026, 9, 2, 12, 20, tzinfo=THAI), datetime(2026, 9, 2, 12, 30, tzinfo=THAI)), "morning")
        self.assertIsNone(session_for_bar(datetime(2026, 9, 2, 12, 30, tzinfo=THAI), datetime(2026, 9, 2, 12, 40, tzinfo=THAI)))


if __name__ == "__main__":
    unittest.main()
