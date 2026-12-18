#!/usr/bin/env python3
"""Prepare nine native MT5 exports once and optionally import their combined CSV."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
from src.live_fetcher.market_data.supabase_storage import SupabaseStorage
from src.live_fetcher.prediction.trading_calendar import load_calendar

THAI = ZoneInfo('Asia/Bangkok')
STOCKS = ('ADVANC', 'KBANK', 'BBL', 'KTB', 'SCB', 'TTB', 'KKP', 'TISCO')
SYMBOLS = (*STOCKS, 'S50F27')
VERSION = 'mt5-pi-bounded-session-fill-v1'
HEADERS = ('<DATE>', '<TIME>', '<OPEN>', '<HIGH>', '<LOW>', '<CLOSE>', '<TICKVOL>', '<VOL>', '<SPREAD>')
FIELDS = ('dataset_id', 'symbol', 'interval', 'timestamp', 'bar_end', 'trade_date', 'open', 'high', 'low',
          'close', 'volume', 'tick_volume', 'spread', 'session', 'is_imputed', 'is_complete', 'origin_timestamp',
          'raw_file', 'raw_sha256', 'source_row_number', 'source_timezone', 'timezone_verified', 'received_at')


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def session(stamp: datetime) -> str:
    t = stamp.time()
    if time(9, 55) <= t < time(10): return 'preopen'
    if time(10) <= t < time(12, 30): return 'morning'
    if time(12, 30) <= t < time(14): return 'intermission'
    if time(14) <= t < time(16, 30): return 'afternoon'
    if time(16, 30) <= t < time(16, 41): return 'auction'
    return 'outside'


def discover(paths: list[Path]) -> dict[str, Path]:
    files = {}
    for path in paths:
        parts = path.name.split('_')
        symbol = parts[0]
        interval = 'M30' if symbol == 'S50F27' else 'M1'
        if symbol not in SYMBOLS or len(parts) < 4 or parts[1] != interval or symbol in files or not path.is_file():
            raise ValueError(f'unexpected, duplicated or missing input file: {path.name}')
        files[symbol] = path
    if not set(STOCKS) <= set(files): raise ValueError(f'missing symbols: {sorted(set(STOCKS)-set(files))}')
    return files


def decimal_value(raw: str, name: str) -> str:
    try: x = Decimal(raw)
    except InvalidOperation as e: raise ValueError(f'invalid {name}') from e
    if not x.is_finite() or (x < 0 if name in ('volume', 'tick_volume', 'spread') else x <= 0):
        raise ValueError(f'invalid {name}')
    return str(x)


def read_file(symbol: str, path: Path, digest: str, dataset_id: str, received: str, calendar) -> list[dict]:
    interval = '30m' if symbol == 'S50F27' else '1m'
    span = timedelta(minutes=30 if interval == '30m' else 1)
    rows, seen = [], set()
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f, delimiter='\t')
        if tuple(reader.fieldnames or ()) != HEADERS: raise ValueError(f'{path.name}: unexpected MT5 header')
        for number, x in enumerate(reader, 2):
            try:
                start = datetime.strptime(x['<DATE>'] + ' ' + x['<TIME>'], '%Y.%m.%d %H:%M:%S').replace(tzinfo=THAI)
                if start.second or start in seen or not calendar.is_trading_day(start.date()):
                    raise ValueError('duplicate, non-minute or non-trading-date bar')
                if interval == '30m' and start.minute not in (0, 30): raise ValueError('unaligned M30')
                if start + span > datetime.fromisoformat(received): raise ValueError('bar after receipt')
                seen.add(start)
                vals = {n: decimal_value(x[k], n) for n, k in [('open','<OPEN>'),('high','<HIGH>'),('low','<LOW>'),
                        ('close','<CLOSE>'),('volume','<VOL>'),('tick_volume','<TICKVOL>'),('spread','<SPREAD>')]}
                o,h,l,c = (Decimal(vals[n]) for n in ('open','high','low','close'))
                if h < max(o,l,c) or l > min(o,h,c): raise ValueError('invalid OHLC')
            except (KeyError, ValueError, TypeError) as e:
                raise ValueError(f'{path.name} row {number}: {e}') from e
            rows.append(dict(dataset_id=dataset_id, symbol=symbol, interval=interval, timestamp=start.isoformat(),
                bar_end=(start+span).isoformat(), trade_date=start.date().isoformat(), **vals,
                session='futures' if interval == '30m' else session(start), is_imputed=False, is_complete=True,
                origin_timestamp=start.isoformat(), raw_file=path.name, raw_sha256=digest, source_row_number=number,
                source_timezone='Asia/Bangkok', timezone_verified=False, received_at=received))
    if not rows: raise ValueError(f'{path.name}: empty')
    if any(rows[i]['timestamp'] >= rows[i+1]['timestamp'] for i in range(len(rows)-1)):
        raise ValueError(f'{path.name}: timestamps are not strictly increasing')
    # The export does not establish whether its last in-progress bar was finalized.
    rows[-1]['is_complete'] = False
    return rows


def fill_bounded(rows: list[dict]) -> list[dict]:
    groups = defaultdict(list)
    for row in rows:
        if row['interval'] == '1m' and row['session'] in ('morning', 'afternoon'):
            groups[(row['symbol'], row['trade_date'], row['session'])].append(row)
    filled = []
    for group in groups.values():
        group.sort(key=lambda r: r['timestamp'])
        day = datetime.fromisoformat(group[0]['timestamp']).date()
        session_end = datetime.combine(day, time(12, 30) if group[0]['session'] == 'morning'
                                       else time(16, 30), tzinfo=THAI)
        last_complete = None
        for previous, following in zip(group, group[1:]):
            if not previous['is_complete']:
                continue
            last_complete = previous
            origin = datetime.fromisoformat(previous['timestamp'])
            next_time = datetime.fromisoformat(following['timestamp'])
            current = origin + timedelta(minutes=1)
            while current < next_time:
                close = previous['close']
                filled.append({**previous, 'timestamp': current.isoformat(),
                    'bar_end': (current+timedelta(minutes=1)).isoformat(),
                    'open': close, 'high': close, 'low': close, 'close': close,
                    'volume': '0', 'tick_volume': '0', 'spread': '0', 'is_imputed': True,
                    'origin_timestamp': origin.isoformat()})
                current += timedelta(minutes=1)
        if group[-1]['is_complete']:
            last_complete = group[-1]
        if last_complete:
            origin = datetime.fromisoformat(last_complete['timestamp'])
            current = origin + timedelta(minutes=1)
            while current < session_end:
                close = last_complete['close']
                filled.append({**last_complete, 'timestamp': current.isoformat(),
                    'bar_end': (current+timedelta(minutes=1)).isoformat(),
                    'open': close, 'high': close, 'low': close, 'close': close,
                    'volume': '0', 'tick_volume': '0', 'spread': '0', 'is_imputed': True,
                    'origin_timestamp': origin.isoformat()})
                current += timedelta(minutes=1)
    return filled


def prepare(files: dict[str, Path], output_root: Path, raw_root: Path, *, observed_only: bool = False) -> Path:
    hashes = {s: sha(p) for s,p in files.items()}
    version = VERSION + ('-observed-only' if observed_only else '')
    dataset_id = hashlib.sha256(json.dumps({'version':version,'files':hashes},sort_keys=True).encode()).hexdigest()
    output = output_root / dataset_id
    manifest_path = output / 'manifest.json'
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
        if sha(output / 'bars.csv') != manifest['bars_sha256']: raise ValueError('existing prepared CSV hash mismatch')
        return manifest_path
    received = datetime.now(timezone.utc).isoformat()
    calendar = load_calendar(version='set-reviewed-2026-11-08')
    observed = []
    for symbol,path in files.items(): observed.extend(read_file(symbol,path,hashes[symbol],dataset_id,received,calendar))
    filled = [] if observed_only else fill_bounded(observed)
    output.mkdir(parents=True, exist_ok=False)
    raw_dir = raw_root / dataset_id
    raw_dir.mkdir(parents=True, exist_ok=False)
    for symbol,path in files.items():
        shutil.copyfile(path, raw_dir / path.name)
        if sha(raw_dir / path.name) != hashes[symbol]: raise ValueError('raw copy hash mismatch')
    combined = output / 'bars.csv'
    with combined.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(observed)
        writer.writerows(filled)
    counts = Counter((r['symbol'], 'imputed' if r['is_imputed'] else 'observed') for r in observed+filled)
    manifest = {'dataset_id': dataset_id, 'version': version, 'source': 'Pi Securities MT5 manual export',
        'timezone': 'Asia/Bangkok', 'timezone_verified': False, 'received_at': received,
        'raw_files': {s:{'name':p.name,'sha256':hashes[s]} for s,p in files.items()},
        'bars_sha256': sha(combined), 'rows': len(observed)+len(filled), 'observed':len(observed), 'imputed':len(filled),
        'counts':{s:{k:counts[(s,k)] for k in ('observed','imputed')} for s in SYMBOLS},
        'policy':'forward-fill gaps and trailing minutes after the first complete observed bar within 10:00-12:30 or 14:00-16:30; volume 0; no leading or M30 fill',
        'last_export_bar':'marked incomplete; export finalization time is unverified',
        'availability':'received_at is preparation time, not historical availability',
        'futures_contract':'S50F27; front-month equivalence and required 16:15/16:45 alignment unverified'}
    manifest_path.write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    return manifest_path


def apply(manifest_path: Path, batch_size: int = 500) -> None:
    manifest = json.loads(manifest_path.read_text())
    path = manifest_path.parent / 'bars.csv'
    if sha(path) != manifest['bars_sha256']: raise ValueError('prepared CSV hash mismatch')
    load_dotenv(ROOT / '.env')
    url = os.environ.get('SUPABASE_URL','')
    if urlparse(url).hostname != 'rnarovfalprbrnbjfgbo.supabase.co': raise ValueError('unexpected Supabase project')
    storage = SupabaseStorage(url, os.environ.get('SUPABASE_SERVICE_ROLE_KEY',''),timeout_seconds=60)
    count = 0
    with path.open(encoding='utf-8',newline='') as f:
        reader = csv.DictReader(f)
        if tuple(reader.fieldnames or ()) != FIELDS: raise ValueError('prepared CSV schema mismatch')
        batch = []
        for row in reader:
            for k in ('is_imputed','is_complete','timezone_verified'):
                if row[k] not in ('True','False'): raise ValueError('invalid boolean')
                row[k] = row[k] == 'True'
            row['source_row_number'] = int(row['source_row_number'])
            if row['dataset_id'] != manifest['dataset_id']: raise ValueError('dataset id mismatch')
            batch.append(row)
            if len(batch) == batch_size:
                storage._request('POST','mt5_batch_e_bars',query=[('on_conflict','dataset_id,symbol,interval,timestamp')],rows=batch,
                                 prefer='resolution=ignore-duplicates,return=minimal')
                count += len(batch); batch=[]
        if batch:
            storage._request('POST','mt5_batch_e_bars',query=[('on_conflict','dataset_id,symbol,interval,timestamp')],rows=batch,
                             prefer='resolution=ignore-duplicates,return=minimal')
            count += len(batch)
    headers = {}
    storage._request('GET','mt5_batch_e_bars',query=[('select','dataset_id'),('dataset_id','eq.'+manifest['dataset_id']),('limit','1')],
                     prefer='count=exact',response_headers=headers)
    total = headers.get('content-range','').split('/')[-1]
    if total != str(manifest['rows']) or count != manifest['rows']:
        raise ValueError(f'cloud count mismatch: submitted {count}, reported {total}, expected {manifest["rows"]}')
    print(json.dumps({'status':'applied','dataset_id':manifest['dataset_id'],'rows':int(total)}))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--files', type=Path, nargs='+')
    inputs.add_argument('--manifest', type=Path)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--observed-only', action='store_true', help='preserve gaps; production candidate import has no synthetic bars')
    parser.add_argument('--compare-yahoo', action='store_true', help='read-only OHLC tolerance and separate volume comparison; does not approve source compatibility')
    args = parser.parse_args()
    if args.compare_yahoo:
        if not args.files or args.apply:
            parser.error('--compare-yahoo requires --files and cannot use --apply')
        from src.live_fetcher.prediction.source_policy import compare_ohlc
        files = discover(args.files)
        load_dotenv(ROOT / '.env')
        storage = SupabaseStorage(os.environ.get('SUPABASE_URL',''), os.environ.get('SUPABASE_SERVICE_ROLE_KEY',''))
        received = datetime.now(timezone.utc).isoformat()
        calendar = load_calendar(version='set-reviewed-2026-11-08')
        for symbol, path in files.items():
            if symbol not in STOCKS:
                continue
            rows = read_file(symbol, path, sha(path), '0'*64, received, calendar)
            for day in sorted({r['trade_date'] for r in rows}):
                print(json.dumps({'symbol':symbol, 'trade_date':day,
                    **compare_ohlc([r for r in rows if r['trade_date']==day],
                                   storage.provider_bar_rows(symbol, trade_date=day))}))
        return
    manifest = args.manifest or prepare(discover(args.files), ROOT/'data/processed/mt5_batch_e', ROOT/'data/raw/mt5_batch_e', observed_only=args.observed_only)
    print(json.dumps({'status':'prepared','manifest':str(manifest),**json.loads(manifest.read_text())},sort_keys=True))
    if args.apply: apply(manifest)


if __name__ == '__main__': main()
