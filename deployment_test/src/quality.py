"""Normalize and inspect Oanor quote snapshots or OHLCV rows."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo


REQUIRED_FIELDS = ("datetime", "open", "high", "low", "close", "volume")


def _parse_datetime(value: Any, timezone: ZoneInfo) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed.replace(tzinfo=timezone) if parsed.tzinfo is None else parsed.astimezone(timezone)


def normalize_values(payload: dict[str, Any], timezone_name: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Return ascending rows from a SET response or the legacy fixture shape.

    SET market-data responses are snapshots: ``last`` is the observed price and
    ``totalVolume`` is cumulative for the session.  The daily OHLC fields are
    retained as metadata and are not used as minute-bar OHLC.
    """
    timezone = ZoneInfo(timezone_name)
    values: Any = payload.get("values")
    if not isinstance(values, list):
        values = payload.get("data")
    if isinstance(values, dict):
        for key in ("values", "data", "stocks", "quotes", "items", "results"):
            nested = values.get(key)
            if isinstance(nested, list):
                values = nested
                break
        else:
            values = [values]
    if not isinstance(values, list):
        return [], ["response has no quote/value list"]

    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    for index, value in enumerate(values):
        if not isinstance(value, dict):
            errors.append(f"row {index} is not an object")
            continue
        if value.get("datetime") in (None, "") and value.get("time") not in (None, ""):
            value = {**value, "datetime": value["time"]}
        is_snapshot = value.get("last") not in (None, "")
        daily_open = value.get("open")
        daily_high = value.get("high")
        daily_low = value.get("low")
        if is_snapshot:
            value = {
                **value,
                "open": value["last"],
                "high": value["last"],
                "low": value["last"],
                "close": value["last"],
                "volume": value.get("totalVolume", value.get("volume")),
            }
        missing = [field for field in REQUIRED_FIELDS if value.get(field) in (None, "")]
        if missing:
            errors.append(f"row {index} missing {','.join(missing)}")
            continue
        try:
            rows.append(
                {
                    "timestamp": _parse_datetime(value["datetime"], timezone),
                    "open": float(value["open"]),
                    "high": float(value["high"]),
                    "low": float(value["low"]),
                    "close": float(value["close"]),
                    "volume": float(value["volume"]),
                    "is_snapshot": is_snapshot,
                    "cumulative_volume": float(value["volume"]) if is_snapshot else None,
                    "daily_open": float(daily_open) if is_snapshot and daily_open not in (None, "") else None,
                    "daily_high": float(daily_high) if is_snapshot and daily_high not in (None, "") else None,
                    "daily_low": float(daily_low) if is_snapshot and daily_low not in (None, "") else None,
                }
            )
        except (TypeError, ValueError) as error:
            errors.append(f"row {index} parse error: {error}")
    return sorted(rows, key=lambda row: row["timestamp"]), errors


def _session_index(moment: datetime, sessions: list[dict[str, str]]) -> int | None:
    local_time = moment.timetz().replace(tzinfo=None)
    for index, session in enumerate(sessions):
        start = time.fromisoformat(session["start"])
        end = time.fromisoformat(session["end"])
        if start <= local_time < end:
            return index
    return None


def inspect_rows(
    rows: list[dict[str, Any]],
    *,
    interval_minutes: int,
    sessions: list[dict[str, str]],
) -> dict[str, Any]:
    """Inspect duplicates, invalid OHLCV, and within-session 1-minute gaps."""
    timestamps = [row["timestamp"] for row in rows]
    duplicate_count = len(timestamps) - len(set(timestamps))
    invalid_ohlcv = sum(
        row["low"] > min(row["open"], row["close"])
        or row["high"] < max(row["open"], row["close"])
        or row["high"] < row["low"]
        or row["volume"] < 0
        for row in rows
    )
    out_of_session_count = sum(_session_index(row["timestamp"], sessions) is None for row in rows)
    expected_delta = timedelta(minutes=interval_minutes)
    missing_count = 0
    for left, right in zip(rows, rows[1:]):
        left_session = _session_index(left["timestamp"], sessions)
        same_session = (
            left["timestamp"].date() == right["timestamp"].date()
            and left_session == _session_index(right["timestamp"], sessions)
            and left_session is not None
        )
        if same_session and right["timestamp"] - left["timestamp"] > expected_delta:
            missing_count += int((right["timestamp"] - left["timestamp"]) / expected_delta) - 1
    return {
        "row_count": len(rows),
        "duplicate_count": duplicate_count,
        "missing_count": missing_count,
        "invalid_ohlcv_count": invalid_ohlcv,
        "out_of_session_count": out_of_session_count,
        "latest_data_time": rows[-1]["timestamp"].isoformat() if rows else None,
    }
