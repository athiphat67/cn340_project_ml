from datetime import date
from types import SimpleNamespace

import pytest

from src.live_fetcher.operations import local_data


def test_stored_preview_uses_database_inputs_and_never_fetches_mt5(monkeypatch):
    local = SimpleNamespace(base_url='http://127.0.0.1:55441/rest/v1')
    remote_row = {'symbol': 'ADVANC', 'trade_date': '2026-11-06', 'retrieved_at': '2026-11-07T00:00:00Z', 'source': 'yahoo_finance'}
    local_row = {'symbol': 'ADVANC', 'trade_date': '2026-11-05', 'retrieved_at': '2026-11-07T00:00:00Z', 'source': 'yahoo_finance'}
    class ExternalStorage:
        base_url = 'https://configured.supabase.co/rest/v1'
        def yahoo_external_daily_rows(self, *_): return [remote_row]
        def read_daily_references(self, symbols, date_range, received_by, *, source='set_web_daily'):
            return self.yahoo_external_daily_rows(symbols, *date_range)
    external = ExternalStorage()
    monkeypatch.setattr(local_data, 'local_storage', lambda: local)
    monkeypatch.setattr(local_data, 'external_storage', lambda: pytest.fail('Hosted dependency in isolated preview'))
    monkeypatch.setattr(local_data.pipeline, 'mt5_records_from_storage', lambda store, **_: (
        [{'kind': 'bars', 'symbol': 'ADVANC'}], [{'symbol': 'ADVANC'}]) if store is local else None)
    monkeypatch.setattr(local_data.pipeline, 'derive_mt5_daily', lambda *_: [])
    monkeypatch.setattr(local_data.pipeline, 'fetch_mt5', lambda *_: pytest.fail('unexpected live fetch'))
    monkeypatch.setattr('src.live_fetcher.operations.workbench.local_yahoo_rows', lambda *_: [local_row])
    emitted = []
    monkeypatch.setattr(local_data.pipeline, 'emit', emitted.append)
    def preflight(provider, *_, **kwargs):
        assert provider.daily.base_url == local.base_url
        assert provider.daily.yahoo_external_daily_rows(['ADVANC'], '2026-11-01', '2026-11-09') == [local_row]
        assert provider.raw_bars.records == [{'kind': 'bars', 'symbol': 'ADVANC'}]
        assert kwargs['historical_replay'] is True
        return [{'inference': 'PASS', 'input_quality': 'DEGRADED'}]
    monkeypatch.setattr(local_data.pipeline, 'preflight', preflight)
    assert local_data.preview(date(2026, 11, 9), 'both', historical_replay=True) == 0
    persisted = next(item for item in emitted if item.get('stage') == 'PERSISTED_INPUTS')
    assert persisted['network_fetch'] is False
    assert emitted[-1]['readiness'] == 'DEGRADED'


def test_local_store_rejects_remote_url_before_credentials_or_docker(monkeypatch):
    monkeypatch.setenv('CN340_LOCAL_SUPABASE_URL', 'https://project.supabase.co')
    with pytest.raises(ValueError, match='loopback'):
        local_data.local_storage()


def test_workbench_local_client_refreshes_token_after_an_hour(monkeypatch):
    import base64
    import json

    monkeypatch.setenv('CN340_LOCAL_WORKBENCH', '1')
    monkeypatch.setenv('CN340_LOCAL_SUPABASE_URL', local_data.LOCAL_URL)
    monkeypatch.setenv('CN340_LOCAL_SUPABASE_SERVICE_ROLE_KEY', 'stale')
    monkeypatch.setattr(local_data, 'docker', lambda *_: '["PGRST_JWT_SECRET=fixture"]')
    clock = iter((100, 3701))
    monkeypatch.setattr(local_data.time, 'time', lambda: next(clock))
    from src.live_fetcher.operations.runtime import make_storage
    storage = make_storage()

    def expiry(token):
        payload = token.split('.')[1]
        return json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))['exp']

    assert expiry(storage.service_role_key) == 3700
    assert expiry(storage.service_role_key) == 7301


def test_restart_preserves_volume_and_waits_before_rest(monkeypatch):
    calls = []
    monkeypatch.setattr(local_data, 'docker', lambda *args: calls.append(args))
    monkeypatch.setattr(local_data, 'local_storage', lambda: SimpleNamespace(latest_pi_mt5_timestamp=lambda *_: None))
    local_data.lifecycle('restart')
    assert calls == [('stop', local_data.REST, local_data.DB), ('start', local_data.DB),
                     ('exec', local_data.DB, 'pg_isready', '-U', 'postgres'), ('start', local_data.REST)]


def test_stored_reader_keeps_earlier_revisions_for_snapshot_cutoff(monkeypatch):
    from datetime import datetime, UTC
    from src.live_fetcher.prediction import source_policy
    rows=[{'symbol':'ADVANC','timestamp':'2026-11-09T09:29:00Z','dataset_id':str(i),
           'is_complete':True,'received_at':receipt} for i,receipt in enumerate(
               ['2026-11-10T02:18:00Z','2026-11-10T02:22:00Z'])]
    store=SimpleNamespace(pi_mt5_bars=lambda *args,**kw: rows if kw['intervals']==('1m',) else [])
    monkeypatch.setattr(source_policy,'mt5_input_record',lambda row,*a,**kw:row)
    records,_=local_data.pipeline.mt5_records_from_storage(store,now=datetime(2026,11,10,3,tzinfo=UTC))
    assert [r['received_at'] for r in records]==[r['received_at'] for r in rows]


def test_derived_daily_filters_revisions_before_aggregation(monkeypatch):
    from datetime import datetime, UTC, date
    from src.live_fetcher.operations import local_fallback as pipeline
    from src.live_fetcher.prediction.input_snapshot import InputRead
    old={'received_at':'2026-11-10T02:18:00Z','ingested_at':'2026-11-10T02:19:00Z'}
    late={'received_at':'2026-11-10T02:22:00Z','ingested_at':'2026-11-10T02:22:01Z'}
    captured=[]
    monkeypatch.setattr(pipeline,'derive_mt5_daily',lambda rows,daily: captured.append((rows,daily)) or [])
    provider=pipeline.LocalProvider([old,late],None,mt5_d1=[{'received_at_utc':r['received_at'],'ingested_at':r['ingested_at']} for r in [old,late]])
    provider.read_daily_references(('ADVANC',),(date(2026,11,1),date(2026,11,9)),datetime(2026,11,10,2,20,tzinfo=UTC),source='mt5_1m_derived')
    assert captured[0][0]==[old]
    assert len(captured[0][1])==1


def test_fetch_command_only_persists_market_data_without_inference(monkeypatch):
    from types import SimpleNamespace
    from src.live_fetcher.operations import local_data
    observed = []
    monkeypatch.setattr(local_data, 'local_storage', lambda: SimpleNamespace(
        base_url='http://127.0.0.1:55441/rest/v1', service_role_key='test-only'))
    monkeypatch.setattr(local_data.pipeline, 'main', lambda args: observed.append(args) or 0)
    monkeypatch.setenv('CN340_LOCAL_SUPABASE_SERVICE_ROLE_KEY', 'test-only')
    monkeypatch.setenv('CN340_LOCAL_SUPABASE_URL', 'http://127.0.0.1:55441')
    assert local_data.main(['fetch','--date','2026-11-11','--round','both']) == 0
    assert observed == [['--persist-mt5','--fetch-only','--round','both','--date','2026-11-11']]
