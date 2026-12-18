"""Fetch external Yahoo daily bars or validate and append a recorded run."""
import argparse
import csv
from datetime import date, datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.live_fetcher.market_data.supabase_storage import SupabaseStorage

SYMBOLS = ('^GSPC', '^IXIC', '^VIX', 'THD', 'THB=X', '^N225', '^HSI')
MAX_ATTEMPTS = 3
BACKOFF_BASE_SECONDS = 0.5
BACKOFF_MAX_SECONDS = 2.0


def download_symbol(yf, symbol, start, end, *, sleeper=time.sleep, max_attempts=MAX_ATTEMPTS):
    """Fetch one unadjusted Yahoo daily series with bounded retry and backoff."""
    if type(max_attempts) is not int or not 1 <= max_attempts <= 3:
        raise ValueError('max_attempts must be between 1 and 3')
    last_error = 'empty_response'
    for attempt in range(max_attempts):
        try:
            frame = yf.download(symbol, start=start, end=end, interval='1d', auto_adjust=False,
                                actions=False, progress=False, threads=False, multi_level_index=False, timeout=20)
            if frame is not None and not frame.empty:
                return frame
            last_error = 'empty_response'
        except Exception as error:
            name = type(error).__name__.lower().replace('_', '')
            response = getattr(error, 'response', None) or getattr(error, 'resp', None)
            if 'ratelimit' in name or getattr(response, 'status_code', None) == 429 or getattr(response, 'status', None) == 429:
                last_error = 'rate_limit'
                break
            last_error = type(error).__name__
        if attempt + 1 < max_attempts:
            sleeper(min(BACKOFF_BASE_SECONDS * (2 ** attempt), BACKOFF_MAX_SECONDS))
    raise RuntimeError(f'Yahoo daily fetch failed for {symbol} after {attempt + 1} attempts ({last_error})')


def fetch_run(root, start, end):
    import yfinance as yf
    run = root / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    run.mkdir(parents=True, exist_ok=False)
    items, failures = [], []
    for i, symbol in enumerate(SYMBOLS):
        try:
            frame = download_symbol(yf, symbol, start, end)
        except RuntimeError as error:
            failures.append({'symbol': symbol, 'error': str(error).rsplit('(', 1)[-1].rstrip(')')})
            continue
        received = datetime.now(timezone.utc).isoformat()
        path = run / f'{i}.csv'
        frame.to_csv(path, index_label='Date')
        items.append({'symbol': symbol, 'file': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                      'retrieved_at': received, 'rows': len(frame)})
    manifest = run / 'manifest.json'
    manifest.write_text(json.dumps({'source': 'yahoo_finance', 'interval': '1d', 'start': start,
                                    'end_exclusive': end, 'files': items, 'failures': failures}, indent=2) + '\n')
    return manifest


def prepare(manifest):
    payload = json.loads(manifest.read_text())
    if payload['source'] != 'yahoo_finance' or payload['interval'] != '1d':
        raise ValueError('unexpected source')
    symbols = [item.get('symbol') for item in payload['files']]
    if (not symbols or len(symbols) != len(set(symbols))
            or any(symbol not in SYMBOLS for symbol in symbols)):
        raise ValueError('unexpected symbol set')
    rows, seen, rejected = [], set(), []
    for item in payload['files']:
        path = manifest.parent / item['file']
        if path.parent != manifest.parent or hashlib.sha256(path.read_bytes()).hexdigest() != item['sha256']:
            raise ValueError('file hash mismatch')
        stamp = datetime.fromisoformat(item['retrieved_at'])
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError('receipt time missing timezone')
        with path.open(newline='') as f:
            data = list(csv.DictReader(f))
        if len(data) != item['rows'] or not data:
            raise ValueError('file count mismatch')
        for raw in data:
            try:
                day = date.fromisoformat(raw['Date']).isoformat()
            except (TypeError, ValueError):
                rejected.append({'symbol': item['symbol'], 'trade_date': raw.get('Date', ''),
                                 'reason': 'invalid_date'})
                continue
            if not payload['start'] <= day < payload['end_exclusive'] or (item['symbol'], day) in seen:
                raise ValueError('duplicate or out-of-range date')
            seen.add((item['symbol'], day))
            try:
                values = {key: float(raw[key.title()]) for key in ('open','high','low','close')}
            except (KeyError, TypeError, ValueError, OverflowError):
                rejected.append({'symbol': item['symbol'], 'trade_date': day, 'reason': 'missing_ohlc'})
                continue
            try:
                vol = float(raw['Volume']) if raw.get('Volume') else None
            except (TypeError, ValueError, OverflowError):
                rejected.append({'symbol': item['symbol'], 'trade_date': day, 'reason': 'invalid_volume'})
                continue
            if (not all(math.isfinite(x) and x > 0 for x in values.values())
                    or values['high'] < max(values.values()) or values['low'] > min(values.values())
                    or (vol is not None and (not math.isfinite(vol) or vol < 0))):
                rejected.append({'symbol': item['symbol'], 'trade_date': day, 'reason': 'invalid_ohlcv'})
                continue
            rows.append({'symbol': item['symbol'], 'trade_date': day, **values, 'volume': vol,
                         'source': 'yahoo_finance', 'retrieved_at': item['retrieved_at'],
                         'file_sha256': item['sha256']})
    return rows, rejected


def verify_readback(store, rows):
    """Confirm every appended receipt can be read back with identical data and provenance."""
    if not rows:
        return 0
    start = min(row['trade_date'] for row in rows)
    end = max(row['trade_date'] for row in rows)
    readback = store.yahoo_external_daily_rows(SYMBOLS, start, end)
    def receipt(row):
        stamp = datetime.fromisoformat(row['retrieved_at'].replace('Z', '+00:00'))
        return row['symbol'], row['trade_date'], stamp.astimezone(timezone.utc)
    by_receipt = {receipt(row): row for row in readback}
    missing = []
    for expected in rows:
        actual = by_receipt.get(receipt(expected))
        if actual is None or actual.get('file_sha256') != expected['file_sha256']:
            missing.append(expected)
            continue
        fields = ('open', 'high', 'low', 'close')
        if (actual.get('source') != expected['source']
                or any(not math.isclose(float(actual[name]), float(expected[name]), rel_tol=0, abs_tol=1e-9)
                       for name in fields)
                or (actual.get('volume') is None) != (expected['volume'] is None)
                or (expected['volume'] is not None and not math.isclose(
                    float(actual['volume']), float(expected['volume']), rel_tol=0, abs_tol=1e-9))):
            missing.append(expected)
    if missing:
        raise RuntimeError(f'yahoo_external_readback_mismatch:{len(missing)}')
    return len(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--fetch', action='store_true')
    parser.add_argument('--start', default='2026-08-01')
    parser.add_argument('--end', default='2026-11-10', help='exclusive end date')
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--target', choices=('hosted', 'local'), default='hosted',
                        help='hosted uses SUPABASE_URL/SUPABASE_SERVICE_ROLE_KEY; local uses the loopback database')
    args = parser.parse_args()
    if args.fetch:
        if args.apply or args.manifest:
            parser.error('fetch separately before reviewing and applying')
        print(fetch_run(Path('data/raw/yahoo_external_daily'), args.start, args.end))
        return
    if not args.manifest:
        parser.error('--manifest is required')
    rows, rejected = prepare(args.manifest)
    manifest_data = json.loads(args.manifest.read_text())
    if args.apply:
        if args.target == 'local':
            from src.live_fetcher.operations.local_data import local_storage
            store = local_storage()
        else:
            store = SupabaseStorage(os.environ['SUPABASE_URL'], os.environ['SUPABASE_SERVICE_ROLE_KEY'])
        for i in range(0, len(rows), 250):
            store._request('POST', 'yahoo_external_daily', query=[('on_conflict','symbol,trade_date,retrieved_at')],
                           rows=rows[i:i+250], prefer='resolution=ignore-duplicates,return=minimal')
        readback_rows = verify_readback(store, rows)
    else:
        readback_rows = None
    print(json.dumps({'mode':'apply' if args.apply else 'dry_run', 'rows':len(rows),
                      'rejected':rejected, 'missing_symbols':sorted(set(SYMBOLS)-{item['symbol'] for item in manifest_data['files']}),
                      'failures':manifest_data.get('failures', []),
                      'readback_rows':readback_rows,
                      'by_symbol':{s:sum(r['symbol']==s for r in rows) for s in SYMBOLS}}))


if __name__ == '__main__':
    main()
