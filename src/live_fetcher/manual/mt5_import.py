"""Validate and normalize a one-off MT5 CSV or Parquet candle export.

This is a staging adapter, not an MT5 market-data service.  It never labels an
MT5 close as an official SET close and it never invents a missing candle.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, time, timedelta
import hashlib
import math
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from .. import CURRENCY, MARKET, SYMBOLS, TIMEZONE
from ..market_data.contracts import DataKind, DataQuality, RuntimeDataContract


MT5_SOURCE = "mt5_manual"
_THAI = ZoneInfo(TIMEZONE)
_TIMEFRAMES = {"1m": 1, "m1": 1, "30m": 30, "m30": 30}
_REQUIRED = {"symbol", "timeframe", "timestamp", "timezone", "open", "high", "low", "close", "volume"}


class Mt5ImportError(ValueError):
    """An MT5 export cannot safely enter the manual staging table."""


@dataclass(frozen=True)
class Mt5ImportReport:
    file: Path
    sha256: str
    rows: int
    symbols: tuple[str, ...]
    timeframes: tuple[str, ...]
    gaps: int


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_rows(path: Path) -> Iterable[dict[str, Any]]:
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            yield from csv.DictReader(handle)
        return
    if path.suffix.lower() == ".parquet":
        try:
            import pyarrow.parquet as pq
        except ImportError as error:  # pragma: no cover - deployment dependency check
            raise Mt5ImportError("Parquet import requires pyarrow") from error
        yield from pq.read_table(path).to_pylist()
        return
    raise Mt5ImportError("MT5 import accepts only .csv or .parquet files")


def _number(value: Any, name: str, row_number: int, *, nonnegative: bool = False) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise Mt5ImportError(f"row {row_number}: {name} must be numeric") from error
    if not math.isfinite(number) or (number < 0 if nonnegative else number <= 0):
        requirement = "finite and nonnegative" if nonnegative else "finite and positive"
        raise Mt5ImportError(f"row {row_number}: {name} must be {requirement}")
    return number


def _timeframe(value: Any, row_number: int) -> tuple[str, timedelta]:
    key = str(value).strip().lower()
    if key not in _TIMEFRAMES:
        raise Mt5ImportError(f"row {row_number}: timeframe must be one of 1m, M1, 30m, M30")
    minutes = _TIMEFRAMES[key]
    return f"{minutes}m", timedelta(minutes=minutes)


def _timestamp(value: Any, timezone_name: Any, role: str, span: timedelta, row_number: int) -> datetime:
    try:
        stamp = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError as error:
        raise Mt5ImportError(f"row {row_number}: timestamp must be ISO-8601") from error
    if stamp.tzinfo is None:
        if not timezone_name:
            raise Mt5ImportError(f"row {row_number}: naive timestamp requires timezone")
        try:
            stamp = stamp.replace(tzinfo=ZoneInfo(str(timezone_name)))
        except Exception as error:
            raise Mt5ImportError(f"row {row_number}: timezone must be an IANA name, e.g. Asia/Bangkok") from error
    elif timezone_name:
        try:
            stamp = stamp.astimezone(ZoneInfo(str(timezone_name)))
        except Exception as error:
            raise Mt5ImportError(f"row {row_number}: timezone must be an IANA name") from error
    if role == "close":
        stamp -= span
    return stamp.astimezone(_THAI)


def _is_set_continuous_bar(start: datetime, end: datetime) -> tuple[bool, str]:
    if start.date() != end.date():
        return False, "outside_session"
    if time(10) <= start.time() and end.time() <= time(12, 30):
        return True, "morning"
    if time(14, 30) <= start.time() and end.time() <= time(16, 30):
        return True, "afternoon"
    return False, "outside_session"


def load_mt5_bars(path: str | Path, *, timestamp_role: str | None = None) -> tuple[list[dict[str, Any]], Mt5ImportReport]:
    """Return validated canonical bars and an evidence report without writing data."""
    source_file = Path(path)
    if not source_file.is_file():
        raise Mt5ImportError(f"MT5 file does not exist: {source_file}")
    declared_role = (timestamp_role or "").strip().lower()
    if declared_role and declared_role not in {"open", "close"}:
        raise Mt5ImportError("timestamp_role must be open or close")
    checksum = _sha256(source_file)
    bars: list[dict[str, Any]] = []
    seen: set[tuple[str, str, datetime]] = set()
    for row_number, raw in enumerate(_read_rows(source_file), start=2):
        row = {str(key).strip().lower(): value for key, value in raw.items()}
        missing = _REQUIRED - set(row)
        if missing:
            raise Mt5ImportError(f"row {row_number}: missing columns {', '.join(sorted(missing))}")
        role = str(row.get("timestamp_role") or declared_role).strip().lower()
        if role not in {"open", "close"}:
            raise Mt5ImportError(f"row {row_number}: declare timestamp_role=open or close")
        if declared_role and row.get("timestamp_role") and role != declared_role:
            raise Mt5ImportError(f"row {row_number}: timestamp_role differs from command argument")
        symbol = str(row["symbol"]).strip().upper()
        if symbol not in SYMBOLS:
            raise Mt5ImportError(f"row {row_number}: unsupported symbol {symbol!r}; use exact SET symbols")
        interval, span = _timeframe(row["timeframe"], row_number)
        start = _timestamp(row["timestamp"], row.get("timezone"), role, span, row_number)
        end = start + span
        data_kind = DataKind.TRUE_1M_BAR if interval == "1m" else DataKind.BAR_30M
        contract = RuntimeDataContract(
            kind=data_kind, provenance="mt5_manual", source_data_time=end,
            # Data quality describes bar validity; manual provenance and the
            # volume caveat remain explicit in the unchanged serialized row.
            quality=DataQuality.HEALTHY,
        )
        contract.require(data_kind)
        end = contract.source_data_time
        if start.second or start.microsecond:
            raise Mt5ImportError(f"row {row_number}: timestamp must be aligned to a whole minute")
        key = (symbol, interval, start)
        if key in seen:
            raise Mt5ImportError(f"row {row_number}: duplicate symbol/timeframe/timestamp")
        seen.add(key)
        prices = {name: _number(row[name], name, row_number) for name in ("open", "high", "low", "close")}
        if prices["high"] < max(prices.values()) or prices["low"] > min(prices.values()):
            raise Mt5ImportError(f"row {row_number}: OHLC values are inconsistent")
        continuous, session = _is_set_continuous_bar(start, end)
        bars.append({
            "provider": "mt5",
            "source_type": "manual_import",
            "is_live": False,
            "timestamp": start.isoformat(),
            "bar_end": end.isoformat(),
            "trade_date": start.date().isoformat(),
            "symbol": symbol,
            "source_symbol": str(row.get("source_symbol") or row["symbol"]).strip(),
            "market": MARKET,
            "currency": CURRENCY,
            "interval": interval,
            **prices,
            "volume": _number(row["volume"], "volume", row_number, nonnegative=True),
            "tick_volume": None if row.get("tick_volume") in (None, "") else _number(row["tick_volume"], "tick_volume", row_number, nonnegative=True),
            "session": session,
            "is_set_trading_window": continuous,
            "is_complete": True,
            "timezone_verified": True,
            "source_timezone": str(row.get("timezone") or start.tzinfo),
            "raw_file": source_file.name,
            "raw_sha256": checksum,
            "source_row_number": row_number,
            "raw_record_id": f"mt5:{checksum}:{row_number}",
            "quality_flags": ["manual_import", "volume_semantics_unverified"],
        })
    if not bars:
        raise Mt5ImportError("MT5 file contains no candle rows")
    gaps = 0
    for _key, group in _groups(bars).items():
        group.sort(key=lambda item: item["timestamp"])
        interval = timedelta(minutes=int(group[0]["interval"][:-1]))
        previous: datetime | None = None
        previous_session: str | None = None
        for bar in group:
            current = datetime.fromisoformat(bar["timestamp"])
            session = bar["session"]
            session_boundary = (
                previous_session == "morning" and session == "afternoon"
                and previous is not None
                and previous + interval == previous.replace(hour=12, minute=30)
                and current == current.replace(hour=14, minute=30)
            )
            if previous and not session_boundary and current - previous > interval:
                gaps += 1
                bar["quality_flags"].append(f"gap_before_{int((current - previous).total_seconds() // 60)}m")
            previous = current
            previous_session = session
    report = Mt5ImportReport(
        file=source_file, sha256=checksum, rows=len(bars),
        symbols=tuple(sorted({bar["symbol"] for bar in bars})),
        timeframes=tuple(sorted({bar["interval"] for bar in bars})), gaps=gaps,
    )
    return bars, report


def _groups(bars: list[dict[str, Any]]) -> dict[tuple[str, str, str], list[dict[str, Any]]]:
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for bar in bars:
        groups.setdefault((bar["symbol"], bar["interval"], bar["trade_date"]), []).append(bar)
    return groups
