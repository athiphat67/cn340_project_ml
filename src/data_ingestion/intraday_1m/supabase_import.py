"""Validate cached Yahoo 1-minute CSVs and append them to provider-bar storage."""

from __future__ import annotations

import csv
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from src.live_fetcher import SYMBOLS
from src.live_fetcher.market_data.yfinance_source import SOURCE
from src.live_fetcher.operations.runtime import make_storage
from src.live_fetcher.prediction.trading_calendar import load_calendar

IMPORT_SYMBOLS = (*SYMBOLS, "KKP", "TISCO")
THAI = ZoneInfo("Asia/Bangkok")
YAHOO_SOURCE_LABEL = "Yahoo Finance via yfinance"
SESSIONS = ((time(10, 0), time(12, 30)), (time(14, 0), time(16, 30)))
CSV_COLUMNS = {
    "symbol", "source_symbol", "source", "interval", "timestamp", "timestamp_utc",
    "trade_date", "open", "high", "low", "close", "volume",
}


class ImportValidationError(ValueError):
    """Cached source artifact does not satisfy the historical-bar contract."""


def _aware(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as error:
        raise ImportValidationError(f"invalid {field}") from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ImportValidationError(f"{field} must include a timezone")
    return parsed


def _manifest(path: Path) -> tuple[dict[str, Any], datetime]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ImportValidationError("cannot read source manifest") from error
    if not isinstance(payload, dict):
        raise ImportValidationError("source manifest must be an object")
    if (payload.get("source") != YAHOO_SOURCE_LABEL or payload.get("interval") != "1m"
            or payload.get("timezone") != "Asia/Bangkok"
            or payload.get("rows_are_provider_candles_only") is not True
            or payload.get("gaps_synthesized") is not False):
        raise ImportValidationError("manifest does not certify Yahoo provider 1-minute bars")
    try:
        start = date.fromisoformat(payload["requested_start"])
        end = date.fromisoformat(payload["requested_end_inclusive"])
    except (KeyError, TypeError, ValueError) as error:
        raise ImportValidationError("manifest has an invalid requested date range") from error
    if start > end or (end - start).days >= 30:
        raise ImportValidationError("manifest range is outside the 30-calendar-day provider limit")
    received_at = _aware(payload.get("retrieved_at"), "retrieved_at").astimezone(timezone.utc)
    return payload, received_at


def _content_hash(symbol: str, stamp: datetime, values: list[float]) -> str:
    payload = [SOURCE, symbol, stamp.isoformat(), *values]
    return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def validate_csv(path: Path, symbol: str, manifest: dict[str, Any], received_at: datetime,
                 *, calendar=None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Validate a normalized per-symbol CSV without correcting or filling it."""
    if symbol not in IMPORT_SYMBOLS:
        raise ImportValidationError("unsupported symbol")
    if (manifest.get("source") != YAHOO_SOURCE_LABEL or manifest.get("interval") != "1m"
            or manifest.get("timezone") != "Asia/Bangkok"
            or manifest.get("rows_are_provider_candles_only") is not True
            or manifest.get("gaps_synthesized") is not False):
        raise ImportValidationError("manifest does not certify Yahoo provider 1-minute bars")
    try:
        start = date.fromisoformat(manifest["requested_start"])
        end = date.fromisoformat(manifest["requested_end_inclusive"])
        with path.open("r", newline="", encoding="utf-8-sig") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames or not CSV_COLUMNS.issubset(reader.fieldnames):
                raise ImportValidationError(f"{symbol} CSV is missing required columns")
            source_rows = list(reader)
    except OSError as error:
        raise ImportValidationError(f"cannot read {symbol} CSV") from error

    cal = calendar or load_calendar()
    rows: list[dict[str, Any]] = []
    seen: set[datetime] = set()
    for line_number, raw in enumerate(source_rows, 2):
        if (raw.get("symbol") != symbol or raw.get("source_symbol") != f"{symbol}.BK"
                or raw.get("source") != YAHOO_SOURCE_LABEL or raw.get("interval") != "1m"):
            raise ImportValidationError(f"{symbol} CSV source identity mismatch at line {line_number}")
        stamp_local = _aware(raw.get("timestamp"), "timestamp").astimezone(THAI)
        stamp_utc = _aware(raw.get("timestamp_utc"), "timestamp_utc").astimezone(timezone.utc)
        if stamp_local.astimezone(timezone.utc) != stamp_utc:
            raise ImportValidationError(f"{symbol} UTC timestamp mismatch at line {line_number}")
        if stamp_local.second or stamp_local.microsecond:
            raise ImportValidationError(f"{symbol} timestamp is off the minute grid at line {line_number}")
        stamp_date = stamp_local.date()
        if stamp_date < start or stamp_date > end or raw.get("trade_date") != stamp_date.isoformat():
            raise ImportValidationError(f"{symbol} trade date is outside manifest range at line {line_number}")
        if not cal.is_trading_day(stamp_date):
            raise ImportValidationError(f"{symbol} bar falls on a non-trading date at line {line_number}")
        clock = stamp_local.time().replace(tzinfo=None)
        if not any(begin <= clock < finish for begin, finish in SESSIONS):
            raise ImportValidationError(f"{symbol} bar falls outside SET continuous sessions at line {line_number}")
        if stamp_local.astimezone(timezone.utc) + timedelta(minutes=1) > received_at:
            raise ImportValidationError(f"{symbol} bar ends after source retrieval at line {line_number}")
        if stamp_local in seen:
            raise ImportValidationError(f"{symbol} duplicate timestamp at line {line_number}")
        seen.add(stamp_local)
        try:
            values = [float(raw[field]) for field in ("open", "high", "low", "close", "volume")]
        except (TypeError, ValueError, OverflowError) as error:
            raise ImportValidationError(f"{symbol} invalid OHLCV number at line {line_number}") from error
        open_, high, low, close, volume = values
        if (not all(math.isfinite(value) for value in values) or min(open_, high, low, close) <= 0
                or volume < 0 or high < max(open_, low, close) or low > min(open_, high, close)):
            raise ImportValidationError(f"{symbol} inconsistent OHLCV at line {line_number}")
        rows.append({
            "source": SOURCE, "symbol": symbol, "source_symbol": f"{symbol}.BK",
            "timestamp": stamp_local.isoformat(),
            "bar_end": (stamp_local + timedelta(minutes=1)).isoformat(),
            "trade_date": stamp_date.isoformat(),
            "open": open_, "high": high, "low": low, "close": close, "volume": volume,
            "received_at": received_at.isoformat(),
            "content_hash": _content_hash(symbol, stamp_local, values),
            "data_kind": "provider_1m_bar", "quality": "degraded", "is_complete": True,
        })
    rows.sort(key=lambda row: row["timestamp"])
    report = {
        "symbol": symbol,
        "rows": len(rows),
        "invalid_rows": 0,
        "first_timestamp": rows[0]["timestamp"] if rows else None,
        "last_timestamp": rows[-1]["timestamp"] if rows else None,
        "csv_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }
    return rows, report


def prepare_import(manifest_path: Path, csv_dir: Path, *, calendar=None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    manifest, received_at = _manifest(manifest_path)
    imported: list[dict[str, Any]] = []
    symbols_report: dict[str, Any] = {}
    reported_symbols = manifest.get("symbols")
    if not isinstance(reported_symbols, dict):
        raise ImportValidationError("manifest has no symbol coverage metadata")
    unsupported = sorted(set(reported_symbols) - set(IMPORT_SYMBOLS))
    if unsupported:
        raise ImportValidationError("manifest contains unsupported symbols: " + ", ".join(unsupported))
    selected_symbols = tuple(symbol for symbol in IMPORT_SYMBOLS if symbol in reported_symbols)
    if not selected_symbols:
        raise ImportValidationError("manifest contains no supported symbols")
    for symbol in selected_symbols:
        if reported_symbols[symbol].get("ticker") != f"{symbol}.BK":
            raise ImportValidationError(f"manifest ticker mismatch for {symbol}")
        expected_rows = reported_symbols[symbol].get("valid_session_bars")
        if not isinstance(expected_rows, int) or expected_rows < 0:
            raise ImportValidationError(f"manifest has no valid-row count for {symbol}")
        csv_path = csv_dir / f"{symbol}_M1.csv"
        rows, report = validate_csv(csv_path, symbol, manifest, received_at, calendar=calendar)
        if report["rows"] != expected_rows:
            raise ImportValidationError(f"{symbol} CSV row count does not match source manifest")
        imported.extend(rows)
        symbols_report[symbol] = report
    report = {
        "status": "validated",
        "source": SOURCE,
        "source_run_id": manifest.get("run_id"),
        "retrieved_at": received_at.isoformat(),
        "symbols": symbols_report,
        "total_rows": len(imported),
        "rows_are_provider_bars": True,
        "missing_bars_synthesized": False,
    }
    return imported, report


def import_to_supabase(rows: list[dict[str, Any]], *, storage=None) -> int:
    """Append validated provider bars through the existing revision-aware storage API."""
    target = storage or make_storage()
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault((row["symbol"], row["trade_date"]), []).append(row)
    appended = 0
    # Daily chunks stay comfortably below API body limits and make interrupted
    # imports resumable: append_provider_bars skips identical content on rerun.
    for key in sorted(groups):
        chunk = sorted(groups[key], key=lambda row: row["timestamp"])
        appended += target.append_provider_bars(chunk)
    return appended
