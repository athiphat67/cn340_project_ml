from datetime import date
from pathlib import Path
import json

import pytest

from src.live_fetcher.dashboard.round_evaluation import (
    build_round_outcome, evaluate_rounds, validate_round_outcome,
)
from src.live_fetcher.operations.import_round_outcomes import validate_file
from src.live_fetcher.prediction.prediction_schedule import load_round_policy, round_slots_for_date

DAY = date(2026, 11, 9)
POLICY = load_round_policy()


def slot_for(task, round_name, symbol="ADVANC"):
    return next(item for item in round_slots_for_date(DAY) if
                item.task == task and item.round == round_name and item.symbol == symbol)


def provenance(round_name):
    final = "12:31:00" if round_name == "morning" else "16:31:00"
    reference_time = "10:01:00" if round_name == "morning" else "13:56:00"
    reference_start = "10:00:00" if round_name == "morning" else "13:55:00"
    return {"source": "reviewed-fixture", "received_at": f"2026-11-09T{final}+07:00",
            "content_hash": "a" * 64, "finality": "final", "policy_version": POLICY.contract_version,
            "actual_approved": True, "reference_approved": True, "reference_source": "reviewed-reference",
            "reference_received_at": f"2026-11-09T{reference_time}+07:00", "reference_content_hash": "b" * 64,
            "reference_bar_start": f"2026-11-09T{reference_start}+07:00", "reference_field": "open"}


def outcome(task, round_name, *, symbol="ADVANC", actual=10.1, reference=10.0, **changes):
    target = POLICY.target(task, round_name)
    row = build_round_outcome(trade_date=DAY.isoformat(), symbol=symbol, task=task,
        round_name=round_name, actual_value=actual, reference_value=reference if task == "task2" else None,
        reference_kind=target.reference_kind, provenance=provenance(round_name))
    return {**row, **changes}


def attempt(task, round_name, *, symbol="ADVANC", value=None, created=None, issued=None,
            revision=0, attempt_id="attempt-0", release="release-A", status="SUCCEEDED"):
    slot = slot_for(task, round_name, symbol)
    default_time = "09:25:00" if round_name == "morning" else "12:55:00"
    return {"contract_version": POLICY.contract_version, "trade_date": DAY.isoformat(), "symbol": symbol,
        "task": task, "round": round_name, "attempt_id": attempt_id, "revision_no": revision,
        "release_id": release, "execution_status": status,
        "release_state": "READY", "input_state": "READY", "execution_mode": "LIVE",
        "prediction_label": value if task == "task2" else None,
        "predicted_close": value if task == "task3" else None,
        "issued_at": issued or f"2026-11-09T{default_time}+07:00",
        "created_at": created or f"2026-11-09T{default_time}+07:00",
        "deadline_at": slot.deadline_at.isoformat()}


@pytest.mark.parametrize("task,round_name",[(task,round_name) for task in ("task2","task3")
                                              for round_name in ("morning","afternoon")])
def test_builds_each_target_with_provenance_and_reference_policy(task, round_name):
    row = outcome(task, round_name)
    assert row["target_definition_id"] == POLICY.target(task, round_name).id
    assert row["outcome_kind"] == POLICY.target(task, round_name).actual_kind
    assert row["provenance"]["finality"] == "final"
    assert validate_round_outcome(row)[1] is None
    assert (row["value_label"] == "Up") if task == "task2" else row["value_numeric"] == row["actual_value"]


@pytest.mark.parametrize("changes,reason",[
    ({"target_definition_id":"legacy-target"},"contract_mismatch"),
    ({"provenance":{"source":"x"}},"provenance_incomplete"),
    ({"provenance":{**provenance("morning"),"finality":"provisional"}},"outcome_not_final"),
    ({"provenance":{**provenance("morning"),"actual_approved":False}},"outcome_not_final"),
    ({"reference_kind":"first_m1_proxy"},"reference_unavailable"),
    ({"provenance":{**provenance("morning"),"reference_approved":False}},"reference_unavailable"),
    ({"provenance":{**provenance("morning"),"reference_received_at":"2026-11-09T09:21:00+07:00"}},"reference_unavailable"),
    ({"provenance":{**provenance("morning"),"reference_field":"close"}},"reference_unavailable"),
    ({"provenance":{**provenance("morning"),"reference_bar_start":"2026-11-09T09:54:00+07:00"}},"reference_unavailable"),
    ({"value_label":"Not Up"},"label_actual_mismatch"),
])
def test_outcome_requires_exact_target_finality_and_reference(changes, reason):
    row=outcome("task2","morning",**changes)
    assert validate_round_outcome(row)[1]==reason


def test_outcome_evidence_received_before_actual_session_close_is_not_final():
    row=outcome("task3","afternoon",provenance={**provenance("afternoon"),"received_at":"2026-11-09T13:00:00+07:00"})
    assert validate_round_outcome(row)[1]=="outcome_not_final"


def test_morning_task2_reference_must_be_exactly_the_1000_entry_bar():
    row = outcome("task2", "morning")
    changed = {**row, "provenance": {**row["provenance"],
        "reference_bar_start": "2026-11-09T09:59:00+07:00"}}
    assert validate_round_outcome(changed)[1] == "reference_unavailable"


def test_task2_tie_and_afternoon_open_after_prediction_are_valid():
    row = outcome("task2", "afternoon", actual=10.0, reference=10.0)
    assert row["value_label"] == "Not Up"
    assert validate_round_outcome(row)[1] is None


def test_canonical_round_output_uses_exact_slot_and_first_on_time_record():
    rows=[attempt("task2","morning",value="Up",created="2026-11-09T09:31:00+07:00",attempt_id="late"),
          attempt("task2","morning",value="Up",attempt_id="first"),
          attempt("task2","morning",value="Not Up",revision=1,attempt_id="correction",release="release-B"),
          attempt("task2","afternoon",value="Up",attempt_id="other-round")]
    results=evaluate_rounds(rows,[outcome("task2","morning")],start=DAY,end=DAY)
    assert len(results["groups"])==1
    assert results["groups"][0]["samples"][0]["attempt_id"]=="first"
    assert results["groups"][0]["n"]==1
    assert sum(row["slots"] for row in results["coverage"])==8


def test_round_task_symbol_release_groups_do_not_pool_and_metrics_are_null_when_undefined():
    rows=[attempt("task2","morning",value="Up",symbol="ADVANC",attempt_id="a"),
          attempt("task2","morning",value="Up",symbol="KBANK",attempt_id="b",release="release-B")]
    outcomes=[outcome("task2","morning",symbol="ADVANC"),outcome("task2","morning",symbol="KBANK")]
    results=evaluate_rounds(rows,outcomes,start=DAY,end=DAY)
    assert len(results["groups"])==2
    assert all(group["balanced_accuracy"] is None for group in results["groups"])
    assert all(group["f1_up"]==1.0 for group in results["groups"])


def test_task3_metrics_and_cross_round_join_are_separate():
    rows=[attempt("task3","morning",value=11,attempt_id="morning"),
          attempt("task3","afternoon",value=12,attempt_id="afternoon")]
    outcomes=[outcome("task3","afternoon",actual=10.0)]
    results=evaluate_rounds(rows,outcomes,start=DAY,end=DAY)
    assert len(results["groups"])==1
    assert results["groups"][0]["round"]=="afternoon"
    assert results["groups"][0]["mae"]==2
    assert results["groups"][0]["rmse"]==2


def test_pending_or_replay_attempts_are_never_scored_as_live_outputs():
    rows=[{**attempt("task2","morning",value="Up"),"release_state":"PENDING_HANDOFF"},
          {**attempt("task2","morning",value="Up",attempt_id="replay"),"execution_mode":"REPLAY"}]
    result=evaluate_rounds(rows,[outcome("task2","morning")],start=DAY,end=DAY)
    assert result["groups"]==[]
    assert result["excluded"]["prediction_missing"]==8


def test_old_contract_attempt_cannot_fall_back_into_new_round_metrics():
    legacy={**attempt("task2","morning",value="Up"),"contract_version":"legacy"}
    result=evaluate_rounds([legacy],[outcome("task2","morning")],start=DAY,end=DAY)
    assert result["groups"]==[]


def test_outcome_importer_fails_closed_and_rejects_duplicate_logical_slot(tmp_path: Path):
    row=outcome("task3","morning")
    path=tmp_path/"outcomes.json"
    path.write_text(json.dumps([row]),encoding="utf-8")
    accepted,rejected=validate_file(path)
    assert len(accepted)==1 and rejected==[]
    path.write_text(json.dumps([row,row]),encoding="utf-8")
    with pytest.raises(ValueError,match="duplicate logical slots"):
        validate_file(path)
