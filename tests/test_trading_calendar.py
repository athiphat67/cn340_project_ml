from datetime import date
import unittest

from src.live_fetcher.prediction.trading_calendar import CalendarUnavailable, load_calendar, next_set_trading_day
from src.live_fetcher.prediction.prediction_schedule import previous_trading_day


class TradingCalendarTests(unittest.TestCase):
    def setUp(self) -> None:
        self.calendar = load_calendar()

    def test_weekend_and_set_holiday_are_closed(self) -> None:
        self.assertFalse(self.calendar.is_trading_day(date(2026, 10, 10)))
        self.assertFalse(self.calendar.is_trading_day(date(2026, 10, 13)))
        self.assertFalse(self.calendar.is_trading_day(date(2026, 10, 16)))

    def test_february_3_is_a_trading_day(self) -> None:
        self.assertTrue(self.calendar.is_trading_day(date(2026, 2, 3)))

    def test_next_day_skips_weekend_and_holiday(self) -> None:
        self.assertEqual(
            next_set_trading_day(date(2026, 5, 29), calendar=self.calendar),
            date(2026, 6, 2),
        )

    def test_next_session_after_october_15_skips_special_holiday(self) -> None:
        self.assertEqual(
            next_set_trading_day(date(2026, 10, 15), calendar=self.calendar),
            date(2026, 10, 19),
        )

    def test_unknown_year_fails_closed(self) -> None:
        with self.assertRaises(CalendarUnavailable):
            next_set_trading_day(date(2027, 12, 31), calendar=self.calendar)

    def test_previous_session_skips_weekend_and_holiday(self) -> None:
        self.assertEqual(
            previous_trading_day(date(2026, 6, 2), self.calendar),
            date(2026, 5, 29),
        )


if __name__ == "__main__":
    unittest.main()
