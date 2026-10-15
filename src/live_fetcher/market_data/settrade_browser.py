"""Read Settrade quote pages into the provider-neutral observation contract."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import hashlib
import json
import math
import re
import time
from typing import Any, Callable
from zoneinfo import ZoneInfo

from .. import SYMBOLS
from .contracts import DataKind
from .source_adapters import SourceBatch, SourceError, SourceObservation

SOURCE_ID = "settrade_web"
BASE_URL = "https://www.settrade.com/th/equities/quote/{}/overview"
PRICE_SELECTOR = ".col-12.col-md-4.title-font-family .content-lazy .h1.mb-0"
TIME_SELECTOR = ".chart-price-lasted2 span.fs-10px.fs-md-12px.fw-500"
PAGE_TIMEOUT_MS = 20_000
MAX_ATTEMPTS = 2
MAX_CONSECUTIVE_TRANSIENT_FAILURES = 3
MAX_SOURCE_AGE = timedelta(minutes=5)
ACTIVE_MARKET_STATUSES = {"Open1", "Open2"}
INACTIVE_MARKET_STATUSES = {"Closed", "PreOpen"}
THAI_TIMEZONE = ZoneInfo("Asia/Bangkok")
MONTHS = {
    "ม.ค.": 1, "ก.พ.": 2, "มี.ค.": 3, "เม.ย.": 4, "พ.ค.": 5, "มิ.ย.": 6,
    "ก.ค.": 7, "ส.ค.": 8, "ก.ย.": 9, "ต.ค.": 10, "พ.ย.": 11, "ธ.ค.": 12,
}
READ_QUOTE_JS = r"""() => {
  const priceSelector = '.col-12.col-md-4.title-font-family .content-lazy .h1.mb-0';
  const timeSelector = '.chart-price-lasted2 span.fs-10px.fs-md-12px.fw-500';
  const prices = document.querySelectorAll(priceSelector);
  const times = document.querySelectorAll(timeSelector);
  const volume = [...document.querySelectorAll('.fs-26px')]
    .find(e => e.parentElement?.innerText.includes('ปริมาณการซื้อขาย'));
    const body = document.body?.innerText || '';
  const marketStatus = body.match(/สถานะ(?:การซื้อขาย)?\s*:?\s*(Open1|Open2|PreOpen|Closed)/i)?.[1] || null;
  return {
    price_text: prices.length === 1 ? prices[0].innerText.trim() : null,
    time_text: times.length === 1 ? times[0].innerText.trim() : null,
    volume_text: volume?.innerText.trim() || null,
    market_status: marketStatus,
    price_count: prices.length,
    time_count: times.length,
    challenge: /cloudflare|cf-challenge|verify you are human|checking your browser|captcha/i.test(body),
    blocked: /access denied|forbidden|too many requests|rate limit|http.?403|http.?429/i.test(body),
  };
}"""


def _parse_number(value: object) -> float | None:
    if value is None:
        return None
    try:
        parsed = float(str(value).replace(",", "").strip())
    except (ValueError, TypeError):
        return None
    return parsed if math.isfinite(parsed) else None


def _parse_source_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    match = re.search(r"(\d{1,2})\s+([^\s]+)\s+(\d{4})\s+(\d{2}:\d{2}:\d{2})", value)
    if not match or match[2] not in MONTHS:
        return None
    day, month, year, clock = match.groups()
    try:
        parsed = datetime(int(year) - 543, MONTHS[month], int(day), *map(int, clock.split(":")), tzinfo=THAI_TIMEZONE)
    except ValueError:
        return None
    return parsed.astimezone(UTC)


def _blocked_status(status: int | None, data: dict[str, Any] | None = None) -> str | None:
    if status in {403, 429}:
        return "blocked"
    if data and data.get("challenge"):
        return "blocked"
    if data and data.get("blocked"):
        return "blocked"
    return None


class SettradeBrowserAdapter:
    """Persistent Chromium pages with bounded retry and a latched block circuit."""

    source_id = SOURCE_ID

    def __init__(
        self, *, headless: bool = True, timeout_ms: int = PAGE_TIMEOUT_MS,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.headless = headless
        self.timeout_ms = timeout_ms
        self._clock = clock
        self._playwright = None
        self._browser = None
        self._pages: dict[str, Any] = {}
        self._loaded_symbols: set[str] = set()
        self._failure_streak = 0
        self._circuit_reason: str | None = None
        self.last_symbol_errors: dict[str, dict[str, str]] = {}

    @property
    def circuit_reason(self) -> str | None:
        return self._circuit_reason

    def _validate_source_time(self, symbol: str, source_time: datetime) -> None:
        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("adapter clock must return a timezone-aware datetime")
        age = now.astimezone(UTC) - source_time
        if age < timedelta(0) or age > MAX_SOURCE_AGE:
            raise SourceError(f"Settrade quote is stale for {symbol}", category="stale")
        if source_time.second != 0 or source_time.microsecond != 0:
            raise SourceError(f"Settrade source time is off the minute grid for {symbol}", category="malformed")

    def _ensure_browser(self) -> None:
        if self._browser is not None:
            return
        try:
            from playwright.sync_api import sync_playwright
            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(headless=self.headless)
        except Exception as exc:
            self.close()
            raise SourceError(f"Settrade Chromium startup failed ({type(exc).__name__})", category="transient") from exc

    def _page(self, symbol: str):
        page = self._pages.get(symbol)
        if page is None:
            page = self._browser.new_page()
            page.set_default_timeout(self.timeout_ms)
            self._pages[symbol] = page
        return page

    @staticmethod
    def _page_block(page, status: int | None) -> bool:
        if status in {403, 429}:
            return True
        try:
            body = page.locator("body").inner_text(timeout=1_000)
        except Exception:
            return False
        return bool(re.search(
            r"cloudflare|cf-challenge|verify you are human|checking your browser|captcha|"
            r"access denied|forbidden|too many requests|rate limit|http.?403|http.?429", body, re.I,
        ))

    def _read_symbol(self, symbol: str) -> SourceObservation:
        page = self._page(symbol)
        try:
            response = (
                page.goto(BASE_URL.format(symbol), wait_until="domcontentloaded", timeout=self.timeout_ms)
                if symbol not in self._loaded_symbols else
                page.reload(wait_until="domcontentloaded", timeout=self.timeout_ms)
            )
            self._loaded_symbols.add(symbol)
        except Exception as exc:
            if self._page_block(page, None):
                raise SourceError(f"Settrade challenge detected for {symbol}", category="blocked") from exc
            raise SourceError(f"Settrade navigation failed for {symbol} ({type(exc).__name__})", category="transient") from exc
        status = response.status if response else None
        if status is not None and 500 <= status < 600:
            raise SourceError(f"Settrade returned HTTP {status} for {symbol}", category="transient")
        if status is not None and 400 <= status < 500 and status not in {403, 429}:
            raise SourceError(f"Settrade returned HTTP {status} for {symbol}", category="malformed")
        if status in {403, 429} or self._page_block(page, status):
            raise SourceError(f"Settrade blocked quote page for {symbol}", category="blocked")
        try:
            page.locator(PRICE_SELECTOR).wait_for(state="visible")
            page.locator(TIME_SELECTOR).wait_for(state="visible")
            data = page.evaluate(READ_QUOTE_JS)
        except Exception as exc:
            if self._page_block(page, status):
                raise SourceError(f"Settrade challenge detected for {symbol}", category="blocked") from exc
            raise SourceError(f"Settrade page read failed for {symbol} ({type(exc).__name__})", category="transient") from exc
        if _blocked_status(status, data):
            raise SourceError(f"Settrade blocked quote page for {symbol}", category="blocked")
        market_status = data.get("market_status")
        if market_status in INACTIVE_MARKET_STATUSES:
            raise SourceError(f"Settrade market is {market_status} for {symbol}", category="inactive")
        if market_status not in ACTIVE_MARKET_STATUSES:
            raise SourceError(f"Settrade market status missing or unknown for {symbol}", category="malformed")
        if data.get("price_count") != 1 or data.get("time_count") != 1:
            raise SourceError(f"Settrade quote selector mismatch for {symbol}", category="malformed")
        price = _parse_number(data.get("price_text"))
        volume = _parse_number(data.get("volume_text"))
        source_time = _parse_source_time(data.get("time_text"))
        if price is None or price <= 0 or volume is None or volume < 0 or source_time is None:
            raise SourceError(f"Settrade quote fields invalid for {symbol}", category="malformed")
        self._validate_source_time(symbol, source_time)
        observation = SourceObservation(
            provenance=SOURCE_ID, kind=DataKind.QUOTE_SNAPSHOT, source_data_time=source_time,
            symbol=symbol, source_symbol=symbol, price=price, source_volume=volume,
        )
        return observation

    def fetch_batch(self, symbols: tuple[str, ...]) -> SourceBatch:
        if not symbols or len(set(symbols)) != len(symbols) or any(symbol not in SYMBOLS for symbol in symbols):
            raise ValueError("Settrade symbols must be unique members of the configured symbol set")
        if self._circuit_reason:
            raise SourceError(f"Settrade circuit is open: {self._circuit_reason}", category="circuit_open")
        request_time = self._clock().astimezone(UTC)
        batch_started = time.perf_counter()
        observations: dict[str, SourceObservation] = {}
        self.last_symbol_errors = {}
        try:
            self._ensure_browser()
            for symbol in symbols:
                last_error: SourceError | None = None
                for _attempt in range(MAX_ATTEMPTS):
                    try:
                        observation = self._read_symbol(symbol)
                        observations[symbol] = observation
                        last_error = None
                        break
                    except SourceError as error:
                        last_error = error
                        if error.category != "transient":
                            break
                if last_error is not None:
                    self.last_symbol_errors[symbol] = {
                        "category": last_error.category,
                        "message": str(last_error),
                    }
                    if last_error.category == "blocked":
                        self._circuit_reason = "blocked"
                        break
                    elif last_error.category == "malformed":
                        self._circuit_reason = "malformed"
                        break
                    elif last_error.category in {"inactive", "stale"}:
                        continue
                    else:
                        # Keep other symbols' usable reads; a batch-level streak opens the circuit.
                        continue
            if self.last_symbol_errors and any(
                error["category"] == "transient" for error in self.last_symbol_errors.values()
            ):
                self._failure_streak += 1
                if self._failure_streak >= MAX_CONSECUTIVE_TRANSIENT_FAILURES:
                    self._circuit_reason = "circuit_open"
            elif not self.last_symbol_errors:
                self._failure_streak = 0
        except SourceError:
            raise
        received_time = self._clock().astimezone(UTC)
        normalized = [
            [symbol, quote.source_data_time.isoformat(), quote.price, quote.source_volume]
            for symbol, quote in sorted(observations.items())
        ]
        response_hash = hashlib.sha256(
            json.dumps(normalized, separators=(",", ":"), ensure_ascii=True).encode("ascii")
        ).hexdigest()
        return SourceBatch(
            source_id=SOURCE_ID, request_time=request_time, received_time=received_time,
            latency_ms=round((time.perf_counter() - batch_started) * 1000), response_hash=response_hash,
            source_data_time=max(
                (quote.source_data_time for quote in observations.values()), default=request_time,
            ),
            observations=observations,
        )

    def close(self) -> None:
        browser, playwright = self._browser, self._playwright
        self._browser = self._playwright = None
        self._pages.clear()
        self._loaded_symbols.clear()
        try:
            if browser is not None:
                browser.close()
        finally:
            if playwright is not None:
                playwright.stop()

    def __enter__(self) -> "SettradeBrowserAdapter":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()
