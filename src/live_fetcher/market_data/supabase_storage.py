"""Minimal server-side Supabase Data API storage."""

from __future__ import annotations

import json
import logging
import math
import re
import time as monotonic_time
from bisect import bisect_left, bisect_right
from pathlib import Path
from datetime import date, datetime, time, timedelta
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from .. import SOURCE, SYMBOLS



PROVIDER_BAR_SOURCES = frozenset({"yahoo_chart_1m", "settrade_open_api_1m", "set_web_chart_1m"})
PI_MT5_CACHE_DIR = Path(__file__).resolve().parents[3] / "outputs/cache"
_PI_MT5_MEMORY: dict[tuple[str, str], Any] = {}
_PI_MT5_FINGERPRINT: dict[str, tuple[float, str]] = {}

class StorageError(RuntimeError):
    """A sanitized database access failure."""


LOG = logging.getLogger(__name__)


class IncompleteStorageRead(StorageError):
    """A read whose full result could not be verified from response metadata."""


Opener = Callable[..., Any]


class SupabaseStorage:
    def __init__(
        self,
        url: str,
        service_role_key: str | Callable[[], str],
        *,
        timeout_seconds: float = 10,
        opener: Opener = urlopen,
        mt5_dataset_id: str | None = None,
        mt5_volume_unit: str = "source_units",
    ) -> None:
        if not url:
            raise StorageError("SUPABASE_URL is missing")
        if not service_role_key:
            raise StorageError("SUPABASE_SERVICE_ROLE_KEY is missing")
        self.base_url = f"{url.rstrip('/')}/rest/v1"
        self._service_role_key = service_role_key
        self.timeout_seconds = timeout_seconds
        self.opener = opener
        self.mt5_dataset_id = mt5_dataset_id
        self.mt5_volume_unit = mt5_volume_unit
        # Counts submitted to successful source-scoped upserts during one worker
        # cycle. These are operational evidence, not counts of newly inserted
        # rows when PostgREST resolves an idempotent conflict.
        self._cycle_write_counts: dict[tuple[str, str], int] = {}

    @property
    def service_role_key(self) -> str:
        key = self._service_role_key
        return key() if callable(key) else key

    def reset_cycle_write_counts(self) -> None:
        self._cycle_write_counts = {}

    def cycle_write_counts(self) -> dict[tuple[str, str], int]:
        return dict(self._cycle_write_counts)

    def sync_local_first_envelope(self, envelope: dict[str, Any]) -> dict[str, Any]:
        """Call the idempotent Local-First mirror RPC and return its exact receipt."""
        request = {"p_sync_id": envelope["sync_id"], "p_trade_date": envelope["trade_date"],
                   "p_source_mode": envelope["source_mode"], "p_payload": envelope["payload"],
                   "p_payload_sha256": envelope["payload_sha256"]}
        result = self._request("POST", "rpc/sync_local_first_envelope", rows=request)
        if isinstance(result, list) and len(result) == 1:
            result = result[0]
        if not isinstance(result, dict):
            raise StorageError("Supabase Local-First sync returned no receipt")
        return result

    def local_first_review(self, start: str, through: str) -> dict[str, Any]:
        """Read the bounded, service-role-only Local-First review projection."""
        result = self._request("POST", "rpc/read_local_first_review",
            rows={"p_from": start, "p_through": through})
        if isinstance(result, list) and len(result) == 1:
            result = result[0]
        if not isinstance(result, dict) or any(not isinstance(result.get(key), list)
            for key in ("runs", "attempts", "selection_events", "outcomes", "baseline_evidence")):
            raise StorageError("Supabase Local-First review read is incomplete")
        return result

    def local_first_market_bars(self, trade_date: str, symbol: str, interval: str) -> list[dict[str, Any]]:
        """Read one symbol/session chart through the protected review RPC."""
        result = self._request("POST", "rpc/read_local_first_market_bars",
            rows={"p_trade_date": trade_date, "p_symbol": symbol, "p_interval": interval})
        if isinstance(result, list) and len(result) == 1:
            result = result[0]
        if not isinstance(result, list) or any(not isinstance(row, dict) for row in result):
            raise StorageError("Supabase Local-First market bar read is incomplete")
        return result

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
        rows: Any | None = None,
        prefer: str | None = None,
        response_headers: dict[str, str] | None = None,
    ) -> Any:
        suffix = f"?{urlencode(query)}" if query else ""
        body = json.dumps(rows, separators=(",", ":")).encode("utf-8") if rows is not None else None
        key = self.service_role_key
        headers = {
            "Accept": "application/json",
            "apikey": key,
            "Authorization": f"Bearer {key}",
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
                if response_headers is not None:
                    response_headers["codex-response-bytes"] = str(len(response_body))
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
                          limit: int = 500, source: str = "yahoo_chart_1m") -> list[dict[str, Any]]:
        """Read latest provider revisions for a bounded day, without mixing snapshot rows."""
        if symbol not in (*SYMBOLS, "KKP", "TISCO"):
            raise ValueError("unsupported provider bar symbol")
        if source not in PROVIDER_BAR_SOURCES:
            raise ValueError("unsupported provider bar source")
        query = [("select", "*"), ("source", f"eq.{source}"), ("symbol", f"eq.{symbol}")]
        if trade_date:
            query.append(("trade_date", f"eq.{date.fromisoformat(trade_date).isoformat()}"))
        query.extend([("order", "timestamp.desc"), ("limit", str(max(1, min(int(limit), 500))))])
        return self._request("GET", "market_bars_1m_latest", query=query) or []

    def append_provider_bars(self, rows: list[dict[str, Any]]) -> int:
        """Append changed content, including A→B→A revisions; never rewrite receipt evidence."""
        from .feed_policy import stamp

        groups: dict[tuple[str, str, str], list[dict]] = {}
        for row in rows:
            if row.get("source") not in PROVIDER_BAR_SOURCES or row.get("symbol") not in (*SYMBOLS, "KKP", "TISCO"):
                raise ValueError("unsupported provider bar source")
            groups.setdefault((row["source"], row["symbol"], row["trade_date"]), []).append(row)
        changes = []
        for (source, symbol, day), values in groups.items():
            current = {stamp(r["timestamp"]): r for r in self.provider_bar_rows(symbol, trade_date=day,
                       **({} if source == "yahoo_chart_1m" else {"source": source}))}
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

    def insert_daily_market_history_if_absent(self, rows: list[dict[str, Any]]) -> None:
        """Append unseen official daily rows without replacing an existing source/date."""
        if rows:
            self._request(
                "POST",
                "daily_market_history",
                query=[("on_conflict", "source,symbol,trade_date")],
                rows=rows,
                prefer="resolution=ignore-duplicates,return=minimal",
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
                ("select", "trade_date,symbol,source,source_symbol,open,high,low,close,volume,price_basis,retrieved_at,recorded_at,raw_sha256"),
                ("symbol", f"eq.{symbol}"),
                ("source", f"eq.{source}"),
                ("trade_date", f"gte.{start.isoformat()}"),
                ("trade_date", f"lte.{end.isoformat()}"),
                ("order", "trade_date.asc"),
                ("limit", str(max(1, min(int(limit), 31)))),
            ],
        ) or []

    @staticmethod
    def _round_filters(contract_version, trade_from, trade_to, symbol, task, round_name):
        if contract_version != "cn340-two-round-v1":
            raise ValueError("unsupported round contract")
        if trade_from:
            date.fromisoformat(trade_from)
        if trade_to:
            date.fromisoformat(trade_to)
        if trade_from and trade_to and trade_from > trade_to:
            raise ValueError("invalid round date range")
        if symbol is not None and symbol not in {"ADVANC", "KBANK"}:
            raise ValueError("unsupported round symbol")
        if task is not None and task not in {"task2", "task3"}:
            raise ValueError("unsupported round task")
        if round_name is not None and round_name not in {"morning", "afternoon"}:
            raise ValueError("unsupported prediction round")

    @staticmethod
    def _round_read(query, offset, limit, headers):
        query.extend([("order", "trade_date.desc,symbol.asc,task.asc,round.asc"),
                      ("limit", str(max(1, min(int(limit), 500)))),
                      ("offset", str(max(0, int(offset))))])
        return query

    def record_prediction_round_attempt(self, request: dict[str, Any]) -> dict[str, Any]:
        """Atomically reconcile request key, allocate revision, and append its audit/result."""
        if not isinstance(request, dict) or set(request) != {"request_key", "attempt_id", "slot", "attempt"}:
            raise ValueError("invalid round attempt request")
        if not all(isinstance(request.get(key), str) for key in ("request_key", "attempt_id")):
            raise ValueError("round request and attempt IDs must be UUIDs")
        try:
            from uuid import UUID
            UUID(request["request_key"]); UUID(request["attempt_id"])
        except ValueError as error:
            raise ValueError("round request and attempt IDs must be UUIDs") from error
        from ..operations.global_lease import current_lease
        lease = current_lease()
        envelope = {"p_request": request, "p_owner_id": lease.owner_id, "p_fence": lease.fence}
        payload_bytes = len(json.dumps(envelope, separators=(",", ":")).encode("utf-8"))
        response_headers: dict[str, str] = {}
        started = monotonic_time.perf_counter()
        try:
            result = self._request("POST", "rpc/record_prediction_round_attempt_owned", rows=envelope,
                                   response_headers=response_headers)
        except StorageError as error:
            LOG.warning("round_attempt_rpc outcome=unknown slot=%s request_bytes=%d latency_ms=%.1f failure=%s",
                        "/".join(str(request["slot"].get(key, "")) for key in
                                 ("trade_date", "symbol", "task", "round")), payload_bytes,
                        (monotonic_time.perf_counter() - started) * 1000, str(error))
            raise
        elapsed_ms = (monotonic_time.perf_counter() - started) * 1000
        server_timing = response_headers.get("server-timing", "")
        LOG.info("round_attempt_rpc outcome=response slot=%s request_bytes=%d response_bytes=%s latency_ms=%.1f server_timing=%s",
                 "/".join(str(request["slot"].get(key, "")) for key in
                          ("trade_date", "symbol", "task", "round")), payload_bytes,
                 response_headers.get("codex-response-bytes", "unknown"), elapsed_ms, server_timing[:160])
        if not isinstance(result, dict) or result.get("request_key") != request["request_key"]:
            raise StorageError("round attempt RPC returned no matching acknowledgement")
        return result

    def prediction_round_slots(self, *, contract_version="cn340-two-round-v1", trade_from=None,
                               trade_to=None, symbol=None, task=None, round_name=None,
                               limit=100, offset=0, _response_headers=None):
        self._round_filters(contract_version, trade_from, trade_to, symbol, task, round_name)
        query = [("select", "contract_version,trade_date,symbol,task,round,target_definition_id,calendar_version,readiness_state,readiness_reason,updated_at"),
                 ("contract_version", f"eq.{contract_version}")]
        if trade_from: query.append(("trade_date", f"gte.{trade_from}"))
        if trade_to: query.append(("trade_date", f"lte.{trade_to}"))
        if symbol: query.append(("symbol", f"eq.{symbol}"))
        if task: query.append(("task", f"eq.{task}"))
        if round_name: query.append(("round", f"eq.{round_name}"))
        self._round_read(query, offset, limit, _response_headers)
        return self._request("GET", "prediction_round_slots", query=query,
            prefer="count=exact" if _response_headers is not None else None,
            response_headers=_response_headers) or []

    def prediction_round_attempts(self, *, contract_version="cn340-two-round-v1", trade_from=None,
                                  trade_to=None, symbol=None, task=None, round_name=None,
                                  request_key=None, limit=100, offset=0, _response_headers=None):
        self._round_filters(contract_version, trade_from, trade_to, symbol, task, round_name)
        query = [("select", "attempt_id,request_key,request_payload,contract_version,trade_date,symbol,task,round,revision_no,supersedes_attempt_id,release_id,release_state,release_reason,input_state,execution_status,execution_mode,event_cutoff_at,receipt_cutoff_at,inference_start_at,deadline_at,issued_at,input_snapshot_id,audit,prediction_label,probability_up,predicted_close,created_at"),
                 ("contract_version", f"eq.{contract_version}")]
        if trade_from: query.append(("trade_date", f"gte.{trade_from}"))
        if trade_to: query.append(("trade_date", f"lte.{trade_to}"))
        if symbol: query.append(("symbol", f"eq.{symbol}"))
        if task: query.append(("task", f"eq.{task}"))
        if round_name: query.append(("round", f"eq.{round_name}"))
        if request_key: query.append(("request_key", f"eq.{request_key}"))
        self._round_read(query, offset, limit, _response_headers)
        return self._request("GET", "prediction_round_attempts", query=query,
            prefer="count=exact" if _response_headers is not None else None,
            response_headers=_response_headers) or []

    def prediction_round_outcomes(self, *, contract_version="cn340-two-round-v1", trade_from=None,
                                  trade_to=None, symbol=None, task=None, round_name=None,
                                  limit=100, offset=0, _response_headers=None):
        self._round_filters(contract_version, trade_from, trade_to, symbol, task, round_name)
        query = [("select", "contract_version,trade_date,symbol,task,round,target_definition_id,outcome_kind,value_label,value_numeric,actual_value,reference_kind,reference_value,provenance,created_at"),
                 ("contract_version", f"eq.{contract_version}")]
        if trade_from: query.append(("trade_date", f"gte.{trade_from}"))
        if trade_to: query.append(("trade_date", f"lte.{trade_to}"))
        if symbol: query.append(("symbol", f"eq.{symbol}"))
        if task: query.append(("task", f"eq.{task}"))
        if round_name: query.append(("round", f"eq.{round_name}"))
        self._round_read(query, offset, limit, _response_headers)
        return self._request("GET", "prediction_round_outcomes", query=query,
            prefer="count=exact" if _response_headers is not None else None,
            response_headers=_response_headers) or []

    def record_prediction_round_outcome(self, outcome: dict[str, Any]) -> dict[str, Any]:
        """Append one validated immutable two-round outcome through its RPC."""
        from ..dashboard.round_evaluation import validate_round_outcome
        validated, reason = validate_round_outcome(outcome)
        if reason:
            raise ValueError(f"round outcome is not scoreable: {reason}")
        from ..operations.global_lease import current_lease
        lease = current_lease()
        result = self._request("POST", "rpc/record_prediction_round_outcome_owned",
                               rows={"p_outcome": validated, "p_owner_id": lease.owner_id,
                                     "p_fence": lease.fence})
        expected = {name: validated[name] for name in
                    ("contract_version", "trade_date", "symbol", "task", "round")}
        if not isinstance(result, dict) or any(result.get(key) != value for key, value in expected.items()):
            raise StorageError("round outcome RPC returned no matching acknowledgement")
        return result

    def acquire_prediction_execution_lease(self, owner_id: str, ttl_seconds: int = 90) -> dict[str, Any]:
        result = self._request("POST", "rpc/acquire_prediction_execution_lease",
                               rows={"p_owner_id": owner_id, "p_ttl_seconds": ttl_seconds})
        if not isinstance(result, dict):
            raise StorageError("execution lease acquire returned an invalid response")
        return result

    def renew_prediction_execution_lease(self, owner_id: str, fence: int,
                                         ttl_seconds: int = 90) -> dict[str, Any]:
        result = self._request("POST", "rpc/renew_prediction_execution_lease",
                               rows={"p_owner_id": owner_id, "p_fence": fence,
                                     "p_ttl_seconds": ttl_seconds})
        if not isinstance(result, dict):
            raise StorageError("execution lease renewal returned an invalid response")
        return result

    def release_prediction_execution_lease(self, owner_id: str, fence: int) -> dict[str, Any]:
        result = self._request("POST", "rpc/release_prediction_execution_lease",
                               rows={"p_owner_id": owner_id, "p_fence": fence})
        if not isinstance(result, dict):
            raise StorageError("execution lease release returned an invalid response")
        return result

    def complete_prediction_round_read(self, method, *, identity, **kwargs):
        return self._complete_pages(lambda offset, metadata: method(offset=offset, limit=500,
            _response_headers=metadata, **kwargs), identity)

    def read_bars(self, symbols, interval, event_range, received_by, *, source="yahoo_chart_1m"):
        """Read cutoff-safe Yahoo minute bars for the model target and peer universe."""
        from ..prediction.input_snapshot import InputRead
        if source == "pi_securities_mt5":
            return self._read_mt5_inputs(symbols, interval, event_range, received_by)
        if source == "yahoo_with_mt5_history":
            from .source_merge import merge_by_trade_date
            mt5 = self._read_mt5_inputs(symbols, interval, event_range, received_by)
            yahoo = self.read_bars(symbols, interval, event_range, received_by, source="yahoo_chart_1m")
            settrade = self.read_bars(symbols, interval, event_range, received_by, source="settrade_open_api_1m")
            set_web = self.read_bars(symbols, interval, event_range, received_by, source="set_web_chart_1m")
            return InputRead(merge_by_trade_date(mt5.records, yahoo.records, settrade.records, set_web.records),
                             f"{mt5.provenance}+{yahoo.provenance}+{settrade.provenance}+{set_web.provenance}"
                             ":one-source-per-day+tail",
                             all(part.complete is True for part in (mt5, yahoo, settrade, set_web)))
        allowed = {"ADVANC", "KBANK", "BBL", "KTB", "SCB", "TTB", "KKP", "TISCO"}
        if source not in PROVIDER_BAR_SOURCES or interval != "1m" or not symbols or any(s not in allowed for s in symbols):
            raise ValueError("unapproved round input source or interval")
        start, end = event_range
        cutoff = received_by.isoformat()
        def fetch_page(offset,metadata):
            query=[("select", "symbol,source_symbol,source,trade_date,timestamp,bar_end,open,high,low,close,volume,received_at,recorded_at,content_hash,data_kind,quality,is_complete"),
                ("symbol", f"in.({','.join(symbols)})"), ("source", f"eq.{source}"),
                ("timestamp", f"gte.{start.isoformat()}"), ("bar_end", f"lte.{end.isoformat()}"),
                ("received_at", f"lte.{cutoff}"), ("recorded_at", f"lte.{cutoff}"),
                ("order", "symbol.asc,timestamp.asc,received_at.desc"), ("limit", "500"), ("offset",str(offset))]
            return self._request("GET","market_bars_1m",query=query,prefer="count=exact",response_headers=metadata) or []
        rows=self._complete_pages(fetch_page,lambda row:(row.get("source"),row.get("symbol"),row.get("timestamp"),row.get("received_at")))
        counts={}
        for row in rows:
            key=(row["symbol"],row["timestamp"]);counts[key]=counts.get(key,0)+1
        seen={};records=[]
        for row in rows:
            key=(row["symbol"],row["timestamp"]);index=seen.get(key,0);seen[key]=index+1
            local_start=datetime.fromisoformat(row["timestamp"].replace("Z","+00:00")).astimezone(ZoneInfo("Asia/Bangkok"))
            session="morning" if time(9)<=local_start.time()<time(12,31) else "afternoon"
            records.append(dict(kind="bars",data_kind=row["data_kind"],symbol=row["symbol"],provider_symbol=row["source_symbol"],
            source=row["source"],interval="1m",trade_date=row["trade_date"],event_start=row["timestamp"],event_end=row["bar_end"],
            received_at=row["received_at"],ingested_at=row["recorded_at"],timestamp_convention="bar_open",price_basis="raw",
            fields={key: row[key] for key in ("open","high","low","close","volume")},
            units={"open":"THB","high":"THB","low":"THB","close":"THB","volume":"shares"},
            content_hash=row["content_hash"],revision_id=f'{row["timestamp"]}:{row["received_at"]}',
            revision_no=counts[key]-index,complete=row["is_complete"],session=session,quality=row["quality"],
            reference_kind=None,is_imputed=False))
        return InputRead(tuple(records), f"market_bars_1m:{source}", True)

    def _read_mt5_inputs(self, symbols, interval, event_range, received_by):
        """Read pinned history or the append-only Pi fetch stream; never join Yahoo."""
        from ..prediction.input_snapshot import InputRead, SnapshotError, instant
        import hashlib

        if interval != "1m":
            raise SnapshotError("mt5_interval_not_supported")
        start, end = event_range
        if self.mt5_dataset_id:
            rows = self.batch_e_mt5_bars(self.mt5_dataset_id, tuple(symbols),
                start.date().isoformat(), end.date().isoformat(), intervals=("1m",), include_imputed=False)
        else:
            rows = self.pi_mt5_bars(tuple(symbols), start.date().isoformat(), end.date().isoformat(),
                                    intervals=("1m",), include_imputed=False)
        records = []
        for row in rows:
            if (row["source"] != "pi_securities_mt5" or row["source_timezone"] != "Asia/Bangkok"
                    or not row["is_complete"] or row["is_imputed"]
                    or not start <= instant(row["bar_end"]) <= end
                    or instant(row["received_at"]) > received_by
                    or instant(row["recorded_at"]) > received_by):
                continue
            from ..prediction.source_policy import mt5_input_record
            records.append(mt5_input_record(row, self.mt5_dataset_id, volume_unit=self.mt5_volume_unit))
        return InputRead(tuple(records), f"mt5_batch_e_bars:pi_securities_mt5:{self.mt5_dataset_id}", True)

    def find_prediction_round_attempt(self, request):
        """Small request-key readback, avoiding a second multi-megabyte audit transfer."""
        fields = ("attempt_id,request_key,created_at,revision_no,supersedes_attempt_id,"
                  "issued_at,execution_status,prediction_label,probability_up,predicted_close")
        rows = self._request("GET", "prediction_round_attempts", query=[("select", fields),
            ("request_key", "eq." + request["request_key"]), ("limit", "2")]) or []
        if not rows:
            return None
        if (len(rows) != 1 or rows[0].get("attempt_id") != request["attempt_id"]
                or rows[0].get("request_key") != request["request_key"]):
            raise StorageError("prediction readback identity mismatch")
        row = rows[0]
        for name in ("issued_at", "execution_status", "prediction_label", "probability_up", "predicted_close"):
            expected = request["attempt"].get(name)
            actual = row.get(name)
            if name == "issued_at" and expected and actual:
                if datetime.fromisoformat(expected) == datetime.fromisoformat(actual):
                    continue
            if actual != expected:
                raise StorageError("prediction readback result mismatch")
        if not row.get("created_at"):
            raise StorageError("prediction readback timestamp missing")
        return {**request["slot"], **request["attempt"], **row}

    def read_daily_references(self, symbols, date_range, received_by, *, source="set_web_daily"):
        from ..prediction.input_snapshot import InputRead
        from datetime import datetime, time
        from zoneinfo import ZoneInfo
        thai = ZoneInfo("Asia/Bangkok")
        if source == "set_web_daily":
            if any(s not in {"ADVANC", "KBANK"} for s in symbols):
                raise ValueError("unapproved SET daily-reference symbol")
        elif source == "yahoo_finance":
            allowed = {"^GSPC", "^IXIC", "^VIX", "THD", "THB=X", "^N225", "^HSI"}
            if any(s not in allowed for s in symbols):
                raise ValueError("unapproved Yahoo daily-reference symbol")
        else:
            raise ValueError("unapproved round daily-reference source")
        start,end=date_range
        cutoff=received_by.astimezone(thai)
        def received_before(value):
            parsed=datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed.astimezone(thai) <= cutoff
        rows=[]
        records=[]
        if source == "set_web_daily":
            for symbol in symbols:
                cursor = start
                while cursor <= end:
                    chunk_end = min(end, cursor + timedelta(days=30))
                    rows.extend(self.daily_market_rows(symbol, cursor.isoformat(), chunk_end.isoformat(),
                                                       limit=31, source=source))
                    cursor = chunk_end + timedelta(days=1)
            rows = [row for row in rows if received_before(row["retrieved_at"])
                    and received_before(row["recorded_at"])]
            for row in rows:
                stamp = f'{row["trade_date"]}T16:30:00+07:00'
                fields = {name: float(row[name]) for name in ("open", "high", "low", "close", "volume")}
                records.append(dict(kind="daily_references",data_kind="daily_reference",symbol=row["symbol"],
                    provider_symbol=row["source_symbol"],source=source,interval="1d",trade_date=row["trade_date"],
                    event_start=stamp,event_end=stamp,received_at=row["retrieved_at"],ingested_at=row["recorded_at"],
                    timestamp_convention="reference_event",price_basis=row["price_basis"],fields=fields,
                    units={name:("shares" if name=="volume" else "THB") for name in fields},
                    content_hash=row["raw_sha256"],revision_id=row["raw_sha256"],revision_no=0,
                    complete=True,session="official_close",quality="healthy",reference_kind="official_daily_ohlcv"))
            provenance = "daily_market_history:set_web_daily"
        else:
            rows = self.yahoo_external_daily_rows(tuple(symbols), start.isoformat(), end.isoformat())
            rows = [row for row in rows if received_before(row["retrieved_at"])]
            zones = {"^GSPC": ("America/New_York", time(16, 0), time(9, 30)),
                     "THD": ("America/New_York", time(16, 0), time(9, 30)),
                     "^IXIC": ("America/New_York", time(16, 0), time(9, 30)),
                     "^VIX": ("America/New_York", time(16, 15), time(9, 30)),
                     "THB=X": ("Europe/London", time(23, 59), time(8, 0)),
                     "^N225": ("Asia/Tokyo", time(15, 0), time(9, 0)),
                     "^HSI": ("Asia/Hong_Kong", time(16, 10), time(9, 30))}
            for row in rows:
                symbol, day = row["symbol"], date.fromisoformat(row["trade_date"])
                zone, close_time, open_time = zones[symbol]
                source_zone = ZoneInfo(zone)
                event_time = open_time if day == end and symbol in {"^N225", "^HSI"} else close_time
                stamp = datetime.combine(day, event_time, tzinfo=source_zone).astimezone(thai).isoformat()
                retrieved_at = datetime.fromisoformat(
                    row["retrieved_at"].replace("Z", "+00:00")
                ).astimezone(thai)
                if datetime.fromisoformat(stamp) > retrieved_at:
                    # Yahoo can return a still-forming cross-midnight FX daily row before its close.
                    continue
                fields = {name: float(row[name]) for name in ("open", "high", "low", "close")}
                if row.get("volume") is not None:
                    fields["volume"] = float(row["volume"])
                records.append(dict(kind="daily_references",data_kind="daily_reference",symbol=symbol,
                    provider_symbol=symbol,source=source,interval="1d",trade_date=row["trade_date"],
                    event_start=stamp,event_end=stamp,received_at=row["retrieved_at"],ingested_at=row["retrieved_at"],
                    timestamp_convention="reference_event",price_basis="raw",fields=fields,
                    units={name:("source_units" if name=="volume" else "index_points") for name in fields},
                    content_hash=row["file_sha256"],revision_id=f'{symbol}:{row["trade_date"]}:{row["retrieved_at"]}',
                    revision_no=0,complete=True,session="external_daily",quality="degraded",
                    reference_kind="yahoo_external_daily"))
            provenance = "yahoo_external_daily:yahoo_finance"
        return InputRead(tuple(records), provenance, True)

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

    def batch_e_mt5_bars(
        self, dataset_id: str, symbols: tuple[str, ...], start_date: str, end_date: str,
        *, intervals: tuple[str, ...] = ("1m", "30m"), include_imputed: bool = True,
    ) -> list[dict[str, Any]]:
        """Read one immutable Batch E dataset with complete pagination evidence.

        The dataset id is mandatory so later imports cannot silently change a
        replay's inputs. Imported receipt times are returned as stored and must
        not be treated as historical point-in-time availability.
        """
        if (not isinstance(dataset_id, str) or re.fullmatch(r"[0-9a-f]{64}", dataset_id) is None
                or not symbols or len(set(symbols)) != len(symbols)
                or any(symbol not in {"ADVANC", "KBANK", "BBL", "KTB", "SCB", "TTB", "KKP", "TISCO", "S50F27"}
                       for symbol in symbols)
                or not intervals or len(set(intervals)) != len(intervals)
                or any(interval not in {"1m", "30m", "1d"} for interval in intervals)
                or type(include_imputed) is not bool):
            raise ValueError("invalid Batch E dataset selection")
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
        if start > end or (end - start).days > 120:
            raise ValueError("Batch E read range must contain at most 121 calendar days")

        def fetch_page(offset: int, metadata: dict[str, str]):
            query = [
                ("select", "dataset_id,source,symbol,interval,timestamp,bar_end,trade_date,open,high,low,close,volume,tick_volume,spread,session,is_imputed,is_complete,origin_timestamp,raw_file,raw_sha256,source_row_number,source_timezone,timezone_verified,received_at,recorded_at"),
                ("dataset_id", f"eq.{dataset_id}"),
                ("symbol", f"in.({','.join(symbols)})"),
                ("interval", f"in.({','.join(intervals)})"),
                ("trade_date", f"gte.{start.isoformat()}"),
                ("trade_date", f"lte.{end.isoformat()}"),
            ]
            if not include_imputed:
                query.append(("is_imputed", "eq.false"))
            query.extend([("order", "symbol.asc,interval.asc,timestamp.asc"),
                          ("limit", "500"), ("offset", str(offset))])
            return self._request("GET", "mt5_batch_e_bars", query=query,
                                 prefer="count=exact", response_headers=metadata) or []

        return self._complete_pages(
            fetch_page,
            lambda row: (row.get("dataset_id"), row.get("symbol"), row.get("interval"), row.get("timestamp")),
        )

    def insert_pi_mt5_fetch(self, fetch_id: str, rows: list[dict[str, Any]], *, batch_size: int = 500) -> int:
        """Append one content-addressed M1/D1 Pi fetch snapshot; retries are idempotent."""
        if (not isinstance(fetch_id, str) or re.fullmatch(r"[0-9a-f]{64}", fetch_id) is None
                or type(batch_size) is not int or not 1 <= batch_size <= 1000
                or not rows or any(row.get("dataset_id") != fetch_id for row in rows)):
            raise ValueError("invalid Pi MT5 fetch batch")
        for offset in range(0, len(rows), batch_size):
            self._request("POST", "mt5_batch_e_bars",
                query=[("on_conflict", "dataset_id,symbol,interval,timestamp")],
                rows=rows[offset:offset + batch_size],
                prefer="resolution=ignore-duplicates,return=minimal")
        return len(rows)

    def read_pi_mt5_fetch(self, fetch_id: str, symbols: tuple[str, ...], start_date: str,
                          end_date: str, *, intervals: tuple[str, ...] = ("1m", "1d")) -> list[dict[str, Any]]:
        """Read one persisted paired fetch completely, chunking long D1 spans."""
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
        if start > end:
            raise ValueError("invalid Pi MT5 fetch read range")
        rows = []
        cursor = start
        while cursor <= end:
            chunk_end = min(end, cursor + timedelta(days=120))
            rows.extend(self.batch_e_mt5_bars(fetch_id, symbols, cursor.isoformat(), chunk_end.isoformat(),
                                              intervals=intervals, include_imputed=True))
            cursor = chunk_end + timedelta(days=1)
        return rows

    def pi_mt5_bars(self, symbols: tuple[str, ...], start_date: str, end_date: str, *,
                    intervals: tuple[str, ...] = ("1m",), include_imputed: bool = True) -> list[dict[str, Any]]:
        """Read the append-only Pi stream across fetch IDs, preserving bar revisions."""
        allowed_symbols = {"ADVANC", "KBANK", "BBL", "KTB", "SCB", "TTB", "KKP", "TISCO"}
        if (not symbols or len(set(symbols)) != len(symbols)
                or any(symbol not in allowed_symbols for symbol in symbols)
                or not intervals or len(set(intervals)) != len(intervals)
                or any(interval not in {"1m", "1d"} for interval in intervals)
                or type(include_imputed) is not bool):
            raise ValueError("invalid Pi MT5 stream selection")
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
        if start > end or (end - start).days > 120:
            raise ValueError("Pi MT5 read range must contain at most 121 calendar days")

        rows = []
        cached = self._pi_mt5_cache()
        for symbol in sorted(symbols):  # same order as the server query used to return
            for interval in sorted(intervals):
                series = cached.get((symbol, interval))
                if not series:
                    continue
                days, values = series
                lo, hi = bisect_left(days, start.isoformat()), bisect_right(days, end.isoformat())
                rows.extend(row for row in values[lo:hi] if include_imputed or not row["is_imputed"])
        return [dict(row) for row in rows]

    def _pi_mt5_fingerprint(self) -> str:
        """Row count and newest receipt of the Pi stream; any append changes it."""
        checked = _PI_MT5_FINGERPRINT.get(self.base_url)
        if checked and monotonic_time.monotonic() - checked[0] < 60:
            return checked[1]
        metadata: dict[str, str] = {}
        newest = self._request("GET", "mt5_batch_e_bars", query=[("select", "recorded_at"),
            ("source", "eq.pi_securities_mt5"), ("order", "recorded_at.desc"), ("limit", "1")],
            prefer="count=exact", response_headers=metadata) or []
        total = metadata.get("content-range", "").rpartition("/")[2]
        fingerprint = f"{total}:{newest[0]['recorded_at'] if newest else 'empty'}"
        _PI_MT5_FINGERPRINT[self.base_url] = (monotonic_time.monotonic(), fingerprint)
        return fingerprint

    def _pi_mt5_cache(self) -> dict[tuple[str, str], tuple[list[str], list[dict[str, Any]]]]:
        """All Pi stream revisions, read once per fingerprint and kept on disk.

        The stream is append-only and has been frozen since the demo account expired,
        so one full read replaces hundreds of paged reads per prediction run. Every
        revision is kept, so receipt-cutoff filtering downstream is unchanged.
        """
        import gzip, hashlib, pickle
        fingerprint = self._pi_mt5_fingerprint()
        key = (self.base_url, fingerprint)
        if key in _PI_MT5_MEMORY:
            return _PI_MT5_MEMORY[key]
        name = hashlib.sha256(f"{self.base_url}|{fingerprint}".encode()).hexdigest()[:20]
        path = PI_MT5_CACHE_DIR / f"pi_mt5_{name}.pkl.gz"
        grouped = None
        if path.is_file():
            try:
                with gzip.open(path, "rb") as stream:
                    stored = pickle.load(stream)
                if stored.get("fingerprint") == fingerprint:
                    grouped = stored["grouped"]
            except Exception:
                grouped = None
        if grouped is None:
            def fetch_page(offset: int, metadata: dict[str, str]):
                return self._request("GET", "mt5_batch_e_bars", query=[
                    ("select", "dataset_id,source,symbol,interval,timestamp,bar_end,trade_date,open,high,low,close,volume,session,is_imputed,is_complete,raw_sha256,source_row_number,source_timezone,received_at,recorded_at"),
                    ("source", "eq.pi_securities_mt5"),
                    ("order", "symbol.asc,interval.asc,timestamp.asc,dataset_id.asc"),
                    ("limit", "1000"), ("offset", str(offset))],
                    prefer="count=exact", response_headers=metadata) or []
            rows = self._complete_pages(fetch_page,
                lambda row: (row.get("dataset_id"), row.get("symbol"), row.get("interval"), row.get("timestamp")))
            grouped = {}
            for row in rows:  # already ordered by symbol, interval, timestamp, dataset_id
                days, values = grouped.setdefault((row["symbol"], row["interval"]), ([], []))
                days.append(row["trade_date"])
                values.append(row)
            for days, values in grouped.values():
                if days != sorted(days):
                    raise IncompleteStorageRead("Pi MT5 stream order is inconsistent")
            _PI_MT5_FINGERPRINT.pop(self.base_url, None)
            if self._pi_mt5_fingerprint() != fingerprint:
                raise IncompleteStorageRead("Pi MT5 stream changed during the cache read")
            try:
                PI_MT5_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                temporary = path.with_suffix(".tmp")
                with gzip.open(temporary, "wb", compresslevel=3) as stream:
                    pickle.dump({"fingerprint": fingerprint, "grouped": grouped}, stream, protocol=5)
                temporary.replace(path)
            except OSError:
                pass  # the in-memory copy still serves this process
        _PI_MT5_MEMORY.clear()
        _PI_MT5_MEMORY[key] = grouped
        return grouped

    def latest_pi_mt5_timestamp(self, symbol: str, interval: str) -> str | None:
        """Return the latest complete persisted bar used to resume an incremental fetch."""
        if symbol not in {"ADVANC", "KBANK", "BBL", "KTB", "SCB", "TTB", "KKP", "TISCO"} \
                or interval not in {"1m", "1d"}:
            raise ValueError("invalid Pi MT5 watermark selection")
        rows = self._request("GET", "mt5_batch_e_bars", query=[
            ("select", "timestamp"), ("source", "eq.pi_securities_mt5"), ("symbol", f"eq.{symbol}"),
            ("interval", f"eq.{interval}"), ("is_complete", "eq.true"),
            ("order", "timestamp.desc"), ("limit", "1")]) or []
        return rows[0]["timestamp"] if rows else None

    def latest_pi_mt5_bar(self, symbol: str) -> dict[str, Any] | None:
        """Read one current Pi M1 bar for local dashboard freshness."""
        if symbol not in {"ADVANC", "KBANK", "BBL", "KTB", "SCB", "TTB", "KKP", "TISCO"}:
            raise ValueError("invalid Pi MT5 health symbol")
        rows = self._request("GET", "mt5_batch_e_bars", query=[
            ("select", "timestamp,bar_end,received_at,recorded_at,is_complete"),
            ("source", "eq.pi_securities_mt5"), ("symbol", f"eq.{symbol}"),
            ("interval", "eq.1m"), ("is_complete", "eq.true"),
            ("order", "bar_end.desc,received_at.desc,recorded_at.desc"), ("limit", "1")]) or []
        return rows[0] if rows else None

    def yahoo_external_daily_rows(
        self, symbols: tuple[str, ...], start_date: str, end_date: str,
    ) -> list[dict[str, Any]]:
        """Read the explicitly imported Yahoo external daily series, oldest first."""
        allowed = {"^GSPC", "^IXIC", "^VIX", "THD", "THB=X", "^N225", "^HSI"}
        if not symbols or len(set(symbols)) != len(symbols) or any(symbol not in allowed for symbol in symbols):
            raise ValueError("unsupported Yahoo external daily symbol")
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
        if start > end or (end - start).days > 180:
            raise ValueError("external daily range must contain at most 181 calendar days")
        def fetch_page(offset: int, metadata: dict[str, str]):
            query = [
                ("select", "symbol,trade_date,open,high,low,close,volume,source,retrieved_at,file_sha256"),
                ("symbol", f"in.({','.join(symbols)})"),
                ("trade_date", f"gte.{start.isoformat()}"),
                ("trade_date", f"lte.{end.isoformat()}"),
                ("order", "symbol.asc,trade_date.asc,retrieved_at.asc"),
                ("limit", "500"), ("offset", str(offset)),
            ]
            return self._request("GET", "yahoo_external_daily", query=query,
                                 prefer="count=exact", response_headers=metadata) or []

        return self._complete_pages(fetch_page, lambda row: (
            row.get("symbol"), row.get("trade_date"), row.get("retrieved_at")))

    def latest_manual_mt5_bar(
        self, symbol: str, *, trade_date: str, cutoff_at: str,
    ) -> dict[str, Any] | None:
        rows = self.manual_mt5_bars(symbol, "1m", trade_date=trade_date, before=cutoff_at, limit=1)
        return rows[0] if rows else None

    def insert_prediction(self, row: dict[str, Any]) -> None:
        """Append one immutable prediction row."""
        if row.get("task") not in {"task2", "task3"}:
            raise ValueError("unsupported active prediction task")
        self._request("POST", "predictions", rows=[row], prefer="return=minimal")

    def insert_prediction_audit(self, row: dict[str, Any], *, task: str) -> None:
        """Append the audit row associated with one prediction."""
        if not isinstance(row.get("prediction_id"), str) or not row["prediction_id"]:
            raise ValueError("prediction_id is required for an active prediction audit")
        if task not in {"task2", "task3"}:
            raise ValueError("unsupported active prediction audit task")
        self._request("POST", "prediction_audit", rows=[row], prefer="return=minimal")

    def insert_outcome(self, row: dict[str, Any]) -> None:
        """Append one observed outcome; callers must not overwrite predictions."""
        if row.get("task1_label") is not None:
            raise ValueError("Task 1 outcome labels are retired")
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
        if symbol not in {"ADVANC", "KBANK"} or task not in {"task2", "task3"}:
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
            if task == "task2":
                allowed_labels = {"Up", "Not Up"}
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
        if filters and filters.get("task") not in {None, "task2", "task3"}:
            raise ValueError("unsupported active prediction task filter")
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
        query.append(("task", "in.(task2,task3)"))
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
