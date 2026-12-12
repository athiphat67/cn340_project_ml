from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
import json

import pytest

from scripts.probe_pi_mt5 import Observations
from src.live_fetcher.operations.local_fallback import (LocalProvider, derive_mt5_daily, eligible_set_history_end, fetch_mt5_with_retry, normalize_batches, outcome_reconciliation_dates, preflight, required_mt5_symbols, select_round,
    ensure_isolated_database, mt5_epoch_watermark, pi_fetch_storage_rows, save_pi_fetch_artifact,
    validate_task3_daily_history, local_xd_evidence_records, _local_xd_evidence_requirement,
    _local_xd_evidence_requirements,
    validate_wait_freshness, verify_isolated_outbox, _input_diagnostics)
from src.live_fetcher.prediction.prediction_schedule import THAI
from src.live_fetcher.prediction.input_snapshot import InputRead, InputRequirement, RecordsInputProvider, SnapshotError, _record, build_snapshot


def test_mt5_history_read_uses_only_symbols_declared_by_selected_model_contracts():
    day = date(2026, 11, 12)

    morning = required_mt5_symbols(day, 'morning', ['task2', 'task3'], ['ADVANC', 'KBANK'])
    task2_kbank_afternoon = required_mt5_symbols(day, 'afternoon', ['task2'], ['KBANK'])
    all_afternoon = required_mt5_symbols(day, 'afternoon', ['task2', 'task3'], ['ADVANC', 'KBANK'])

    assert morning == ('ADVANC', 'KBANK')
    assert task2_kbank_afternoon == ('BBL', 'KBANK', 'KKP', 'KTB', 'TISCO')
    assert all_afternoon == ('ADVANC', 'BBL', 'KBANK', 'KKP', 'KTB', 'SCB', 'TISCO', 'TTB')


def test_readiness_only_reports_degraded_inputs_without_returning_execution_failure(monkeypatch):
    from src.live_fetcher.operations import local_data

    class Store:
        base_url = 'http://127.0.0.1:55441/rest/v1'

    events = []
    monkeypatch.setattr(local_data, 'local_storage', lambda: Store())
    monkeypatch.setattr(local_data.pipeline, 'required_mt5_symbols', lambda *_args: ('ADVANC',))
    monkeypatch.setattr(local_data.pipeline, 'mt5_records_from_storage',
                        lambda *_args, **_kwargs: ([object()], [object()]))
    monkeypatch.setattr(local_data.pipeline, 'LocalProvider', lambda *_args, **_kwargs: object())
    monkeypatch.setattr(local_data.pipeline, 'derive_mt5_daily', lambda *_args: [])
    monkeypatch.setattr(local_data.pipeline, 'emit', events.append)
    monkeypatch.setattr(local_data.pipeline, 'preflight', lambda *_args, **_kwargs: [{
        'task': 'task3', 'symbol': 'ADVANC', 'round': 'morning', 'inference': 'NOT_RUN',
        'input_quality': 'DEGRADED', 'readiness': 'DEGRADED',
    }])

    result = local_data.preview(date(2026, 11, 12), 'morning', task='task3',
                                symbol='ADVANC', readiness_only=True)

    assert result == 0
    assert next(event for event in events if event.get('task'))['readiness'] == 'DEGRADED'


def test_accepted_preview_sources_preserve_gap_and_freshness_diagnostics():
    from types import SimpleNamespace
    from src.live_fetcher.prediction.prediction_schedule import load_round_policy, round_slots_for_date
    day = date(2026, 11, 10)
    slot = next(s for s in round_slots_for_date(day) if s.task == 'task2'
                and s.symbol == 'ADVANC' and s.round == 'afternoon')
    start = datetime(2026, 11, 10, 10, tzinfo=THAI)
    bars = [SimpleNamespace(kind='bars', source='pi_securities_mt5', symbol='ADVANC', interval='1m',
            session='morning', reference_kind=None, event_end=start+timedelta(minutes=n),
            received_at=start+timedelta(minutes=n), revision_no=0, revision_id=str(n),
            trade_date=day.isoformat(), is_imputed=False, quality='degraded') for n in range(1, 151)]
    req = InputRequirement(kind='bars', symbols=('ADVANC',), source='pi_securities_mt5',
        interval='1m', lookback_days=1, fields=('close',), min_records=1, sessions=('morning',))
    accepted = {'pi_securities_mt5':'degraded', 'yahoo_finance':'degraded'}
    snapshot = SimpleNamespace(records=bars, event_cutoff_at=slot.event_cutoff_at)
    row = _input_diagnostics(snapshot, (req,), slot, accepted_sources=accepted)[0]
    assert row['status'] == 'READY' and row['degraded_records'] == 150
    assert row['source_accepted'] and row['unaccepted_quality_records'] == 0
    snapshot.records = bars[:-1]
    row = _input_diagnostics(snapshot, (req,), slot, accepted_sources=accepted)[0]
    assert row['status'] == 'PARTIAL' and row['session_coverage']['missing_bars'] == 1
    snapshot.records = bars
    row = _input_diagnostics(snapshot, (req,), slot)[0]
    assert row['status'] == 'PARTIAL' and row['unaccepted_quality_records'] == 150
    daily = SimpleNamespace(kind='daily_references', source='yahoo_finance', symbol='^GSPC',
        interval='1d', session='external_daily', reference_kind='yahoo_external_daily',
        event_end=start-timedelta(hours=6), received_at=start-timedelta(hours=5), revision_no=0,
        revision_id='daily', trade_date='2026-11-09', is_imputed=False, quality='degraded')
    req_daily = InputRequirement(kind='daily_references', symbols=('^GSPC',), source='yahoo_finance',
        interval='1d', lookback_days=30, fields=('close',), min_records=1,
        sessions=('external_daily',), reference_kind='yahoo_external_daily')
    row = _input_diagnostics(SimpleNamespace(records=[daily]), (req_daily,), slot,
        accepted_sources=accepted, policy=load_round_policy())[0]
    assert row['status'] == 'PARTIAL' and row['freshness_reason'] == 'external_market_freshness_unverified'
    derived = SimpleNamespace(**{**vars(daily), 'source':'mt5_1m_derived', 'symbol':'ADVANC',
        'session':'derived_daily', 'reference_kind':'mt5_1m_derived_ohlcv', 'trade_date':'2026-11-06'})
    req_derived = InputRequirement(kind='daily_references', symbols=('ADVANC',), source='mt5_1m_derived',
        interval='1d', lookback_days=30, fields=('close',), min_records=1,
        sessions=('derived_daily',), reference_kind='mt5_1m_derived_ohlcv')
    accepted['mt5_1m_derived'] = 'degraded'
    row = _input_diagnostics(SimpleNamespace(records=[derived]), (req_derived,), slot,
        accepted_sources=accepted, policy=load_round_policy())[0]
    assert row['status'] == 'STALE' and row['freshness_reason'] == 'previous_set_session_missing'
    derived.trade_date = '2026-11-09'
    row = _input_diagnostics(SimpleNamespace(records=[derived]), (req_derived,), slot,
        accepted_sources=accepted, policy=load_round_policy())[0]
    assert row['status'] == 'READY'


def test_accepted_source_policy_does_not_hide_model_fallback(monkeypatch):
    from types import SimpleNamespace
    from src.live_fetcher.operations import local_fallback
    from src.live_fetcher.prediction.prediction_schedule import load_round_policy

    @dataclass
    class Output:
        label: str = 'Up'
        input_warning: str = 'model fallback used'

    day = date(2026, 11, 10)
    now = datetime(2026, 11, 10, 12, 40, tzinfo=THAI)
    adapter = SimpleNamespace(prepare=lambda *_: {}, predict=lambda *_: Output())
    ready = SimpleNamespace(release=SimpleNamespace(release_id='fixture', inputs=()),
                            state=SimpleNamespace(value='READY'), adapter=adapter)
    monkeypatch.setattr(local_fallback, 'build_snapshot', lambda *_a, **_kw:
                        SimpleNamespace(records=(), snapshot_id='f'*64))
    monkeypatch.setattr(local_fallback, 'validate_wait_freshness', lambda *_: None)
    row = preflight(RecordsInputProvider((), provenance='fixture'), 'afternoon', day, now,
        registry=SimpleNamespace(resolve=lambda *_:ready), policy=load_round_policy(),
        task='task2', symbol='ADVANC')[0]
    assert row['inference'] == 'PASS' and row['input_quality'] == 'DEGRADED'
    assert row['warning'] == 'model fallback used'


def test_official_daily_fetch_includes_same_day_only_after_market_close():
    day = datetime(2026, 11, 9).date()
    assert eligible_set_history_end(day, datetime(2026, 11, 9, 16, 29, tzinfo=THAI)) == day - timedelta(days=1)
    assert eligible_set_history_end(day, datetime(2026, 11, 9, 16, 30, tzinfo=THAI)) == day
    assert eligible_set_history_end(day, datetime(2026, 11, 10, 9, 15, tzinfo=THAI)) == day


def test_outcome_reconciliation_retries_recent_completed_sessions():
    dates = outcome_reconciliation_dates(datetime(2026, 11, 9, 17, tzinfo=THAI), count=3)
    assert dates == (datetime(2026, 11, 9).date(), datetime(2026, 11, 6).date(), datetime(2026, 11, 5).date())
    weekend = outcome_reconciliation_dates(datetime(2026, 11, 8, 17, tzinfo=THAI), count=1)
    assert weekend == (datetime(2026, 11, 6).date(),)


def test_local_xd_evidence_covers_named_future_targets_as_of_check_time(tmp_path):
    evidence = {
        'version': 1, 'provider': 'SETTRADE_X_CALENDAR',
        'page_url': 'https://www.set.or.th/en/market/stock-calendar/x-calendar',
        'symbols': ['ADVANC', 'KBANK'], 'calendar_month': '2026-11', 'type_filter': 'all',
        'status': 'NO_EVENTS', 'effective_date_start': '2026-11-01',
        'effective_date_end': '2026-11-30', 'target_date_start': '2026-11-10',
        'target_date_end': '2026-11-17', 'checked_at': '2026-11-10T09:47:34+07:00',
        'page_updated_at': '2026-11-10T09:17:03+07:00', 'event_effective_date': None,
        'announcement_available_at': None, 'feature_contract': 'D_d=0; xd=D_d/C_{d-1}=0',
    }
    doc = tmp_path / 'xd.md'
    doc.write_text('<!-- XD_EVIDENCE_JSON\n' + json.dumps(evidence) + '\nXD_EVIDENCE_JSON -->')
    rows = local_xd_evidence_records(('ADVANC', 'KBANK'), (date(2026, 11, 9), date(2026, 11, 10)),
        datetime(2026, 11, 10, 12, 50, tzinfo=THAI), path=doc)
    assert {row['symbol'] for row in rows} == {'ADVANC', 'KBANK'}
    assert all(row['source'] == 'local_xd_evidence' and row['reference_kind'] == 'xd_ledger_complete'
               and row['quality'] == 'healthy' and row['received_at'] == evidence['checked_at'] for row in rows)
    next_day_rows = local_xd_evidence_records(('ADVANC', 'KBANK'),
        (date(2026, 11, 10), date(2026, 11, 11)),
        datetime(2026, 11, 11, 9, 20, tzinfo=THAI), path=doc)
    assert {row['symbol'] for row in next_day_rows} == {'ADVANC', 'KBANK'}
    assert all(row['received_at'] == evidence['checked_at'] for row in next_day_rows)
    assert local_xd_evidence_records(('ADVANC',), (date(2026, 11, 8), date(2026, 11, 9)),
        datetime(2026, 11, 11, 9, 20, tzinfo=THAI), path=doc) == []
    assert local_xd_evidence_records(('ADVANC',), (date(2026, 11, 9), date(2026, 11, 10)),
        datetime(2026, 11, 10, 9, 40, tzinfo=THAI), path=doc) == []
    evidence['announcement_available_at'] = '2026-11-10T09:30:00+07:00'
    doc.write_text('<!-- XD_EVIDENCE_JSON\n' + json.dumps(evidence) + '\nXD_EVIDENCE_JSON -->')
    assert local_xd_evidence_records(('ADVANC',), (date(2026, 11, 9), date(2026, 11, 10)),
        datetime(2026, 11, 10, 12, 50, tzinfo=THAI), path=doc) == []


def test_local_xd_evidence_requirement_is_optional_and_asof_bounded():
    requirement = _local_xd_evidence_requirement('ADVANC')
    assert requirement.optional and requirement.allow_same_day
    assert requirement.source == 'local_xd_evidence'


def test_local_xd_announcement_is_admitted_with_evidence_and_cutoff_receipt(tmp_path):
    evidence = {
        'version': 1, 'provider': 'SETTRADE_X_CALENDAR',
        'page_url': 'https://www.set.or.th/en/market/stock-calendar/x-calendar',
        'symbols': ['ADVANC', 'KBANK'], 'calendar_month': '2026-11', 'type_filter': 'XD',
        'status': 'EVENTS', 'effective_date_start': '2026-11-06', 'effective_date_end': '2026-11-30',
        'target_date_start': '2026-11-11', 'target_date_end': '2026-11-30',
        'checked_at': '2026-11-12T10:05:00+07:00', 'page_updated_at': None,
        'feature_contract': 'D_d=0; xd=D_d/C_{d-1}=0',
        'events': [{'symbol':'ADVANC', 'xd_date':'2026-11-13', 'dividend_thb':2.5,
            'announcement_available_at':'2026-11-12T10:00:00+07:00',
            'source_url':'https://www.set.or.th/en/market/product/stock/quote/ADVANC/rights-benefits',
            'evidence_sha256':'d'*64}],
    }
    path = tmp_path / 'xd.md'
    path.write_text('<!-- XD_EVIDENCE_JSON\n' + json.dumps(evidence) + '\nXD_EVIDENCE_JSON -->')
    received_by = datetime(2026, 11, 13, 9, 20, tzinfo=THAI)
    rows = local_xd_evidence_records(('ADVANC',), (date(2026, 11, 1), date(2026, 11, 13)),
        received_by, path=path)
    event = next(row for row in rows if row['reference_kind'] == 'xd_dividend')
    assert event['trade_date'] == '2026-11-13'
    assert event['event_start'] == evidence['events'][0]['announcement_available_at']
    assert event['received_at'] == evidence['checked_at']
    assert event['fields'] == {'dividend_thb': 2.5}
    assert _record(event).reference_kind == 'xd_dividend'
    requirements = _local_xd_evidence_requirements('ADVANC')
    assert {requirement.reference_kind for requirement in requirements} == {
        'xd_ledger_complete', 'xd_dividend'}
    from src.live_fetcher.prediction.prediction_schedule import round_slots_for_date
    slot = next(slot for slot in round_slots_for_date(date(2026, 11, 13))
                if slot.task == 'task3' and slot.symbol == 'ADVANC' and slot.round == 'morning')
    snapshot = build_snapshot(RecordsInputProvider(tuple(rows), provenance='test-xd-ledger'), slot,
        requirements, event_cutoff_at=slot.event_cutoff_at, receipt_cutoff_at=slot.receipt_cutoff_at)
    assert any(record.reference_kind == 'xd_dividend'
               and dict(record.fields)['dividend_thb'] == 2.5 for record in snapshot.records)

    # The same event checked after the morning receipt cutoff is unavailable to that snapshot.
    assert local_xd_evidence_records(('ADVANC',), (date(2026, 11, 1), date(2026, 11, 13)),
        datetime(2026, 11, 12, 10, 2, tzinfo=THAI), path=path) == []


def test_xd_evidence_checked_previous_day_survives_snapshot_lookback(tmp_path):
    evidence = {
        'version': 1, 'provider': 'SETTRADE_X_CALENDAR',
        'page_url': 'https://www.set.or.th/en/market/stock-calendar/x-calendar',
        'symbols': ['ADVANC', 'KBANK'], 'calendar_month': '2026-11', 'type_filter': 'all',
        'status': 'NO_EVENTS', 'effective_date_start': '2026-11-01',
        'effective_date_end': '2026-11-30', 'target_date_start': '2026-11-10',
        'target_date_end': '2026-11-17', 'checked_at': '2026-11-10T09:47:34+07:00',
        'page_updated_at': '2026-11-10T09:17:03+07:00', 'event_effective_date': None,
        'announcement_available_at': None, 'feature_contract': 'D_d=0; xd=D_d/C_{d-1}=0',
    }
    evidence_path = tmp_path / 'xd.md'
    evidence_path.write_text('<!-- XD_EVIDENCE_JSON\n' + json.dumps(evidence) + '\nXD_EVIDENCE_JSON -->')
    from src.live_fetcher.prediction.prediction_schedule import round_slots_for_date
    slot = next(item for item in round_slots_for_date(date(2026, 11, 11))
                if item.task == 'task3' and item.symbol == 'ADVANC' and item.round == 'afternoon')
    now = datetime(2026, 11, 11, 12, 10, tzinfo=THAI)

    class NoRemoteXD:
        pass

    provider = LocalProvider((), NoRemoteXD())
    provider.read_daily_references = lambda symbols, date_range, received_by, *, source: InputRead(
        tuple(local_xd_evidence_records(symbols, date_range, received_by, path=evidence_path)),
        'local-settrade-x-calendar:scoped-no-event-check', True)
    snapshot = build_snapshot(provider, slot, (_local_xd_evidence_requirement('ADVANC'),),
        event_cutoff_at=now, receipt_cutoff_at=now, exploratory_latest=True)
    assert len(snapshot.records) == 1
    assert snapshot.records[0].reference_kind == 'xd_ledger_complete'
    assert snapshot.records[0].received_at == datetime(2026, 11, 10, 9, 47, 34, tzinfo=THAI)


def test_local_provider_reads_xd_proof_into_the_declared_reference_source():
    class NoRemoteXD:
        def read_daily_references(self, *_args, **_kwargs):
            raise AssertionError('local XD evidence must not query the database')

    provider = LocalProvider((), NoRemoteXD())
    result = provider.read_daily_references(('ADVANC',), (date(2026, 11, 9), date(2026, 11, 10)),
        datetime(2026, 11, 10, 12, 50, tzinfo=THAI), source='local_xd_evidence')
    assert result.complete is True and result.provenance.startswith('local-settrade-x-calendar:')
    assert len(result.records) == 1
    record = _record(result.records[0])
    assert record.reference_kind == 'xd_ledger_complete'
    assert record.symbol == 'ADVANC' and record.source == 'local_xd_evidence'


def test_input_diagnostics_report_partial_session_coverage_and_training_fallback():
    from types import SimpleNamespace
    from src.live_fetcher.prediction.prediction_schedule import round_slots_for_date
    slot=next(item for item in round_slots_for_date(date(2026,11,10))
              if item.task=='task2' and item.round=='afternoon' and item.symbol=='ADVANC')
    requirement=InputRequirement(kind='bars',symbols=('ADVANC',),source='pi_securities_mt5',interval='1m',
        lookback_days=2,fields=('open','high','low','close','volume'),min_records=1,
        sessions=('morning','afternoon'),qualities=('degraded','healthy'))
    raw={'kind':'bars','data_kind':'provider_1m_bar','symbol':'ADVANC','provider_symbol':'ADVANC',
        'source':'pi_securities_mt5','interval':'1m','trade_date':'2026-11-10',
        'event_start':datetime(2026,11,10,10,0,tzinfo=THAI),'event_end':datetime(2026,11,10,10,1,tzinfo=THAI),
        'received_at':datetime(2026,11,10,10,1,1,tzinfo=THAI),'ingested_at':datetime(2026,11,10,10,1,2,tzinfo=THAI),
        'timestamp_convention':'bar_open','price_basis':'raw','fields':{'open':100.,'high':101.,'low':99.,'close':100.,'volume':1.},
        'units':{'open':'THB','high':'THB','low':'THB','close':'THB','volume':'shares'},
        'content_hash':'a'*64,'revision_id':'fixture:0','revision_no':0,'complete':True,'session':'morning',
        'quality':'healthy','reference_kind':None,'is_imputed':False}
    record=_record(raw)
    snapshot=SimpleNamespace(records=(record,),event_cutoff_at=datetime(2026,11,10,10,5,tzinfo=THAI))
    diagnostic=_input_diagnostics(snapshot,(requirement,),slot)[0]
    assert diagnostic['status']=='PARTIAL'
    assert diagnostic['session_coverage']['observed_bars']==1
    assert diagnostic['session_coverage']['expected_bars_by_minute_grid']==5
    assert diagnostic['session_coverage']['missing_bars']==4
    fallback=_record({**raw,'is_imputed':True,'revision_id':'fixture:imputed'})
    diagnostic=_input_diagnostics(SimpleNamespace(records=(fallback,),event_cutoff_at=snapshot.event_cutoff_at),
                                   (requirement,),slot)[0]
    assert diagnostic['status']=='FALLBACK' and diagnostic['imputed_records']==1


def sample():
    received = datetime(2026, 11, 9, 7, 44, tzinfo=UTC)
    start = received - timedelta(minutes=2)
    raw = {'time': int(start.timestamp()) + 7 * 3600, 'open': 100, 'high': 102,
           'low': 99, 'close': 101, 'tick_volume': 5, 'real_volume': 500, 'spread': 0}
    event = Observations('broker-wall-bangkok').observe('ADVANC', [raw], received, 180)[0]
    return {'symbol': 'ADVANC', 'received_at': received.isoformat(), 'rows': [event]}, received


def test_normalizes_actual_broker_volume_receipt_and_bar_clock():
    batch, received = sample()
    row = normalize_batches([batch], received + timedelta(seconds=2))[0]
    record = _record(row)
    assert record.source == 'pi_securities_mt5'
    assert dict(record.fields)['volume'] == 500
    assert dict(record.units)['volume'] == 'shares'
    assert record.event_start.hour == 14 and record.event_start.minute == 42
    assert record.received_at == received
    assert record.ingested_at == received + timedelta(seconds=2)
    assert record.is_imputed is False


def test_pi_storage_rows_pair_closed_m1_and_d1_and_exclude_open_daily_bar():
    batch, received = sample()
    bars = normalize_batches([batch], received + timedelta(seconds=2))
    start = datetime(2026, 11, 9, 0, tzinfo=THAI)
    common = {'symbol': 'ADVANC', 'timestamp_bangkok': start.isoformat(),
        'bar_end_bangkok': (start + timedelta(days=1)).isoformat(), 'trade_date': '2026-11-09',
        'open': 100, 'high': 102, 'low': 99, 'close': 101, 'real_volume': 500,
        'tick_volume': 5, 'spread': 0}
    closed = {**common, 'received_at_utc': (start + timedelta(days=1, minutes=1)).astimezone(UTC).isoformat()}
    open_bar = {**common, 'trade_date': '2026-11-10',
        'timestamp_bangkok': (start + timedelta(days=1)).isoformat(),
        'bar_end_bangkok': (start + timedelta(days=2)).isoformat(),
        'received_at_utc': (start + timedelta(days=1, hours=9)).astimezone(UTC).isoformat()}
    fetch_id, rows = pi_fetch_storage_rows(bars, [dict(closed, symbol='ADVANC'), dict(open_bar, symbol='ADVANC')])
    assert len(fetch_id) == 64
    assert len(rows) == 2
    assert {row['interval'] for row in rows} == {'1m', '1d'}
    assert {row['dataset_id'] for row in rows} == {fetch_id}
    assert {row['raw_sha256'] for row in rows} == {rows[0]['raw_sha256']}
    assert rows[1]['session'] == 'daily'


def test_pi_fetch_artifact_is_content_addressed_and_readable(tmp_path):
    batch, received = sample()
    bars = normalize_batches([batch], received + timedelta(seconds=2))
    fetch_id, rows = pi_fetch_storage_rows(bars, [])
    artifact = save_pi_fetch_artifact(fetch_id, rows, root=tmp_path)
    path = tmp_path / artifact
    assert path.is_file()
    import hashlib
    assert hashlib.sha256(path.read_bytes()).hexdigest() == fetch_id == rows[0]['raw_sha256']
    assert save_pi_fetch_artifact(fetch_id, rows, root=tmp_path) == artifact


def test_local_mt5_persistence_rejects_non_loopback_and_recovers_broker_wall_epoch():
    with pytest.raises(ValueError, match='loopback'):
        ensure_isolated_database('https://production.supabase.co')
    assert ensure_isolated_database('http://127.0.0.1:54321') is None
    original = datetime(2026, 11, 9, 9, 30, tzinfo=THAI)
    assert mt5_epoch_watermark(original.astimezone(UTC).isoformat()) == int(
        original.replace(tzinfo=UTC).timestamp())


def test_future_receipt_and_wrong_clock_fail_closed():
    batch, received = sample()
    with pytest.raises(ValueError, match='receipt'):
        normalize_batches([batch], received - timedelta(seconds=1))
    batch['rows'][0]['clock_mode'] = 'utc'
    with pytest.raises(ValueError, match='clock'):
        normalize_batches([batch], received)


def test_raw_clock_and_receipt_cannot_be_rewritten():
    batch, received = sample()
    batch['rows'][0]['raw_mt5_epoch'] += 60
    with pytest.raises(ValueError, match='bar time'):
        normalize_batches([batch], received)
    batch, received = sample()
    batch['rows'][0]['received_at_utc'] = (received - timedelta(minutes=1)).isoformat()
    with pytest.raises(ValueError, match='source or clock'):
        normalize_batches([batch], received)


def test_non_model_sessions_are_retained_for_training_compatible_daily_aggregation():
    batch, received = sample()
    batch['rows'][0]['bar_time_bangkok'] = '2026-11-09T13:00:00+07:00'
    batch['rows'][0]['bar_end_utc'] = '2026-11-09T06:01:00+00:00'
    batch['rows'][0]['raw_mt5_epoch'] = int(datetime(2026, 11, 9, 13, tzinfo=UTC).timestamp())
    rows = normalize_batches([batch], received)
    assert len(rows) == 1 and rows[0]['session'] == 'intermission'


def test_mt5_daily_aggregation_requires_exact_broker_d1_crosscheck():
    batch, received = sample()
    rows = normalize_batches([batch], received + timedelta(seconds=2))
    bar = rows[0]
    daily = {'symbol': 'ADVANC', 'trade_date': bar['trade_date'],
        **{name: bar['fields'][name] for name in ('open', 'high', 'low', 'close')},
        'real_volume': int(bar['fields']['volume']), 'received_at_utc': received.isoformat()}
    result = derive_mt5_daily(rows, [daily])
    assert len(result) == 1
    record = _record(result[0])
    assert record.source == 'mt5_1m_derived'
    assert record.reference_kind == 'mt5_1m_derived_ohlcv'
    assert record.quality == 'degraded'
    assert record.session == 'derived_daily'
    assert dict(record.fields) == bar['fields']
    assert derive_mt5_daily(rows, [{**daily, 'close': daily['close'] + 1}]) == []


def test_mt5_daily_aggregation_uses_latest_persisted_d1_revision():
    batch, received = sample()
    rows = normalize_batches([batch], received + timedelta(seconds=2))
    bar = rows[0]
    daily = {'symbol': 'ADVANC', 'trade_date': bar['trade_date'],
        **{name: bar['fields'][name] for name in ('open', 'high', 'low', 'close')},
        'real_volume': int(bar['fields']['volume']), 'received_at_utc': received.isoformat()}
    latest = {**daily, 'received_at_utc': (received + timedelta(minutes=1)).isoformat()}
    assert len(derive_mt5_daily(rows, [latest, daily])) == 1


def test_historical_and_fresh_m1_are_merged_for_pi_d1_checked_daily_features():
    from copy import deepcopy
    batch, received = sample()
    first = normalize_batches([batch], received + timedelta(seconds=2))[0]
    second = deepcopy(first)
    second['event_start'] = (datetime.fromisoformat(first['event_start']) + timedelta(minutes=1)).isoformat()
    second['event_end'] = (datetime.fromisoformat(second['event_start']) + timedelta(minutes=1)).isoformat()
    second['received_at'] = (received + timedelta(minutes=2)).isoformat()
    second['ingested_at'] = second['received_at']
    second['fields'] = {**first['fields'], 'open': 101., 'high': 103., 'low': 100., 'close': 102.}
    second['content_hash'] = 'c' * 64
    day = first['trade_date']
    daily = {'symbol': 'ADVANC', 'trade_date': day, 'open': 100., 'high': 103., 'low': 99., 'close': 102.,
             'real_volume': 1000, 'received_at_utc': (received + timedelta(minutes=3)).isoformat()}
    history = RecordsInputProvider((first,), provenance='pinned-pi-history')
    provider = LocalProvider([second], object(), mt5_d1=[daily], historical_bars=history)
    result = provider.read_daily_references(('ADVANC',), (date.fromisoformat(day), date.fromisoformat(day)),
        datetime.now(UTC), source='mt5_1m_derived')
    record = _record(result.records[0])
    assert result.provenance == 'pi-mt5-m1-aggregated-and-d1-crosschecked'
    assert dict(record.fields) == {'open': 100., 'high': 103., 'low': 99., 'close': 102., 'volume': 1000.}


def test_invalid_stored_daily_is_quarantined_and_fresh_evidence_retains_clocks():
    received = datetime(2026, 11, 9, 7, tzinfo=UTC)
    event = datetime(2026, 11, 6, 9, 30, tzinfo=UTC)
    fresh = dict(kind='daily_references', data_kind='daily_reference', symbol='ADVANC',
        provider_symbol='ADVANC', source='set_web_daily', interval='1d', trade_date='2026-11-06',
        event_start=event.isoformat(), event_end=event.isoformat(), received_at=received.isoformat(),
        ingested_at=(received + timedelta(seconds=1)).isoformat(), timestamp_convention='reference_event',
        price_basis='as_published', fields={'close': 100.0}, units={'close': 'THB'}, content_hash='a'*64,
        revision_id='a'*64, revision_no=0, complete=True, session='official_close', quality='healthy',
        reference_kind='official_daily_ohlcv', is_imputed=False)
    invalid = {**fresh, 'ingested_at': (received - timedelta(days=1)).isoformat()}
    class Store:
        def read_daily_references(self, *args, **kwargs):
            return InputRead((invalid,), 'stored', True)
    provider = LocalProvider([], Store(), [fresh])
    read = provider.read_daily_references(('ADVANC',), (event.date(), event.date()),
                                           received + timedelta(minutes=1), source='set_web_daily')
    assert read.records == (fresh,)
    assert provider.quarantined_daily == 1


@pytest.mark.parametrize('hour,minute,expected', [(9, 15, 'morning'), (9, 30, 'afternoon'),
                                                  (12, 59, 'afternoon'), (13, 0, None)])
def test_auto_round_uses_actual_deadline_boundaries(hour, minute, expected):
    assert select_round(datetime(2026, 11, 10, hour, minute, tzinfo=THAI)) == expected


def test_auto_round_is_closed_on_reviewed_holiday():
    assert select_round(datetime(2026, 11, 8, 9, 15, tzinfo=THAI)) is None


def test_preview_outbox_is_isolated_and_never_a_live_envelope():
    row = {'inference': 'PASS', 'contract_version': 'cn340-two-round-v1', 'trade_date': '2026-11-10',
           'symbol': 'ADVANC', 'task': 'task3', 'round': 'morning', 'release_id': 'fixture',
           'snapshot_id': 'a'*64, 'output': {'predicted_close': 100.0}}
    assert verify_isolated_outbox([row]) == {'status': 'PASS_ISOLATED', 'records': 1, 'production_writes': False}
    assert verify_isolated_outbox([{**row, 'inference': 'BLOCKED'}])['status'] == 'BLOCKED'


def test_canonical_write_modes_require_separate_authorization_guards(monkeypatch):
    from src.live_fetcher.operations.local_fallback import main
    monkeypatch.delenv('CN340_LOCAL_PRODUCTION_AUTHORIZED', raising=False)
    monkeypatch.delenv('CN340_OUTCOME_WRITE_AUTHORIZED', raising=False)
    with pytest.raises(SystemExit):
        main(['--mode', 'production', '--authorize-production', '--round', 'morning', '--wait'])
    with pytest.raises(SystemExit):
        main(['--outcomes-apply', '--round', 'both', '--date', '2026-11-09'])


def test_task3_requires_each_of_21_reviewed_daily_sessions_through_previous_day():
    from types import SimpleNamespace
    from src.live_fetcher.prediction.prediction_schedule import load_round_policy, previous_trading_day, round_slots_for_date
    from src.live_fetcher.prediction.trading_calendar import load_calendar
    policy = load_round_policy()
    slot = next(s for s in round_slots_for_date(datetime(2026, 11, 10).date())
                if s.task == 'task3' and s.symbol == 'ADVANC' and s.round == 'morning')
    calendar = load_calendar(version=policy.calendar_version)
    day = slot.trade_date
    records = []
    for _ in range(21):
        day = previous_trading_day(day, calendar)
        records.append(SimpleNamespace(kind='daily_references', symbol='ADVANC', source='mt5_1m_derived',
                                       reference_kind='mt5_1m_derived_ohlcv', trade_date=day.isoformat()))
    validate_task3_daily_history(SimpleNamespace(records=records), slot, policy)
    with pytest.raises(SnapshotError, match='2026-11-09'):
        validate_task3_daily_history(SimpleNamespace(records=records[1:]), slot, policy)


@pytest.mark.parametrize('task,round_name,bar_end', [
    ('task2', 'morning', datetime(2026, 11, 9, 16, 30, tzinfo=THAI)),
    ('task3', 'morning', datetime(2026, 11, 9, 16, 30, tzinfo=THAI)),
    ('task2', 'afternoon', datetime(2026, 11, 10, 12, 30, tzinfo=THAI)),
])
def test_waited_run_requires_the_release_specific_last_observed_bar(task, round_name, bar_end):
    from types import SimpleNamespace
    from src.live_fetcher.prediction.prediction_schedule import load_round_policy, round_slots_for_date
    policy = load_round_policy()
    slot = next(s for s in round_slots_for_date(datetime(2026, 11, 10).date())
                if s.task == task and s.symbol == 'ADVANC' and s.round == round_name)
    row = SimpleNamespace(kind='bars', symbol='ADVANC', source='pi_securities_mt5',
        trade_date=bar_end.date().isoformat(), is_imputed=False, complete=True,
        event_start=bar_end - timedelta(minutes=1), event_end=bar_end)
    records = [row]
    if task == 'task3':
        records.append(SimpleNamespace(**{**vars(row), 'event_end': bar_end + timedelta(minutes=9)}))
    validate_wait_freshness(SimpleNamespace(records=records), slot, policy)
    assert row.event_start == bar_end - timedelta(minutes=1)
    row.event_end -= timedelta(minutes=1)
    assert 'adapter_training_gap_policy' in validate_wait_freshness(SimpleNamespace(records=[row]), slot, policy)
    with pytest.raises(SnapshotError, match='target_final_expected_m1_unobserved'):
        validate_wait_freshness(SimpleNamespace(records=[]), slot, policy)


def test_afternoon_cutoff_admits_bar_open_1229_ending_1230_and_excludes_1230_bar():
    from types import SimpleNamespace
    from src.live_fetcher.prediction.prediction_schedule import load_round_policy, round_slots_for_date
    day = date(2026, 11, 10)
    slot = next(s for s in round_slots_for_date(day) if s.task == 'task2' and s.round == 'afternoon'
                and s.symbol == 'ADVANC')
    def m1(open_time, close_time):
        start = datetime.combine(day, open_time, tzinfo=THAI)
        end = datetime.combine(day, close_time, tzinfo=THAI)
        received = end + timedelta(seconds=1)
        return {'kind': 'bars', 'data_kind': 'provider_1m_bar', 'symbol': 'ADVANC',
            'provider_symbol': 'ADVANC', 'source': 'pi_securities_mt5', 'interval': '1m',
            'trade_date': day.isoformat(), 'event_start': start.isoformat(), 'event_end': end.isoformat(),
            'received_at': received.isoformat(), 'ingested_at': received.isoformat(),
            'timestamp_convention': 'bar_open', 'price_basis': 'raw',
            'fields': {'open': 100., 'high': 101., 'low': 99., 'close': 100., 'volume': 50.},
            'units': {'open': 'THB', 'high': 'THB', 'low': 'THB', 'close': 'THB', 'volume': 'shares'},
            'content_hash': 'c' * 64, 'revision_id': start.isoformat(), 'revision_no': 0,
            'complete': True, 'session': 'morning', 'quality': 'degraded', 'reference_kind': None,
            'is_imputed': False}
    provider = RecordsInputProvider((m1(time(12, 29), time(12, 30)),
                                     m1(time(12, 30), time(12, 31))), provenance='fixture')
    requirement = InputRequirement(kind='bars', symbols=('ADVANC',), source='pi_securities_mt5',
        interval='1m', lookback_days=1, fields=('open', 'high', 'low', 'close', 'volume'), min_records=1,
        sessions=('morning',), qualities=('degraded',), units=(('open', 'THB'), ('high', 'THB'),
            ('low', 'THB'), ('close', 'THB'), ('volume', 'shares')))
    snapshot = build_snapshot(provider, slot, (requirement,), event_cutoff_at=slot.event_cutoff_at,
                              receipt_cutoff_at=slot.receipt_cutoff_at)
    assert len(snapshot.records) == 1
    assert snapshot.records[0].event_start.time() == time(12, 29)
    assert snapshot.records[0].event_end.time() == time(12, 30)
    validate_wait_freshness(snapshot, slot, load_round_policy())
    with pytest.raises(SnapshotError) as error:
        validate_wait_freshness(SimpleNamespace(records=[]), slot, load_round_policy())
    assert str(error.value) == (
        'target_final_expected_m1_unobserved:bar_open=2026-11-10T12:29:00+07:00'
        ':bar_end=2026-11-10T12:30:00+07:00')


@pytest.mark.parametrize('historical_replay', [False, True])
def test_historical_replay_relaxes_only_adapter_receipt_cutoff(monkeypatch, historical_replay):
    from types import SimpleNamespace
    from src.live_fetcher.operations import local_fallback
    from src.live_fetcher.prediction.prediction_schedule import load_round_policy, round_slots_for_date

    @dataclass
    class Output:
        label: str = 'Up'

    policy = load_round_policy()
    day = date(2026, 11, 6)
    slots = [s for s in round_slots_for_date(day, policy=policy) if s.round == 'morning']
    now = datetime(2026, 11, 9, 23, tzinfo=THAI)
    seen = []
    adapter = SimpleNamespace(prepare=lambda *_: {}, predict=lambda _, context: (seen.append(context) or Output()))
    ready = SimpleNamespace(release=SimpleNamespace(release_id='fixture', inputs=()),
                            state=SimpleNamespace(value='READY'), adapter=adapter)
    registry = SimpleNamespace(resolve=lambda *_: ready)
    monkeypatch.setattr(local_fallback, 'build_snapshot', lambda *_args, **_kwargs:
                        SimpleNamespace(records=(), snapshot_id='a' * 64))
    monkeypatch.setattr(local_fallback, 'validate_wait_freshness', lambda *_: None)
    monkeypatch.setattr(local_fallback, 'validate_task3_daily_history', lambda *_: None)
    results = preflight(RecordsInputProvider((), provenance='fixture'), 'morning', day, now,
                        registry=registry, policy=policy, historical_replay=historical_replay)
    assert len(results) == 4 and all(row['inference'] == 'PASS' for row in results), results
    assert all(context.event_cutoff_at == slot.event_cutoff_at
               for context, slot in zip(seen, slots, strict=True))
    expected_receipt = now  # receipt cutoff is the click time (team policy 2026-12-11)
    assert all(context.receipt_cutoff_at == expected_receipt for context in seen)


def test_preflight_reports_external_freshness_per_symbol(monkeypatch):
    from types import SimpleNamespace
    from src.live_fetcher.operations import local_fallback
    from src.live_fetcher.prediction.prediction_schedule import load_round_policy

    @dataclass
    class Output:
        label: str = 'Up'

    day = date(2026, 11, 10)
    now = datetime(2026, 11, 10, 9, 20, tzinfo=THAI)
    rows = (SimpleNamespace(source='yahoo_finance', symbol='^GSPC', trade_date='2026-11-09',
        event_end=datetime(2026, 11, 10, 4, tzinfo=THAI), received_at=datetime(2026, 11, 10, 4, 5, tzinfo=THAI),
        ingested_at=datetime(2026, 11, 10, 4, 6, tzinfo=THAI), quality='degraded'),
        SimpleNamespace(source='yahoo_finance', symbol='^N225', trade_date='2026-11-06',
        event_end=datetime(2026, 11, 6, 13, tzinfo=THAI), received_at=datetime(2026, 11, 9, 8, 48, tzinfo=THAI),
        ingested_at=datetime(2026, 11, 9, 8, 48, tzinfo=THAI), quality='degraded'))
    adapter = SimpleNamespace(prepare=lambda *_: {}, predict=lambda *_: Output())
    ready = SimpleNamespace(release=SimpleNamespace(release_id='fixture', inputs=()),
                            state=SimpleNamespace(value='READY'), adapter=adapter)
    registry = SimpleNamespace(resolve=lambda *_: ready)
    monkeypatch.setattr(local_fallback, 'build_snapshot', lambda *_args, **_kwargs:
                        SimpleNamespace(records=rows, snapshot_id='a' * 64))
    monkeypatch.setattr(local_fallback, 'validate_wait_freshness', lambda *_: None)
    results = preflight(RecordsInputProvider((), provenance='fixture'), 'morning', day, now,
                        registry=registry, policy=load_round_policy())

    yahoo = results[0]['source_provenance']['yahoo_finance']['symbols']
    assert yahoo['^GSPC']['latest_trade_date'] == '2026-11-09'
    assert yahoo['^N225']['latest_trade_date'] == '2026-11-06'
    assert yahoo['^N225']['latest_event'] == datetime(2026, 11, 6, 13, tzinfo=THAI)


def test_setup_never_overwrites_existing_user_environment(tmp_path):
    from scripts.setup_mt5_mac_python import setup
    destination = tmp_path / 'existing'
    destination.mkdir()
    marker = destination / 'keep'
    marker.write_text('preserve')
    with pytest.raises(ValueError, match='does not exist'):
        setup(destination)
    assert marker.read_text() == 'preserve'


def test_mt5_bridge_refuses_non_demo_before_symbol_reads(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from scripts.mt5_snapshot_bridge import main
    connector = Mock(ACCOUNT_TRADE_MODE_DEMO=0)
    connector.initialize.return_value = True
    connector.account_info.return_value = SimpleNamespace(trade_mode=2, company='Pi Securities Public Company Limited')
    connector.terminal_info.return_value = SimpleNamespace(connected=True)
    monkeypatch.setitem(__import__('sys').modules, 'MetaTrader5', connector)
    with pytest.raises(RuntimeError, match='demo'):
        main()
    connector.symbol_select.assert_not_called()
    connector.copy_rates_from_pos.assert_not_called()
    connector.shutdown.assert_called_once()


def test_initial_fetch_retries_once_and_does_not_fetch_after_cutoff(monkeypatch):
    from unittest.mock import Mock
    fetch = Mock(side_effect=[RuntimeError('offline'), ['bars']])
    monkeypatch.setattr('src.live_fetcher.operations.local_fallback.fetch_mt5', fetch)
    monkeypatch.setattr('src.live_fetcher.operations.local_fallback.sleep_clock.sleep', lambda _: None)
    assert fetch_mt5_with_retry('fixture') == ['bars']
    assert fetch.call_count == 2
    fetch.reset_mock()
    with pytest.raises(TimeoutError, match='cutoff'):
        fetch_mt5_with_retry('fixture', cutoff=datetime.now(THAI) - timedelta(seconds=1))
    fetch.assert_not_called()


def test_mt5_bridge_failure_preserves_safe_ipc_diagnostic(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from src.live_fetcher.operations import local_fallback
    python = tmp_path / 'python.exe'
    python.touch()
    monkeypatch.setattr(local_fallback.subprocess, 'run', lambda *a, **k:
        SimpleNamespace(returncode=1, stderr='MT5 bridge failed: MT5 initialization failed; last_error_code=-10004\n'))
    with pytest.raises(RuntimeError, match='mt5_ipc_unavailable: MT5 IPC is unavailable'):
        local_fallback.fetch_mt5(str(python))


def test_mt5_bridge_unknown_error_does_not_leak_process_text(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from src.live_fetcher.operations import local_fallback
    python = tmp_path / 'python.exe'
    python.touch()
    monkeypatch.setattr(local_fallback.subprocess, 'run', lambda *a, **k:
        SimpleNamespace(returncode=1, stderr='MT5 bridge failed: private path / account detail\n'))
    with pytest.raises(RuntimeError, match='mt5_bridge_failure: MT5 bridge exited with code 1'):
        local_fallback.fetch_mt5(str(python))


def test_explicit_historical_comparison_uses_only_pinned_provider():
    from unittest.mock import Mock
    source = Mock()
    source.read_bars.return_value = InputRead((), 'pinned-historical-dataset', True)
    provider = LocalProvider([], Mock(), historical_bars=source)
    start = datetime(2026, 11, 9, 3, tzinfo=UTC)
    result = provider.read_bars(('ADVANC',), '1m', (start, start), start, source='pi_securities_mt5')
    assert result.provenance == 'pinned-historical-dataset'
    source.read_bars.assert_called_once()


def test_local_provider_preserves_auction_bars_for_release_specific_routing():
    from unittest.mock import Mock
    auction = {"session": "auction", "kind": "bars"}
    source = Mock()
    source.read_bars.return_value = InputRead((auction,), "fixture", True)
    provider = LocalProvider([], Mock(), historical_bars=source)
    result = provider.read_bars(("KBANK",), "1m", (datetime(2026, 11, 9, tzinfo=UTC),
                                 datetime(2026, 11, 10, tzinfo=UTC)), datetime(2026, 11, 10, tzinfo=UTC),
                                source="pi_securities_mt5")
    assert result.records == (auction,)


def test_waited_preview_never_invokes_adapter_after_deadline(monkeypatch):
    from unittest.mock import Mock
    clock = Mock(wraps=datetime)
    clock.now.return_value = datetime(2026, 11, 9, 9, 30, tzinfo=THAI)
    monkeypatch.setattr('src.live_fetcher.operations.local_fallback.datetime', clock)
    provider, registry = Mock(), Mock()
    rows = preflight(provider, 'morning', datetime(2026, 11, 9).date(),
                     datetime(2026, 11, 9, 9, 29, tzinfo=THAI), registry=registry, enforce_deadline=True)
    assert len(rows) == 4 and all(row['reason'] == 'deadline_expired' for row in rows)
    registry.resolve.assert_not_called()
    provider.read_bars.assert_not_called()


def test_late_local_inference_uses_contract_clock_and_keeps_snapshot_cutoffs(monkeypatch):
    from types import SimpleNamespace
    from src.live_fetcher.operations import local_fallback
    from src.live_fetcher.prediction.prediction_schedule import load_round_policy
    @dataclass
    class Output:
        label: str = 'Up'
    now=datetime(2026,11,10,18,33,tzinfo=THAI)
    seen=[];bounds=[]
    adapter=SimpleNamespace(prepare=lambda *_:{},predict=lambda _,slot:seen.append(slot) or Output())
    registry=SimpleNamespace(resolve=lambda *_:SimpleNamespace(
        release=SimpleNamespace(release_id='fixture',inputs=()),state=SimpleNamespace(value='READY'),adapter=adapter))
    def snapshot(*args,**kwargs):
        bounds.append(kwargs)
        return SimpleNamespace(records=(),snapshot_id='a'*64)
    monkeypatch.setattr(local_fallback,'build_snapshot',snapshot)
    monkeypatch.setattr(local_fallback,'validate_wait_freshness',lambda *_:None)
    monkeypatch.setattr(local_fallback,'validate_task3_daily_history',lambda *_:None)
    result=preflight(RecordsInputProvider((),provenance='fixture'),'morning',now.date(),now,
                     registry=registry,policy=load_round_policy())
    assert all(row['inference']=='PASS' and row['verified_live_eligible'] is False for row in result)
    assert all(s.inference_start_at==datetime(2026,11,10,9,22,tzinfo=THAI) for s in seen)
    # Receipts are bounded by the click time; the event cutoff still blocks future bars.
    assert all(s.receipt_cutoff_at==now for s in seen)
    assert all(b['event_cutoff_at']==datetime(2026,11,10,9,20,tzinfo=THAI) and
               b['receipt_cutoff_at']==now for b in bounds)
    assert all(row['temporal_classification']=='LATE_ROUND_AS_OF' for row in result)


def test_xd_proof_selection_preserves_receipts_and_previous_session_scope(tmp_path):
    from pathlib import Path
    import re
    ledger = Path('docs/XD_LEDGER_VERIFICATION.md').read_text()
    proofs = [json.loads(raw) for raw in re.findall(
        r'<!-- XD_EVIDENCE_JSON\s*(\{.*?\})\s*XD_EVIDENCE_JSON -->', ledger, re.DOTALL)]
    latest = proofs[-1]
    checked = datetime.fromisoformat(latest['checked_at'])
    for day in (date(2026, 11, 12), date(2026, 11, 13)):
        rows = local_xd_evidence_records(('ADVANC', 'KBANK'), (day-timedelta(days=31), day),
            datetime.combine(day, time(9, 20), THAI))
        assert len(rows) == 2
        assert all(datetime.fromisoformat(r['received_at']) == checked for r in rows)
    old = local_xd_evidence_records(('ADVANC',), (date(2026, 11, 1), date(2026, 11, 11)),
        checked-timedelta(seconds=1))
    assert len(old) == 1 and old[0]['received_at'] == proofs[0]['checked_at']
    # A future inspection must never supply evidence at an earlier decision time.
    doc = tmp_path / 'xd.md'
    doc.write_text('<!-- XD_EVIDENCE_JSON\n'+json.dumps(latest)+'\nXD_EVIDENCE_JSON -->')
    assert local_xd_evidence_records(('ADVANC',), (date(2026, 11, 1), date(2026, 11, 11)),
        checked-timedelta(seconds=1), path=doc) == []
    assert local_xd_evidence_records(('ADVANC',), (date(2026, 11, 1), date(2026, 11, 9)),
        checked, path=doc) == []
    latest['effective_date_start'] = '2026-11-12'
    doc.write_text('<!-- XD_EVIDENCE_JSON\n'+json.dumps(latest)+'\nXD_EVIDENCE_JSON -->')
    assert local_xd_evidence_records(('ADVANC',), (date(2026, 11, 1), date(2026, 11, 12)),
        checked, path=doc) == []  # previous SET session 11 Nov is uncovered


@pytest.mark.parametrize('symbol', ['ADVANC', 'KBANK'])
@pytest.mark.parametrize('round_name', ['morning', 'afternoon'])
def test_scoped_xd_proof_with_real_task3_model_fixture(symbol, round_name, monkeypatch):
    """Shift bundled input fixtures for an isolated integration check, never a forecast."""
    import pandas as pd
    from pathlib import Path
    from src.live_fetcher.prediction.batch_e_adapters import (
        BUNDLES, EXTERNAL_NAMES, Task3V9Adapter, _load_task3_modules)
    from src.live_fetcher.prediction.prediction_schedule import round_slots_for_date
    day = date(2026, 11, 12)
    slot = next(s for s in round_slots_for_date(day)
                if s.task == 'task3' and s.symbol == symbol and s.round == round_name)
    rows = local_xd_evidence_records((symbol,), (day-timedelta(days=31), day), slot.receipt_cutoff_at)
    snapshot = build_snapshot(RecordsInputProvider(rows, provenance='scoped-xd-regression'), slot,
        (_local_xd_evidence_requirement(symbol),), event_cutoff_at=slot.event_cutoff_at,
        receipt_cutoff_at=slot.receipt_cutoff_at)
    assert len(snapshot.records) == 1
    assert _input_diagnostics(snapshot, (_local_xd_evidence_requirement(symbol),), slot)[0]['status'] == 'READY'
    package = BUNDLES / 'task3_v9'
    fixture = package / 'inputs_example'
    original_day = date(2026, 8, 31)
    offset = pd.Timedelta(days=(day-original_day).days)
    daily = pd.read_csv(fixture / 'daily.csv')
    daily = daily.loc[daily.trade_date.le(original_day.isoformat())].copy()
    daily['trade_date'] = (pd.to_datetime(daily.trade_date)+offset).dt.strftime('%Y-%m-%d')
    bars = pd.read_csv(fixture / 'bars_1m.csv')
    ends = pd.to_datetime(bars.bar_end, utc=True).dt.tz_convert(THAI)
    bars = bars.loc[ends.dt.date.le(original_day)].copy()
    bars['bar_end'] = (ends.loc[bars.index]+offset).map(lambda t:t.isoformat())
    yahoo = pd.read_csv(fixture / 'yahoo.csv')
    yahoo = yahoo.loc[yahoo.date.le(original_day.isoformat())].copy()
    yahoo['trade_date'] = (pd.to_datetime(yahoo.date)+offset).dt.strftime('%Y-%m-%d')
    yahoo['symbol'] = yahoo.name.map({v:k for k,v in EXTERNAL_NAMES.items()})
    prepared = dict(bars=bars, daily=daily, yahoo=yahoo, day=day.isoformat(), symbol=symbol,
        snapshot=snapshot, xd_verified=dict(snapshot.records[0].fields)['complete_through_target']==1,
        xd_events=[])
    features = _load_task3_modules(package)[2]
    original_build = features.build
    def checked_build(raw, days):
        morning, afternoon = original_build(raw, days)
        assert morning.loc[day, 'D'] == 0 and morning.loc[day, 'xd'] == 0
        return morning, afternoon
    monkeypatch.setattr(features, 'build', checked_build)
    result = Task3V9Adapter(package).predict(prepared, slot)
    assert result.predicted_close > 0
    assert 'XD' not in (result.input_warning or '')
    assert result.model_metadata['input_path']['xd'] == {'state': 'VERIFIED', 'event_count': 0}
    from src.live_fetcher.prediction.batch_e_adapters import _set_tick_price
    baseline = result.model_metadata['baseline']
    inputs = baseline['inputs']
    anchor = inputs['C_prev']-inputs['D'] if round_name == 'morning' else inputs['P']
    assert baseline['anchor'] == anchor and baseline['value'] == _set_tick_price(anchor)
    assert baseline['snapshot_id'] == snapshot.snapshot_id and baseline['round'] == round_name
    if round_name == 'morning' and symbol == 'ADVANC':
        unverified = Task3V9Adapter(package).predict({**prepared, 'xd_verified': False}, slot)
        assert 'baseline' not in unverified.model_metadata
        assert 'XD ledger unverified' in unverified.input_warning


def test_fetch_only_rejects_a_nonpersisting_prediction_command():
    from src.live_fetcher.operations.local_fallback import main
    with pytest.raises(SystemExit) as error:
        main(['--fetch-only'])
    assert error.value.code == 2


def test_fetch_only_verifies_the_written_batch_without_loading_full_history(monkeypatch, capsys):
    from src.live_fetcher.operations import local_fallback

    fetch_id = 'a' * 64
    row = {
        'dataset_id': fetch_id, 'source': 'pi_securities_mt5', 'symbol': 'ADVANC',
        'interval': '1m', 'timestamp': '2026-11-12T09:29:00+07:00',
        'trade_date': '2026-11-12', 'open': 10.0, 'high': 10.0, 'low': 10.0,
        'close': 10.0, 'volume': 100.0, 'tick_volume': 100.0, 'spread': 0.0,
        'session': 'morning', 'raw_sha256': 'b' * 64,
        'received_at': '2026-11-12T02:30:00+00:00',
    }

    class Store:
        def latest_pi_mt5_timestamp(self, *_args):
            return None

        def insert_pi_mt5_fetch(self, _fetch_id, rows):
            assert _fetch_id == fetch_id
            return len(rows)

        def read_pi_mt5_fetch(self, _fetch_id, *_args):
            assert _fetch_id == fetch_id
            return [row]

    monkeypatch.setenv('CN340_LOCAL_SUPABASE_URL', 'http://127.0.0.1:55441')
    monkeypatch.setenv('CN340_LOCAL_SUPABASE_SERVICE_ROLE_KEY', 'test-key')
    monkeypatch.setattr(local_fallback, 'ensure_isolated_database', lambda _url: None)
    monkeypatch.setattr(local_fallback, 'start_log', lambda: 'test-log')
    monkeypatch.setattr(local_fallback, '_LOG', None)
    monkeypatch.setattr(local_fallback, 'fetch_mt5_with_retry', lambda *_args, **_kwargs: ([], []))
    monkeypatch.setattr(local_fallback, 'pi_fetch_storage_rows', lambda *_args: (fetch_id, [row]))
    monkeypatch.setattr(local_fallback, 'save_pi_fetch_artifact', lambda *_args: None)
    monkeypatch.setattr(local_fallback, 'mt5_records_from_storage',
                        lambda *_args, **_kwargs: pytest.fail('full history must not be loaded'))

    from src.live_fetcher.market_data import supabase_storage
    monkeypatch.setattr(supabase_storage, 'SupabaseStorage', lambda *_args, **_kwargs: Store())

    assert local_fallback.main([
        '--persist-mt5', '--fetch-only', '--round', 'both', '--date', '2026-11-12',
    ]) == 0
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    report = next(event for event in events if event.get('stage') == 'MT5_PERSIST_READBACK')
    assert report == {
        'stage': 'MT5_PERSIST_READBACK', 'status': 'PASS', 'fetch_id': fetch_id,
        'submitted_rows': 1, 'readback_rows': 1, 'database': 'loopback_isolated',
    }
