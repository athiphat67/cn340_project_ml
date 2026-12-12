"""Ex-dividend (XD) ledger read from SET's public Rights & Benefits pages.

Each check reads the whole visible list for ADVANC and KBANK and is appended to a
local JSONL file with its real check time; earlier checks are never changed.
``records`` turns the latest admissible check into Task 3 snapshot rows.

Run with the browser environment: ``python -m src.live_fetcher.market_data.set_xd_ledger``
prints one check as JSON and writes nothing.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[3]
LEDGER_PATH = ROOT / "outputs/xd_ledger/checks.jsonl"
COLLECTOR_PYTHON = Path(os.environ.get("CN340_SET_PYTHON") or ROOT / ".venv-collector/bin/python")
SYMBOLS = ("ADVANC", "KBANK")
PAGE_URL = "https://www.set.or.th/en/market/product/stock/quote/{symbol}/rights-benefits"
PAGE_TIMEOUT_MS = 20_000
# Owner decision 2026-12-12: one check covers targets up to 7 days ahead, and any earlier target.
VALID_DAYS_AHEAD = 7
THAI = ZoneInfo("Asia/Bangkok")


def parse_items(items: list[str]) -> list[dict[str, Any]]:
    """Cash dividends from the page's list items; anything unclear rejects the whole check."""
    events = []
    for item in items:
        lines = [line.strip() for line in item.splitlines() if line.strip()]
        if len(lines) < 2 or lines[1] != "XD":
            continue
        xd_date = datetime.strptime(lines[0], "%d %b %Y").date()
        amount = re.fullmatch(r"([\d,]+(?:\.\d+)?) Baht", lines[3]) if len(lines) >= 4 else None
        if lines[2:3] != ["Cash Dividend"] or amount is None:
            raise ValueError(f"unsupported XD entry: {' | '.join(lines)[:120]}")
        events.append({"xd_date": xd_date.isoformat(), "dividend_thb": float(amount[1].replace(",", ""))})
    # Both companies have paid for years, so an empty list means the page did not load.
    if not events:
        raise ValueError("SET rights page showed no XD history")
    return events


def read_pages() -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    events = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            for symbol in SYMBOLS:
                page = browser.new_page(locale="en-US")
                response = page.goto(PAGE_URL.format(symbol=symbol), wait_until="domcontentloaded",
                                     timeout=PAGE_TIMEOUT_MS)
                if response is not None and response.status >= 400:
                    raise RuntimeError(f"SET rights page returned HTTP {response.status}")
                rows = page.locator(".accordion-button:visible").filter(has_text=re.compile(r"\d{4}\s*XD"))
                rows.first.wait_for(state="visible", timeout=PAGE_TIMEOUT_MS)
                items = page.locator(".accordion-button:visible").all_inner_texts()
                events.extend({"symbol": symbol, **event} for event in parse_items(items))
                page.close()
        finally:
            browser.close()
    return {"version": 1, "source": "SET_RIGHTS_BENEFITS", "symbols": list(SYMBOLS),
            "page_urls": [PAGE_URL.format(symbol=symbol) for symbol in SYMBOLS],
            "checked_at": datetime.now(THAI).isoformat(), "events": events}


def _valid(check: Any) -> bool:
    try:
        datetime.fromisoformat(check["checked_at"]).astimezone(THAI)
        return (check["version"] == 1 and check["source"] == "SET_RIGHTS_BENEFITS"
                and set(SYMBOLS) == set(check["symbols"]) == {event["symbol"] for event in check["events"]}
                and all(date.fromisoformat(event["xd_date"]) and math.isfinite(event["dividend_thb"])
                        and event["dividend_thb"] > 0 for event in check["events"]))
    except (KeyError, TypeError, ValueError):
        return False


def load_checks(path: Path | None = None) -> list[dict[str, Any]]:
    path = path or LEDGER_PATH
    if not path.is_file():
        return []
    checks = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            check = json.loads(line)
        except json.JSONDecodeError:
            continue  # a half-written line must not hide the other checks
        if _valid(check):
            checks.append(check)
    return checks


def refresh(now: datetime | None = None, *, path: Path | None = None, reader=None) -> dict[str, Any]:
    """Append one check per Bangkok day."""
    path = path or LEDGER_PATH
    today = (now or datetime.now(THAI)).astimezone(THAI).date()
    checks = load_checks(path)
    if checks and datetime.fromisoformat(checks[-1]["checked_at"]).astimezone(THAI).date() == today:
        return {"skipped": "checked_today", "checked_at": checks[-1]["checked_at"]}
    check = (reader or _read_in_browser_environment)()
    if not _valid(check):
        raise ValueError("invalid XD check")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(check, sort_keys=True) + "\n")
    return {"checked_at": check["checked_at"], "events": len(check["events"]),
            "latest_xd": {symbol: max(event["xd_date"] for event in check["events"] if event["symbol"] == symbol)
                          for symbol in SYMBOLS}}


def _read_in_browser_environment() -> dict[str, Any]:
    """Playwright lives in the collector environment, as for the official daily close."""
    result = subprocess.run([str(COLLECTOR_PYTHON), "-m", "src.live_fetcher.market_data.set_xd_ledger"],
                            cwd=ROOT, capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise RuntimeError("SET rights page read failed: " + (result.stderr.strip().splitlines() or ["no output"])[-1][:200])
    return json.loads(result.stdout)


def _row(symbol: str, trade_date: date, event_at: datetime, received_at: datetime, field: str,
         value: float, unit: str, kind: str, content: Any) -> dict[str, Any]:
    digest = hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    # The snapshot needs event <= receipt; a check made before the target day keeps its own time.
    event = min(event_at, received_at).isoformat()
    return {"kind": "daily_references", "data_kind": "daily_reference", "symbol": symbol,
            "provider_symbol": symbol, "source": "local_xd_evidence", "interval": "1d",
            "trade_date": trade_date.isoformat(), "event_start": event, "event_end": event,
            "received_at": received_at.isoformat(), "ingested_at": received_at.isoformat(),
            "timestamp_convention": "reference_event", "price_basis": "raw", "fields": {field: value},
            "units": {field: unit}, "content_hash": digest, "revision_id": f"set-rights-benefits:{digest}",
            "revision_no": 0, "complete": True, "session": "evidence", "quality": "healthy",
            "reference_kind": kind, "is_imputed": False}


def records(symbols, date_range, received_by: datetime, *, path: Path | None = None) -> list[dict[str, Any]]:
    """Ledger-complete and dividend rows for ``date_range`` from the latest check known by ``received_by``."""
    start, target = date_range
    if not set(symbols) <= set(SYMBOLS):
        return []
    eligible = []
    for check in load_checks(path):
        checked_at = datetime.fromisoformat(check["checked_at"]).astimezone(THAI)
        if checked_at <= received_by and target <= checked_at.date() + timedelta(days=VALID_DAYS_AHEAD):
            eligible.append((checked_at, check))
    if not eligible:
        return []
    checked_at, check = max(eligible, key=lambda item: item[0])
    target_start = datetime.combine(target, time.min, tzinfo=THAI)
    rows = [_row(symbol, target, target_start, checked_at, "complete_through_target", 1.0, "evidence_flag",
                 "xd_ledger_complete", check) for symbol in symbols]
    for event in check["events"]:
        xd_date = date.fromisoformat(event["xd_date"])
        if event["symbol"] in symbols and start <= xd_date <= target:
            # SET's page has no announcement time. 17:00 on the day before is the Task 3 package's own default.
            known_at = datetime.combine(xd_date - timedelta(days=1), time(17), tzinfo=THAI)
            rows.append(_row(event["symbol"], xd_date, known_at, checked_at, "dividend_thb",
                             event["dividend_thb"], "THB/share", "xd_dividend", event))
    return rows


if __name__ == "__main__":
    print(json.dumps(read_pages()))
