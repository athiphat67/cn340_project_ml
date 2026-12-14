"""Local Mac MT5 preflight with optional loopback-only persistence rehearsal."""
from __future__ import annotations

import argparse
import atexit
from dataclasses import asdict, replace
from datetime import UTC, date, datetime, time, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time as sleep_clock
from uuid import uuid4

from ..market_data import set_xd_ledger
from ..market_data.source_merge import MEMBER_SOURCES
from ..prediction.batch_e_adapters import build_batch_e_registry
from ..prediction.durable_outbox import DurablePredictionOutbox
from ..prediction.input_snapshot import InputRead, InputRequirement, RecordsInputProvider, SnapshotError, _record, build_snapshot, instant
from ..prediction.prediction_schedule import THAI, load_round_policy, previous_trading_day, round_slots_for_date
from ..prediction.source_policy import configure_registry, load_source_policy
from ..prediction.trading_calendar import load_calendar
from .dispatch import storage, warm_models

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_WINE = '/Applications/MetaTrader 5.app/Contents/SharedSupport/wine/bin/wine64'
DEFAULT_PREFIX = Path.home() / 'Library/Application Support/net.metaquotes.wine.metatrader5'
_LOG = None


def emit(row):
    line = json.dumps(row, default=str, separators=(',', ':'))
    print(line, flush=True)
    if _LOG is not None:
        _LOG.write(line + '\n')
        _LOG.flush()


def progress(event, **fields):
    """Live step for the dashboard's mini log (stdout only, never the run log).
    The parent sets CN340_PROGRESS=1; these lines carry no trade_date, so they
    are never mistaken for slot results."""
    if os.environ.get('CN340_PROGRESS') == '1':
        print(json.dumps({'progress': event, **fields}, default=str, separators=(',', ':')), flush=True)


def start_log():
    """Keep preview evidence separate from production and protect local output."""
    global _LOG
    directory = Path(os.environ.get('CN340_LOCAL_FALLBACK_LOG_DIR', ROOT / 'outputs/local_fallback'))
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / ('run-' + datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ-') + uuid4().hex + '.jsonl')
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    _LOG = os.fdopen(fd, 'w', encoding='utf-8')
    atexit.register(_LOG.close)
    return path


def _session(stamp):
    from scripts.import_mt5_batch_e import session
    return session(stamp)


def normalize_batches(batches, ingested_at, *, include_outcome_sessions=False):
    """Retain true per-symbol receipts and actual local ingestion time."""
    if ingested_at.tzinfo is None:
        raise ValueError('ingestion time must be timezone-aware')
    records = []
    for batch in batches:
        symbol = batch['symbol']
        received = datetime.fromisoformat(batch['received_at'])
        if received.tzinfo is None or received > ingested_at:
            raise ValueError('invalid MT5 receipt')
        for row in batch['rows']:
            if (row['symbol'] != symbol or row['clock_mode'] != 'broker-wall-bangkok'
                    or row.get('source') != 'mt5_demo_candidate'
                    or datetime.fromisoformat(row['received_at_utc']) != received):
                raise ValueError('MT5 source or clock mismatch')
            start = datetime.fromisoformat(row['bar_time_bangkok'])
            end = datetime.fromisoformat(row['bar_end_utc'])
            raw_start = datetime.fromtimestamp(int(row['raw_mt5_epoch']), UTC).replace(tzinfo=THAI)
            if start != raw_start or end > received or end - start != timedelta(minutes=1):
                raise ValueError('invalid MT5 bar time')
            session = _session(start)
            fields = {k: float(row[k]) for k in ('open', 'high', 'low', 'close')}
            fields['volume'] = float(row['real_volume'])
            digest = hashlib.sha256(json.dumps(row, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
            records.append(dict(kind='bars', data_kind='provider_1m_bar', symbol=symbol,
                provider_symbol=symbol, source='pi_securities_mt5', interval='1m', trade_date=start.date().isoformat(),
                event_start=start.isoformat(), event_end=end.isoformat(), received_at=received.isoformat(),
                ingested_at=ingested_at.isoformat(), timestamp_convention='bar_open', price_basis='raw',
                fields=fields, units={k: 'shares' if k == 'volume' else 'THB' for k in fields},
                content_hash=digest, revision_id='mt5-session:' + digest, revision_no=0,
                complete=True, session=session, quality='degraded', reference_kind=None, is_imputed=False,
                tick_volume=float(row['tick_volume']), spread=float(row['spread'])))
    return records


MT5_SYMBOLS = ('ADVANC', 'KBANK', 'BBL', 'KTB', 'SCB', 'TTB', 'KKP', 'TISCO')


def pi_fetch_storage_rows(bars, daily_rows, fetch_id=None):
    """Convert one normalized Pi receipt into immutable M1/D1 table rows."""
    source_rows = []
    for number, record in enumerate(bars, start=2):
        start = datetime.fromisoformat(record['event_start'])
        end = datetime.fromisoformat(record['event_end'])
        received = datetime.fromisoformat(record['received_at'])
        if (record['source'] != 'pi_securities_mt5' or record['interval'] != '1m'
                or end - start != timedelta(minutes=1) or end > received
                or record['is_imputed'] or record['complete'] is not True):
            raise ValueError('invalid closed Pi M1 observation')
        source_rows.append({
            'symbol': record['symbol'], 'interval': '1m', 'timestamp': start.isoformat(),
            'bar_end': end.isoformat(), 'trade_date': record['trade_date'],
            **{name: float(record['fields'][name]) for name in ('open', 'high', 'low', 'close', 'volume')},
            'tick_volume': float(record['tick_volume']), 'spread': float(record['spread']),
            'session': record['session'], 'is_imputed': False, 'is_complete': True,
            'origin_timestamp': start.isoformat(), 'received_at': received.isoformat(),
            'source_row_number': number,
        })
    daily_number = 2
    for row in daily_rows:
        start = datetime.fromisoformat(row['timestamp_bangkok'])
        end = datetime.fromisoformat(row['bar_end_bangkok'])
        received = datetime.fromisoformat(row['received_at_utc'])
        if end > received:
            continue  # Pi's current D1 candle is not a closed daily observation.
        if end - start != timedelta(days=1) or start.date().isoformat() != row['trade_date']:
            raise ValueError('invalid Pi D1 bar clock')
        source_rows.append({
            'symbol': row['symbol'], 'interval': '1d', 'timestamp': start.isoformat(),
            'bar_end': end.isoformat(), 'trade_date': row['trade_date'],
            'open': float(row['open']), 'high': float(row['high']), 'low': float(row['low']),
            'close': float(row['close']), 'volume': float(row['real_volume']),
            'tick_volume': float(row['tick_volume']), 'spread': float(row['spread']),
            'session': 'daily', 'is_imputed': False, 'is_complete': True,
            'origin_timestamp': start.isoformat(), 'received_at': received.isoformat(),
            'source_row_number': daily_number,
        })
        daily_number += 1
    if not source_rows:
        raise ValueError('Pi fetch contains no persistable closed bars')
    raw_bytes = b''.join((json.dumps(row, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()
                         for row in source_rows)
    raw_hash = hashlib.sha256(raw_bytes).hexdigest()
    resolved_id = fetch_id or raw_hash
    if len(resolved_id) != 64 or any(char not in '0123456789abcdef' for char in resolved_id):
        raise ValueError('invalid content-addressed Pi fetch id')
    raw_file = f'outputs/local_fallback/pi_mt5_fetches/{resolved_id}.jsonl'
    return resolved_id, [{
        'dataset_id': resolved_id, 'source': 'pi_securities_mt5', **row,
        'raw_file': raw_file, 'raw_sha256': raw_hash, 'source_timezone': 'Asia/Bangkok',
        'timezone_verified': False,
    } for row in source_rows]


def save_pi_fetch_artifact(fetch_id, rows, *, root=ROOT):
    """Keep the exact normalized receipt locally; reject mutation of an existing hash path."""
    path = root / 'outputs/local_fallback/pi_mt5_fetches' / f'{fetch_id}.jsonl'
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    source_fields = {'symbol', 'interval', 'timestamp', 'bar_end', 'trade_date', 'open', 'high', 'low',
                     'close', 'volume', 'tick_volume', 'spread', 'session', 'is_imputed', 'is_complete',
                     'origin_timestamp', 'received_at', 'source_row_number'}
    content = b''.join((json.dumps({key: row[key] for key in sorted(source_fields)}, sort_keys=True,
                                  separators=(',', ':'), allow_nan=False) + '\n').encode()
                       for row in rows)
    if hashlib.sha256(content).hexdigest() != fetch_id:
        raise ValueError('Pi fetch raw artifact hash mismatch')
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        if hashlib.sha256(path.read_bytes()).hexdigest() != fetch_id:
            raise RuntimeError('existing Pi fetch raw artifact does not match its content hash')
    else:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
    return str(path.relative_to(root))


LOOPBACK_HOSTS = frozenset({'localhost', '127.0.0.1', '::1'})


def local_database_hosts():
    """Loopback plus service names declared in CN340_LOCAL_DB_HOSTS (e.g. compose 'db,rest')."""
    extra = {h.strip().lower() for h in os.environ.get('CN340_LOCAL_DB_HOSTS', '').split(',') if h.strip()}
    return LOOPBACK_HOSTS | extra


def ensure_isolated_database(url):
    """Persistence rehearsal is deliberately restricted to local database URLs."""
    from urllib.parse import urlparse
    host = (urlparse(url).hostname or '').lower()
    if host not in local_database_hosts():
        raise ValueError('Pi persistence rehearsal requires a loopback SUPABASE_URL')


def mt5_epoch_watermark(timestamp):
    """Convert stored timestamptz back to Pi's Bangkok-wall epoch convention."""
    if not timestamp:
        return None
    value = datetime.fromisoformat(timestamp.replace('Z', '+00:00')).astimezone(THAI)
    return int(value.replace(tzinfo=UTC).timestamp())


def required_mt5_symbols(day, round_name, tasks=None, symbols=None):
    """Return only Pi symbols referenced by the selected active model contracts."""
    policy = load_round_policy()
    source_policy = load_source_policy()
    registry = configure_registry(build_batch_e_registry(policy), policy, source_policy, trade_date=day)
    selected_tasks = set(tasks) if tasks is not None else {'task2', 'task3'}
    selected_symbols = set(symbols) if symbols is not None else {'ADVANC', 'KBANK'}
    required = set()
    for slot in round_slots_for_date(day, policy=policy):
        if (round_name not in {'both', slot.round} or slot.task not in selected_tasks
                or slot.symbol not in selected_symbols):
            continue
        ready = registry.resolve(slot, policy)
        if ready.release is None:
            continue
        for requirement in ready.release.inputs:
            if (requirement.kind == 'bars' and requirement.source in {'pi_securities_mt5', 'yahoo_with_mt5_history'}):
                required.update(requirement.symbols)
            elif (requirement.kind == 'daily_references'
                    and requirement.source in DERIVED_DAILY_SOURCES):
                required.update(requirement.symbols)
    # Keep an unavailable handoff diagnostic path conservative. A missing model
    # contract must not make its required data disappear from the input report.
    return tuple(sorted(required or set(MT5_SYMBOLS)))


def mt5_records_from_storage(store, *, now, date_from=None, date_to=None, symbols=None):
    """Read persisted M1/D1 revisions for cutoff-safe snapshot selection."""
    start = date_from or (now.astimezone(THAI).date() - timedelta(days=120)).isoformat()
    end = date_to or now.astimezone(THAI).date().isoformat()
    selected_symbols = tuple(symbols) if symbols is not None else MT5_SYMBOLS
    rows = store.pi_mt5_bars(selected_symbols, start, end, intervals=('1m',), include_imputed=True)
    daily = store.pi_mt5_bars(('ADVANC', 'KBANK'), start, end,
                              intervals=('1d',), include_imputed=False)
    # Preserve revisions until the snapshot applies its receipt/ingestion cutoff.
    # A later refresh must not erase an earlier eligible observation.
    from ..prediction.source_policy import mt5_input_record
    observed_rows = [row for row in rows if row['is_complete'] and not row['is_imputed']
                     and datetime.fromisoformat(row['received_at'].replace('Z', '+00:00')) <= now]
    records = [mt5_input_record(row, row['dataset_id'], volume_unit='shares') for row in observed_rows]
    from scripts.import_mt5_batch_e import fill_bounded
    synthetic = fill_bounded(observed_rows)
    records.extend(mt5_input_record(row, row['dataset_id'], volume_unit='shares') for row in synthetic)
    d1 = [{
        'symbol': row['symbol'], 'trade_date': row['trade_date'],
        **{name: float(row[name]) for name in ('open', 'high', 'low', 'close')},
        'real_volume': int(row['volume']), 'received_at_utc': row['received_at'],
        'ingested_at': row.get('recorded_at', row['received_at']),
    } for row in daily if row['is_complete'] and
       datetime.fromisoformat(row['received_at'].replace('Z', '+00:00')) <= now]
    return records, d1


def fetch_mt5(windows_python, wine=DEFAULT_WINE, prefix=DEFAULT_PREFIX, *, timeout=120,
              include_outcome_sessions=False, return_daily=False,
              m1_from_epoch=None, d1_from_epoch=None):
    python = Path(windows_python).expanduser().resolve(strict=True)
    bridge = ROOT / 'scripts/mt5_snapshot_bridge.py'
    def windows(path):
        return 'Z:' + str(path).replace('/', '\\')
    env = os.environ.copy()
    env.update(WINEPREFIX=str(prefix), WINEDEBUG='-all', OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')
    if m1_from_epoch is not None:
        env['CN340_MT5_M1_FROM_EPOCH'] = str(int(m1_from_epoch))
    if d1_from_epoch is not None:
        env['CN340_MT5_D1_FROM_EPOCH'] = str(int(d1_from_epoch))
    result = subprocess.run([str(wine), windows(python), '-u', windows(bridge)], env=env,
                            capture_output=True, text=True, timeout=timeout)
    ingested = datetime.now(UTC)
    if result.returncode:
        raw_detail = next((line.removeprefix('MT5 bridge failed: ').strip()
                       for line in reversed(result.stderr.splitlines())
                       if line.startswith('MT5 bridge failed: ')), '')
        # Map bridge output to fixed text so arbitrary runtime messages never reach the UI.
        if raw_detail.startswith('MT5 initialization failed; last_error_code=-10004'):
            category, safe_detail = 'ipc_unavailable', 'MT5 IPC is unavailable'
        elif raw_detail.startswith('MT5 initialization failed; last_error_code='):
            category, safe_detail = 'terminal_unavailable', 'MT5 terminal initialization failed'
        elif raw_detail == 'connected demo account required':
            category, safe_detail = 'broker_unavailable', 'A connected demo account is required'
        elif raw_detail == 'connected demo broker is not Pi Securities':
            category, safe_detail = 'broker_unavailable', 'Connected demo broker is not Pi Securities'
        elif raw_detail.startswith('required symbol unavailable: '):
            category, safe_detail = 'symbol_unavailable', 'A required symbol is unavailable'
        elif raw_detail.startswith('no bars: '):
            category, safe_detail = 'no_bars', 'MT5 returned no bars for a required symbol'
        else:
            category, safe_detail = 'bridge_failure', f'MT5 bridge exited with code {result.returncode}'
        raise RuntimeError(f'mt5_{category}: {safe_detail}')
    batches = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    expected = {'ADVANC', 'KBANK', 'BBL', 'KTB', 'SCB', 'TTB', 'KKP', 'TISCO'}
    if len(batches) != len(expected) or {b['symbol'] for b in batches} != expected:
        raise ValueError('incomplete MT5 symbol batch')
    bars = normalize_batches(batches, ingested, include_outcome_sessions=True)
    if not return_daily:
        return bars
    daily = []
    for batch in batches:
        if batch['symbol'] not in {'ADVANC', 'KBANK'}:
            continue
        received = datetime.fromisoformat(batch['received_at'])
        for row in batch.get('daily_rows', []):
            if datetime.fromisoformat(row['received_at_utc']) != received:
                raise ValueError('MT5 D1 receipt mismatch')
            daily.append({'symbol': batch['symbol'], **row})
    if not daily:
        raise ValueError('Pi MT5 D1 cross-check history missing')
    return bars, daily


def fetch_mt5_with_retry(windows_python, *, cutoff=None, include_outcome_sessions=False, return_daily=False,
                         m1_from_epoch=None, d1_from_epoch=None):
    """Retry once without waiting past the receipt deadline."""
    for attempt in range(2):
        remaining = (cutoff - datetime.now(THAI)).total_seconds() if cutoff else 120
        if remaining <= 1:
            raise TimeoutError('receipt_cutoff_reached')
        try:
            return fetch_mt5(windows_python, timeout=min(120, max(1, int(remaining))),
                             include_outcome_sessions=include_outcome_sessions, return_daily=return_daily,
                             m1_from_epoch=m1_from_epoch, d1_from_epoch=d1_from_epoch)
        except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as error:
            if attempt == 1:
                raise
            emit({'stage': 'MT5_FETCH', 'status': 'RETRY', 'error_type': type(error).__name__,
                  'reason': str(error)[:280]})
            sleep_clock.sleep(1)
    raise RuntimeError('MT5 fetch failed')


def derive_mt5_daily(records, d1_rows):
    """Aggregate training-compatible M1 OHLCV and admit only exact Pi D1 matches."""
    canonical = {}
    for row in records:
        if row['kind'] != 'bars' or row['symbol'] not in {'ADVANC', 'KBANK'} or row['is_imputed']:
            continue
        key = (row['symbol'], row['trade_date'], datetime.fromisoformat(row['event_start']).astimezone(UTC))
        previous = canonical.get(key)
        rank = (datetime.fromisoformat(row['received_at']), datetime.fromisoformat(row['ingested_at']))
        if previous is None or rank > previous[0]:
            canonical[key] = (rank, row)
    grouped = {}
    for _, row in canonical.values():
        grouped.setdefault((row['symbol'], row['trade_date']), []).append(row)
    d1 = {}
    for row in d1_rows:
        key = (row['symbol'], row['trade_date'])
        previous = d1.get(key)
        receipt = datetime.fromisoformat(row['received_at_utc'].replace('Z', '+00:00'))
        prior_receipt = (datetime.fromisoformat(previous['received_at_utc'].replace('Z', '+00:00'))
                         if previous else None)
        if previous is None or receipt > prior_receipt:
            d1[key] = row
    result = []
    for (symbol, day), rows in grouped.items():
        crosscheck = d1.get((symbol, day))
        if crosscheck is None:
            continue
        rows.sort(key=lambda row: datetime.fromisoformat(row['event_start']))
        fields = {'open': rows[0]['fields']['open'],
                  'high': max(row['fields']['high'] for row in rows),
                  'low': min(row['fields']['low'] for row in rows),
                  'close': rows[-1]['fields']['close'],
                  'volume': sum(row['fields']['volume'] for row in rows)}
        expected = {name: float(crosscheck['real_volume'] if name == 'volume' else crosscheck[name])
                    for name in fields}
        if (any(abs(fields[name] - expected[name]) > (1e-5 if name != 'volume' else 0)
                for name in fields)):
            continue
        end = max(datetime.fromisoformat(row['event_end']) for row in rows)
        received = max(max(datetime.fromisoformat(row['received_at']) for row in rows),
                       datetime.fromisoformat(crosscheck['received_at_utc']))
        hashes = [row['content_hash'] for row in rows]
        digest = hashlib.sha256(json.dumps({'symbol': symbol, 'trade_date': day, 'fields': fields,
            'm1_hashes': hashes, 'd1': crosscheck}, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
        result.append(dict(kind='daily_references', data_kind='daily_reference', symbol=symbol,
            provider_symbol=symbol, source='mt5_1m_derived', interval='1d', trade_date=day,
            event_start=end.isoformat(), event_end=end.isoformat(), received_at=received.isoformat(),
            # A derived feature is available once every contributing input has
            # been ingested; wall-clock aggregation time is not new source evidence.
            ingested_at=max(received,
                            datetime.fromisoformat(crosscheck.get('ingested_at', crosscheck['received_at_utc'])),
                            *(datetime.fromisoformat(row['ingested_at']) for row in rows)).isoformat(),
            timestamp_convention='reference_event', price_basis='raw', fields=fields,
            units={name: 'shares' if name == 'volume' else 'THB' for name in fields},
            content_hash=digest, revision_id='mt5-1m-derived:' + digest, revision_no=0,
            complete=True, session='derived_daily', quality='degraded',
            reference_kind='mt5_1m_derived_ohlcv', is_imputed=False))
    return result


MERGED_DAILY_SOURCE = 'merged_1m_derived'
MERGED_DAILY_KIND = 'merged_1m_derived_ohlcv'
DERIVED_DAILY_SOURCES = frozenset({'mt5_1m_derived', MERGED_DAILY_SOURCE})


def mt5_d1_rows(rows):
    """Shape stored Pi D1 rows for the exact M1-to-D1 crosscheck."""
    return [{'symbol': row['symbol'], 'trade_date': row['trade_date'],
             **{name: float(row[name]) for name in ('open', 'high', 'low', 'close')},
             'real_volume': int(row['volume']), 'received_at_utc': row['received_at'],
             'ingested_at': row.get('recorded_at', row['received_at'])}
            for row in rows if row['is_complete']]


def derive_merged_daily(records, d1_rows):
    """MT5 days keep the exact Pi D1 crosscheck; Yahoo days aggregate regular-session bars.

    A Yahoo day has no closing-auction bar, so its close is the last continuous-session
    trade and its volume excludes the auction. An MT5 day with no stored D1 row is
    aggregated unchecked. Each row records its origin in revision_id.
    """
    from ..market_data.source_merge import latest_mt5_revisions
    mt5 = latest_mt5_revisions(r for r in records if r['source'] == 'pi_securities_mt5' and not r['is_imputed'])
    result = [{**row, 'source': MERGED_DAILY_SOURCE, 'reference_kind': MERGED_DAILY_KIND}
              for row in derive_mt5_daily(mt5, d1_rows)]
    crosschecked = {(r['symbol'], r['trade_date']) for r in result}
    d1_days = {(r['symbol'], r['trade_date']) for r in d1_rows}
    groups = {}
    for row in mt5:
        key = (row['symbol'], row['trade_date'])
        # A Pi D1 mismatch stays excluded; a day without any D1 row is labelled unchecked.
        if row['symbol'] in {'ADVANC', 'KBANK'} and key not in crosschecked and key not in d1_days:
            groups.setdefault(('mt5-1m-derived-no-d1', *key), []).append(row)
    for row in records:
        if (row['source'] == 'yahoo_chart_1m' and row['symbol'] in {'ADVANC', 'KBANK'}
                and not row['is_imputed'] and row.get('session') in {'morning', 'afternoon'}):
            groups.setdefault(('yahoo-1m-derived', row['symbol'], row['trade_date']), []).append(row)
    for (origin, symbol, day), rows in groups.items():
        rows.sort(key=lambda row: instant(row['event_start']))
        fields = {'open': rows[0]['fields']['open'], 'high': max(r['fields']['high'] for r in rows),
                  'low': min(r['fields']['low'] for r in rows), 'close': rows[-1]['fields']['close'],
                  'volume': sum(r['fields']['volume'] for r in rows)}
        end = max(instant(r['event_end']) for r in rows)
        received = max(instant(r['received_at']) for r in rows)
        ingested = max(instant(r['ingested_at']) for r in rows)
        digest = hashlib.sha256(json.dumps({'symbol': symbol, 'trade_date': day, 'fields': fields,
            'm1_hashes': [r['content_hash'] for r in rows]}, sort_keys=True, separators=(',', ':'),
            allow_nan=False).encode()).hexdigest()
        result.append(dict(kind='daily_references', data_kind='daily_reference', symbol=symbol,
            provider_symbol=symbol, source=MERGED_DAILY_SOURCE, interval='1d', trade_date=day,
            event_start=end.isoformat(), event_end=end.isoformat(), received_at=received.isoformat(),
            ingested_at=max(received, ingested).isoformat(), timestamp_convention='reference_event',
            price_basis='raw', fields=fields, units={n: 'shares' if n == 'volume' else 'THB' for n in fields},
            content_hash=digest, revision_id=f'{origin}:{digest}', revision_no=0, complete=True,
            session='derived_daily', quality='degraded', reference_kind=MERGED_DAILY_KIND, is_imputed=False))
    return result


def local_xd_evidence_records(symbols, date_range, received_by, *, path=None):
    """Read date-scoped, symbol-scoped no-XD evidence into immutable preview records.

    A check made before the target date can cover that date when the evidence
    explicitly names it; the check's original timestamp remains the record's
    event and receipt time so the snapshot cannot imply a later verification.
    """
    evidence_path = Path(path) if path is not None else ROOT / 'docs/XD_LEDGER_VERIFICATION.md'
    try:
        source = evidence_path.read_text(encoding='utf-8')
    except OSError:
        return []
    matches = re.findall(r'<!-- XD_EVIDENCE_JSON\s*(\{.*?\})\s*XD_EVIDENCE_JSON -->', source, re.DOTALL)
    eligible = []
    for raw in matches:
        try:
            evidence = json.loads(raw)
            checked_at = instant(evidence['checked_at'])
            page_updated_at = instant(evidence['page_updated_at']) if evidence['page_updated_at'] else None
            effective_start = date.fromisoformat(evidence['effective_date_start'])
            effective_end = date.fromisoformat(evidence['effective_date_end'])
            target_start = date.fromisoformat(evidence['target_date_start'])
            target_end = date.fromisoformat(evidence['target_date_end'])
            start, target = date_range
            received_by = instant(received_by)
            if (evidence['version'] != 1 or evidence['provider'] != 'SETTRADE_X_CALENDAR'
                    or evidence['page_url'] != 'https://www.set.or.th/en/market/stock-calendar/x-calendar'
                    or evidence['status'] not in {'NO_EVENTS', 'EVENTS'} or evidence['type_filter'] not in {'all', 'XD'}
                    or (evidence['status'] == 'NO_EVENTS' and (
                        evidence.get('event_effective_date') is not None
                        or evidence.get('announcement_available_at') is not None))
                    or evidence['feature_contract'] != 'D_d=0; xd=D_d/C_{d-1}=0'
                    or evidence['calendar_month'] != checked_at.strftime('%Y-%m')
                    or checked_at.date() > target or start > target or target < target_start or target > target_end
                    or previous_trading_day(target, load_calendar()) < effective_start or target > effective_end
                    or (page_updated_at is not None and page_updated_at > checked_at) or checked_at > received_by
                    or not {'ADVANC', 'KBANK'} <= set(evidence['symbols'])
                    or not set(symbols) <= set(evidence['symbols'])):
                continue
            events = evidence.get('events', [])
            if (not isinstance(events, list)
                    or (evidence['status'] == 'NO_EVENTS' and events)
                    or (evidence['status'] == 'EVENTS' and not events)):
                continue
            valid_events = []
            for event in events:
                event_day = date.fromisoformat(event['xd_date'])
                announced_at = instant(event['announcement_available_at'])
                amount = event['dividend_thb']
                source_url, source_hash = event['source_url'], event['evidence_sha256']
                if (event['symbol'] not in evidence['symbols'] or event_day < effective_start
                        or event_day > effective_end or announced_at > checked_at
                        or isinstance(amount, bool) or not isinstance(amount, (int, float))
                        or not math.isfinite(amount) or amount <= 0
                        or not isinstance(source_url, str)
                        or not re.fullmatch(r'https://www\.set\.or\.th/[^\s]+', source_url)
                        or not isinstance(source_hash, str)
                        or not re.fullmatch(r'[a-fA-F0-9]{64}', source_hash)):
                    raise ValueError('invalid XD event evidence')
                valid_events.append((event, event_day, announced_at))
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            continue
        eligible.append((checked_at, evidence, valid_events))
    if not eligible:
        return []
    checked_at, evidence, events = max(eligible, key=lambda item: item[0])

    digest = hashlib.sha256(json.dumps(evidence, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    rows = []
    for symbol in symbols:
        rows.append({
            'kind': 'daily_references', 'data_kind': 'daily_reference', 'symbol': symbol,
            'provider_symbol': symbol, 'source': 'local_xd_evidence', 'interval': '1d',
            'trade_date': target.isoformat(), 'event_start': checked_at.isoformat(),
            'event_end': checked_at.isoformat(), 'received_at': checked_at.isoformat(),
            'ingested_at': checked_at.isoformat(), 'timestamp_convention': 'reference_event',
            'price_basis': 'raw', 'fields': {'complete_through_target': 1.0},
            'units': {'complete_through_target': 'evidence_flag'}, 'content_hash': digest,
            'revision_id': 'settrade-x-calendar:' + digest, 'revision_no': 0,
            'complete': True, 'session': 'evidence', 'quality': 'healthy',
            'reference_kind': 'xd_ledger_complete', 'is_imputed': False,
        })
    for event, event_day, announced_at in events:
        if event['symbol'] not in symbols or not start <= event_day <= target:
            continue
        event_digest = hashlib.sha256(json.dumps(event, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        rows.append({
            'kind': 'daily_references', 'data_kind': 'daily_reference', 'symbol': event['symbol'],
            'provider_symbol': event['symbol'], 'source': 'local_xd_evidence', 'interval': '1d',
            'trade_date': event_day.isoformat(), 'event_start': announced_at.isoformat(),
            'event_end': announced_at.isoformat(), 'received_at': checked_at.isoformat(),
            'ingested_at': checked_at.isoformat(), 'timestamp_convention': 'reference_event',
            'price_basis': 'raw', 'fields': {'dividend_thb': float(event['dividend_thb'])},
            'units': {'dividend_thb': 'THB/share'}, 'content_hash': event_digest,
            'revision_id': 'set-xd-event:' + event_digest, 'revision_no': 0,
            'complete': True, 'session': 'evidence', 'quality': 'healthy',
            'reference_kind': 'xd_dividend', 'is_imputed': False,
        })
    return rows


def _local_xd_evidence_requirements(symbol):
    base = dict(kind='daily_references', symbols=(symbol,), source='local_xd_evidence',
        interval='1d', lookback_days=31, min_records=1, sessions=('evidence',),
        qualities=('healthy',), price_bases=('raw',), optional=True, allow_same_day=True)
    return (InputRequirement(**base, fields=('complete_through_target',),
                units=(('complete_through_target', 'evidence_flag'),), reference_kind='xd_ledger_complete'),
            InputRequirement(**base, fields=('dividend_thb',),
                units=(('dividend_thb', 'THB/share'),), reference_kind='xd_dividend'))


def _local_xd_evidence_requirement(symbol):
    return _local_xd_evidence_requirements(symbol)[0]


class LocalProvider:
    def __init__(self, records, daily_storage, fresh_daily=(), *, mt5_d1=(), historical_bars=None):
        self.raw_bars = RecordsInputProvider(tuple(records), provenance='local-pi-demo-mt5:actual-receipts')
        self.bars = historical_bars or self.raw_bars
        self.daily = daily_storage
        self.mt5_d1 = tuple(mt5_d1)
        self.fresh_daily = RecordsInputProvider(tuple(fresh_daily), provenance='set-visible-table:actual-receipts')
        self.quarantined_daily = 0

    def __getattr__(self, name):
        """Use the existing storage client for RPCs and non-MT5 input sources."""
        return getattr(self.daily, name)

    def read_bars(self, symbols, interval, event_range, received_by, *, source):
        result = self.bars.read_bars(symbols, interval, event_range, received_by, source=source)
        if source != 'pi_securities_mt5':
            return result
        # Session admission belongs to each release requirement. Task 3 uses
        # closing auction labels for KBANK peer features.
        return result

    def _merged_daily(self, symbols, date_range, received_by):
        """Daily OHLCV from the one-source-per-day minute history (contract 2026-12-11)."""
        start = datetime.combine(date_range[0], time.min, tzinfo=THAI)
        end = datetime.combine(date_range[1], time.max, tzinfo=THAI)
        bars = self.bars.read_bars(symbols, '1m', (start, end), received_by, source='yahoo_with_mt5_history')
        if bars.complete is not True or not bars.provenance:
            return bars
        d1 = list(self.mt5_d1)
        if hasattr(self.daily, 'pi_mt5_bars'):
            first = max(date_range[0], date_range[1] - timedelta(days=120))
            d1.extend(mt5_d1_rows(self.daily.pi_mt5_bars(tuple(s for s in symbols if s in {'ADVANC', 'KBANK'}),
                first.isoformat(), date_range[1].isoformat(), intervals=('1d',), include_imputed=False)))
        d1 = [row for row in d1 if instant(row['received_at_utc']) <= instant(received_by)]
        rows = derive_merged_daily(bars.records, d1)
        return InputRead(tuple(rows), bars.provenance + ':daily-derived', True)

    def read_daily_references(self, symbols, date_range, received_by, *, source):
        if source == 'local_xd_evidence':
            rows = set_xd_ledger.records(symbols, date_range, instant(received_by))
            if rows:
                return InputRead(tuple(rows), 'set-rights-benefits:daily-check', True)
            rows = local_xd_evidence_records(symbols, date_range, received_by)
            return InputRead(tuple(rows), 'local-settrade-x-calendar:scoped-ledger-check', True)
        if source == MERGED_DAILY_SOURCE:
            return self._merged_daily(symbols, date_range, received_by)
        if source == 'mt5_1m_derived':
            records = list(self.raw_bars.records)
            if self.bars is not self.raw_bars:
                start = datetime.combine(date_range[0], time.min, tzinfo=THAI)
                end = datetime.combine(date_range[1], time.max, tzinfo=THAI)
                historical = self.bars.read_bars(symbols, '1m', (start, end), received_by,
                                                 source='pi_securities_mt5')
                if historical.complete is not True or not historical.provenance:
                    return historical
                records.extend(historical.records)
            records = [row for row in records if instant(row['received_at']) <= instant(received_by)
                       and instant(row['ingested_at']) <= instant(received_by)]
            daily = [row for row in self.mt5_d1
                     if instant(row['received_at_utc']) <= instant(received_by)
                     and instant(row.get('ingested_at', row['received_at_utc'])) <= instant(received_by)]
            derived = RecordsInputProvider(tuple(derive_mt5_daily(records, daily)),
                provenance='pi-mt5-m1-aggregated-and-d1-crosschecked')
            return derived.read_daily_references(symbols, date_range, received_by, source=source)
        if source == 'set_web_daily' and self.fresh_daily.records:
            fresh = self.fresh_daily.read_daily_references(symbols, date_range, received_by, source=source)
            stored = self.daily.read_daily_references(symbols, date_range, received_by, source=source)
            accepted = []
            for row in (*stored.records, *fresh.records):
                try:
                    _record(row)
                except (SnapshotError, KeyError, TypeError, ValueError):
                    self.quarantined_daily += 1
                    continue
                accepted.append(row)
            return InputRead(tuple(accepted), 'set-daily:fresh-and-stored:actual-receipts', stored.complete is True)
        return self.daily.read_daily_references(symbols, date_range, received_by, source=source)


def eligible_set_history_end(through_date, now):
    """Never request today's SET close until its official session has ended."""
    today = now.astimezone(THAI).date()
    latest = today if now.astimezone(THAI).time() >= time(16, 30) else today - timedelta(days=1)
    return min(through_date, latest)


def outcome_reconciliation_dates(now, *, count=10):
    """Recent completed SET sessions to retry after delayed official publication."""
    policy = load_round_policy()
    calendar = load_calendar(version=policy.calendar_version)
    today = now.astimezone(THAI).date()
    current = today if calendar.is_trading_day(today) and now.astimezone(THAI).time() >= time(16, 40) \
        else previous_trading_day(today, calendar)
    days = [current]
    for _ in range(count - 1):
        current = previous_trading_day(current, calendar)
        days.append(current)
    return tuple(days)


def fetch_set_daily(python, *, through_date=None, timeout=240):
    """Read completed SET history using its existing browser validator."""
    now = datetime.now(THAI)
    end = eligible_set_history_end(through_date or now.date() - timedelta(days=1), now)
    result = subprocess.run([str(python), str(ROOT / 'scripts/set_daily_read_bridge.py'), end.isoformat()],
                            capture_output=True, text=True, timeout=timeout)
    ingested = datetime.now(UTC)
    if result.returncode:
        raise RuntimeError('official SET daily read failed')
    records, errors = [], []
    for line in result.stdout.splitlines():
        batch = json.loads(line)
        if 'error' in batch:
            errors.append(batch)
            continue
        for row in batch['rows']:
            if row['symbol'] != batch['symbol'] or row['source'] != 'set_web_daily':
                raise ValueError('SET daily source mismatch')
            event = datetime.combine(date.fromisoformat(row['trade_date']), time(16, 30), tzinfo=THAI)
            fields = {name: float(row[name]) for name in ('open', 'high', 'low', 'close', 'volume')}
            records.append(dict(kind='daily_references', data_kind='daily_reference', symbol=row['symbol'],
                provider_symbol=row['source_symbol'], source='set_web_daily', interval='1d', trade_date=row['trade_date'],
                event_start=event.isoformat(), event_end=event.isoformat(), received_at=row['retrieved_at'],
                ingested_at=ingested.isoformat(), timestamp_convention='reference_event', price_basis=row['price_basis'],
                fields=fields, units={name: 'shares' if name == 'volume' else 'THB' for name in fields},
                content_hash=row['raw_sha256'], revision_id=row['raw_sha256'], revision_no=0,
                complete=True, session='official_close', quality='healthy', reference_kind='official_daily_ohlcv',
                is_imputed=False))
    return records, errors


def validate_task3_daily_history(snapshot, slot, policy):
    """The v9 handoff requires 21 reviewed trading dates through yesterday."""
    calendar = load_calendar(version=policy.calendar_version)
    current = slot.trade_date
    expected = []
    for _ in range(21):
        current = previous_trading_day(current, calendar)
        expected.append(current.isoformat())
    observed = {r.trade_date for r in snapshot.records if r.kind == 'daily_references'
                and r.symbol == slot.symbol
                and (r.source, r.reference_kind) in {('mt5_1m_derived', 'mt5_1m_derived_ohlcv'),
                                                     (MERGED_DAILY_SOURCE, MERGED_DAILY_KIND)}}
    missing = sorted(set(expected) - observed)
    if missing:
        raise SnapshotError('task3_mt5_derived_daily_missing_or_d1_mismatch:' + ','.join(missing))


def validate_wait_freshness(snapshot, slot, policy):
    """Require the expected target session; adapters own their training gap policy."""
    if slot.round == 'morning':
        calendar = load_calendar(version=policy.calendar_version)
        day = previous_trading_day(slot.trade_date, calendar)
        expected_end = datetime.combine(day, time(16, 30), tzinfo=THAI)
    else:
        day = slot.trade_date
        expected_end = slot.event_cutoff_at
    matches = [r for r in snapshot.records if r.kind == 'bars' and r.symbol == slot.symbol
               and r.source in MEMBER_SOURCES
               and r.trade_date == day.isoformat()
               and r.complete]
    session_start = datetime.combine(day, time(14) if slot.round == 'morning' else time(10), tzinfo=THAI)
    if not any(session_start < r.event_end <= expected_end for r in matches):
        raise SnapshotError('target_final_expected_m1_unobserved:bar_open=' +
                            (expected_end - timedelta(minutes=1)).isoformat() +
                            ':bar_end=' + expected_end.isoformat())
    if expected_end not in {r.event_end for r in matches}:
        return 'final_m1_missing:adapter_training_gap_policy_applies:' + expected_end.isoformat()


def _input_diagnostics(snapshot, requirements, slot, *, accepted_sources=None, policy=None):
    """Explain the release contract from the exact records in this snapshot."""
    accepted_sources = accepted_sources if isinstance(accepted_sources, dict) else {}
    diagnostics = []
    for requirement in requirements:
        # The merged contract stores each bar under its real member source.
        from ..market_data.source_merge import MERGED_SOURCE, MEMBER_SOURCES
        sources = ({requirement.source} | MEMBER_SOURCES if requirement.source == MERGED_SOURCE
                   else {requirement.source})
        for symbol in requirement.symbols:
            rows = [record for record in snapshot.records
                    if record.kind == requirement.kind and record.source in sources
                    and record.symbol == symbol and record.interval == requirement.interval
                    and record.session in requirement.sessions
                    and (requirement.reference_kind is None
                         or record.reference_kind == requirement.reference_kind)]
            rows.sort(key=lambda record: (record.event_end, record.received_at, record.revision_no))
            count = len(rows)
            imputed = sum(record.is_imputed for record in rows)
            degraded = sum(record.quality != 'healthy' for record in rows)
            unaccepted = sum(record.quality != 'healthy' and
                             not (record.quality == 'degraded' and
                                  accepted_sources.get(record.source) == 'degraded') for record in rows)
            session_coverage = None
            if requirement.kind == 'bars' and slot.round == 'afternoon' and requirement.interval == '1m':
                session_start = datetime.combine(slot.trade_date, time(10), tzinfo=THAI)
                session_end = min(snapshot.event_cutoff_at,
                                  datetime.combine(slot.trade_date, time(12, 30), tzinfo=THAI))
                expected = max(0, int((session_end-session_start).total_seconds() // 60))
                session_rows = [record for record in rows if record.trade_date == slot.trade_date.isoformat()
                                and session_start < record.event_end <= session_end and not record.is_imputed]
                observed = len(session_rows)
                session_coverage = {'start':session_start.isoformat(),'end':session_end.isoformat(),
                    'observed_bars':observed,'expected_bars_by_minute_grid':expected,
                    'missing_bars':max(0,expected-observed),
                    'coverage_percent':round(observed/expected*100,1) if expected else None}
            if count < requirement.min_records:
                status = 'PARTIAL' if requirement.optional and count else 'MISSING'
                if requirement.optional and not count:
                    status = 'PARTIAL'
            elif imputed:
                status = 'FALLBACK'
            elif unaccepted or (session_coverage and session_coverage['missing_bars']):
                status = 'PARTIAL'
            else:
                status = 'READY'
            if (requirement.kind == 'bars' and slot.round == 'afternoon' and count
                    and not any(record.trade_date == slot.trade_date.isoformat() for record in rows)):
                status = 'STALE'
            freshness_reason = None
            if rows and requirement.kind == 'daily_references' and requirement.source == 'yahoo_finance':
                # A row count and cutoff do not establish the latest expected market session.
                freshness_reason = 'external_market_freshness_unverified'
                if status == 'READY':
                    status = 'PARTIAL'
            elif (rows and requirement.kind == 'daily_references' and
                  requirement.source in DERIVED_DAILY_SOURCES):
                if policy is None:
                    freshness_reason = 'daily_freshness_unverified'
                    if status == 'READY':
                        status = 'PARTIAL'
                else:
                    expected_day = previous_trading_day(slot.trade_date,
                        load_calendar(version=policy.calendar_version))
                    if max(date.fromisoformat(record.trade_date) for record in rows) < expected_day:
                        status, freshness_reason = 'STALE', 'previous_set_session_missing'
            latest = rows[-1] if rows else None
            diagnostics.append({
                'kind': requirement.kind, 'source': requirement.source, 'symbol': symbol,
                'interval': requirement.interval, 'fields': list(requirement.fields),
                'sessions': list(requirement.sessions), 'lookback_days': requirement.lookback_days,
                'min_records': requirement.min_records, 'observed_records': count,
                'missing_records_to_minimum': max(0, requirement.min_records - count),
                'optional': requirement.optional, 'status': status,
                'imputed_records': imputed, 'degraded_records': degraded,
                'unaccepted_quality_records': unaccepted,
                'source_accepted': True if accepted_sources.get(requirement.source) == 'degraded' else None,
                'freshness_reason': freshness_reason,
                'session_coverage':session_coverage,
                'latest_event': latest.event_end.isoformat() if latest else None,
                'latest_receipt': latest.received_at.isoformat() if latest else None,
                'latest_revision': latest.revision_id if latest else None,
            })
    return diagnostics


def preflight(provider, round_name, day, now, *, registry=None, policy=None,
              enforce_deadline=False, historical_replay=False, task=None, symbol=None,
              input_policy='ROUND_AS_OF', readiness_only=False):
    if input_policy not in {'ROUND_AS_OF', 'LATEST_AVAILABLE'}:
        raise ValueError('invalid_input_policy')
    if historical_replay:
        input_policy = 'HISTORICAL_REPLAY'
    policy = policy or load_round_policy()
    source_policy = load_source_policy()
    registry = registry or configure_registry(build_batch_e_registry(policy), policy, source_policy, trade_date=day)
    accepted_sources = source_policy.get('local_preview_accepted_sources', {})
    slots = [s for s in round_slots_for_date(day, policy=policy)
             if (round_name == 'both' or s.round == round_name)
             and (task is None or s.task == task) and (symbol is None or s.symbol == symbol)]
    results = []
    for slot in slots:
        result = {'contract_version': slot.contract_version, 'trade_date': slot.trade_date.isoformat(),
                  'task': slot.task, 'symbol': slot.symbol, 'round': slot.round, 'freshness': 'BLOCKED',
                  'mode': input_policy, 'input_policy': input_policy,
                  'snapshot': 'BLOCKED', 'adapter': 'BLOCKED', 'inference': 'BLOCKED', 'execution_started_at': datetime.now(THAI).isoformat()}
        slot_started = sleep_clock.monotonic()
        progress('slot_started', task=slot.task, symbol=slot.symbol, round=slot.round)
        if not historical_replay and now < slot.event_cutoff_at:
            result['session_in_progress'] = True
        try:
            if enforce_deadline and datetime.now(THAI) >= slot.deadline_at:
                raise ValueError('deadline_expired')
            ready = registry.resolve(slot, policy)
            if ready.release is None or ready.state.value != 'READY':
                raise ValueError('release_not_ready')
            if isinstance(provider, LocalProvider) and slot.task == 'task3':
                release = replace(ready.release,
                    inputs=(*ready.release.inputs, *_local_xd_evidence_requirements(slot.symbol)))
                ready = replace(ready, release=release)
            result['release_id'] = ready.release.release_id
            result['required_inputs'] = [asdict(requirement) for requirement in ready.release.inputs]
            latest_receipts = input_policy == 'LATEST_AVAILABLE'
            event_cutoff = (min(now, datetime.combine(slot.trade_date, time.max, tzinfo=THAI))
                            if latest_receipts else min(now, slot.event_cutoff_at))
            # Team policy (2026-12-11): Yahoo arrives ~30 min late, so the
            # receipt cutoff is the click time. The event cutoff still bounds
            # the snapshot, so no bar that happened after the round is used.
            receipt_cutoff = now
            snap = build_snapshot(provider, slot, ready.release.inputs,
                event_cutoff_at=event_cutoff,
                receipt_cutoff_at=receipt_cutoff,
                historical_replay=historical_replay, exploratory_latest=latest_receipts)
            sources = {}
            for record in snap.records:
                item = sources.setdefault(record.source, {'count': 0, 'latest_event': record.event_end,
                    'latest_receipt': record.received_at, 'latest_ingestion': record.ingested_at,
                    'qualities': set(), 'symbols': {}})
                item['count'] += 1
                item['latest_event'] = max(item['latest_event'], record.event_end)
                item['latest_receipt'] = max(item['latest_receipt'], record.received_at)
                item['latest_ingestion'] = max(item['latest_ingestion'], record.ingested_at)
                item['qualities'].add(record.quality)
                symbol = item['symbols'].setdefault(record.symbol, {'count': 0,
                    'latest_trade_date': record.trade_date, 'latest_event': record.event_end,
                    'latest_receipt': record.received_at})
                symbol['count'] += 1
                symbol['latest_trade_date'] = max(symbol['latest_trade_date'], record.trade_date)
                symbol['latest_event'] = max(symbol['latest_event'], record.event_end)
                symbol['latest_receipt'] = max(symbol['latest_receipt'], record.received_at)
            diagnostics = _input_diagnostics(snap, ready.release.inputs, slot,
                accepted_sources=accepted_sources, policy=policy)
            result.update(snapshot='PASS', records=len(snap.records), snapshot_id=snap.snapshot_id,
                input_quality='DEGRADED' if any(item['status'] != 'READY' for item in diagnostics) else 'HEALTHY',
                verified_live_eligible=False,
                source_provenance={name: {**value, 'qualities': sorted(value['qualities'])}
                                   for name, value in sources.items()},
                input_diagnostics=diagnostics)
            gap_warning = validate_wait_freshness(snap, slot, policy)
            if gap_warning:
                result.update(warning=gap_warning, input_quality='DEGRADED')
            late = [r.received_at for r in snap.records if r.kind == 'bars' and r.received_at > slot.receipt_cutoff_at]
            if late and not historical_replay:
                result['late_receipt'] = max(late).isoformat()
            result['freshness'] = 'PASS'
            if slot.task == 'task3':
                validate_task3_daily_history(snap, slot, policy)
            prepared = ready.adapter.prepare(snap, ready.release)
            result['adapter'] = 'PASS'
            # The model receives its contract decision timestamp; the actual
            # execution clock is recorded separately above. Event/receipt
            # cutoffs still bound the snapshot, so a late run cannot see future bars.
            inference_slot = replace(slot, receipt_cutoff_at=receipt_cutoff)
            temporal_classification = ('RETROSPECTIVE' if input_policy == 'HISTORICAL_REPLAY'
                else 'EARLY_EXPLORATORY' if input_policy == 'LATEST_AVAILABLE' and now < slot.event_cutoff_at
                else 'RETROSPECTIVE' if input_policy == 'LATEST_AVAILABLE' and now >= slot.deadline_at
                else 'LATE_EXPLORATORY' if input_policy == 'LATEST_AVAILABLE'
                else 'PRELIMINARY' if now < slot.event_cutoff_at
                else 'LATE_ROUND_AS_OF' if now >= slot.deadline_at else 'ROUND_AS_OF')
            result.update(input_event_cutoff_at=event_cutoff.isoformat(),
                          input_receipt_cutoff_at=receipt_cutoff.isoformat(),
                          temporal_classification=temporal_classification)
            if readiness_only:
                if (slot.task == 'task2' and slot.round == 'morning' and isinstance(prepared, dict)
                        and hasattr(prepared.get('module'), 'decision_times')):
                    prepared['module'].decision_times(prepared['manifest'], prepared['day'], 'morning',
                                                       inference_slot.inference_start_at.isoformat())
                result['inference'] = 'NOT_RUN'
                result['readiness'] = 'DEGRADED' if result.get('input_quality') == 'DEGRADED' else 'GOOD'
                result['execution_finished_at'] = datetime.now(THAI).isoformat()
                _progress_finished(result, slot_started)
                results.append(result)
                continue
            output = ready.adapter.predict(prepared, inference_slot)
            if getattr(output, 'input_warning', None):
                result['input_quality'] = 'DEGRADED'
                result['warning'] = '; '.join(filter(None, [result.get('warning'), output.input_warning]))
            if enforce_deadline and datetime.now(THAI) >= slot.deadline_at:
                raise ValueError('inference_finished_after_deadline')
            result.update(inference='PASS', output=asdict(output))
        except Exception as error:
            result['reason'] = str(error)
        result['execution_finished_at'] = datetime.now(THAI).isoformat()
        _progress_finished(result, slot_started)
        results.append(result)
    return results


def _progress_finished(result, started):
    output = result.get('output') or {}
    progress('slot_finished', task=result['task'], symbol=result['symbol'], round=result['round'],
             inference=result['inference'], seconds=round(sleep_clock.monotonic() - started, 2),
             reason=result.get('reason'), warning=result.get('warning'),
             output={key: output[key] for key in ('label', 'probability_up', 'predicted_close') if key in output})


def verify_isolated_outbox(results):
    """Exercise durable queue/reopen only; preview envelopes cannot be LIVE RPCs."""
    successful = [r for r in results if r['inference'] == 'PASS']
    if not successful:
        return {'status': 'BLOCKED', 'reason': 'no_preview_inference'}
    with tempfile.TemporaryDirectory(prefix='cn340-preview-outbox-') as folder:
        box = DurablePredictionOutbox(folder, verify=False)
        for row in successful:
            identity = tuple(row[k] for k in ('contract_version', 'trade_date', 'symbol', 'task', 'round'))
            issued = datetime.now(UTC).isoformat()
            request = {'request_key': str(uuid4()), 'attempt_id': str(uuid4()),
                       'slot': {k: row[k] for k in ('contract_version', 'trade_date', 'symbol', 'task', 'round')},
                       'attempt': {'issued_at': issued, 'execution_mode': 'DRY_RUN',
                                   'release_id': row['release_id'], 'snapshot_id': row['snapshot_id'],
                                   'preview_output': row['output']}}
            box.enqueue(identity, request, queued_at=issued)
        recovered = DurablePredictionOutbox(folder, verify=False).pending()
        if len(recovered) != len(successful) or any(r['attempt']['execution_mode'] != 'DRY_RUN' for r in recovered):
            raise RuntimeError('isolated_outbox_reopen_mismatch')
    return {'status': 'PASS_ISOLATED', 'records': len(successful), 'production_writes': False}


def select_round(now, policy=None):
    """Select today's next unexpired round; never advance the trade date."""
    policy = policy or load_round_policy()
    if now.tzinfo is None:
        raise ValueError('clock must be timezone-aware')
    slots = round_slots_for_date(now.astimezone(THAI).date(), policy=policy)
    for name in ('morning', 'afternoon'):
        slot = next((s for s in slots if s.round == name), None)
        if slot and now < slot.deadline_at:
            return name
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', default='preview', choices=('preview', 'dry-run', 'production'),
                        help='preview inference, isolated outbox dry-run, or guarded canonical LIVE write')
    parser.add_argument('--authorize-production', action='store_true',
                        help='explicitly opt into the separately approved production write path')
    parser.add_argument('--round', default='auto', choices=('auto', 'morning', 'afternoon', 'both'))
    parser.add_argument('--date', type=date.fromisoformat, default=datetime.now(THAI).date(),
                        help='preview date; future previews do not prove on-time readiness')
    parser.add_argument('--windows-python', default=os.environ.get('CN340_MT5_WINDOWS_PYTHON',
        str(Path.home() / 'Library/Application Support/CN340/mt5-python/python.exe')))
    parser.add_argument('--set-python', default=os.environ.get('CN340_SET_PYTHON', str(ROOT / '.venv-collector/bin/python')))
    parser.add_argument('--wait', action='store_true', help='read-only: wait for today’s cutoff and inference window')
    parser.add_argument('--historical-dataset', help='read-only comparison using one pinned imported Pi dataset')
    parser.add_argument('--persist-mt5', action='store_true',
                        help='incremental Pi fetch, persist and read back using CN340_LOCAL_SUPABASE_* only')
    parser.add_argument('--outcomes-check', action='store_true', help='inspect candidate outcome evidence without approval or writes')
    parser.add_argument('--fetch-only', action='store_true', help='return after verified local MT5 persistence; do not run inference')
    parser.add_argument('--outcomes-apply', action='store_true', help='write finalized outcomes only with the separate outcome authorization guard')
    parser.add_argument('--outcomes-reconcile', action='store_true', help='retry the ten most recent completed sessions that have predictions but no final outcome')
    args = parser.parse_args(argv)
    if args.fetch_only and not args.persist_mt5:
        parser.error('--fetch-only requires --persist-mt5')
    now = datetime.now(THAI)
    if args.outcomes_reconcile:
        args.outcomes_check = True
    if args.outcomes_apply:
        args.outcomes_check = True
        if os.environ.get('CN340_OUTCOME_WRITE_AUTHORIZED') != 'YES':
            parser.error('--outcomes-apply requires the separate CN340_OUTCOME_WRITE_AUTHORIZED=YES approval guard')
        if args.mode != 'preview' or args.wait or args.historical_dataset:
            parser.error('outcome collection uses --outcomes-apply, not prediction production mode or replay')
    if args.authorize_production and args.mode != 'production':
        parser.error('--authorize-production applies only with --mode production')
    if args.persist_mt5 and (args.mode == 'production' or args.historical_dataset or args.outcomes_check):
        parser.error('--persist-mt5 is an isolated preview/replay path; production, pinned history, and outcomes are excluded')
    if args.mode == 'production':
        if not args.authorize_production or os.environ.get('CN340_LOCAL_PRODUCTION_AUTHORIZED') != 'YES':
            parser.error('production requires --authorize-production and CN340_LOCAL_PRODUCTION_AUTHORIZED=YES')
        if not args.wait or args.date != now.date() or args.historical_dataset or args.outcomes_check:
            parser.error('production requires --wait, today’s date, live MT5 inputs, and prediction mode')
    if args.outcomes_check and args.round == 'auto':
        args.round = 'both'
    if args.round == 'auto':
        if args.date != now.date():
            parser.error('auto round requires today’s actual date')
        args.round = select_round(now)
        if args.round is None:
            emit({'stage': 'SCHEDULE', 'status': 'BLOCKED', 'reason': 'no_remaining_round_today'})
            return 1
    if args.wait and (args.date != now.date() or args.round == 'both' or args.historical_dataset or args.outcomes_check):
        parser.error('wait requires one round on today’s actual date')
    try:
        emit({'stage': 'RUN', 'mode': args.mode.upper(), 'log_path': str(start_log()),
              'production_persistence': 'NOT_TESTED'})
        slot = next((s for s in round_slots_for_date(args.date) if s.round == args.round), None)
        if args.wait and (slot is None or now >= slot.receipt_cutoff_at):
            raise ValueError('start_before_receipt_cutoff_required')
        local_store = None
        m1_from_epoch = d1_from_epoch = None
        if args.persist_mt5:
            local_url = os.environ.get('CN340_LOCAL_SUPABASE_URL', '')
            local_key = os.environ.get('CN340_LOCAL_SUPABASE_SERVICE_ROLE_KEY', '')
            ensure_isolated_database(local_url)
            if not local_key:
                raise ValueError('CN340_LOCAL_SUPABASE_SERVICE_ROLE_KEY is required')
            from ..market_data.supabase_storage import SupabaseStorage
            local_store = SupabaseStorage(local_url, local_key)
            m1_marks = [mt5_epoch_watermark(local_store.latest_pi_mt5_timestamp(symbol, '1m'))
                        for symbol in MT5_SYMBOLS]
            d1_marks = [mt5_epoch_watermark(local_store.latest_pi_mt5_timestamp(symbol, '1d'))
                        for symbol in ('ADVANC', 'KBANK')]
            # Re-read a small overlap so broker corrections and the live edge are captured.
            m1_from_epoch = min(m1_marks) - 3 * 86400 if all(m1_marks) else None
            d1_from_epoch = min(d1_marks) - 7 * 86400 if all(d1_marks) else None
            emit({'stage': 'MT5_WATERMARK', 'status': 'PASS', 'm1_incremental': m1_from_epoch is not None,
                  'd1_incremental': d1_from_epoch is not None, 'database': 'loopback_isolated'})
        bars, mt5_d1 = fetch_mt5_with_retry(args.windows_python,
            cutoff=slot.receipt_cutoff_at if args.wait else None,
            include_outcome_sessions=args.outcomes_check, return_daily=True,
            m1_from_epoch=m1_from_epoch, d1_from_epoch=d1_from_epoch)
        emit({'stage': 'DATA_FETCH_VALIDATION', 'status': 'PASS', 'bars': len(bars),
              'symbols': sorted({r['symbol'] for r in bars}), 'source': 'pi_securities_mt5',
              'account_mode': 'DEMO', 'clock_mode': 'broker-wall-bangkok'})
        fresh_daily = ()
        if args.outcomes_check:
            try:
                outcome_days = outcome_reconciliation_dates(datetime.now(THAI)) if args.outcomes_reconcile else (args.date,)
                fresh_daily, daily_errors = fetch_set_daily(args.set_python, through_date=max(outcome_days))
                emit({'stage': 'OFFICIAL_DAILY_FETCH', 'status': 'PASS' if fresh_daily and not daily_errors else 'PARTIAL',
                      'records': len(fresh_daily), 'failed_chunks': daily_errors})
            except Exception as error:
                emit({'stage': 'OFFICIAL_DAILY_FETCH', 'status': 'BLOCKED', 'reason': type(error).__name__,
                      'fallback': 'existing database, independently validated'})
        else:
            emit({'stage': 'OFFICIAL_DAILY_FETCH', 'status': 'NOT_REQUIRED_FOR_PREDICTION'})
        if local_store is not None:
            fetch_id, payload = pi_fetch_storage_rows(bars, mt5_d1)
            save_pi_fetch_artifact(fetch_id, payload)
            written = local_store.insert_pi_mt5_fetch(fetch_id, payload)
            first_day = min(row['trade_date'] for row in payload)
            last_day = max(row['trade_date'] for row in payload)
            readback = local_store.read_pi_mt5_fetch(fetch_id, MT5_SYMBOLS, first_day, last_day)
            def identity(row):
                timestamp = datetime.fromisoformat(row['timestamp'].replace('Z', '+00:00'))
                return row['symbol'], row['interval'], timestamp.astimezone(UTC)
            expected = {identity(r): r for r in payload}
            observed = {identity(r): r for r in readback}
            if expected.keys() != observed.keys():
                raise RuntimeError('Pi MT5 isolated readback key mismatch')
            for key, source_row in expected.items():
                stored = observed[key]
                for field in ('dataset_id', 'raw_sha256', 'session'):
                    if str(stored[field]) != str(source_row[field]):
                        raise RuntimeError('Pi MT5 isolated readback provenance mismatch: ' + field)
                if str(stored['trade_date'])[:10] != source_row['trade_date']:
                    raise RuntimeError('Pi MT5 isolated readback provenance mismatch: trade_date')
                stored_receipt = datetime.fromisoformat(stored['received_at'].replace('Z', '+00:00'))
                source_receipt = datetime.fromisoformat(source_row['received_at'].replace('Z', '+00:00'))
                if abs((stored_receipt.astimezone(UTC) - source_receipt.astimezone(UTC)).total_seconds()) > 0.001:
                    raise RuntimeError('Pi MT5 isolated readback provenance mismatch: received_at')
                for field in ('open', 'high', 'low', 'close', 'volume', 'tick_volume', 'spread'):
                    if float(stored[field]) != float(source_row[field]):
                        raise RuntimeError('Pi MT5 isolated readback value mismatch: ' + field)
            if args.fetch_only:
                # The fetch-only caller needs exact verification of this batch.
                # Loading the full 120-day history here can exceed its 180s
                # request timeout even though the newly fetched rows are saved.
                emit({'stage': 'MT5_PERSIST_READBACK', 'status': 'PASS', 'fetch_id': fetch_id,
                      'submitted_rows': written, 'readback_rows': len(readback),
                      'database': 'loopback_isolated'})
                return 0
            persisted_records, persisted_d1 = mt5_records_from_storage(local_store, now=datetime.now(UTC))
            if not persisted_records:
                raise RuntimeError('Pi MT5 persisted history readback is empty')
            bars, mt5_d1 = persisted_records, persisted_d1
            emit({'stage': 'MT5_PERSIST_READBACK', 'status': 'PASS', 'fetch_id': fetch_id,
                  'submitted_rows': written, 'readback_rows': len(readback),
                  'persisted_m1_rows': len(bars), 'persisted_d1_rows': len(mt5_d1),
                  'm1_d1_crosscheck_days': len(derive_mt5_daily(bars, mt5_d1)),
                  'database': 'loopback_isolated'})
        if args.outcomes_check:
            from .round_outcome_preview import preview_outcomes
            verified_daily = derive_mt5_daily(bars, mt5_d1)
            results = []
            for outcome_day in outcome_days:
                results.extend(preview_outcomes(bars, fresh_daily, outcome_day, datetime.now(THAI),
                    d1_crosschecked_daily=verified_daily))
            results = [row for row in results if args.round == 'both' or row['round'] == args.round]
            store = None
            if args.outcomes_reconcile:
                from .dispatch import storage as open_storage
                store = open_storage()
                start_day, end_day = min(outcome_days).isoformat(), max(outcome_days).isoformat()
                attempts = store.complete_prediction_round_read(store.prediction_round_attempts,
                    identity=lambda row: (row.get('contract_version'), row.get('trade_date'), row.get('symbol'), row.get('task'), row.get('round')),
                    trade_from=start_day, trade_to=end_day)
                outcomes = store.complete_prediction_round_read(store.prediction_round_outcomes,
                    identity=lambda row: (row.get('contract_version'), row.get('trade_date'), row.get('symbol'), row.get('task'), row.get('round')),
                    trade_from=start_day, trade_to=end_day)
                attempted = {(row.get('contract_version'), row.get('trade_date'), row.get('symbol'), row.get('task'), row.get('round'))
                             for row in attempts}
                existing = {(row.get('contract_version'), row.get('trade_date'), row.get('symbol'), row.get('task'), row.get('round'))
                            for row in outcomes}
                results = [row for row in results if
                    tuple(row.get(key) for key in ('contract_version', 'trade_date', 'symbol', 'task', 'round')) in attempted and
                    tuple(row.get(key) for key in ('contract_version', 'trade_date', 'symbol', 'task', 'round')) not in existing]
            for row in results:
                emit({'stage': 'OUTCOME_PREVIEW', **row})
            ready = sum(row['status'] == 'READY' for row in results)
            persistence = 'NOT_TESTED'
            if args.outcomes_apply and ready:
                from .dispatch import execution_owner, storage as open_storage
                from .round_outcome_preview import write_outcomes_with_readback
                store = store or open_storage()
                with execution_owner(global_storage=store):
                    writes = write_outcomes_with_readback(store, [row for row in results if row['status'] == 'READY'])
                for item in writes:
                    emit({'stage': 'OUTCOME_WRITE', **item})
                persistence = 'PASS' if all(row.get('readback') == 'PASS' for row in writes) else 'PARTIAL_FAILURE'
            emit({'stage': 'OUTCOME_SUMMARY', 'status': 'PASS_CANDIDATE' if ready else 'BLOCKED',
                  'ready_candidates': ready, 'total_slots': len(results),
                  'canonical_writes': args.outcomes_apply and ready > 0,
                  'database_readback': persistence,
                  'production_persistence': 'NOT_TESTED'})
            return 0 if (ready or args.outcomes_reconcile) and (not args.outcomes_apply or persistence == 'PASS') else 1
        warm_models()
        if args.wait:
            while datetime.now(THAI) < slot.receipt_cutoff_at:
                remaining = (slot.receipt_cutoff_at - datetime.now(THAI)).total_seconds()
                if remaining <= 15:
                    sleep_clock.sleep(max(0, remaining))
                    break
                sleep_clock.sleep(min(60, max(0, remaining - 15)))
                if datetime.now(THAI) >= slot.receipt_cutoff_at:
                    break
                try:
                    candidate, candidate_d1 = fetch_mt5(args.windows_python,
                        timeout=max(1, min(120, int(remaining))), return_daily=True)
                    if datetime.now(THAI) < slot.receipt_cutoff_at:
                        bars = candidate
                        mt5_d1 = candidate_d1
                        emit({'stage': 'MT5_REFRESH', 'status': 'PASS', 'bars': len(bars)})
                except Exception as error:
                    emit({'stage': 'MT5_REFRESH', 'status': 'RETRY', 'reason': type(error).__name__})
            remaining = (slot.inference_start_at - datetime.now(THAI)).total_seconds()
            if remaining > 0:
                sleep_clock.sleep(remaining)
            if datetime.now(THAI) >= slot.deadline_at:
                raise ValueError('deadline_expired_before_inference')
        # Local rehearsal must continue against the same loopback store used for
        # MT5 persistence; consulting hosted project credentials here can block
        # the preflight after a successful local readback.
        store = local_store if args.persist_mt5 else storage(args.historical_dataset)
        if args.historical_dataset:
            emit({'stage': 'BAR_SELECTION', 'status': 'HISTORICAL_DATASET_ONLY',
                  'dataset_id': args.historical_dataset, 'live_mt5_used_for_snapshot': False})
        provider = LocalProvider(bars, store, fresh_daily, mt5_d1=mt5_d1,
            historical_bars=store if args.historical_dataset else None)
        if args.mode == 'production':
            from .dispatch import dispatch_slots, execution_owner
            from ..prediction.durable_outbox import DurablePredictionOutbox, configured_outbox_path
            policy = load_round_policy()
            registry = configure_registry(build_batch_e_registry(policy), policy,
                load_source_policy(), trade_date=args.date)
            slots = [s for s in round_slots_for_date(args.date, policy=policy) if s.round == args.round]
            directory = configured_outbox_path()
            outbox = DurablePredictionOutbox(directory)
            with execution_owner(directory, global_storage=store):
                rows = dispatch_slots(slots, registry=registry, provider_factory=lambda: provider,
                    outbox=outbox, execution_mode='LIVE', now=datetime.now(THAI))
            for row in rows:
                emit({'stage': 'LIVE_SLOT', **row})
            return 0 if rows and all(row.get('result_availability') == 'PERSISTED_ON_TIME' for row in rows) else 1
        results = preflight(provider, args.round, args.date, datetime.now(THAI), enforce_deadline=args.wait,
                            historical_replay=bool(args.historical_dataset))
        for row in results:
            emit(row)
        outbox_result = verify_isolated_outbox(results) if args.mode == 'dry-run' else {'status': 'SKIPPED_PREVIEW'}
        if args.mode == 'dry-run':
            emit({'stage': 'LOCAL_OUTBOX', **outbox_result})
        emit({'stage': 'SUMMARY', 'slots': len(results),
              'inference_passed': sum(r['inference'] == 'PASS' for r in results),
              'quarantined_daily_reads': provider.quarantined_daily,
              'local_outbox': outbox_result['status'], 'production_persistence': 'NOT_TESTED', 'live_on_time': False})
        expected = 8 if args.round == 'both' else 4
        return 0 if len(results) == expected and all(r['inference'] == 'PASS' for r in results) else 1
    except Exception as error:
        emit({'stage': 'PREFLIGHT', 'status': 'BLOCKED', 'reason': str(error),
              'production_persistence': 'NOT_TESTED'})
        for slot in round_slots_for_date(args.date):
            if args.round == 'both' or slot.round == args.round:
                emit({'task': slot.task, 'symbol': slot.symbol, 'round': slot.round,
                      'mode': 'READ_ONLY_PREVIEW', 'snapshot': 'BLOCKED', 'adapter': 'BLOCKED',
                      'inference': 'BLOCKED', 'reason': 'preflight_dependency_failed'})
        return 1


if __name__ == '__main__':
    sys.exit(main())
