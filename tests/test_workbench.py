import csv
import json
from io import StringIO
from types import SimpleNamespace

from src.live_fetcher.operations import workbench


def test_retry_of_existing_run_is_idempotent(monkeypatch):
    run_id = "2e5971ea-1f78-4dee-a904-18f1307fb5ff"
    submitted = []
    monkeypatch.setattr(workbench, "ensure_schema", lambda: None)
    monkeypatch.setattr(workbench, "_insert_run", lambda *args: "EXISTING:COMPLETE")
    monkeypatch.setattr(workbench, "_psql", lambda _: "true")
    monkeypatch.setattr(workbench._POOL, "submit", lambda *args: submitted.append(args))

    result = workbench.create(
        "2026-11-09", "both", "HISTORICAL_REPLAY", ["task2", "task3"],
        ["ADVANC", "KBANK"], run_id,
    )

    assert result == {"run_id": run_id, "status": "COMPLETE"}
    assert submitted == []


def test_create_rejects_invalid_or_empty_slot_selection(monkeypatch):
    monkeypatch.setattr(workbench, "ensure_schema", lambda: None)
    for tasks, symbols in [([], ["ADVANC"]), (["task2", "task2"], ["ADVANC"]),
                           (["task9"], ["ADVANC"]), (["task2"], [])]:
        try:
            workbench.create("2026-11-09", "morning", "PREVIEW", tasks, symbols)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid slot selection was accepted")


def test_create_rejects_non_uuid_run_id(monkeypatch):
    monkeypatch.setattr(workbench, "ensure_schema", lambda: None)
    try:
        workbench.create("2026-11-09", "morning", "PREVIEW", run_id="not-a-uuid")
    except ValueError as error:
        assert "UUID" in str(error)
    else:
        raise AssertionError("invalid run id was accepted")


def test_fetch_retry_with_same_job_id_does_not_enqueue_duplicate(monkeypatch):
    job_id = "ff8ca06b-99e4-42cb-a065-677832fce32d"
    outcomes = iter(["NEW:QUEUED", "EXISTING:RUNNING", "true"])
    submitted = []
    monkeypatch.setattr(workbench, "ensure_schema", lambda: None)
    monkeypatch.setattr(workbench, "_psql", lambda _: next(outcomes))
    monkeypatch.setattr(workbench._POOL, "submit", lambda *args: submitted.append(args))
    selection = ("2026-11-09", "both", "HISTORICAL_REPLAY", ["task2", "task3"],
                 ["ADVANC", "KBANK"], ["pi_mt5", "yahoo"])

    created = workbench.create_fetch(*selection, job_id)
    retried = workbench.create_fetch(*selection, job_id)

    assert created == {"job_id": job_id, "status": "QUEUED"}
    assert retried == {"job_id": job_id, "status": "RUNNING"}
    assert len(submitted) == 1


def test_fetch_retry_rejects_same_id_with_different_selection(monkeypatch):
    monkeypatch.setattr(workbench, "ensure_schema", lambda: None)
    monkeypatch.setattr(workbench, "_psql", lambda sql: "EXISTING:COMPLETE" if "with inserted" in sql else "false")
    try:
        workbench.create_fetch("2026-11-09", "morning", "PREVIEW", ["task2"],
                               ["ADVANC"], ["pi_mt5"], "ff8ca06b-99e4-42cb-a065-677832fce32d")
    except ValueError as error:
        assert "different fetch request" in str(error)
    else:
        raise AssertionError("idempotency key was accepted for a different request")


def test_one_fetch_source_failure_keeps_successful_source_readback(monkeypatch):
    statements = []
    commands = []
    job_id = "ff8ca06b-99e4-42cb-a065-677832fce32d"
    def psql(sql):
        statements.append(sql)
        if "select (cancel_requested_at is not null)" in sql:
            return "false"
        if "returning job_id" in sql:
            return job_id
        return ""
    def run(command, **_):
        commands.append(command)
        if "-c" in command:
            return SimpleNamespace(returncode=1, stdout="", stderr="Yahoo unavailable")
        return SimpleNamespace(returncode=0, stdout='{"stage":"MT5_PERSIST_READBACK","status":"PASS","readback_rows":12}\n', stderr="")
    monkeypatch.setattr(workbench, "_psql", psql)
    monkeypatch.setattr(workbench.subprocess, "run", run)

    workbench._fetch_data("ff8ca06b-99e4-42cb-a065-677832fce32d", "2026-11-09", "morning",
                          "HISTORICAL_REPLAY", ["task2"], ["ADVANC"], ["pi_mt5", "yahoo"])

    assert len(commands) == 2
    assert "set status='PARTIAL'" in statements[-1]
    progress_update = next(sql for sql in statements if "set progress=" in sql and '"yahoo":{"status":"BLOCKED"' in sql)
    assert '"pi_mt5":{"status":"PASS"' in progress_update
    assert '"yahoo":{"status":"BLOCKED","reason":"Yahoo unavailable"}' in progress_update


def test_worker_exits_when_another_backend_already_claimed_job(monkeypatch):
    statements = []
    commands = []
    def psql(sql):
        statements.append(sql)
        if "select (cancel_requested_at is not null)" in sql:
            return "false"
        if "returning run_id" in sql or "returning job_id" in sql:
            return ""
        return ""
    monkeypatch.setattr(workbench, "_psql", psql)
    monkeypatch.setattr(workbench.subprocess, "run", lambda *args, **kwargs: commands.append(args))

    workbench._run("run-1", "2026-11-09", "morning", "HISTORICAL_REPLAY", ["task2"], ["ADVANC"])
    workbench._fetch_data("job-1", "2026-11-09", "morning", "HISTORICAL_REPLAY",
                          ["task2"], ["ADVANC"], ["pi_mt5"])

    claims = [sql for sql in statements if "returning run_id" in sql or "returning job_id" in sql]
    assert len(claims) == 2
    assert all("status='QUEUED' and cancel_requested_at is null" in sql for sql in claims)
    assert commands == []


def test_existing_run_id_rejects_changed_prediction_selection(monkeypatch):
    monkeypatch.setattr(workbench, "ensure_schema", lambda: None)
    monkeypatch.setattr(workbench, "_insert_run", lambda *args: "EXISTING:COMPLETE")
    monkeypatch.setattr(workbench, "_psql", lambda _: "false")
    try:
        workbench.create("2026-11-09", "morning", "PREVIEW", ["task2"], ["ADVANC"],
                         "ff8ca06b-99e4-42cb-a065-677832fce32d")
    except ValueError as error:
        assert "different prediction request" in str(error)
    else:
        raise AssertionError("run id was accepted for a different selection")


def test_candidate_selection_is_confirmation_and_revision_guarded(monkeypatch):
    event='{"trade_date":"2026-11-10","round":"morning","task":"task3","symbol":"KBANK","revision_no":1,"attempt_id":"2e5971ea-1f78-4dee-a904-18f1307fb5ff","selected_at":"2026-11-10T02:30:00+00:00","recorded_at":"2026-11-10T02:30:00+00:00","candidate_at":"2026-11-10T02:20:00+00:00","candidate_time_source":"attempt_finished_at"}'
    statements=[]
    monkeypatch.setattr(workbench,'ensure_schema',lambda:None)
    monkeypatch.setattr(workbench,'_psql',lambda sql:(statements.append(sql) or event))
    result=workbench.select_candidate('2026-11-10','morning','task3','KBANK',
        '2e5971ea-1f78-4dee-a904-18f1307fb5ff',0,confirm=True)
    assert result['revision_no']==1
    assert 'pg_advisory_xact_lock' in statements[0]
    assert 'candidate_revision_conflict' in statements[0]
    assert 'insert into public.workbench_candidate_selection_events' in statements[0]
    assert 'candidate_at' in statements[0] and 'recorded_at' in statements[0]
    assert "result->>'attempt_finished_at'" in statements[0]
    assert 'update public.workbench_candidate_selection_events' not in statements[0]


def test_candidate_selection_rejects_missing_confirmation_without_database_access(monkeypatch):
    monkeypatch.setattr(workbench,'_psql',lambda *_:(_ for _ in ()).throw(AssertionError('database called')))
    try:
        workbench.select_candidate('2026-11-10','morning','task3','KBANK',
            '2e5971ea-1f78-4dee-a904-18f1307fb5ff',0)
    except ValueError as error:
        assert 'confirmation' in str(error)
    else:
        raise AssertionError('selection without confirmation was accepted')


def test_candidate_choices_use_output_time_for_deadline_and_keep_recorded_time(monkeypatch):
    import json
    attempt={"attempt_id":"2e5971ea-1f78-4dee-a904-18f1307fb5ff","run_id":"run",
        "slot":{"trade_date":"2026-11-10","round":"morning","task":"task3","symbol":"KBANK"},
        "result":{"inference":"PASS","output":{"predicted_close":243},"release_id":"r1"},
        "created_at":"2026-11-10T02:00:00+00:00"}
    event={"trade_date":"2026-11-10","round":"morning","task":"task3","symbol":"KBANK",
        "revision_no":1,"attempt_id":attempt['attempt_id'],"selected_at":"2026-11-10T03:00:00+00:00",
        "recorded_at":"2026-11-10T03:00:00+00:00","candidate_at":"2026-11-10T02:20:00+00:00",
        "candidate_time_source":"attempt_finished_at"}
    responses=iter([json.dumps(attempt),json.dumps(event)])
    monkeypatch.setattr(workbench,'ensure_schema',lambda:None)
    monkeypatch.setattr(workbench,'_psql',lambda *_:next(responses))
    result=workbench.candidate_choices('2026-11-10')
    slot=next(item for item in result['slots'] if item['task']=='task3' and item['symbol']=='KBANK')
    assert result['operational_policy_id']=='cn340-local-first-v1'
    assert slot['deadline_at']=='2026-11-10T09:30:00+07:00'
    assert slot['current']['revision_no']==1
    assert slot['at_deadline']['attempt_id']==attempt['attempt_id']
    assert slot['selection_history']==[event]


def test_new_workbench_run_always_queues_all_four_slots(monkeypatch):
    monkeypatch.setattr(workbench,"ensure_schema",lambda:None)
    calls=[]
    monkeypatch.setattr(workbench,"_insert_run",lambda *args:(calls.append(args) or "NEW:QUEUED"))
    monkeypatch.setattr(workbench,"_submit",lambda *args:True)
    result=workbench.create("2026-11-10","morning","PREVIEW",["task2"],["ADVANC"])
    assert result["status"]=="QUEUED"
    assert calls[0][4]==["task2","task3"] and calls[0][5]==["ADVANC","KBANK"]


def test_worker_submit_is_singleton_for_same_durable_job(monkeypatch):
    scheduled, active = set(), set()
    submitted, calls = [], []
    monkeypatch.setattr(workbench, "_SCHEDULED", scheduled)
    monkeypatch.setattr(workbench, "_ACTIVE", active)
    monkeypatch.setattr(workbench._POOL, "submit", lambda callback: submitted.append(callback))

    assert workbench._submit("run", "run-1", lambda: calls.append("ran")) is True
    assert workbench._submit("run", "run-1", lambda: calls.append("duplicate")) is False
    assert len(submitted) == 1
    submitted[0]()
    assert calls == ["ran"]
    assert not scheduled and not active


def test_recovery_resubmits_persisted_run_and_fetch_once(monkeypatch):
    run_id, job_id = "run-1", "job-1"
    rows = {
        "workbench_runs where status": [{"id": run_id, "status": "RUNNING", "cancel_requested_at": None}],
        "workbench_data_jobs where status": [{"id": job_id, "status": "QUEUED", "cancel_requested_at": None}],
        "from public.workbench_runs where run_id": {"trade_date":"2026-11-09","round":"both","mode":"HISTORICAL_REPLAY","tasks":["task2"],"symbols":["ADVANC"]},
        "from public.workbench_data_jobs where job_id": {"trade_date":"2026-11-09","round":"both","mode":"HISTORICAL_REPLAY","tasks":["task2"],"symbols":["ADVANC"],"sources":["yahoo"]},
    }
    statements, submitted = [], []
    def psql(sql):
        statements.append(sql)
        for needle, value in rows.items():
            if needle in sql:
                return json.dumps(value) if isinstance(value, dict) else "\n".join(json.dumps(row) for row in value)
        return ""
    monkeypatch.setattr(workbench, "ensure_schema", lambda: None)
    monkeypatch.setattr(workbench, "_SCHEDULED", set())
    monkeypatch.setattr(workbench, "_psql", psql)
    monkeypatch.setattr(workbench, "_submit", lambda *args: submitted.append(args) or True)

    result = workbench.recover()

    assert result == {"runs": 1, "fetch_jobs": 1, "cancelled": 0}
    assert [call[0] for call in submitted] == ["run", "fetch"]
    assert any("Resumed after backend restart" in sql for sql in statements)


def test_export_keeps_model_identity_provenance_and_warnings(monkeypatch):
    result = {"release_id":"release-v9","snapshot_id":"snap-1","output":{"predicted_close":339},
              "warning":"approved fallback","source_provenance":{"yahoo_finance":{"count":21}},
              "required_inputs":[{"source":"yahoo_finance"}],"readiness":"DEGRADED"}
    run = {"run_id":"run-1","trade_date":"2026-11-09","mode":"HISTORICAL_REPLAY","status":"COMPLETE",
           "attempts":[{"attempt_id":"attempt-1","slot":{"round":"morning","task":"task3","symbol":"ADVANC"},
                         "status":"PASS","result":result,"created_at":"2026-11-10T04:00:00+07:00"}]}
    monkeypatch.setattr(workbench, "read", lambda *_args, **_kwargs: [run])
    monkeypatch.setattr(workbench, "read_fetch", lambda *_args, **_kwargs: [])

    document = json.loads(workbench.export("2026-11-09", "json"))
    rows = list(csv.DictReader(StringIO(workbench.export("2026-11-09", "csv"))))

    assert document["runs"][0]["attempts"][0]["result"]["source_provenance"] == result["source_provenance"]
    assert rows[0]["release_id"] == "release-v9"
    assert rows[0]["source_provenance"] == json.dumps(result["source_provenance"], ensure_ascii=False)
    assert "approved fallback" in rows[0]["warnings"]


def test_live_child_recovery_never_calls_preview_executor(monkeypatch):
    statements=[];submitted=[]
    def psql(sql):
        statements.append(sql)
        if 'workbench_runs where status' in sql:
            return json.dumps({'id':'live-child','status':'QUEUED','cancel_requested_at':None})
        if 'from public.workbench_runs where run_id' in sql:
            return json.dumps({'trade_date':'2026-11-10','round':'morning','mode':'LIVE','tasks':['task2'],'symbols':['ADVANC']})
        return ''
    monkeypatch.setattr(workbench,'ensure_schema',lambda:None)
    monkeypatch.setattr(workbench,'_psql',psql)
    monkeypatch.setattr(workbench,'_submit',lambda *args:submitted.append(args))
    workbench.recover()
    assert not submitted
    assert any("status='INTERRUPTED'" in sql for sql in statements)


def test_isolated_preview_returns_outputs_without_database_mutation(monkeypatch):
    from types import SimpleNamespace
    row={'trade_date':'2026-11-10','task':'task2','symbol':'ADVANC','round':'morning','inference':'PASS','output':{'label':'Up'}}
    monkeypatch.setattr(workbench,'_psql',lambda *_:pytest.fail('preview wrote database'))
    monkeypatch.setattr(workbench.subprocess,'run',lambda *a,**kw:SimpleNamespace(stdout=json.dumps(row),stderr=''))
    result=workbench.preview_snapshot('2026-11-10','morning',['task2'],['ADVANC'],check_only=True)
    assert result['database_results_written'] is False
    assert len(result['slots'])==4
    assert result['slots'][0]=={**row,'reason_text':None,'warning_text':None} and sum(slot['inference']=='BLOCKED' for slot in result['slots'])==3


def test_preview_autosaves_success_and_failed_attempts_with_one_run_id(monkeypatch):
    rows=[{'task':'task2','symbol':'ADVANC','round':'afternoon','inference':'PASS',
           'trade_date':'2026-11-10','output':{'label':'Up'},'snapshot_id':'a'*64,'release_id':'release'},
          {'task':'task3','symbol':'ADVANC','round':'afternoon','trade_date':'2026-11-10','inference':'BLOCKED','output':None},
          {'task':'task2','symbol':'KBANK','round':'afternoon','trade_date':'2026-11-10','inference':'PASS','output':{'label':'Not Up'}},
          {'task':'task3','symbol':'KBANK','round':'afternoon','trade_date':'2026-11-10','inference':'PASS','output':{'predicted_close':321.0}}]
    saved=[]
    monkeypatch.setattr(workbench,'ensure_schema',lambda:None)
    monkeypatch.setattr(workbench,'_insert_run',lambda *a:'NEW:QUEUED')
    def psql(sql):
        if 'select result from public.workbench_attempts' in sql:
            attempt=next(item for item in saved if item['attempt_id'] in sql)
            return json.dumps(attempt)
        if 'select count(*) from public.workbench_attempts' in sql:return str(len(saved))
        return '1'
    monkeypatch.setattr(workbench,'_psql',psql)
    monkeypatch.setattr(workbench,'_persist_preview_attempt',lambda run_id,row,mode:saved.append({**row,'run_mode':'PREVIEW','hosted_write_status':'NOT_SENT_REQUIRES_SEPARATE_APPROVAL'}))
    monkeypatch.setattr(workbench,'_run_preview_command',lambda *args: rows)
    result=workbench.preview_snapshot('2026-11-10','afternoon',['task2','task3'],['ADVANC','KBANK'])
    assert len(saved)==4 and all(row['run_id']==result['run_id'] for row in saved)
    assert [row['inference'] for row in result['slots']]==['PASS','PASS','BLOCKED','PASS']
    assert len({row['attempt_id'] for row in result['slots']})==4
    assert result['save_status']=='SAVED' and result['database_results_written'] is True
    assert result['saved_count']==4 and result['predictions_saved_count']==3 and result['hosted_delivery']=='NOT_SENT'


def test_preview_save_failure_retains_outputs_for_export(monkeypatch):
    row={'task':'task2','symbol':'ADVANC','round':'afternoon','trade_date':'2026-11-10','inference':'PASS','output':{'label':'Up'}}
    monkeypatch.setattr(workbench,'ensure_schema',lambda:(_ for _ in ()).throw(RuntimeError('local database unavailable')))
    monkeypatch.setattr(workbench,'_run_preview_command',lambda *a:[row])
    result=workbench.preview_snapshot('2026-11-10','afternoon',['task2'],['ADVANC'])
    assert result['save_status']=='FAILED' and result['database_results_written'] is False
    assert result['slots'][0]['output']==row['output'] and 'local database unavailable' in result['save_error']


def test_local_run_after_operational_deadline_is_saved_and_marked_late(monkeypatch):
    from datetime import datetime
    from src.live_fetcher.prediction.prediction_schedule import THAI
    class FrozenDateTime(datetime):
        @classmethod
        def now(cls,tz=None): return cls(2026,11,10,10,0,tzinfo=tz or THAI)
    monkeypatch.setattr(workbench,'datetime',FrozenDateTime)
    monkeypatch.setattr(workbench,'ensure_schema',lambda:None)
    monkeypatch.setattr(workbench,'_insert_run',lambda *a:'NEW:QUEUED')
    monkeypatch.setattr(workbench,'_persist_preview_attempt',lambda *a:None)
    monkeypatch.setattr(workbench,'_psql',lambda sql:'4' if 'select count(*)' in sql else '1')
    row={'trade_date':'2026-11-10','round':'morning','task':'task2','symbol':'ADVANC',
         'inference':'PASS','output':{'label':'Up'},'temporal_classification':'ROUND_AS_OF'}
    ran=[]
    def execute(*args):
        ran.append(args);return [{**row,'task':args[2][0],'symbol':args[3][0]}]
    monkeypatch.setattr(workbench,'_run_preview_command',execute)

    result=workbench.preview_snapshot('2026-11-10','morning',['task2'],['ADVANC'])

    assert len(ran)==1
    assert result['save_status']=='SAVED'
    assert result['slots'][0]['run_timing_status']=='LATE'
    assert result['slots'][0]['operational_deadline_at'].startswith('2026-11-10T09:30:00')
    assert result['slots'][0]['temporal_classification']=='LATE_ROUND_AS_OF'


def test_one_slot_timeout_does_not_hide_or_block_sibling_attempts(monkeypatch):
    from types import SimpleNamespace
    from subprocess import TimeoutExpired
    rows=[{'trade_date':'2026-11-10','round':'morning','task':task,'symbol':symbol,
           'snapshot_id':f'{task}-{symbol}','inference':'PASS','output':{'label':'Up'}}
          for task in ('task2','task3') for symbol in ('ADVANC','KBANK')]
    def command(command,**kwargs):
        if '--readiness-only' in command:
            return SimpleNamespace(stdout='\n'.join(json.dumps(row) for row in rows),stderr='')
        failed={**rows[0],'inference':'BLOCKED','output':None,'reason':'supported timeout for this slot'}
        return SimpleNamespace(stdout='\n'.join(json.dumps(row) for row in [failed,*rows[1:]]),stderr='')
    monkeypatch.setattr(workbench.subprocess,'run',command)
    monkeypatch.setattr(workbench,'ensure_schema',lambda:None)
    monkeypatch.setattr(workbench,'_insert_run',lambda *a:'NEW:QUEUED')
    saved=[]
    monkeypatch.setattr(workbench,'_persist_preview_attempt',lambda run_id,row,mode:saved.append(dict(row)))
    monkeypatch.setattr(workbench,'_psql',lambda sql:str(len(saved)) if 'select count(*)' in sql else '1')

    ready=workbench.preview_snapshot('2026-11-10','morning',['task2','task3'],['ADVANC','KBANK'],check_only=True)
    result=workbench.preview_snapshot('2026-11-10','morning',['task2','task3'],['ADVANC','KBANK'],
        readiness_id=ready['preview_id'])

    assert len(result['slots'])==4 and len(saved)==4
    failed=next(row for row in result['slots'] if row['task']=='task2' and row['symbol']=='ADVANC')
    assert failed['inference']=='BLOCKED' and 'timeout' in failed['reason']
    assert sum(row['inference']=='PASS' for row in result['slots'])==3
    assert result['save_status']=='SAVED' and result['saved_count']==4


def test_worker_batches_history_read_and_keeps_sibling_slot_after_execution_error(monkeypatch):
    from types import SimpleNamespace
    run_id='6813c179-17b6-4b12-9d52-19e9b268c041'
    calls=[];saved=[];statements=[]
    def command(command,**kwargs):
        calls.append(command)
        rows=[
            {'trade_date':'2026-11-10','round':'morning','task':'task2','symbol':'ADVANC',
             'inference':'BLOCKED','output':None,'reason':'model feature unavailable'},
            {'trade_date':'2026-11-10','round':'morning','task':'task3','symbol':'ADVANC',
             'inference':'PASS','output':{'predicted_close':321.0}},
        ]
        return SimpleNamespace(stdout='\n'.join(json.dumps(row) for row in rows),stderr='',returncode=0)
    monkeypatch.setattr(workbench,'_cancel_requested',lambda *_:False)
    monkeypatch.setattr(workbench,'_claim',lambda *_:True)
    monkeypatch.setattr(workbench,'_psql',lambda sql:(statements.append(sql) or '[]'))
    monkeypatch.setattr(workbench.subprocess,'run',command)
    monkeypatch.setattr(workbench,'_persist_preview_attempt',lambda rid,row,mode:saved.append(dict(row)))

    workbench._run(run_id,'2026-11-10','morning','PREVIEW',['task2','task3'],['ADVANC'])

    assert len(calls)==1 and '--round' in calls[0] and len(saved)==2
    assert [row['inference'] for row in saved]==['BLOCKED','PASS']
    assert 'model feature unavailable' in saved[0]['execution_error']
    assert all(row['run_id']==run_id and row['attempt_started_at'] and row['attempt_finished_at'] for row in saved)
    assert all(row['operational_policy_id']=='cn340-local-first-v1' for row in saved)
    assert any("status='COMPLETE'" in sql for sql in statements)


def test_preview_command_preserves_local_history_read_timing_for_diagnostics(monkeypatch):
    from types import SimpleNamespace
    timing={'mt5_symbols':['ADVANC','KBANK'],'m1_rows':80776,'d1_rows':770,
            'storage_connect_seconds':0.03,'mt5_history_read_seconds':15.4}
    slot={'trade_date':'2026-11-10','round':'morning','task':'task2','symbol':'ADVANC',
          'inference':'PASS','output':{'label':'Up'}}
    output='\n'.join(json.dumps(row) for row in [
        {'stage':'PERSISTED_INPUTS',**timing},slot])
    monkeypatch.setattr(workbench.subprocess,'run',
        lambda *_args,**_kwargs:SimpleNamespace(stdout=output,stderr='',returncode=0))

    result=workbench._run_preview_command([], '2026-11-10','morning',['task2'],['ADVANC'])

    assert result[0]['local_input_read']==timing


def test_retry_save_reuses_run_and_attempt_ids_without_rerunning_models(monkeypatch):
    import time
    preview_id='feef736b-f62c-46f6-9309-91874b19ae2c'
    run_id='2cda4739-f86c-4581-9aca-18aa8ae71f03'
    rows=[{'round':'morning','task':task,'symbol':symbol,'run_id':run_id,
           'attempt_id':f'{task}-{symbol}','inference':'PASS','output':{'label':'Up'}}
          for task in ('task2','task3') for symbol in ('ADVANC','KBANK')]
    preview={'run_id':run_id,'trade_date':'2026-11-10','generated_at':'2026-11-10T08:50:00+07:00',
             'execution_mode':'LOCAL_PREVIEW','selection':{'round':'morning','tasks':['task2','task3'],
             'symbols':['ADVANC','KBANK']},'slots':rows}
    monkeypatch.setitem(workbench._PREVIEW_CACHE,preview_id,(time.monotonic(),preview))
    monkeypatch.setattr(workbench,'ensure_schema',lambda:None)
    monkeypatch.setattr(workbench,'_insert_run',lambda *args:'EXISTING:FAILED')
    monkeypatch.setattr(workbench,'_persist_preview_attempt',lambda rid,row,mode:saved.append((rid,row['attempt_id'])) )
    monkeypatch.setattr(workbench,'_psql',lambda sql:'4' if 'select count(*)' in sql else '1')
    monkeypatch.setattr(workbench.subprocess,'run',lambda *a,**kw:pytest.fail('retry must not infer'))
    saved=[]

    result=workbench.retry_preview_save(preview_id)

    assert result=={'run_id':run_id,'status':'COMPLETE','saved_count':4,
                    'predictions_saved_count':4,'hosted_delivery':'NOT_SENT'}
    assert saved==[(run_id,row['attempt_id']) for row in rows]


def test_local_retry_save_endpoint_uses_cached_run_without_hosted_write(monkeypatch):
    from src.live_fetcher.operations.server import Application
    monkeypatch.setattr(workbench,'retry_preview_save',lambda preview_id:{
        'run_id':'2cda4739-f86c-4581-9aca-18aa8ae71f03','status':'COMPLETE','saved_count':4,
        'predictions_saved_count':3,'hosted_delivery':'NOT_SENT'})
    app=Application(storage=object(),fetch_action=None,fetch_secret='local')
    status,_,body=app.handle('POST','/api/workbench/preview/retry-save',
        {'origin':'http://127.0.0.1:7860'},json.dumps({'preview_id':'preview-id'}).encode())
    assert status==200 and json.loads(body)['hosted_delivery']=='NOT_SENT'


def test_local_launcher_never_loads_hosted_environment_files():
    from pathlib import Path
    script=Path('scripts/run_live_fetcher_local.sh').read_text()
    assert 'set -a' not in script and 'LIVE_FETCHER_ENV_FILE' not in script and '. "$env_file"' not in script
    assert 'SUPABASE_SERVICE_ROLE_KEY' in script
    assert '.venv/bin/python' in script and '127.0.0.1:55441' in script


def test_readiness_reports_local_handoff_failure_from_stdout(monkeypatch):
    from types import SimpleNamespace
    failure = 'Supabase request failed with HTTP 401'
    output = json.dumps({'stage': 'LOCAL_DATA_HANDOFF', 'status': 'BLOCKED', 'reason': failure})
    commands=[]
    def run(command, **kwargs):
        commands.append(command)
        return SimpleNamespace(stdout=output, stderr='', returncode=1)
    monkeypatch.setattr(workbench.subprocess, 'run', run)
    result = workbench.readiness('2026-11-11', 'morning', 'PREVIEW', ['task2'], ['ADVANC'])
    assert '--readiness-only' in commands[0]
    assert result['slots'][0]['reason'] == failure
    assert result['counts']['BLOCKED'] == 1


def test_degraded_readiness_is_diagnostic_only_and_does_not_fake_inference(monkeypatch):
    row={'trade_date':'2026-11-11','round':'morning','task':'task2','symbol':'ADVANC',
         'inference':'NOT_RUN','readiness':'DEGRADED','input_quality':'DEGRADED',
         'input_diagnostics':[{'source':'pi_securities_mt5','status':'PARTIAL'}]}
    commands=[]
    monkeypatch.setattr(workbench,'_run_preview_command',
        lambda command,*args:(commands.append(command) or [dict(row)]))

    result=workbench.readiness('2026-11-11','morning','PREVIEW',['task2'],['ADVANC'])

    assert '--readiness-only' in commands[0]
    assert result['slots'][0]['inference']=='NOT_RUN'
    assert result['slots'][0]['readiness']=='DEGRADED'
    assert result['slots'][0]['missing_inputs']==row['input_diagnostics']
    assert result['counts']=={'GOOD':0,'DEGRADED':1,'BLOCKED':0}


def test_slot_audit_records_data_quality_fallback_model_and_execution_error():
    successful={'inference':'PASS','input_quality':'DEGRADED',
        'release_id':'release-v9','snapshot_id':'snapshot-1',
        'source_provenance':{'pi_securities_mt5':{'latest_event':'2026-11-11T12:29:00+07:00'}},
        'input_diagnostics':[{'source':'pi_securities_mt5','status':'PARTIAL'}],
        'output':{'input_warning':'authorized fallback used',
                  'model_metadata':{'actual_model':'task3-v9','model':'fallback-v1'}}}
    failed=workbench._failed_slot('2026-11-11','afternoon','task2','KBANK','model feature missing')

    audited=workbench._annotate_slot_execution(successful)

    assert audited['fallback_used'] is True
    assert audited['model_metadata']['actual_model']=='task3-v9'
    assert audited['input_quality']=='DEGRADED'
    assert audited['snapshot_id']=='snapshot-1'
    assert audited['source_provenance']['pi_securities_mt5']['latest_event']
    assert failed['fallback_used'] is None and failed['model_metadata'] is None
    assert failed['execution_error']=='model feature missing'


def test_retry_same_local_preview_does_not_duplicate_saved_attempts(monkeypatch):
    import time
    preview_id='6d1929db-6dfd-4a43-b4d0-14fcb5933ca2'
    row={'round':'afternoon','task':'task2','symbol':'ADVANC','inference':'PASS',
         'output':{'label':'Up'},'snapshot_id':'a'*64,'release_id':'model'}
    monkeypatch.setitem(workbench._PREVIEW_CACHE,preview_id,
        (time.monotonic(),{'trade_date':'2026-11-10','slots':[row]}))
    monkeypatch.setattr(workbench,'ensure_schema',lambda:None)
    calls=[]
    def insert(*args):
        calls.append(args)
        return 'NEW:QUEUED' if len(calls)==1 else 'EXISTING:COMPLETE'
    statements=[]
    monkeypatch.setattr(workbench,'_insert_run',insert)
    monkeypatch.setattr(workbench,'_psql',lambda sql:(statements.append(sql) or '1'))
    monkeypatch.setattr(workbench,'read',lambda *_a,**_kw:[{'run_id':calls[0][0],
        'status':'COMPLETE','attempts':[{'result':row}]}])
    first=workbench.save_selected_preview(preview_id,['afternoon/task2/ADVANC'],confirm=True)
    before=len(statements)
    second=workbench.save_selected_preview(preview_id,['afternoon/task2/ADVANC'],confirm=True)
    assert first['run_id']==second['run_id'] and second['saved_count']==1
    assert len(statements)==before and not any('workbench_delivery_outbox' in sql for sql in statements)


def test_readiness_snapshot_change_is_kept_visible_in_saved_run(monkeypatch):
    commands=[]
    row={'trade_date':'2026-11-10','task':'task2','symbol':'ADVANC','round':'morning','snapshot_id':'a'*64,
         'adapter':'PASS','inference':'PASS','output':{'label':'Up'}}
    def run(command,**kwargs):
        commands.append(command)
        return SimpleNamespace(stdout=json.dumps(row),stderr='')
    monkeypatch.setattr(workbench.subprocess,'run',run)
    monkeypatch.setattr(workbench,'ensure_schema',lambda:None)
    monkeypatch.setattr(workbench,'_insert_run',lambda *a:'NEW:QUEUED')
    monkeypatch.setattr(workbench,'_persist_preview_attempt',lambda *a:None)
    monkeypatch.setattr(workbench,'_psql',lambda sql:'4' if 'select count(*)' in sql else '1')
    check=workbench.preview_snapshot('2026-11-10','morning',['task2'],['ADVANC'],check_only=True)
    workbench.preview_snapshot('2026-11-10','morning',['task2'],['ADVANC'],readiness_id=check['preview_id'])
    assert '--readiness-only' in commands[0] and '--readiness-only' not in commands[1]
    assert commands[0][commands[0].index('--as-of')+1] == commands[1][commands[1].index('--as-of')+1]
    row['snapshot_id']='b'*64
    result=workbench.preview_snapshot('2026-11-10','morning',['task2'],['ADVANC'],readiness_id=check['preview_id'])
    assert result['slots'][0]['readiness_snapshot_changed'] is True
    assert 'differs from readiness check' in result['slots'][0]['warning']
    assert result['slots'][0]['output'] is not None and result['save_status']=='SAVED'


def test_historical_readiness_and_preview_use_the_same_replay_snapshot(monkeypatch):
    import pytest
    commands=[]
    row={'trade_date':'2026-11-10','task':'task2','symbol':'ADVANC','round':'morning','snapshot_id':'c'*64,'adapter':'PASS'}
    def run(command,**kwargs):
        commands.append(command)
        return SimpleNamespace(stdout=json.dumps(row),stderr='')
    monkeypatch.setattr(workbench.subprocess,'run',run)
    monkeypatch.setattr(workbench,'ensure_schema',lambda:None)
    monkeypatch.setattr(workbench,'_insert_run',lambda *a:'NEW:QUEUED')
    monkeypatch.setattr(workbench,'_persist_preview_attempt',lambda *a:None)
    monkeypatch.setattr(workbench,'_psql',lambda sql:'1')
    check=workbench.preview_snapshot('2026-11-10','morning',['task2'],['ADVANC'],
        mode='HISTORICAL_REPLAY',check_only=True)
    result=workbench.preview_snapshot('2026-11-10','morning',['task2'],['ADVANC'],
        mode='HISTORICAL_REPLAY',readiness_id=check['preview_id'])
    assert '--historical-replay' in commands[0] and '--historical-replay' in commands[1]
    assert '--input-policy' not in commands[0] and '--input-policy' not in commands[1]
    assert commands[0][commands[0].index('--as-of')+1] == commands[1][commands[1].index('--as-of')+1]
    assert result['execution_mode']=='HISTORICAL_REPLAY'
    with pytest.raises(ValueError,match='Selection changed'):
        workbench.preview_snapshot('2026-11-10','morning',['task2'],['ADVANC'],
            mode='PREVIEW',readiness_id=check['preview_id'])


def test_readiness_checks_model_window_without_running_prediction(monkeypatch):
    from datetime import datetime
    from src.live_fetcher.operations import local_fallback
    from src.live_fetcher.prediction.input_snapshot import RecordsInputProvider
    from src.live_fetcher.prediction.prediction_schedule import THAI, load_round_policy
    import pytest
    def invalid_window(*args):
        raise ValueError('model window closed')
    prepared={'module':SimpleNamespace(decision_times=invalid_window),'manifest':{},'day':'2026-11-10'}
    adapter=SimpleNamespace(prepare=lambda *_:prepared,predict=lambda *_:pytest.fail('readiness ran prediction'))
    ready=SimpleNamespace(release=SimpleNamespace(release_id='fixture',inputs=()),state=SimpleNamespace(value='READY'),adapter=adapter)
    monkeypatch.setattr(local_fallback,'build_snapshot',lambda *_a,**_kw:SimpleNamespace(records=(),snapshot_id='a'*64))
    monkeypatch.setattr(local_fallback,'validate_wait_freshness',lambda *_:None)
    row=local_fallback.preflight(RecordsInputProvider((),provenance='fixture'),'morning',datetime(2026,11,10).date(),
        datetime(2026,11,10,11,tzinfo=THAI),registry=SimpleNamespace(resolve=lambda *_:ready),policy=load_round_policy(),
        task='task2',symbol='ADVANC',readiness_only=True)[0]
    assert row['inference']=='BLOCKED' and row['reason']=='model window closed'


def test_save_selected_preview_requires_explicit_confirmation_and_keeps_only_selected_slots_local(monkeypatch):
    import time
    preview_id='82de7d61-e17b-4878-9a7a-e1976d8b3930'
    preview={'preview_id':preview_id,'trade_date':'2026-11-10','execution_mode':'HISTORICAL_REPLAY','slots':[
        {'round':'afternoon','task':'task2','symbol':'ADVANC','inference':'PASS','readiness':'DEGRADED',
         'output':{'label':'Not Up','probability_up':0.31},'snapshot_id':'a'*64,'release_id':'release-2',
         'source_provenance':{'pi_securities_mt5':{'latest_event':'2026-11-10T10:21:00+07:00'}},
         'input_diagnostics':[{'source':'pi_securities_mt5','status':'PARTIAL'}]},
        {'round':'afternoon','task':'task3','symbol':'KBANK','inference':'BLOCKED','readiness':'BLOCKED',
         'output':None,'snapshot_id':'b'*64}]}
    monkeypatch.setitem(workbench._PREVIEW_CACHE,preview_id,(time.monotonic(),preview))
    monkeypatch.setattr(workbench,'ensure_schema',lambda:None)
    inserts=[]
    run_inserts=[]
    monkeypatch.setattr(workbench,'_insert_run',lambda *args:(run_inserts.append(args) or 'NEW:QUEUED'))
    monkeypatch.setattr(workbench,'_psql',lambda sql: (inserts.append(sql) or '1'))
    try:
        workbench.save_selected_preview(preview_id,['afternoon/task2/ADVANC'],confirm=False)
    except ValueError as error:
        assert 'confirmation' in str(error)
    else:
        raise AssertionError('local save must require explicit confirmation')
    result=workbench.save_selected_preview(preview_id,['afternoon/task2/ADVANC'],confirm=True)
    assert result['saved_count']==1 and result['hosted_delivery']=='NOT_SENT'
    assert run_inserts[0][3]=='HISTORICAL_REPLAY'
    attempt_sql=[sql for sql in inserts if 'insert into public.workbench_attempts' in sql]
    outbox_sql=[sql for sql in inserts if 'insert into public.workbench_delivery_outbox' in sql]
    assert len(attempt_sql)==1 and not outbox_sql
    assert result['delivery_count']==0
    assert '"run_mode":"HISTORICAL_REPLAY"' in attempt_sql[0]
    assert all('task3' not in sql for sql in attempt_sql+outbox_sql)


def test_selected_preview_mock_readback_is_local_and_idempotent(monkeypatch):
    delivery_id='3c10e9d8-6e92-4e24-b18c-8868e68f0aa0';digest='f'*64
    payload={'delivery_id':delivery_id,'payload':{'source_mode':'EXPERIMENTAL'},'payload_sha256':digest}
    statements=[]
    def psql(sql):
        statements.append(sql)
        if 'select json_build_object' in sql:return json.dumps(payload)
        if 'select payload_sha256' in sql:return digest
        return ''
    monkeypatch.setattr(workbench,'_psql',psql)
    result=workbench.mock_preview_readback('99af397e-463a-4406-a79a-a8a25a248051')
    assert result=={'run_id':'99af397e-463a-4406-a79a-a8a25a248051','mock_readback_count':1,'supabase_written':False}
    assert any('insert into public.workbench_delivery_mock' in sql for sql in statements)
    assert all('record_prediction_round_attempt' not in sql for sql in statements)
