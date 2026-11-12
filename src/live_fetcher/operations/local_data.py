"""Repeatable M1/M2 local database lifecycle and persisted-input acceptance."""
from __future__ import annotations

import argparse
import base64
from datetime import UTC, date, datetime
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from ..market_data.supabase_storage import SupabaseStorage
from . import local_fallback as pipeline
from .dispatch import storage as external_storage

DB = 'cn340-m2-durable-db'
REST = 'cn340-m2-durable-rest'
LOCAL_URL = 'http://127.0.0.1:55441'


def docker(*args):
    result = subprocess.run(['docker', *args], capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise RuntimeError('local Docker command failed: ' + args[0])
    return result.stdout.strip()


def local_storage():
    url = os.environ.get('CN340_LOCAL_SUPABASE_URL', LOCAL_URL)
    pipeline.ensure_isolated_database(url)
    key = os.environ.get('CN340_LOCAL_SUPABASE_SERVICE_ROLE_KEY')
    if key and os.environ.get('CN340_LOCAL_WORKBENCH') != '1':
        return SupabaseStorage(url, key, mt5_volume_unit='shares')
    env = json.loads(docker('inspect', '--format', '{{json .Config.Env}}', REST))
    secret = next(value.partition('=')[2] for value in env if value.startswith('PGRST_JWT_SECRET='))

    def sign():
        encode = lambda obj: base64.urlsafe_b64encode(json.dumps(obj, separators=(',', ':')).encode()).rstrip(b'=')
        body = encode({'alg': 'HS256', 'typ': 'JWT'}) + b'.' + encode(
            {'role': 'service_role', 'exp': int(time.time()) + 3600})
        return (body + b'.' + base64.urlsafe_b64encode(
            hmac.new(secret.encode(), body, hashlib.sha256).digest()).rstrip(b'=')).decode()

    return SupabaseStorage(url, sign, mt5_volume_unit='shares')


def lifecycle(action):
    if action == 'restart':
        docker('stop', REST, DB)
    docker('start', DB)
    for _ in range(30):
        try:
            docker('exec', DB, 'pg_isready', '-U', 'postgres')
            break
        except RuntimeError:
            time.sleep(1)
    else:
        raise RuntimeError('local PostgreSQL did not become ready')
    docker('start', REST)
    local = local_storage()
    for _ in range(30):
        try:
            local.latest_pi_mt5_timestamp('ADVANC', '1m')
            return
        except RuntimeError:
            time.sleep(1)
    raise RuntimeError('local Data API did not become ready; run the serve command in another terminal')


class PrefixProxy(BaseHTTPRequestHandler):
    """Provide Supabase's /rest/v1 prefix over the existing local PostgREST."""
    def forward(self):
        if not self.path.startswith('/rest/v1/'):
            self.send_error(404)
            return
        body = self.rfile.read(int(self.headers.get('Content-Length', '0'))) if self.command == 'POST' else None
        headers = {key: value for key, value in self.headers.items()
                   if key.lower() in {'authorization', 'apikey', 'accept', 'content-type', 'prefer'}}
        request = Request('http://127.0.0.1:55440' + self.path[len('/rest/v1'):],
                          data=body, headers=headers, method=self.command)
        try:
            try:
                response = urlopen(request, timeout=30)
            except HTTPError as error:
                response = error
            with response:
                data = response.read()
                self.send_response(response.status)
                for key in ('Content-Type', 'Content-Range', 'Preference-Applied'):
                    if response.headers.get(key):
                        self.send_header(key, response.headers[key])
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        except OSError:
            self.send_error(502, 'local PostgREST unavailable')

    do_GET = forward
    do_POST = forward

    def log_message(self, *_):
        pass


def preview(day, round_name, *, historical_replay=False, task=None, symbol=None,
            input_policy='ROUND_AS_OF', readiness_only=False, as_of=None):
    storage_started = time.monotonic()
    pipeline.emit({'stage': 'LOCAL_STORAGE_READ', 'status': 'RUNNING', 'database': 'loopback'})
    local = local_storage()
    storage_connected = time.monotonic()
    selected_tasks = [task] if task else None
    selected_symbols = [symbol] if symbol else None
    mt5_symbols = pipeline.required_mt5_symbols(day, round_name, selected_tasks, selected_symbols)
    pipeline.emit({'stage': 'MT5_HISTORY_READ', 'status': 'RUNNING',
                   'symbols': mt5_symbols, 'interval': '1m', 'lookback_days': 120})
    bars, d1 = pipeline.mt5_records_from_storage(local, now=datetime.now(UTC), symbols=mt5_symbols)
    history_read = time.monotonic()
    if not bars or not d1:
        raise RuntimeError('persisted Pi M1/D1 history is empty')
    class LocalYahooCache:
        base_url = local.base_url
        read_daily_references = SupabaseStorage.read_daily_references

        def yahoo_external_daily_rows(self, selected, first, last):
            from .workbench import local_yahoo_rows
            return local_yahoo_rows(selected, first, last)

    external = LocalYahooCache()
    provider = pipeline.LocalProvider(bars, external, mt5_d1=d1)
    pipeline.emit({'stage': 'PERSISTED_INPUTS', 'pi_storage': local.base_url,
                   'external_storage': external.base_url, 'external_source': 'yahoo_finance',
                   'm1_rows': len(bars), 'd1_rows': len(d1), 'network_fetch': False,
                   'mt5_symbols': mt5_symbols,
                   'storage_connect_seconds': round(storage_connected - storage_started, 3),
                   'mt5_history_read_seconds': round(history_read - storage_connected, 3),
                   'm1_d1_crosscheck_days': len(pipeline.derive_mt5_daily(bars, d1))})
    results = pipeline.preflight(provider, round_name, day, as_of or datetime.now(pipeline.THAI),
                                 historical_replay=historical_replay, task=task, symbol=symbol,
                                 input_policy=input_policy, readiness_only=readiness_only)
    for row in results:
        if not readiness_only or row.get('inference') != 'NOT_RUN':
            row['readiness'] = ('BLOCKED' if row['inference'] != 'PASS' else
                                'DEGRADED' if row.get('input_quality') == 'DEGRADED' else 'GOOD')
        pipeline.emit(row)
    # A readiness-only command succeeds when it produced diagnostics, even if
    # those diagnostics warn that inputs are degraded or incomplete.
    return 0 if results and (readiness_only or all(row['inference'] == 'PASS' for row in results)) else 1


def run_live_round(day, round_name, tasks, symbols, *, on_slot=None, defer_delivery=False):
    """Run only today's selected LIVE slots through the accepted durable runtime."""
    from ..prediction.batch_e_adapters import build_batch_e_registry
    from ..prediction.durable_outbox import DurablePredictionOutbox, configured_outbox_path
    from ..prediction.prediction_schedule import load_round_policy, round_slots_for_date
    from ..prediction.source_policy import configure_registry, load_source_policy
    from .dispatch import dispatch_slots, execution_owner

    policy = load_round_policy()
    now = datetime.now(pipeline.THAI)
    if now.date() != day:
        raise RuntimeError('LIVE execution is restricted to the current Thailand trade date')
    slots = tuple(slot for slot in round_slots_for_date(day, policy=policy)
                  if slot.round == round_name and slot.task in tasks and slot.symbol in symbols)
    expected = len(tasks) * len(symbols)
    if len(slots) != expected:
        raise RuntimeError('selected LIVE slots are unavailable in the accepted trading calendar')
    earliest = min(slot.inference_start_at for slot in slots)
    latest_deadline = min(slot.deadline_at for slot in slots)
    if now < max(slot.receipt_cutoff_at for slot in slots):
        raise RuntimeError('live_receipt_cutoff_not_reached')
    if now < earliest:
        raise RuntimeError('live_inference_window_not_open')
    if now >= latest_deadline:
        raise RuntimeError('live_delivery_deadline_expired')

    local = local_storage()
    mt5_symbols = pipeline.required_mt5_symbols(day, round_name, tasks, symbols)
    bars, d1 = pipeline.mt5_records_from_storage(local, now=datetime.now(UTC), symbols=mt5_symbols)
    if not bars or not d1:
        raise RuntimeError('persisted Pi M1/D1 history is empty')
    source_storage = external_storage()

    class WorkbenchYahooOverlay:
        def __getattr__(self, name):
            return getattr(source_storage, name)

        def yahoo_external_daily_rows(self, selected, first, last):
            remote = source_storage.yahoo_external_daily_rows(selected, first, last)
            from .workbench import local_yahoo_rows
            cached = local_yahoo_rows(selected, first, last)
            receipts = {(row['symbol'], row['trade_date'], row['retrieved_at']) for row in remote}
            return remote + [row for row in cached
                             if (row['symbol'], row['trade_date'], row['retrieved_at']) not in receipts]

        def read_daily_references(self, selected, date_range, received_by, *, source='set_web_daily'):
            return type(source_storage).read_daily_references(
                self, selected, date_range, received_by, source=source)

    provider = pipeline.LocalProvider(bars, WorkbenchYahooOverlay(), mt5_d1=d1)
    registry = configure_registry(build_batch_e_registry(policy), policy,
                                  load_source_policy(), trade_date=day)
    directory = configured_outbox_path()
    outbox = DurablePredictionOutbox(directory)
    owner = execution_owner(directory, global_storage=None if defer_delivery else source_storage)
    with owner:
        return dispatch_slots(slots, registry=registry, provider_factory=lambda: provider,
                              outbox=outbox, execution_mode='LIVE', on_slot=on_slot,
                              defer_delivery=defer_delivery)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('start', 'restart', 'status', 'serve', 'fetch', 'preview'))
    parser.add_argument('--date', type=date.fromisoformat, default=datetime.now(pipeline.THAI).date())
    parser.add_argument('--round', choices=('morning', 'afternoon', 'both'), default='both')
    parser.add_argument('--historical-replay', action='store_true')
    parser.add_argument('--input-policy', choices=('ROUND_AS_OF', 'LATEST_AVAILABLE'),
                        default='ROUND_AS_OF')
    parser.add_argument('--task', choices=('task2', 'task3'))
    parser.add_argument('--symbol', choices=('ADVANC', 'KBANK'))
    parser.add_argument('--readiness-only', action='store_true')
    parser.add_argument('--as-of', type=datetime.fromisoformat)
    args = parser.parse_args(argv)
    if args.historical_replay and args.action != 'preview':
        parser.error('--historical-replay applies only to persisted preview')
    if (args.task or args.symbol) and args.action != 'preview':
        parser.error('--task and --symbol apply only to persisted preview')
    try:
        if args.action in ('start', 'restart'):
            lifecycle(args.action)
            pipeline.emit({'stage': 'LOCAL_DATABASE', 'status': 'STARTED', 'volume': 'cn340-m2-durable-data'})
        elif args.action == 'serve':
            ThreadingHTTPServer(('127.0.0.1', 55441), PrefixProxy).serve_forever()
        elif args.action == 'status':
            local = local_storage()
            pipeline.emit({'stage': 'LOCAL_DATABASE', 'status': 'PASS', 'url': local.base_url,
                           'latest_advanc_m1': local.latest_pi_mt5_timestamp('ADVANC', '1m'),
                           'latest_advanc_d1': local.latest_pi_mt5_timestamp('ADVANC', '1d')})
        elif args.action == 'fetch':
            local = local_storage()
            os.environ['CN340_LOCAL_SUPABASE_URL'] = local.base_url.removesuffix('/rest/v1')
            os.environ['CN340_LOCAL_SUPABASE_SERVICE_ROLE_KEY'] = local.service_role_key
            return pipeline.main(['--persist-mt5', '--fetch-only', '--round', args.round, '--date', args.date.isoformat()])
        else:
            pipeline.emit({'stage': 'PERSISTED_PREVIEW_RUN', 'log_path': str(pipeline.start_log())})
            return preview(args.date, args.round, historical_replay=args.historical_replay,
                           task=args.task, symbol=args.symbol, input_policy=args.input_policy,
                           readiness_only=args.readiness_only, as_of=args.as_of)
        return 0
    except (RuntimeError, ValueError, OSError) as error:
        pipeline.emit({'stage': 'LOCAL_DATA_HANDOFF', 'status': 'BLOCKED', 'reason': str(error)})
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
