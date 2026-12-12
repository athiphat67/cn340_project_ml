"""Batch A acceptance: synthetic fixtures only, no model or database access."""

from dataclasses import FrozenInstanceError
from datetime import date, datetime, time, timedelta
import json
from unittest.mock import Mock, patch

import pytest

from src.live_fetcher.operations import runtime
from src.live_fetcher.operations.predict_once import main
from src.live_fetcher.operations.worker import tick
from src.live_fetcher.prediction.input_snapshot import (
    FileInputProvider, InputRead, InputRequirement, RecordsInputProvider, SnapshotError, build_snapshot,
)
from src.live_fetcher.prediction.model_adapters import (
    ReleaseRegistry, ReleaseState, RoundRelease, Task2Result, Task3Result,
)
from src.live_fetcher.prediction.prediction_adapter import PredictionAdapterError, validate_round_result
from src.live_fetcher.prediction.prediction_runner import PredictionRunError, RoundRunState, run_round_batch
from src.live_fetcher.prediction.prediction_schedule import (
    RELEASES, ScheduleError, THAI, due_rounds, load_round_policy, round_slots_for_date,
)
from src.live_fetcher.prediction.trading_calendar import CalendarUnavailable, load_calendar
from src.live_fetcher.market_data.supabase_storage import StorageError


DAY = date(2026, 11, 9)
POLICY = load_round_policy()


def at(clock, day=DAY):
    return datetime.combine(day, time.fromisoformat(clock), tzinfo=THAI)


def bar(*, start="12:29:00", end="12:30:00", received="12:50:00", ingested=None,
        revision=0, symbol="ADVANC", **changes):
    result = dict(kind="bars", data_kind="provider_1m_bar", symbol=symbol,
        provider_symbol=symbol + ".TEST", source="approved_fixture", interval="1m",
        trade_date=DAY.isoformat(), event_start=at(start).isoformat(), event_end=at(end).isoformat(),
        received_at=at(received).isoformat(), ingested_at=at(ingested or received).isoformat(),
        timestamp_convention="bar_open", price_basis="raw",
        fields={"open": 100., "high": 102., "low": 99., "close": 101., "volume": 20.},
        units={"open": "THB", "high": "THB", "low": "THB", "close": "THB", "volume": "shares"},
        content_hash="a" * 64, revision_id=f"fixture-{revision}", revision_no=revision,
        complete=True, session="morning", quality="healthy", reference_kind=None)
    result.update(changes)
    return result


def reference(**changes):
    row = bar()
    event = at("17:00:00", date(2026, 11, 6)).isoformat()
    row.update(kind="daily_references", data_kind="daily_reference", interval="1d",
               trade_date="2026-11-06", event_start=event, event_end=event,
               received_at=event, ingested_at=event, timestamp_convention="reference_event",
               reference_kind="official_daily_close", fields={"close": 101.}, units={"close": "THB"},
               session="official_close")
    row.update(changes)
    return row


def requirement(**changes):
    values = dict(kind="bars", symbols=("ADVANC",), source="approved_fixture", interval="1m",
                  lookback_days=4, fields=("close",), min_records=1, sessions=("morning",),
                  units=(("close", "THB"),))
    values.update(changes)
    return InputRequirement(**values)


def release(task="task3", round_name="afternoon", **changes):
    timing = next(item for item in POLICY.timings if item.name == round_name)
    values = dict(release_id="fixture-release", contract_version=POLICY.contract_version,
        task=task, round=round_name, target_definition_id=POLICY.target(task, round_name).id,
        symbols=("ADVANC",), event_cutoff=timing.event_cutoff, receipt_cutoff=timing.receipt_cutoff,
        inputs=(requirement(),), output_unit=POLICY.target(task, round_name).output_unit)
    values.update(changes)
    return RoundRelease(**values)


class Adapter:
    def __init__(self, output=Task3Result(101.25), failures=0):
        self.output, self.failures, self.snapshots = output, failures, []

    def prepare(self, snapshot, spec):
        self.snapshots.append(snapshot)
        return snapshot

    def predict(self, prepared, context):
        if self.failures:
            self.failures -= 1
            raise RuntimeError("fixture failure")
        return self.output


class RoundStorage:
    prediction_round_attempts = staticmethod(lambda **_filters: [])

    def __init__(self, *, fail_after_write=None, fail_before_write=None, created_at=None):
        self.rows = []
        self.requests = []
        self.fail_after_write = fail_after_write
        self.fail_before_write = fail_before_write
        self.created_at = created_at

    def complete_prediction_round_read(self, _method, *, identity, **_filters):
        return list(self.rows)

    def record_prediction_round_attempt(self, request):
        self.requests.append(request)
        if self.fail_before_write == request["slot"]["task"]:
            self.fail_before_write = None
            raise StorageError("fixture timeout before write")
        existing = next((row for row in self.rows if row["request_key"] == request["request_key"]), None)
        if existing is None:
            slot, attempt = request["slot"], request["attempt"]
            existing = {**slot, **attempt, "attempt_id": request["attempt_id"],
                        "request_key": request["request_key"], "revision_no": 0,
                        "created_at": self.created_at or attempt["issued_at"]}
            self.rows.append(existing)
        if self.fail_after_write == request["slot"]["task"]:
            self.fail_after_write = None
            raise StorageError("fixture timeout after write")
        return existing


def registry_for(spec=None, adapter=None, state=ReleaseState.READY):
    spec = spec or release()
    registry = ReleaseRegistry()
    registry.register(spec.task, spec.round, "ADVANC", release=spec, adapter=adapter or Adapter(), state=state)
    return registry


def run(**kwargs):
    values = dict(now=at("12:52:00"), execution_mode="REPLAY", rounds=("afternoon",))
    values.update(kwargs)
    return run_round_batch(**values)


def local_outbox(tmp_path):
    from pathlib import Path
    from unittest.mock import patch
    from src.live_fetcher.prediction.durable_outbox import DurablePredictionOutbox

    with patch("src.live_fetcher.prediction.durable_outbox.verify_persistent_directory",
               return_value=Path(tmp_path)):
        return DurablePredictionOutbox(tmp_path)


def slot():
    return next(item for item in round_slots_for_date(DAY) if item.task == "task3" and item.round == "afternoon"
                and item.symbol == "ADVANC")


def snapshot(rows, req=None, provider=None):
    selected = slot()
    return build_snapshot(provider or RecordsInputProvider(tuple(rows), provenance="fixture"), selected,
                          (req or requirement(),), event_cutoff_at=selected.event_cutoff_at,
                          receipt_cutoff_at=selected.receipt_cutoff_at)


def test_november_9_exactly_eight_slots_and_four_targets():
    slots = round_slots_for_date(DAY)
    assert len(slots) == len({item.identity for item in slots}) == 8
    assert {item.task for item in slots} == {"task2", "task3"}
    assert {item.symbol for item in slots} == {"ADVANC", "KBANK"}
    assert len({item.target_definition_id for item in slots}) == 4
    for item in slots:
        assert item.trade_date == DAY
        assert "source" not in item.as_dict()
        expected = (("09:15", "09:20", "09:20", "09:22", "09:30") if item.round == "morning"
                    else ("12:45", "12:30", "12:50", "12:52", "13:00"))
        assert tuple(getattr(item, name).strftime("%H:%M") for name in (
            "preparation_at", "event_cutoff_at", "receipt_cutoff_at", "inference_start_at", "deadline_at")) == expected


@pytest.mark.parametrize("day", ["2026-01-01", "2026-01-02", "2026-03-03", "2026-04-06",
    "2026-04-13", "2026-04-14", "2026-04-15", "2026-05-01", "2026-05-04", "2026-06-01",
    "2026-06-03", "2026-07-28", "2026-07-29", "2026-08-12", "2026-10-13", "2026-10-16",
    "2026-10-23", "2026-12-07", "2026-12-10", "2026-12-31", "2026-11-07", "2026-11-08"])
def test_verified_closures_and_weekends_have_no_slots(day):
    assert round_slots_for_date(date.fromisoformat(day)) == ()


def test_calendar_versions_do_not_reinterpret_legacy():
    legacy = load_calendar()
    reviewed = load_calendar(version=POLICY.calendar_version)
    assert legacy.is_trading_day(date(2026, 3, 3))
    assert not reviewed.is_trading_day(date(2026, 3, 3))
    assert not legacy.is_trading_day(date(2026, 7, 30))
    assert reviewed.is_trading_day(date(2026, 7, 30))
    assert len(round_slots_for_date(date(2026, 7, 30))) == 8
    with pytest.raises(ScheduleError, match="version mismatch"):
        round_slots_for_date(DAY, calendar=legacy)
    with pytest.raises(CalendarUnavailable):
        load_calendar(version="unreviewed")
    assert len(round_slots_for_date(date(2027, 1, 4))) == 8
    assert not legacy.is_trading_day(date(2027, 2, 22)) and not reviewed.is_trading_day(date(2027, 2, 22))
    for day in (date(2028, 1, 1), date(2028, 1, 4)):
        with pytest.raises(CalendarUnavailable):
            round_slots_for_date(day)


@pytest.mark.parametrize("clock,expected", [("09:14:59", ()), ("09:15:00", ("morning",)),
    ("09:29:59.999999", ("morning",)), ("09:30:00", ()), ("12:44:59", ()),
    ("12:45:00", ("afternoon",)), ("12:59:59.999999", ("afternoon",)), ("13:00:00", ())])
def test_round_dispatch_boundaries(clock, expected):
    assert due_rounds(at(clock)) == expected


def test_missing_handoffs_are_visible_null_outputs_without_input_or_adapter_access():
    result = run(rounds=None, provider=Mock())
    assert result["expected_slots"] == 8
    assert result["outputs_produced"] == result["rows_created"] == 0
    assert all(row["release_state"] == "PENDING_HANDOFF" and row["prediction"] is None for row in result["slots"])
    assert result["persistence"] == "LOCAL_REPLAY"


def test_live_missing_handoffs_are_durably_pending_with_null_predictions(tmp_path):
    storage = RoundStorage()
    with patch("src.live_fetcher.prediction.prediction_runner.datetime", wraps=datetime) as clock:
        clock.now.return_value = at("12:52:00")
        result = run_round_batch(storage=storage, outbox=local_outbox(tmp_path), execution_mode="LIVE", rounds=("afternoon",))
    assert result["rows_created"] == 4 and len(storage.rows) == 4
    assert result["status"] == "PARTIAL_FAILURE"
    assert all(row["persisted"] and row["prediction"] is None for row in result["slots"])
    assert all(row["release_state"] == "PENDING_HANDOFF" for row in result["slots"])


def test_live_uncertain_write_retries_the_exact_request_without_rerunning_adapter(tmp_path):
    storage, state, adapter = RoundStorage(fail_after_write="task3"), RoundRunState(), Adapter()
    registry = registry_for(adapter=adapter)
    durable = local_outbox(tmp_path)
    with patch("src.live_fetcher.prediction.prediction_runner.datetime", wraps=datetime) as clock:
        clock.now.return_value = at("12:52:00")
        first = run_round_batch(storage=storage, state=state, registry=registry,
            provider=RecordsInputProvider((bar(),), provenance="fixture"), outbox=durable, rounds=("afternoon",))
        second = run_round_batch(storage=storage, state=state, registry=registry,
            provider=RecordsInputProvider((bar(),), provenance="fixture"), outbox=durable, rounds=("afternoon",))
    assert first["slots"][2]["result_availability"] == "PERSISTENCE_UNKNOWN"
    assert first["slots"][2]["prediction"] is None
    assert first["status"] == "PARTIAL_FAILURE"
    assert second["slots"][2]["result_availability"] == "PERSISTED_ON_TIME"
    assert len(storage.rows) == 4
    assert storage.requests[2] == storage.requests[4]
    assert len(adapter.snapshots) == 1


def test_restart_replays_original_outbox_request_after_timeout_before_write(tmp_path):
    storage = RoundStorage(fail_before_write="task3")
    durable = local_outbox(tmp_path)
    first_adapter = Adapter()
    with patch("src.live_fetcher.prediction.prediction_runner.datetime", wraps=datetime) as clock:
        clock.now.return_value = at("12:52:00")
        first = run_round_batch(storage=storage, outbox=durable, registry=registry_for(adapter=first_adapter),
            provider=RecordsInputProvider((bar(),), provenance="fixture"), rounds=("afternoon",))
    request = durable.get_pending(slot().identity)
    assert request and request["attempt"]["predicted_close"] == 101.25
    assert request["request_key"] == storage.requests[2]["request_key"]
    restarted_adapter = Adapter()
    with patch("src.live_fetcher.prediction.prediction_runner.datetime", wraps=datetime) as clock:
        clock.now.return_value = at("12:53:00")
        second = run_round_batch(storage=storage, outbox=local_outbox(tmp_path),
            registry=registry_for(adapter=restarted_adapter), provider=Mock(), rounds=("afternoon",))
    assert first["status"] == "PARTIAL_FAILURE"
    assert second["status"] == "PARTIAL_FAILURE" and second["outputs_reused"] == 4
    assert restarted_adapter.snapshots == []
    assert storage.requests[2] == storage.requests[4]
    assert durable.get_pending(slot().identity) is None


def test_live_persisted_success_is_reused_after_process_restart(tmp_path):
    storage, adapter = RoundStorage(), Adapter()
    durable = local_outbox(tmp_path)
    with patch("src.live_fetcher.prediction.prediction_runner.datetime", wraps=datetime) as clock:
        clock.now.return_value = at("12:52:00")
        first = run_round_batch(storage=storage, registry=registry_for(adapter=adapter),
            provider=RecordsInputProvider((bar(),), provenance="fixture"), outbox=durable, rounds=("afternoon",))
    restored_adapter, restored_provider = Adapter(), Mock()
    with patch("src.live_fetcher.prediction.prediction_runner.datetime", wraps=datetime) as clock:
        clock.now.return_value = at("12:53:00")
        second = run_round_batch(storage=storage, registry=registry_for(adapter=restored_adapter),
            provider=restored_provider, outbox=durable, rounds=("afternoon",))
    assert first["outputs_produced"] == second["outputs_produced"] == 1
    assert second["outputs_reused"] == 4
    restored_provider.read_bars.assert_not_called()
    assert restored_adapter.snapshots == []


def test_confirmed_outbox_result_prevents_inference_if_ledger_read_later_fails(tmp_path):
    durable=local_outbox(tmp_path);storage=RoundStorage();adapter=Adapter()
    with patch("src.live_fetcher.prediction.prediction_runner.datetime", wraps=datetime) as clock:
        clock.now.return_value=at("12:52:00")
        first=run_round_batch(storage=storage,outbox=durable,registry=registry_for(adapter=adapter),
            provider=RecordsInputProvider((bar(),),provenance="fixture"),rounds=("afternoon",))

    class UnavailableLedger(RoundStorage):
        def complete_prediction_round_read(self,*_args,**_kwargs):
            raise StorageError("temporary read failure")

    retry_storage=UnavailableLedger()
    retry_adapter=Adapter()
    with patch("src.live_fetcher.prediction.prediction_runner.datetime", wraps=datetime) as clock:
        clock.now.return_value=at("12:53:00")
        second=run_round_batch(storage=retry_storage,outbox=local_outbox(tmp_path),
            registry=registry_for(adapter=retry_adapter),provider=Mock(),rounds=("afternoon",))
    assert first["slots"][2]["result_availability"]=="PERSISTED_ON_TIME"
    assert second["slots"][2]["result_availability"]=="PERSISTED_ON_TIME"
    assert second["outputs_reused"]==4 and retry_adapter.snapshots==[]
    assert retry_storage.requests==[]


def test_success_persisted_after_deadline_is_not_exposed(tmp_path):
    storage = RoundStorage(created_at=at("13:00:00").isoformat())
    with patch("src.live_fetcher.prediction.prediction_runner.datetime", wraps=datetime) as clock:
        clock.now.return_value = at("12:52:00")
        result = run_round_batch(storage=storage, registry=registry_for(),
            provider=RecordsInputProvider((bar(),), provenance="fixture"), outbox=local_outbox(tmp_path), rounds=("afternoon",))
    assert result["slots"][2]["execution_status"] == "SUCCEEDED"
    assert result["slots"][2]["result_availability"] == "LATE_OR_UNVERIFIED"
    assert result["slots"][2]["prediction"] is None


def test_task3_model_metadata_survives_durable_retry_and_readback(tmp_path):
    metadata = {"actual_model": "ols_small", "shrinkage": 0.5,
                "model_file_sha256": "a" * 64,
                "input_path": {"s50": {"state": "MISSING"}}}
    storage, durable = RoundStorage(fail_before_write="task3"), local_outbox(tmp_path)
    adapter = Adapter(output=Task3Result(101.25, "incomplete input", metadata))
    with patch("src.live_fetcher.prediction.prediction_runner.datetime", wraps=datetime) as clock:
        clock.now.return_value = at("12:52:00")
        run_round_batch(storage=storage, outbox=durable, registry=registry_for(adapter=adapter),
            provider=RecordsInputProvider((bar(),), provenance="fixture"), rounds=("afternoon",))
    request = durable.get_pending(slot().identity)
    assert request["attempt"]["audit"]["model_metadata"] == metadata
    with patch("src.live_fetcher.prediction.prediction_runner.datetime", wraps=datetime) as clock:
        clock.now.return_value = at("12:53:00")
        result = run_round_batch(storage=storage, outbox=local_outbox(tmp_path),
            registry=registry_for(adapter=Adapter()), provider=Mock(), rounds=("afternoon",))
    assert result["slots"][2]["prediction"]["model_metadata"] == metadata
    assert result["slots"][2]["prediction"]["input_warning"] == "incomplete input"
    assert storage.requests[2]["attempt"]["audit"]["model_metadata"] == metadata


@pytest.mark.parametrize("changes", [dict(contract_version="legacy"), dict(target_definition_id="old-next-day"),
    dict(event_cutoff=time(15, 59)), dict(receipt_cutoff=time(13)), dict(output_unit="returns"),
    dict(price_basis="adjusted"), dict(symbols=("KBANK",)), dict(python_version="3.12")])
def test_incompatible_releases_block_before_input_or_adapter(changes):
    adapter, provider = Mock(), Mock()
    result = run(registry=registry_for(release(**changes), adapter), provider=provider)
    row = result["slots"][2]
    assert row["release_state"] == "BLOCKED" and row["reason"] == "incompatible_contract"
    assert row["prediction"] is None
    provider.read_bars.assert_not_called()
    adapter.prepare.assert_not_called()


def test_old_release_objects_are_rejected_and_task1_registration_is_rejected():
    registry = ReleaseRegistry()
    registry.register("task3", "afternoon", "ADVANC", release=RELEASES[("task3", "intraday")], adapter=Mock())
    assert run(registry=registry)["slots"][2]["reason"] == "incompatible_contract"
    with pytest.raises(RuntimeError, match="unsupported release"):
        registry.register("task1", "morning", "ADVANC")


def test_explicit_readiness_and_incomplete_handoff_do_not_call_adapter():
    adapter = Mock()
    for state in (ReleaseState.PENDING_HANDOFF, ReleaseState.BLOCKED):
        result = run(registry=registry_for(adapter=adapter, state=state))
        assert result["slots"][2]["release_state"] == state.value
        assert result["slots"][2]["prediction"] is None
    adapter.prepare.assert_not_called()
    assert run(registry=registry_for(release(inputs=())))["slots"][2]["reason"] == "incomplete_handoff"


def test_adapter_input_coverage_error_is_reported_as_blocked_without_prediction():
    class MissingInputAdapter(Adapter):
        def prepare(self, _snapshot, _release):
            from src.live_fetcher.prediction.input_snapshot import SnapshotError
            raise SnapshotError("input_coverage_missing:point_in_time_xd_ledger")

    result = run(registry=registry_for(adapter=MissingInputAdapter()), provider=RecordsInputProvider(
        (bar(),), provenance="fixture"))
    row = result["slots"][2]
    assert row["release_state"] == "READY"
    assert row["input_state"] == "BLOCKED"
    assert row["execution_status"] == "FAILED"
    assert row["prediction"] is None
    assert row["reason"] == "input_coverage_missing:point_in_time_xd_ledger"


def test_morning_excludes_event_receipt_and_ingestion_at_0920():
    selected = next(item for item in round_slots_for_date(DAY)
                    if item.task == "task3" and item.round == "morning" and item.symbol == "ADVANC")
    base = bar(start="09:17:00", end="09:18:00", received="09:19:00")
    rows = [base,
            bar(start="09:19:00", end="09:20:00", received="09:19:00"),
            bar(start="09:16:00", end="09:17:00", received="09:20:00"),
            bar(start="09:15:00", end="09:16:00", received="09:19:00", ingested="09:20:00")]
    result = build_snapshot(RecordsInputProvider(tuple(rows), provenance="fixture"), selected,
                            (requirement(),), event_cutoff_at=selected.event_cutoff_at,
                            receipt_cutoff_at=selected.receipt_cutoff_at)
    assert len(result.records) == 1
    assert result.records[0].event_end == at("09:18:00")


def test_exact_event_and_receipt_cutoffs_are_eligible_and_future_rows_cannot_change_snapshot():
    base = snapshot([bar()])
    future = [bar(start="12:30:00", end="12:31:00", fields={"bad": float("nan")}),
              bar(received="12:50:00.000001", revision=1, fields={"bad": "future"}),
              bar(ingested="12:50:00.000001", revision=2, fields={"bad": "future"})]
    assert snapshot([bar(), *future]) == base
    assert dict(base.records[0].fields)["close"] == 101.


def test_cutoff_is_rechecked_for_an_unbounded_storage_adapter():
    provider = Mock()
    provider.read_bars.return_value = InputRead((bar(), bar(received="12:51:00", revision=1,
        fields={"close": 999999.})), "storage-fixture", True)
    result = snapshot([], provider=provider)
    assert len(result.records) == 1
    args = provider.read_bars.call_args.args
    assert args[0:2] == (("ADVANC",), "1m")
    assert args[2][1] == at("12:30:00") and args[3] == at("12:50:00")


def test_latest_revision_is_selected_only_among_receipt_eligible_rows():
    first = bar(received="12:40:00")
    second = bar(received="12:45:00", revision=1, fields={**first["fields"], "close": 102.})
    result = snapshot([second, first, bar(received="12:51:00", revision=2)])
    assert len(result.records) == 1 and result.records[0].revision_id == "fixture-1"
    assert snapshot([first, second]) == snapshot([second, first])
    with pytest.raises(SnapshotError, match="invalid_input_evidence"):
        snapshot([first, {**second, "complete": False}])
    with pytest.raises(SnapshotError, match="ambiguous_input_revision"):
        snapshot([first, {**first, "content_hash": "b" * 64}])


@pytest.mark.parametrize("changes,reason", [
    ({"complete": False}, "invalid_input_evidence"), ({"quality": "degraded"}, "input_contract_mismatch"),
    ({"price_basis": "adjusted"}, "input_contract_mismatch"), ({"content_hash": "absent"}, "invalid_input_evidence"),
    ({"data_kind": "quote_snapshot"}, "invalid_bar"), ({"session": "afternoon"}, "input_coverage_missing"),
    ({"event_start": at("12:28:00").isoformat()}, "invalid_bar_interval"),
    ({"units": {"close": "percent"}}, "input_units_missing"),
    ({"fields": {"open": 100., "high": 99., "low": 98., "close": 101.},
      "units": {"open": "THB", "high": "THB", "low": "THB", "close": "THB"}}, "invalid_bar")])
def test_invalid_inputs_never_become_features(changes, reason):
    with pytest.raises(SnapshotError, match=reason):
        snapshot([bar(**changes)])


def test_historical_replay_uses_actual_late_receipts_but_keeps_event_cutoff():
    selected = next(item for item in round_slots_for_date(DAY)
                    if item.task == "task3" and item.round == "morning" and item.symbol == "ADVANC")
    req = InputRequirement(kind="daily_references", symbols=("ADVANC",), source="approved_fixture",
        interval="1d", lookback_days=4, fields=("close",), min_records=1,
        sessions=("official_close",), qualities=("healthy",), price_bases=("raw",),
        reference_kind="official_daily_close", units=(("close", "THB"),))
    late_receipt = reference(received_at=at("20:00:00").isoformat(),
                             ingested_at=at("20:01:00").isoformat())
    provider = RecordsInputProvider((late_receipt,), provenance="historical-import")
    with pytest.raises(SnapshotError, match="input_coverage_missing"):
        build_snapshot(provider, selected, (req,), event_cutoff_at=selected.event_cutoff_at,
                       receipt_cutoff_at=selected.receipt_cutoff_at)
    replay = build_snapshot(provider, selected, (req,), event_cutoff_at=selected.event_cutoff_at,
        receipt_cutoff_at=at("21:00:00"), historical_replay=True)
    assert replay.records[0].received_at == at("20:00:00")
    future_event = reference(trade_date="2026-11-09", event_start=at("16:30:00").isoformat(),
        event_end=at("16:30:00").isoformat(), received_at=at("20:00:00").isoformat(),
        ingested_at=at("20:01:00").isoformat())
    poisoned = RecordsInputProvider((late_receipt, future_event), provenance="historical-import")
    replay = build_snapshot(poisoned, selected, (req,), event_cutoff_at=selected.event_cutoff_at,
        receipt_cutoff_at=at("21:00:00"), historical_replay=True)
    assert len(replay.records) == 1 and replay.records[0].trade_date == "2026-11-06"


def test_latest_available_uses_late_revision_receipts_without_moving_event_cutoff():
    selected = next(item for item in round_slots_for_date(DAY)
                    if item.task == "task3" and item.round == "morning" and item.symbol == "ADVANC")
    req = InputRequirement(kind="daily_references", symbols=("ADVANC",), source="approved_fixture",
        interval="1d", lookback_days=4, fields=("close",), min_records=1,
        sessions=("official_close",), qualities=("healthy",), price_bases=("raw",),
        reference_kind="official_daily_close", units=(("close", "THB"),))
    late_receipt = reference(received_at=at("20:00:00").isoformat(),
                             ingested_at=at("20:01:00").isoformat())
    provider = RecordsInputProvider((late_receipt,), provenance="local-latest")
    latest = build_snapshot(provider, selected, (req,), event_cutoff_at=selected.event_cutoff_at,
        receipt_cutoff_at=at("21:00:00"), exploratory_latest=True)
    assert latest.records[0].received_at == at("20:00:00")
    assert latest.event_cutoff_at == selected.event_cutoff_at
    latest = build_snapshot(provider, selected, (req,), event_cutoff_at=at("21:00:00"),
                            receipt_cutoff_at=at("21:00:00"), exploratory_latest=True)
    assert latest.records[0].received_at == at("20:00:00")
    with pytest.raises(SnapshotError, match="invalid_snapshot_boundary"):
        build_snapshot(provider, selected, (req,), event_cutoff_at=at("21:00:00"),
                       receipt_cutoff_at=at("21:00:00"))


def test_latest_exploratory_can_include_market_events_after_morning_cutoff():
    slot = next(item for item in round_slots_for_date(DAY)
                if item.task == 'task2' and item.round == 'morning' and item.symbol == 'ADVANC')
    provider = RecordsInputProvider((bar(start='10:29:00',end='10:30:00',received='10:31:00'),), provenance='fixture')
    result = build_snapshot(provider,slot,(requirement(),),event_cutoff_at=at('11:00:00'),
                            receipt_cutoff_at=at('11:00:00'),exploratory_latest=True)
    assert result.records[0].event_end == at('10:30:00')
    with pytest.raises(SnapshotError,match='invalid_snapshot_boundary'):
        build_snapshot(provider,slot,(requirement(),),event_cutoff_at=at('11:00:00'),receipt_cutoff_at=at('11:00:00'))


def test_missing_rows_peers_units_and_gaps_fail_without_filling():
    for rows, req in [([], requirement()), ([bar()], requirement(min_records=2)),
                      ([bar()], requirement(symbols=("ADVANC", "KBANK"))),
                      ([bar()], requirement(units=(("volume", "lots"),)))]:
        with pytest.raises(SnapshotError):
            snapshot(rows, req)
    with pytest.raises(SnapshotError, match="input_gap"):
        snapshot([bar(start="12:27:00", end="12:28:00"), bar()], requirement(contiguous=True))


def test_incomplete_storage_read_is_not_empty_success():
    provider = Mock()
    provider.read_bars.return_value = InputRead((), "fixture", False)
    with pytest.raises(SnapshotError, match="input_read_incomplete"):
        snapshot([], provider=provider)


def test_daily_references_are_historical_only_and_never_afternoon_opening_labels():
    req = requirement(kind="daily_references", interval="1d", sessions=("official_close",),
                      reference_kind="official_daily_close")
    assert snapshot([reference()], req).records[0].trade_date == "2026-11-06"
    current = reference(trade_date=DAY.isoformat(), event_start=at("09:00:00").isoformat(),
                        event_end=at("09:00:00").isoformat(), received_at=at("09:00:00").isoformat(),
                        ingested_at=at("09:00:00").isoformat())
    assert snapshot([reference(), current], req) == snapshot([reference()], req)
    with pytest.raises(SnapshotError, match="input_coverage_missing"):
        snapshot([reference(reference_kind="approved_afternoon_open")], req)


def test_file_provider_and_snapshot_are_immutable(tmp_path):
    path = tmp_path / "normalized.json"
    path.write_text(json.dumps([bar()]))
    provider = FileInputProvider(path)
    result = snapshot([], provider=provider)
    path.write_text("[]")
    assert snapshot([], provider=provider) == result
    with pytest.raises(FrozenInstanceError):
        result.records[0].source = "changed"
    assert isinstance(result.records[0].fields, tuple)


def test_retry_recovers_blocked_input_then_freezes_snapshot_after_adapter_failure():
    state, adapter = RoundRunState(), Adapter(failures=1)
    registry = registry_for(adapter=adapter)
    first = run(registry=registry, state=state)
    assert first["slots"][2]["input_state"] == "BLOCKED"
    assert not state.successes and not state.snapshots
    provider = RecordsInputProvider((bar(),), provenance="fixture")
    failed = run(registry=registry, provider=provider, state=state)
    assert failed["slots"][2]["execution_status"] == "FAILED"
    assert failed["slots"][2]["prediction"] is None
    success = run(registry=registry, provider=Mock(side_effect=AssertionError), state=state)
    assert success["outputs_produced"] == 1
    assert adapter.snapshots[0] is adapter.snapshots[1]
    assert success["slots"][2]["snapshot_id"] == failed["slots"][2]["snapshot_id"]
    again = run(registry=registry, state=state)
    assert again["outputs_reused"] == 1 and len(adapter.snapshots) == 2
    assert success["slots"][2]["persisted"] is False
    assert success["slots"][2]["real_model_accuracy_eligible"] is False


def test_changed_release_cannot_replace_a_frozen_retry_snapshot():
    state = RoundRunState()
    run(registry=registry_for(adapter=Adapter(failures=1)), provider=RecordsInputProvider((bar(),), provenance="fixture"), state=state)
    result = run(registry=registry_for(release(release_id="replacement")), state=state)
    assert result["slots"][2]["reason"] == "frozen_snapshot_release_changed"
    assert result["outputs_produced"] == 0


@pytest.mark.parametrize("clock,execution,calls", [("12:49:59", "SCHEDULED", 0),
    ("12:50:00", "SCHEDULED", 0), ("12:51:59", "SCHEDULED", 0),
    ("12:52:00", "SUCCEEDED", 1), ("12:59:59.999999", "SUCCEEDED", 1),
    ("13:00:00", "DEADLINE_MISSED", 0)])
def test_inference_start_and_exclusive_deadline(clock, execution, calls):
    adapter = Adapter()
    result = run(now=at(clock), registry=registry_for(adapter=adapter),
                 provider=RecordsInputProvider((bar(),), provenance="fixture"))
    assert result["slots"][2]["execution_status"] == execution
    assert len(adapter.snapshots) == calls


def test_earlier_owner_cutoffs_are_supported():
    row = bar(received="12:40:00")
    spec = release(event_cutoff=time(12, 29), receipt_cutoff=time(12, 45))
    result = run(registry=registry_for(spec), provider=RecordsInputProvider((row,), provenance="fixture"))
    assert result["slots"][2]["input_state"] == "BLOCKED"


@pytest.mark.parametrize("task,result", [("task2", Task2Result("Other")), ("task2", Task2Result("Up", True)),
    ("task2", Task2Result("Up", float("nan"))), ("task2", Task2Result("Up", 1.1)),
    ("task3", Task3Result(0)), ("task3", Task3Result(float("inf"))),
    ("task3", Task3Result(True)), ("task3", {"predicted_close": 100.})])
def test_invalid_owner_outputs_are_rejected(task, result):
    with pytest.raises(PredictionAdapterError):
        validate_round_result(task, result)


def test_classification_keeps_owner_label_and_optional_probability():
    output = Task2Result("Not Up", .9)
    assert validate_round_result("task2", output) is output
    assert validate_round_result("task2", Task2Result("Up")).probability_up is None


@pytest.mark.parametrize("phase", ["prepare", "predict"])
def test_live_clock_is_resampled_after_slow_adapter_and_cannot_be_backdated(phase, tmp_path):
    current = [at("12:52:00")]
    adapter = Adapter()
    original = getattr(adapter, phase)

    def slow(*args):
        output = original(*args)
        current[0] = at("13:00:00")
        return output

    setattr(adapter, phase, slow)
    with patch("src.live_fetcher.prediction.prediction_runner.datetime", wraps=datetime) as clock:
        clock.now.side_effect = lambda tz: current[0]
        result = run_round_batch(registry=registry_for(adapter=adapter), rounds=("afternoon",),
                                provider=RecordsInputProvider((bar(),), provenance="fixture"),
                                storage=RoundStorage(), outbox=local_outbox(tmp_path), execution_mode="LIVE")
    row = result["slots"][2]
    assert row["execution_status"] == ("DEADLINE_MISSED" if phase == "prepare" else "LATE")
    assert row["prediction"] is None
    with pytest.raises(PredictionRunError, match="real clock"):
        run_round_batch(now=at("12:52:00"))
    with pytest.raises(PredictionRunError, match="real clock"):
        run_round_batch(trade_date=DAY)


def test_pending_and_blocked_attempts_can_recover_before_deadline():
    registry, state = ReleaseRegistry(), RoundRunState()
    pending = run(registry=registry, state=state)
    assert pending["slots"][2]["release_state"] == "PENDING_HANDOFF"
    registry.register("task3", "afternoon", "ADVANC", release=release(target_definition_id="old"), adapter=Adapter())
    blocked = run(registry=registry, state=state)
    assert blocked["slots"][2]["release_state"] == "BLOCKED"
    registry.register("task3", "afternoon", "ADVANC", release=release(), adapter=Adapter())
    ready = run(registry=registry, state=state, provider=RecordsInputProvider((bar(),), provenance="fixture"))
    assert ready["slots"][2]["execution_status"] == "SUCCEEDED"
    assert len(state.attempts) == 12


def test_worker_retries_pending_slots_and_never_uses_legacy_jobs():
    calls = []
    completed = set()

    def predict(*, rounds):
        calls.append(rounds)
        return run(rounds=rounds)

    with patch("src.live_fetcher.operations.worker.due_jobs", side_effect=AssertionError("legacy")):
        for clock in ("12:52:00", "12:52:05", "12:59:59", "13:00:00"):
            tick(at(clock), completed, predict=predict, round_mode=True)
        assert tick(at("12:52:00", date(2026, 3, 3)), completed,
                    predict=predict, round_mode=True)["status"] == "market_closed"
    assert calls == [("afternoon",)] * 3
    assert completed == set()


def test_worker_completes_only_durable_on_time_round_results():
    completed = set()
    ready = {"slots": [{"execution_status": "SUCCEEDED", "persisted": False,
                         "result_availability": "LOCAL_ONLY"}]}
    tick(at("12:52:00"), completed, predict=lambda **_kwargs: ready, round_mode=True)
    assert completed == set()
    ready["slots"][0].update(persisted=True, result_availability="PERSISTED_ON_TIME")
    tick(at("12:52:05"), completed, predict=lambda **_kwargs: ready, round_mode=True)
    assert len(completed) == 1


def test_worker_reports_unresolved_reconciliation_after_round_deadline():
    report=tick(at("13:05:00"),set(),round_mode=True,
        reconcile=lambda:{"status":"PARTIAL_FAILURE","pending":1,"confirmed":0,"unresolved":1})
    assert report["status"]=="PARTIAL_FAILURE"
    assert report["reconciliation"]["unresolved"]==1


def test_runtime_flag_routes_with_durable_storage_and_without_old_model_discovery(monkeypatch, tmp_path):
    monkeypatch.setenv("CN340_TWO_ROUND_RUNTIME", "1")
    from types import SimpleNamespace
    storage = SimpleNamespace(
        acquire_prediction_execution_lease=lambda owner, ttl: {"acquired": True, "fence": 1},
        renew_prediction_execution_lease=lambda owner, fence, ttl: {"renewed": True},
        release_prediction_execution_lease=lambda owner, fence: {"released": True},
    )
    outbox = SimpleNamespace(verified=True)
    with patch.object(runtime, "make_storage", return_value=storage) as make_storage, \
         patch.object(runtime, "configured_outbox_path", return_value=tmp_path), \
         patch.object(runtime, "DurablePredictionOutbox", return_value=outbox), \
         patch.object(runtime, "build_default_providers_safely", side_effect=AssertionError("legacy")), \
         patch.object(runtime, "run_round_batch", return_value={"status": "fixture"}) as runner:
        assert runtime.run_predict(rounds=("morning",)) == {"status": "fixture"}
        assert runner.call_args.kwargs["rounds"] == ("morning",)
        assert runner.call_args.kwargs["storage"] is storage
        assert runner.call_args.kwargs["provider"] is storage
        assert runner.call_args.kwargs["outbox"] is outbox
        assert runner.call_args.kwargs["registry"].resolve(
            next(item for item in round_slots_for_date(DAY) if item.task == "task2" and item.round == "morning"),
            POLICY,
        ).state == ReleaseState.READY
        assert runner.call_args.kwargs["execution_mode"] == "LIVE"
        make_storage.assert_called_once()
        with pytest.raises(PredictionRunError, match="incompatible"):
            runtime.run_predict(horizons=("intraday",))
    monkeypatch.setenv("CN340_TWO_ROUND_RUNTIME", "0")
    with pytest.raises(PredictionRunError, match="disabled"):
        runtime.run_predict(rounds=("morning",))


def test_live_runner_fails_closed_without_verified_outbox():
    from tempfile import TemporaryDirectory
    from src.live_fetcher.prediction.durable_outbox import DurablePredictionOutbox

    with pytest.raises(PredictionRunError, match="verified persistent prediction outbox"):
        run_round_batch(storage=RoundStorage(), execution_mode="LIVE", rounds=("afternoon",))
    with TemporaryDirectory() as temporary:
        unverified=DurablePredictionOutbox(temporary,verify=False)
        with pytest.raises(PredictionRunError, match="verified persistent prediction outbox"):
            run_round_batch(storage=RoundStorage(),outbox=unverified,execution_mode="LIVE",rounds=("afternoon",))


def test_interrupted_inference_claim_fails_closed_without_running_adapter_again(tmp_path):
    durable=local_outbox(tmp_path)
    live_slot=next(item for item in round_slots_for_date(datetime.now(THAI).date())
                   if item.task=="task3" and item.round=="afternoon" and item.symbol=="ADVANC")
    durable.reserve(live_slot.identity,claimed_at=datetime.now(THAI).isoformat())
    adapter=Adapter()
    result=run_round_batch(storage=RoundStorage(),outbox=durable,registry=registry_for(adapter=adapter),
        provider=RecordsInputProvider((bar(),),provenance="fixture"),rounds=("afternoon",),
        execution_mode="LIVE")
    row=next(item for item in result["slots"] if item["symbol"]=="ADVANC" and item["task"]=="task3")
    assert row["persistence_status"]=="INFERENCE_CLAIM_UNRESOLVED"
    assert adapter.snapshots==[] and result["status"]=="PARTIAL_FAILURE"


def test_live_candidate_is_durable_locally_without_hosted_rpc_until_approval(tmp_path):
    from pathlib import Path
    from unittest.mock import patch
    from src.live_fetcher.prediction.durable_outbox import DurablePredictionOutbox

    day = date(2026, 11, 10)
    selected = next(item for item in round_slots_for_date(day)
                    if item.task == "task3" and item.round == "afternoon" and item.symbol == "ADVANC")
    with patch("src.live_fetcher.prediction.durable_outbox.verify_persistent_directory",
               return_value=Path(tmp_path)):
        durable = DurablePredictionOutbox(tmp_path)
    storage = RoundStorage()
    with patch("src.live_fetcher.prediction.prediction_runner.datetime", wraps=datetime) as clock:
        clock.now.side_effect = lambda tz: at("12:52:00", day)
        result = run_round_batch(registry=registry_for(adapter=Adapter()),
            provider=RecordsInputProvider((bar(),), provenance="fixture"), state=RoundRunState(),
            storage=None, outbox=durable, policy=POLICY, rounds=("afternoon",),
            slot_keys=(selected.identity,), execution_mode="LIVE", defer_delivery=True)

    row = result["slots"][0]
    pending = durable.get_pending(selected.identity)
    assert result["status"] == "PENDING_HOSTED_APPROVAL"
    assert result["persistence"] == "DURABLE_LOCAL_OUTBOX_AWAITING_APPROVAL"
    assert row["execution_status"] == "SUCCEEDED"
    assert row["result_availability"] == "AWAITING_HOSTED_APPROVAL"
    assert row["canonical_request"]["attempt"]["execution_mode"] == "LIVE"
    assert pending == row["canonical_request"]
    assert storage.requests == []


def test_cli_two_round_replay_has_eight_null_predictions_without_credentials(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["predict_once", "--contract", "two-round", "--dry-run",
        "--origin-date", "2026-11-09", "--as-of", "2026-11-09T09:22:00+07:00"])
    assert main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["expected_slots"] == 8 and result["outputs_produced"] == 0
    assert all(row["prediction"] is None for row in result["slots"])


def test_policy_rejects_unversioned_or_invalid_boundaries(tmp_path):
    path = tmp_path / "policy.json"
    from pathlib import Path

    source = json.loads(Path("configs/prediction_rounds.json").read_text())
    source["rounds"]["morning"]["inference_start"] = "09:30:00"
    path.write_text(json.dumps(source))
    with pytest.raises(ScheduleError):
        load_round_policy(path)


@pytest.mark.parametrize("clock,execution", [("09:19:59", "SCHEDULED"), ("09:20:00", "SCHEDULED"),
    ("09:21:59", "SCHEDULED"), ("09:22:00", "SUCCEEDED"), ("09:29:59.999999", "SUCCEEDED"),
    ("09:30:00", "DEADLINE_MISSED")])
def test_morning_inference_and_deadline_with_historical_references(clock, execution):
    req = requirement(kind="daily_references", interval="1d", sessions=("official_close",),
                      reference_kind="official_daily_close")
    spec = release(round_name="morning", inputs=(req,))
    result = run(now=at(clock), rounds=("morning",), registry=registry_for(spec),
                 provider=RecordsInputProvider((reference(),), provenance="fixture"))
    assert result["slots"][2]["execution_status"] == execution


def test_all_eight_slots_can_use_distinct_future_adapters_without_cross_round_substitution():
    registry = ReleaseRegistry()
    req = requirement(kind="daily_references", interval="1d", sessions=("official_close",),
                      reference_kind="official_daily_close", symbols=("ADVANC", "KBANK"))
    adapters = []
    for selected in round_slots_for_date(DAY):
        output = Task2Result("Up") if selected.task == "task2" else Task3Result(200.25)
        adapter = Adapter(output)
        adapters.append(adapter)
        spec = release(task=selected.task, round_name=selected.round,
                       symbols=(selected.symbol,), inputs=(req,),
                       release_id=f"fixture-{selected.task}-{selected.round}-{selected.symbol}")
        registry.register(selected.task, selected.round, selected.symbol, release=spec, adapter=adapter)
    provider = RecordsInputProvider((reference(), reference(symbol="KBANK", provider_symbol="KBANK.TEST")), provenance="fixture")
    state = RoundRunState()
    morning = run(now=at("09:22:00"), rounds=("morning",), registry=registry, provider=provider, state=state)
    afternoon = run(now=at("12:52:00"), rounds=("afternoon",), registry=registry, provider=provider, state=state)
    assert morning["outputs_produced"] == afternoon["outputs_produced"] == 4
    assert len(state.successes) == 8 and all(len(adapter.snapshots) == 1 for adapter in adapters)
    assert len({row["release_id"] for row in morning["slots"] + afternoon["slots"]}) == 8


def test_normalized_instants_collapse_equivalent_timezone_revision_keys():
    from datetime import UTC

    newer = bar(revision=1, received="12:49:00")
    for field in ("event_start", "event_end", "received_at", "ingested_at"):
        newer[field] = datetime.fromisoformat(newer[field]).astimezone(UTC).isoformat()
    result = snapshot([bar(), newer])
    assert len(result.records) == 1 and result.records[0].revision_no == 1


def test_earlier_owner_cutoff_produces_a_snapshot_with_exact_owner_bounds():
    selected = slot()
    row = bar(start="12:28:00", end="12:29:00", received="12:45:00")
    spec = release(event_cutoff=time(12, 29), receipt_cutoff=time(12, 45))
    adapter = Adapter()
    result = run(registry=registry_for(spec, adapter), provider=RecordsInputProvider((row,), provenance="fixture"))
    assert result["slots"][2]["execution_status"] == "SUCCEEDED"
    assert adapter.snapshots[0].event_cutoff_at == at("12:29:00") < selected.event_cutoff_at
    assert adapter.snapshots[0].receipt_cutoff_at == at("12:45:00") < selected.receipt_cutoff_at


def test_deadline_expiry_keeps_the_release_readiness_reason():
    result = run(now=at("13:00:00"))
    assert result["slots"][2]["release_reason"] == "model_handoff_missing"
    assert result["slots"][2]["reason"] == "deadline_expired"


def test_input_fetch_crossing_deadline_does_not_invoke_adapter(tmp_path):
    current = [at("12:52:00")]
    provider, adapter = Mock(), Mock()

    def slow(*args, **kwargs):
        current[0] = at("13:00:00")
        return InputRead((bar(),), "slow-storage-fixture", True)

    provider.read_bars.side_effect = slow
    with patch("src.live_fetcher.prediction.prediction_runner.datetime", wraps=datetime) as clock:
        clock.now.side_effect = lambda tz: current[0]
        result = run_round_batch(registry=registry_for(adapter=adapter), provider=provider, rounds=("afternoon",),
                                 storage=RoundStorage(), outbox=local_outbox(tmp_path), execution_mode="LIVE")
    assert result["slots"][2]["execution_status"] == "DEADLINE_MISSED"
    adapter.prepare.assert_not_called()


def test_cli_runtime_flag_selects_the_new_contract_without_loading_legacy(monkeypatch, capsys):
    monkeypatch.setenv("CN340_TWO_ROUND_RUNTIME", "1")
    monkeypatch.setattr("sys.argv", ["predict_once", "--dry-run", "--as-of", "2026-11-09T09:22:00+07:00"])
    with patch("src.live_fetcher.operations.predict_once.make_storage", side_effect=AssertionError("legacy")):
        assert main() == 0
    assert json.loads(capsys.readouterr().out)["contract_version"] == POLICY.contract_version


def test_round_worker_requires_database_credentials_but_not_fetch_secret(monkeypatch, tmp_path):
    from src.live_fetcher.operations import worker

    monkeypatch.setenv("CN340_TWO_ROUND_RUNTIME", "1")
    with patch.object(worker, "missing_environment", return_value=["SUPABASE_URL is missing"]):
        with pytest.raises(SystemExit, match="SUPABASE_URL"):
            worker.main()
    with patch.object(worker, "missing_environment", return_value=[]), \
         patch.object(worker, "configured_outbox_path", return_value=tmp_path), \
         patch.object(worker, "DurablePredictionOutbox"), \
         patch("src.live_fetcher.operations.dispatch.Supervisor"), \
         patch("src.live_fetcher.operations.dispatch.execution_owner", return_value=__import__('contextlib').nullcontext()), \
         patch.object(worker, "tick", side_effect=KeyboardInterrupt):
        with pytest.raises(KeyboardInterrupt):
            worker.main()


def test_round_worker_refuses_to_start_without_persistent_outbox(monkeypatch):
    from src.live_fetcher.operations import worker
    from src.live_fetcher.prediction.durable_outbox import OutboxError

    monkeypatch.setenv("CN340_TWO_ROUND_RUNTIME", "1")
    with patch.object(worker,"missing_environment",return_value=[]), \
         patch.object(worker,"configured_outbox_path",side_effect=OutboxError("path missing")):
        with pytest.raises(SystemExit,match="verified persistent outbox: path missing"):
            worker.main()


def test_replay_state_cannot_supply_cached_inputs_or_predictions_to_live_execution():
    state = RoundRunState()
    run(state=state)
    with pytest.raises(PredictionRunError, match="cannot mix LIVE and REPLAY"):
        run_round_batch(state=state, storage=RoundStorage())
