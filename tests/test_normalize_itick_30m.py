import unittest
from datetime import UTC, datetime

from src.data_ingestion.normalize_itick_30m import row_from_source, source_row_error


class NormalizeItickTests(unittest.TestCase):
    def test_quality_and_cutoff_rules(self):
        valid = {"t": int(datetime(2026, 1, 1, 8, tzinfo=UTC).timestamp() * 1000), "o": 1, "h": 2, "l": 1, "c": 2, "v": 3, "tu": 6}
        self.assertIsNone(source_row_error(valid))
        self.assertEqual(source_row_error({**valid, "h": 0.5}), "OHLC_RANGE")
        row = row_from_source(valid, symbol="ADVANC", raw_file="raw.json", raw_sha256="x", retrieved_at=datetime(2026, 1, 1, 10, tzinfo=UTC))
        self.assertTrue(row["is_set_trading_window"])

    def test_opening_and_closing_labels_are_valid_master_rows(self):
        retrieved_at = datetime(2026, 1, 2, tzinfo=UTC)
        opening = row_from_source(
            {"t": int(datetime(2026, 1, 1, 2, 30, tzinfo=UTC).timestamp() * 1000), "o": 1, "h": 2, "l": 1, "c": 2, "v": 3, "tu": 6},
            symbol="ADVANC", raw_file="raw.json", raw_sha256="x", retrieved_at=retrieved_at,
        )
        closing = row_from_source(
            {"t": int(datetime(2026, 1, 1, 9, 30, tzinfo=UTC).timestamp() * 1000), "o": 1, "h": 2, "l": 1, "c": 2, "v": 3, "tu": 6},
            symbol="ADVANC", raw_file="raw.json", raw_sha256="x", retrieved_at=retrieved_at,
        )
        self.assertTrue(opening["is_set_trading_window"])
        self.assertTrue(closing["is_set_trading_window"])


if __name__ == "__main__":
    unittest.main()
