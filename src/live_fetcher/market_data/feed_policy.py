"""Shared collector/dashboard freshness policy and reviewed local settings."""

from __future__ import annotations

from datetime import datetime, time
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from .yfinance_source import SOURCE

THAI = ZoneInfo("Asia/Bangkok")
CONFIG = Path(__file__).resolve().parents[3] / "configs/live_market_data.json"


def hybrid_enabled() -> bool:
    return os.environ.get("LIVE_MARKET_DATA_MODE", "settrade") == "hybrid"


def load_settings(path: Path = CONFIG) -> dict:
    settings = json.loads(path.read_text())
    for name, low, high in (
        ("poll_seconds", 60, 300), ("request_timeout_seconds", 1, 30),
        ("max_yahoo_lag_seconds", 60, 3600), ("failure_threshold", 1, 10),
        ("recovery_threshold", 1, 10), ("retry_seconds", 60, 3600),
        ("rate_limit_retry_seconds", 60, 3600),
    ):
        value = settings.get(name)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"invalid collector setting: {name}")
    sessions = settings.get("sessions")
    if not isinstance(sessions, list) or len(sessions) != 2:
        raise ValueError("two SET sessions are required")
    if [session.get("name") for session in sessions] != ["morning", "afternoon"]:
        raise ValueError("SET sessions must be morning then afternoon")
    previous = time.min
    for session in sessions:
        start, end, drain = (time.fromisoformat(session[k]) for k in ("start", "end", "drain_until"))
        if not previous < start < end <= drain or session["name"] not in {"morning", "afternoon"}:
            raise ValueError("invalid SET collection windows")
        previous = drain
    return settings


def stamp(value) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
        return parsed if isinstance(parsed, datetime) and parsed.utcoffset() is not None else None
    except ValueError:
        return None


def fresh(value, now: datetime, seconds: int) -> bool:
    parsed = stamp(value)
    return bool(parsed and parsed.astimezone(THAI).date() == now.astimezone(THAI).date()
                and 0 <= (now - parsed).total_seconds() <= seconds)


def choose_source(primary_time, fallback_time, *, now: datetime, historical: bool = False,
                  settings: dict | None = None) -> str:
    config = settings or load_settings()
    primary, fallback = stamp(primary_time), stamp(fallback_time)
    if primary and (historical or fresh(primary, now, config["max_yahoo_lag_seconds"])):
        return SOURCE
    if fresh(fallback, now, 180):
        return "settrade_web"
    if primary and (fallback is None or primary >= fallback):
        return SOURCE
    return "settrade_web"
