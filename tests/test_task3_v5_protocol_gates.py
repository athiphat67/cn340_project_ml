from __future__ import annotations

import unittest
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pyarrow as pa

from src.task3.versions5.pipeline.folds import generate_expanding_folds
from src.task3.versions5.pipeline.gates import (
    derive_common_scorable_dates,
    filter_cutoff_eligible,
    verify_price_basis,
    verify_timestamp_semantics,
)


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
        table = intraday_table(
            [(date(2025, 8, 25), time(15, 58)), (date(2025, 8, 25), time(15, 59))]
        )

        eligible = filter_cutoff_eligible(table, cutoff=time(15, 59))

        self.assertEqual(eligible.num_rows, 1)
        self.assertEqual(eligible["timestamp"][0].as_py().time(), time(15, 58))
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
        days = [date(2021, 1, 1) + timedelta(days=i) for i in range(23)]
        daily = pa.table(
            {
                "symbol": [symbol for symbol in ("KBANK", "ADVANC") for _ in days],
                "trade_date": pa.array(days + days, type=pa.date32()),
                "close": [100.0] * (2 * len(days)),
            }
        )
        intraday = {
            symbol: intraday_table([(day, time(15, 58)) for day in days])
            for symbol in ("KBANK", "ADVANC")
        }

        result = derive_common_scorable_dates(
            intraday,
            daily,
            start=days[0],
            end=days[-1],
            required_prior_closes=20,
            cutoff=time(15, 59),
        )

        self.assertEqual(result["common_dates"][0], days[20])
        self.assertEqual(len(result["common_dates"]), 3)

    def test_four_expanding_folds_consume_every_remaining_date_without_purge(self):
        days = [date(2021, 1, 1) + timedelta(days=i) for i in range(386)]

        folds = generate_expanding_folds(days, initial_train_sessions=378, fold_count=4)

        self.assertEqual([len(fold["validation_dates"]) for fold in folds], [2, 2, 2, 2])
        self.assertEqual(folds[0]["train_dates"], [day.isoformat() for day in days[:378]])
        self.assertEqual(folds[-1]["validation_dates"][-1], days[-1].isoformat())
        self.assertTrue(all(fold["purge_days"] == 0 for fold in folds))


if __name__ == "__main__":
    unittest.main()
