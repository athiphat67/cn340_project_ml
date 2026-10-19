from __future__ import annotations

from datetime import UTC, datetime
import unittest

from src.live_fetcher.market_data.contracts import DataKind
from src.live_fetcher.market_data.settrade_browser import BASE_URL, SettradeBrowserAdapter
from src.live_fetcher.market_data.source_adapters import SourceError


class Response:
    def __init__(self, status: int):
        self.status = status


class Locator:
    def __init__(self, selector: str, body: str = ""):
        self.selector = selector
        self.body = body

    def wait_for(self, **_kwargs):
        return None

    def inner_text(self, **_kwargs):
        return self.body


class Page:
    def __init__(self, data: dict, statuses=(200,)):
        self.data = data
        self.statuses = list(statuses)
        self.reload_count = 0
        self.close_count = 0
        self.on_close = lambda: None
        self.urls = []

    def set_default_timeout(self, timeout_ms):
        self.timeout_ms = timeout_ms

    def close(self):
        self.close_count += 1
        self.on_close()

    def reload(self, **_kwargs):
        self.reload_count += 1
        status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        return Response(status)

    def goto(self, url, **_kwargs):
        self.urls.append(url)
        return self.reload()

    def locator(self, selector):
        return Locator(selector)

    def evaluate(self, _script):
        return self.data


class Browser:
    def __init__(self, pages):
        self.pages = list(pages)
        self.created = []
        self.live_pages = 0

    def new_page(self):
        if self.live_pages:
            raise AssertionError("Previous quote page was not released")
        page = self.pages[min(len(self.created), len(self.pages) - 1)]
        self.created.append(page)
        self.live_pages += 1
        page.on_close = lambda: setattr(self, "live_pages", self.live_pages - 1)
        return page

    def close(self):
        pass


def quote_data(
    symbol: str, source_time: str = "29 ก.ย. 2569 09:30:00", market_status: str = "Open1",
) -> dict:
    return {"price_text": "350.50", "volume_text": "1,234.5", "time_text": source_time,
            "market_status": market_status, "price_count": 1, "time_count": 1,
            "challenge": False, "blocked": False}


def adapter_with_page(page: Page, symbol: str = "ADVANC", *, now: datetime | None = None) -> SettradeBrowserAdapter:
    adapter = SettradeBrowserAdapter(clock=lambda: now or datetime(2026, 9, 29, 2, 31, tzinfo=UTC))
    adapter._browser = Browser([page])
    return adapter


def adapter_with_pages(pages: dict[str, Page], *, now: datetime | None = None) -> SettradeBrowserAdapter:
    adapter = SettradeBrowserAdapter(clock=lambda: now or datetime(2026, 9, 29, 2, 31, tzinfo=UTC))
    adapter._browser = Browser(pages.values())
    return adapter


class SettradeBrowserTests(unittest.TestCase):
    def test_each_page_is_released_between_symbols_and_cycles(self):
        symbols = ("ADVANC", "KBANK", "BBL", "KTB", "SCB", "TRUE", "TTB")
        pages = [Page(quote_data(symbol)) for symbol in symbols * 2]
        adapter = adapter_with_page(pages[0])
        adapter._browser = browser = Browser(pages)
        for _ in range(2):
            self.assertEqual(set(adapter.fetch_batch(symbols).observations), set(symbols))
            self.assertEqual(browser.live_pages, 0)
        self.assertEqual(len(browser.created), 14)
        self.assertTrue(all(page.close_count == 1 for page in pages))
        self.assertTrue(all(page.timeout_ms == adapter.timeout_ms for page in pages))
        self.assertEqual([page.urls for page in pages], [[BASE_URL.format(symbol)] for symbol in symbols * 2])

    def test_error_paths_release_pages_and_preserve_latched_circuit(self):
        for status, category, attempts in ((429, "blocked", 1), (404, "malformed", 1), (503, "transient", 2)):
            with self.subTest(status=status):
                page = Page(quote_data("ADVANC"), statuses=(status,))
                adapter = adapter_with_page(page)
                browser = adapter._browser
                adapter.fetch_batch(("ADVANC",))
                self.assertEqual(adapter.last_symbol_errors["ADVANC"]["category"], category)
                self.assertEqual(page.close_count, attempts)
                self.assertEqual(browser.live_pages, 0)
                if category != "transient":
                    adapter.close()
                    with self.assertRaises(SourceError):
                        adapter.fetch_batch(("ADVANC",))
                    self.assertEqual(len(browser.created), attempts)

    def test_navigation_failure_releases_both_bounded_attempts(self):
        page = Page(quote_data("ADVANC"))
        def fail(*_args, **_kwargs):
            raise RuntimeError("fixture navigation failure")
        page.goto = fail
        adapter = adapter_with_page(page)
        adapter.fetch_batch(("ADVANC",))
        self.assertEqual(page.close_count, 2)
        self.assertEqual(adapter._browser.live_pages, 0)
        self.assertEqual(adapter.last_symbol_errors["ADVANC"]["category"], "transient")

    def test_cleanup_failure_stops_before_another_page_can_open(self):
        page = Page(quote_data("ADVANC"))
        def fail():
            raise RuntimeError("fixture page cleanup failure")
        page.close = fail
        adapter = adapter_with_page(page)
        with self.assertRaises(RuntimeError):
            adapter.fetch_batch(("ADVANC", "KBANK"))
        self.assertEqual(len(adapter._browser.created), 1)

    def test_emits_provider_neutral_snapshot_with_page_time(self):
        adapter = adapter_with_page(Page(quote_data("ADVANC")))
        batch = adapter.fetch_batch(("ADVANC",))
        quote = batch.observations["ADVANC"]
        self.assertEqual(batch.source_id, "settrade_web")
        self.assertEqual(quote.provenance, "settrade_web")
        self.assertIs(quote.kind, DataKind.QUOTE_SNAPSHOT)
        self.assertEqual(quote.source_data_time, datetime(2026, 9, 29, 2, 30, tzinfo=UTC))
        self.assertEqual(quote.price, 350.5)
        self.assertEqual(quote.source_volume, 1234.5)  # displayed units remain unscaled

    def test_response_hash_is_stable_for_identical_observations(self):
        first = adapter_with_page(Page(quote_data("ADVANC"))).fetch_batch(("ADVANC",))
        second = adapter_with_page(Page(quote_data("ADVANC"))).fetch_batch(("ADVANC",))
        self.assertEqual(first.response_hash, second.response_hash)

    def test_block_opens_latched_circuit_without_retry(self):
        page = Page(quote_data("ADVANC"), statuses=(429,))
        adapter = adapter_with_page(page)
        batch = adapter.fetch_batch(("ADVANC",))
        self.assertEqual(batch.observations, {})
        self.assertEqual(adapter.circuit_reason, "blocked")
        self.assertEqual(adapter.last_symbol_errors["ADVANC"]["category"], "blocked")
        self.assertEqual(page.reload_count, 1)
        with self.assertRaises(SourceError) as caught:
            adapter.fetch_batch(("ADVANC",))
        self.assertEqual(caught.exception.category, "circuit_open")
        self.assertEqual(page.reload_count, 1)

    def test_transient_http_error_has_one_bounded_retry(self):
        page = Page(quote_data("ADVANC"), statuses=(503, 503))
        adapter = adapter_with_page(page)
        batch = adapter.fetch_batch(("ADVANC",))
        self.assertEqual(batch.observations, {})
        self.assertEqual(adapter.last_symbol_errors["ADVANC"]["category"], "transient")
        self.assertIsNone(adapter.circuit_reason)
        self.assertEqual(page.reload_count, 2)

    def test_malformed_quote_opens_circuit_without_retry(self):
        data = quote_data("ADVANC")
        data["price_count"] = 2
        page = Page(data)
        adapter = adapter_with_page(page)
        batch = adapter.fetch_batch(("ADVANC",))
        self.assertEqual(batch.observations, {})
        self.assertEqual(adapter.circuit_reason, "malformed")
        self.assertEqual(adapter.last_symbol_errors["ADVANC"]["category"], "malformed")
        self.assertEqual(page.reload_count, 1)

    def test_fresh_closed_and_preopen_statuses_are_excluded_at_session_edges(self):
        cases = (
            ("09:30", "29 ก.ย. 2569 09:30:00", "Closed"),
            ("13:30", "29 ก.ย. 2569 13:30:00", "PreOpen"),
        )
        for local_time, source_time, status in cases:
            with self.subTest(local_time=local_time, market_status=status):
                hour, minute = map(int, local_time.split(":"))
                now = datetime(2026, 9, 29, hour - 7, minute, tzinfo=UTC)
                adapter = adapter_with_page(Page(quote_data("ADVANC", source_time, status)), now=now)
                batch = adapter.fetch_batch(("ADVANC",))
                self.assertEqual(batch.observations, {})
                self.assertEqual(adapter.last_symbol_errors["ADVANC"]["category"], "inactive")
                self.assertIsNone(adapter.circuit_reason)

    def test_old_quote_after_continuous_open_is_stale_without_canonical_observation(self):
        after_open = datetime(2026, 9, 29, 3, 0, tzinfo=UTC)  # 10:00 Bangkok
        adapter = adapter_with_page(
            Page(quote_data("ADVANC", "28 ก.ย. 2569 16:30:00")), now=after_open,
        )
        batch = adapter.fetch_batch(("ADVANC",))
        self.assertEqual(batch.observations, {})
        self.assertEqual(adapter.last_symbol_errors["ADVANC"]["category"], "stale")
        self.assertIsNone(adapter.circuit_reason)

    def test_open2_status_is_accepted_without_fixed_afternoon_start_assumption(self):
        now = datetime(2026, 9, 29, 7, 16, tzinfo=UTC)  # 14:16 Bangkok
        adapter = adapter_with_page(
            Page(quote_data("ADVANC", "29 ก.ย. 2569 14:15:00", "Open2")), now=now,
        )
        batch = adapter.fetch_batch(("ADVANC",))
        self.assertEqual(set(batch.observations), {"ADVANC"})
        self.assertIsNone(adapter.circuit_reason)

    def test_fresh_off_grid_source_time_is_rejected(self):
        now = datetime(2026, 9, 29, 3, 5, tzinfo=UTC)  # 10:05 Bangkok
        adapter = adapter_with_page(
            Page(quote_data("ADVANC", "29 ก.ย. 2569 10:04:30")), now=now,
        )
        batch = adapter.fetch_batch(("ADVANC",))
        self.assertEqual(batch.observations, {})
        self.assertEqual(adapter.last_symbol_errors["ADVANC"]["category"], "malformed")
        self.assertEqual(adapter.circuit_reason, "malformed")

    def test_partial_batch_keeps_good_quote_and_stops_at_block(self):
        pages = {
            "ADVANC": Page(quote_data("ADVANC")),
            "KBANK": Page(quote_data("KBANK"), statuses=(429,)),
            "BBL": Page(quote_data("BBL")),
        }
        adapter = adapter_with_pages(pages)
        batch = adapter.fetch_batch(("ADVANC", "KBANK", "BBL"))
        self.assertEqual(set(batch.observations), {"ADVANC"})
        self.assertEqual(adapter.circuit_reason, "blocked")
        self.assertEqual(pages["ADVANC"].reload_count, 1)
        self.assertEqual(pages["KBANK"].reload_count, 1)
        self.assertEqual(pages["BBL"].reload_count, 0)


if __name__ == "__main__":
    unittest.main()
