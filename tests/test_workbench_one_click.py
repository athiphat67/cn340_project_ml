import hashlib
import json
from datetime import datetime

from src.live_fetcher.operations import workbench
from src.live_fetcher.prediction.prediction_schedule import THAI
from src.live_fetcher.operations.server import Application


def test_create_one_click_is_idempotent_and_validates_request(monkeypatch):
    job_id = "2e5971ea-1f78-4dee-a904-18f1307fb5ff"
    existing = {"trade_date":"2026-11-10", "round":"morning", "mode":"PREVIEW",
        "tasks":["task2","task3"], "symbols":["ADVANC","KBANK"],
        "sources":["pi_mt5","yahoo"], "status":"RUNNING"}
    submitted=[]
    monkeypatch.setattr(workbench,"ensure_schema",lambda:None)
    monkeypatch.setattr(workbench,"_psql",lambda sql:"EXISTING" if "with inserted" in sql else json.dumps(existing))
    monkeypatch.setattr(workbench,"_submit",lambda *args:submitted.append(args))
    request=("2026-11-10","morning","PREVIEW",["task2","task3"],["ADVANC","KBANK"],["pi_mt5","yahoo"],job_id)
    assert workbench.create_one_click(*request)=={"job_id":job_id,"status":"RUNNING"}
    assert submitted==[]
    try:
        workbench.create_one_click("2026-11-10","morning","PREVIEW",["task2","task2"],["ADVANC"],["pi_mt5"],job_id)
    except ValueError as error:
        assert "task selection" in str(error)
    else:
        raise AssertionError("duplicate task selection was accepted")


def test_one_click_pipeline_stages_local_results_without_hosted_delivery(monkeypatch):
    job_id="2e5971ea-1f78-4dee-a904-18f1307fb5ff"
    request={"trade_date":"2026-11-10","round":"morning","mode":"PREVIEW",
        "tasks":["task2","task3"],"symbols":["ADVANC","KBANK"],"sources":["pi_mt5"],
        "fetch_job_id":"fce8e671-7eb2-4f66-b663-c65a0de46e3c","run_id":"14f0e511-c980-4ee0-b953-7317ff158f8f","cancel_requested_at":None}
    statements=[]
    def psql(sql):
        statements.append(sql)
        if "select json_build_object('trade_date',trade_date" in sql and "fetch_job_id" in sql: return json.dumps(request)
        if "with inserted as" in sql: return "NEW"
        return ""
    run={"run_id":request["run_id"],"attempts":[{"status":"PASS"} for _ in range(4)]}
    monkeypatch.setattr(workbench,"_claim",lambda *args:True)
    monkeypatch.setattr(workbench,"_psql",psql)
    monkeypatch.setattr(workbench,"_fetch_data",lambda *args:None)
    monkeypatch.setattr(workbench,"read_fetch",lambda *args,**kwargs:[{"job_id":request["fetch_job_id"],"status":"COMPLETE","progress":{"pi_mt5":{"status":"PASS"}}}])
    monkeypatch.setattr(workbench,"readiness",lambda *args:(_ for _ in ()).throw(
        AssertionError('one-click prediction must not wait for readiness preflight')))
    monkeypatch.setattr(workbench,"_insert_run",lambda *args:"NEW:QUEUED")
    monkeypatch.setattr(workbench,"_run",lambda *args:None)
    monkeypatch.setattr(workbench,"_queue_local_deliveries",lambda _run_id:4)
    monkeypatch.setattr(workbench,"read",lambda *args,**kwargs:[run])
    workbench._run_one_click(job_id)
    assert any("stage='FETCH'" in sql for sql in statements)
    final=next(sql for sql in statements if "stage='LOCAL_READBACK'" in sql)
    assert "LOCAL_COMPLETE" in final
    assert "NOT_SENT_REQUIRES_SEPARATE_APPROVAL" in final
    assert 'DEFERRED_TO_SLOT_EXECUTION' in final
    assert "true" not in final.split("verified_live_eligible",1)[-1]


def test_late_live_one_click_runs_local_prediction_and_keeps_partial_slot_results(monkeypatch):
    job_id='2e5971ea-1f78-4dee-a904-18f1307fb5ff'
    request={'trade_date':'2026-11-12','round':'afternoon','mode':'LIVE',
        'tasks':['task2','task3'],'symbols':['ADVANC','KBANK'],'sources':['pi_mt5'],
        'fetch_job_id':'fce8e671-7eb2-4f66-b663-c65a0de46e3c',
        'run_id':'14f0e511-c980-4ee0-b953-7317ff158f8f','cancel_requested_at':None}
    class FrozenDateTime(datetime):
        @classmethod
        def now(cls,tz=None): return cls(2026,11,12,14,0,tzinfo=tz or THAI)
    statements=[];runs=[];readiness_calls=[];submitted=[]
    attempts=[{'status':'PASS','slot':{'round':'afternoon','task':'task2','symbol':'ADVANC'},
               'result':{'inference':'PASS','input_quality':'DEGRADED','fallback_used':True,
                         'local_input_read':{'mt5_symbols':['ADVANC'],'m1_rows':100,'d1_rows':20,
                             'storage_connect_seconds':0.03,'mt5_history_read_seconds':15.4}}},
              {'status':'BLOCKED','slot':{'round':'afternoon','task':'task2','symbol':'KBANK'},
               'result':{'inference':'BLOCKED','execution_error':'Task 2 contract feature missing'}},
              {'status':'PASS','slot':{'round':'afternoon','task':'task3','symbol':'ADVANC'},
               'result':{'inference':'PASS','input_quality':'HEALTHY','fallback_used':False}},
              {'status':'PASS','slot':{'round':'afternoon','task':'task3','symbol':'KBANK'},
               'result':{'inference':'PASS','input_quality':'HEALTHY','fallback_used':False}}]
    def psql(sql):
        statements.append(sql)
        if "select json_build_object('trade_date',trade_date" in sql and 'fetch_job_id' in sql:
            return json.dumps(request)
        if "select (mode='LIVE')::text" in sql: return 'true'
        if 'with inserted as' in sql: return 'NEW'
        return ''
    monkeypatch.setattr(workbench,'datetime',FrozenDateTime)
    monkeypatch.setattr(workbench,'_claim',lambda *args:True)
    monkeypatch.setattr(workbench,'_psql',psql)
    monkeypatch.setattr(workbench,'ensure_schema',lambda:None)
    monkeypatch.setattr(workbench,'_submit',lambda *args:submitted.append(args))
    monkeypatch.setattr(workbench,'_fetch_data',lambda *args:None)
    monkeypatch.setattr(workbench,'read_fetch',lambda *args,**kwargs:[
        {'job_id':request['fetch_job_id'],'status':'COMPLETE','progress':{'pi_mt5':{'status':'PASS'}}}])
    monkeypatch.setattr(workbench,'_cancel_requested',lambda *args:False)
    monkeypatch.setattr(workbench,'readiness',lambda *args:(readiness_calls.append(args) or {
        'counts':{'GOOD':3,'DEGRADED':1,'BLOCKED':0},'slots':[]}))
    monkeypatch.setattr(workbench,'_insert_run',lambda *args:(runs.append(args) or 'NEW:QUEUED'))
    monkeypatch.setattr(workbench,'_run',lambda *args:None)
    monkeypatch.setattr(workbench,'read',lambda *args,**kwargs:[{'run_id':runs[-1][0],'attempts':attempts}])
    monkeypatch.setattr(workbench,'_run_live_one_click',lambda *args:(_ for _ in ()).throw(
        AssertionError('late request must not enter the Canonical LIVE runner')))
    monkeypatch.setattr(workbench,'_queue_local_deliveries',lambda *args:(_ for _ in ()).throw(
        AssertionError('local-only fallback must not stage delivery')))

    app=Application(object(),None,'secret')
    status,_,body=app.handle('POST','/api/workbench/one-click',
        {'origin':'http://127.0.0.1:7860'},json.dumps({
            'date':request['trade_date'],'round':request['round'],'mode':'LIVE',
            'tasks':request['tasks'],'symbols':request['symbols'],'sources':request['sources'],
            'job_id':job_id}).encode())
    assert status==202 and json.loads(body)['status']=='QUEUED'
    assert submitted and submitted[0][0]=='one-click'
    submitted[0][2](*submitted[0][3:])

    assert readiness_calls==[]
    assert runs[0][3]=='PREVIEW'
    assert any("stage='LOCAL_READBACK'" in sql and "'LOCAL_PARTIAL'" in sql for sql in statements)
    final=next(sql for sql in statements if "stage='LOCAL_READBACK'" in sql)
    assert 'Canonical LIVE deadline has passed' in final
    assert 'NOT_ELIGIBLE' in final and 'NOT_SENT' in final
    assert 'verified_live_eligible' in final and 'false' in final
    assert 'mt5_history_read_seconds' in final and '15.4' in final


def test_on_time_live_one_click_keeps_existing_live_runner(monkeypatch):
    from datetime import timedelta
    from src.live_fetcher.prediction.prediction_schedule import load_round_policy, round_slots_for_date
    day='2026-11-12'
    slots=[slot for slot in round_slots_for_date(datetime.fromisoformat(day).date(),policy=load_round_policy())
           if slot.round=='afternoon']
    frozen=max(max(slot.receipt_cutoff_at,slot.inference_start_at) for slot in slots)+timedelta(seconds=1)
    class FrozenDateTime(datetime):
        @classmethod
        def now(cls,tz=None): return frozen.astimezone(tz or THAI)
    job_id='2e5971ea-1f78-4dee-a904-18f1307fb5ff'
    request={'trade_date':day,'round':'afternoon','mode':'LIVE','tasks':['task2','task3'],
        'symbols':['ADVANC','KBANK'],'sources':['pi_mt5'],'fetch_job_id':'fce8e671-7eb2-4f66-b663-c65a0de46e3c',
        'run_id':'14f0e511-c980-4ee0-b953-7317ff158f8f','cancel_requested_at':None}
    statements=[];runs=[];live_calls=[];local_calls=[]
    def psql(sql):
        statements.append(sql)
        if "select json_build_object('trade_date',trade_date" in sql and 'fetch_job_id' in sql:return json.dumps(request)
        if "select (mode='LIVE')::text" in sql:return 'true'
        if 'with inserted as' in sql:return 'NEW'
        return ''
    monkeypatch.setattr(workbench,'datetime',FrozenDateTime)
    monkeypatch.setattr(workbench,'_claim',lambda *args:True)
    monkeypatch.setattr(workbench,'_psql',psql)
    monkeypatch.setattr(workbench,'_fetch_data',lambda *args:None)
    monkeypatch.setattr(workbench,'read_fetch',lambda *args,**kwargs:[{'job_id':request['fetch_job_id'],'status':'COMPLETE'}])
    monkeypatch.setattr(workbench,'_cancel_requested',lambda *args:False)
    monkeypatch.setattr(workbench,'_insert_run',lambda *args:(runs.append(args) or 'NEW:QUEUED'))
    monkeypatch.setattr(workbench,'_run',lambda *args:local_calls.append(args))
    monkeypatch.setattr(workbench,'_run_live_one_click',lambda *args:(live_calls.append(args) or {
        'status':'AWAITING_APPROVAL','run_id':args[-1],'fetch_job_id':args[-2],
        'attempted':4,'inference_pass':4,'degraded':0,'blocked':0,'delivered':0,
        'delivery_status':'PENDING_APPROVAL','awaiting_approval':4,'verified_live_eligible':False,'rows':[]}))
    monkeypatch.setattr(workbench,'readiness',lambda *args:(_ for _ in ()).throw(
        AssertionError('LIVE readiness must not run inference or gate execution')))

    workbench._run_one_click(job_id)

    assert runs[0][3]=='LIVE' and len(live_calls)==1 and local_calls==[]
    final=next(sql for sql in statements if "stage='AWAITING_APPROVAL'" in sql)
    assert '"execution_mode":"LIVE"' in final
    assert 'NOT_VERIFIED' in final


def test_local_mock_delivery_readback_hashes_are_idempotent(monkeypatch):
    job_id="2e5971ea-1f78-4dee-a904-18f1307fb5ff"
    delivery_id="fce8e671-7eb2-4f66-b663-c65a0de46e3c"
    payload={"task":"task2","symbol":"ADVANC","verified_live_eligible":False}
    digest=hashlib.sha256(json.dumps(payload,separators=(",",":"),sort_keys=True).encode()).hexdigest()
    line=json.dumps({"delivery_id":delivery_id,"payload":payload,"payload_sha256":digest})
    statements=[]
    monkeypatch.setattr(workbench,"ensure_schema",lambda:None)
    monkeypatch.setattr(workbench,"read_one_click",lambda *args:[{"job_id":job_id,"run_id":"14f0e511-c980-4ee0-b953-7317ff158f8f"}])
    monkeypatch.setattr(workbench,"_psql",lambda sql:(statements.append(sql) or (line if "select json_build_object('delivery_id'" in sql else digest)))
    assert workbench.mock_local_delivery(job_id)=={"job_id":job_id,"mock_readback_count":1,"supabase_written":False}
    assert any("workbench_delivery_mock" in sql for sql in statements)


def test_delivery_staging_is_attempt_idempotent_and_marks_live_ineligible(monkeypatch):
    attempt={"run_id":"14f0e511-c980-4ee0-b953-7317ff158f8f","trade_date":"2026-11-09","mode":"HISTORICAL_REPLAY",
        "attempt_id":"fce8e671-7eb2-4f66-b663-c65a0de46e3c","slot":{"round":"morning","task":"task2","symbol":"ADVANC"},
        "status":"PASS","result":{"readiness":"DEGRADED","release_id":"release-1","snapshot_id":"snapshot-1","output":{"label":"Up"}}}
    statements=[]
    monkeypatch.setattr(workbench,"_psql",lambda sql:(statements.append(sql) or json.dumps(attempt)))
    assert workbench._queue_local_deliveries(attempt["run_id"])==1
    insert=next(sql for sql in statements if "insert into public.workbench_delivery_outbox" in sql)
    assert "on conflict(attempt_id) do nothing" in insert
    assert "NOT_SENT_REQUIRES_SEPARATE_APPROVAL" in insert
    assert 'verified_live_eligible":false' in insert


def test_dashboard_routes_keep_hosted_delivery_disabled(monkeypatch):
    monkeypatch.setattr(workbench,"create_one_click",lambda *args:{"job_id":"2e5971ea-1f78-4dee-a904-18f1307fb5ff","status":"QUEUED"})
    app=Application(object(),None,"secret")
    status,_,body=app.handle("POST","/api/workbench/one-click",{"origin":"http://127.0.0.1:7860"},
        json.dumps({"date":"2026-11-10","round":"morning"}).encode())
    result=json.loads(body)
    assert status==202
    assert result["hosted_delivery"]=="NOT_SENT_REQUIRES_SEPARATE_APPROVAL"
    assert result["verified_live_eligible"] is False
    status,_,body=app.handle("POST","/api/workbench/one-click",{"origin":"http://127.0.0.1:7861"},b"{}")
    assert status==401


def test_preview_routes_expose_read_only_previews_and_confirmed_local_selection(monkeypatch):
    calls=[]
    monkeypatch.setattr(workbench,'preview_snapshot',lambda *args,**kwargs:calls.append(('preview',args,kwargs)) or {
        'mode':'LOCAL_PREVIEW','preview_id':'ba62e3e1-daba-4dc4-98a3-fb169694e493',
        'database_results_written':False,'verified_live_eligible':False})
    monkeypatch.setattr(workbench,'save_selected_preview',lambda preview_id,selected_slots,*,confirm:
        calls.append(('save',preview_id,selected_slots,confirm)) or {'saved_count':len(selected_slots),'hosted_delivery':'NOT_SENT'})
    app=Application(object(),None,'secret')
    status,_,body=app.handle('POST','/api/workbench/preview',{'origin':'http://127.0.0.1:7860'},
        json.dumps({'date':'2026-11-10','round':'afternoon','input_policy':'LATEST_AVAILABLE',
                    'mode':'HISTORICAL_REPLAY'}).encode())
    assert status==200 and json.loads(body)['database_results_written'] is False
    assert calls[0][1][-1]=='LATEST_AVAILABLE'
    assert calls[0][2]['mode']=='HISTORICAL_REPLAY'
    status,_,body=app.handle('POST','/api/workbench/preview/save-selected',{'origin':'http://127.0.0.1:7860'},
        json.dumps({'preview_id':'ba62e3e1-daba-4dc4-98a3-fb169694e493','selected_slots':['afternoon/task2/ADVANC'],'confirm':True}).encode())
    assert status==200 and json.loads(body)['hosted_delivery']=='NOT_SENT'
    assert calls[1][0]=='save' and calls[1][-1] is True
    status,_,_=app.handle('POST','/api/workbench/preview/save-selected',{'origin':'http://127.0.0.1:7861'},b'{}')
    assert status==401


def test_preview_api_rejects_live_delivery_intent_instead_of_silently_running_preview():
    app=Application(object(),None,'secret')
    status,_,body=app.handle('POST','/api/workbench/preview',{'origin':'http://127.0.0.1:7860'},
        json.dumps({'date':'2026-11-12','round':'afternoon','mode':'LIVE'}).encode())
    assert status==400
    assert 'delivery intent' in json.loads(body)['error']


def test_live_dashboard_request_returns_conflict_when_write_approval_is_off(monkeypatch):
    def blocked(*_args):
        raise workbench.LiveExecutionBlocked("Hosted canonical writes are disabled pending separate approval")
    monkeypatch.setattr(workbench, "create_one_click", blocked)
    app=Application(object(),None,"secret")
    status,_,body=app.handle("POST","/api/workbench/one-click",{"origin":"http://127.0.0.1:7860"},
        json.dumps({"date":"2026-11-10","round":"morning","mode":"LIVE"}).encode())
    assert status==409
    assert "separate approval" in json.loads(body)["error"]


def test_health_recovery_does_not_reset_an_active_one_click(monkeypatch):
    job_id="2e5971ea-1f78-4dee-a904-18f1307fb5ff"
    statements=[];submitted=[]
    def psql(sql):
        statements.append(sql)
        if "from public.workbench_runs where status" in sql:
            return json.dumps({"id":"3235d0f7-ef73-4918-8da0-9e7080d9b781","status":"RUNNING","cancel_requested_at":None})
        if "from public.workbench_one_click_jobs where status" in sql:
            return json.dumps({"id":job_id,"status":"RUNNING"})
        return ""
    monkeypatch.setattr(workbench,"ensure_schema",lambda:None)
    monkeypatch.setattr(workbench,"_psql",psql)
    monkeypatch.setattr(workbench,"_submit",lambda *args:submitted.append(args))
    assert workbench.recover(startup=False)=={"runs":0,"fetch_jobs":0,"cancelled":0}
    assert submitted==[]
    assert not any("set status='QUEUED'" in statement for statement in statements)
