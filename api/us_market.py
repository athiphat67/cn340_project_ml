"""Secure, read-only Alpaca IEX stock bars for the dashboard."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from copy import deepcopy
import hashlib
from http.server import BaseHTTPRequestHandler
import json
import math
import os
import re
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

from api._http import send_json

DATA_URL = "https://data.alpaca.markets/v2/stocks/{symbol}/bars"
TICKER_PATTERN = re.compile(r"^[A-Z][A-Z0-9.-]{0,9}$")
_CACHE: dict[tuple[str, str], tuple[float, int, dict]] = {}
_CACHE_LOCK = threading.Lock()


def configured_symbols(environ: dict[str, str] | None = None) -> list[str]:
    env = os.environ if environ is None else environ
    raw = env.get("DASHBOARD_US_SYMBOLS", "AAPL")
    symbols = list(dict.fromkeys(value.strip().upper() for value in raw.split(",") if value.strip()))
    return [symbol for symbol in symbols if TICKER_PATTERN.fullmatch(symbol)]


def _error(status: int, reason: str) -> tuple[int, dict]:
    return status, {
        "status": "unavailable", "provider": "alpaca", "feed": "iex",
        "source": "alpaca_iex", "market": "US", "currency": "USD",
        "timezone": "America/New_York", "session": "unknown", "reason": reason, "bars": [],
    }


def _read_us_market_uncached(
    query: dict[str, list[str]], *, environ: dict[str, str] | None = None,
    opener=urlopen, now: datetime | None = None,
) -> tuple[int, dict]:
    env = os.environ if environ is None else environ
    symbols = configured_symbols(env)
    requested = (query.get("symbol", [symbols[0] if symbols else ""])[0] or "").upper()
    if not symbols or requested not in symbols:
        return _error(400, "unsupported_symbol")
    key, secret = env.get("ALPACA_API_KEY"), env.get("ALPACA_API_SECRET")
    if not key or not secret:
        return 200, {
            "status": "unavailable", "provider": "alpaca", "feed": "iex",
            "source": "alpaca_iex", "market": "US", "currency": "USD",
            "timezone": "America/New_York", "session": "unknown", "symbol": requested,
            "reason": "credentials_required", "bars": [],
        }

    checked = now or datetime.now(UTC)
    if checked.tzinfo is None:
        return _error(500, "invalid_server_clock")
    checked = checked.astimezone(UTC)
    params = urlencode({
        "timeframe": "1Min", "limit": "60", "feed": "iex", "sort": "desc",
        "start": (checked - timedelta(days=7)).isoformat(), "end": checked.isoformat(),
        "adjustment": "raw",
    })
    request = Request(DATA_URL.format(symbol=requested) + "?" + params, headers={
        "Accept": "application/json", "APCA-API-KEY-ID": key,
        "APCA-API-SECRET-KEY": secret,
    })
    try:
        with opener(request, timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        reason = "provider_rejected_credentials" if error.code == 401 else "provider_access_denied" if error.code == 403 else "provider_rate_limited" if error.code == 429 else "provider_error"
        return _error(502, reason)
    except (TimeoutError, URLError, OSError, UnicodeDecodeError, json.JSONDecodeError):
        return _error(502, "provider_unavailable")

    if not isinstance(payload, dict) or "bars" not in payload or not isinstance(payload["bars"], list):
        return _error(502, "invalid_provider_response")
    rows = []
    seen: set[str] = set()
    for item in payload.get("bars", []):
        try:
            if not isinstance(item, dict):
                raise ValueError("bar is not an object")
            timestamp = datetime.fromisoformat(str(item["t"]).replace("Z", "+00:00"))
            if timestamp.tzinfo is None:
                raise ValueError("timestamp has no timezone")
            stamp = timestamp.astimezone(UTC)
            if stamp.second or stamp.microsecond:
                raise ValueError("timestamp is not aligned to the minute")
            stamp_text = stamp.isoformat()
            if stamp_text in seen or stamp > checked:
                raise ValueError("duplicate or future bar")
            seen.add(stamp_text)
            raw_values = [item[key] for key in ("o", "h", "l", "c", "v")]
            if any(isinstance(value, bool) for value in raw_values):
                raise ValueError("boolean numeric value")
            values = {name: float(item[key]) for name, key in (("open", "o"), ("high", "h"), ("low", "l"), ("close", "c"))}
            volume = float(item["v"])
            if not all(math.isfinite(value) and value > 0 for value in values.values()) or not math.isfinite(volume) or volume < 0:
                raise ValueError("invalid numeric value")
            if values["high"] < max(values["open"], values["close"], values["low"]) or values["low"] > min(values["open"], values["close"], values["high"]):
                raise ValueError("invalid OHLC range")
            if stamp + timedelta(minutes=1) > checked:
                continue  # Alpaca timestamps identify the start of a minute bar.
            rows.append({"timestamp": stamp_text, **values, "volume": volume, "source": "alpaca_iex"})
        except (KeyError, TypeError, ValueError, OverflowError):
            return _error(502, "invalid_provider_response")
    rows.sort(key=lambda row: row["timestamp"])
    latest = datetime.fromisoformat(rows[-1]["timestamp"]) if rows else None
    age = max(0, int((checked - latest).total_seconds())) if latest else None
    return 200, {
        "status": "available" if rows else "no_data", "provider": "alpaca",
        "feed": "iex", "source": "alpaca_iex", "market": "US", "currency": "USD",
        "timezone": "America/New_York", "session": "unknown", "symbol": requested, "bars": rows,
        "checked_at": checked.isoformat(), "age_seconds": age,
        "reason": None if rows else "no_bars_returned",
    }


def read_us_market(
    query: dict[str, list[str]], *, environ: dict[str, str] | None = None,
    opener=urlopen, now: datetime | None = None,
) -> tuple[int, dict]:
    """Read IEX bars with bounded per-symbol caching for page/manual refreshes."""
    env = os.environ if environ is None else environ
    symbols = configured_symbols(env)
    requested = (query.get("symbol", [symbols[0] if symbols else ""])[0] or "").upper()
    key, secret = env.get("ALPACA_API_KEY"), env.get("ALPACA_API_SECRET")
    if requested not in symbols or not key or not secret or opener is not urlopen:
        return _read_us_market_uncached(query, environ=env, opener=opener, now=now)
    credential_fingerprint = hashlib.sha256(f"{key}\0{secret}".encode()).hexdigest()
    cache_key = (requested, credential_fingerprint)
    with _CACHE_LOCK:
        cached = _CACHE.get(cache_key)
        if cached and cached[0] > time.monotonic():
            return cached[1], deepcopy(cached[2])
        result = _read_us_market_uncached(query, environ=env, opener=opener, now=now)
        ttl = 55 if result[0] == 200 else 5
        _CACHE[cache_key] = (time.monotonic() + ttl, result[0], deepcopy(result[1]))
        while len(_CACHE) > 64:
            _CACHE.pop(next(iter(_CACHE)))
        return result


class handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        status, payload = read_us_market(parse_qs(urlsplit(self.path).query))
        send_json(self, status, payload)
