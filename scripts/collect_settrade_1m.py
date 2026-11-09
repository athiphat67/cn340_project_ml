"""Collect Settrade Open API one-minute candles as a local trial."""

from __future__ import annotations

import argparse
from datetime import date, datetime, time, timedelta
import csv
import json
import os
from pathlib import Path
import re
import sys
import time as time_module
from typing import Any
from zoneinfo import ZoneInfo

THAI = ZoneInfo("Asia/Bangkok")
FIELDS = ("timestamp", "open", "high", "low", "close", "volume")
TIME_KEYS = ("timestamp", "datetime", "dateTime", "time", "date", "timestampMillis")


def _json_default(value: Any) -> str:
    return str(value)


def _extract_candles(payload: Any) -> list[Any]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("candlesticks", "candlestick", "candles", "data", "result", "items", "records"):
            value = payload.get(key)
            if isinstance(value, (list, dict)):
                found = _extract_candles(value)
                if found:
                    return found
        time_key = next((key for key in TIME_KEYS if isinstance(payload.get(key), list)), None)
        if time_key and all(isinstance(payload.get(key), list) for key in ("open", "high", "low", "close", "volume")):
            columns = {"timestamp": payload[time_key], **{key: payload[key] for key in FIELDS[1:]}}
            length = min(map(len, columns.values()))
            return [{key: values[index] for key, values in columns.items()} for index in range(length)]
    return []


def _normalize_candle(item: Any) -> dict[str, Any] | None:
    if isinstance(item, dict):
        lowered = {str(key).lower(): value for key, value in item.items()}
        timestamp = next((lowered[key.lower()] for key in TIME_KEYS if key.lower() in lowered), None)
        aliases = {
            "open": ("open", "o"), "high": ("high", "h"), "low": ("low", "l"),
            "close": ("close", "c"), "volume": ("volume", "vol", "v"),
        }
        values = {field: next((lowered[key] for key in names if key in lowered), None)
                  for field, names in aliases.items()}
        if timestamp is None or any(value is None for value in values.values()):
            return None
        return {"timestamp": str(timestamp), **values}
    if isinstance(item, (list, tuple)) and len(item) >= 6:
        return dict(zip(FIELDS, item[:6]))
    return None


def _read_sdk_config() -> dict[str, str]:
    path = Path.home() / "settradesdkv2_config.txt"
    if not path.is_file():
        raise RuntimeError(
            f"Settrade SDK config is missing: {path}. Create it with environment=prod and clear_log=30."
        )
    config = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            config[key.strip()] = value.strip()
    return config


def _credentials() -> dict[str, str]:
    names = ("SETTRADE_APP_ID", "SETTRADE_APP_SECRET", "SETTRADE_BROKER_ID", "SETTRADE_APP_CODE")
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        raise RuntimeError("Missing environment variables: " + ", ".join(missing))
    return {
        "app_id": os.environ["SETTRADE_APP_ID"],
        "app_secret": os.environ["SETTRADE_APP_SECRET"],
        "broker_id": os.environ["SETTRADE_BROKER_ID"],
        "app_code": os.environ["SETTRADE_APP_CODE"],
    }


def _to_candle_rows(payload: Any) -> list[dict[str, Any]]:
    rows = [_normalize_candle(item) for item in _extract_candles(payload)]
    return [row for row in rows if row is not None]


def collect_symbol(
    market_data: Any,
    symbol: str,
    *,
    start_date: date,
    chunk_days: int,
    empty_chunks: int,
    raw_root: Path,
    output_dir: Path,
    retrieved_at: str,
) -> dict[str, Any]:
    symbol_raw = raw_root / symbol
    symbol_raw.mkdir(parents=True, exist_ok=False)
    end = datetime.now(THAI).replace(second=0, microsecond=0)
    all_rows: dict[str, dict[str, Any]] = {}
    chunk_log = []
    empty_streak = 0
    stop_reason = "start_date_reached"
    chunk_index = 0

    while end.date() >= start_date:
        start = max(end - timedelta(days=chunk_days), datetime.combine(start_date, time.min, THAI))
        request_start = start.isoformat(timespec="seconds")
        request_end = end.isoformat(timespec="seconds")
        raw_path = symbol_raw / f"chunk-{chunk_index:05d}_{start:%Y%m%dT%H%M}_{end:%Y%m%dT%H%M}.json"
        entry: dict[str, Any] = {"start": request_start, "end": request_end, "raw_file": str(raw_path)}
        try:
            payload = market_data.get_candlestick(
                symbol=symbol, interval="1m", start=request_start, end=request_end
            )
            raw_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default) + "\n", encoding="utf-8")
            rows = _to_candle_rows(payload)
            for row in rows:
                all_rows[str(row["timestamp"])] = row
            entry.update({"status": "ok", "provider_rows": len(_extract_candles(payload)), "normalized_rows": len(rows)})
            empty_streak = empty_streak + 1 if not rows else 0
        except Exception as exc:
            entry.update({"status": "error", "error_type": type(exc).__name__, "error": str(exc)[:500]})
            chunk_log.append(entry)
            stop_reason = "request_error"
            break

        chunk_log.append(entry)
        chunk_index += 1
        if empty_streak >= empty_chunks:
            stop_reason = "consecutive_empty_ranges"
            break
        if start.date() == start_date and start.time() == time.min:
            stop_reason = "start_date_reached"
            break
        end = start
        time_module.sleep(0.15)

    rows = sorted(all_rows.values(), key=lambda row: str(row["timestamp"]))
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / f"{symbol}_1m.csv"
    with csv_path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=("symbol", *FIELDS))
        writer.writeheader()
        for row in rows:
            writer.writerow({"symbol": symbol, **row})

    manifest = {
        "source": "settrade_open_api",
        "symbol": symbol,
        "interval": "1m",
        "retrieved_at": retrieved_at,
        "requested_start_date": start_date.isoformat(),
        "requested_end": datetime.now(THAI).isoformat(timespec="seconds"),
        "oldest_timestamp_returned": rows[0]["timestamp"] if rows else None,
        "newest_timestamp_returned": rows[-1]["timestamp"] if rows else None,
        "unique_candles": len(rows),
        "duplicate_timestamps_collapsed": sum(item.get("normalized_rows", 0) for item in chunk_log) - len(rows),
        "stop_reason": stop_reason,
        "empty_chunks_to_stop": empty_chunks,
        "chunk_days": chunk_days,
        "csv_file": str(csv_path),
        "raw_response_directory": str(symbol_raw),
        "timestamp_note": "Timestamp values are retained as returned by the SDK; timezone semantics are not inferred.",
        "limitations": [
            "The provider's maximum historical retention was not discoverable from SDK method signature; oldest returned timestamp is empirical.",
            "The SDK exposes decoded JSON, so saved chunk files preserve the SDK return value rather than original HTTP response bytes.",
            "Normalization only includes rows with timestamp, OHLC, and volume fields; all decoded payloads remain in raw chunk files.",
        ],
        "chunks": chunk_log,
    }
    (symbol_raw / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", action="append", required=True, help="Settrade symbol; repeat to fetch more than one")
    parser.add_argument("--start-date", type=date.fromisoformat, default=date(1970, 1, 1))
    parser.add_argument("--chunk-days", type=int, default=7)
    parser.add_argument("--empty-chunks", type=int, default=8, help="Stop after this many consecutive empty ranges")
    parser.add_argument("--raw-root", type=Path, default=Path("data/raw/settrade_openapi_1m"))
    parser.add_argument("--output-dir", type=Path, default=Path("outputs/settrade_openapi_1m"))
    args = parser.parse_args()
    if args.chunk_days < 1 or args.empty_chunks < 1:
        parser.error("--chunk-days and --empty-chunks must be positive")
    symbols = list(dict.fromkeys(symbol.strip().upper() for symbol in args.symbol if symbol.strip()))
    if not symbols or any(not re.fullmatch(r"[A-Z0-9._-]+", symbol) for symbol in symbols):
        parser.error("symbols must contain only letters, digits, dot, underscore, or hyphen")

    try:
        config = _read_sdk_config()
        credentials = _credentials()
        from settrade_v2 import Investor

        investor = Investor(**credentials, is_auto_queue=False)
        market_data = investor.MarketData()
    except Exception as exc:
        print(f"Settrade setup failed ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 2

    run_id = datetime.now(THAI).strftime("%Y%m%dT%H%M%S%z")
    raw_root = args.raw_root / run_id
    raw_root.mkdir(parents=True, exist_ok=False)
    output_dir = args.output_dir / run_id
    retrieved_at = datetime.now(THAI).isoformat(timespec="seconds")
    manifests = []
    for symbol in symbols:
        try:
            manifests.append(collect_symbol(
                market_data, symbol, start_date=args.start_date, chunk_days=args.chunk_days,
                empty_chunks=args.empty_chunks, raw_root=raw_root, output_dir=output_dir,
                retrieved_at=retrieved_at,
            ))
        except Exception as exc:
            manifests.append({"symbol": symbol, "status": "error", "error_type": type(exc).__name__, "error": str(exc)[:500]})

    summary = {
        "source": "settrade_open_api", "interval": "1m", "retrieved_at": retrieved_at,
        "sdk_environment": config.get("environment", "unknown"), "symbols": manifests,
        "raw_run_directory": str(raw_root), "output_directory": str(output_dir),
    }
    raw_root.mkdir(parents=True, exist_ok=True)
    (raw_root / "manifest.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "retrieved_at": retrieved_at,
        "symbols": {item.get("symbol", "?"): {
            "unique_candles": item.get("unique_candles", 0),
            "oldest_timestamp_returned": item.get("oldest_timestamp_returned"),
            "newest_timestamp_returned": item.get("newest_timestamp_returned"),
            "stop_reason": item.get("stop_reason", item.get("status")),
        } for item in manifests},
        "raw_run_directory": str(raw_root), "output_directory": str(output_dir),
    }, ensure_ascii=False, indent=2))
    return 0 if all(item.get("unique_candles", 0) > 0 for item in manifests) else 1


if __name__ == "__main__":
    raise SystemExit(main())
