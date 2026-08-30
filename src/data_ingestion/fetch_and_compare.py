"""Fetch raw market data from free sources and compare overlapping observations."""

from __future__ import annotations

import argparse
import html
import http.cookiejar
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .data_paths import RAW_PROBES

SYMBOLS = {
    "KBANK": {"yahoo": "KBANK.BK", "google": "KBANK:BKK"},
    "ADVANC": {"yahoo": "ADVANC.BK", "google": "ADVANC:BKK"},
}
USER_AGENT = "Mozilla/5.0 (compatible; CN340CourseProject/1.0)"
BANGKOK = ZoneInfo("Asia/Bangkok")


def yahoo_url(source_symbol: str, interval: str, end_epoch: int) -> str:
    """Build a Yahoo chart URL without allowing daily data to degrade to monthly."""
    if interval == "1d":
        params = {
            "interval": "1d",
            "period1": 0,
            "period2": end_epoch,
            "events": "div,splits",
        }
    elif interval == "30m":
        params = {
            "interval": "30m",
            "range": "60d",
            "events": "div,splits",
        }
    else:
        raise ValueError(f"Unsupported interval: {interval}")
    return (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{source_symbol}?"
        f"{urllib.parse.urlencode(params)}"
    )


def get_bytes(url: str, *, opener=None, headers: dict[str, str] | None = None) -> bytes:
    """Return one HTTP response body or raise with the source error intact."""
    request_headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(url, headers=request_headers)
    client = opener or urllib.request.build_opener()
    with client.open(request, timeout=30) as response:
        return response.read()


def write_new(path: Path, payload: bytes) -> None:
    """Write a new raw artifact and refuse to overwrite an existing one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as output:
        output.write(payload)


def parse_json(payload: bytes):
    return json.loads(payload.decode("utf-8"))


def yahoo_rows(payload: dict) -> list[dict]:
    chart = payload.get("chart", {})
    if chart.get("error"):
        raise ValueError(f"Yahoo error: {chart['error']}")
    results = chart.get("result") or []
    if len(results) != 1:
        raise ValueError("Yahoo response must contain exactly one chart result")

    result = results[0]
    timestamps = result.get("timestamp") or []
    quotes = (result.get("indicators", {}).get("quote") or [{}])[0]
    rows = []
    for index, timestamp in enumerate(timestamps):
        row = {
            "timestamp": timestamp,
            "trade_date": datetime.fromtimestamp(timestamp, BANGKOK).date().isoformat(),
        }
        for field in ("open", "high", "low", "close", "volume"):
            values = quotes.get(field) or []
            row[field] = values[index] if index < len(values) else None
        rows.append(row)
    return rows


def set_rows(payload: list[dict]) -> list[dict]:
    rows = []
    for item in payload:
        rows.append(
            {
                "timestamp": item.get("date"),
                "trade_date": (item.get("date") or "")[:10],
                "open": item.get("open"),
                "high": item.get("high"),
                "low": item.get("low"),
                "close": item.get("close"),
                "volume": item.get("totalVolume"),
            }
        )
    return rows


def audit_rows(rows: list[dict]) -> dict:
    timestamps = [row["timestamp"] for row in rows]
    complete = [
        row
        for row in rows
        if all(row.get(field) is not None for field in ("open", "high", "low", "close", "volume"))
    ]
    violations = []
    for row in complete:
        if row["low"] > row["high"] or not row["low"] <= row["close"] <= row["high"]:
            violations.append(
                {
                    "trade_date": row["trade_date"],
                    "open": row["open"],
                    "high": row["high"],
                    "low": row["low"],
                    "close": row["close"],
                }
            )
    trade_dates = [row["trade_date"] for row in rows if row["trade_date"]]
    return {
        "rows": len(rows),
        "complete_rows": len(complete),
        "null_ohlcv_rows": len(rows) - len(complete),
        "duplicate_timestamps": len(timestamps) - len(set(timestamps)),
        "zero_volume_rows": sum(row.get("volume") == 0 for row in rows),
        "first_trade_date": min(trade_dates) if trade_dates else None,
        "last_trade_date": max(trade_dates) if trade_dates else None,
        "ohlc_invariant_failures": violations,
    }


def compare_daily(yahoo: list[dict], set_data: list[dict]) -> dict:
    yahoo_close = {
        row["trade_date"]: row["close"] for row in yahoo if row.get("close") is not None
    }
    set_close = {
        row["trade_date"]: row["close"] for row in set_data if row.get("close") is not None
    }
    overlap = sorted(set(yahoo_close) & set(set_close))
    differences = [
        {
            "trade_date": trade_date,
            "yahoo_close": yahoo_close[trade_date],
            "set_close": set_close[trade_date],
            "absolute_difference": round(
                abs(yahoo_close[trade_date] - set_close[trade_date]), 6
            ),
        }
        for trade_date in overlap
        if abs(yahoo_close[trade_date] - set_close[trade_date]) > 1e-9
    ]
    return {
        "overlap_rows": len(overlap),
        "matching_close_rows": len(overlap) - len(differences),
        "different_close_rows": len(differences),
        "max_absolute_close_difference": max(
            (item["absolute_difference"] for item in differences), default=0
        ),
        "differences": differences,
    }


def google_quote(payload: bytes) -> float | None:
    page = html.unescape(payload.decode("utf-8", errors="replace"))
    match = re.search(
        r'class="N6SYTe".*?<span[^>]*>\s*THB[\s\xa0]*([0-9,]+(?:\.[0-9]+)?)',
        page,
        flags=re.DOTALL,
    )
    return float(match.group(1).replace(",", "")) if match else None


def set_session(symbol: str):
    cookie_jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookie_jar))
    page_url = (
        "https://www.set.or.th/en/market/product/stock/quote/"
        f"{symbol}/historical-trading"
    )
    get_bytes(page_url, opener=opener, headers={"Accept-Language": "en-US,en;q=0.9"})
    return opener, page_url


def fetch_run(run_dir: Path, retrieved_at: str) -> dict:
    end_epoch = int(time.time()) + 86_400
    summary = {
        "retrieved_at": retrieved_at,
        "symbols": {},
        "recommendation": {
            "1d": "Compare Yahoo coverage with official SET overlap before choosing.",
            "30m": "Yahoo is the only automated free candidate in this run; not final-source approved.",
            "quote": "Google Finance is a manual cross-check only.",
        },
    }

    for symbol, source_symbols in SYMBOLS.items():
        symbol_summary = {"sources": {}, "comparisons": {}}
        summary["symbols"][symbol] = symbol_summary

        yahoo_payloads = {}
        for interval in ("1d", "30m"):
            url = yahoo_url(source_symbols["yahoo"], interval, end_epoch)
            try:
                payload = get_bytes(url, headers={"Accept": "application/json"})
                filename = f"yahoo/{symbol}_{interval}.json"
                write_new(run_dir / filename, payload)
                parsed = parse_json(payload)
                rows = yahoo_rows(parsed)
                yahoo_payloads[interval] = rows
                meta = parsed["chart"]["result"][0].get("meta", {})
                symbol_summary["sources"][f"yahoo_{interval}"] = {
                    "status": "ok",
                    "file": filename,
                    "url": url,
                    "source_symbol": source_symbols["yahoo"],
                    "data_granularity": meta.get("dataGranularity"),
                    **audit_rows(rows),
                }
            except Exception as error:
                symbol_summary["sources"][f"yahoo_{interval}"] = {
                    "status": "error",
                    "error": f"{type(error).__name__}: {error}",
                }

        try:
            opener, page_url = set_session(symbol)
            api_url = f"https://www.set.or.th/api/set/stock/{symbol}/historical-trading?lang=en"
            payload = get_bytes(
                api_url,
                opener=opener,
                headers={
                    "Accept": "application/json",
                    "Referer": page_url,
                    "X-Requested-With": "XMLHttpRequest",
                },
            )
            filename = f"set/{symbol}_1d.json"
            write_new(run_dir / filename, payload)
            rows = set_rows(parse_json(payload))
            symbol_summary["sources"]["set_1d"] = {
                "status": "ok",
                "file": filename,
                "url": api_url,
                "source_symbol": symbol,
                **audit_rows(rows),
            }
            if "1d" in yahoo_payloads:
                symbol_summary["comparisons"]["yahoo_vs_set_1d"] = compare_daily(
                    yahoo_payloads["1d"], rows
                )
        except Exception as error:
            symbol_summary["sources"]["set_1d"] = {
                "status": "error",
                "error": f"{type(error).__name__}: {error}",
            }

        try:
            google_symbol = source_symbols["google"]
            url = f"https://www.google.com/finance/quote/{google_symbol}?hl=en"
            payload = get_bytes(url, headers={"Accept": "text/html"})
            filename = f"google_finance/{symbol}_quote.html"
            write_new(run_dir / filename, payload)
            quote = google_quote(payload)
            if quote is None:
                raise ValueError("Could not find the visible THB quote in Google Finance HTML")
            symbol_summary["sources"]["google_quote"] = {
                "status": "ok",
                "file": filename,
                "url": url,
                "source_symbol": google_symbol,
                "quote_thb": quote,
            }
        except Exception as error:
            symbol_summary["sources"]["google_quote"] = {
                "status": "error",
                "error": f"{type(error).__name__}: {error}",
            }

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-root",
        type=Path,
        default=RAW_PROBES / "source-comparison",
        help="Ignored raw-data directory used for immutable run folders.",
    )
    parser.add_argument(
        "--run-id",
        help="Unique folder name; defaults to the UTC retrieval timestamp.",
    )
    args = parser.parse_args()

    now = datetime.now(UTC)
    run_id = args.run_id or now.strftime("%Y%m%dT%H%M%SZ")
    run_dir = args.output_root / run_id
    run_dir.mkdir(parents=True, exist_ok=False)

    summary = fetch_run(run_dir, now.isoformat())
    summary_payload = json.dumps(summary, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    write_new(run_dir / "comparison_summary.json", summary_payload)
    print(run_dir)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
