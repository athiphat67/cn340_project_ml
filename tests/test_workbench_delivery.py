from src.live_fetcher.operations import workbench, workbench_delivery
from src.live_fetcher.operations.server import Application


def _valid_live_request():
    from datetime import date, datetime
    from src.live_fetcher.prediction.prediction_schedule import THAI, load_round_policy, round_slots_for_date

    model_slot = next(slot for slot in round_slots_for_date(date(2026, 11, 10), policy=load_round_policy())
                      if (slot.round, slot.task, slot.symbol) == ("morning", "task2", "ADVANC"))
    slot = {**model_slot.as_dict(), "readiness_state": "READY", "readiness_reason": None}
    provenance = [{"source": "pi_securities_mt5", "symbol": "ADVANC", "content_hash": "a" * 64,
        "revision_id": "dataset:row:1", "quality": "healthy", "event_start": "2026-11-10T09:18:00+07:00",
        "event_end": "2026-11-10T09:19:00+07:00", "received_at": "2026-11-10T09:19:30+07:00"}]
    attempt = {"release_id": "release-1", "release_state": "READY", "release_reason": None,
        "input_state": "READY", "execution_status": "SUCCEEDED", "execution_mode": "LIVE",
        "event_cutoff_at": model_slot.event_cutoff_at.isoformat(),
        "receipt_cutoff_at": model_slot.receipt_cutoff_at.isoformat(),
        "inference_start_at": model_slot.inference_start_at.isoformat(),
        "deadline_at": model_slot.deadline_at.isoformat(), "issued_at": "2026-11-10T09:23:00+07:00",
        "input_snapshot_id": "snapshot-1", "prediction_label": "Up", "probability_up": 0.7,
        "predicted_close": None, "audit": {"snapshot_id": "snapshot-1", "coverage": [{"source": "pi_securities_mt5"}],
                                              "source_provenance": provenance}}
    now = datetime(2026, 11, 10, 9, 24, tzinfo=THAI)
    return {"request_key": "b9b20ee6-34d3-4db5-82e1-f8cb7b7be340",
            "attempt_id": "d025e480-55e0-408c-8341-139465011c0c", "slot": slot, "attempt": attempt}, now


def test_dispatch_never_promotes_experimental_outbox(monkeypatch):
    delivery = {"delivery_id": "delivery-1", "attempt_id": "attempt-1",
        "source_mode": "EXPERIMENTAL", "canonical_request": None}
    monkeypatch.setattr(workbench_delivery, "_local_rows", lambda _job_id: [delivery])
    monkeypatch.setattr(workbench_delivery, "_record_attempt", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must stay held")))

    result = workbench_delivery.dispatch_job("job-1", writes_enabled=True)

    assert result["status"] == "EXPERIMENTAL_HELD"
    assert result["hosted_write"] is False
    assert result["deliveries"][0]["status"] == "EXPERIMENTAL_HELD"


def test_dispatch_does_not_write_when_hosted_write_gate_is_off(monkeypatch):
    delivery = {"delivery_id": "delivery-1", "attempt_id": "attempt-1", "source_mode": "LIVE",
        "canonical_request": {"request_key": "rk", "attempt_id": "a", "slot": {}, "attempt": {}}}
    attempts = []
    monkeypatch.setattr(workbench_delivery, "_local_rows", lambda _job_id: [delivery])
    monkeypatch.setattr(workbench_delivery, "validate_live_request", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(workbench_delivery, "_record_attempt", lambda *args, **kwargs: attempts.append(args))

    result = workbench_delivery.dispatch_job("job-1", writes_enabled=False)

    assert result["status"] == "HELD_FOR_APPROVAL"
    assert result["hosted_write"] is False
    assert attempts[0][2] == "HELD_FOR_APPROVAL"


def test_delivery_attempt_start_and_completion_share_one_durable_row(monkeypatch):
    statements = []
    monkeypatch.setattr(workbench, "_psql", lambda sql: statements.append(sql) or "")

    attempt_id = workbench_delivery._record_attempt("delivery-1", "request-1", "DELIVERING")
    workbench_delivery._record_attempt("delivery-1", "request-1", "DELIVERED",
                                       attempt_id=attempt_id, remote={"attempt_id": "remote-1", "created_at": "2026-11-10T09:23:00+07:00"})

    inserts = [sql for sql in statements if sql.startswith("insert into public.workbench_delivery_attempts")]
    completions = [sql for sql in statements if "update public.workbench_delivery_attempts set status='DELIVERED'" in sql]
    assert len(inserts) == 1
    assert len(completions) == 1
    assert attempt_id in completions[0]
    assert "attempt_count=attempt_count+1" in statements[1]


def test_live_request_validator_rejects_replay_before_any_delivery():
    request = {"request_key": "request-1", "attempt_id": "attempt-1", "slot": {},
               "attempt": {"execution_mode": "HISTORICAL_REPLAY"}}
    try:
        workbench_delivery.validate_live_request(request)
    except ValueError as error:
        assert str(error) == "experimental_or_replay_results_are_not_deliverable"
    else:
        raise AssertionError("historical replay request was accepted for canonical delivery")


def test_live_request_validator_accepts_current_contract_provenance_and_rejects_future_issue_time():
    request, now = _valid_live_request()
    accepted = workbench_delivery.validate_live_request(request, now=now)
    assert accepted["slot"].trade_date.isoformat() == "2026-11-10"

    request["attempt"]["issued_at"] = "2026-11-10T09:25:00+07:00"
    try:
        workbench_delivery.validate_live_request(request, now=now)
    except ValueError as error:
        assert str(error) == "prediction_issue_time_is_in_future"
    else:
        raise AssertionError("future prediction issue time was accepted")


def test_readback_requires_matching_canonical_slot_and_attempt():
    request = {"request_key": "request-1", "attempt_id": "attempt-1",
        "slot": {"contract_version": "v", "trade_date": "2026-11-10", "symbol": "ADVANC",
                 "task": "task2", "round": "morning", "target_definition_id": "target", "calendar_version": "calendar"},
        "attempt": {"release_state": "READY", "input_state": "READY", "execution_status": "SUCCEEDED",
                    "execution_mode": "LIVE", "audit": {}, "revision_no": 1, "supersedes_attempt_id": None,
                    "event_cutoff_at": "2026-11-10T09:20:00+07:00", "receipt_cutoff_at": "2026-11-10T09:20:00+07:00",
                    "inference_start_at": "2026-11-10T09:22:00+07:00", "deadline_at": "2026-11-10T09:30:00+07:00",
                    "issued_at": "2026-11-10T09:23:00+07:00"}}
    attempt_row = {"attempt_id": "attempt-1", "request_key": "request-1", "contract_version": "v",
        "trade_date": "2026-11-10", "symbol": "ADVANC", "task": "task2", "round": "morning",
        "release_state": "READY", "input_state": "READY", "execution_status": "SUCCEEDED",
        "execution_mode": "LIVE", "audit": {}, "revision_no": 0,
        "event_cutoff_at": "2026-11-10T02:20:00+00:00", "receipt_cutoff_at": "2026-11-10T02:20:00+00:00",
        "inference_start_at": "2026-11-10T02:22:00+00:00", "deadline_at": "2026-11-10T02:30:00+00:00",
        "issued_at": "2026-11-10T02:23:00+00:00", "created_at": "2026-11-10T09:23:00+07:00"}
    slot_row = {key: value for key, value in request["slot"].items()}

    attempt_row["request_payload"] = request
    assert workbench_delivery._full_readback_matches(request, attempt_row, [slot_row])
    assert not workbench_delivery._full_readback_matches(request, attempt_row, [])
    slot_row["calendar_version"] = "other"
    assert not workbench_delivery._full_readback_matches(request, attempt_row, [slot_row])


def test_dispatch_mocked_hosted_contract_reads_back_exact_attempt_and_slot(monkeypatch):
    from contextlib import nullcontext
    from src.live_fetcher.operations import global_lease
    from src.live_fetcher.prediction import prediction_runner

    slot = {"contract_version": "cn340-two-round-v1", "trade_date": "2026-11-10",
        "symbol": "ADVANC", "task": "task2", "round": "morning",
        "target_definition_id": "target", "calendar_version": "calendar",
        "readiness_state": "READY", "readiness_reason": "approved"}
    attempt = {"release_id": "release", "revision_no": 1, "supersedes_attempt_id": None,
        "release_state": "READY", "release_reason": "approved", "input_state": "READY",
        "execution_status": "SUCCEEDED", "execution_mode": "LIVE", "input_snapshot_id": "snapshot",
        "event_cutoff_at": "2026-11-10T09:20:00+07:00", "receipt_cutoff_at": "2026-11-10T09:20:00+07:00",
        "inference_start_at": "2026-11-10T09:22:00+07:00", "deadline_at": "2026-11-10T09:30:00+07:00",
        "issued_at": "2026-11-10T09:23:00+07:00", "prediction_label": "Up", "probability_up": 0.75,
        "predicted_close": None, "audit": {"snapshot_id": "snapshot", "coverage": [], "source_provenance": []}}
    request = {"request_key": "request-1", "attempt_id": "attempt-1", "slot": slot, "attempt": attempt}
    remote_attempt = {"attempt_id": "attempt-1", "request_key": "request-1", "request_payload": request,
        "revision_no": 0, **slot, **attempt, "created_at": "2026-11-10T02:23:00+00:00"}
    remote_slot = {key: value for key, value in slot.items() if key not in {"readiness_state", "readiness_reason"}}
    remote_slot.update({"readiness_state": "READY", "readiness_reason": "approved"})
    storage = type("FakeStorage", (), {
        "prediction_round_attempts": lambda self, **_kwargs: [remote_attempt],
        "prediction_round_slots": lambda self, **_kwargs: [remote_slot],
    })()
    row = {"delivery_id": "delivery-1", "attempt_id": "attempt-1", "source_mode": "LIVE",
        "canonical_request": request}
    persisted = []
    monkeypatch.setattr(workbench_delivery, "_local_rows", lambda _job_id: [row])
    monkeypatch.setattr(workbench_delivery, "validate_live_request", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(workbench_delivery, "inspect_hosted_contract", lambda _storage: {"write_ready": True})
    monkeypatch.setattr(workbench_delivery, "_record_attempt",
        lambda *args, **kwargs: persisted.append((args, kwargs)) or kwargs.get("attempt_id", "delivery-attempt-1"))
    monkeypatch.setattr(global_lease, "DatabaseExecutionLease", lambda _storage: nullcontext())
    monkeypatch.setattr(prediction_runner, "record_round_request", lambda *_args: remote_attempt)

    result = workbench_delivery.dispatch_job("job-1", storage=storage, writes_enabled=True)

    assert result["status"] == "DELIVERED"
    assert result["hosted_write"] is True
    assert [entry[0][2] for entry in persisted] == ["DELIVERING", "DELIVERED"]
    assert persisted[1][1]["attempt_id"] == "delivery-attempt-1"


def test_hosted_contract_probe_is_read_only_and_pins_project(monkeypatch):
    from src.live_fetcher.prediction import source_policy

    calls = []
    class FakeStorage:
        base_url = "https://other-project.supabase.co"
        def _request(self, method, path, **_kwargs):
            calls.append((method, path))
            return {"paths": {}} if not path else []
    monkeypatch.setattr(source_policy, "load_source_policy", lambda: {"supabase_project_ref": "expected-project"})

    result = workbench_delivery.inspect_hosted_contract(FakeStorage())

    assert result["project_matches_policy"] is False
    assert result["write_ready"] is False
    assert result["write_permission_exercised"] is False
    assert all(method == "GET" for method, _path in calls)
    assert len(calls) == 3


def test_hosted_contract_treats_private_lease_table_as_rpc_only(monkeypatch):
    from src.live_fetcher.prediction import source_policy

    paths = {path: {} for path in workbench_delivery.OWNED_RPCS}
    calls = []

    class FakeStorage:
        base_url = "https://expected-project.supabase.co"
        def _request(self, method, path, **_kwargs):
            calls.append((method, path))
            return {"paths": paths} if not path else []

    monkeypatch.setattr(source_policy, "load_source_policy", lambda: {"supabase_project_ref": "expected-project"})
    result = workbench_delivery.inspect_hosted_contract(FakeStorage())

    assert result["write_ready"] is True
    assert result["lease_table_readable"] is False
    assert result["lease_table_access"] == "FENCED_RPC_ONLY"
    assert len(result["published_owned_rpcs"]) == 5
    assert all(method == "GET" for method, _path in calls)
    assert all("prediction_execution_lease" not in path for _method, path in calls)


def test_local_api_exposes_read_only_hosted_contract_probe(monkeypatch):
    monkeypatch.setattr(workbench_delivery, "inspect_hosted_contract", lambda: {
        "project_matches_policy": True, "write_permission_exercised": False, "write_ready": False})
    status, content_type, body = Application(object(), None, "secret").handle(
        "GET", "/api/workbench/delivery/contract", {})

    assert status == 200
    assert content_type.startswith("application/json")
    assert '"write_ready":false' in body.decode()
