from __future__ import annotations

import unittest
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pyarrow as pa

from src.task3.versions5.pipeline.dataquality import derive_eligible_population
from src.task3.versions5.pipeline.folds import generate_expanding_folds
from src.task3.versions5.pipeline.gates import verify_price_basis, verify_timestamp_semantics
from tests.task3_v5_fixtures import daily_frame, minimal_config, synthetic_session


BANGKOK = ZoneInfo("Asia/Bangkok")


def intraday_table(rows: list[tuple[date, time]]) -> pa.Table:
    starts = [datetime.combine(day, clock, BANGKOK) for day, clock in rows]
    return pa.table(
        {
            "timestamp": pa.array(starts, type=pa.timestamp("us", tz="Asia/Bangkok")),
            "bar_end": pa.array(
                [value + timedelta(minutes=1) for value in starts],
                type=pa.timestamp("us", tz="Asia/Bangkok"),
            ),
            "trade_date": pa.array([day for day, _ in rows], type=pa.date32()),
            "is_complete": [True] * len(rows),
        }
    )


class TimestampGateTests(unittest.TestCase):
    def test_1558_bar_is_eligible_but_1559_bar_is_not(self):
        """The live eligibility path must anchor on the 15:58 bar and ignore the 15:59 one."""
        days = [date(2021, 1, 1) + timedelta(days=index) for index in range(25)]
        intraday = {
            symbol: synthetic_session(symbol, days, closing_price=101.0, forbidden_price=999.0)
            for symbol in ("KBANK", "ADVANC")
        }

        _, eligible, datasets, _ = derive_eligible_population(
            minimal_config(days[0], days[-1]),
            intraday,
            daily_frame(days),
            cutoff=time(15, 59),
            window=(days[0], days[-1]),
        )

        self.assertTrue(eligible)
        for frame in datasets.values():
            self.assertTrue((frame["cutoff_price"] == 101.0).all())

    def test_timestamp_semantics_accept_a_one_minute_bar(self):
        table = intraday_table([(date(2025, 8, 25), time(15, 58))])
        self.assertTrue(verify_timestamp_semantics(table)["passed"])

    def test_timestamp_gate_rejects_non_one_minute_bar_end(self):
        table = intraday_table([(date(2025, 8, 25), time(15, 58))]).set_column(
            1,
            "bar_end",
            pa.array(
                [datetime(2025, 8, 25, 16, 0, tzinfo=BANGKOK)],
                type=pa.timestamp("us", tz="Asia/Bangkok"),
            ),
        )
        self.assertFalse(verify_timestamp_semantics(table)["passed"])


class PriceBasisGateTests(unittest.TestCase):
    def test_only_raw_unadjusted_release_is_accepted(self):
        self.assertTrue(
            verify_price_basis({"canonical_price_basis": "raw_unadjusted"})["passed"]
        )
        self.assertFalse(
            verify_price_basis({"canonical_price_basis": "adjusted"})["passed"]
        )


class ScorableAndFoldTests(unittest.TestCase):
    def test_scorable_dates_require_twenty_strictly_prior_official_closes(self):
        days = [date(2021, 1, 1) + timedelta(days=index) for index in range(23)]
        intraday = {
            symbol: synthetic_session(symbol, days) for symbol in ("KBANK", "ADVANC")
        }

        _, eligible, _, _ = derive_eligible_population(
            minimal_config(days[0], days[-1]),
            intraday,
            daily_frame(days),
            cutoff=time(15, 59),
            window=(days[0], days[-1]),
        )

        self.assertEqual(eligible[0], days[20])
        self.assertEqual(len(eligible), 3)

    def test_four_expanding_folds_consume_every_remaining_date_without_purge(self):
        days = [date(2021, 1, 1) + timedelta(days=i) for i in range(386)]

        folds = generate_expanding_folds(days, initial_train_sessions=378, fold_count=4)

        self.assertEqual([len(fold["validation_dates"]) for fold in folds], [2, 2, 2, 2])
        self.assertEqual(folds[0]["train_dates"], [day.isoformat() for day in days[:378]])
        self.assertEqual(folds[-1]["validation_dates"][-1], days[-1].isoformat())
        self.assertTrue(all(fold["purge_days"] == 0 for fold in folds))


if __name__ == "__main__":
    unittest.main()
