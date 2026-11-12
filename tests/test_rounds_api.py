from datetime import date
import json
from urllib.parse import parse_qs,urlparse
from unittest.mock import patch

import pytest

from api.rounds import read_rounds
from src.live_fetcher.market_data.supabase_storage import IncompleteStorageRead,StorageError,SupabaseStorage
from src.live_fetcher.prediction.prediction_schedule import load_round_policy,round_slots_for_date


def fixture_storage():
    class Store:
        def __init__(self): self.slots=[];self.attempts=[];self.outcomes=[]
        def prediction_round_slots(self,**kwargs): return self.slots
        def prediction_round_attempts(self,**kwargs): return self.attempts
        def prediction_round_outcomes(self,**kwargs): return self.outcomes
        def complete_prediction_round_read(self,method,*,identity,**kwargs):
            rows={"prediction_round_slots":self.slots,"prediction_round_attempts":self.attempts,
                  "prediction_round_outcomes":self.outcomes}.get(method.__name__,[])
            return [row for row in rows if all(row.get(key)==value for key,value in {
                "contract_version":kwargs["contract_version"],"trade_date":kwargs["trade_from"],
                "symbol":kwargs["symbol"],"task":kwargs["task"],"round":kwargs["round_name"]}.items() if value is not None)]
    return Store()


def test_capabilities_lists_versioned_targets_and_boundaries():
    status,payload=read_rounds(None,{"view":["capabilities"]})
    assert status==200 and payload["contract_version"]==load_round_policy().contract_version
    assert len(payload["targets"])==4 and len(payload["rounds"])==2


@pytest.mark.parametrize("query",[{"contract_version":["legacy"]},{"round":["evening"]},
    {"task":["task1"]},{"symbol":["BBL"]},{"page_size":["501"]},{"date":["bad"]}])
def test_invalid_round_filters_rejected(query):
    status,_=read_rounds(fixture_storage(),query)
    assert status==400


def test_readiness_exposes_registered_adapters_without_claiming_input_readiness():
    status,payload=read_rounds(fixture_storage(),{"date":["2026-11-09"],"view":["readiness"]})
    assert status==200 and len(payload["readiness"])==8
    assert all(row["release_state"]=="READY" and row["input_state"]=="NOT_CHECKED"
               and row["prediction"] is None for row in payload["readiness"])


def test_unstarted_slots_are_ready_but_not_pending_handoff_or_persisted():
    status,payload=read_rounds(fixture_storage(),{"date":["2026-11-09"]})
    assert status==200 and len(payload["slots"])==8
    assert all(row["model_readiness"]=="READY" and row["input_state"] in {"NOT_CHECKED","UNKNOWN"}
               and row["inference_status"] in {"NOT_DUE","UNKNOWN"}
               and row["persistence_status"] in {"NOT_DUE","UNCONFIRMED"}
               for row in payload["slots"])
    assert all(row["readiness_state"]!="PENDING_HANDOFF" for row in payload["slots"])


def test_slots_merge_attempts_and_actuals_by_full_contract_identity():
    store=fixture_storage();policy=load_round_policy();slot=next(item for item in round_slots_for_date(date(2026,11,9))
        if item.task=="task2" and item.round=="morning" and item.symbol=="ADVANC")
    row=slot.as_dict();key={"contract_version":row["contract_version"],"trade_date":row["trade_date"],
       "symbol":row["symbol"],"task":row["task"],"round":row["round"]}
    store.slots=[{**key,"target_definition_id":row["target_definition_id"],"readiness_state":"READY","readiness_reason":None}]
    successful={**key,"attempt_id":"a","revision_no":0,"execution_status":"SUCCEEDED",
        "release_state":"READY","release_id":"release-v1","input_state":"READY","execution_mode":"LIVE",
        "prediction_label":"Up","probability_up":None,"predicted_close":None,
        "issued_at":"2026-11-09T09:25:00+07:00","created_at":"2026-11-09T09:25:01+07:00",
        "deadline_at":slot.deadline_at.isoformat()}
    store.attempts=[successful,
        {**key,"attempt_id":"b","revision_no":1,"execution_status":"FAILED",
         "prediction_label":None,"probability_up":None,"predicted_close":None}]
    store.outcomes=[{**key,"value_label":"Up"}]
    status,payload=read_rounds(store,{"date":["2026-11-09"],"symbol":[slot.symbol],"task":[slot.task],"round":[slot.round]})
    assert status==200 and len(payload["slots"])==1
    assert payload["slots"][0]["latest_attempt"]["attempt_id"]=="b"
    assert payload["slots"][0]["prediction_attempt"]["attempt_id"]=="a"
    assert payload["slots"][0]["prediction"]=={"label":"Up","probability_up":None}
    assert payload["slots"][0]["outcome"]==store.outcomes[0]
    assert payload["slots"][0]["readiness_state"]=="READY"


def test_slot_result_requires_ready_live_persistence_before_deadline():
    store=fixture_storage();slot=next(item for item in round_slots_for_date(date(2026,11,9))
        if item.task=="task2" and item.round=="morning" and item.symbol=="ADVANC")
    key=dict(zip(("contract_version","trade_date","symbol","task","round"),slot.identity))
    base={**key,"attempt_id":"attempt","revision_no":0,"execution_status":"SUCCEEDED",
        "release_state":"READY","release_id":"release-v1","input_state":"READY","execution_mode":"LIVE",
        "prediction_label":"Up","probability_up":.7,"predicted_close":None,
        "issued_at":"2026-11-09T09:25:00+07:00","created_at":"2026-11-09T09:25:01+07:00",
        "deadline_at":slot.deadline_at.isoformat()}
    store.attempts=[base]
    query={"date":["2026-11-09"],"symbol":[slot.symbol],"task":[slot.task],"round":[slot.round]}
    status,payload=read_rounds(store,query)
    assert status==200 and payload["slots"][0]["prediction"]=={"label":"Up","probability_up":.7}
    store.attempts=[{**base,"created_at":"2026-11-09T09:30:00+07:00"}]
    status,payload=read_rounds(store,query)
    assert status==200 and payload["slots"][0]["prediction"]=={"label":"Up","probability_up":.7}
    assert payload["slots"][0]["persistence_status"]=="CONFIRMED_LATE"
    assert payload["slots"][0]["evaluation_eligibility"]=="late_prediction_excluded"


def test_authorized_degraded_task3_output_is_visible_but_excluded_from_metrics():
    from src.live_fetcher.dashboard.round_evaluation import canonical_round_attempts
    store=fixture_storage();slot=next(item for item in round_slots_for_date(date(2026,11,9))
        if item.task=="task3" and item.round=="morning" and item.symbol=="ADVANC")
    key=dict(zip(("contract_version","trade_date","symbol","task","round"),slot.identity))
    row={**key,"attempt_id":"degraded-t3","revision_no":0,"execution_status":"SUCCEEDED",
        "release_state":"READY","release_id":"task3-v9-prereg-2026-11-09","input_state":"READY",
        "execution_mode":"LIVE","prediction_label":None,"probability_up":None,"predicted_close":338.67,
        "audit":{"input_reason":"authorized_incomplete_inputs: XD ledger unverified",
                 "coverage":[],"source_provenance":[]},
        "issued_at":"2026-11-09T09:22:20+07:00","created_at":"2026-11-09T09:22:21+07:00",
        "deadline_at":slot.deadline_at.isoformat()}
    store.attempts=[row]
    query={"date":["2026-11-09"],"symbol":[slot.symbol],"task":[slot.task],"round":[slot.round]}
    status,payload=read_rounds(store,query);entry=payload["slots"][0]
    assert status==200 and entry["prediction"]=={"predicted_close":338.67}
    assert entry["prediction_attempt"] is None and entry["input_quality"]=="DEGRADED"
    assert entry["evaluation_eligibility"]=="degraded_input_excluded"
    assert entry["deadline_status"]=="ON_TIME"
    assert entry["result_status"]=="DEGRADED"
    assert entry["input_warning"]=="authorized_incomplete_inputs: XD ledger unverified"
    assert not canonical_round_attempts([row])[0]


def test_recovered_prediction_keeps_generated_and_late_persistence_times():
    store=fixture_storage();slot=next(item for item in round_slots_for_date(date(2026,11,9))
        if item.task=="task3" and item.round=="morning" and item.symbol=="KBANK")
    key=dict(zip(("contract_version","trade_date","symbol","task","round"),slot.identity))
    store.attempts=[{**key,"attempt_id":"recovered","revision_no":0,"execution_status":"SUCCEEDED",
        "release_state":"READY","release_id":"task3-v9","input_state":"READY",
        "execution_mode":"MANUAL_RECOVERY","predicted_close":241.6373930864285,
        "issued_at":"2026-11-09T09:29:05+07:00","created_at":"2026-11-09T09:30:37+07:00",
        "deadline_at":slot.deadline_at.isoformat(),"audit":{}}]
    code,payload=read_rounds(store,{"date":["2026-11-09"],"symbol":["KBANK"],"task":["task3"],"round":["morning"]})
    row=payload["slots"][0]
    assert code==200 and row["prediction"]=={"predicted_close":241.6373930864285}
    assert row["result_status"]=="RECOVERED_LATE"
    assert row["persistence_status"]=="CONFIRMED_LATE" and row["deadline_status"]=="LATE"
    assert row["evaluation_eligibility"]=="late_prediction_excluded"


def test_api_failure_on_incomplete_pagination_is_unavailable():
    class Store(fixture_storage().__class__):
        def complete_prediction_round_read(self,*args,**kwargs): raise IncompleteStorageRead("partial")
    status,payload=read_rounds(Store(),{"date":["2026-11-09"]})
    assert status==503 and payload["status"]=="error"


def storage(opener): return SupabaseStorage("https://example.supabase.co","test-key",opener=opener)


def test_rpc_uses_one_endpoint_and_exact_request_envelope():
    from tests.test_prediction_contract import Response
    from src.live_fetcher.operations.global_lease import LeaseToken, bind_lease
    requests=[]
    def opener(request,**kwargs):
        requests.append(request);return Response(json.dumps({"request_key":"00000000-0000-0000-0000-000000000001"}).encode())
    request={"request_key":"00000000-0000-0000-0000-000000000001","attempt_id":"00000000-0000-0000-0000-000000000002","slot":{},"attempt":{}}
    with bind_lease(LeaseToken("00000000-0000-0000-0000-000000000001", 3)):
        assert storage(opener).record_prediction_round_attempt(request)["request_key"]==request["request_key"]
    assert urlparse(requests[0].full_url).path.endswith("/rpc/record_prediction_round_attempt_owned")
    assert json.loads(requests[0].data)=={"p_request":request,"p_owner_id":"00000000-0000-0000-0000-000000000001","p_fence":3}
    assert requests[0].method=="POST"


def test_kbank_scale_audit_rpc_logs_serialized_bytes_and_response_timing(caplog):
    from tests.test_prediction_contract import Response
    from src.live_fetcher.operations.global_lease import LeaseToken, bind_lease
    from uuid import uuid4

    request={"request_key":str(uuid4()),"attempt_id":str(uuid4()),
        "slot":{"contract_version":"cn340-two-round-v1","trade_date":"2026-11-09",
            "symbol":"KBANK","task":"task3","round":"morning"},
        "attempt":{"audit":{"coverage":[],"source_provenance":[{
            "source":"synthetic-test","symbol":"KBANK","received_at":"2026-11-09T09:00:00+07:00",
            "ingested_at":"2026-11-09T09:00:01+07:00","content_hash":"a"*64,
            "revision_id":"synthetic-test","revision_no":0} for _ in range(37827)]}}}
    sent=[]
    def opener(req,**kwargs):
        sent.append(req.data)
        response=Response(json.dumps({"request_key":request["request_key"]}).encode())
        response.headers={"Server-Timing":"postgres;dur=12.4"}
        return response
    with caplog.at_level("INFO"), bind_lease(LeaseToken("00000000-0000-0000-0000-000000000001", 3)):
        storage(opener).record_prediction_round_attempt(request)
    assert len(sent[0])>5_000_000
    assert f"request_bytes={len(sent[0])}" in caplog.text
    assert "response_bytes=" in caplog.text
    assert "server_timing=postgres;dur=12.4" in caplog.text


def test_rpc_timeout_log_identifies_uncertain_network_failure(caplog):
    from src.live_fetcher.operations.global_lease import LeaseToken, bind_lease
    request={"request_key":"00000000-0000-0000-0000-000000000001",
        "attempt_id":"00000000-0000-0000-0000-000000000002",
        "slot":{"trade_date":"2026-11-09","symbol":"KBANK","task":"task3","round":"morning"},
        "attempt":{"issued_at":"2026-11-09T09:29:05+07:00"}}
    def timeout(*_args,**_kwargs): raise TimeoutError("fixture")
    with caplog.at_level("WARNING"),pytest.raises(StorageError), bind_lease(LeaseToken("00000000-0000-0000-0000-000000000001", 3)):
        storage(timeout).record_prediction_round_attempt(request)
    assert "outcome=unknown" in caplog.text
    assert "failure=Supabase network error: TimeoutError" in caplog.text


@pytest.mark.parametrize("name,value",[("prediction_round_slots",[]),("prediction_round_attempts",[]),("prediction_round_outcomes",[])])
def test_round_storage_reads_are_contract_and_dimension_scoped(name,value):
    calls=[]
    def opener(request,**kwargs): calls.append(request);from tests.test_prediction_contract import Response;return Response(b"[]")
    store=storage(opener)
    method=getattr(store,name)
    assert method(trade_from="2026-11-09",trade_to="2026-11-09",symbol="ADVANC",task="task2",round_name="morning")==value
    query=parse_qs(urlparse(calls[0].full_url).query)
    assert query["contract_version"]==["eq."+load_round_policy().contract_version]
    assert query["symbol"]==["eq.ADVANC"] and query["task"]==["eq.task2"] and query["round"]==["eq.morning"]
    with pytest.raises(ValueError):method(contract_version="legacy")


@pytest.mark.parametrize('mode,status', [('LIVE','ELIGIBLE'), ('REPLAY','prediction_missing'), (None,'prediction_missing')])
def test_evaluation_requires_valid_actual_and_eligible_prediction(mode, status):
    from tests.test_round_metrics_api import fixture_data
    store=fixture_storage()
    store.attempts,store.outcomes=fixture_data()
    if mode is None:
        store.attempts=[]
    else:
        store.attempts[0]['execution_mode']=mode
    code,payload=read_rounds(store,{'date':['2026-11-09'],'symbol':['ADVANC'],'task':['task2'],'round':['morning']})
    assert code==200
    assert payload['slots'][0]['evaluation_eligibility']==status
    store.outcomes[0]['provenance']['finality']='provisional'
    _,payload=read_rounds(store,{'date':['2026-11-09'],'symbol':['ADVANC'],'task':['task2'],'round':['morning']})
    assert payload['slots'][0]['evaluation_eligibility']=='outcome_not_final'
