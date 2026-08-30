"""Probe or download iTick K-lines and optionally build processed 30-minute data."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
import urllib.parse
import urllib.request
from urllib.error import HTTPError, URLError
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .data_paths import PROCESSED_ITICK, RAW_ITICK, RAW_ITICK_PROBE


FREE_API_URL = "https://api-free.itick.org/stock/kline"
SYMBOLS = ("ADVANC", "KBANK")
K_TYPES = {"1m": 1, "30m": 4}


def load_token() -> str:
    token = os.environ.get("ITICK_API_TOKEN")
    if token:
        return token
    env_path = Path(".env")
    if env_path.is_file():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("ITICK_API_TOKEN="):
                return line.partition("=")[2].strip().strip('"').strip("'")
    raise RuntimeError("ITICK_API_TOKEN is missing from environment and .env")


def request_url(
    region: str, code: str, k_type: int, end_ms: int, limit: int, base_url: str
) -> str:
    query = urllib.parse.urlencode(
        {"region": region, "code": code, "kType": k_type, "et": end_ms, "limit": limit}
    )
    return f"{base_url.rstrip('/')}?{query}"


def fetch(url: str, token: str, timeout: int) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "token": token},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_with_retry(
    url: str,
    token: str,
    timeout: int,
    *,
    retries: int = 3,
    backoff_seconds: float = 2.0,
) -> bytes:
    """Fetch transient failures only; never retry auth or invalid requests."""
    for attempt in range(retries + 1):
        last_error: Exception | None = None
        try:
            return fetch(url, token, timeout)
        except HTTPError as error:
            if error.code in (401, 403, 400, 404, 422):
                raise
            if error.code != 429 and error.code < 500:
                raise
            retry_after = error.headers.get("Retry-After")
            wait = float(retry_after) if retry_after and retry_after.isdigit() else backoff_seconds * (2**attempt)
            last_error = error
        except (TimeoutError, URLError) as error:
            wait = backoff_seconds * (2**attempt)
            last_error = error
        if attempt == retries:
            assert last_error is not None
            raise last_error
        time.sleep(wait)
    raise AssertionError("unreachable")


def sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def inspect_response(payload: bytes) -> dict:
    parsed = json.loads(payload.decode("utf-8"))
    rows = parsed.get("data") or []
    if not isinstance(rows, list):
        raise ValueError("iTick response field 'data' is not a list")
    timestamps = [row.get("t") for row in rows if row.get("t") is not None]
    required = {"t", "o", "h", "l", "c", "v", "tu"}
    missing_fields = sorted(required - set(rows[0])) if rows else []
    return {
        "response_code": parsed.get("code"),
        "message": parsed.get("msg"),
        "rows": len(rows),
        "missing_required_fields": missing_fields,
        "duplicate_timestamps": len(timestamps) - len(set(timestamps)),
        "first_timestamp_ms": min(timestamps) if timestamps else None,
        "last_timestamp_ms": max(timestamps) if timestamps else None,
        "first_timestamp_utc": (
            datetime.fromtimestamp(min(timestamps) / 1000, UTC).isoformat()
            if timestamps
            else None
        ),
        "last_timestamp_utc": (
            datetime.fromtimestamp(max(timestamps) / 1000, UTC).isoformat()
            if timestamps
            else None
        ),
    }


def write_new(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as output:
        output.write(payload)


def _json_write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_download(
    output_root: Path,
    *,
    region: str = "TH",
    symbols: tuple[str, ...] = SYMBOLS,
    interval: str = "30m",
    lookback_days: int = 500,
    limit: int = 1000,
    delay_seconds: float = 12.0,
    timeout: int = 30,
    retries: int = 3,
    base_url: str | None = None,
    now: datetime | None = None,
    resume_dir: Path | None = None,
) -> tuple[Path, dict]:
    """Download pages backwards, preserving each API response and checkpoint."""
    if interval not in K_TYPES:
        raise ValueError(f"Unsupported interval: {interval}")
    if limit < 1:
        raise ValueError("limit must be positive")
    token = load_token()
    base_url = base_url or os.environ.get("ITICK_API_BASE_URL", FREE_API_URL)
    retrieved_at = now or datetime.now(UTC)
    start_ms = int((retrieved_at - timedelta(days=lookback_days)).timestamp() * 1000)
    run_id = retrieved_at.strftime("%Y%m%dT%H%M%SZ")
    run_dir = resume_dir or output_root / run_id
    run_dir.mkdir(parents=True, exist_ok=resume_dir is not None)
    manifest = {"status": "ok", "source": "itick", "region": region,
                "interval": interval, "lookback_days": lookback_days,
                "retrieved_at": retrieved_at.isoformat(), "request_count": 0,
                "symbols": {}}
    for symbol in symbols:
        symbol_dir = run_dir / symbol
        checkpoint = symbol_dir / "checkpoint.json"
        state = json.loads(checkpoint.read_text(encoding="utf-8")) if checkpoint.exists() else {
            "next_end_ms": int(retrieved_at.timestamp() * 1000), "page": 0, "complete": False
        }
        pages = []
        while not state["complete"] and state["next_end_ms"] > start_ms:
            url = request_url(region, symbol, K_TYPES[interval], state["next_end_ms"], limit, base_url)
            payload = fetch_with_retry(url, token, timeout, retries=retries)
            inspection = inspect_response(payload)
            rows = json.loads(payload.decode("utf-8")).get("data") or []
            page = state["page"] + 1
            raw_path = symbol_dir / f"page_{page:06d}.json"
            write_new(raw_path, payload)
            pages.append({"page": page, "file": raw_path.name, "sha256": sha256(payload),
                          "rows": inspection["rows"], "first_timestamp_ms": inspection["first_timestamp_ms"],
                          "last_timestamp_ms": inspection["last_timestamp_ms"]})
            manifest["request_count"] += 1
            print(f"[{manifest['request_count']}] {symbol} {interval} page={page} rows={inspection['rows']}", flush=True)
            if not rows:
                state["complete"] = True
            else:
                timestamps = [row["t"] for row in rows if row.get("t") is not None]
                if not timestamps or min(timestamps) >= state["next_end_ms"]:
                    raise ValueError("iTick pagination did not move backwards")
                state["next_end_ms"] = min(timestamps) - 1
                state["page"] = page
                state["complete"] = state["next_end_ms"] <= start_ms
            _json_write(checkpoint, state)
            if not state["complete"]:
                time.sleep(delay_seconds)
        manifest["symbols"][symbol] = {"pages": pages, "complete": state["complete"],
                                       "checkpoint": checkpoint.relative_to(run_dir).as_posix()}
    _json_write(run_dir / "manifest.json", manifest)
    return run_dir, manifest


def run_probe(
    output_root: Path,
    *,
    region: str = "TH",
    symbols: tuple[str, ...] = SYMBOLS,
    intervals: tuple[str, ...] = ("1m", "30m"),
    lookbacks_days: tuple[int, ...] = (0, 60, 365, 1095, 1825),
    limit: int = 10,
    delay_seconds: float = 1.0,
    timeout: int = 30,
    base_url: str | None = None,
    now: datetime | None = None,
) -> tuple[Path, dict]:
    token = load_token()
    base_url = base_url or os.environ.get("ITICK_API_BASE_URL", FREE_API_URL)
    retrieved_at = now or datetime.now(UTC)
    run_id = retrieved_at.strftime("%Y%m%dT%H%M%SZ")
    run_dir = output_root / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    manifest = {
        "status": "ok",
        "source": "itick",
        "region": region,
        "retrieved_at": retrieved_at.isoformat(),
        "request_count": 0,
        "probes": [],
    }

    for symbol in symbols:
        for interval in intervals:
            if interval not in K_TYPES:
                raise ValueError(f"Unsupported interval: {interval}")
            for lookback in lookbacks_days:
                anchor = retrieved_at - timedelta(days=lookback)
                end_ms = int(anchor.timestamp() * 1000)
                url = request_url(
                    region, symbol, K_TYPES[interval], end_ms, limit, base_url
                )
                item = {
                    "symbol": symbol,
                    "interval": interval,
                    "lookback_days": lookback,
                    "end_ms": end_ms,
                    "url": url,
                }
                filename = f"{symbol}_{interval}_{lookback}d.json"
                try:
                    payload = fetch(url, token, timeout)
                    write_new(run_dir / filename, payload)
                    item.update(
                        {
                            "status": "ok",
                            "file": filename,
                            "sha256": sha256(payload),
                            "inspection": inspect_response(payload),
                        }
                    )
                except Exception as error:
                    item.update(
                        {"status": "error", "error": f"{type(error).__name__}: {error}"}
                    )
                manifest["probes"].append(item)
                manifest["request_count"] += 1
                print(
                    f"[{manifest['request_count']}] {symbol} {interval} "
                    f"lookback={lookback}d -> {item['status']}",
                    flush=True,
                )
                time.sleep(delay_seconds)

    if not any(item["status"] == "ok" for item in manifest["probes"]):
        manifest["status"] = "failed"
    elif any(item["status"] == "error" for item in manifest["probes"]):
        manifest["status"] = "partial"

    manifest_path = run_dir / "manifest.json"
    write_new(
        manifest_path,
        (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
    )
    return run_dir, manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, default=RAW_ITICK_PROBE)
    parser.add_argument("--download", action="store_true", help="Download full paginated raw data")
    parser.add_argument("--normalize", action="store_true", help="Build one clean master dataset after --download")
    parser.add_argument("--symbols", nargs="+", default=list(SYMBOLS))
    parser.add_argument("--intervals", nargs="+", choices=tuple(K_TYPES), default=list(K_TYPES))
    parser.add_argument(
        "--lookbacks-days",
        nargs="+",
        type=int,
        default=[0, 60, 365, 1095, 1825],
        help="Anchor points in days before now.",
    )
    parser.add_argument("--limit", type=int, help="Rows per request (default: 500 download, 10 probe)")
    parser.add_argument("--delay", type=float, help="Seconds between requests (default: 12 download, 1 probe)")
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--lookback-days-download", type=int, default=500)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--resume-dir", type=Path, help="Reuse an interrupted download directory")
    parser.add_argument("--processed-root", type=Path, default=PROCESSED_ITICK)
    args = parser.parse_args()
    if args.normalize and not args.download:
        parser.error("--normalize requires --download")
    if args.download:
        run_dir, manifest = run_download(
            RAW_ITICK if args.output_root == RAW_ITICK_PROBE else args.output_root,
            symbols=tuple(args.symbols), interval=tuple(args.intervals)[0],
            lookback_days=args.lookback_days_download, limit=args.limit or 500,
            delay_seconds=12.0 if args.delay is None else args.delay, timeout=args.timeout, retries=args.retries,
            base_url=os.environ.get("ITICK_API_BASE_URL", FREE_API_URL),
            resume_dir=args.resume_dir,
        )
        if args.normalize:
            from .normalize_itick_30m import normalize_run

            processed_dir, processed_report = normalize_run(run_dir, args.processed_root)
            manifest["processed_output"] = str(processed_dir)
            manifest["processed_status"] = processed_report["status"]
    else:
        run_dir, manifest = run_probe(
            args.output_root, symbols=tuple(args.symbols), intervals=tuple(args.intervals),
            lookbacks_days=tuple(args.lookbacks_days), limit=args.limit or 10,
            delay_seconds=1.0 if args.delay is None else args.delay, timeout=args.timeout,
            base_url=os.environ.get("ITICK_API_BASE_URL", FREE_API_URL),
        )
    print(run_dir)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
