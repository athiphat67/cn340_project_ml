"""Validate native per-symbol MT5 M1 exports and write a no-prediction Run A ledger."""

from __future__ import annotations

import csv
from datetime import date, datetime, time, timedelta
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any
from zoneinfo import ZoneInfo

from ..prediction.prediction_adapter import release_for


SYMBOLS = ("ADVANC", "KBANK", "BBL", "KTB", "SCB", "TRUE", "TTB")
OUTPUT_SYMBOLS = ("ADVANC", "KBANK")
THAI = ZoneInfo("Asia/Bangkok")
TASKS = ("task1", "task2", "task3")
TIMINGS = ("intraday", "next_day")
_FILE_RE = re.compile(r"^(ADVANC|KBANK|BBL|KTB|SCB|TRUE|TTB)_M1_.+\.csv$", re.IGNORECASE)
_CUTOFF = {
    ("task1", "intraday"): time(15, 45),
    ("task1", "next_day"): time(15, 45),
    ("task2", "intraday"): time(15, 50),
    ("task2", "next_day"): time(16, 0),
    ("task3", "intraday"): time(15, 59),
    ("task3", "next_day"): time(15, 59),
}
_MODEL_PATHS = {
    ("task1", "intraday"): ("src/live_fetcher/model_bundles/task1/coursework-v1/task1_bundle.joblib",),
    ("task1", "next_day"): ("src/task1/preopen_v2/bundle",),
    ("task2", "intraday"): (),
    ("task2", "next_day"): ("src/live_fetcher/model_bundles/task2/next_session/{symbol}_logreg_all_history.joblib",),
    ("task3", "intraday"): ("src/task3/deployment/v5_same_day_model.json",),
    ("task3", "next_day"): ("src/task3/deployment/v53_next_day_baseline.json",),
}
_MODEL_NAMES = {
    "task1": "Even/Odd classifier",
    "task2": "Up/Not Up classifier",
    "task3": "raw-close regression / B0 baseline",
}


class ReplayInputError(ValueError):
    """An MT5 replay file cannot be interpreted without guessing."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _artifact_hash(paths: tuple[str, ...], root: Path, symbol: str) -> str | None:
    digest = hashlib.sha256()
    found = False
    for template in paths:
        path = root / template.format(symbol=symbol)
        files = sorted(p for p in path.rglob("*") if p.is_file()) if path.is_dir() else [path]
        for file in files:
            if not file.is_file():
                continue
            found = True
            digest.update(str(file.relative_to(root)).encode())
            digest.update(bytes.fromhex(_sha256(file)))
    return digest.hexdigest() if found else None


def _filename_symbol(path: Path) -> str:
    match = _FILE_RE.fullmatch(path.name)
    if not match:
        raise ReplayInputError(f"filename must start with SYMBOL_M1_: {path.name}")
    return match.group(1).upper()


def _header(value: str) -> str:
    return value.strip().lstrip("<").rstrip(">").strip().lower()


def _positive_number(value: Any, name: str, row_no: int, *, allow_zero: bool = False) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ReplayInputError(f"row {row_no}: invalid {name}") from error
    if not math.isfinite(number) or number < 0 or (number == 0 and not allow_zero):
        raise ReplayInputError(f"row {row_no}: invalid {name}")
    return number


def _session(start: datetime, end: datetime) -> str:
    if time(10) <= start.time() and end.time() <= time(12, 30):
        return "morning"
    if time(14, 30) <= start.time() and end.time() <= time(16, 30):
        return "afternoon"
    if start.time() < time(10):
        return "preopen"
    if time(12, 30) < start.time() < time(14, 30):
        return "intermission"
    return "outside_session"


def _read_file(path: Path, symbol: str, trading_date: date, source_timezone: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    try:
        zone = ZoneInfo(source_timezone)
    except Exception as error:
        raise ReplayInputError(f"unknown source timezone: {source_timezone}") from error

    rows: list[dict[str, Any]] = []
    seen: set[datetime] = set()
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="\t")
        if not reader.fieldnames:
            raise ReplayInputError(f"{path.name}: missing header")
        headers = {_header(name): name for name in reader.fieldnames}
        required = {"date", "time", "open", "high", "low", "close", "tickvol", "vol", "spread"}
        if missing := required - headers.keys():
            raise ReplayInputError(f"{path.name}: missing columns {', '.join(sorted(missing))}")
        for row_no, source_row in enumerate(reader, start=2):
            try:
                stamp = datetime.strptime(
                    f"{source_row[headers['date']].strip()} {source_row[headers['time']].strip()}",
                    "%Y.%m.%d %H:%M:%S",
                ).replace(tzinfo=zone)
            except (ValueError, AttributeError) as error:
                raise ReplayInputError(f"{path.name} row {row_no}: expected MT5 YYYY.MM.DD and HH:MM:SS") from error
            if stamp.date() != trading_date:
                raise ReplayInputError(f"{path.name} row {row_no}: date differs from requested trading date")
            if stamp.second or stamp.microsecond:
                raise ReplayInputError(f"{path.name} row {row_no}: M1 timestamp is not minute-aligned")
            if stamp in seen:
                raise ReplayInputError(f"{path.name} row {row_no}: duplicate M1 timestamp")
            seen.add(stamp)
            value = {name: _positive_number(source_row[headers[name]], name, row_no, allow_zero=name in {"vol", "tickvol", "spread"})
                     for name in ("open", "high", "low", "close", "vol", "tickvol", "spread")}
            if value["high"] < max(value["open"], value["close"], value["low"]):
                raise ReplayInputError(f"{path.name} row {row_no}: high violates OHLC invariant")
            if value["low"] > min(value["open"], value["close"], value["high"]):
                raise ReplayInputError(f"{path.name} row {row_no}: low violates OHLC invariant")
            end = stamp + timedelta(minutes=1)
            session = _session(stamp, end)
            rows.append({
                "symbol": symbol,
                "provider": "mt5",
                "source_type": "manual_replay",
                "is_live": False,
                "timestamp": stamp.isoformat(),
                "bar_end": end.isoformat(),
                "timezone": source_timezone,
                "timezone_embedded_in_source": False,
                "timestamp_role": "open",
                "timeframe": "1m", "interval": "1m",
                "trade_date": trading_date.isoformat(),
                "open": value["open"], "high": value["high"], "low": value["low"], "close": value["close"],
                "volume": value["vol"], "volume_type": "MT5_VOL_unverified_against_SET",
                "tick_volume": value["tickvol"], "spread": value["spread"],
                "session": session, "is_set_trading_window": session in {"morning", "afternoon"},
                "is_complete": True,
                "source_file": path.name,
            })
    if not rows:
        raise ReplayInputError(f"{path.name}: file has no bars")
    rows.sort(key=lambda row: row["timestamp"])
    return rows, {"file": path.name, "sha256": _sha256(path), "rows": len(rows),
                  "first_bar_start": rows[0]["timestamp"], "last_bar_end": rows[-1]["bar_end"]}


def _missing_minutes(rows: list[dict[str, Any]]) -> list[str]:
    observed = {datetime.fromisoformat(row["timestamp"]) for row in rows}
    if not observed:
        return []
    last = max(observed)
    missing: list[str] = []
    for first, final in ((time(10), time(12, 29)), (time(14, 30), time(16, 29))):
        current = datetime.combine(last.date(), first, tzinfo=THAI)
        end = datetime.combine(last.date(), final, tzinfo=THAI)
        while current <= min(end, last):
            if current not in observed:
                missing.append(current.isoformat())
            current += timedelta(minutes=1)
    return missing


def _largest_internal_gap(rows: list[dict[str, Any]]) -> int:
    worst = 0
    for session, first, last in (("morning", time(10, 1), time(12, 30)),
                                 ("afternoon", time(14, 31), time(15, 59))):
        ends = sorted(datetime.fromisoformat(row["bar_end"]) for row in rows if row["session"] == session)
        low = first.hour * 60 + first.minute
        high = last.hour * 60 + last.minute
        minutes = [end.hour * 60 + end.minute for end in ends]
        edges = [low - 1, *minutes, high + 1]
        if len(edges) > 1:
            worst = max(worst, max(right - left - 1 for left, right in zip(edges, edges[1:])))
    return worst


def _aggregate_m30(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    by_start = {datetime.fromisoformat(row["timestamp"]): row for row in rows}
    bars: list[dict[str, Any]] = []
    partial = 0
    trade_date = datetime.fromisoformat(rows[0]["timestamp"]).date()
    for segment, first, stop in (("morning", time(10), time(12, 30)),
                                 ("afternoon", time(14, 30), time(16, 30))):
        current = datetime.combine(trade_date, first, tzinfo=THAI)
        while current < datetime.combine(trade_date, stop, tzinfo=THAI):
            expected = [current + timedelta(minutes=i) for i in range(30)]
            present = [by_start[stamp] for stamp in expected if stamp in by_start]
            if present and len(present) != 30:
                partial += 1
            if len(present) == 30:
                bars.append({
                    "symbol": present[0]["symbol"], "timeframe": "30m", "timestamp": current.isoformat(),
                    "bar_end": (current + timedelta(minutes=30)).isoformat(),
                    "open": present[0]["open"], "high": max(row["high"] for row in present),
                    "low": min(row["low"] for row in present), "close": present[-1]["close"],
                    "volume": sum(row["volume"] for row in present),
                    "tick_volume": sum(row["tick_volume"] for row in present),
                    "spread": max(row["spread"] for row in present), "session": segment,
                })
            current += timedelta(minutes=30)
    return bars, {"complete_bars": len(bars), "partial_buckets": partial,
                  "latest_complete_bar_end": bars[-1]["bar_end"] if bars else None,
                  "aggregation": "OHLC first/max/min/last; MT5 VOL and TICKVOL summed separately; not official SET volume"}


def load_mt5_directory(directory: str | Path, trading_date: date, *, source_timezone: str = "Asia/Bangkok") -> dict[str, Any]:
    folder = Path(directory)
    if not folder.is_dir():
        raise ReplayInputError(f"input directory does not exist: {folder}")
    files = sorted(folder.glob("*.csv"))
    grouped: dict[str, list[Path]] = {symbol: [] for symbol in SYMBOLS}
    rejected: list[dict[str, str]] = []
    for path in files:
        try:
            grouped[_filename_symbol(path)].append(path)
        except ReplayInputError as error:
            rejected.append({"file": path.name, "reason": str(error)})

    bars_by_symbol: dict[str, list[dict[str, Any]]] = {}
    file_reports: list[dict[str, Any]] = []
    symbol_errors: dict[str, str] = {}
    duplicate_counts: dict[str, int] = {}
    for symbol, symbol_files in grouped.items():
        combined: dict[datetime, dict[str, Any]] = {}
        duplicate_count = 0
        try:
            if not symbol_files:
                raise ReplayInputError("missing source file")
            for path in symbol_files:
                rows, file_report = _read_file(path, symbol, trading_date, source_timezone)
                file_reports.append(file_report)
                for row in rows:
                    stamp = datetime.fromisoformat(row["timestamp"])
                    if stamp in combined:
                        existing = combined[stamp]
                        fields = ("open", "high", "low", "close", "volume", "tick_volume", "spread")
                        if any(existing[field] != row[field] for field in fields):
                            raise ReplayInputError(f"conflicting incremental rows at {stamp.isoformat()}")
                        duplicate_count += 1
                        continue
                    combined[stamp] = row
            bars_by_symbol[symbol] = sorted(combined.values(), key=lambda row: row["timestamp"])
            duplicate_counts[symbol] = duplicate_count
        except ReplayInputError as error:
            symbol_errors[symbol] = str(error)

    quality: dict[str, Any] = {}
    aggregated: dict[str, list[dict[str, Any]]] = {}
    max_end: dict[str, str | None] = {}
    for symbol in SYMBOLS:
        rows = bars_by_symbol.get(symbol, [])
        gaps = _missing_minutes(rows)
        session_rows = [row for row in rows if row["is_set_trading_window"]]
        latest_session_end = max((datetime.fromisoformat(row["bar_end"]) for row in session_rows), default=None)
        staleness = ((datetime.combine(trading_date, time(15, 59), tzinfo=THAI) - latest_session_end).total_seconds() / 60
                     if latest_session_end else None)
        largest_gap = _largest_internal_gap(session_rows)
        m30, m30_report = _aggregate_m30(rows) if rows else ([], {"complete_bars": 0, "partial_buckets": 0, "latest_complete_bar_end": None})
        aggregated[symbol] = m30
        max_end[symbol] = rows[-1]["bar_end"] if rows else None
        quality[symbol] = {
            "rows": len(rows), "first_bar_start": rows[0]["timestamp"] if rows else None,
            "data_max_timestamp": max_end[symbol], "timestamp_role": "open",
            "source_timezone": source_timezone, "timezone_embedded_in_source": False,
            "timezone_status": "assumed_from_declared_MT5_export_timezone",
            "duplicate_rows_identical_across_files_removed": duplicate_counts.get(symbol, 0),
            "missing_m1_minutes_observed_grid_only_count": len(gaps),
            "missing_m1_minutes_examples": gaps[:20],
            "continuous_session_bar_count": len(session_rows),
            "last_session_bar_end": latest_session_end.isoformat() if latest_session_end else None,
            "staleness_at_task3_cutoff_minutes": staleness,
            "largest_internal_gap_minutes_at_task3_cutoff": largest_gap,
            "task3_point_in_time_quality": {
                "min_30_bars": len(session_rows) >= 30,
                "max_origin_staleness_15m": staleness is not None and staleness <= 15,
                "max_internal_gap_30m": largest_gap <= 30,
                "first_bar_within_30m": bool(session_rows) and
                    (datetime.fromisoformat(session_rows[0]["bar_end"]).hour * 60 + datetime.fromisoformat(session_rows[0]["bar_end"]).minute) - (10 * 60 + 1) <= 30,
            },
            "outside_continuous_session_rows": sum(row["session"] in {"preopen", "intermission", "outside_session"} for row in rows),
            "ohlc_volume_spread_validated": bool(rows) and symbol not in symbol_errors,
            "m30": m30_report,
            "error": symbol_errors.get(symbol),
        }
    return {"files": file_reports, "rejected_files": rejected, "symbol_errors": symbol_errors,
            "bars_by_symbol": bars_by_symbol, "m30_by_symbol": aggregated,
            "quality_by_symbol": quality, "max_end_by_symbol": max_end}


def build_run_a_records(
    root: str | Path,
    trading_date: date,
    report: dict[str, Any],
    *,
    generated_at: datetime | None = None,
) -> list[dict[str, Any]]:
    repo = Path(root).resolve()
    generated = (generated_at or datetime.now(THAI)).astimezone(THAI)
    file_hashes = {item["file"]: item["sha256"] for item in report["files"]}
    records: list[dict[str, Any]] = []
    for task in TASKS:
        for symbol in OUTPUT_SYMBOLS:
            for timing in TIMINGS:
                release = release_for(task, timing)
                required_symbols = SYMBOLS if task == "task1" else OUTPUT_SYMBOLS if task == "task2" else (symbol,)
                ends = [report["max_end_by_symbol"].get(required) for required in required_symbols]
                data_max = min(ends) if ends and all(ends) else None
                cutoff = datetime.combine(trading_date, _CUTOFF[(task, timing)], tzinfo=THAI)
                path_templates = _MODEL_PATHS[(task, timing)]
                artifact_symbol = symbol if task == "task2" else "ADVANC"
                artifact_hash = _artifact_hash(path_templates, repo, artifact_symbol)
                source_files = {
                    name: digest for name, digest in file_hashes.items()
                    if any(name.upper().startswith(required + "_M1_") for required in required_symbols)
                }
                input_hash = hashlib.sha256(json.dumps(source_files, sort_keys=True).encode()).hexdigest() if source_files else None
                if not release.available:
                    status, reason = "BLOCKED", "model_release_unavailable_or_development_only"
                elif data_max is None:
                    status, reason = "BLOCKED", "required_input_missing_or_invalid"
                elif datetime.fromisoformat(data_max) < cutoff:
                    status, reason = "PENDING_CUTOFF", "data_max_timestamp_before_required_cutoff"
                elif task == "task1":
                    status, reason = "BLOCKED", "missing_official_close_and_prior_feature_history"
                elif task == "task2":
                    status, reason = "BLOCKED", "task2_bundle_feature_schema_release_interval_mismatch_and_official_history_missing"
                elif task == "task3" and timing == "intraday":
                    status, reason = "BLOCKED", "missing_20_prior_official_closes_or_feature_snapshot"
                else:
                    anchor = report["max_end_by_symbol"].get(symbol)
                    if anchor != cutoff.isoformat():
                        status, reason = "BLOCKED", "complete_1559_bar_required_for_B0"
                    else:
                        status, reason = "BLOCKED", "run_a_never_issues_predictions"
                quality_flags = []
                for required in required_symbols:
                    quality = report["quality_by_symbol"][required]
                    if quality["missing_m1_minutes_observed_grid_only_count"]:
                        quality_flags.append(f"{required}:missing_m1_minutes={quality['missing_m1_minutes_observed_grid_only_count']}")
                    if quality["timezone_embedded_in_source"] is False:
                        quality_flags.append(f"{required}:timezone_not_embedded")
                    if quality["error"]:
                        quality_flags.append(f"{required}:input_error")
                dependencies = {
                    ("task1", "intraday"): ["250-session Task 1 feature history and official closes not present locally"],
                    ("task1", "next_day"): ["preopen-v2 release is DEVELOPMENT_ONLY"],
                    ("task2", "intraday"): ["production-refit same-day artifact is unavailable"],
                    ("task2", "next_day"): ["official-close history missing", "handoff feature builder absent", "bundle features conflict with declared 30m input interval"],
                    ("task3", "intraday"): ["20 prior official closes missing locally"],
                    ("task3", "next_day"): ["complete M1 candle ending 15:59 is not present yet"],
                }[(task, timing)]
                records.append({
                    "trading_date": trading_date.isoformat(), "task": task, "symbol": symbol, "timing": timing,
                    "prediction": None, "status": status, "model_name": _MODEL_NAMES[task],
                    "model_version": release.model_version, "model_release": release.release_ref,
                    "required_cutoff": cutoff.isoformat(), "data_max_timestamp": data_max,
                    "cutoff_already_passed_at_generation": generated >= cutoff,
                    "data_max_timestamp_role": "bar_end", "prediction_generated_at": generated.isoformat(),
                    "execution_mode": "replay", "input_source": "mt5_manual",
                    "input_provider": "mt5", "source_type": "manual_replay",
                    "input_file_hash": input_hash, "input_file_hashes": source_files,
                    "model_artifact_hash": artifact_hash, "feature_snapshot_hash": None,
                    "required_input_symbols": list(required_symbols),
                    "quality_flags": quality_flags, "reason": reason,
                    "unresolved_dependencies": dependencies,
                })
    if len(records) != 12:
        raise AssertionError(f"Run A ledger must contain 12 slots, got {len(records)}")
    return records


def run_a_manifest(trading_date: date, generated_at: datetime, report: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any]:
    repo = Path.cwd()
    counts: dict[str, int] = {}
    for record in records:
        counts[record["status"]] = counts.get(record["status"], 0) + 1
    contracts = {
        "task1_intraday": {
            "artifact_present": (repo / "src/live_fetcher/model_bundles/task1/coursework-v1/task1_bundle.joblib").is_file(),
            "feature_schema_present": (repo / "src/live_fetcher/model_bundles/task1/coursework-v1/feature_schema.json").is_file(),
            "history_source_present": (repo / "data/processed/task1-pooled-flip-v3/features.parquet").is_file(),
            "feature_builder": "src/task1/submission/snapshot.py:build_snapshot",
            "status": "waiting_for_250_session_feature_and_official_close_history",
        },
        "task1_next_day": {"status": "BLOCKED_DEVELOPMENT_ONLY"},
        "task2_intraday": {"status": "BLOCKED_PRODUCTION_REFIT_REQUIRED"},
        "task2_next_day": {
            "artifact_present": all((repo / f"src/live_fetcher/model_bundles/task2/next_session/{symbol}_logreg_all_history.joblib").is_file()
                                     for symbol in OUTPUT_SYMBOLS),
            "feature_builder": "not_found_for_handoff_features",
            "feature_schema_by_symbol": {},
            "status": "BLOCKED_CONTRACT_MISMATCH_AND_OFFICIAL_HISTORY_MISSING",
        },
        "task3_intraday": {
            "artifact_present": (repo / "src/task3/deployment/v5_same_day_model.json").is_file(),
            "feature_builder": "src/live_fetcher/prediction/live_features.py:build_task3_features",
            "official_close_history_present": False,
            "status": "waiting_for_20_prior_official_closes_and_cutoff_data",
        },
        "task3_next_day": {
            "artifact_present": (repo / "src/task3/deployment/v53_next_day_baseline.json").is_file(),
            "calendar_present": (repo / "configs/set_trading_calendar.json").is_file(),
            "status": "waiting_for_complete_1559_bar",
        },
    }
    try:
        import joblib
        for symbol in OUTPUT_SYMBOLS:
            path = repo / f"src/live_fetcher/model_bundles/task2/next_session/{symbol}_logreg_all_history.joblib"
            metadata = joblib.load(path)["metadata"]
            contracts["task2_next_day"]["feature_schema_by_symbol"][symbol] = {
                "target": metadata.get("target"), "features": metadata.get("features"),
            }
    except Exception as error:
        contracts["task2_next_day"]["metadata_read_error"] = type(error).__name__
    return {
        "run_id": "run_a", "trading_date": trading_date.isoformat(),
        "prediction_generated_at": generated_at.astimezone(THAI).isoformat(),
        "execution_mode": "replay", "input_source": "mt5_manual", "source_timezone": "Asia/Bangkok",
        "timezone_evidence": "MT5 source files omit timezone; interpreted using declared Asia/Bangkok setting; not independently verified",
        "timestamp_role": "open", "input_files": report["files"],
        "rejected_files": report["rejected_files"], "symbol_errors": report["symbol_errors"],
        "quality_by_symbol": report["quality_by_symbol"],
        "model_contract_audit": contracts,
        "official_close_history_available": (Path("data/reference/official_close/official_close_7symbols.csv").is_file()),
        "expected_slots": 12, "status_counts": counts,
        "m30_aggregation": {symbol: report["quality_by_symbol"][symbol]["m30"] for symbol in SYMBOLS},
        "predictions_written_to_supabase": False,
    }
