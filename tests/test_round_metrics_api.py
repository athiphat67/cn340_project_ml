from datetime import date
import json
from urllib.parse import urlparse

import pytest

from api.metrics import read_metrics
from src.live_fetcher.dashboard.round_evaluation import build_round_outcome
from src.live_fetcher.market_data.supabase_storage import SupabaseStorage
from src.live_fetcher.prediction.prediction_schedule import load_round_policy, round_slots_for_date

POLICY=load_round_policy(); DAY=date(2026,11,9)


def fixture_data():
    slot=next(item for item in round_slots_for_date(DAY) if item.task=="task2" and item.round=="morning")
    attempt={"contract_version":POLICY.contract_version,"trade_date":DAY.isoformat(),"symbol":"ADVANC",
        "task":"task2","round":"morning","attempt_id":"a","revision_no":0,"release_id":"r1",
        "release_state":"READY","input_state":"READY","execution_mode":"LIVE",
        "execution_status":"SUCCEEDED","prediction_label":"Up","issued_at":"2026-11-09T09:25:00+07:00",
        "created_at":"2026-11-09T09:25:01+07:00","deadline_at":slot.deadline_at.isoformat()}
    outcome=build_round_outcome(trade_date=DAY.isoformat(),symbol="ADVANC",task="task2",round_name="morning",
        actual_value=10.1,reference_kind="first_eligible_morning_open",reference_value=10.0,
        provenance={"source":"test","received_at":"2026-11-09T12:31:00+07:00","content_hash":"f"*64,
                    "finality":"final","policy_version":POLICY.contract_version,"actual_approved":True,
                    "reference_approved":True,"reference_source":"test-reference",
                    "reference_received_at":"2026-11-09T10:01:00+07:00","reference_content_hash":"e"*64,
                    "reference_bar_start":"2026-11-09T10:00:00+07:00","reference_field":"open"})
    return [attempt],[outcome]


class Store:
    def __init__(self): self.attempts,self.outcomes=fixture_data();self.calls=[]
    def prediction_round_attempts(self,**kwargs): return self.attempts
    def prediction_round_outcomes(self,**kwargs): return self.outcomes
    def complete_prediction_round_read(self,method,*,identity,**kwargs):
        self.calls.append((method.__name__,kwargs))
        rows=self.attempts if method.__name__=="prediction_round_attempts" else self.outcomes
        return [row for row in rows if row["contract_version"]==kwargs["contract_version"]]


def test_round_metrics_api_scores_only_contract_versioned_round_rows():
    store=Store()
    status,payload=read_metrics(store,{"contract_version":[POLICY.contract_version],"from":[DAY.isoformat()],"to":[DAY.isoformat()]},today=DAY)
    assert status==200 and payload["status"]=="available"
    assert payload["groups"][0]["round"]=="morning"
    assert payload["groups"][0]["accuracy"]==1
    assert payload["groups"][0]["confusion_matrix"]["values"]==[[0,0],[0,1]]
    json.dumps(payload,allow_nan=False)
    assert {name for name,_ in store.calls}=={"prediction_round_attempts","prediction_round_outcomes"}


@pytest.mark.parametrize("query",[
    {"contract_version":["legacy"]},
    {"contract_version":[POLICY.contract_version],"round":["evening"]},
    {"contract_version":[POLICY.contract_version],"symbol":["BBL"]},
])
def test_round_metrics_rejects_unsupported_contract_and_filters(query):
    status,_=read_metrics(Store(),query,today=DAY)
    assert status==400


def test_round_metrics_does_not_score_provisional_actual():
    store=Store();store.outcomes[0]["provenance"]["finality"]="provisional"
    status,payload=read_metrics(store,{"contract_version":[POLICY.contract_version],"from":[DAY.isoformat()],"to":[DAY.isoformat()]},today=DAY)
    assert status==200 and payload["status"]=="unavailable"
    assert payload["groups"]==[] and payload["invalid_outcomes"]


def test_round_outcome_write_uses_validated_rpc_envelope():
    from src.live_fetcher.operations.global_lease import LeaseToken, bind_lease
    class Response:
        def __enter__(self): return self
        def __exit__(self,*args): return None
        def read(self): return json.dumps({"contract_version":POLICY.contract_version,"trade_date":DAY.isoformat(),
            "symbol":"ADVANC","task":"task2","round":"morning","status":"recorded"}).encode()
    requests=[]
    def opener(request,**kwargs): requests.append(request);return Response()
    store=SupabaseStorage("https://example.supabase.co","key",opener=opener)
    _,outcomes=fixture_data()
    with bind_lease(LeaseToken("00000000-0000-0000-0000-000000000001", 3)):
        result=store.record_prediction_round_outcome(outcomes[0])
    assert result["status"]=="recorded"
    assert urlparse(requests[0].full_url).path.endswith("/rpc/record_prediction_round_outcome_owned")
    assert json.loads(requests[0].data)=={"p_outcome":outcomes[0],"p_owner_id":"00000000-0000-0000-0000-000000000001","p_fence":3}
