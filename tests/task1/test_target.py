import datetime as dt
import unittest
from decimal import Decimal

import pandas as pd

from src.task1.target import (
    add_close_tick_parity,
    close_tick_parity,
    official_set_tick_size,
    tick_index,
)


class TargetRuleTests(unittest.TestCase):
    def test_uses_official_tick_at_every_price_band_boundary(self):
        cases = (
            ("1.99", "0.01"),
            ("2.00", "0.02"),
            ("4.98", "0.02"),
            ("5.00", "0.05"),
            ("9.95", "0.05"),
            ("10.00", "0.10"),
            ("24.90", "0.10"),
            ("25.00", "0.25"),
            ("99.75", "0.25"),
            ("100.00", "0.50"),
            ("199.50", "0.50"),
            ("200.00", "1.00"),
            ("399.00", "1.00"),
            ("400.00", "2.00"),
        )
        for price, expected_tick in cases:
            with self.subTest(price=price):
                self.assertEqual(
                    official_set_tick_size(price, trade_date="2020-01-02"),
                    Decimal(expected_tick),
                )

    def test_calculates_even_and_odd_tick_indices_without_float_rounding(self):
        self.assertEqual(tick_index("50.50", trade_date="2020-01-02"), 202)
        self.assertEqual(close_tick_parity(50.50, trade_date="2020-01-02"), 0)
        self.assertEqual(close_tick_parity("50.75", trade_date="2020-01-02"), 1)

    def test_rejects_a_price_that_is_not_aligned_to_the_tick_table(self):
        with self.assertRaisesRegex(ValueError, "not aligned"):
            tick_index("2.01", trade_date="2020-01-02")

    def test_rejects_dates_before_the_verified_rule_effective_date(self):
        with self.assertRaisesRegex(ValueError, "2009-03-30"):
            official_set_tick_size("10.00", trade_date=dt.date(2009, 3, 29))

    def test_adds_numeric_target_to_a_copy(self):
        source = pd.DataFrame(
            {
                "trade_date": ["2020-01-02", "2020-01-03"],
                "close": ["50.50", "50.75"],
            }
        )
        result = add_close_tick_parity(source)

        self.assertNotIn("target", source.columns)
        self.assertEqual(result["target"].tolist(), [0, 1])


if __name__ == "__main__":
    unittest.main()
