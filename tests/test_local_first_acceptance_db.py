"""Opt-in integration: real PostgreSQL, isolated database, backend API and sync RPC.
Run with CN340_TEST_LOCAL_DB=YES. Never writes the workbench or Hosted database.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import pytest

pytestmark = pytest.mark.skipif(os.environ.get('CN340_TEST_LOCAL_DB') != 'YES', reason='explicit disposable PostgreSQL integration')


def test_candidate_actual_metrics_restart_and_sync_in_disposable_database(monkeypatch):
    from src.live_fetcher.operations import workbench as wb, workbench_evaluation as ev, workbench_sync as sync
    from src.live_fetcher.operations.server import Application
    name='cn340_acceptance_'+uuid4().hex[:12]
    command=['docker','exec','-i','cn340-m2-durable-db','psql','-U','postgres','-v','ON_ERROR_STOP=1','-Atq']
    def sql(statement, database=name):
        p=subprocess.run(command+['-d',database],input=statement,text=True,capture_output=True,timeout=30)
        if p.returncode: raise RuntimeError(p.stderr)
        return p.stdout.strip()
    sql('create database '+name, 'postgres')
    try:
        monkeypatch.setattr(wb,'_psql',sql)
        ev.ensure_schema()
        sql(Path('supabase/migrations/022_local_first_sync_envelopes.sql').read_text())
        sql(Path('supabase/migrations/023_local_first_review_outcomes.sql').read_text())
        sql(Path('supabase/migrations/024_local_first_review_market_bars.sql').read_text())
        sql("""create table mt5_batch_e_bars(
          dataset_id text, source text, symbol text, interval text, timestamp timestamptz,
          bar_end timestamptz, trade_date date, open numeric, high numeric, low numeric, close numeric,
          volume numeric, tick_volume numeric, spread numeric, session text, is_imputed boolean,
          is_complete boolean, origin_timestamp timestamptz, raw_file text, raw_sha256 text,
          source_row_number integer, source_timezone text, timezone_verified boolean,
          received_at timestamptz, recorded_at timestamptz)""")
        day='2099-01-05'
        app=Application(storage=None,fetch_action=None,fetch_secret='isolated-test')
        def metrics():
            status,_,body=app.handle('GET','/api/workbench/evaluations?date='+day,{})
            assert status==200
            return json.loads(body)
        ids={}
        for round_name in ('morning','afternoon'):
            for task in ('task2','task3'):
                for symbol in ('ADVANC','KBANK'):
                    key=(round_name,task,symbol); ids[key]=[]
                    for n in (0,1):
                        rid,aid=str(uuid4()),str(uuid4()); ids[key].append(aid)
                        slot={'contract_version':'cn340-two-round-v1','trade_date':day,'round':round_name,'task':task,'symbol':symbol}
                        output={'label':'Up','probability_up':.8} if task=='task2' else {'predicted_close':100+n}
                        clock='09:20' if round_name=='morning' else '12:40'
                        result={'inference':'PASS','release_id':'isolated-fixture','snapshot_id':str(uuid4()),'readiness':'GOOD',
                            'attempt_finished_at':day+'T'+clock+':00+07:00','output':output}
                        encode=lambda v:json.dumps(v).replace("'","''")
                        sql(f"insert into workbench_runs(run_id,trade_date,round,mode,status) values('{rid}','{day}','{round_name}','PREVIEW','COMPLETE'); insert into workbench_attempts(attempt_id,run_id,slot,status,result) values('{aid}','{rid}','{encode(slot)}','PASS','{encode(result)}');")
        assert all(m['sample_size']==0 for m in metrics()['metrics'])
        for (round_name,task,symbol),attempts in ids.items():
            event=wb.select_candidate(day,round_name,task,symbol,attempts[0],0,confirm=True)
            assert event['revision_no']==1
            clock='09:25' if round_name=='morning' else '12:50'
            sql(f"update workbench_candidate_selection_events set selected_at='{day}T{clock}:00+07:00',recorded_at='{day}T{clock}:00+07:00' where attempt_id='{attempts[0]}'")
        pending=metrics()
        assert all(m['sample_size']==0 for m in pending['metrics'])
        for finality,value,status in (('provisional',99,'PRELIMINARY'),('final',102,'READY')):
            for round_name,task,symbol in ids:
                outcome={'actual_value':value,'value_numeric':value,'value_label':'Up' if task=='task2' else None,
                    'provenance':{'source':'pi_securities_mt5' if finality=='provisional' else 'set_web_daily',
                    'finality':finality,'received_at':day+'T17:00:00+07:00'}}
                oid=str(uuid4()); payload=json.dumps(outcome)
                sql(f"insert into workbench_outcomes(outcome_id,resolution_key,contract_version,trade_date,round,task,symbol,target_definition_id,status,outcome) values('{oid}','{oid}','cn340-two-round-v1','{day}','{round_name}','{task}','{symbol}','isolated-test','{status}','{payload}');")
            interim=metrics()
            if finality=='provisional':
                provisional=[m for m in interim['metrics'] if m['sample_size']]
                assert provisional and all(m['actual_finality']=='provisional' for m in provisional)
        baseline=metrics()
        scored=[m for m in baseline['metrics'] if m['sample_size'] and m['actual_finality']=='final']
        assert scored and all(m['sample_size']==1 for m in scored)
        assert all(m['mae']==2 for m in scored if m['task']=='task3')
        assert all(m['accuracy']==1 for m in scored if m['task']=='task2')
        for (round_name,task,symbol),attempts in ids.items():
            event=wb.select_candidate(day,round_name,task,symbol,attempts[1],1,confirm=True)
            assert event['revision_no']==2
            sql(f"update workbench_candidate_selection_events set selected_at='{day}T18:00:00+07:00',recorded_at='{day}T18:00:00+07:00' where attempt_id='{attempts[1]}'")
            assert wb.select_candidate(day,round_name,task,symbol,attempts[1],2,confirm=True)['revision_no']==2
            with pytest.raises(RuntimeError,match='candidate_revision_conflict'):
                wb.select_candidate(day,round_name,task,symbol,attempts[0],0,confirm=True)
        changed=metrics()
        retro=[m for m in changed['metrics'] if m['cohort']=='retrospective' and m['sample_size'] and m['actual_finality']=='final']
        assert len(retro)==8 and all(m['sample_size']==1 for m in retro)
        assert all(m['mae']==1 for m in retro if m['task']=='task3')
        assert sql('select count(*) from workbench_attempts')=='16'
        assert sql('select count(*) from workbench_candidate_selection_events')=='16'
        # A separate Python process reconstructs the backend from persisted state.
        script='''import json,subprocess,sys
from src.live_fetcher.operations import workbench as wb
from src.live_fetcher.operations.server import Application
def sql(statement):
 p=subprocess.run(['docker','exec','-i','cn340-m2-durable-db','psql','-U','postgres','-v','ON_ERROR_STOP=1','-Atq','-d',sys.argv[1]],input=statement,text=True,capture_output=True,check=True)
 return p.stdout.strip()
wb._psql=sql
status,_,body=Application(storage=None,fetch_action=None,fetch_secret='test').handle('GET','/api/workbench/evaluations?date=2099-01-05',{})
assert status==200
print(body.decode() if isinstance(body,bytes) else body)
'''
        restarted=json.loads(subprocess.check_output([sys.executable,'-c',script,name],text=True))
        assert restarted['metrics']==changed['metrics']
        # A new prediction completed after deadline is still selectable and scoreable retrospectively.
        original=ids[('morning','task3','ADVANC')][0]
        aid,rid=str(uuid4()),str(uuid4())
        sql(f"insert into workbench_runs(run_id,trade_date,round,mode,status) values('{rid}','{day}','morning','PREVIEW','COMPLETE'); insert into workbench_attempts(attempt_id,run_id,slot,status,result) select '{aid}','{rid}',slot,status,jsonb_set(result,'{{attempt_finished_at}}','\"{day}T10:00:00+07:00\"') from workbench_attempts where attempt_id='{original}'")
        assert wb.select_candidate(day,'morning','task3','ADVANC',aid,2,confirm=True)['revision_no']==3
        sql(f"update workbench_candidate_selection_events set selected_at='{day}T19:00:00+07:00',recorded_at='{day}T19:00:00+07:00' where revision_no=3")
        late=metrics()
        assert any(m['cohort']=='retrospective' and m['task']=='task3' and m['symbol']=='ADVANC'
                   and m['sample_size']==1 and m['mae']==2 for m in late['metrics'])
        # Candidate time follows output time even if the database record is late.
        next_day='2026-11-12'
        next_aid,next_rid=str(uuid4()),str(uuid4())
        sql(f"insert into workbench_runs(run_id,trade_date,round,mode,status) values('{next_rid}','{next_day}','morning','PREVIEW','COMPLETE'); insert into workbench_attempts(attempt_id,run_id,slot,status,result) select '{next_aid}','{next_rid}',jsonb_set(slot,'{{trade_date}}','\"{next_day}\"'),status,jsonb_set(result,'{{attempt_finished_at}}','\"{next_day}T09:20:00+07:00\"') from workbench_attempts where attempt_id='{original}'")
        wb.select_candidate(next_day,'morning','task3','ADVANC',next_aid,0,confirm=True)
        sql(f"update workbench_candidate_selection_events set selected_at='{next_day}T10:00:00+07:00',recorded_at='{next_day}T10:00:00+07:00' where attempt_id='{next_aid}'")
        choice=next(row for row in wb.candidate_choices(next_day)['slots']
                    if row['task']=='task3' and row['symbol']=='ADVANC')
        assert choice['current']['attempt_id']==next_aid and choice['at_deadline']['attempt_id']==next_aid
        dataset='a'*64
        bar={"dataset_id":dataset,"source":"pi_securities_mt5","symbol":"ADVANC","interval":"1m",
            "timestamp":"2026-11-12T10:00:00+07:00","bar_end":"2026-11-12T10:01:00+07:00",
            "trade_date":"2026-11-12","open":340,"high":341,"low":339,"close":340.5,"volume":10,
            "tick_volume":10,"spread":0,"session":"morning","is_imputed":False,"is_complete":True,
            "origin_timestamp":"2026-11-12T10:00:00+07:00","raw_file":"fetch.csv","raw_sha256":"b"*64,
            "source_row_number":2,"source_timezone":"Asia/Bangkok","timezone_verified":False,
            "received_at":"2026-11-12T10:02:00+07:00","recorded_at":"2026-11-12T10:03:00+07:00"}
        encode=lambda value:json.dumps(value).replace("'","''")
        columns=','.join(bar)
        values=','.join("'"+str(value).replace("'","''")+"'" if isinstance(value,str) else str(value).lower() if isinstance(value,bool) else str(value) for value in bar.values())
        sql(f"insert into mt5_batch_e_bars({columns}) values({values})")
        class RPC:
            def sync_local_first_envelope(self,envelope):
                payload=json.dumps(envelope['payload']).replace("'","''")
                return json.loads(sql("select public.sync_local_first_envelope("+
                    f"'{envelope['sync_id']}','{envelope['trade_date']}','{envelope['source_mode']}','{payload}'::jsonb,'{envelope['payload_sha256']}')"))
        envelope=sync.prepare(day)
        assert len(envelope['payload']['outcomes']) == 16
        receipt=sync.dispatch(envelope['sync_id'],RPC())
        assert receipt['status']=='DELIVERED'
        assert sync.dispatch(envelope['sync_id'],RPC())['server_received_at']==receipt['server_received_at']
        assert sql('select count(*) from local_first_outcomes')=='16'
        market=sync.prepare(next_day)
        mirrored_bar=market['payload']['market_bars'][0]
        assert {k:v for k,v in mirrored_bar.items() if k not in {'timestamp','bar_end','origin_timestamp','received_at','recorded_at'}} == {
            k:v for k,v in bar.items() if k not in {'timestamp','bar_end','origin_timestamp','received_at','recorded_at'}}
        from datetime import datetime
        for key in ('timestamp','bar_end','origin_timestamp','received_at','recorded_at'):
            assert datetime.fromisoformat(mirrored_bar[key])==datetime.fromisoformat(bar[key])
        sync.dispatch(market['sync_id'],RPC())
        remote_bars=json.loads(sql(f"select public.read_local_first_market_bars('{next_day}','ADVANC','1m')"))
        assert remote_bars==[mirrored_bar]
        assert sql('select count(*) from local_first_market_bars')=='1'
        hosted=json.loads(sql(f"select public.read_local_first_review('{day}','{day}')"))
        local=ev.read(day)
        assert hosted['outcomes']==envelope['payload']['outcomes']
        assert sync.prepare(day)['payload_sha256']==envelope['payload_sha256']
        assert ev.summarize_payload(hosted)['metrics']==local['metrics']
        class LostResponse(RPC):
            def sync_local_first_envelope(self,envelope):
                super().sync_local_first_envelope(envelope)
                raise RuntimeError('simulated response lost after commit')
        with pytest.raises(RuntimeError,match='response lost'):
            sync.dispatch(envelope['sync_id'],LostResponse())
        assert sync.dispatch(envelope['sync_id'],RPC())['server_received_at']==receipt['server_received_at']
        with pytest.raises(RuntimeError,match='identity payload conflict'):
            RPC().sync_local_first_envelope({**envelope,'payload':{**envelope['payload'],'conflict':True}})
        assert sql('select count(*) from local_first_prediction_attempts')=='18'
        assert sql('select count(*) from local_first_candidate_events')=='18'
        assert sql('select count(*) from local_first_outcomes')=='16'
    finally:
        sql('drop database '+name+' with (force)','postgres')
