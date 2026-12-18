from dataclasses import asdict
from datetime import datetime, date
from threading import Event
from unittest.mock import Mock, patch

import pytest

from test_batch_e_adapters import _record, _snapshot
from test_two_round_runtime import (RoundStorage, Adapter, at, bar, requirement, release,
                                    registry_for, local_outbox, POLICY, DAY)
from src.live_fetcher.prediction.batch_e_adapters import Task2AfternoonAdapter, build_batch_e_registry
from src.live_fetcher.prediction.input_snapshot import RecordsInputProvider, build_snapshot
from src.live_fetcher.prediction.prediction_runner import run_round_batch, record_round_request
from src.live_fetcher.prediction.source_policy import configure_registry, compare_ohlc
from src.live_fetcher.prediction.prediction_schedule import round_slots_for_date
from src.live_fetcher.market_data.supabase_storage import SupabaseStorage, StorageError
from src.live_fetcher.operations.dispatch import dispatch_slots, execution_owner


def public_references():
    return [_record(symbol=s, kind="daily_references", source="yahoo_finance",
        reference_kind="yahoo_external_daily", session="external_daily", start="16:00", end="16:00",
        event_day=date(2026, 11, 6), fields={"open":100.,"high":101.,"low":99.,"close":100.})
        for s in ("^GSPC", "^IXIC")]


def test_task2_real_builder_accepts_prepared_timezone_columns_and_keeps_receipts():
    snap, slot = _snapshot([_record(), *public_references()])
    spec = build_batch_e_registry().resolve(slot, POLICY).release
    prepared = Task2AfternoonAdapter().prepare(snap, spec)
    frame = prepared['bars']
    assert str(frame.timestamp.dt.tz) == 'Asia/Bangkok'
    admitted = prepared['module'].admit_bars(frame, __import__('pandas').Timestamp(DAY),
        ['ADVANC'], __import__('pandas').Timestamp(slot.event_cutoff_at))
    assert len(admitted) == 1
    assert admitted.available_at.iloc[0] == snap.records[0].received_at


def test_pinned_task2_late_receipt_is_not_backdated():
    from dataclasses import replace
    rec = replace(_record(), received_at=at('12:45:00'), ingested_at=at('12:45:01'))
    snap, slot = _snapshot([rec, *public_references()])
    prepared = Task2AfternoonAdapter().prepare(snap, build_batch_e_registry().resolve(slot, POLICY).release)
    admitted = prepared['module'].admit_bars(prepared['bars'], __import__('pandas').Timestamp(DAY),
        ['ADVANC'], __import__('pandas').Timestamp(slot.event_cutoff_at))
    assert admitted.empty
    assert prepared['bars'].available_at.min() >= at('12:45:00')


def test_owner_approved_task2_two_clock_admission_reuses_pinned_calculations(monkeypatch):
    from dataclasses import replace
    import numpy as np
    rec = replace(_record(), received_at=at('12:45:00'), ingested_at=at('12:45:01'))
    snap, slot = _snapshot([rec, *public_references()])
    adapter = Task2AfternoonAdapter()
    prepared = adapter.prepare(snap, build_batch_e_registry().resolve(slot, POLICY).release)
    module = prepared['module']
    monkeypatch.setattr(module, 'market_features', lambda *a: (np.zeros(12), []))
    monkeypatch.setattr(module, 'load_model', lambda *a: {'train_end':'2026-10-01','threshold':.5})
    monkeypatch.setattr(module, 'probability', lambda *a: np.array([.6]))
    result = adapter.predict(prepared, slot)
    assert result.label=='Up' and result.probability_up==.6
    assert prepared['bars'].available_at.min()==at('12:45:00')
    prepared['bars']['available_at']=at('12:50:01')
    with pytest.raises(Exception, match='before_receipt_cutoff'):
        adapter.predict(prepared, slot)


def test_task2_afternoon_replay_uses_the_same_us_sessions_as_the_live_run(monkeypatch):
    """Replaying a day later must not make a newer US session count as known."""
    from dataclasses import replace
    import numpy as np
    import pandas as pd
    snap, slot = _snapshot([_record(), *public_references()])
    adapter = Task2AfternoonAdapter()
    prepared = adapter.prepare(snap, build_batch_e_registry().resolve(slot, POLICY).release)
    module, seen = prepared['module'], []
    days = pd.bdate_range(end=DAY, periods=30)  # the trade date's own US session is still in the future
    frame = pd.DataFrame({'observed_date': days.strftime('%Y-%m-%d'), 'close': np.linspace(90., 110., len(days)),
                          'available_at': pd.Timestamp(at('12:00:00'))})
    real = module.market_features
    monkeypatch.setattr(module, 'market_features', lambda *a: seen.append(real(*a)[1]) or (np.zeros(12), []))
    monkeypatch.setattr(module, 'load_model', lambda *a: {'train_end':'2026-10-01','threshold':.5})
    monkeypatch.setattr(module, 'probability', lambda *a: np.array([.6]))
    for delay in (0, 1, 5):
        late = slot.receipt_cutoff_at + __import__('datetime').timedelta(days=delay)
        rows = frame.assign(available_at=pd.Timestamp(late)) if delay else frame
        adapter.predict({**prepared, 'markets': {'SP500': rows, 'NASDAQCOM': rows}},
                        replace(slot, receipt_cutoff_at=late))
    assert seen[0] == seen[1] == seen[2] and not seen[0][0]['missing']


def test_supported_single_slot_selection_and_reporting():
    slot = next(s for s in round_slots_for_date(DAY) if s.task == 'task3' and s.symbol == 'ADVANC' and s.round == 'afternoon')
    reports = []
    result = run_round_batch(registry=registry_for(), provider=RecordsInputProvider((bar(),), provenance='test'),
        execution_mode='REPLAY', now=at('12:52:00'), rounds=('afternoon',),
        slot_keys=(slot.identity,), on_slot=reports.append)
    assert len(result['slots']) == len(reports) == 1
    assert reports[0]['execution_status'] == 'SUCCEEDED'


def test_dispatch_reports_ready_slot_while_other_slot_waits():
    started, release_wait = Event(), Event()
    slots = [s for s in round_slots_for_date(DAY) if s.round == 'afternoon'][:2]
    reports = []
    def fake_run(**kwargs):
        key = kwargs['slot_keys'][0]
        if key[2] == 'ADVANC':
            started.set()
            assert release_wait.wait(3)
        else:
            assert started.wait(3)
            reports.append(key[2])
            release_wait.set()
        return {'slots': [{'symbol': key[2]}]}
    with patch('src.live_fetcher.operations.dispatch.run_round_batch', side_effect=fake_run):
        rows = dispatch_slots(slots, registry=None, provider_factory=lambda: object(), execution_mode='REPLAY',
                              now=at('12:52:00'), on_slot=lambda r: None)
    assert reports == ['KBANK'] and len(rows) == 2


def test_timeout_reconciles_same_request_without_another_write():
    req = {'request_key': 'a', 'attempt_id': 'b'}
    ledger = Mock()
    saved = {'request_key': 'a', 'attempt_id': 'b', 'created_at': 'timestamp'}
    ledger.find_prediction_round_attempt.side_effect = [None, saved]
    ledger.record_prediction_round_attempt.side_effect = StorageError('lost ack')
    assert record_round_request(ledger, req) == saved
    ledger.record_prediction_round_attempt.assert_called_once_with(req)


def test_rpc_ack_without_readback_remains_unresolved():
    ledger = Mock()
    ledger.find_prediction_round_attempt.return_value = None
    with pytest.raises(StorageError, match='no database readback'):
        record_round_request(ledger, {'request_key': 'a'})


def test_mt5_source_policy_blocks_missing_owner_and_volume_evidence():
    slot = next(s for s in round_slots_for_date(DAY) if s.task == 'task3' and s.round == 'afternoon')
    registry = build_batch_e_registry()
    rel = registry.resolve(slot, POLICY).release
    entry = {'source': 'pi_securities_mt5', 'approved': True, 'release_id': rel.release_id}
    cfg = {'slots': {f'{slot.task}/{slot.round}/{slot.symbol}': entry}}
    configure_registry(registry, POLICY, cfg, trade_date=DAY)
    assert registry.resolve(slot, POLICY).reason == 'mt5_model_owner_compatibility_unapproved'
    entry.update(owner_approval='test-owner', timezone_evidence='test-zone', alignment_evidence='test-bars')
    registry = configure_registry(build_batch_e_registry(), POLICY, cfg, trade_date=DAY)
    assert registry.resolve(slot, POLICY).reason == 'mt5_volume_units_or_history_unverified'


def test_mt5_reader_preserves_cutoffs_source_hash_and_actual_receipt(monkeypatch):
    store = SupabaseStorage('https://example.invalid', 'test', mt5_dataset_id='a'*64)
    raw = dict(dataset_id='a'*64, source='pi_securities_mt5', symbol='ADVANC', interval='1m',
        timestamp=at('12:28:00').isoformat(), bar_end=at('12:29:00').isoformat(), trade_date=DAY.isoformat(),
        open=100, high=101, low=99, close=100, volume=5, raw_sha256='b'*64,
        source_row_number=2, source_timezone='Asia/Bangkok', received_at=at('12:45:00').isoformat(),
        recorded_at=at('12:45:01').isoformat(), is_complete=True, is_imputed=False, session='morning')
    monkeypatch.setattr(store, 'batch_e_mt5_bars', lambda *a, **k: [raw])
    read = store.read_bars(('ADVANC',), '1m', (at('10:00:00'), at('12:30:00')), at('12:50:00'), source='pi_securities_mt5')
    rec = read.records[0]
    assert rec['source'] == 'pi_securities_mt5' and rec['timestamp_convention'] == 'bar_open'
    assert rec['received_at'] == raw['received_at'] and 'b'*64 in rec['revision_id']
    raw['recorded_at'] = at('12:50:01').isoformat()
    assert not store.read_bars(('ADVANC',), '1m', (at('10:00:00'), at('12:30:00')), at('12:50:00'), source='pi_securities_mt5').records


def test_ttb_float_encoding_is_not_a_timezone_failure():
    a = {'timestamp': at('10:00:00').isoformat(), 'volume': 100, **dict.fromkeys(('open','high','low','close'), 2.66)}
    b = {**a, 'volume': 10, **dict.fromkeys(('open','high','low','close'), 2.6600000858306885)}
    report = compare_ohlc([a], [b])
    assert report['ohlc_matches'] == 1 and report['volume_matches'] == 0
    assert report['compatibility_approved'] is False


def test_second_execution_owner_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr('src.live_fetcher.operations.dispatch.configured_outbox_path', lambda: tmp_path)
    with execution_owner():
        with pytest.raises(RuntimeError, match='another prediction owner'):
            with execution_owner():
                pass


def test_process_exit_after_enqueue_preserves_original_result(tmp_path):
    import subprocess, sys, json
    from src.live_fetcher.prediction.durable_outbox import DurablePredictionOutbox
    from test_durable_prediction_outbox import request
    identity = ('cn340-two-round-v1', '2026-11-09', 'KBANK', 'task3', 'morning')
    original = request()
    code = ('import os; from src.live_fetcher.prediction.durable_outbox import DurablePredictionOutbox; '
            f'DurablePredictionOutbox({str(tmp_path)!r},verify=False).enqueue({identity!r},{original!r},'
            'queued_at="2026-11-09T09:29:06+07:00"); os._exit(7)')
    assert subprocess.run([sys.executable, '-c', code]).returncode == 7
    assert DurablePredictionOutbox(tmp_path, verify=False).get_pending(identity) == original


def test_readback_rejects_another_prediction_under_the_request_key(monkeypatch):
    store = SupabaseStorage('https://example.invalid', 'test')
    req = {'request_key':'a','attempt_id':'b','slot':{},'attempt':{'issued_at':at('12:52:00').isoformat(),
        'execution_status':'SUCCEEDED','predicted_close':241.,'prediction_label':None,'probability_up':None}}
    monkeypatch.setattr(store, '_request', lambda *a, **k: [{'request_key':'a','attempt_id':'b',
        'issued_at':at('12:52:00').isoformat(),'created_at':at('12:53:00').isoformat(),
        'execution_status':'SUCCEEDED','predicted_close':242.,'prediction_label':None,'probability_up':None}])
    with pytest.raises(StorageError, match='result mismatch'):
        store.find_prediction_round_attempt(req)


def test_worker_preparation_is_reused_at_inference():
    from src.live_fetcher.operations.dispatch import prepare_slots
    from src.live_fetcher.prediction.prediction_runner import RoundRunState
    adapter = Adapter()
    registry = registry_for(adapter=adapter)
    provider = RecordsInputProvider((bar(),), provenance='test')
    slot = next(s for s in round_slots_for_date(DAY) if (s.task,s.round,s.symbol)==('task3','afternoon','ADVANC'))
    states = {}
    assert list(prepare_slots((slot,), registry, provider, states, now=at('12:50:00')))[0]['status']=='PREPARED'
    run_round_batch(registry=registry, provider=provider, state=states[slot.identity],
        execution_mode='REPLAY', now=at('12:52:00'), rounds=('afternoon',), slot_keys=(slot.identity,))
    assert len(adapter.snapshots)==1


def test_peer_query_window_preserves_two_prior_trading_sessions():
    reg = configure_registry(build_batch_e_registry(), POLICY, {'slots':{}}, trade_date=DAY)
    slot = next(s for s in round_slots_for_date(DAY) if (s.task,s.round,s.symbol)==('task3','afternoon','KBANK'))
    release = reg.resolve(slot, POLICY).release
    assert next(r for r in release.inputs if r.kind=='bars' and not r.optional).lookback_days==120
    assert next(r for r in release.inputs if r.kind=='bars' and r.optional).lookback_days==5


def test_observed_only_delivery_accepts_eight_stocks_without_futures(tmp_path):
    from scripts.import_mt5_batch_e import STOCKS, HEADERS, discover, prepare
    import json
    files=[]
    for symbol in STOCKS:
        p=tmp_path/f'{symbol}_M1_test_export.csv'
        p.write_text('\t'.join(HEADERS)+'\n'+
            '\n'.join(f'2026.11.06\t{t}\t100\t100\t100\t100\t1\t10\t0' for t in ('10:00:00','10:02:00'))+'\n')
        files.append(p)
    found=discover(files)
    manifest=prepare(found,tmp_path/'prepared',tmp_path/'raw',observed_only=True)
    info=json.loads(manifest.read_text())
    assert info['rows']==16 and info['imputed']==0 and info['observed']==16


def test_frozen_snapshot_reopens_without_refreshing_mutable_source(tmp_path):
    from src.live_fetcher.operations.dispatch import frozen_snapshot
    provider=RecordsInputProvider((bar(),),provenance='original source receipts')
    registry=registry_for()
    slot=next(s for s in round_slots_for_date(DAY) if (s.task,s.round,s.symbol)==('task3','afternoon','ADVANC'))
    ready=registry.resolve(slot,POLICY)
    frozen=frozen_snapshot(tmp_path/'snapshots',slot,ready.release,ready.reason,provider)
    unavailable=Mock()
    unavailable.read_bars.side_effect=AssertionError('must not refresh frozen inputs')
    restored=frozen_snapshot(tmp_path/'snapshots',slot,ready.release,ready.reason,unavailable)
    assert restored==frozen
    path=next((tmp_path/'snapshots').glob('*.json'))
    assert path.stat().st_mode & 0o077 == 0
    path.write_text(path.read_text().replace('original source receipts','altered source receipt'))
    with pytest.raises(ValueError,match='evidence or release mismatch'):
        frozen_snapshot(tmp_path/'snapshots',slot,ready.release,ready.reason,unavailable)
