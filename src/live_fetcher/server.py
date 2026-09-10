"""Tiny HTTP server for cron fetches and the live health dashboard."""

from __future__ import annotations

from datetime import UTC, datetime, time
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from . import SESSIONS, SYMBOLS, TIMEZONE
from .fetch_once import fetch_once, floor_candle
from .runtime import make_client, make_storage, missing_environment
from .supabase_storage import StorageError, SupabaseStorage


THAI_TIMEZONE = ZoneInfo(TIMEZONE)
STALE_AFTER_SECONDS = 180

DASHBOARD = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>SET Live Fetcher Health</title>
  <style>
    :root { color-scheme: dark; font-family: system-ui, sans-serif; background: #0b1020; color: #e8ecf4; }
    body { max-width: 980px; margin: auto; padding: 28px 18px; }
    header { display: flex; justify-content: space-between; gap: 20px; align-items: end; flex-wrap: wrap; }
    h1 { margin: 0; font-size: clamp(1.6rem, 4vw, 2.5rem); }
    .muted { color: #9da8bd; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px; margin-top: 24px; }
    .card { background: #151c2f; border: 1px solid #28324a; border-radius: 14px; padding: 20px; }
    .card-head { display: flex; justify-content: space-between; align-items: center; }
    h2 { margin: 0; }
    .badge { border-radius: 999px; padding: 5px 10px; font-size: .78rem; font-weight: 750; }
    .HEALTHY { background: #123d2b; color: #6ee7a8; }
    .MARKET_CLOSED { background: #26334d; color: #b9c7e5; }
    .STALE, .NO_DATA { background: #4a3613; color: #f9cb72; }
    .ERROR { background: #4a1e27; color: #ff9cae; }
    dl { display: grid; grid-template-columns: 1fr 1.2fr; gap: 9px 14px; margin: 20px 0 0; }
    dt { color: #9da8bd; } dd { margin: 0; overflow-wrap: anywhere; text-align: right; }
    .candles { margin-top: 18px; border-top: 1px solid #28324a; padding-top: 14px; }
    .candles h3 { margin: 0 0 10px; font-size: .95rem; }
    .candle-row { display: flex; justify-content: space-between; gap: 12px; padding: 4px 0; }
    .ready { color: #6ee7a8; } .missing { color: #f9cb72; }
    .toolbar { margin-top: 22px; display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
    select { background: #151c2f; color: #e8ecf4; border: 1px solid #3b4968; border-radius: 8px; padding: 8px 12px; font: inherit; }
    .chart { margin-top: 20px; overflow: hidden; }
    .chart svg { width: 100%; height: 220px; display: block; background: #10172a; border-radius: 10px; }
    .chart-note { color: #9da8bd; font-size: .8rem; margin-top: 8px; }
    footer { margin-top: 20px; padding-top: 16px; border-top: 1px solid #28324a; display: flex; gap: 20px; flex-wrap: wrap; }
  </style>
</head>
<body>
  <header><div><h1>SET Live Fetcher</h1><div class="muted">Oanor polling-derived data · not official minute OHLCV</div></div><div id="overall">Loading…</div></header>
  <div class="toolbar"><label for="interval">Chart timeframe</label><select id="interval"><option value="5m">5m</option><option value="10m" selected>10m</option><option value="30m">30m</option></select><span class="muted">Latest complete candles · auto-refresh 45s</span></div>
  <main class="grid" id="cards"></main>
  <footer><span>Database: <strong id="database">—</strong></span><span>Dashboard updated: <strong id="updated">—</strong></span></footer>
  <script>
    const fields = [
      ['Last source data', 'last_source_data_time', true],
      ['Observation minute', 'last_observation_time', true],
      ['Last received', 'last_successful_received_time', true],
      ['Latency', 'latency_ms', false, ' ms'],
      ['Data delay', 'data_delay_seconds', false, ' s'],
      ['Last complete 10m bar', 'last_complete_bar_end', true],
      ['Candle ready', 'candle_ready'],
      ['Last error', 'error']
    ];
    function value(v, asTime, suffix='') {
      if (v === null || v === undefined || v === '') return '—';
      if (asTime) return new Intl.DateTimeFormat('en-GB', {dateStyle:'medium', timeStyle:'medium', timeZone:'Asia/Bangkok'}).format(new Date(v));
      return String(v) + suffix;
    }
    function drawChart(container, candles) {
      const width = 760, height = 220, pad = 18;
      if (!candles.length) { container.textContent = 'No complete candles yet'; container.className = 'chart-note'; return; }
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
      const prices = candles.flatMap(c => [Number(c.high), Number(c.low)]);
      const max = Math.max(...prices), min = Math.min(...prices), span = max - min || 1;
      const y = price => height - pad - ((price - min) / span) * (height - pad * 2);
      const step = (width - pad * 2) / candles.length;
      candles.forEach((c, i) => {
        const x = pad + step * i + step / 2;
        const open = Number(c.open), close = Number(c.close), high = Number(c.high), low = Number(c.low);
        const wick = document.createElementNS('http://www.w3.org/2000/svg', 'line');
        wick.setAttribute('x1', x); wick.setAttribute('x2', x); wick.setAttribute('y1', y(high)); wick.setAttribute('y2', y(low));
        wick.setAttribute('stroke', close >= open ? '#6ee7a8' : '#ff9cae'); wick.setAttribute('stroke-width', '1.2'); svg.append(wick);
        const body = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
        const top = y(Math.max(open, close)), bottom = y(Math.min(open, close));
        body.setAttribute('x', x - Math.max(2, step * .28)); body.setAttribute('y', top);
        body.setAttribute('width', Math.max(4, step * .56)); body.setAttribute('height', Math.max(1.5, bottom - top));
        body.setAttribute('fill', close >= open ? '#36c98f' : '#f06d83'); body.setAttribute('rx', '1'); svg.append(body);
      });
      container.replaceChildren(svg);
    }
    async function loadChart(symbol, card, interval) {
      const chart = document.createElement('div'); chart.className = 'chart'; card.append(chart);
      try {
        const response = await fetch(`/api/candles?symbol=${symbol}&interval=${interval}&limit=120`, {cache: 'no-store'});
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || 'Chart unavailable');
        drawChart(chart, data.candles || []);
      } catch (_) { chart.textContent = 'Chart unavailable'; chart.className = 'chart-note'; }
    }
    async function refresh() {
      try {
        const response = await fetch('/health', {cache: 'no-store'});
        const data = await response.json();
        document.querySelector('#overall').textContent = `Overall: ${data.status}`;
        document.querySelector('#database').textContent = data.database;
        document.querySelector('#updated').textContent = value(data.checked_at, true);
        const cards = document.querySelector('#cards'); cards.replaceChildren();
        const interval = document.querySelector('#interval').value;
        for (const symbol of ['ADVANC', 'KBANK']) {
          const health = data.symbols[symbol];
          const card = document.createElement('section'); card.className = 'card';
          const head = document.createElement('div'); head.className = 'card-head';
          const title = document.createElement('h2'); title.textContent = symbol;
          const badge = document.createElement('span'); badge.className = `badge ${health.status}`; badge.textContent = health.status;
          head.append(title, badge); card.append(head);
          const list = document.createElement('dl');
          for (const [label, key, asTime, suffix] of fields) {
            const dt = document.createElement('dt'); dt.textContent = label;
            const dd = document.createElement('dd'); dd.textContent = value(health[key], asTime, suffix);
            list.append(dt, dd);
          }
          card.append(list);
          const candleBox = document.createElement('div'); candleBox.className = 'candles';
          const candleTitle = document.createElement('h3'); candleTitle.textContent = 'Latest complete candles'; candleBox.append(candleTitle);
          for (const interval of ['5m', '10m', '30m']) {
            const row = document.createElement('div'); row.className = 'candle-row';
            const info = health.candles?.[interval] || {};
            const label = document.createElement('span'); label.textContent = interval;
            const valueNode = document.createElement('span'); valueNode.className = info.available ? 'ready' : 'missing';
            valueNode.textContent = info.available ? value(info.last_complete_bar_end, true) : 'not ready';
            row.append(label, valueNode); candleBox.append(row);
          }
          card.append(candleBox); cards.append(card);
          await loadChart(symbol, card, interval);
        }
      } catch (_) {
        document.querySelector('#overall').textContent = 'Overall: unavailable';
      }
    }
    document.querySelector('#interval').addEventListener('change', refresh);
    refresh(); setInterval(refresh, 45000);
  </script>
</body>
</html>
"""


def utc_now() -> datetime:
    return datetime.now(UTC)


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else None


def market_is_open(now: datetime) -> bool:
    local = now.astimezone(THAI_TIMEZONE)
    if local.weekday() >= 5:
        return False
    return any(
        time.fromisoformat(start) <= local.time() < time.fromisoformat(end)
        for _, start, end in SESSIONS
    )


def market_session(now: datetime) -> str:
    local = now.astimezone(THAI_TIMEZONE)
    if local.weekday() >= 5:
        return "closed"
    for session, start, end in SESSIONS:
        if time.fromisoformat(start) <= local.time() < time.fromisoformat(end):
            return session
    return "closed"


def build_health(storage: SupabaseStorage, *, now: datetime | None = None) -> dict[str, Any]:
    checked_at = now or utc_now()
    try:
        observations, candles_by_interval = storage.health_rows()
    except StorageError:
        return {
            "status": "error",
            "checked_at": checked_at.isoformat(),
            "symbols": {
                symbol: {
                    "status": "ERROR",
                    "last_observation_time": None,
                    "last_source_data_time": None,
                    "last_successful_received_time": None,
                    "last_complete_bar_end": None,
                    "latency_ms": None,
                    "data_delay_seconds": None,
                    "candle_ready": False,
                    "error": "Database unavailable",
                }
                for symbol in SYMBOLS
            },
            "database": "error",
            "source": "oanor_set",
        }

    health: dict[str, dict[str, Any]] = {}
    for symbol in SYMBOLS:
        symbol_rows = sorted(
            (row for row in observations if row.get("symbol") == symbol),
            key=lambda row: row.get("request_time") or "",
            reverse=True,
        )
        success = next((row for row in symbol_rows if row.get("status") == "OK"), None)
        latest_error = next((row for row in symbol_rows if row.get("status") != "OK"), None)
        latest_candles = {
            interval: next(
                (row for row in candles_by_interval.get(interval, []) if row.get("symbol") == symbol),
                None,
            )
            for interval in ("5m", "10m", "30m")
        }
        candle = latest_candles["10m"]
        success_time = _parse_time(success.get("received_time")) if success else None
        error_is_latest = bool(
            latest_error
            and (not success or (latest_error.get("request_time") or "") > (success.get("request_time") or ""))
        )
        if not success:
            status = "ERROR" if latest_error else "NO_DATA"
        elif error_is_latest:
            status = "ERROR"
        elif not market_is_open(checked_at):
            status = "MARKET_CLOSED"
        elif not success_time or (checked_at - success_time.astimezone(UTC)).total_seconds() > STALE_AFTER_SECONDS:
            status = "STALE"
        else:
            status = "HEALTHY"

        observation_time = _parse_time(success.get("observation_time")) if success else None
        candle_end = _parse_time(candle.get("bar_end")) if candle else None
        candle_ready = bool(observation_time and candle_end and candle_end >= floor_candle(observation_time))
        health[symbol] = {
            "status": status,
            "last_observation_time": success.get("observation_time") if success else None,
            "last_source_data_time": success.get("source_data_time") if success else None,
            "last_successful_received_time": success.get("received_time") if success else None,
            "last_complete_bar_end": candle.get("bar_end") if candle else None,
            "latency_ms": success.get("latency_ms") if success else None,
            "data_delay_seconds": success.get("data_delay_seconds") if success else None,
            "candle_ready": candle_ready,
            "error": latest_error.get("error_message") if latest_error else None,
            "candles": {
                interval: {
                    "last_complete_bar_end": row.get("bar_end") if row else None,
                    "available": bool(row),
                }
                for interval, row in latest_candles.items()
            },
        }

    statuses = {value["status"] for value in health.values()}
    overall = "error" if "ERROR" in statuses else "healthy" if statuses <= {"HEALTHY", "MARKET_CLOSED"} else "degraded"
    return {
        "status": overall,
        "checked_at": checked_at.isoformat(),
        "market_open": market_is_open(checked_at),
        "market_session": market_session(checked_at),
        "symbols": health,
        "database": "ok",
        "source": "oanor_set",
    }


class Application:
    def __init__(
        self,
        storage: SupabaseStorage,
        fetch_action: Callable[[], dict[str, Any]],
        fetch_secret: str,
    ) -> None:
        if not fetch_secret:
            raise ValueError("FETCH_ENDPOINT_SECRET is missing")
        self.storage = storage
        self.fetch_action = fetch_action
        self.fetch_secret = fetch_secret

    @staticmethod
    def _json(status: int, payload: dict[str, Any]) -> tuple[int, str, bytes]:
        return status, "application/json; charset=utf-8", json.dumps(payload, separators=(",", ":")).encode()

    def handle(self, method: str, path: str, headers: dict[str, str]) -> tuple[int, str, bytes]:
        parsed = urlsplit(path)
        route = parsed.path
        query = parse_qs(parsed.query)
        if method == "GET" and route == "/":
            return 200, "text/html; charset=utf-8", DASHBOARD.encode()
        if method == "GET" and route == "/health":
            return self._json(200, build_health(self.storage))
        if method == "GET" and route == "/api/candles":
            symbol = query.get("symbol", [""])[0].upper()
            interval = query.get("interval", [""])[0]
            trade_date = query.get("date", [None])[0]
            try:
                limit = int(query.get("limit", ["120"])[0])
                rows = (
                    self.storage.candle_rows(symbol, interval, limit, trade_date)
                    if trade_date
                    else self.storage.candle_rows(symbol, interval, limit)
                )
            except (KeyError, ValueError, TypeError):
                return self._json(400, {"status": "error", "error": "Invalid candle query"})
            except StorageError:
                return self._json(503, {"status": "error", "error": "Database unavailable"})
            return self._json(200, {"status": "ok", "symbol": symbol, "interval": interval, "candles": list(reversed(rows))})
        if method == "POST" and route == "/fetch":
            supplied = headers.get("x-fetch-secret", "")
            if not hmac.compare_digest(supplied, self.fetch_secret):
                return self._json(401, {"status": "error", "error": "Unauthorized"})
            try:
                result = self.fetch_action()
            except StorageError:
                return self._json(503, {"status": "error", "error": "Database unavailable"})
            except Exception:
                return self._json(500, {"status": "error", "error": "Internal server error"})
            return self._json(502 if result["status"] == "error" else 200, result)
        if route == "/fetch":
            return self._json(405, {"status": "error", "error": "Method not allowed"})
        return self._json(404, {"status": "error", "error": "Not found"})


class Handler(BaseHTTPRequestHandler):
    app: Application

    def _handle(self) -> None:
        status, content_type, body = self.app.handle(
            self.command,
            self.path,
            {key.lower(): value for key, value in self.headers.items()},
        )
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    do_GET = _handle
    do_POST = _handle


def main() -> None:
    invalid = missing_environment()
    if invalid:
        raise SystemExit("Invalid environment: " + "; ".join(invalid))
    storage = make_storage()
    client = make_client()
    Handler.app = Application(
        storage,
        lambda: fetch_once(client, storage),
        os.environ["FETCH_ENDPOINT_SECRET"],
    )
    port = int(os.environ.get("PORT", "7860"))
    if not 1 <= port <= 65535:
        raise SystemExit("PORT must be between 1 and 65535")
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"live_fetcher listening on port {port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
