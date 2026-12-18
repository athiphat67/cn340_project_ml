"""SET website intraday chart: a near-real-time tail for the delayed Yahoo bars.

The quote page on set.or.th draws today's chart from
``/api/set/stock/{symbol}/chart-quotation?period=1D``: one point per minute with
the last traded price and the official volume, about one minute behind the
market (Yahoo is about 30 minutes behind). It has no open/high/low, so a stored
bar is flat at that price. The API answers only a real browser, so the read runs
in the Playwright (collector) environment, like the XD ledger.

It also checks Yahoo once a day after the close (``daily_check``): close
agreement, day volume and minutes Yahoo lacks, written to
``outputs/set_web_check/<date>.json``. These are warnings, never a block.

Use (user decision 2026-12-14): free and for this non-commercial course project
only. SET's terms forbid passing the data on, so these rows are not shipped in the
Docker seed; each pack fetches its own. ``source_merge`` uses them only for the
minutes after the day's last primary (MT5/Yahoo) bar.

Checked live on 2026-12-14 morning against Yahoo: minute labels match Yahoo's bar
open (offset 0 was best), 72-80% of closes are equal (the rest differ by one
tick), and the median volume ratio is 0.99-1.00. Over all 8 symbols every close
was within 0.81% of Yahoo's. The check below rejects a fetch that is clearly off
that pattern; it does not demand the 90% exact matches used for Settrade.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
from typing import Any, Callable, Iterable
from zoneinfo import ZoneInfo

THAI = ZoneInfo("Asia/Bangkok")
SOURCE = "set_web_chart_1m"
ROOT = Path(__file__).resolve().parents[3]
COLLECTOR_PYTHON = Path(os.environ.get("CN340_SET_PYTHON") or ROOT / ".venv-collector/bin/python")
PAGE_URL = "https://www.set.or.th/en/market/product/stock/quote/{symbol}/price"
API_PATH = "/api/set/stock/{symbol}/chart-quotation?period=1D&accumulated=false"
PAGE_TIMEOUT_MS = 20_000
SESSIONS = ((time(10, 0), time(12, 30)), (time(14, 0), time(16, 30)))
MIN_OVERLAP = 15             # Yahoo minutes needed before the check can reject
EQUAL_THB = 0.001            # Yahoo stores float32 prices (42.9000015 for 42.90)
MIN_MATCH = 0.5              # share of equal closes (2026-12-14, 8 symbols: 0.41-0.90)
NEAR = 0.015                 # a close within 1.5% of Yahoo's counts as near
MIN_NEAR = 0.95              # share of near closes (2026-12-14: 1.00, largest gap 0.81%)
VOLUME_RATIO = (0.5, 2.0)    # median SET/Yahoo volume on minutes both traded (2026-12-14: 0.99-1.05)


def parse_points(payload: Any, day: date) -> list[tuple[datetime, float, float]]:
    """(bar open, price, volume) for every minute of ``day`` that has a price."""
    points = []
    for item in (payload or {}).get("quotations") or []:
        try:
            stamp = datetime.fromisoformat(str(item["datetime"]).replace("Z", "+00:00"))
            stamp = (stamp.replace(tzinfo=THAI) if stamp.tzinfo is None else stamp).astimezone(THAI)
            price = item.get("price")
            if price is None:
                continue
            price, volume = float(price), float(item.get("volume") or 0)
        except (KeyError, TypeError, ValueError):
            continue
        if stamp.date() == day and price > 0 and volume >= 0:
            points.append((stamp.replace(second=0, microsecond=0), price, volume))
    return sorted(points)


def _in_session(moment: datetime) -> bool:
    clock = moment.time().replace(tzinfo=None)
    return any(begin <= clock < end for begin, end in SESSIONS)


def check(points: list[tuple[datetime, float, float]], yahoo: dict[datetime, dict[str, float]]) -> dict[str, Any]:
    """Compare with Yahoo minutes of the same day; too little overlap is not a failure."""
    pairs = [(price, volume, yahoo[stamp]) for stamp, price, volume in points if stamp in yahoo]
    if len(pairs) < MIN_OVERLAP:
        return {"status": "PASS", "overlap": len(pairs), "note": "too_few_yahoo_minutes_to_compare"}
    match = sum(abs(price - y["close"]) < EQUAL_THB for price, _, y in pairs) / len(pairs)
    near = sum(abs(price - y["close"]) <= NEAR * y["close"] for price, _, y in pairs) / len(pairs)
    ratios = [volume / y["volume"] for _, volume, y in pairs if volume > 0 and y["volume"] > 0]
    ratio = statistics.median(ratios) if ratios else None
    detail = {"overlap": len(pairs), "close_match": round(match, 3), "close_near": round(near, 3),
              "volume_ratio": round(ratio, 3) if ratio is not None else None}
    if match < MIN_MATCH or near < MIN_NEAR:
        return {**detail, "status": "REJECTED", "reason": "closes_do_not_match_yahoo"}
    if ratio is not None and not VOLUME_RATIO[0] <= ratio <= VOLUME_RATIO[1]:
        return {**detail, "status": "REJECTED", "reason": "volume_scale_mismatch"}
    return {**detail, "status": "PASS"}


def to_rows(points, symbol: str, received_at: datetime) -> list[dict[str, Any]]:
    """Flat bars for regular-session minutes that had closed before the fetch."""
    rows = []
    for start, price, volume in points:
        if not _in_session(start) or start + timedelta(minutes=1) > received_at:
            continue
        digest = hashlib.sha256(json.dumps([SOURCE, symbol, start.isoformat(), price, volume],
                                           separators=(",", ":")).encode()).hexdigest()
        rows.append({"source": SOURCE, "symbol": symbol, "source_symbol": symbol,
                     "timestamp": start.isoformat(), "bar_end": (start + timedelta(minutes=1)).isoformat(),
                     "trade_date": start.date().isoformat(), "open": price, "high": price, "low": price,
                     "close": price, "volume": volume,
                     "received_at": received_at.astimezone(timezone.utc).isoformat(),
                     "content_hash": digest, "data_kind": "provider_1m_bar", "quality": "degraded",
                     "is_complete": True})
    return rows


CHECK_DIR = ROOT / "outputs/set_web_check"
CHECK_LIMITS = {"close_near": 0.95,            # share of Yahoo closes within 1.5% of SET's
                "volume_ratio": (0.75, 1.33),  # Yahoo/SET day volume (2026-12-14: 0.90-0.96)
                "missing_share": 0.10}         # SET minutes with trades that Yahoo lacks


def _by_minute(rows) -> dict[datetime, dict[str, float]]:
    return {datetime.fromisoformat(str(r["timestamp"]).replace("Z", "+00:00")).astimezone(THAI):
            {"close": float(r["close"]), "volume": float(r["volume"])} for r in rows}


def daily_check(store, symbols: Iterable[str], day: date) -> dict[str, Any]:
    """Compare a finished day of Yahoo bars with the SET chart; warnings only, never a block."""
    report: dict[str, Any] = {"trade_date": day.isoformat(), "checked_at": datetime.now(THAI).isoformat(),
                              "limits": CHECK_LIMITS, "symbols": {}}
    for symbol in symbols:
        yahoo = _by_minute(store.provider_bar_rows(symbol, trade_date=day.isoformat()))
        set_web = _by_minute(store.provider_bar_rows(symbol, trade_date=day.isoformat(), source=SOURCE))
        traded = {stamp for stamp, bar in set_web.items() if bar["volume"] > 0}
        both = sorted(set(yahoo) & set(set_web))
        item: dict[str, Any] = {"yahoo_minutes": len(yahoo), "set_minutes_traded": len(traded),
                                "overlap": len(both)}
        if not set_web or not yahoo:
            item["status"] = "NO_DATA"
            item["warnings"] = ["no_set_web_bars" if not set_web else "no_yahoo_bars"]
            report["symbols"][symbol] = item
            continue
        gaps = [abs(yahoo[t]["close"] - set_web[t]["close"]) / set_web[t]["close"] for t in both]
        set_volume = sum(bar["volume"] for bar in set_web.values())
        yahoo_volume = sum(bar["volume"] for bar in yahoo.values())
        item.update({
            "close_match": round(sum(g * set_web[t]["close"] < EQUAL_THB for g, t in zip(gaps, both)) / len(both), 3)
            if both else None,
            "close_near": round(sum(g <= NEAR for g in gaps) / len(both), 3) if both else None,
            "max_gap_pct": round(max(gaps) * 100, 2) if gaps else None,
            "volume_set": set_volume, "volume_yahoo": yahoo_volume,
            "volume_ratio": round(yahoo_volume / set_volume, 3) if set_volume else None,
            "missing_minutes": len(traded - set(yahoo)),
            "missing_share": round(len(traded - set(yahoo)) / len(traded), 3) if traded else 0.0,
        })
        warnings = []
        if item["close_near"] is not None and item["close_near"] < CHECK_LIMITS["close_near"]:
            warnings.append("closes_differ")
        low, high = CHECK_LIMITS["volume_ratio"]
        if item["volume_ratio"] is not None and not low <= item["volume_ratio"] <= high:
            warnings.append("volume_differs")
        if item["missing_share"] > CHECK_LIMITS["missing_share"]:
            warnings.append("yahoo_missing_minutes")
        item["status"], item["warnings"] = ("WARN" if warnings else "OK"), warnings
        report["symbols"][symbol] = item
    report["ok"] = sum(item["status"] == "OK" for item in report["symbols"].values())
    return report


def write_check(report: dict[str, Any], directory: Path | None = None) -> Path:
    directory = directory or CHECK_DIR
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{report['trade_date']}.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return path


def read_charts(symbols: Iterable[str]) -> dict[str, Any]:
    """Open one quote page, then ask the page's own API for each symbol (needs Playwright)."""
    from playwright.sync_api import sync_playwright

    symbols = list(symbols)
    charts: dict[str, Any] = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page(locale="en-US")
            response = page.goto(PAGE_URL.format(symbol=symbols[0]), wait_until="domcontentloaded",
                                 timeout=PAGE_TIMEOUT_MS)
            if response is not None and response.status >= 400:
                raise RuntimeError(f"SET quote page returned HTTP {response.status}")
            for symbol in symbols:
                charts[symbol] = page.evaluate(
                    "async (path) => { const r = await fetch(path); "
                    "return r.ok ? await r.json() : {error: r.status}; }",
                    API_PATH.format(symbol=symbol))
        finally:
            browser.close()
    return {"fetched_at": datetime.now(THAI).isoformat(), "charts": charts}


def _read_in_browser_environment(symbols: list[str]) -> dict[str, Any]:
    result = subprocess.run([str(COLLECTOR_PYTHON), "-m", "src.live_fetcher.market_data.set_web_chart", *symbols],
                            cwd=ROOT, capture_output=True, text=True, timeout=90)
    if result.returncode:
        raise RuntimeError("SET chart read failed: " + (result.stderr.strip().splitlines() or ["no output"])[-1][:200])
    return json.loads(result.stdout)


def refresh(store, symbols: Iterable[str], day: date, *,
            reader: Callable[[list[str]], dict[str, Any]] | None = None) -> dict[str, Any]:
    """Fetch today's chart for every symbol in one browser, check it, and append new rows."""
    symbols = list(symbols)
    fetched = (reader or _read_in_browser_environment)(symbols)
    received_at = datetime.fromisoformat(fetched["fetched_at"]).astimezone(THAI)
    result: dict[str, Any] = {"status": "PASS", "symbols": {}, "appended": 0}
    for symbol in symbols:
        try:
            payload = fetched["charts"].get(symbol)
            if not isinstance(payload, dict) or "error" in payload:
                raise RuntimeError(f"no chart ({(payload or {}).get('error', 'missing')})")
            points = parse_points(payload, day)
            yahoo = {datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00")).astimezone(THAI):
                     {k: float(r[k]) for k in ("close", "volume")}
                     for r in store.provider_bar_rows(symbol, trade_date=day.isoformat())}
            verdict = check(points, yahoo)
            if verdict["status"] != "PASS":
                result["symbols"][symbol] = verdict
                continue
            rows = to_rows(points, symbol, received_at)
            appended = store.append_provider_bars(rows) if rows else 0
            result["appended"] += appended
            result["symbols"][symbol] = {**verdict, "rows": len(rows), "appended": appended,
                                         "last_bar": rows[-1]["timestamp"] if rows else None}
        except Exception as error:  # one symbol must not stop the others
            result["symbols"][symbol] = {"status": "FAILED", "error": f"{type(error).__name__}: {error}"[:300]}
    if any(item["status"] != "PASS" for item in result["symbols"].values()):
        result["status"] = "PARTIAL"
    return result


if __name__ == "__main__":
    print(json.dumps(read_charts(sys.argv[1:] or ["ADVANC", "KBANK"])))
