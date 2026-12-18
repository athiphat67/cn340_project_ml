from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest

from src.live_fetcher.prediction.durable_outbox import (
    DurablePredictionOutbox,
    OutboxError,
    configured_outbox_path,
    verify_persistent_directory,
)


def request(key="00000000-0000-0000-0000-000000000001", value=241.63):
    return {"request_key": key, "attempt_id": "00000000-0000-0000-0000-000000000002",
        "slot": {"contract_version": "cn340-two-round-v1", "trade_date": "2026-11-09",
                 "symbol": "KBANK", "task": "task3", "round": "morning"},
        "attempt": {"issued_at": "2026-11-09T09:29:05+07:00", "predicted_close": value}}


def test_pending_prediction_survives_outbox_reopen_and_keeps_original_request(tmp_path):
    identity = ("cn340-two-round-v1", "2026-11-09", "KBANK", "task3", "morning")
    original = request()
    DurablePredictionOutbox(tmp_path, verify=False).enqueue(identity, original, queued_at="2026-11-09T09:29:06+07:00")

    restarted = DurablePredictionOutbox(tmp_path, verify=False)
    assert restarted.get_pending(identity) == original
    assert restarted.pending() == [original]
    restarted.acknowledge(original["request_key"], acknowledged_at="2026-11-09T09:30:37+07:00")
    assert restarted.get_pending(identity) is None


def test_duplicate_enqueue_is_idempotent_but_different_unresolved_result_is_rejected(tmp_path):
    identity = ("cn340-two-round-v1", "2026-11-09", "KBANK", "task3", "morning")
    outbox = DurablePredictionOutbox(tmp_path, verify=False)
    original = request()
    outbox.enqueue(identity, original, queued_at="2026-11-09T09:29:06+07:00")
    outbox.enqueue(identity, original, queued_at="2026-11-09T09:29:07+07:00")
    assert len(outbox.pending()) == 1
    with pytest.raises(OutboxError, match="different durable attempt"):
        outbox.enqueue(identity, request("00000000-0000-0000-0000-000000000003", 242),
                        queued_at="2026-11-09T09:29:08+07:00")


def test_reservation_is_stable_and_prevents_a_second_inference_claim(tmp_path):
    identity=("cn340-two-round-v1","2026-11-09","KBANK","task3","morning")
    outbox=DurablePredictionOutbox(tmp_path,verify=False)
    claim=outbox.reserve(identity,claimed_at="2026-11-09T09:28:00+07:00")
    assert claim and outbox.reserve(identity,claimed_at="2026-11-09T09:28:01+07:00") is None
    assert outbox.incomplete_claims()==[{"slot_identity":"|".join(identity),
        "request_key":claim["request_key"],"attempt_id":claim["attempt_id"],
        "claimed_at":"2026-11-09T09:28:00+07:00"}]
    saved=request(claim["request_key"]);saved["attempt_id"]=claim["attempt_id"]
    outbox.enqueue(identity,saved,queued_at="2026-11-09T09:29:06+07:00")
    assert outbox.pending()==[saved]


def test_concurrent_slot_reservations_have_one_winner(tmp_path):
    identity=("cn340-two-round-v1","2026-11-09","KBANK","task3","morning")
    outbox=DurablePredictionOutbox(tmp_path,verify=False)
    with ThreadPoolExecutor(max_workers=2) as pool:
        claims=list(pool.map(lambda _:outbox.reserve(identity,claimed_at="2026-11-09T09:28:00+07:00"),range(2)))
    assert sum(claim is not None for claim in claims)==1
    assert len(outbox.incomplete_claims())==1


def test_acknowledged_slot_can_receive_a_later_distinct_attempt(tmp_path):
    identity = ("cn340-two-round-v1", "2026-11-09", "KBANK", "task3", "morning")
    outbox = DurablePredictionOutbox(tmp_path, verify=False)
    first = request()
    outbox.enqueue(identity, first, queued_at="2026-11-09T09:29:06+07:00")
    outbox.acknowledge(first["request_key"], acknowledged_at="2026-11-09T09:29:07+07:00")
    second = request("00000000-0000-0000-0000-000000000003", 242)
    outbox.enqueue(identity, second, queued_at="2026-11-09T09:29:08+07:00")
    assert outbox.get_pending(identity) == second


def test_confirmed_result_keeps_database_timestamp_without_copying_audit_payload(tmp_path):
    identity=("cn340-two-round-v1","2026-11-09","KBANK","task3","morning")
    outbox=DurablePredictionOutbox(tmp_path,verify=False)
    original=request()
    outbox.enqueue(identity,original,queued_at="2026-11-09T09:29:06+07:00")
    outbox.acknowledge(original["request_key"],acknowledged_at="2026-11-09T09:30:37+07:00",
        persisted_row={"created_at":"2026-11-09T09:30:37+07:00","revision_no":1,
                       "supersedes_attempt_id":"old","request_payload":{"large":"audit"}})
    confirmed=DurablePredictionOutbox(tmp_path,verify=False).latest_confirmed(identity)
    assert confirmed==(original,{"created_at":"2026-11-09T09:30:37+07:00","revision_no":1,
                                  "supersedes_attempt_id":"old"})


def test_live_outbox_path_must_be_configured_and_temporary_storage_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr("src.live_fetcher.prediction.durable_outbox.platform.system", lambda: "Linux")
    monkeypatch.delenv("CN340_PREDICTION_OUTBOX_PATH", raising=False)
    with pytest.raises(OutboxError, match="must point to a verified persistent mount"):
        configured_outbox_path()
    with pytest.raises(OutboxError, match="temporary storage"):
        verify_persistent_directory(Path("/private/var/folders"))
    monkeypatch.setenv("CN340_PREDICTION_OUTBOX_PATH", str(tmp_path))
    with patch("src.live_fetcher.prediction.durable_outbox.verify_persistent_directory",
               side_effect=OutboxError("temporary storage")):
        with pytest.raises(OutboxError, match="temporary storage"):
            configured_outbox_path()


def test_worker_reconciles_each_pending_request_after_deadline_independently(tmp_path):
    from unittest.mock import patch

    from src.live_fetcher.market_data.supabase_storage import StorageError
    from src.live_fetcher.operations import runtime

    first_identity=("cn340-two-round-v1","2026-11-09","ADVANC","task2","morning")
    second_identity=("cn340-two-round-v1","2026-11-09","KBANK","task3","morning")
    first={**request("00000000-0000-0000-0000-000000000011"),"slot":{
        "contract_version":first_identity[0],"trade_date":first_identity[1],"symbol":first_identity[2],
        "task":first_identity[3],"round":first_identity[4]}}
    second={**request("00000000-0000-0000-0000-000000000012"),"slot":{
        "contract_version":second_identity[0],"trade_date":second_identity[1],"symbol":second_identity[2],
        "task":second_identity[3],"round":second_identity[4]}}
    outbox=DurablePredictionOutbox(tmp_path,verify=False)
    outbox.enqueue(first_identity,first,queued_at="2026-11-09T09:29:06+07:00")
    outbox.enqueue(second_identity,second,queued_at="2026-11-09T09:29:07+07:00")

    class Storage:
        def record_prediction_round_attempt(self, value):
            if value["slot"]["symbol"]=="KBANK":
                raise StorageError("timeout")
            return {"request_key":value["request_key"],"created_at":"2026-11-09T09:30:37+07:00"}

    with patch("src.live_fetcher.prediction.durable_outbox.verify_persistent_directory", return_value=Path(tmp_path)), \
         patch.object(runtime,"configured_outbox_path",return_value=Path(tmp_path)), \
         patch.object(runtime,"make_storage",return_value=Storage()):
        result=runtime.reconcile_pending_round_writes()
    assert result=={"status":"PARTIAL_FAILURE","pending":2,"confirmed":1,"unresolved":1,
                    "unresolved_claims":0}
    assert outbox.pending()==[second]
