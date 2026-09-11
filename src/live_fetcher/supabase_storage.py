"""Minimal server-side Supabase Data API storage."""

from __future__ import annotations

import json
from datetime import date, datetime, time
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo


class StorageError(RuntimeError):
    """A sanitized database access failure."""


Opener = Callable[..., Any]


class SupabaseStorage:
    def __init__(
        self,
        url: str,
        service_role_key: str,
        *,
        timeout_seconds: float = 10,
        opener: Opener = urlopen,
    ) -> None:
        if not url:
            raise StorageError("SUPABASE_URL is missing")
        if not service_role_key:
            raise StorageError("SUPABASE_SERVICE_ROLE_KEY is missing")
        self.base_url = f"{url.rstrip('/')}/rest/v1"
        self.service_role_key = service_role_key
        self.timeout_seconds = timeout_seconds
        self.opener = opener

    def _request(
        self,
        method: str,
        table: str,
        *,
        query: list[tuple[str, str]] | None = None,
        rows: list[dict[str, Any]] | None = None,
        prefer: str | None = None,
    ) -> Any:
        suffix = f"?{urlencode(query)}" if query else ""
        body = json.dumps(rows, separators=(",", ":")).encode("utf-8") if rows is not None else None
        headers = {
            "Accept": "application/json",
            "apikey": self.service_role_key,
            "Authorization": f"Bearer {self.service_role_key}",
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        if prefer:
            headers["Prefer"] = prefer
        request = Request(f"{self.base_url}/{table}{suffix}", data=body, headers=headers, method=method)
        try:
            with self.opener(request, timeout=self.timeout_seconds) as response:
                response_body = response.read()
        except HTTPError as error:
            raise StorageError(f"Supabase request failed with HTTP {error.code}") from error
        except (TimeoutError, URLError) as error:
            raise StorageError(f"Supabase network error: {type(error).__name__}") from error
        if not response_body:
            return None
        try:
            return json.loads(response_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise StorageError("Supabase returned invalid JSON") from error

    def upsert_observations(self, rows: list[dict[str, Any]]) -> None:
        if rows:
            rows = [
                {key: value for key, value in row.items() if not key.endswith("_thaitime")}
                for row in rows
            ]
            self._request(
                "POST",
                "observations",
                query=[("on_conflict", "symbol,observation_time")],
                rows=rows,
                prefer="resolution=merge-duplicates,return=minimal",
            )

    def upsert_candles(self, rows: list[dict[str, Any]], *, table: str = "candles_10m") -> None:
        if table not in {"candles_5m", "candles_10m", "candles_30m"}:
            raise ValueError("unsupported candle table")
        if rows:
            self._request(
                "POST",
                table,
                query=[("on_conflict", "symbol,interval,timestamp")],
                rows=rows,
                prefer="resolution=merge-duplicates,return=minimal",
            )

    def observation_at(self, symbol: str, observation_time: str) -> dict[str, Any] | None:
        rows = self._request(
            "GET",
            "observations",
            query=[
                ("select", "batch_id,symbol,observation_time,response_hash"),
                ("symbol", f"eq.{symbol}"),
                ("observation_time", f"eq.{observation_time}"),
                ("limit", "1"),
            ],
        )
        return rows[0] if rows else None

    def observations_between(self, symbol: str, start: str, end: str) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "observations",
            query=[
                ("select", "*"),
                ("symbol", f"eq.{symbol}"),
                ("status", "eq.OK"),
                ("observation_time", f"gte.{start}"),
                ("observation_time", f"lt.{end}"),
                ("order", "observation_time.asc"),
            ],
        ) or []

    def previous_observation(self, symbol: str, start: str, day_start: str) -> dict[str, Any] | None:
        rows = self._request(
            "GET",
            "observations",
            query=[
                ("select", "source_volume,observation_time"),
                ("symbol", f"eq.{symbol}"),
                ("status", "eq.OK"),
                ("observation_time", f"gte.{day_start}"),
                ("observation_time", f"lt.{start}"),
                ("order", "observation_time.desc"),
                ("limit", "1"),
            ],
        )
        return rows[0] if rows else None

    def health_rows(self) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
        observations = self._request(
            "GET",
            "observations",
            query=[
                ("select", "symbol,status,error_message,request_time,received_time,source_data_time,observation_time,latency_ms,data_delay_seconds"),
                ("symbol", "in.(ADVANC,KBANK)"),
                ("order", "request_time.desc"),
                ("limit", "100"),
            ],
        ) or []
        candles: dict[str, list[dict[str, Any]]] = {}
        for interval in ("5m", "10m", "30m"):
            candles[interval] = self._request(
                "GET",
                f"candles_{interval}",
                query=[
                    ("select", "symbol,bar_end"),
                    ("symbol", "in.(ADVANC,KBANK)"),
                    ("order", "bar_end.desc"),
                    ("limit", "20"),
                ],
            ) or []
        return observations, candles

    def candle_rows(
        self,
        symbol: str,
        interval: str,
        limit: int = 120,
        trade_date: str | None = None,
    ) -> list[dict[str, Any]]:
        if symbol not in {"ADVANC", "KBANK"} or interval not in {"1m", "5m", "10m", "30m"}:
            raise ValueError("unsupported candle query")
        limit = max(1, min(int(limit), 500))
        selected_date = date.fromisoformat(trade_date) if trade_date else None
        if interval == "1m":
            query = [
                ("select", "observation_time,source_data_time,price,volume_delta"),
                ("symbol", f"eq.{symbol}"),
                ("status", "eq.OK"),
            ]
            if selected_date:
                start = datetime.combine(selected_date, time.min, tzinfo=ZoneInfo("Asia/Bangkok"))
                end = datetime.combine(
                    selected_date.fromordinal(selected_date.toordinal() + 1),
                    time.min,
                    tzinfo=ZoneInfo("Asia/Bangkok"),
                )
                query.extend([
                    ("observation_time", f"gte.{start.isoformat()}"),
                    ("observation_time", f"lt.{end.isoformat()}"),
                ])
            query.extend([("order", "observation_time.desc"), ("limit", str(limit))])
            return self._request(
                "GET",
                "observations",
                query=query,
            ) or []
        query = [
            ("select", "timestamp,bar_end,open,high,low,close,volume"),
            ("symbol", f"eq.{symbol}"),
        ]
        if selected_date:
            query.append(("trade_date", f"eq.{selected_date.isoformat()}"))
        query.extend([("order", "timestamp.desc"), ("limit", str(limit))])
        return self._request(
            "GET",
            f"candles_{interval}",
            query=query,
        ) or []
