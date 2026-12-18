from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
import unittest
from unittest.mock import patch

from src.live_fetcher.market_data.set_daily_outcomes import (
    _outcomes_for_symbol,
    import_set_daily_outcomes,
)
from src.live_fetcher.prediction.trading_calendar import load_calendar


ROOT = Path(__file__).resolve().parents[2]
HASH = "a" * 64


def history(day: str, close: str, retrieved_at: str, *, symbol: str = "ADVANC", source: str = "set_web_daily"):
    price = float(close)
    return {
        "source": source, "symbol": symbol, "source_symbol": symbol, "market": "SET",
        "currency": "THB", "interval": "1d", "trade_date": day,
        "open": price, "high": price, "low": price, "close": close, "volume": 100,
        "price_basis": "as_published", "retrieved_at": retrieved_at, "raw_sha256": HASH,
    }


class OutcomeStorage:
    def __init__(self, existing=None):
        self.existing = existing or {}
        self.reads = []
        self.history_writes = []
        self.outcome_writes = []

    def daily_outcomes_in_range(self, symbol, start_date, end_date, *, source):
        self.reads.append((symbol, start_date, end_date, source))
        return self.existing.get(symbol, [])

    def upsert_daily_market_history(self, rows):
        self.history_writes.append(rows)

    def insert_daily_outcomes(self, rows):
        self.outcome_writes.append(rows)


class SetDailyOutcomeTests(unittest.TestCase):
    def setUp(self):
        self.calendar = load_calendar()
        self.checked = datetime(2026, 10, 17, 0, 20, tzinfo=UTC)

    def test_completed_close_uses_exact_previous_calendar_session(self):
        rows = [
            history("2026-10-14", "100", "2026-10-17T00:20:00+00:00"),
            history("2026-10-15", "101", "2026-10-17T00:20:00+00:00"),
        ]
        outcomes, skipped = _outcomes_for_symbol(
            rows, symbol="ADVANC", start_date=date(2026, 10, 15), end_date=date(2026, 10, 16),
            fetched_at=self.checked, calendar=self.calendar,
        )
        self.assertEqual(outcomes, [{
            "symbol": "ADVANC", "trade_date": "2026-10-15", "close": "101",
            "previous_close": "100", "source": "set_web_daily",
            "retrieved_at": "2026-10-17T00:20:00+00:00",
        }])
        self.assertEqual(skipped["skipped_current_or_incomplete"], 0)

    def test_current_day_and_rows_not_fetched_after_completion_are_not_outcomes(self):
        rows = [
            history("2026-10-14", "100", "2026-10-15T00:20:00+00:00"),
            history("2026-10-15", "101", "2026-10-15T00:20:00+00:00"),
        ]
        outcomes, skipped = _outcomes_for_symbol(
            rows, symbol="ADVANC", start_date=date(2026, 10, 15), end_date=date(2026, 10, 15),
            fetched_at=datetime(2026, 10, 15, 0, 20, tzinfo=UTC), calendar=self.calendar,
        )
        self.assertEqual(outcomes, [])
        self.assertEqual(skipped["skipped_current_or_incomplete"], 1)

    def test_close_is_kept_but_task2_predecessor_stays_null_when_session_is_missing(self):
        rows = [
            history("2026-10-12", "100", "2026-10-17T00:20:00+00:00"),
            history("2026-10-15", "103", "2026-10-17T00:20:00+00:00"),
        ]
        outcomes, skipped = _outcomes_for_symbol(
            rows, symbol="ADVANC", start_date=date(2026, 10, 15), end_date=date(2026, 10, 15),
            fetched_at=self.checked, calendar=self.calendar,
        )
        self.assertEqual(len(outcomes), 1)
        self.assertIsNone(outcomes[0]["previous_close"])
        self.assertEqual(skipped["skipped_missing_prior_session"], 1)

    def test_source_hash_basis_and_symbol_provenance_are_required(self):
        with self.assertRaisesRegex(ValueError, "source, hash, or price"):
            _outcomes_for_symbol(
                [history("2026-10-15", "101", "2026-10-17T00:20:00+00:00", source="other")],
                symbol="ADVANC", start_date=date(2026, 10, 15), end_date=date(2026, 10, 15),
                fetched_at=self.checked, calendar=self.calendar,
            )

    def test_prior_close_fetch_uses_exact_calendar_predecessor(self):
        calls = []

        def fetch(symbol, start_date, end_date, **kwargs):
            calls.append((symbol, start_date, end_date))
            day = start_date.isoformat()
            if day == "2026-10-14":
                return [history(day, "100", self.checked.isoformat())]
            return [history("2026-10-15", "101", self.checked.isoformat())]

        with patch("src.live_fetcher.market_data.set_daily_outcomes.fetch_public_history", side_effect=fetch):
            reports = import_set_daily_outcomes(
                None, ("ADVANC",), date(2026, 10, 15), date(2026, 10, 15),
                dry_run=True, fetched_at=self.checked, calendar=self.calendar,
            )
        self.assertEqual(calls, [
            ("ADVANC", date(2026, 10, 15), date(2026, 10, 15)),
            ("ADVANC", date(2026, 10, 14), date(2026, 10, 14)),
        ])
        self.assertEqual(reports[0]["eligible_outcomes"], 1)
        self.assertEqual(reports[0]["preview"][0]["previous_close"], "100")

    def test_dry_run_does_not_read_or_write_supabase(self):
        rows = [
            history("2026-10-14", "100", self.checked.isoformat()),
            history("2026-10-15", "101", self.checked.isoformat()),
        ]

        class ForbiddenStorage:
            def __getattr__(self, name):
                raise AssertionError(f"dry-run called storage.{name}")

        with patch("src.live_fetcher.market_data.set_daily_outcomes.fetch_public_history",
                   side_effect=lambda _symbol, start, end, **_kw: [
                       row for row in rows if start <= date.fromisoformat(row["trade_date"]) <= end
                   ]):
            report = import_set_daily_outcomes(
                ForbiddenStorage(), ("ADVANC",), date(2026, 10, 15), date(2026, 10, 15),
                dry_run=True, fetched_at=self.checked, calendar=self.calendar,
            )
        self.assertEqual(report[0]["status"], "dry_run")

    def test_rows_with_future_retrieval_timestamp_fail_closed(self):
        rows = [history("2026-10-14", "100", "2026-10-17T00:21:00+00:00")]
        with self.assertRaisesRegex(ValueError, "after this import's fetch time"):
            _outcomes_for_symbol(
                rows, symbol="ADVANC", start_date=date(2026, 10, 14), end_date=date(2026, 10, 14),
                fetched_at=self.checked, calendar=self.calendar,
            )

    def test_exact_duplicate_is_idempotent_and_conflict_fails_before_writes(self):
        pages = {
            "ADVANC": [
                history("2026-10-14", "100", self.checked.isoformat()),
                history("2026-10-15", "101", self.checked.isoformat()),
            ],
            "KBANK": [
                history("2026-10-14", "200", self.checked.isoformat(), symbol="KBANK"),
                history("2026-10-15", "201", self.checked.isoformat(), symbol="KBANK"),
            ],
        }

        def fetch(symbol, start, end, **_kwargs):
            return [row for row in pages[symbol] if start <= date.fromisoformat(row["trade_date"]) <= end]

        duplicate = {"symbol": "ADVANC", "trade_date": "2026-10-15", "close": "101.0",
                     "previous_close": "100.0", "source": "set_web_daily"}
        storage = OutcomeStorage({"ADVANC": [duplicate]})
        with patch("src.live_fetcher.market_data.set_daily_outcomes.fetch_public_history", side_effect=fetch):
            report = import_set_daily_outcomes(
                storage, ("ADVANC",), date(2026, 10, 15), date(2026, 10, 15),
                dry_run=False, fetched_at=self.checked, calendar=self.calendar,
            )
        self.assertEqual(report[0]["exact_duplicates"], 1)
        self.assertEqual(storage.outcome_writes, [[]])

        storage = OutcomeStorage({"KBANK": [
            {"symbol": "KBANK", "trade_date": "2026-10-15", "close": "199",
             "previous_close": "200", "source": "set_web_daily"},
        ]})
        with patch("src.live_fetcher.market_data.set_daily_outcomes.fetch_public_history", side_effect=fetch):
            with self.assertRaisesRegex(ValueError, "conflicting stored SET outcome"):
                import_set_daily_outcomes(
                    storage, ("ADVANC", "KBANK"), date(2026, 10, 15), date(2026, 10, 15),
                    dry_run=False, fetched_at=self.checked, calendar=self.calendar,
                )
        self.assertEqual(storage.history_writes, [])
        self.assertEqual(storage.outcome_writes, [])

    def test_mixed_duplicate_and_new_rows_are_reported_per_symbol(self):
        pages = {
            symbol: [
                history("2026-10-14", previous, self.checked.isoformat(), symbol=symbol),
                history("2026-10-15", close, self.checked.isoformat(), symbol=symbol),
            ]
            for symbol, previous, close in (("ADVANC", "100", "101"), ("KBANK", "200", "201"))
        }
        storage = OutcomeStorage({"ADVANC": [{
            "symbol": "ADVANC", "trade_date": "2026-10-15", "close": "101",
            "previous_close": "100", "source": "set_web_daily",
        }]})

        def fetch(symbol, start, end, **_kwargs):
            return [row for row in pages[symbol] if start <= date.fromisoformat(row["trade_date"]) <= end]

        with patch("src.live_fetcher.market_data.set_daily_outcomes.fetch_public_history", side_effect=fetch):
            reports = import_set_daily_outcomes(
                storage, ("ADVANC", "KBANK"), date(2026, 10, 15), date(2026, 10, 15),
                dry_run=False, fetched_at=self.checked, calendar=self.calendar,
            )
        by_symbol = {report["symbol"]: report for report in reports}
        self.assertEqual(by_symbol["ADVANC"]["inserted_outcomes"], 0)
        self.assertEqual(by_symbol["ADVANC"]["exact_duplicates"], 1)
        self.assertEqual(by_symbol["KBANK"]["inserted_outcomes"], 1)
        self.assertEqual(by_symbol["KBANK"]["exact_duplicates"], 0)
        self.assertEqual(len(storage.outcome_writes[0]), 1)

    def test_workflow_runs_after_the_prior_session_and_supports_manual_dispatch(self):
        workflow = (ROOT / ".github/workflows/set-daily-outcomes.yml").read_text()
        self.assertIn('cron: "17 0 * * 1-5"', workflow)
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("if: github.ref == format('refs/heads/{0}', github.event.repository.default_branch)", workflow)
        self.assertIn("SUPABASE_SERVICE_ROLE_KEY", workflow)
        self.assertIn("import_set_daily_outcomes --apply", workflow)
        before_import = workflow.split("      - name: Append verified outcomes", 1)[0]
        importer = workflow.split("      - name: Append verified outcomes", 1)[1]
        self.assertNotIn("secrets.SUPABASE_URL", before_import)
        self.assertNotIn("secrets.SUPABASE_SERVICE_ROLE_KEY", before_import)
        self.assertIn("        env:\n          SUPABASE_URL: ${{ secrets.SUPABASE_URL }}", importer)
        self.assertIn("          SUPABASE_SERVICE_ROLE_KEY: ${{ secrets.SUPABASE_SERVICE_ROLE_KEY }}", importer)


if __name__ == "__main__":
    unittest.main()
