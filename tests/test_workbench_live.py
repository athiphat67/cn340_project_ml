from src.live_fetcher.operations import workbench, workbench_delivery
from src.live_fetcher.prediction.prediction_schedule import load_round_policy, round_slots_for_date


def test_live_readback_uses_confirmed_outbox_envelope_without_second_write(monkeypatch):
    request, _now = __import__("tests.test_workbench_delivery", fromlist=["_valid_live_request"])._valid_live_request()
    row = {**request["slot"], **request["attempt"],
           "attempt_id": request["attempt_id"], "request_key": request["request_key"]}
    evidence = {"created_at": "2026-11-10T09:23:01+07:00", "revision_no": 1}

    class Outbox:
        def latest_confirmed(self, identity):
            assert identity == (row["contract_version"], row["trade_date"], row["symbol"], row["task"], row["round"])
            return request, evidence

    class Storage:
        def prediction_round_attempts(self, **kwargs):
            assert kwargs["request_key"] == request["request_key"]
            return [{"attempt_id": request["attempt_id"]}]
        def prediction_round_slots(self, **kwargs):
            return [{"symbol": "ADVANC", "task": "task2", "round": "morning"}]

    monkeypatch.setattr(workbench_delivery, "_full_readback_matches", lambda *_args: True)
    envelope, remote, status, returned_evidence = workbench._live_delivery_evidence(
        row["trade_date"], row["round"], row, Outbox(), Storage())

    assert envelope == request
    assert remote["attempt_id"] == request["attempt_id"]
    assert status == "DELIVERED"
    assert returned_evidence == evidence


def test_live_readback_failure_keeps_request_retryable(monkeypatch):
    request, _now = __import__("tests.test_workbench_delivery", fromlist=["_valid_live_request"])._valid_live_request()
    row = {**request["slot"], **request["attempt"],
           "attempt_id": request["attempt_id"], "request_key": request["request_key"]}

    class Outbox:
        def latest_confirmed(self, _identity):
            return request, {"created_at": "2026-11-10T09:23:01+07:00"}

    class Storage:
        def prediction_round_attempts(self, **_kwargs):
            raise TimeoutError("network unavailable")

    envelope, remote, status, _evidence = workbench._live_delivery_evidence(
        row["trade_date"], row["round"], row, Outbox(), Storage())

    assert envelope == request
    assert remote is None
    assert status == "READBACK_FAILED"


def test_live_request_can_be_staged_locally_without_hosted_write_approval(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from uuid import uuid4

    day = datetime.now(ZoneInfo("Asia/Bangkok")).date().isoformat()
    submitted = []
    monkeypatch.delenv("CN340_CANONICAL_WRITES_ENABLED", raising=False)
    monkeypatch.setattr(workbench, "ensure_schema", lambda: None)
    monkeypatch.setattr(workbench, "_psql", lambda _sql: "NEW")
    monkeypatch.setattr(workbench, "_submit", lambda *args: submitted.append(args))

    result = workbench.create_one_click(day, "afternoon", "LIVE", job_id=str(uuid4()))

    assert result["status"] == "QUEUED"
    assert len(submitted) == 1


def test_live_submission_window_stays_separate_from_local_prediction():
    from datetime import date, timedelta
    day=date(2026,11,12)
    slots=[slot for slot in round_slots_for_date(day,policy=load_round_policy())
           if slot.round=='afternoon' and slot.task in {'task2','task3'}
           and slot.symbol in {'ADVANC','KBANK'}]
    on_time=max(max(slot.receipt_cutoff_at,slot.inference_start_at) for slot in slots)+timedelta(seconds=1)

    assert workbench._live_submission_block_reason(day.isoformat(),'afternoon',
        ['task2','task3'],['ADVANC','KBANK'],now=on_time) is None
    reason=workbench._live_submission_block_reason(day.isoformat(),'afternoon',
        ['task2','task3'],['ADVANC','KBANK'],now=slots[0].deadline_at+timedelta(seconds=1))
    assert 'deadline has passed' in reason
    assert 'local prediction' in reason


def test_live_intent_accepts_historical_or_both_rounds_for_local_fallback(monkeypatch):
    from uuid import uuid4
    submitted=[]
    monkeypatch.setattr(workbench,'ensure_schema',lambda:None)
    monkeypatch.setattr(workbench,'_psql',lambda _sql:'NEW')
    monkeypatch.setattr(workbench,'_submit',lambda *args:submitted.append(args))

    result=workbench.create_one_click('2026-11-09','both','LIVE',job_id=str(uuid4()))

    assert result['status']=='QUEUED'
    assert len(submitted)==1
