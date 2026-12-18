"""Tiny HTTP server for cron fetches and the live health dashboard."""

from __future__ import annotations

from datetime import UTC, datetime, time
import hmac
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlsplit
from zoneinfo import ZoneInfo

from .. import SESSIONS, SYMBOLS, TIMEZONE
from ..market_data.fetch_once import floor_candle
from .runtime import make_storage, missing_environment, run_predict
from ..market_data.supabase_storage import StorageError, SupabaseStorage
from ..market_data.feed_policy import hybrid_enabled
from ..prediction.trading_calendar import CalendarError, load_calendar


@contextmanager
def _no_job():
    yield


def local_origins() -> set[str]:
    """Browser origins of this machine's dashboard: the port the browser uses, which
    differs from PORT when Docker maps another host port (CN340_PUBLIC_PORT)."""
    port = os.environ.get("CN340_PUBLIC_PORT") or os.environ.get("PORT", "7860")
    return {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}


THAI_TIMEZONE = ZoneInfo(TIMEZONE)
STALE_AFTER_SECONDS = 180
TRADING_CALENDAR = load_calendar()
MARKET_DATA_SOURCE = "settrade_web"

# The hosted Vercel review site serves this page; locally it is at /review.
DASHBOARD_PATH = Path(__file__).resolve().parents[3] / "public" / "index.html"
DASHBOARD_ASSET_ROOT = DASHBOARD_PATH.parent / "dashboard"
V2_INDEX_PATH = DASHBOARD_ASSET_ROOT / "v2" / "index.html"


def utc_now() -> datetime:
    return datetime.now(UTC)


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else None


def market_is_open(now: datetime) -> bool:
    local = now.astimezone(THAI_TIMEZONE)
    try:
        trading_day = TRADING_CALENDAR.is_trading_day(local.date())
    except CalendarError:
        trading_day = False
    if not trading_day:
        return False
    return any(
        time.fromisoformat(start) <= local.time() < time.fromisoformat(end)
        for _, start, end in SESSIONS
    )


def market_session(now: datetime) -> str:
    local = now.astimezone(THAI_TIMEZONE)
    try:
        trading_day = TRADING_CALENDAR.is_trading_day(local.date())
    except CalendarError:
        trading_day = False
    if not trading_day:
        return "closed"
    for session, start, end in SESSIONS:
        if time.fromisoformat(start) <= local.time() < time.fromisoformat(end):
            return session
    return "closed"


def is_local_storage(storage: SupabaseStorage) -> bool:
    host = (urlsplit(getattr(storage, "base_url", "")).hostname or "").lower()
    return os.environ.get("CN340_LOCAL_WORKBENCH") == "1" or host in {"localhost", "127.0.0.1", "::1"}


def build_local_pi_health(storage: SupabaseStorage, *, now: datetime | None = None) -> dict[str, Any]:
    checked = (now or utc_now()).astimezone(THAI_TIMEZONE)
    symbols = {}
    try:
        for symbol in SYMBOLS:
            supported = symbol in {"ADVANC", "KBANK", "BBL", "KTB", "SCB", "TTB", "KKP", "TISCO"}
            latest = storage.latest_pi_mt5_bar(symbol) if supported else None
            event = _parse_time(latest.get("bar_end")) if latest else None
            age = (checked.astimezone(UTC) - event).total_seconds() if event else None
            state = "UNSUPPORTED" if not supported else "NO_DATA" if not latest else "AVAILABLE" if not market_is_open(checked) else "FRESH" if age is not None and 0 <= age <= STALE_AFTER_SECONDS else "STALE"
            symbols[symbol] = {"status":state,"source":"pi_securities_mt5","last_observation_time":latest.get("timestamp") if latest else None,
                "last_source_data_time":latest.get("bar_end") if latest else None,"last_successful_received_time":latest.get("received_at") if latest else None,
                "last_complete_bar_end":latest.get("bar_end") if latest else None,"data_delay_seconds":age,
                "candle_ready":bool(latest),"candles":{}}
    except StorageError:
        return {"status":"error","checked_at":checked.isoformat(),"market_open":market_is_open(checked),
            "market_session":market_session(checked),"symbols":{},"database":"error","source":"pi_securities_mt5",
            "error":"Local Pi data is unavailable"}
    states={row["status"] for row in symbols.values() if row["status"] != "UNSUPPORTED"}
    overall="healthy" if states <= {"AVAILABLE","FRESH"} else "degraded"
    return {"status":overall,"checked_at":checked.isoformat(),"market_open":market_is_open(checked),
        "market_session":market_session(checked),"symbols":symbols,"database":"ok","source":"pi_securities_mt5"}


def build_health(
    storage: SupabaseStorage, *, now: datetime | None = None, source: str = MARKET_DATA_SOURCE,
    _legacy_only: bool = False,
) -> dict[str, Any]:
    checked_at = now or utc_now()
    if hybrid_enabled() and source == MARKET_DATA_SOURCE and not _legacy_only:
        from ..market_data.market_feed import hybrid_health

        legacy = build_health(storage, now=checked_at, source=MARKET_DATA_SOURCE, _legacy_only=True)
        try:
            return hybrid_health(storage, legacy, now=checked_at, calendar=TRADING_CALENDAR)
        except StorageError:
            return {**legacy, "source": "hybrid", "database": "error", "status": "error",
                    "error": "Hybrid market-data schema unavailable; apply migration 010"}
        except CalendarError:
            return {**legacy, "source": "hybrid", "status": "degraded", "market_open": False,
                    "market_session": "unknown", "calendar_state": "unavailable"}
    try:
        observations, candles_by_interval = storage.health_rows(source=source)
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
            "source": source,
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
        source_time = _parse_time(success.get("source_data_time")) if success else None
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
        elif any(
            stamp is None or not 0 <= (checked_at - stamp.astimezone(UTC)).total_seconds() <= STALE_AFTER_SECONDS
            for stamp in (success_time, source_time)
        ):
            status = "STALE"
        else:
            status = "HEALTHY"

        observation_time = _parse_time(success.get("observation_time")) if success else None
        candle_end = _parse_time(candle.get("bar_end")) if candle else None
        candle_ready = bool(observation_time and candle_end and candle_end >= floor_candle(observation_time))
        health[symbol] = {
            "status": status,
            "source": source,
            "last_observation_time": success.get("observation_time") if success else None,
            "last_source_data_time": success.get("source_data_time") if success else None,
            "last_successful_received_time": success.get("received_time") if success else None,
            "last_complete_bar_end": candle.get("bar_end") if candle and candle.get("health", "healthy") == "healthy" else None,
            "last_candle_bar_end": candle.get("bar_end") if candle else None,
            "latency_ms": success.get("latency_ms") if success else None,
            "data_delay_seconds": success.get("data_delay_seconds") if success else None,
            "candle_ready": bool(candle_ready and candle.get("health", "healthy") == "healthy"),
            "error": latest_error.get("error_message") if latest_error else None,
            "candles": {
                interval: {
                    "last_complete_bar_end": row.get("bar_end") if row and row.get("health", "healthy") == "healthy" else None,
                    "last_candle_bar_end": row.get("bar_end") if row else None,
                    "available": bool(row),
                    "health": row.get("health", "healthy") if row else "invalid",
                    "expected_observations": row.get("expected_observations") if row else None,
                    "actual_observations": row.get("actual_observations") if row else None,
                    "missing_observations": row.get("missing_observations") if row else None,
                    "coverage_ratio": row.get("coverage_ratio") if row else None,
                    "quality_flags": row.get("quality_flags", []) if row else [],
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
        "source": source,
    }


class Application:
    def __init__(
        self,
        storage: SupabaseStorage,
        fetch_action: Callable[[], dict[str, Any]] | None,
        fetch_secret: str,
        predict_action: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        if not fetch_secret:
            raise ValueError("FETCH_ENDPOINT_SECRET is missing")
        self.storage = storage
        self.fetch_action = fetch_action
        self.fetch_secret = fetch_secret
        self.predict_action = predict_action

    @staticmethod
    def _json(status: int, payload: dict[str, Any]) -> tuple[int, str, bytes]:
        return status, "application/json; charset=utf-8", json.dumps(payload, separators=(",", ":")).encode()

    def handle(self, method: str, path: str, headers: dict[str, str], body: bytes = b"") -> tuple[int, str, bytes]:
        parsed = urlsplit(path)
        route = parsed.path
        query = parse_qs(parsed.query)
        if route == "/api/review":
            if method != "GET": return self._json(405, {"status": "error", "error": "Read-only endpoint"})
            from . import workbench
            try:
                from_values, through_values = query.get("from", []), query.get("through", [])
                if len(from_values) != 1 or len(through_values) != 1:
                    raise ValueError("Choose one bounded date range")
                return self._json(200, workbench.candidate_history(from_values[0], through_values[0]))
            except ValueError as error:
                return self._json(400, {"status": "error", "error": str(error)})
            except Exception as error:
                return self._json(503, {"status": "unavailable", "error": f"Review data unavailable: {type(error).__name__}"})
        if route == "/api/workbench/backfill-status":
            if method != "GET": return self._json(405, {"error": "Method not allowed"})
            from .auto_backfill import STATUS
            enabled = os.environ.get("CN340_LOCAL_WORKBENCH") == "1" and os.environ.get("CN340_AUTO_BACKFILL", "1") != "0"
            return self._json(200, {"enabled": enabled, **STATUS})
        if route == "/api/workbench/health":
            if method != "GET": return self._json(405, {"error": "Method not allowed"})
            from . import workbench
            return self._json(200,workbench.health())
        if route in {"/api/workbench/delivery/contract", "/api/workbench/delivery/dispatch"}:
            from . import workbench_delivery
            if route.endswith("/contract"):
                if method != "GET": return self._json(405,{"error":"Method not allowed"})
                try: return self._json(200,workbench_delivery.inspect_hosted_contract())
                except Exception as error: return self._json(503,{"error":f"Hosted read-only check failed: {type(error).__name__}: {str(error)[:300]}"})
            if method != "POST": return self._json(405,{"error":"Method not allowed"})
            supplied=headers.get('x-fetch-secret','');origin=headers.get('origin','')
            if not hmac.compare_digest(supplied,self.fetch_secret) and origin not in local_origins():
                return self._json(401,{"error":"Unauthorized"})
            try:
                payload=json.loads(body or b'{}')
                if not isinstance(payload,dict) or not isinstance(payload.get('job_id'),str): raise ValueError('job_id is required')
                return self._json(200,workbench_delivery.dispatch_job(payload['job_id']))
            except (ValueError,json.JSONDecodeError) as error: return self._json(400,{"error":str(error)})
            except Exception as error: return self._json(503,{"error":f"Delivery dispatcher failed: {type(error).__name__}: {str(error)[:300]}"})
        if route in {"/api/workbench/one-click", "/api/workbench/one-click/mock-readback"}:
            from . import workbench
            try:
                if method == "GET" and route.endswith("one-click"):
                    day=query.get("date",[None])[0]
                    return self._json(200,{"jobs":workbench.read_one_click(day),"deliveries":workbench.read_local_deliveries(day),
                        "hosted_writes_enabled":os.environ.get("CN340_CANONICAL_WRITES_ENABLED") == "YES",
                        "verified_live_eligible":False})
                if method != "POST": return self._json(405,{"error":"Method not allowed"})
                supplied=headers.get("x-fetch-secret","");origin=headers.get("origin","")
                if not hmac.compare_digest(supplied,self.fetch_secret) and origin not in local_origins():
                    return self._json(401,{"error":"Unauthorized"})
                payload=json.loads(body or b"{}")
                if not isinstance(payload,dict): raise ValueError("JSON object required")
                if route.endswith("mock-readback"):
                    result=workbench.mock_local_delivery(payload.get("job_id",""))
                    return self._json(200,result)
                result=workbench.create_one_click(payload.get("date",""),payload.get("round","morning"),
                    payload.get("mode","PREVIEW"),payload.get("tasks"),payload.get("symbols"),
                    payload.get("sources"),payload.get("job_id"))
                hosted_state=("PENDING_LIVE_EXECUTION" if payload.get("mode") == "LIVE"
                              else "NOT_SENT_REQUIRES_SEPARATE_APPROVAL")
                return self._json(202,{**result,"hosted_delivery":hosted_state,
                    "verified_live_eligible":False})
            except (ValueError,json.JSONDecodeError) as error: return self._json(400,{"error":str(error)})
            except workbench.LiveExecutionBlocked as error: return self._json(409,{"error":str(error)})
            except Exception as error: return self._json(503,{"error":str(error)[:500]})
        if route in {"/api/workbench/evaluations", "/api/workbench/evaluations/resolve"}:
            from . import workbench_evaluation
            try:
                if route.endswith("/resolve"):
                    if method != "POST": return self._json(405, {"error": "Method not allowed"})
                    supplied=headers.get("x-fetch-secret","");origin=headers.get("origin","")
                    if not hmac.compare_digest(supplied,self.fetch_secret) and origin not in local_origins():
                        return self._json(401,{"error":"Unauthorized"})
                    payload=json.loads(body or b'{}')
                    if not isinstance(payload,dict): raise ValueError("JSON object required")
                    if 'refresh_bars' in payload:
                        if type(payload['refresh_bars']) is not bool: raise ValueError('refresh_bars must be boolean')
                        return self._json(200,workbench_evaluation.resolve(payload.get("date",""),payload.get("round","both"),
                            refresh_bars=payload['refresh_bars']))
                    return self._json(200,workbench_evaluation.resolve(payload.get("date",""),payload.get("round","both")))
                if method != "GET": return self._json(405, {"error": "Method not allowed"})
                def one(name):
                    values=query.get(name,[])
                    if len(values)>1: raise ValueError("duplicate evaluation filter")
                    return values[0] if values else None
                return self._json(200,workbench_evaluation.read(one("date"),one("from"),one("to")))
            except (ValueError, json.JSONDecodeError) as error:
                return self._json(400,{"error":str(error)})
            except Exception as error:
                return self._json(503,{"error":str(error)[:500]})
        if route == "/api/workbench/metrics-export.xlsx":
            from . import workbench_evaluation
            if method != "GET": return self._json(405, {"error": "Method not allowed"})
            try:
                through_values = query.get("through", [])
                if len(through_values) > 1: raise ValueError("duplicate evaluation filter")
                through = through_values[0] if through_values else datetime.now(THAI_TIMEZONE).date().isoformat()
                data = workbench_evaluation.read(through_text=through)
                return (200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        workbench_evaluation.metrics_xlsx(data["dashboard"]))
            except ValueError as error:
                return self._json(400, {"error": str(error)})
            except Exception as error:
                return self._json(503, {"error": f"Metrics export failed: {type(error).__name__}"})
        if route == "/api/workbench/export":
            if method != "GET": return self._json(405, {"error": "Method not allowed"})
            from . import workbench
            try:
                output_format=query.get('format',['json'])[0]
                content_type='application/json; charset=utf-8' if output_format=='json' else 'text/csv; charset=utf-8'
                return 200,content_type,workbench.export(query.get('date',[None])[0],output_format).encode('utf-8')
            except ValueError as error: return self._json(400,{'error':str(error)})
            except Exception as error: return self._json(503,{'error':str(error)[:500]})
        if route == "/api/workbench/cancel":
            from . import workbench
            if method!='POST': return self._json(405,{'error':'Method not allowed'})
            supplied=headers.get('x-fetch-secret','');origin=headers.get('origin','')
            if not hmac.compare_digest(supplied,self.fetch_secret) and origin not in local_origins():
                return self._json(401,{'error':'Unauthorized'})
            try:
                payload=json.loads(body or b'{}')
                if not isinstance(payload,dict): raise ValueError('JSON object required')
                return self._json(200,workbench.cancel(payload.get('kind'),payload.get('id')))
            except (ValueError,json.JSONDecodeError) as error: return self._json(400,{'error':str(error)})
            except Exception as error: return self._json(503,{'error':str(error)[:500]})
        if route == "/api/workbench/preview":
            if method != 'POST': return self._json(405, {'error':'Method not allowed'})
            if headers.get('origin','') not in local_origins():
                return self._json(401, {'error':'Unauthorized'})
            from . import activity, workbench
            payload={}
            started=datetime.now(UTC)
            try:
                payload=json.loads(body or b'{}')
                if not isinstance(payload,dict): raise ValueError('JSON object required')
                check_only=payload.get('check_only') is True
                label=f"{payload.get('round','morning')} {payload.get('date','')}"
                with activity.job('check' if check_only else 'predict') if not check_only else _no_job():
                    if not check_only:
                        activity.log(f'Predict {label}: started', 'info')
                    settrade=yahoo=set_web=None
                    if os.environ.get('CN340_LOCAL_WORKBENCH')=='1' and payload.get('date')==datetime.now(ZoneInfo('Asia/Bangkok')).date().isoformat():
                        from .auto_backfill import refresh_set_web_now,refresh_settrade_now,refresh_yahoo_now
                        if not check_only: activity.log('Yahoo: fetching the newest 1-minute bars…')
                        yahoo=refresh_yahoo_now()
                        settrade=refresh_settrade_now()  # pull the delayed tail just before reading inputs
                        if not check_only:
                            activity.log(*activity.describe_yahoo(yahoo))
                            activity.log(activity.describe_settrade(settrade))
                            activity.log('SET web: reading the newest minutes from set.or.th…')
                            set_web=refresh_set_web_now()  # a browser start is too slow for every readiness check
                            activity.log(*activity.describe_set_web(set_web))
                    elif not check_only:
                        activity.log('Past date: using stored bars only (no refresh)')
                    result=workbench.preview_snapshot(payload.get('date',''),payload.get('round','morning'),
                        payload.get('tasks'),payload.get('symbols'),payload.get('input_policy','ROUND_AS_OF'),
                        mode=payload.get('mode','PREVIEW'),
                        check_only=check_only,readiness_id=payload.get('readiness_id'))
                    if settrade is not None: result['settrade_refresh'],result['yahoo_refresh']=settrade,yahoo
                    if set_web is not None: result['set_web_refresh']=set_web
                    if payload.get('auto_select') is True and not result.get('check_only'):
                        try: result['auto_selected']=workbench.auto_select_best(result['trade_date'],payload.get('round','both'))
                        except Exception as error: result['auto_select_error']=str(error)[:300]
                    seconds=(datetime.now(UTC)-started).total_seconds()
                    if check_only:
                        activity.log(activity.describe_check(label,result,seconds),source='check')
                    else:
                        text,level=activity.describe_saved(result,seconds)
                        activity.log(text,level)
                return self._json(200,result)
            except (ValueError, TypeError, AttributeError) as error:
                if payload.get('check_only') is not True: activity.log(f'Predict failed: {str(error)[:200]}','error')
                return self._json(400,{'error':str(error)})
            except Exception as error:
                if payload.get('check_only') is not True: activity.log(f'Predict failed: {str(error)[:200]}','error')
                return self._json(503,{'error':str(error)[:400]})
        if route == "/api/workbench/activity":
            if method != 'GET': return self._json(405, {'error':'Method not allowed'})
            from . import activity
            try: since=int(query.get('since',['0'])[0])
            except ValueError: return self._json(400,{'error':'since must be an integer'})
            return self._json(200,activity.since(since))
        if route == "/api/workbench/candidates":
            from . import workbench
            try:
                if method == 'GET':
                    return self._json(200,workbench.candidate_choices(query.get('date',[''])[0],
                        query.get('round',['both'])[0]))
                if method != 'POST': return self._json(405,{'error':'Method not allowed'})
                if headers.get('origin','') not in local_origins():
                    return self._json(401,{'error':'Unauthorized'})
                payload=json.loads(body or b'{}')
                if not isinstance(payload,dict): raise ValueError('JSON object required')
                if payload.get('automatic') is True:
                    result=workbench.restore_automatic(payload.get('date',''),payload.get('round',''),
                        payload.get('task',''),payload.get('symbol',''))
                else:
                    result=workbench.select_candidate(payload.get('date',''),payload.get('round',''),
                        payload.get('task',''),payload.get('symbol',''),payload.get('attempt_id',''),
                        payload.get('expected_revision'),confirm=payload.get('confirm') is True,selected_by='user')
                return self._json(200,result)
            except (ValueError,TypeError,AttributeError,json.JSONDecodeError) as error:
                return self._json(400,{'error':str(error)[:500]})
            except Exception as error: return self._json(503,{'error':str(error)[:500]})
        if route == "/api/workbench/sync":
            from . import workbench_sync
            try:
                if method == "GET":
                    return self._json(200,{"outbox":workbench_sync.read(query.get("date",[None])[0]),
                        "hosted_write_enabled":os.environ.get("CN340_LOCAL_FIRST_SYNC_ENABLED")=="YES"})
                if method != "POST": return self._json(405,{"error":"Method not allowed"})
                if headers.get('origin','') not in local_origins():
                    return self._json(401,{"error":"Unauthorized"})
                payload=json.loads(body or b'{}')
                if not isinstance(payload,dict): raise ValueError("JSON object required")
                return self._json(200,workbench_sync.sync_date(payload.get("date","")))
            except (ValueError,TypeError,AttributeError,json.JSONDecodeError) as error:
                return self._json(400,{"error":str(error)[:500]})
            except Exception as error: return self._json(503,{"error":str(error)[:500]})
        if route == "/api/workbench/preview/save-selected":
            if method != 'POST': return self._json(405, {'error':'Method not allowed'})
            if headers.get('origin','') not in local_origins():
                return self._json(401, {'error':'Unauthorized'})
            from . import workbench
            try:
                payload=json.loads(body or b'{}')
                return self._json(200,workbench.save_selected_preview(payload.get('preview_id'),
                    payload.get('selected_slots'),confirm=payload.get('confirm') is True))
            except (ValueError,TypeError,AttributeError,json.JSONDecodeError) as error:
                return self._json(400,{'error':str(error)[:500]})
            except Exception as error: return self._json(503,{'error':str(error)[:500]})
        if route == "/api/workbench/preview/retry-save":
            if method != 'POST': return self._json(405, {'error':'Method not allowed'})
            if headers.get('origin','') not in local_origins():
                return self._json(401, {'error':'Unauthorized'})
            from . import workbench
            try:
                payload=json.loads(body or b'{}')
                return self._json(200,workbench.retry_preview_save(payload.get('preview_id')))
            except (ValueError,TypeError,AttributeError,json.JSONDecodeError) as error:
                return self._json(400,{'error':str(error)[:500]})
            except Exception as error: return self._json(503,{'error':str(error)[:500]})
        if route == "/api/workbench/preview/mock-readback":
            if method != 'POST': return self._json(405, {'error':'Method not allowed'})
            if headers.get('origin','') not in local_origins():
                return self._json(401, {'error':'Unauthorized'})
            from . import workbench
            try:
                payload=json.loads(body or b'{}')
                return self._json(200,workbench.mock_preview_readback(payload.get('run_id')))
            except (ValueError,TypeError,AttributeError,json.JSONDecodeError) as error:
                return self._json(400,{'error':str(error)[:500]})
            except Exception as error: return self._json(503,{'error':str(error)[:500]})
        if route == "/api/workbench":
            from . import workbench
            try:
                if method == "GET":
                    return self._json(200, {"runs": workbench.read(query.get("date", [None])[0])})
                if method == "POST":
                    supplied = headers.get("x-fetch-secret", "")
                    origin = headers.get("origin", "")
                    if not hmac.compare_digest(supplied, self.fetch_secret) and origin not in local_origins():
                        return self._json(401, {"error": "Unauthorized"})
                    payload = json.loads(body or b"{}")
                    if not isinstance(payload, dict): raise ValueError("JSON object required")
                    result = workbench.create(payload.get("date", ""), payload.get("round", "morning"),
                        payload.get("mode", "PREVIEW"), payload.get("tasks"), payload.get("symbols"), payload.get("run_id"))
                    return self._json(202, result)
                return self._json(405, {"error": "Method not allowed"})
            except (ValueError, json.JSONDecodeError) as error:
                return self._json(400, {"error": str(error)})
            except Exception as error:
                return self._json(503, {"error": str(error)[:500]})
        if route in {"/api/workbench/data-jobs", "/api/workbench/readiness"}:
            from . import workbench
            try:
                if method == "GET" and route.endswith("data-jobs"):
                    return self._json(200,{"jobs":workbench.read_fetch(query.get("date",[None])[0])})
                if method != "POST": return self._json(405,{"error":"Method not allowed"})
                supplied=headers.get("x-fetch-secret","");origin=headers.get("origin","")
                if not hmac.compare_digest(supplied,self.fetch_secret) and origin not in local_origins():
                    return self._json(401,{"error":"Unauthorized"})
                payload=json.loads(body or b"{}")
                if not isinstance(payload,dict): raise ValueError("JSON object required")
                if route.endswith("data-jobs"):
                    result=workbench.create_fetch(payload.get("date",""),payload.get("round","morning"),payload.get("mode","PREVIEW"),payload.get("tasks"),payload.get("symbols"),payload.get("sources",["pi_mt5","yahoo"]),payload.get("job_id"))
                    return self._json(202,result)
                result=workbench.readiness(payload.get("date",""),payload.get("round","morning"),payload.get("mode","PREVIEW"),payload.get("tasks",["task2","task3"]),payload.get("symbols",["ADVANC","KBANK"]),payload.get("input_policy","ROUND_AS_OF"))
                return self._json(200,result)
            except (ValueError,json.JSONDecodeError) as error: return self._json(400,{"error":str(error)})
            except Exception as error: return self._json(503,{"error":str(error)[:500]})
        if method == "GET" and route == "/review":
            try:
                dashboard = DASHBOARD_PATH.read_bytes()
            except OSError:
                return self._json(503, {"status": "error", "error": "Dashboard unavailable"})
            return 200, "text/html; charset=utf-8", dashboard
        if method == "GET" and route == "/":
            try:
                page = V2_INDEX_PATH.read_bytes()
            except OSError:
                return self._json(503, {"status": "error", "error": "Dashboard v2 unavailable"})
            return 200, "text/html; charset=utf-8", page
        if method == "GET" and route.startswith("/dashboard/"):
            relative_path = unquote(route.removeprefix("/dashboard/"))
            try:
                asset_path = (DASHBOARD_ASSET_ROOT / relative_path).resolve()
                asset_path.relative_to(DASHBOARD_ASSET_ROOT.resolve())
            except (OSError, ValueError):
                return self._json(404, {"status": "error", "error": "Not found"})
            asset_types = {
                ".css": "text/css; charset=utf-8",
                ".js": "text/javascript; charset=utf-8",
                ".svg": "image/svg+xml",
            }
            content_type = asset_types.get(asset_path.suffix)
            if not content_type or not asset_path.is_file():
                return self._json(404, {"status": "error", "error": "Not found"})
            try:
                return 200, content_type, asset_path.read_bytes()
            except OSError:
                return self._json(404, {"status": "error", "error": "Not found"})
        if method == "GET" and route in {"/health", "/api/health"}:
            payload = (build_local_pi_health(self.storage) if is_local_storage(self.storage)
                       else build_health(self.storage, source=MARKET_DATA_SOURCE))
            return self._json(200 if payload.get("database") == "ok" else 503, payload)
        if method == "GET" and route == "/api/capabilities":
            from ..dashboard.catalog import dashboard_capabilities

            return self._json(200, dashboard_capabilities())
        if method == "GET" and route == "/api/us_market":
            from api.us_market import read_us_market

            status, payload = read_us_market(query)
            return self._json(status, payload)
        if method == "GET" and route == "/api/metrics":
            from api.metrics import read_metrics
            if is_local_storage(self.storage) and query.get("contract_version"):
                from . import workbench_evaluation
                from datetime import date, timedelta
                from ..prediction.prediction_schedule import load_round_policy
                try:
                    for name in ("contract_version", "days", "from", "to", "symbol", "task", "round"):
                        if len(query.get(name, [])) > 1:
                            raise ValueError
                    if (query.get("symbol", [None])[0] not in {None, "ADVANC", "KBANK"}
                            or query.get("task", [None])[0] not in {None, "task2", "task3"}
                            or query.get("round", [None])[0] not in {None, "morning", "afternoon"}):
                        raise ValueError
                    today = datetime.now(THAI_TIMEZONE).date()
                    if query.get("days"):
                        days = int(query["days"][0])
                        if days not in {7, 30, 90}:
                            raise ValueError
                        start, end = today - timedelta(days=days - 1), today
                        window = {"from": start.isoformat(), "to": end.isoformat(), "mode": "rolling", "days": days}
                    elif query.get("from") or query.get("to"):
                        if len(query.get("from", [])) != 1 or len(query.get("to", [])) != 1:
                            raise ValueError
                        start, end = date.fromisoformat(query["from"][0]), date.fromisoformat(query["to"][0])
                        if start.isoformat() != query["from"][0] or end.isoformat() != query["to"][0] or start > end or end > today:
                            raise ValueError
                        window = {"from": start.isoformat(), "to": end.isoformat(), "mode": "custom", "days": None}
                    else:
                        start, end = None, today
                        window = {"from": None, "to": today.isoformat(), "mode": "all_time", "days": None}
                    policy = load_round_policy()
                    if query["contract_version"] != [policy.contract_version]:
                        raise ValueError
                    payload = workbench_evaluation.read(
                        from_text=start.isoformat() if start else None,
                        to_text=end.isoformat() if start else None,
                        through_text=end.isoformat() if not start else None)
                    filters = {name: query.get(name, [None])[0] for name in ("symbol", "task", "round")}
                    all_groups = [dict(item, n=item.get("sample_size", 0)) for item in payload["metrics"]
                        if all(value is None or item.get(name) == value for name, value in filters.items())]
                    excluded = {}
                    for item in all_groups:
                        for reason, count in item.get("pending_reasons", {}).items():
                            excluded[reason] = excluded.get(reason, 0) + count
                    groups = [item for item in all_groups if item.get("sample_size", 0) > 0]
                    count = sum(item.get("sample_size", 0) for item in groups)
                    return self._json(200, {"status": "available" if count else "pending",
                        "reason": None if count else "no_selected_candidate_with_actual",
                        "complete": True, "contract_version": policy.contract_version,
                        "window": window, "round_aware": True, "data_scope": "local_workbench_experimental",
                        "groups": groups, "coverage": [], "excluded": excluded,
                        "metric_coverage": payload["metric_coverage"],
                        "attempt_count": payload["evaluation_history_count"], "outcome_count": None,
                        "data_present": bool(payload["evaluation_history_count"]),
                        "verified_live_eligible": False})
                except ValueError:
                    return self._json(400, {"status": "error", "error": "Invalid round metrics filter"})
                except Exception:
                    return self._json(503, {"status": "unavailable", "reason": "local_evaluation_read_failed",
                        "complete": False, "contract_version": load_round_policy().contract_version,
                        "groups": [], "coverage": [], "verified_live_eligible": False})
            status, payload = read_metrics(self.storage, query)
            return self._json(status, payload)
        if method == "GET" and route == "/api/predictions":
            from api.predictions import read_predictions

            status, payload = read_predictions(self.storage, query)
            return self._json(status, payload)
        if method == "GET" and route == "/api/rounds":
            from api.rounds import read_local_workbench_rounds, read_rounds
            try:
                status, payload = (read_local_workbench_rounds(query) if is_local_storage(self.storage)
                                   else read_rounds(self.storage, query))
            except Exception:
                return self._json(503, {"status": "error", "error": "Local workbench round history unavailable",
                    "data_scope": "local_workbench_experimental", "complete": False})
            return self._json(status, payload)
        if method == "GET" and route == "/api/candles":
            from api.candles import read_candles
            status, payload = read_candles(self.storage, query, local_pi=is_local_storage(self.storage))
            return self._json(status, payload)
        if method == "POST" and route == "/fetch":
            if self.fetch_action is None:
                return self._json(410, {
                    "status": "disabled",
                    "error": "Use the Settrade browser collector for market-data collection",
                })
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
        if method == "POST" and route == "/predict":
            supplied = headers.get("x-fetch-secret", "")
            if not hmac.compare_digest(supplied, self.fetch_secret):
                return self._json(401, {"status": "error", "error": "Unauthorized"})
            if self.predict_action is None:
                return self._json(503, {"status": "error", "error": "Prediction runner unavailable"})
            try:
                from .runtime import two_round_runtime_enabled
                if two_round_runtime_enabled():
                    return self._json(503, {
                        "status": "disabled",
                        "error": "Two-round predictions require the persistent worker",
                    })
                result = self.predict_action()
            except StorageError:
                return self._json(503, {"status": "error", "error": "Database unavailable"})
            except Exception:
                return self._json(500, {"status": "error", "error": "Internal server error"})
            return self._json(200 if result.get("status") in {"ok", "degraded"} else 503, result)
        if route == "/fetch":
            return self._json(405, {"status": "error", "error": "Method not allowed"})
        if route == "/predict":
            return self._json(405, {"status": "error", "error": "Method not allowed"})
        return self._json(404, {"status": "error", "error": "Not found"})


class Handler(BaseHTTPRequestHandler):
    app: Application

    def _handle(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length", "0"))) if self.command == "POST" else b""
        status, content_type, body = self.app.handle(
            self.command,
            self.path,
            {key.lower(): value for key, value in self.headers.items()}, body,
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
    Handler.app = Application(
        storage,
        None,
        os.environ["FETCH_ENDPOINT_SECRET"],
        predict_action=run_predict,
    )
    try:
        from . import workbench
        print(f"workbench recovery: {workbench.recover()}")
    except Exception as error:
        print(f"workbench recovery deferred: {str(error)[:300]}")
    if os.environ.get("CN340_LOCAL_WORKBENCH") == "1" and os.environ.get("CN340_AUTO_BACKFILL", "1") != "0":
        # Refresh Yahoo inputs in the background; requests never wait for it.
        from .auto_backfill import start_background
        start_background()
        print("auto backfill started")
    port = int(os.environ.get("PORT", "7860"))
    if not 1 <= port <= 65535:
        raise SystemExit("PORT must be between 1 and 65535")
    # A container must listen on all interfaces; compose publishes it on loopback only.
    server = ThreadingHTTPServer((os.environ.get("CN340_BIND_HOST", "127.0.0.1"), port), Handler)
    print(f"live_fetcher listening on port {port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
