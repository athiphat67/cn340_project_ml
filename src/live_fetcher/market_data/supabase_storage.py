"""Minimal server-side Supabase Data API storage."""

from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, time, timedelta
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from .. import SOURCE, SYMBOLS


class StorageError(RuntimeError):
    """A sanitized database access failure."""


class IncompleteStorageRead(StorageError):
    """A read whose full result could not be verified from response metadata."""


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
        # Counts submitted to successful source-scoped upserts during one worker
        # cycle. These are operational evidence, not counts of newly inserted
        # rows when PostgREST resolves an idempotent conflict.
        self._cycle_write_counts: dict[tuple[str, str], int] = {}

    def reset_cycle_write_counts(self) -> None:
        self._cycle_write_counts = {}

    def cycle_write_counts(self) -> dict[tuple[str, str], int]:
        return dict(self._cycle_write_counts)

    def _count_cycle_rows(self, rows: list[dict[str, Any]]) -> None:
        for row in rows:
            source, symbol = row.get("source"), row.get("symbol")
            if isinstance(source, str) and isinstance(symbol, str):
                key = (source, symbol)
                self._cycle_write_counts[key] = self._cycle_write_counts.get(key, 0) + 1

    def _request(
        self,
        method: str,
        table: str,
        *,
        query: list[tuple[str, str]] | None = None,
        rows: list[dict[str, Any]] | None = None,
        prefer: str | None = None,
        response_headers: dict[str, str] | None = None,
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
                if response_headers is not None:
                    headers_obj = getattr(response, "headers", None)
                    if headers_obj is not None:
                        response_headers.update(
                            (key.lower(), value) for key, value in headers_obj.items()
                        )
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

    @staticmethod
    def _complete_pages(
        fetch_page: Callable[[int, dict[str, str]], Any],
        identity: Callable[[dict[str, Any]], Any],
    ) -> list[dict[str, Any]]:
        """Collect every page only when Content-Range proves one stable complete set."""
        offset = 0
        expected_total: int | None = None
        collected: list[dict[str, Any]] = []
        seen: set[Any] = set()
        while expected_total is None or offset < expected_total:
            metadata: dict[str, str] = {}
            page = fetch_page(offset, metadata)
            content_range = metadata.get("content-range", "")
            match = re.fullmatch(r"(\d+)-(\d+)/(\d+)", content_range.strip())
            if content_range.strip() == "*/0" and offset == 0 and page == []:
                return []
            if not match or not isinstance(page, list):
                raise IncompleteStorageRead("Supabase pagination metadata is unavailable")
            first, last, total = map(int, match.groups())
            if first != offset or last < first or last - first + 1 != len(page):
                raise IncompleteStorageRead("Supabase pagination range is inconsistent")
            if expected_total is None:
                expected_total = total
            elif expected_total != total:
                raise IncompleteStorageRead("Supabase pagination total changed during read")
            if last >= total or (not page and offset < total):
                raise IncompleteStorageRead("Supabase pagination made no progress")
            for row in page:
                if not isinstance(row, dict):
                    raise IncompleteStorageRead("Supabase pagination returned an invalid row")
                key = identity(row)
                if key is None or key == "" or (
                    isinstance(key, tuple) and any(part is None or part == "" for part in key)
                ):
                    raise IncompleteStorageRead("Supabase pagination returned an unidentified row")
                try:
                    duplicate = key in seen
                    seen.add(key)
                except TypeError as error:
                    raise IncompleteStorageRead("Supabase pagination returned an invalid identity") from error
                if duplicate:
                    raise IncompleteStorageRead("Supabase pagination contains duplicate rows")
            collected.extend(page)
            offset = last + 1
        if expected_total != len(collected):
            raise IncompleteStorageRead("Supabase pagination ended before the exact total")
        return collected

    def upsert_observations(self, rows: list[dict[str, Any]]) -> None:
        if rows:
            rows = [
                {key: value for key, value in row.items() if not key.endswith("_thaitime")}
                for row in rows
            ]
            self._request(
                "POST",
                "observations",
                query=[("on_conflict", "source,symbol,observation_time")],
                rows=rows,
                prefer="resolution=merge-duplicates,return=minimal",
            )
            self._count_cycle_rows(rows)

    def provider_bar_rows(self, symbol: str, *, trade_date: str | None = None,
                          limit: int = 500) -> list[dict[str, Any]]:
        """Read latest Yahoo revisions for a bounded day, without mixing snapshot rows."""
        if symbol not in SYMBOLS:
            raise ValueError("unsupported provider bar symbol")
        query = [("select", "*"), ("source", "eq.yahoo_chart_1m"), ("symbol", f"eq.{symbol}")]
        if trade_date:
            query.append(("trade_date", f"eq.{date.fromisoformat(trade_date).isoformat()}"))
        query.extend([("order", "timestamp.desc"), ("limit", str(max(1, min(int(limit), 500))))])
        return self._request("GET", "market_bars_1m_latest", query=query) or []

    def append_provider_bars(self, rows: list[dict[str, Any]]) -> int:
        """Append changed content, including A→B→A revisions; never rewrite receipt evidence."""
        from .feed_policy import stamp

        groups: dict[tuple[str, str], list[dict]] = {}
        for row in rows:
            if row.get("source") != "yahoo_chart_1m" or row.get("symbol") not in SYMBOLS:
                raise ValueError("unsupported provider bar source")
            groups.setdefault((row["symbol"], row["trade_date"]), []).append(row)
        changes = []
        for (symbol, day), values in groups.items():
            current = {stamp(r["timestamp"]): r for r in self.provider_bar_rows(symbol, trade_date=day)}
            for row in values:
                key = stamp(row["timestamp"])
                old = current.get(key)
                if old and stamp(old["received_at"]) > stamp(row["received_at"]):
                    continue
                if old and old["content_hash"] == row["content_hash"]:
                    continue
                if old and stamp(old["received_at"]) == stamp(row["received_at"]):
                    raise StorageError("conflicting provider content at the same receipt time")
                changes.append(row)
                current[key] = row
        if changes:
            self._request("POST", "market_bars_1m",
                          query=[("on_conflict", "source,symbol,timestamp,received_at")], rows=changes,
                          prefer="resolution=ignore-duplicates,return=minimal")
            self._count_cycle_rows(changes)
        return len(changes)

    def upsert_candles(self, rows: list[dict[str, Any]], *, table: str = "candles_10m") -> None:
        if table not in {"candles_5m", "candles_10m", "candles_30m"}:
            raise ValueError("unsupported candle table")
        if rows:
            self._request(
                "POST",
                table,
                query=[("on_conflict", "source,symbol,interval,timestamp")],
                rows=rows,
                prefer="resolution=merge-duplicates,return=minimal",
            )
            self._count_cycle_rows(rows)

    def collection_attempt_rows(self, job_id: str, *, source: str | None = None,
                                symbol: str | None = None, limit: int = 500,
                                latest_success: bool = False) -> list[dict[str, Any]]:
        """Read bounded attempt evidence; source-scoped success reads survive long runs."""
        if not isinstance(job_id, str) or not job_id.strip() or len(job_id) > 128:
            raise ValueError("invalid collector job id")
        if source is not None and source not in {"yahoo_chart_1m", "settrade_web", "hybrid"}:
            raise ValueError("invalid collector source")
        if symbol is not None and symbol not in SYMBOLS:
            raise ValueError("invalid collector symbol")
        query = [
            ("select", "job_id,source,symbol,scheduled_at,started_at,finished_at,last_success_at,status,records_written,error_details"),
            ("job_id", f"eq.{job_id}"),
        ]
        if source is not None:
            query.append(("source", f"eq.{source}"))
        if symbol is not None:
            query.append(("symbol", f"eq.{symbol}"))
        if latest_success:
            query.extend([("last_success_at", "not.is.null"), ("order", "last_success_at.desc")])
        else:
            query.append(("order", "scheduled_at.desc"))
        query.append(("limit", str(max(1, min(int(limit), 1000)))))
        return self._request(
            "GET",
            "market_collection_attempts",
            query=query,
        ) or []

    def upsert_collection_attempts(self, rows: list[dict[str, Any]]) -> None:
        """Persist one bounded cycle as an idempotent batch, without raw errors."""
        if rows:
            self._request(
                "POST",
                "market_collection_attempts",
                query=[("on_conflict", "job_id,source,symbol,scheduled_at")],
                rows=rows,
                prefer="resolution=merge-duplicates,return=minimal",
            )

    def upsert_daily_market_history(self, rows: list[dict[str, Any]]) -> None:
        """Upsert official daily OHLC under its isolated source and date key."""
        if rows:
            self._request(
                "POST",
                "daily_market_history",
                query=[("on_conflict", "source,symbol,trade_date")],
                rows=rows,
                prefer="resolution=merge-duplicates,return=minimal",
            )

    def daily_market_rows(
        self, symbol: str, start_date: str, end_date: str, *, limit: int = 31,
        source: str = "set_web_daily",
    ) -> list[dict[str, Any]]:
        """Read a bounded official daily OHLC range, oldest first."""
        if symbol not in {"ADVANC", "KBANK"} or source != "set_web_daily":
            raise ValueError("unsupported daily market-history query")
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date)
        if start > end or (end - start).days > 30:
            raise ValueError("daily history range must contain at most 31 calendar days")
        return self._request(
            "GET",
            "daily_market_history",
            query=[
                ("select", "trade_date,symbol,source,source_symbol,open,high,low,close,volume,price_basis,retrieved_at,raw_sha256"),
                ("symbol", f"eq.{symbol}"),
                ("source", f"eq.{source}"),
                ("trade_date", f"gte.{start.isoformat()}"),
                ("trade_date", f"lte.{end.isoformat()}"),
                ("order", "trade_date.asc"),
                ("limit", str(max(1, min(int(limit), 31)))),
            ],
        ) or []

    def upsert_manual_mt5_bars(self, rows: list[dict[str, Any]]) -> None:
        """Idempotently stage validated MT5 bars without touching live candles."""
        if rows:
            self._request(
                "POST",
                "manual_market_bars",
                query=[("on_conflict", "provider,symbol,interval,timestamp")],
                rows=rows,
                prefer="resolution=merge-duplicates,return=minimal",
            )

    def observation_at(
        self, symbol: str, observation_time: str, *, source: str = SOURCE,
    ) -> dict[str, Any] | None:
        rows = self._request(
            "GET",
            "observations",
            query=[
                ("select", "batch_id,symbol,observation_time,response_hash"),
                ("symbol", f"eq.{symbol}"),
                ("source", f"eq.{source}"),
                ("observation_time", f"eq.{observation_time}"),
                ("limit", "1"),
            ],
        )
        return rows[0] if rows else None

    def observations_between(
        self, symbol: str, start: str, end: str, *, source: str = SOURCE,
    ) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "observations",
            query=[
                ("select", "*"),
                ("symbol", f"eq.{symbol}"),
                ("source", f"eq.{source}"),
                ("status", "eq.OK"),
                ("observation_time", f"gte.{start}"),
                ("observation_time", f"lt.{end}"),
                ("order", "observation_time.asc"),
            ],
        ) or []

    def previous_observation(
        self, symbol: str, start: str, day_start: str, *, source: str = SOURCE,
    ) -> dict[str, Any] | None:
        rows = self._request(
            "GET",
            "observations",
            query=[
                ("select", "source,source_volume,observation_time"),
                ("symbol", f"eq.{symbol}"),
                ("source", f"eq.{source}"),
                ("status", "eq.OK"),
                ("observation_time", f"gte.{day_start}"),
                ("observation_time", f"lt.{start}"),
                ("order", "observation_time.desc"),
                ("limit", "1"),
            ],
        )
        return rows[0] if rows else None

    def health_rows(
        self, *, source: str = SOURCE,
    ) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
        if not isinstance(source, str) or not source.strip():
            raise ValueError("market-data source must be non-empty")
        symbol_filter = f"in.({','.join(SYMBOLS)})"
        observations = self._request(
            "GET",
            "observations",
            query=[
                ("select", "symbol,status,error_message,request_time,received_time,source_data_time,observation_time,latency_ms,data_delay_seconds"),
                ("symbol", symbol_filter),
                ("source", f"eq.{source}"),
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
                    ("select", "symbol,bar_end,health,expected_observations,actual_observations,missing_observations,coverage_ratio,quality_flags"),
                    ("symbol", symbol_filter),
                    ("source", f"eq.{source}"),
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
        received_before: str | None = None,
        source: str = SOURCE,
    ) -> list[dict[str, Any]]:
        if symbol not in SYMBOLS or interval not in {"1m", "5m", "10m", "30m"}:
            raise ValueError("unsupported candle query")
        limit = max(1, min(int(limit), 500))
        selected_date = date.fromisoformat(trade_date) if trade_date else None
        if interval == "1m":
            query = [
                ("select", "observation_time,source_data_time,price,volume_delta"),
                ("symbol", f"eq.{symbol}"),
                ("source", f"eq.{source}"),
                ("status", "eq.OK"),
            ]
            if received_before:
                query.append(("received_time", f"lte.{received_before}"))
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
            ("select", "timestamp,bar_end,open,high,low,close,volume,health,expected_observations,actual_observations,missing_observations,coverage_ratio,gap_timestamps,is_imputed,imputation_method,quality_flags"),
            ("symbol", f"eq.{symbol}"),
            ("source", f"eq.{source}"),
        ]
        if selected_date:
            query.append(("trade_date", f"eq.{selected_date.isoformat()}"))
        query.extend([("order", "timestamp.desc"), ("limit", str(limit))])
        return self._request(
            "GET",
            f"candles_{interval}",
            query=query,
        ) or []

    def manual_mt5_bars(
        self, symbol: str, interval: str, *, trade_date: str, before: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        """Read source-isolated manual bars; they never fall through to Oanor tables."""
        if symbol not in SYMBOLS or interval not in {"1m", "30m"}:
            raise ValueError("unsupported manual MT5 candle query")
        query = [
            ("select", "timestamp,bar_end,trade_date,symbol,open,high,low,close,volume,tick_volume,session,is_set_trading_window,is_complete,timezone_verified,source_timezone,quality_flags,provider,source_type,is_live,raw_sha256"),
            ("provider", "eq.mt5"),
            ("symbol", f"eq.{symbol}"),
            ("interval", f"eq.{interval}"),
            ("trade_date", f"eq.{trade_date}"),
            ("order", "timestamp.desc"),
            ("limit", str(max(1, min(int(limit), 500)))),
        ]
        if before:
            query.append(("bar_end", f"lte.{before}"))
        return self._request("GET", "manual_market_bars", query=query) or []

    def latest_manual_mt5_bar(
        self, symbol: str, *, trade_date: str, cutoff_at: str,
    ) -> dict[str, Any] | None:
        rows = self.manual_mt5_bars(symbol, "1m", trade_date=trade_date, before=cutoff_at, limit=1)
        return rows[0] if rows else None

    def insert_prediction(self, row: dict[str, Any]) -> None:
        """Append one immutable prediction row."""
        self._request("POST", "predictions", rows=[row], prefer="return=minimal")

    def insert_prediction_audit(self, row: dict[str, Any]) -> None:
        """Append the audit row associated with one prediction."""
        self._request("POST", "prediction_audit", rows=[row], prefer="return=minimal")

    def insert_outcome(self, row: dict[str, Any]) -> None:
        """Append one observed outcome; callers must not overwrite predictions."""
        self._request("POST", "daily_outcomes", rows=[row], prefer="return=minimal")

    def daily_outcomes_in_range(
        self, symbol: str, start_date: str, end_date: str, *, source: str,
    ) -> list[dict[str, Any]]:
        """Read actuals for conflict preflight before an append-only batch."""
        if symbol not in {"ADVANC", "KBANK"} or not isinstance(source, str) or not source.strip():
            raise ValueError("unsupported daily-outcome query")
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
        if start > end or (end - start).days > 30:
            raise ValueError("daily outcome range must contain at most 31 calendar days")
        return self._request(
            "GET", "daily_outcomes", query=[
                ("select", "symbol,trade_date,close,previous_close,source,retrieved_at"),
                ("symbol", f"eq.{symbol}"), ("source", f"eq.{source}"),
                ("trade_date", f"gte.{start.isoformat()}"),
                ("trade_date", f"lte.{end.isoformat()}"),
                ("order", "trade_date.asc"), ("limit", "31"),
            ],
        ) or []

    def insert_daily_outcomes(self, rows: list[dict[str, Any]]) -> None:
        """Insert a preflighted outcome batch without updating conflicts."""
        if rows:
            self._request("POST", "daily_outcomes", rows=rows, prefer="return=minimal")

    def latest_observation(
        self, symbol: str, *, cutoff_at: str | None = None, received_before: str | None = None,
        source: str = SOURCE,
    ) -> dict[str, Any] | None:
        """Return the newest successful snapshot for one output symbol."""
        if symbol not in {"ADVANC", "KBANK"}:
            raise ValueError("unsupported prediction symbol")
        query = [
            ("select", "symbol,price,source_data_time,observation_time,received_time,response_hash,status"),
            ("symbol", f"eq.{symbol}"),
            ("status", "eq.OK"),
            ("source", f"eq.{source}"),
            ("order", "observation_time.desc"),
            ("limit", "1"),
        ]
        if cutoff_at:
            completed_start = (datetime.fromisoformat(cutoff_at.replace("Z", "+00:00"))
                               - timedelta(minutes=1)).isoformat()
            query.extend([
                ("observation_time", f"lte.{completed_start}"),
                ("source_data_time", f"lte.{cutoff_at}"),
            ])
        if received_before:
            query.append(("received_time", f"lte.{received_before}"))
        rows = self._request(
            "GET",
            "observations",
            query=query,
        )
        return rows[0] if rows else None

    def latest_prediction(
        self, symbol: str, task: str, horizon: str, *, issued_before: str | None = None,
        source: str = SOURCE,
    ) -> dict[str, Any] | None:
        """Read the latest prior output used by the approved fallback policy."""
        if symbol not in {"ADVANC", "KBANK"} or task not in {"task1", "task2", "task3"}:
            raise ValueError("unsupported prediction lookup")
        if horizon not in {"intraday", "next_day"}:
            raise ValueError("unsupported prediction horizon")
        rows = self._request(
            "GET",
            "predictions",
            query=[
                (
                    "select",
                    "prediction_id,symbol,task,prediction_horizon,issued_at,prediction_label,"
                    "prediction_value,prediction_probability,model_version,prediction_source,input_quality,status",
                ),
                ("symbol", f"eq.{symbol}"),
                ("task", f"eq.{task}"),
                ("prediction_horizon", f"eq.{horizon}"),
                ("source", f"eq.{source}"),
                ("order", "issued_at.desc"),
                ("limit", "20"),
            ] + ([("issued_at", f"lt.{issued_before}")] if issued_before else []),
        )
        for row in rows or []:
            # A failed/blocked attempt may be newer than the last usable
            # output.  Never feed such a row back into the approved fallback.
            if row.get("status") not in {"PREDICTED", "PREDICTED_DEGRADED", "LATE"}:
                continue
            if task in {"task1", "task2"}:
                allowed_labels = {"Even", "Odd"} if task == "task1" else {"Up", "Not Up"}
                if row.get("prediction_label") not in allowed_labels:
                    continue
                try:
                    probability = float(row.get("prediction_probability"))
                except (TypeError, ValueError):
                    continue
                if not 0 <= probability <= 1:
                    continue
            else:
                try:
                    value = float(row.get("prediction_value"))
                except (TypeError, ValueError):
                    continue
                if not math.isfinite(value) or value <= 0:
                    continue
            return row
        return None

    def outcome_rows(
        self, symbol: str, *, limit: int = 120, before_date: str | None = None,
        retrieved_before: str | None = None, source: str = SOURCE,
        trade_from: str | None = None, trade_to: str | None = None,
        sort: str = "desc", offset: int = 0,
        _response_headers: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        """Return prior closes from one explicitly selected source."""
        if symbol not in {"ADVANC", "KBANK"}:
            raise ValueError("unsupported prediction symbol")
        if not isinstance(source, str) or not source.strip():
            raise ValueError("outcome source must be non-empty")
        limit = max(1, min(int(limit), 500))
        order = "asc" if sort == "asc" else "desc"
        query = [
            ("select", "symbol,trade_date,close,previous_close,source,retrieved_at"),
            ("symbol", f"eq.{symbol}"),
            ("source", f"eq.{source}"),
            ("order", f"trade_date.{order}"),
            ("limit", str(limit)),
        ]
        if offset or _response_headers is not None:
            query.append(("offset", str(max(0, int(offset)))))
        if before_date:
            query.append(("trade_date", f"lt.{before_date}"))
        if trade_from:
            query.append(("trade_date", f"gte.{trade_from}"))
        if trade_to:
            query.append(("trade_date", f"lte.{trade_to}"))
        if retrieved_before:
            query.append(("retrieved_at", f"lte.{retrieved_before}"))
        return self._request(
            "GET", "daily_outcomes", query=query,
            prefer="count=exact" if _response_headers is not None else None,
            response_headers=_response_headers,
        ) or []

    def prediction_rows(
        self,
        *,
        target_trade_date: str | None = None,
        target_from: str | None = None,
        target_to: str | None = None,
        origin_trade_date: str | None = None,
        source: str | None = None,
        limit: int = 120,
        include_audit: bool = False,
        offset: int = 0,
        filters: dict[str, str] | None = None,
        sort: str = "desc",
        _response_headers: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        """Read recent predictions for a dashboard or evaluator."""
        limit = max(1, min(int(limit), 500))
        query = [
            (
                "select",
                "prediction_id,symbol,task,source,origin_trade_date,target_trade_date,prediction_horizon,revision_no,"
                "issued_at,scheduled_at,deadline_at,feature_cutoff_at,model_version,"
                "prediction_source,input_quality,input_quality_details,input_interval,prediction_label,prediction_value,prediction_probability,status,"
                "input_snapshot_id,supersedes_prediction_id,error_message,created_at"
                + (",prediction_audit(quality_status,fallback_used,fallback_reason,deadline_met)"
                   if include_audit else ""),
            ),
        ]
        if target_trade_date:
            query.append(("target_trade_date", f"eq.{target_trade_date}"))
        if target_from:
            query.append(("target_trade_date", f"gte.{target_from}"))
        if target_to:
            query.append(("target_trade_date", f"lte.{target_to}"))
        if origin_trade_date:
            query.append(("origin_trade_date", f"eq.{origin_trade_date}"))
        if source:
            query.append(("source", f"eq.{source}"))
        filter_columns = {
            "symbol": "symbol", "task": "task", "prediction_type": "prediction_horizon",
            "model_version": "model_version", "prediction_source": "prediction_source",
            "status": "status",
        }
        for key, column in filter_columns.items():
            if filters and filters.get(key):
                query.append((column, f"eq.{filters[key]}"))
        issued_from = filters.get("issued_from") if filters else None
        issued_to = filters.get("issued_to") if filters else None
        if issued_from and issued_to:
            query.append(("and", f"(issued_at.gte.{issued_from},issued_at.lte.{issued_to})"))
        elif issued_from:
            query.append(("issued_at", f"gte.{issued_from}"))
        elif issued_to:
            query.append(("issued_at", f"lte.{issued_to}"))
        order = "asc" if sort == "asc" else "desc"
        query.extend([
            ("order", f"issued_at.{order},prediction_id.{order}"),
            ("limit", str(limit)), ("offset", str(max(0, int(offset)))),
        ])
        return self._request(
            "GET", "predictions", query=query,
            prefer="count=exact" if _response_headers is not None else None,
            response_headers=_response_headers,
        ) or []

    def complete_outcome_rows(
        self, symbol: str, *, source: str, trade_from: str | None, trade_to: str,
    ) -> list[dict[str, Any]]:
        """Return all matching actuals or fail if the API cannot prove completeness."""
        return self._complete_pages(
            lambda offset, metadata: self.outcome_rows(
                symbol, source=source, trade_from=trade_from, trade_to=trade_to,
                limit=500, offset=offset, sort="asc", _response_headers=metadata,
            ),
            lambda row: (row.get("symbol"), row.get("trade_date"), row.get("source")),
        )

    def complete_prediction_rows(
        self, *, target_from: str | None, target_to: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return all matching prediction revisions or fail if pagination is unverified."""
        return self._complete_pages(
            lambda offset, metadata: self.prediction_rows(
                target_from=target_from, target_to=target_to, limit=500, offset=offset,
                include_audit=True, sort="asc", _response_headers=metadata,
            ),
            lambda row: row.get("prediction_id"),
        )
