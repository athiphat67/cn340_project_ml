"""Unadjusted, source-isolated Yahoo minute bars; never official SET actuals."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
import hashlib
import json
import logging
import math
import os
from threading import get_ident
from time import sleep as _sleep
from typing import Callable
from zoneinfo import ZoneInfo

from .. import SYMBOLS
from ..prediction.trading_calendar import load_calendar

SOURCE = "yahoo_chart_1m"
THAI = ZoneInfo("Asia/Bangkok")
INCREMENTAL_OVERLAP = timedelta(minutes=5)
YAHOO_MODEL_SYMBOLS = tuple(dict.fromkeys((*SYMBOLS, "KKP", "TISCO")))


def in_bar_window(stamp: datetime) -> bool:
    clock = stamp.astimezone(THAI).time().replace(tzinfo=None)
    return time(10, 0) <= clock < time(12, 30) or time(14, 0) <= clock < time(16, 30)


def normalize_bars(frame, symbol: str, *, received_at: datetime) -> tuple[list[dict], int]:
    """Reject ambiguous/invalid bars; completeness means an elapsed provider interval only."""
    import pandas as pd

    if symbol not in YAHOO_MODEL_SYMBOLS or received_at.tzinfo is None:
        raise ValueError("invalid symbol or receipt timezone")
    if frame.empty:
        return [], 0
    if not isinstance(frame.index, pd.DatetimeIndex) or frame.index.tz is None:
        raise ValueError("Yahoo bars require timezone-aware timestamps")
    required = ["Open", "High", "Low", "Close", "Volume"]
    if not set(required) <= set(frame.columns):
        raise ValueError("Yahoo bars are missing OHLCV columns")
    duplicates = frame.index.duplicated(keep=False)
    rows, invalid = [], 0
    trade_date = received_at.astimezone(THAI).date()
    if not load_calendar().is_trading_day(trade_date):
        return [], 0
    for duplicate, (stamp, values) in zip(duplicates, frame.iterrows()):
        local = stamp.to_pydatetime().astimezone(THAI)
        end = local + timedelta(minutes=1)
        if duplicate or local.second or local.microsecond:
            invalid += 1
            continue
        if local.date() != trade_date or not in_bar_window(local) or end > received_at:
            continue
        try:
            numbers = [float(values[name]) for name in required]
        except (TypeError, ValueError, OverflowError):
            invalid += 1
            continue
        o, h, low, close, volume = numbers
        if (not all(math.isfinite(value) for value in numbers) or min(o, h, low, close) <= 0
                or volume < 0 or h < max(o, low, close) or low > min(o, h, close)):
            invalid += 1
            continue
        payload = [SOURCE, symbol, local.isoformat(), *numbers]
        digest = hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()
        rows.append({
            "source": SOURCE, "symbol": symbol, "source_symbol": symbol + ".BK",
            "timestamp": local.isoformat(), "bar_end": end.isoformat(),
            "trade_date": local.date().isoformat(),
            "open": o, "high": h, "low": low, "close": close, "volume": volume,
            "received_at": received_at.astimezone(UTC).isoformat(), "content_hash": digest,
            "data_kind": "provider_1m_bar", "quality": "degraded", "is_complete": True,
        })
    return sorted(rows, key=lambda row: row["timestamp"]), invalid


def _history(ticker: str, *, session=None, **kwargs):
    import yfinance as yf

    session = session or _new_rate_limit_session()
    return yf.Ticker(ticker, session=session).history(**kwargs)


def _guarded_session_type(session_type):
    """Create a session-local guard so yfinance cannot retry a 429 via another cookie strategy."""
    class StopOnRateLimitSession(session_type):
        def request(self, *args, **kwargs):
            response = super().request(*args, **kwargs)
            if getattr(response, "status_code", None) == 429:
                from yfinance.exceptions import YFRateLimitError

                raise YFRateLimitError()
            return response

    return StopOnRateLimitSession


def _new_rate_limit_session():
    """Build a yfinance-compatible session that aborts at the first HTTP 429."""
    if os.environ.get("YF_DISABLE_CURL_CFFI", "").lower() not in {"1", "true", "yes"}:
        try:
            from curl_cffi.requests import Session

            return _guarded_session_type(Session)(impersonate="chrome")
        except ImportError:
            pass
    import requests

    session = _guarded_session_type(requests.Session)()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "*/*", "Accept-Language": "en-US,en;q=0.5",
    })
    return session


def _is_rate_limit_error(error: Exception) -> bool:
    """Recognize yfinance's 429 exception and HTTP errors without exposing details."""
    name = type(error).__name__.lower().replace("_", "")
    if "ratelimit" in name:
        return True
    for response in (getattr(error, "response", None), getattr(error, "resp", None)):
        if getattr(response, "status_code", None) == 429 or getattr(response, "status", None) == 429:
            return True
    return False


class YahooSource:
    source_id = SOURCE

    def __init__(self, *, history: Callable = _history, timeout: float = 10,
                 clock: Callable = lambda: datetime.now(UTC), max_attempts: int = 2,
                 backoff_seconds: float = 0.5, sleeper: Callable = _sleep):
        if type(max_attempts) is not int or not 1 <= max_attempts <= 3:
            raise ValueError("Yahoo fetch max_attempts must be between 1 and 3")
        if not math.isfinite(backoff_seconds) or backoff_seconds < 0:
            raise ValueError("Yahoo fetch backoff_seconds must be finite and nonnegative")
        self.history, self.timeout, self.clock = history, timeout, clock
        self.max_attempts, self.backoff_seconds, self.sleeper = max_attempts, backoff_seconds, sleeper
        self._last_bar_at: dict[str, datetime] = {}
        self._session = None

    def _history_since(self, symbol: str) -> dict:
        now = self.clock().astimezone(THAI)
        previous = self._last_bar_at.get(symbol)
        day_start = datetime.combine(now.date(), time(9, 55), THAI)
        if previous:
            start = max(day_start, previous - INCREMENTAL_OVERLAP)
        else:
            start = day_start
        return {"start": start, "interval": "1m", "auto_adjust": False,
                "back_adjust": False, "repair": False, "prepost": False,
                "keepna": True, "timeout": self.timeout}

    def fetch(self, symbols: tuple[str, ...]) -> dict:
        if not symbols or len(set(symbols)) != len(symbols) or any(s not in YAHOO_MODEL_SYMBOLS for s in symbols):
            raise ValueError("unsupported Yahoo symbol selection")
        bars, errors, invalid_rows = {}, {}, {}
        cursor_updates = {}
        batch_error = None
        for symbol in symbols:
            rows, invalid, category = [], 0, None
            for attempt in range(self.max_attempts):
                crumb_rate_limited = False

                class CrumbRateLimitHandler(logging.Handler):
                    def emit(self, record):
                        nonlocal crumb_rate_limited
                        message = record.getMessage().lower()
                        if (get_ident() == request_thread and "crumb" in message
                                and ("429" in message or "rate-limit" in message or "rate limited" in message)):
                            crumb_rate_limited = True
                            from yfinance.exceptions import YFRateLimitError

                            raise YFRateLimitError()

                logger = logging.getLogger("yfinance")
                request_thread = get_ident()
                handler = CrumbRateLimitHandler()
                logger.addHandler(handler)
                try:
                    history_options = self._history_since(symbol)
                    if self.history is _history:
                        if self._session is None:
                            self._session = _new_rate_limit_session()
                        frame = self.history(symbol + ".BK", session=self._session, **history_options)
                    else:
                        frame = self.history(symbol + ".BK", **history_options)
                    rows, invalid = normalize_bars(frame, symbol, received_at=self.clock())
                    category = None
                except Exception as error:
                    rows, invalid = [], 0
                    category = "rate_limit" if _is_rate_limit_error(error) else "provider_error"
                finally:
                    logger.removeHandler(handler)

                if crumb_rate_limited or category == "rate_limit":
                    # A 429 must stop the batch; retrying can worsen the provider limit.
                    category = "rate_limit"
                    break
                if rows:
                    break
                if category and attempt + 1 < self.max_attempts:
                    self.sleeper(min(self.backoff_seconds * (2 ** attempt), 2.0))
                elif category is None and attempt + 1 < self.max_attempts:
                    # An empty delayed response can become available on one bounded retry.
                    self.sleeper(min(self.backoff_seconds * (2 ** attempt), 2.0))

            if category == "rate_limit":
                # yfinance may continue with a crumb-less request after its crumb
                # endpoint returned 429; discard that request's potentially stale data.
                errors[symbol] = "rate_limit"
                batch_error = "rate_limit"
                break

            bars[symbol] = rows
            invalid_rows[symbol] = invalid
            if rows:
                latest = max(datetime.fromisoformat(row["timestamp"]) for row in rows)
                cursor_updates[symbol] = max(latest, self._last_bar_at.get(symbol, latest))
            if category:
                errors[symbol] = category
            elif not rows:
                errors[symbol] = "unavailable"

        return {"bars": bars, "errors": errors, "invalid_rows": invalid_rows,
                "_cursor_updates": cursor_updates,
                **({"batch_error": batch_error} if batch_error else {})}

    def confirm_persisted(self, result: dict) -> None:
        """Advance in-memory incremental cursors only after storage confirms the append."""
        for symbol, timestamp in result.get("_cursor_updates", {}).items():
            self._last_bar_at[symbol] = max(timestamp, self._last_bar_at.get(symbol, timestamp))
