"""Read recent official SET daily OHLC from the public history page."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
import hashlib
import math
import re
from typing import Any, Callable
from zoneinfo import ZoneInfo


SOURCE = "set_web_daily"
SYMBOLS = ("ADVANC", "KBANK")
PAGE_URL = "https://www.set.or.th/en/market/product/stock/quote/{symbol}/historical-trading"
PAGE_TIMEOUT_MS = 20_000
MAX_CALENDAR_DAYS = 31
THAI_TIMEZONE = ZoneInfo("Asia/Bangkok")
THAI_MONTHS = {
    "ม.ค.": 1, "ก.พ.": 2, "มี.ค.": 3, "เม.ย.": 4, "พ.ค.": 5, "มิ.ย.": 6,
    "ก.ค.": 7, "ส.ค.": 8, "ก.ย.": 9, "ต.ค.": 10, "พ.ย.": 11, "ธ.ค.": 12,
}
ENGLISH_MONTHS = {
    name.lower(): number for number, names in enumerate((
        ("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"),
        ("may",), ("jun", "june"), ("jul", "july"), ("aug", "august"),
        ("sep", "september"), ("oct", "october"), ("nov", "november"),
        ("dec", "december"),
    ), start=1) for name in names
}
BrowserFactory = Callable[..., Any]


def _validate_request(symbol: str, start_date: date, end_date: date) -> None:
    if symbol not in SYMBOLS:
        raise ValueError("symbol must be ADVANC or KBANK")
    if start_date > end_date or (end_date - start_date).days >= MAX_CALENDAR_DAYS:
        raise ValueError("date range must be at most 31 calendar days, inclusive")


def _parse_date(value: object) -> date:
    text = str(value or "").strip()
    iso = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if iso:
        year, month, day = map(int, iso.groups())
        if year > 2400:
            year -= 543
        return date(year, month, day)
    numeric = re.fullmatch(r"(\d{1,2})[/. -](\d{1,2})[/. -](\d{4})", text)
    if numeric:
        day, month, year = map(int, numeric.groups())
        if year > 2400:
            year -= 543
        return date(year, month, day)
    english = re.fullmatch(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", text)
    if english:
        day, month_name, year = english.groups()
        month = ENGLISH_MONTHS.get(month_name.lower())
        year = int(year)
        if year > 2400:
            year -= 543
        if month:
            return date(year, month, int(day))
    english_month_first = re.fullmatch(r"([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})", text)
    if english_month_first:
        month_name, day, year = english_month_first.groups()
        month = ENGLISH_MONTHS.get(month_name.lower())
        year = int(year)
        if year > 2400:
            year -= 543
        if month:
            return date(year, month, int(day))
    thai = re.fullmatch(r"(\d{1,2})\s+([^\s]+)\s+(\d{4})", text)
    if thai and thai[2] in THAI_MONTHS:
        year = int(thai[3])
        if year > 2400:
            year -= 543
        return date(year, THAI_MONTHS[thai[2]], int(thai[1]))
    raise ValueError("SET history table contains an unrecognized trade date")


def _number(value: object, field: str, *, positive: bool = False) -> float:
    text = str(value or "").strip().replace(",", "")
    if text in {"", "-", "—", "–"}:
        raise ValueError(f"SET history {field} is missing")
    try:
        number = float(text)
    except ValueError as error:
        raise ValueError(f"SET history {field} is not numeric") from error
    if not math.isfinite(number) or (number <= 0 if positive else number < 0):
        raise ValueError(f"SET history {field} is outside its valid range")
    return number


def _column_map(header: list[str]) -> dict[str, int] | None:
    normalized = [re.sub(r"[^a-z]", "", value.lower()) for value in header]
    aliases = {
        "trade_date": {"date", "tradedate", "tradingdate"},
        "open": {"open", "openprice"},
        "high": {"high", "highprice"},
        "low": {"low", "lowprice"},
        "close": {"close", "closed", "closeprice", "closedprice"},
        "volume": {"volume", "totalvolume", "tradingvolume", "volumeshares"},
    }
    found = {}
    for field, options in aliases.items():
        index = next((i for i, value in enumerate(normalized) if value in options), None)
        if index is None:
            return None
        found[field] = index
    return found


def validate_visible_tables(
    tables: list[list[list[str]]], *, symbol: str, start_date: date, end_date: date,
    retrieved_at: datetime | None = None, page_size: int | None = None,
    expected_latest_date: date | None = None,
) -> list[dict[str, Any]]:
    """Extract bounded rows from the rendered public history table, never hidden data."""
    _validate_request(symbol, start_date, end_date)
    if not isinstance(tables, list):
        raise ValueError("SET history page did not expose visible tables")
    table = next((candidate for candidate in tables if candidate and _column_map(candidate[0])), None)
    if table is None:
        raise ValueError("SET history page has no visible OHLC table")
    columns = _column_map(table[0])
    assert columns is not None
    digest = hashlib.sha256("\n".join("\t".join(row) for row in table).encode("utf-8")).hexdigest()
    fetched = retrieved_at or datetime.now(UTC)
    if fetched.tzinfo is None or fetched.utcoffset() is None:
        raise ValueError("retrieved_at must be timezone-aware")
    rows = []
    seen: set[date] = set()
    for cells in table[1:]:
        if len(cells) <= max(columns.values()):
            continue
        date_value = cells[columns["trade_date"]].strip()
        if not date_value:
            continue
        trade_date = _parse_date(date_value)
        if not start_date <= trade_date <= end_date:
            continue
        if trade_date in seen:
            raise ValueError("SET history table contains duplicate trade dates")
        seen.add(trade_date)
        open_price = _number(cells[columns["open"]], "open", positive=True)
        high = _number(cells[columns["high"]], "high", positive=True)
        low = _number(cells[columns["low"]], "low", positive=True)
        close = _number(cells[columns["close"]], "close", positive=True)
        volume = _number(cells[columns["volume"]], "volume")
        if high < max(open_price, close, low) or low > min(open_price, close, high):
            raise ValueError("SET history OHLC values are inconsistent")
        rows.append({
            "source": SOURCE,
            "symbol": symbol,
            "source_symbol": symbol,
            "market": "SET",
            "currency": "THB",
            "interval": "1d",
            "trade_date": trade_date.isoformat(),
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "price_basis": "as_published",
            "retrieved_at": fetched.astimezone(UTC).isoformat(),
            "raw_sha256": digest,
        })
    if not rows:
        raise ValueError("SET history page has no rows in the requested date range")
    if expected_latest_date is not None:
        if not start_date <= expected_latest_date <= end_date:
            raise ValueError("expected latest SET date must be inside the requested range")
        newest = max(date.fromisoformat(row["trade_date"]) for row in rows)
        if newest < expected_latest_date:
            raise ValueError(
                f"partial coverage: newest visible SET row is {newest.isoformat()}, "
                f"before expected latest trading date {expected_latest_date.isoformat()}"
            )
    if page_size is not None:
        page_dates = []
        for cells in table[1:]:
            if len(cells) <= max(columns.values()) or not cells[columns["trade_date"]].strip():
                continue
            page_dates.append(_parse_date(cells[columns["trade_date"]]))
        if len(page_dates) < page_size:
            raise ValueError(
                f"partial coverage: SET history page shows {len(page_dates)} rows; "
                f"expected {page_size} to verify the requested window"
            )
        oldest = min(page_dates)
        if oldest > start_date:
            raise ValueError(
                f"partial coverage: oldest visible SET row is {oldest.isoformat()}, "
                f"after requested start {start_date.isoformat()}"
            )
    return sorted(rows, key=lambda row: row["trade_date"])


def _visible_table_rows(page) -> list[list[list[str]]]:
    return page.locator("table").evaluate_all(r"""tables => tables
      .filter(table => {
        const style = getComputedStyle(table), rect = table.getBoundingClientRect();
        return style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0;
      })
      .map(table => [...table.querySelectorAll('tr')]
        .map(row => [...row.querySelectorAll('th,td')].map(cell => (cell.innerText || '').trim()))
        .filter(row => row.length));""")


def fetch_public_history(
    symbol: str, start_date: date, end_date: date, *,
    browser_factory: BrowserFactory | None = None,
    retrieved_at: datetime | None = None,
    expected_latest_date: date | None = None,
) -> list[dict[str, Any]]:
    """Read one visible table page from SET's public historical-trading page."""
    _validate_request(symbol, start_date, end_date)
    if browser_factory is None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as error:
            raise RuntimeError("Install the existing browser dependency from requirements_browser.txt") from error
        playwright = sync_playwright().start()
        try:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page(locale="en-US")
                return _fetch_page(page, symbol, start_date, end_date, retrieved_at, expected_latest_date)
            finally:
                browser.close()
        finally:
            playwright.stop()
    page = browser_factory()
    return _fetch_page(page, symbol, start_date, end_date, retrieved_at, expected_latest_date)


def _fetch_page(page, symbol: str, start_date: date, end_date: date,
                retrieved_at: datetime | None, expected_latest_date: date | None = None) -> list[dict[str, Any]]:
    response = page.goto(PAGE_URL.format(symbol=symbol), wait_until="domcontentloaded", timeout=PAGE_TIMEOUT_MS)
    status = response.status if response is not None else None
    if status in {403, 429}:
        raise RuntimeError(f"SET public history page blocked the request (HTTP {status})")
    if status is not None and status >= 400:
        raise RuntimeError(f"SET public history page returned HTTP {status}")
    # SET renders a zero-size placeholder table before its hydrated data table.
    # Waiting on the first `table` can therefore time out while the real table is visible.
    visible_tables = page.locator("table:visible")
    visible_tables.first.wait_for(state="visible", timeout=PAGE_TIMEOUT_MS)
    # A fresh page can show an empty placeholder plus this link. The hydrated
    # six-month table (and its pagination control) appears only after it is clicked.
    try:
        back_to_six_months = page.get_by_text("Back to 6 months", exact=True)
        if back_to_six_months.count():
            back_to_six_months.first.click(timeout=PAGE_TIMEOUT_MS)
    except Exception as error:
        raise RuntimeError("SET history page could not open the six-month history table") from error
    page_size_control = page.locator(".set-pagination .multiselect:visible").first
    try:
        page_size_control.wait_for(state="visible", timeout=PAGE_TIMEOUT_MS)
        selected = page.locator(".set-pagination .multiselect__single:visible").first.inner_text(
            timeout=PAGE_TIMEOUT_MS
        ).strip()
        if selected != "50":
            page_size_control.click(timeout=PAGE_TIMEOUT_MS)
            fifty = page_size_control.locator(".multiselect__content-wrapper li").filter(
                has_text=re.compile(r"^\s*50\s*$")
            ).first
            try:
                fifty.wait_for(state="visible", timeout=PAGE_TIMEOUT_MS)
            except Exception as error:
                raise RuntimeError("partial coverage: SET page-size menu does not offer 50 rows") from error
            fifty.click(timeout=PAGE_TIMEOUT_MS)
        page.wait_for_function(r"""() => {
          const selected = document.querySelector('.set-pagination .multiselect__single');
          if ((selected?.innerText || '').trim() !== '50') return false;
          const visible = element => {
            const style = getComputedStyle(element), rect = element.getBoundingClientRect();
            return style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0;
          };
          const table = [...document.querySelectorAll('table')].find(visible);
          if (!table) return false;
          const rows = [...table.querySelectorAll('tr')];
          const headers = rows[0] ? [...rows[0].querySelectorAll('th,td')].map(cell =>
            (cell.innerText || '').toLowerCase().replace(/[^a-z]/g, '')) : [];
          if (!['date','open','high','low','close'].every(name => headers.includes(name))) return false;
          return rows.slice(1).filter(row => {
            const cells = [...row.querySelectorAll('td')];
            return cells.length >= 7 && /\d/.test((cells[0]?.innerText || '').trim());
          }).length >= 50;
        }""", timeout=PAGE_TIMEOUT_MS)
    except RuntimeError:
        raise
    except Exception as error:
        raise RuntimeError(
            "partial coverage: SET history table did not hydrate with 50 visible rows"
        ) from error
    tables = _visible_table_rows(page)
    return validate_visible_tables(
        tables, symbol=symbol, start_date=start_date, end_date=end_date,
        retrieved_at=retrieved_at, page_size=50, expected_latest_date=expected_latest_date,
    )


def import_daily_history(
    storage: Any, symbol: str, start_date: date, end_date: date, *,
    dry_run: bool = True, browser_factory: BrowserFactory | None = None,
    retrieved_at: datetime | None = None,
) -> dict[str, Any]:
    return import_daily_histories(
        storage, [symbol], start_date, end_date, dry_run=dry_run,
        browser_factory=browser_factory, retrieved_at=retrieved_at,
    )[0]


def import_daily_histories(
    storage: Any, symbols: list[str] | tuple[str, ...], start_date: date, end_date: date, *,
    dry_run: bool = True, browser_factory: BrowserFactory | None = None,
    retrieved_at: datetime | None = None,
) -> list[dict[str, Any]]:
    """Validate every requested symbol before writing any rows to storage."""
    unique_symbols = list(dict.fromkeys(symbols))
    if not unique_symbols:
        raise ValueError("at least one symbol is required")
    rows_by_symbol = {
        symbol: fetch_public_history(
            symbol, start_date, end_date, browser_factory=browser_factory, retrieved_at=retrieved_at,
        )
        for symbol in unique_symbols
    }
    if not dry_run:
        if storage is None:
            raise ValueError("storage is required when applying a daily-history import")
        storage.upsert_daily_market_history([
            row for symbol in unique_symbols for row in rows_by_symbol[symbol]
        ])
    return [
        {
            "status": "dry_run" if dry_run else "imported",
            "source": SOURCE,
            "symbol": symbol,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "row_count": len(rows_by_symbol[symbol]),
            "preview": rows_by_symbol[symbol][:5],
        }
        for symbol in unique_symbols
    ]


def default_window(today: date | None = None) -> tuple[date, date]:
    end = today or datetime.now(THAI_TIMEZONE).date()
    return end - timedelta(days=MAX_CALENDAR_DAYS - 1), end
