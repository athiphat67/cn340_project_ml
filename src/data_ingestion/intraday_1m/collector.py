"""Collect and validate recent Yahoo Finance 1-minute bars for SET symbols."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import time as time_module
from typing import Any, Callable
from zoneinfo import ZoneInfo

import pandas as pd

from src.live_fetcher.prediction.trading_calendar import SetTradingCalendar, load_calendar


SYMBOLS = ("ADVANC", "KBANK")
THAI = ZoneInfo("Asia/Bangkok")
MAX_CHUNK_DAYS = 7
RETENTION_DAYS = 30
SESSIONS = ((time(10, 0), time(12, 30)), (time(14, 0), time(16, 30)))


def collection_window(end_date: date, *, today: date | None = None) -> tuple[date, date]:
    """Return the requested inclusive window, clipped to Yahoo's current retention."""
    current_day = today or datetime.now(THAI).date()
    start = max(end_date - timedelta(days=RETENTION_DAYS - 1), current_day - timedelta(days=RETENTION_DAYS - 1))
    return start, end_date + timedelta(days=1)


def request_chunks(start: date, end_exclusive: date) -> list[tuple[date, date]]:
    """Split a half-open date range into non-overlapping requests of at most 7 days."""
    chunks = []
    cursor = start
    while cursor < end_exclusive:
        stop = min(cursor + timedelta(days=MAX_CHUNK_DAYS), end_exclusive)
        chunks.append((cursor, stop))
        cursor = stop
    return chunks


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _as_datetime_index(history: pd.DataFrame) -> pd.DataFrame:
    frame = history.copy()
    if isinstance(frame.columns, pd.MultiIndex):
        frame.columns = frame.columns.get_level_values(0)
    if not isinstance(frame.index, pd.DatetimeIndex):
        raise ValueError("Yahoo response index is not a DatetimeIndex")
    if frame.index.tz is None:
        raise ValueError("Yahoo response timestamps have no timezone")
    frame.index = frame.index.tz_convert(THAI)
    return frame


def normalize_bars(
    symbol: str, history: pd.DataFrame, *, calendar: SetTradingCalendar | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Keep valid provider candles, count anomalies, and never synthesize rows."""
    if history.empty:
        return [], {"provider_rows": 0, "invalid_rows": 0, "duplicate_timestamps": 0}
    frame = _as_datetime_index(history)
    cal = calendar or load_calendar()
    provider_rows = len(frame)
    required = {"Open", "High", "Low", "Close", "Volume"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"Yahoo response missing columns: {', '.join(sorted(missing))}")
    in_session = [any(begin <= stamp.time().replace(tzinfo=None) < end for begin, end in SESSIONS) for stamp in frame.index]
    frame = frame.loc[in_session]
    frame = frame.loc[[cal.is_trading_day(stamp.date()) for stamp in frame.index]]

    rows: list[dict[str, Any]] = []
    invalid = 0
    duplicate_timestamps = set(frame.index[frame.index.duplicated(keep=False)])
    duplicates = len(duplicate_timestamps)
    for stamp, values in frame.iterrows():
        local = stamp.to_pydatetime()
        utc_stamp = local.astimezone(timezone.utc)
        if local.second or local.microsecond:
            invalid += 1
            continue
        # Exclude every row for an ambiguous timestamp; never pick one silently.
        if stamp in duplicate_timestamps:
            continue
        numbers = {key.lower(): float(values[key]) for key in required}
        if not all(math.isfinite(value) for value in numbers.values()):
            invalid += 1
            continue
        if (numbers["volume"] < 0 or numbers["low"] > min(numbers["open"], numbers["close"])
                or numbers["high"] < max(numbers["open"], numbers["close"])
                or numbers["high"] < numbers["low"] or min(numbers[k] for k in ("open", "high", "low", "close")) <= 0):
            invalid += 1
            continue
        clock = local.time().replace(tzinfo=None)
        if not any(begin <= clock < end for begin, end in SESSIONS):
            continue
        rows.append({
            "symbol": symbol,
            "source_symbol": f"{symbol}.BK",
            "source": "Yahoo Finance via yfinance",
            "interval": "1m",
            "timestamp": local.isoformat(),
            "timestamp_utc": utc_stamp.isoformat(),
            "trade_date": local.date().isoformat(),
            "open": numbers["open"], "high": numbers["high"],
            "low": numbers["low"], "close": numbers["close"],
            "volume": numbers["volume"],
        })
    rows.sort(key=lambda row: row["timestamp"])
    return rows, {"provider_rows": provider_rows, "invalid_rows": invalid, "duplicate_timestamps": duplicates}


def expected_minutes(start: date, end_exclusive: date, calendar: SetTradingCalendar) -> dict[date, list[datetime]]:
    expected: dict[date, list[datetime]] = {}
    day = start
    while day < end_exclusive:
        if calendar.is_trading_day(day):
            minutes = []
            for begin, end in SESSIONS:
                current = datetime.combine(day, begin, tzinfo=THAI)
                stop = datetime.combine(day, end, tzinfo=THAI)
                while current < stop:
                    minutes.append(current)
                    current += timedelta(minutes=1)
            expected[day] = minutes
        day += timedelta(days=1)
    return expected


def _contains_trading_date(start: date, end_exclusive: date, calendar: SetTradingCalendar) -> bool:
    day = start
    while day < end_exclusive:
        if calendar.is_trading_day(day):
            return True
        day += timedelta(days=1)
    return False


def coverage_reports(
    rows: list[dict[str, Any]], start: date, end_exclusive: date,
    calendar: SetTradingCalendar, symbols: tuple[str, ...] = SYMBOLS,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    expected = expected_minutes(start, end_exclusive, calendar)
    by_symbol_day: dict[tuple[str, date], set[datetime]] = {}
    for row in rows:
        day = date.fromisoformat(row["trade_date"])
        stamp = datetime.fromisoformat(row["timestamp"])
        by_symbol_day.setdefault((row["symbol"], day), set()).add(stamp)
    missing_rows = []
    reports = []
    for symbol in symbols:
        exp_total = observed_total = 0
        days_with_data = days_complete = 0
        for day, minutes in expected.items():
            observed = by_symbol_day.get((symbol, day), set())
            missing = [stamp for stamp in minutes if stamp not in observed]
            exp_total += len(minutes)
            observed_total += len(minutes) - len(missing)
            days_with_data += bool(observed)
            days_complete += bool(minutes) and not missing
            missing_rows.extend({"symbol": symbol, "trade_date": day.isoformat(), "timestamp": stamp.isoformat()} for stamp in missing)
        coverage = observed_total / exp_total if exp_total else None
        reports.append({
            "symbol": symbol, "status": "no_data" if observed_total == 0 else "complete" if observed_total == exp_total else "partial",
            "trading_days_expected": len(expected), "trading_days_with_data": days_with_data,
            "trading_days_complete": days_complete, "expected_minutes": exp_total,
            "observed_minutes": observed_total, "missing_minutes": exp_total - observed_total,
            "coverage_fraction": coverage,
        })
    return reports, missing_rows


def _download_chunk(
    download: Callable[..., pd.DataFrame], ticker: str, start: date, end: date,
    *, attempts: int = 3, sleeper: Callable[[float], None] = time_module.sleep,
) -> pd.DataFrame:
    error: Exception | None = None
    for attempt in range(attempts):
        try:
            return download(
                ticker, start=start.isoformat(), end=end.isoformat(), interval="1m",
                prepost=False, auto_adjust=False, actions=False, repair=False,
                keepna=True, threads=False, progress=False, timeout=30,
                multi_level_index=False,
            )
        except Exception as exc:
            error = exc
            if attempt + 1 < attempts:
                sleeper(min(30.0, 2 ** attempt + random.random()))
    raise RuntimeError(f"Yahoo request failed after {attempts} attempts: {error}") from error


def collect(
    download: Callable[..., pd.DataFrame], *, end_date: date, raw_root: Path,
    calendar: SetTradingCalendar | None = None,
    sleeper: Callable[[float], None] = time_module.sleep,
    symbols: tuple[str, ...] = SYMBOLS, start_date: date | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch one immutable raw run and return candles plus collection manifest."""
    today = datetime.now(THAI).date()
    if end_date > today or (today - end_date).days >= RETENTION_DAYS:
        raise ValueError(f"end date must be within the provider's most recent {RETENTION_DAYS} calendar days")
    start, end_exclusive = collection_window(end_date, today=today)
    if start_date is not None:
        # Incremental refresh: never earlier than Yahoo's retention window.
        start = min(max(start, start_date), end_date)
    cal = calendar or load_calendar()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    raw_dir = raw_root / run_id
    raw_dir.mkdir(parents=True, exist_ok=False)
    all_rows: list[dict[str, Any]] = []
    symbol_reports: dict[str, Any] = {}
    chunks = request_chunks(start, end_exclusive)
    for symbol in symbols:
        ticker = f"{symbol}.BK"
        symbol_dir = raw_dir / symbol
        symbol_dir.mkdir()
        chunks_report = []
        frames = []
        for index, (chunk_start, chunk_end) in enumerate(chunks, 1):
            request = {"start": chunk_start.isoformat(), "end_exclusive": chunk_end.isoformat()}
            if not _contains_trading_date(chunk_start, chunk_end, cal):
                chunks_report.append({**request, "status": "skipped_no_SET_trading_day"})
                continue
            try:
                history = _download_chunk(download, ticker, chunk_start, chunk_end, sleeper=sleeper)
                raw_path = symbol_dir / f"chunk-{index:02d}_{chunk_start}_{chunk_end}.csv"
                history.to_csv(raw_path, index_label="timestamp")
                chunks_report.append({**request, "raw_file": str(raw_path), "sha256": _sha256(raw_path), "provider_rows": len(history)})
                frames.append(history)
            except Exception as exc:
                chunks_report.append({**request, "error": f"{type(exc).__name__}: {exc}"})
        combined = pd.concat(frames).sort_index() if frames else pd.DataFrame()
        try:
            rows, validation = normalize_bars(symbol, combined, calendar=cal)
            rows = [row for row in rows if start <= date.fromisoformat(row["trade_date"]) < end_exclusive]
        except Exception as exc:
            rows, validation = [], {"validation_error": f"{type(exc).__name__}: {exc}", "provider_rows": len(combined), "invalid_rows": 0, "duplicate_timestamps": 0}
        all_rows.extend(rows)
        symbol_reports[symbol] = {"ticker": ticker, "chunks": chunks_report, **validation,
                           "valid_session_bars": len(rows),
                           "request_failures": sum("error" in chunk for chunk in chunks_report)}
    all_rows.sort(key=lambda row: (row["timestamp"], row["symbol"]))
    day_reports, missing_rows = coverage_reports(all_rows, start, end_exclusive, cal, symbols)
    manifest = {
        "run_id": run_id, "source": "Yahoo Finance via yfinance", "interval": "1m",
        "timezone": "Asia/Bangkok", "retrieved_at": datetime.now(THAI).isoformat(),
        "requested_start": start.isoformat(), "requested_end_inclusive": end_date.isoformat(),
        "request_end_exclusive": end_exclusive.isoformat(), "retention_limit_calendar_days": RETENTION_DAYS,
        "max_request_chunk_calendar_days": MAX_CHUNK_DAYS, "rows_are_provider_candles_only": True,
        "gaps_synthesized": False, "calendar_source": cal.source, "calendar_market": cal.market,
        "warning": "Yahoo intraday retention is limited and data may be delayed, incomplete, rate-limited, or revised.",
        "symbols": symbol_reports, "coverage": day_reports, "raw_run_dir": str(raw_dir),
    }
    raw_dir.joinpath("manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return all_rows, {"manifest": manifest, "missing_minutes": missing_rows, "start": start, "end_exclusive": end_exclusive}


def write_outputs(rows: list[dict[str, Any]], result: dict[str, Any], output_dir: Path, *,
                  charts: bool = True) -> None:
    """Write CSV evidence and, unless disabled, interactive per-symbol candlestick charts."""
    output_dir.mkdir(parents=True, exist_ok=True)
    symbols = tuple(result["manifest"]["symbols"])
    columns = ["symbol", "source_symbol", "source", "interval", "timestamp", "timestamp_utc", "trade_date", "open", "high", "low", "close", "volume"]
    for symbol in symbols:
        pd.DataFrame([row for row in rows if row["symbol"] == symbol], columns=columns).to_csv(output_dir / f"{symbol}_M1.csv", index=False)
    pd.DataFrame(result["missing_minutes"], columns=["symbol", "trade_date", "timestamp"]).to_csv(output_dir / "missing_minutes.csv", index=False)
    coverage = result["manifest"]["coverage"]
    pd.DataFrame(coverage).to_csv(output_dir / "completeness_report.csv", index=False)
    summary = ["# SET 1-minute data completeness", "",
               f"Requested {result['start']} through {(result['end_exclusive'] - timedelta(days=1))} inclusive.",
               "Yahoo Finance via yfinance; returned candles only. No missing candles were synthesized.",
               "Missing expected minutes mean Yahoo returned no usable candle for that slot; they are not imputed.", ""]
    for item in coverage:
        fraction = "n/a" if item["coverage_fraction"] is None else f"{item['coverage_fraction']:.1%}"
        summary.append(f"- **{item['symbol']}**: {item['status']}, {item['observed_minutes']}/{item['expected_minutes']} expected minutes ({fraction}); {item['trading_days_with_data']}/{item['trading_days_expected']} trading days with data.")
    (output_dir / "completeness_report.md").write_text("\n".join(summary) + "\n", encoding="utf-8")

    if not charts:
        return
    import plotly.graph_objects as go
    chart_dir = output_dir / "charts"
    chart_dir.mkdir(exist_ok=True)
    for symbol in symbols:
        bars = [row for row in rows if row["symbol"] == symbol]
        fig = go.Figure(go.Candlestick(
            x=[row["timestamp"] for row in bars], open=[row["open"] for row in bars],
            high=[row["high"] for row in bars], low=[row["low"] for row in bars],
            close=[row["close"] for row in bars], name=symbol,
        ))
        fig.update_layout(title=f"{symbol} · Yahoo 1-minute candles", xaxis_title="Asia/Bangkok time", yaxis_title="Price (THB)", xaxis_rangeslider_visible=False)
        fig.write_html(chart_dir / f"{symbol}_M1.html", include_plotlyjs=True, full_html=True)
