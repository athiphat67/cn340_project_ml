from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
import unittest
from urllib.parse import parse_qs, urlparse

from src.live_fetcher.market_data.set_daily_history import (
    PAGE_URL,
    SOURCE,
    default_window,
    import_daily_history,
    import_daily_histories,
    validate_visible_tables,
)
from src.live_fetcher.market_data.supabase_storage import SupabaseStorage


HEADER = ["Date", "Open", "High", "Low", "Close", "Volume (Shares)", "Value ('000 Baht)", "Change", "%Change"]


def visible_table(*rows):
    return [HEADER, *rows]


def full_page_table(start=date(2026, 9, 1), count=50):
    rows = []
    for offset in range(count):
        day = start + timedelta(days=offset)
        rows.append([day.strftime("%d/%m/%Y"), "100", "103", "99", "102", "1,234", "123.4", "2", "2.00"])
    return visible_table(*rows)


class FakeResponse:
    status = 200


class FakeLocator:
    def __init__(self, table=None, *, page=None, role="", text=""):
        self.table = table
        self.page = page
        self.role = role
        self.text = text
        self.first = self

    def wait_for(self, **_kwargs):
        if self.role == "option":
            self.page.option_waited = True
            if not self.page.offer_50:
                raise TimeoutError("50-row option did not become visible")
        return None

    def filter(self, *, has_text):
        if self.role != "options" or not has_text.fullmatch("50"):
            raise AssertionError("expected the exact 50-row option")
        return FakeLocator(page=self.page, role="option", text="50")

    def locator(self, selector):
        if self.role != "control" or selector != ".multiselect__content-wrapper li":
            raise AssertionError("options must belong to the selected visible paginator")
        return FakeLocator(page=self.page, role="options")

    def inner_text(self, **_kwargs):
        if self.role == "selected":
            return self.page.selected
        return self.text

    def click(self, **_kwargs):
        if self.role == "option":
            if not self.page.option_waited:
                raise AssertionError("must wait for the asynchronously opened menu")
            self.page.selected = self.text

    def evaluate_all(self, _script):
        return [self.table]


class FakePage:
    def __init__(self, table, status=200, *, offer_50=True, selected="20"):
        self.table = table
        self.response = FakeResponse()
        self.response.status = status
        self.visited = []
        self.offer_50 = offer_50
        self.selected = selected
        self.hydration_waited = False
        self.option_waited = False
        self.locator_calls = []

    def goto(self, url, **_kwargs):
        self.visited.append(url)
        return self.response

    def locator(self, selector):
        self.locator_calls.append(selector)
        if selector in {"table", "table:visible"}:
            return FakeLocator(self.table, page=self, role="table")
        if selector in {".set-pagination .multiselect", ".set-pagination .multiselect:visible"}:
            return FakeLocator(page=self, role="control")
        if selector in {".set-pagination .multiselect__single", ".set-pagination .multiselect__single:visible"}:
            return FakeLocator(page=self, role="selected")
        if selector == ".set-pagination .multiselect__content-wrapper li":
            return FakeLocator(page=self, role="options")
        return FakeLocator(page=self)

    def wait_for_function(self, _script, **_kwargs):
        self.hydration_waited = True
        if self.selected != "50" or len(self.table) - 1 < 50:
            raise TimeoutError("table has not hydrated to 50 rows")


class SetDailyHistoryTests(unittest.TestCase):
    def test_daily_storage_uses_isolated_key_and_bounded_history_query(self):
        requests = []

        class Response:
            status = 200
            headers = {}

            def read(self):
                return b"[]"

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return None

        def opener(request, **_kwargs):
            requests.append(request)
            return Response()

        storage = SupabaseStorage("https://project.supabase.co", "service-secret", opener=opener)
        storage.upsert_daily_market_history([{"source": SOURCE, "symbol": "ADVANC"}])
        rows = storage.daily_market_rows("ADVANC", "2026-09-15", "2026-10-15", limit=80)
        self.assertEqual(rows, [])
        self.assertEqual(parse_qs(urlparse(requests[0].full_url).query)["on_conflict"], ["source,symbol,trade_date"])
        query = parse_qs(urlparse(requests[1].full_url).query)
        self.assertEqual(query["source"], [f"eq.{SOURCE}"])
        self.assertEqual(query["trade_date"], ["gte.2026-09-15", "lte.2026-10-15"])
        self.assertEqual(query["limit"], ["31"])
        with self.assertRaises(ValueError):
            storage.daily_market_rows("ADVANC", "2026-09-15", "2026-10-16")

    def test_parses_visible_set_rows_with_source_and_price_basis(self):
        rows = validate_visible_tables(
            [visible_table(
                ["01/10/2026", "100", "103", "99", "102", "1,234", "123.4", "2", "2.00"],
                ["30/09/2026", "99", "101", "98", "100", "5,000", "500", "1", "1.00"],
            )],
            symbol="ADVANC", start_date=date(2026, 10, 1), end_date=date(2026, 10, 31),
            retrieved_at=datetime(2026, 10, 2, tzinfo=UTC),
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], SOURCE)
        self.assertEqual(rows[0]["price_basis"], "as_published")
        self.assertEqual(rows[0]["trade_date"], "2026-10-01")
        self.assertEqual(rows[0]["volume"], 1234)
        self.assertEqual(len(rows[0]["raw_sha256"]), 64)

    def test_parses_thai_buddhist_and_english_month_dates(self):
        rows = validate_visible_tables(
            [visible_table(["1 ต.ค. 2569", "100", "103", "99", "102", "1234", "123.4", "2", "2.00"])],
            symbol="KBANK", start_date=date(2026, 10, 1), end_date=date(2026, 10, 31),
        )
        self.assertEqual(rows[0]["trade_date"], "2026-10-01")

    def test_rejects_bad_ohlc_duplicates_missing_table_and_long_range(self):
        start, end = date(2026, 10, 1), date(2026, 10, 31)
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            validate_visible_tables(
                [visible_table(["01/10/2026", "100", "98", "99", "102", "1234", "123.4", "2", "2.00"])],
                symbol="ADVANC", start_date=start, end_date=end,
            )
        duplicate = visible_table(
            ["01/10/2026", "100", "103", "99", "102", "1234", "123.4", "2", "2.00"],
            ["01/10/2026", "100", "103", "99", "102", "1234", "123.4", "2", "2.00"],
        )
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate_visible_tables([duplicate], symbol="ADVANC", start_date=start, end_date=end)
        with self.assertRaisesRegex(ValueError, "no visible OHLC table"):
            validate_visible_tables([[ ["Date", "Price"] ]], symbol="ADVANC", start_date=start, end_date=end)
        with self.assertRaisesRegex(ValueError, "at most 31"):
            validate_visible_tables([visible_table(["01/10/2026", "100", "103", "99", "102", "1234", "123.4", "2", "2.00"])],
                                    symbol="ADVANC", start_date=start, end_date=date(2026, 11, 1))

    def test_dry_run_reads_only_the_public_page_and_never_writes(self):
        page = FakePage(full_page_table())

        class Storage:
            def upsert_daily_market_history(self, _rows):
                raise AssertionError("dry-run must not write")

        report = import_daily_history(
            Storage(), "ADVANC", date(2026, 10, 1), date(2026, 10, 31),
            dry_run=True, browser_factory=lambda: page,
            retrieved_at=datetime(2026, 10, 2, tzinfo=UTC),
        )
        self.assertEqual(report["status"], "dry_run")
        self.assertEqual(report["row_count"], 20)
        self.assertEqual(page.visited, [PAGE_URL.format(symbol="ADVANC")])
        self.assertIn("table:visible", page.locator_calls)
        self.assertIn(".set-pagination .multiselect:visible", page.locator_calls)
        self.assertTrue(page.hydration_waited)
        self.assertTrue(page.option_waited)
        self.assertEqual(page.selected, "50")

    def test_blocked_page_is_reported_without_fallback(self):
        page = FakePage([], status=403)
        with self.assertRaisesRegex(RuntimeError, "blocked"):
            import_daily_history(None, "ADVANC", date(2026, 10, 1), date(2026, 10, 31),
                                 browser_factory=lambda: page)
        self.assertEqual(page.visited, [PAGE_URL.format(symbol="ADVANC")])

    def test_multi_symbol_apply_validates_every_page_before_one_batch_write(self):
        pages = [FakePage(full_page_table()), FakePage([], status=403)]

        class Storage:
            writes = []

            def upsert_daily_market_history(self, rows):
                self.writes.append(rows)

        storage = Storage()
        with self.assertRaisesRegex(RuntimeError, "blocked"):
            import_daily_histories(
                storage, ["ADVANC", "KBANK"], date(2026, 10, 1), date(2026, 10, 31),
                dry_run=False, browser_factory=lambda: pages.pop(0),
            )
        self.assertEqual(storage.writes, [])

    def test_multi_symbol_apply_batches_all_validated_rows_once(self):
        pages = [FakePage(full_page_table()), FakePage(full_page_table())]

        class Storage:
            writes = []

            def upsert_daily_market_history(self, rows):
                self.writes.append(rows)

        storage = Storage()
        reports = import_daily_histories(
            storage, ["ADVANC", "KBANK"], date(2026, 10, 1), date(2026, 10, 31),
            dry_run=False, browser_factory=lambda: pages.pop(0),
        )
        self.assertEqual([report["status"] for report in reports], ["imported", "imported"])
        self.assertEqual([report["row_count"] for report in reports], [20, 20])
        self.assertEqual(len(storage.writes), 1)
        self.assertEqual({row["symbol"] for row in storage.writes[0]}, {"ADVANC", "KBANK"})

    def test_partial_page_or_unavailable_50_row_option_cannot_be_imported(self):
        short_page = FakePage(visible_table(
            *[["01/10/2026", "100", "103", "99", "102", "1234", "123.4", "2", "2.00"]] * 20
        ))
        with self.assertRaisesRegex(RuntimeError, "did not hydrate with 50 visible rows"):
            import_daily_history(None, "ADVANC", date(2026, 10, 1), date(2026, 10, 31),
                                 browser_factory=lambda: short_page)
        no_fifty = FakePage(full_page_table(), offer_50=False)
        with self.assertRaisesRegex(RuntimeError, "does not offer 50 rows"):
            import_daily_history(None, "ADVANC", date(2026, 10, 1), date(2026, 10, 31),
                                 browser_factory=lambda: no_fifty)

    def test_coverage_guard_requires_fifty_rows_and_oldest_row_at_start(self):
        short = full_page_table(start=date(2026, 10, 2), count=20)
        with self.assertRaisesRegex(ValueError, "partial coverage"):
            validate_visible_tables([short], symbol="ADVANC", start_date=date(2026, 10, 1),
                                    end_date=date(2026, 10, 31), page_size=50)
        late = full_page_table(start=date(2026, 10, 2), count=50)
        with self.assertRaisesRegex(ValueError, "after requested start"):
            validate_visible_tables([late], symbol="ADVANC", start_date=date(2026, 10, 1),
                                    end_date=date(2026, 10, 31), page_size=50)

    def test_coverage_guard_rejects_stale_newest_row(self):
        stale = full_page_table(start=date(2026, 9, 20), count=50)
        with self.assertRaisesRegex(ValueError, "before expected latest trading date 2026-11-09"):
            validate_visible_tables([stale], symbol="ADVANC", start_date=date(2026, 10, 10),
                end_date=date(2026, 11, 9), page_size=50, expected_latest_date=date(2026, 11, 9))

    def test_expected_latest_date_must_be_inside_requested_range(self):
        with self.assertRaisesRegex(ValueError, "inside the requested range"):
            validate_visible_tables([full_page_table()], symbol="ADVANC",
                start_date=date(2026, 10, 1), end_date=date(2026, 10, 31),
                expected_latest_date=date(2026, 11, 2))

    def test_default_window_is_31_calendar_days_inclusive(self):
        start, end = default_window(date(2026, 10, 31))
        self.assertEqual((end - start).days, 30)
        self.assertEqual(start.isoformat(), "2026-10-01")


if __name__ == "__main__":
    unittest.main()
