from __future__ import annotations

import unittest
from datetime import date, time, timedelta

import pyarrow as pa

from src.task3.versions5.pipeline.dataquality import (
    derive_eligible_population,
    eligible_dates_digest,
)
from src.task3.versions5.pipeline.dayfacts import build_day_facts
from tests.task3_v5_fixtures import daily_frame, minimal_config, synthetic_session


DAYS = [date(2021, 1, 1) + timedelta(days=index) for index in range(30)]
CUTOFF = time(15, 59)


def population(intraday, **overrides):
    return derive_eligible_population(
        minimal_config(DAYS[0], DAYS[-1], **overrides),
        intraday,
        daily_frame(DAYS),
        cutoff=CUTOFF,
        window=(DAYS[0], DAYS[-1]),
    )


class EligibilityRuleTests(unittest.TestCase):
    def setUp(self):
        self.clean = {symbol: synthetic_session(symbol, DAYS) for symbol in ("KBANK", "ADVANC")}

    def test_clean_sessions_after_warm_up_are_all_eligible(self):
        _, eligible, datasets, dropped = population(self.clean)
        self.assertEqual(eligible, DAYS[20:])
        self.assertEqual(dropped, [])
        for frame in datasets.values():
            self.assertEqual(frame["trade_date"].tolist(), eligible)

    def test_a_stale_origin_on_one_symbol_removes_the_date_from_both(self):
        cut = DAYS[25]
        table = self.clean["KBANK"].to_pandas()
        # last bar 15:40 -> 19 minutes stale, but the hole is still under the gap rule
        stale = table[(table["trade_date"] != cut) | (table["bar_end"].dt.time <= time(15, 40))]
        poisoned = dict(self.clean, KBANK=pa.Table.from_pandas(stale, preserve_index=False))

        facts, eligible, _, _ = population(poisoned)

        flagged = facts[(facts["symbol"] == "KBANK") & (facts["trade_date"] == cut)]
        self.assertEqual(flagged["pit_class"].tolist(), ["STALE_ORIGIN"])
        self.assertNotIn(cut, eligible)
        self.assertEqual(eligible, [day for day in DAYS[20:] if day != cut])

    def test_a_late_first_bar_is_classified_and_excluded(self):
        cut = DAYS[24]
        table = self.clean["ADVANC"].to_pandas()
        late = table[(table["trade_date"] != cut) | (table["bar_end"].dt.hour >= 12)]
        poisoned = dict(self.clean, ADVANC=pa.Table.from_pandas(late, preserve_index=False))

        facts, eligible, _, _ = population(poisoned)

        flagged = facts[(facts["symbol"] == "ADVANC") & (facts["trade_date"] == cut)]
        self.assertEqual(flagged["pit_class"].tolist(), ["LATE_START+INTERNAL_OUTAGE"])
        self.assertNotIn(cut, eligible)

    def test_a_symbol_with_no_qualifying_session_stops_the_run(self):
        broken = dict(self.clean, KBANK=synthetic_session("KBANK", DAYS, first_minute=time(13, 0)))
        with self.assertRaises(ValueError):
            population(broken)

    def test_eligibility_ignores_every_bar_after_the_cutoff(self):
        poisoned = {
            symbol: synthetic_session(symbol, DAYS, forbidden_price=999.0)
            for symbol in ("KBANK", "ADVANC")
        }
        _, clean_dates, clean_sets, _ = population(self.clean)
        _, dates, sets, _ = population(poisoned)
        self.assertEqual(dates, clean_dates)
        for symbol in sets:
            self.assertTrue(sets[symbol].equals(clean_sets[symbol]))

    def test_digest_changes_when_one_session_leaves_the_population(self):
        _, eligible, _, _ = population(self.clean)
        self.assertNotEqual(eligible_dates_digest(eligible), eligible_dates_digest(eligible[1:]))


class RetrospectiveClassTests(unittest.TestCase):
    def test_a_halt_and_a_feed_outage_are_told_apart_by_volume_reconciliation(self):
        rules = minimal_config(DAYS[0], DAYS[-1])["data_quality"]
        daily = daily_frame(DAYS)
        halted = synthetic_session("KBANK", DAYS, last_minute=time(14, 30)).to_pandas()
        # A halt keeps the volume it recorded; the official tape agrees with it.
        daily.loc[daily["symbol"] == "KBANK", "volume"] = (
            halted.groupby("trade_date")["volume"].sum().reindex(DAYS).to_numpy()
        )
        facts = build_day_facts(halted, daily, symbol="KBANK", cutoff=CUTOFF, rules=rules)
        self.assertTrue((facts["pit_class"].str.contains("STALE_ORIGIN")).all())
        self.assertTrue((facts["retrospective_class"] == "SHORT_SESSION_OR_HALT").all())

        # An outage loses volume the official tape still reports.
        daily.loc[daily["symbol"] == "KBANK", "volume"] *= 5
        outage = build_day_facts(halted, daily, symbol="KBANK", cutoff=CUTOFF, rules=rules)
        self.assertTrue((outage["retrospective_class"] == "DATA_FAILURE").all())


if __name__ == "__main__":
    unittest.main()
