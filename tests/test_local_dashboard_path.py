from datetime import UTC, datetime

from api.candles import read_candles
from src.live_fetcher.operations.server import Application, build_local_pi_health


def bar(symbol, stamp, close, received='2026-11-11T03:15:01+00:00'):
    return {'symbol':symbol,'interval':'1m','timestamp':stamp,'bar_end':stamp.replace(':00+00:00',':01+00:00'),
        'trade_date':'2026-11-11','open':close,'high':close,'low':close,'close':close,'volume':10,
        'received_at':received,'recorded_at':received,'is_complete':True,'is_imputed':False}


def test_local_pi_candle_path_reads_saved_m1_and_never_returns_open_aggregate(monkeypatch):
    monkeypatch.setenv('CN340_LOCAL_WORKBENCH','1')
    class Store:
        def pi_mt5_bars(self, symbols, start, end, *, intervals, include_imputed):
            assert symbols == ('ADVANC',) and intervals == ('1m',) and include_imputed is False
            return [bar('ADVANC','2026-11-11T03:10:00+00:00',10),bar('ADVANC','2026-11-11T03:11:00+00:00',11)]
    status,payload=read_candles(Store(),{'symbol':['ADVANC'],'interval':['1m'],'date':['2026-11-11']},now=datetime(2026,11,11,3,12,tzinfo=UTC))
    assert status==200 and payload['source']=='pi_securities_mt5' and len(payload['candles'])==2
    for interval in ('5m','10m','15m','30m'):
        status,payload=read_candles(Store(),{'symbol':['ADVANC'],'interval':[interval],'date':['2026-11-11']},now=datetime(2026,11,11,3,12,tzinfo=UTC))
        assert status==200 and payload['candles']==[]


def test_local_pi_health_uses_latest_saved_bar_and_separates_missing_symbols():
    class Store:
        def pi_mt5_bars(self, symbols, start, end, *, intervals, include_imputed):
            return [bar('ADVANC','2026-11-11T03:10:00+00:00',10)]
        def latest_pi_mt5_bar(self, symbol):
            return bar(symbol,'2026-11-11T03:10:00+00:00',10) if symbol in ('ADVANC','KBANK') else None
    result=build_local_pi_health(Store(),now=datetime(2026,11,11,3,11,tzinfo=UTC))
    assert result['database']=='ok' and result['source']=='pi_securities_mt5'
    assert result['symbols']['ADVANC']['last_source_data_time']
    assert result['symbols']['KBANK']['status']=='FRESH'


def test_local_pi_health_returns_structured_database_failure():
    from src.live_fetcher.market_data.supabase_storage import StorageError
    class Broken:
        def latest_pi_mt5_bar(self, symbol): raise StorageError('unavailable')
    result=build_local_pi_health(Broken(),now=datetime(2026,11,11,3,11,tzinfo=UTC))
    assert result['database']=='error' and result['status']=='error'


def test_local_rounds_api_reads_workbench_results_without_canonical_live_claim(monkeypatch):
    from src.live_fetcher.operations import workbench
    from src.live_fetcher.prediction.prediction_schedule import round_slots_for_date
    day='2026-11-11'
    slot=next(item for item in round_slots_for_date(datetime.fromisoformat(day).date())
              if item.task=='task2' and item.symbol=='ADVANC' and item.round=='morning')
    monkeypatch.setattr(workbench,'read',lambda *_a,**_kw:[{'mode':'PREVIEW','status':'COMPLETE','attempts':[
        {'attempt_id':'local-attempt','slot':slot.as_dict(),'status':'PASS','created_at':'2026-11-11T09:25:00+07:00',
         'result':{'inference':'PASS','execution_mode':'LOCAL_PREVIEW','release_id':'local-model',
                   'execution_started_at':'2026-11-11T09:24:00+07:00','operational_deadline_at':slot.deadline_at.isoformat(),
                   'output':{'label':'Up','probability_up':0.7},'input_quality':'HEALTHY',
                   'source_provenance':{'pi_securities_mt5':{'latest_receipt':'2026-11-11T09:20:00+07:00',
                       'latest_ingestion':'2026-11-11T09:20:01+07:00'}}}}]}])
    app=Application(storage=type('Store',(),{'base_url':'http://127.0.0.1:55441/rest/v1'})(),
                    fetch_action=None,fetch_secret='local-test')
    status,_content,body=app.handle('GET',f'/api/rounds?contract_version=cn340-two-round-v1&view=slots&date={day}',{})
    import json
    payload=json.loads(body)
    row=next(item for item in payload['slots'] if item['task']=='task2' and item['symbol']=='ADVANC' and item['round']=='morning')
    assert status==200 and payload['complete'] is True
    assert payload['data_scope']=='local_workbench_experimental' and len(payload['slots'])==8
    assert row['prediction']=={'label':'Up','probability_up':0.7}
    assert row['persistence_status']=='LOCAL_SAVED' and row['evaluation_eligibility']=='LOCAL_EXPERIMENTAL_ONLY'
    assert row['latest_attempt']['audit']['source_provenance']==[{'source':'pi_securities_mt5',
        'received_at':'2026-11-11T09:20:00+07:00','ingested_at':'2026-11-11T09:20:01+07:00'}]


def test_local_contract_metrics_route_uses_workbench_evaluation(monkeypatch):
    from src.live_fetcher.operations import workbench_evaluation
    calls={}
    def evaluation_read(**kwargs):
        calls.update(kwargs)
        return {'metrics':[{'cohort':'current_flexible',
        'task':'task2','round':'morning','symbol':'ADVANC','release_id':'r1','sample_size':1,
        'accuracy':1.0,'actual_source':'set_web_daily','actual_finality':'final','pending_reasons':{}}],
        'metric_coverage':{'current_flexible':{'selected':1}},
        'evaluation_history_count':1}
    monkeypatch.setattr(workbench_evaluation,'read',evaluation_read)
    app=Application(storage=type('Store',(),{'base_url':'http://127.0.0.1:55441/rest/v1'})(),
                    fetch_action=None,fetch_secret='local-test')
    status,_content,payload=app.handle('GET','/api/metrics?contract_version=cn340-two-round-v1',{})
    import json
    data=json.loads(payload)
    assert status==200 and data['complete'] is True
    assert data['data_scope']=='local_workbench_experimental'
    assert data['groups'][0]['n']==1 and data['metric_coverage']['current_flexible']['selected']==1
    assert (data['groups'][0]['actual_source'],data['groups'][0]['actual_finality'])==('set_web_daily','final')
    assert calls['through_text']==data['window']['to']


def test_local_read_review_route_uses_workbench_and_rejects_writes(monkeypatch):
    from src.live_fetcher.operations import workbench
    import json

    calls={}
    def candidate_history(from_day, through_day):
        calls['range']=(from_day,through_day)
        return {'status':'ok','history':[{'trade_date':'2026-11-12'}]}
    monkeypatch.setattr(workbench,'candidate_history',candidate_history)
    app=Application(storage=object(),fetch_action=None,fetch_secret='local-test')

    status,content_type,body=app.handle('GET','/api/review?from=2026-10-13&through=2026-11-12',{})
    assert status==200 and content_type=='application/json; charset=utf-8'
    assert json.loads(body)['history']==[{'trade_date':'2026-11-12'}]
    assert calls=={'range':('2026-10-13','2026-11-12')}

    before=dict(calls)
    status,_content_type,body=app.handle('POST','/api/review',{})
    assert status==405 and json.loads(body)['error']=='Read-only endpoint'
    assert calls==before


def test_local_candidate_history_assembles_selection_revisions_from_candidate_choices(monkeypatch):
    from src.live_fetcher.operations import workbench
    from datetime import date

    monkeypatch.setattr(workbench, '_psql', lambda _sql: '2026-11-12')
    def candidate_choices(day, round_name):
        assert day=='2026-11-12' and round_name=='both'
        slots=[]
        for round_name in ('morning','afternoon'):
            for task in ('task2','task3'):
                for symbol in ('ADVANC','KBANK'):
                    attempt_id=f'{round_name}-{task}-{symbol}'
                    event={'selection_event_id':f'event-{attempt_id}','trade_date':day,'round':round_name,
                        'task':task,'symbol':symbol,'revision_no':1,'attempt_id':attempt_id,
                        'candidate_at':'2026-11-12T08:00:00+07:00','recorded_at':'2026-11-12T08:01:00+07:00'}
                    slots.append({'attempts':[{'attempt_id':attempt_id,'mode':'PREVIEW','release_id':'release-a',
                        'snapshot_id':'snapshot-a','output':{'label':'Up'}}],
                        'selection_history':[event],'current':event})
        return {'slots':slots}
    monkeypatch.setattr(workbench, 'candidate_choices', candidate_choices)
    from src.live_fetcher.operations import workbench_evaluation
    def evaluation_read(**kwargs):
        assert kwargs=={'from_text':'2026-10-13','to_text':'2026-11-12'}
        return {'evaluations':[{'trade_date':'2026-11-12','round':'morning','task':'task2','symbol':'ADVANC',
            'outcome_status':'PRELIMINARY','outcome_created_at':'2026-11-12T09:00:00+07:00',
            'outcome':{'actual_value':120,'reference_value':100,
                'provenance':{'source':'set_web_daily','finality':'provisional',
                    'received_at':'2026-11-12T08:59:00+07:00'}}}]}
    monkeypatch.setattr(workbench_evaluation, 'read', evaluation_read)

    result=workbench.candidate_history('2026-10-13','2026-11-12')
    assert result['status']=='ok' and len(result['history'])==8
    assert result['selected_attempt_count']==8
    assert all(row['selection_state']=='current' and row['prediction']=={'label':'Up'}
        and row['mode']=='PREVIEW' and row['snapshot_id']=='snapshot-a' for row in result['history'])
    actual=next(row for row in result['history'] if row['task']=='task2' and row['symbol']=='ADVANC')
    assert (actual['actual'],actual['actual_status'],actual['actual_finality'],actual['actual_source'])==(
        'Up','PRELIMINARY','provisional','set_web_daily')
