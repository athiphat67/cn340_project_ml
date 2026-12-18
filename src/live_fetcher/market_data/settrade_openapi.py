"""Settrade Open API 1-minute candles: a secondary source for the delayed Yahoo tail.

Optional by design. Without the four ``SETTRADE_*`` environment variables every
call returns ``NOT_CONFIGURED`` and the system runs on Yahoo/MT5 alone.

Safety: the SDK's timestamp convention is not documented, so each fetch is
aligned against Yahoo bars of the same day before anything is stored. Rows are
written only when closes match Yahoo at one clear minute offset and the volume
scale agrees; otherwise the fetch is rejected and nothing changes. The merge
(``source_merge``) uses Settrade only for minutes after the last Yahoo bar.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import statistics
from typing import Any, Callable, Iterable
from zoneinfo import ZoneInfo

THAI = ZoneInfo("Asia/Bangkok")
SOURCE = "settrade_open_api_1m"
ENV_NAMES = ("SETTRADE_APP_ID", "SETTRADE_APP_SECRET", "SETTRADE_BROKER_ID", "SETTRADE_APP_CODE")
SESSIONS = ((time(10, 0), time(12, 30)), (time(14, 0), time(16, 30)))
OFFSETS = (0, -1, 1)          # minutes added to the provider time to get bar open
MIN_OVERLAP = 15              # Yahoo minutes needed to verify alignment
MIN_MATCH = 0.9               # share of equal closes at the chosen offset
VOLUME_RATIO = (0.5, 2.0)     # median Settrade/Yahoo volume on matched minutes
ROOT = Path(__file__).resolve().parents[3]
ALIGNMENT_PATH = ROOT / "outputs/settrade_open_api/alignment.json"

_market_data = None


def configured(env: dict[str, str] | None = None) -> bool:
    env = os.environ if env is None else env
    return all(env.get(name) for name in ENV_NAMES)


def _client():
    """Create the SDK client once per process; credentials come only from env."""
    global _market_data
    if _market_data is None:
        from settrade_v2 import Investor
        investor = Investor(app_id=os.environ["SETTRADE_APP_ID"], app_secret=os.environ["SETTRADE_APP_SECRET"],
                            broker_id=os.environ["SETTRADE_BROKER_ID"], app_code=os.environ["SETTRADE_APP_CODE"],
                            is_auto_queue=False)
        _market_data = investor.MarketData()
    return _market_data


def parse_time(value: Any) -> datetime:
    """Epoch seconds/milliseconds or ISO text; naive text is Bangkok time."""
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.strip().lstrip("-").isdigit()):
        number = float(value)
        number = number / 1000 if number > 1e11 else number
        return datetime.fromtimestamp(number, timezone.utc).astimezone(THAI)
    parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    return (parsed.replace(tzinfo=THAI) if parsed.tzinfo is None else parsed).astimezone(THAI)


def extract_candles(payload: Any) -> list[dict[str, Any]]:
    """Accept column lists (``time``/``open``/...) or a list of candle objects."""
    if isinstance(payload, dict):
        for key in ("candlesticks", "candles", "data", "result"):
            if isinstance(payload.get(key), (list, dict)):
                found = extract_candles(payload[key])
                if found:
                    return found
        time_key = next((k for k in ("time", "timestamp", "datetime") if isinstance(payload.get(k), list)), None)
        if time_key and all(isinstance(payload.get(k), list) for k in ("open", "high", "low", "close", "volume")):
            n = min(len(payload[k]) for k in (time_key, "open", "high", "low", "close", "volume"))
            return [{"time": payload[time_key][i], **{k: payload[k][i] for k in ("open", "high", "low", "close", "volume")}}
                    for i in range(n)]
        return []
    if isinstance(payload, list):
        out = []
        for item in payload:
            if isinstance(item, dict):
                low = {str(k).lower(): v for k, v in item.items()}
                stamp = next((low[k] for k in ("time", "timestamp", "datetime", "date") if k in low), None)
                if stamp is not None and all(k in low for k in ("open", "high", "low", "close", "volume")):
                    out.append({"time": stamp, **{k: low[k] for k in ("open", "high", "low", "close", "volume")}})
        return out
    return []


def _in_session(moment: datetime) -> bool:
    clock = moment.time().replace(tzinfo=None)
    return any(begin <= clock < end for begin, end in SESSIONS)


def _candidates(candles: Iterable[dict[str, Any]], day: date) -> list[tuple[datetime, dict[str, float]]]:
    rows = []
    for candle in candles:
        try:
            stamp = parse_time(candle["time"]).replace(second=0, microsecond=0)
            values = {k: float(candle[k]) for k in ("open", "high", "low", "close", "volume")}
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        rows.append((stamp, values))
    return [(s, v) for s, v in rows if s.date() == day or (s - timedelta(minutes=1)).date() == day]


def align(candidates: list[tuple[datetime, dict[str, float]]], yahoo: dict[datetime, dict[str, float]]) -> dict[str, Any]:
    """Pick the minute offset where Settrade closes equal Yahoo closes."""
    scores = []
    for offset in OFFSETS:
        shift = timedelta(minutes=offset)
        pairs = [(v, yahoo[s + shift]) for s, v in candidates if s + shift in yahoo]
        matched = [(a, b) for a, b in pairs if abs(a["close"] - b["close"]) < 1e-6]
        scores.append({"offset": offset, "overlap": len(pairs), "matched": len(matched), "pairs": matched})
    best = max(scores, key=lambda item: item["matched"])
    detail = {"scores": [{k: v for k, v in s.items() if k != "pairs"} for s in scores]}
    if best["overlap"] < MIN_OVERLAP:
        return {**detail, "status": "UNVERIFIED", "reason": "too_few_yahoo_minutes"}
    if best["matched"] < MIN_MATCH * best["overlap"] or sum(s["matched"] == best["matched"] for s in scores) > 1:
        return {**detail, "status": "REJECTED", "reason": "closes_do_not_match_yahoo"}
    ratios = [a["volume"] / b["volume"] for a, b in best["pairs"] if b["volume"] > 0 and a["volume"] > 0]
    ratio = statistics.median(ratios) if ratios else None
    if ratio is not None and not VOLUME_RATIO[0] <= ratio <= VOLUME_RATIO[1]:
        return {**detail, "status": "REJECTED", "reason": "volume_scale_mismatch", "volume_ratio": ratio}
    return {**detail, "status": "VERIFIED", "offset": best["offset"], "volume_ratio": ratio}


def _load_alignment(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def to_rows(candidates, symbol: str, offset: int, received_at: datetime) -> list[dict[str, Any]]:
    """Valid regular-session bars that had closed before the fetch."""
    rows = []
    for stamp, v in candidates:
        start = stamp + timedelta(minutes=offset)
        o, h, l, c, vol = (v[k] for k in ("open", "high", "low", "close", "volume"))
        if (not _in_session(start) or start + timedelta(minutes=1) > received_at
                or min(o, h, l, c) <= 0 or vol < 0 or h < max(o, l, c) or l > min(o, h, c)):
            continue
        digest = hashlib.sha256(json.dumps([SOURCE, symbol, start.isoformat(), o, h, l, c, vol],
                                           separators=(",", ":")).encode()).hexdigest()
        rows.append({"source": SOURCE, "symbol": symbol, "source_symbol": symbol,
                     "timestamp": start.isoformat(), "bar_end": (start + timedelta(minutes=1)).isoformat(),
                     "trade_date": start.date().isoformat(), "open": o, "high": h, "low": l, "close": c,
                     "volume": vol, "received_at": received_at.astimezone(timezone.utc).isoformat(),
                     "content_hash": digest, "data_kind": "provider_1m_bar", "quality": "degraded",
                     "is_complete": True})
    return rows


def _fetch(market_data, symbol: str, day: date) -> Any:
    start, end = f"{day.isoformat()}T09:55", f"{day.isoformat()}T16:35"
    try:
        payload = market_data.get_candlestick(symbol=symbol, interval="1m", start=start, end=end)
        if extract_candles(payload):
            return payload
    except Exception:
        pass
    return market_data.get_candlestick(symbol=symbol, interval="1m", limit=400)


def refresh(store, symbols: Iterable[str], day: date, *, now: datetime | None = None,
            market_data=None, env: dict[str, str] | None = None,
            alignment_path: Path = ALIGNMENT_PATH, clock: Callable[[], datetime] | None = None) -> dict[str, Any]:
    """Fetch today's candles, verify them against Yahoo, and append new revisions."""
    if market_data is None and not configured(env):
        return {"status": "NOT_CONFIGURED"}
    market_data = market_data or _client()
    saved = _load_alignment(alignment_path)
    result: dict[str, Any] = {"status": "PASS", "symbols": {}, "appended": 0}
    for symbol in symbols:
        try:
            payload = _fetch(market_data, symbol, day)
            received_at = (clock or (lambda: datetime.now(THAI)))()
            candidates = _candidates(extract_candles(payload), day)
            yahoo = {datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00")).astimezone(THAI):
                     {k: float(r[k]) for k in ("close", "volume")}
                     for r in store.provider_bar_rows(symbol, trade_date=day.isoformat())}
            check = align(candidates, yahoo)
            if check["status"] == "UNVERIFIED" and symbol in saved:
                check = {**check, "status": "VERIFIED", "offset": saved[symbol]["offset"],
                         "verified_on": saved[symbol]["day"]}
            if check["status"] != "VERIFIED":
                result["symbols"][symbol] = {"status": check["status"], "reason": check.get("reason"),
                                             "candles": len(candidates)}
                continue
            if "verified_on" not in check:
                saved[symbol] = {"offset": check["offset"], "day": day.isoformat()}
            rows = [r for r in to_rows(candidates, symbol, check["offset"], received_at)
                    if r["trade_date"] == day.isoformat()]
            appended = store.append_provider_bars(rows) if rows else 0
            result["appended"] += appended
            result["symbols"][symbol] = {"status": "PASS", "offset": check["offset"], "rows": len(rows),
                                         "appended": appended, "last_bar": rows[-1]["timestamp"] if rows else None}
        except Exception as error:  # one symbol must not stop the others
            result["symbols"][symbol] = {"status": "FAILED", "error": f"{type(error).__name__}: {error}"[:300]}
    if any(item["status"] != "PASS" for item in result["symbols"].values()):
        result["status"] = "PARTIAL"
    try:
        alignment_path.parent.mkdir(parents=True, exist_ok=True)
        alignment_path.write_text(json.dumps(saved, indent=2), encoding="utf-8")
    except OSError:
        pass
    return result
