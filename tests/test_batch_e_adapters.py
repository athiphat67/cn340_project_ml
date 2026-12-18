from datetime import date, datetime, time, timedelta

import pytest

from src.live_fetcher.market_data.contracts import SnapshotRecord
from src.live_fetcher.market_data.supabase_storage import SupabaseStorage
from src.live_fetcher.prediction.model_adapters import ModelAdapterError
from src.live_fetcher.prediction.batch_e_adapters import (
    BUNDLES, TASK2_EXTERNAL, TASK3_EXTERNAL, _bar_frame, _load_task3_modules, _requirements, _set_tick_price, build_batch_e_registry,
    Task3V9Adapter, _task3_model_metadata,
)
from src.live_fetcher.prediction.input_snapshot import (
    InputRequirement, InputSnapshot, RecordsInputProvider, SnapshotError, build_snapshot,
)
from src.live_fetcher.prediction.prediction_schedule import THAI, load_round_policy, round_slots_for_date


POLICY = load_round_policy()
DAY = date(2026, 11, 9)


@pytest.mark.parametrize(("raw", "expected"), [
    (1.994, 1.99), (1.996, 2.0), (4.99, 5.0), (4.975, 4.98),
    (9.97, 9.95), (9.98, 10.0), (24.94, 24.9), (99.8, 99.75),
    (99.9, 100.0), (100.25, 100.5), (158.74, 158.5), (199.76, 200.0),
    (241.6374, 242.0), (338.5, 339.0), (338.6767, 339.0),
    (399.6, 400.0), (400.9, 400.0), (401.0, 402.0),
])
def test_task3_output_uses_latest_handoff_set_tick_rounding(raw, expected):
    assert _set_tick_price(raw) == expected


@pytest.mark.parametrize("invalid", [0.0, -1.0, float("inf"), float("nan")])
def test_task3_tick_rounding_rejects_invalid_close(invalid):
    with pytest.raises(ModelAdapterError, match="nonpositive or non-finite"):
        _set_tick_price(invalid)


def _record(symbol="ADVANC", *, start="10:00", end="10:01", session="morning", kind="bars",
            reference_kind=None, source="yahoo_chart_1m", fields=None, event_day=DAY, trade_day=None):
    event_start = datetime.fromisoformat(f"{event_day.isoformat()}T{start}:00+07:00")
    event_end = datetime.fromisoformat(f"{event_day.isoformat()}T{end}:00+07:00")
    received = max(event_end, event_start + (event_end - event_start))
    return SnapshotRecord(
        kind=kind, data_kind="provider_1m_bar" if kind == "bars" else "daily_reference",
        symbol=symbol, provider_symbol=symbol + ".BK", source=source,
        interval="1m" if kind == "bars" else "1d", trade_date=(trade_day or event_day.isoformat()),
        event_start=event_start, event_end=event_end, received_at=received, ingested_at=received,
        timestamp_convention="bar_open" if kind == "bars" else "reference_event",
        price_basis="raw", fields=tuple(sorted((fields or {"open": 100., "high": 101., "low": 99., "close": 100., "volume": 10.}).items())),
        units=tuple(sorted((name, "THB" if name != "volume" else "shares")
                           for name in (fields or {"open": 1, "high": 1, "low": 1, "close": 1, "volume": 0}))),
        content_hash="a" * 64, revision_id=f"{symbol}-{start}", revision_no=0,
        complete=True, session=session, quality="degraded", reference_kind=reference_kind,
    )


def _snapshot(records, *, round_name="afternoon", task="task2", symbol="ADVANC"):
    slot = next(item for item in round_slots_for_date(DAY)
                if (item.round, item.task, item.symbol) == (round_name, task, symbol))
    return InputSnapshot(slot.identity, slot.event_cutoff_at, slot.receipt_cutoff_at,
                         tuple(records), (), "a" * 64), slot


def test_registry_maps_all_four_handoffs_to_the_shared_contract():
    registry = build_batch_e_registry(POLICY)
    slots = round_slots_for_date(DAY, policy=POLICY)
    assert len(slots) == 8
    assert {registry.resolve(slot, POLICY).state.value for slot in slots} == {"READY"}
    assert {registry.resolve(slot, POLICY).release.task + "/" + registry.resolve(slot, POLICY).release.round
            for slot in slots} == {"task2/morning", "task2/afternoon", "task3/morning", "task3/afternoon"}
    assert {registry.resolve(slot, POLICY).release.release_id for slot in slots
            if slot.task == "task2" and slot.round == "afternoon"} == {
                "task2-final-afternoon-advanc-v37-kbank-v40-v1.0.1"}
    assert {registry.resolve(slot, POLICY).release.release_id for slot in slots
            if slot.task == "task3" and slot.round == "morning"} == {
                "task3-v9.2-morning-huber-lite-2026-11-11"}
    assert {registry.resolve(slot, POLICY).release.release_id for slot in slots
            if slot.task == "task3" and slot.round == "afternoon"} == {
                "task3-v9-prereg-2026-11-09"}


def test_declared_requirements_cover_peer_and_market_feature_inputs():
    afternoon = _requirements("task2", "afternoon", "KBANK")
    assert set(TASK2_EXTERNAL) == set(afternoon[-1].symbols)
    assert {"BBL", "KKP", "KTB", "TISCO"} <= set(afternoon[1].symbols)
    assert afternoon[-1].min_records == 21
    task3 = _requirements("task3", "morning", "KBANK")
    assert set(TASK3_EXTERNAL) == set(task3[-1].symbols)
    assert task3[-1].allow_same_day
    assert task3[-1].min_records == 21 and not task3[-1].optional
    assert task3[-2].fields == ("open", "high", "low", "close", "volume")
    assert set(task3[0].sessions) == {"morning", "afternoon", "auction", "closing_label"}
    assert not any("BBL" in requirement.symbols for requirement in task3)
    assert any("BBL" in requirement.symbols for requirement in _requirements("task3", "afternoon", "KBANK"))


def test_adapter_bar_materialization_marks_previous_close_fill_and_zero_volume():
    observed = _record()
    snapshot, _ = _snapshot([observed])
    frame = _bar_frame(snapshot)
    filled = frame.loc[frame.is_imputed]
    assert len(filled) > 0
    assert (filled.volume == 0).all()
    assert (filled.open == 100).all()
    assert frame.loc[frame.timestamp.eq(observed.event_start.isoformat()), "is_imputed"].tolist() == [False]


def test_task3_adapter_materializes_training_grid_fills_and_historical_session_start():
    observed = _record(event_day=date(2024, 3, 22), start="14:30", end="14:31", session="afternoon")
    current = _record(start="10:00", end="10:01")
    snapshot, _ = _snapshot([observed, current], task="task3", round_name="afternoon")
    frame = _bar_frame(snapshot)
    assert frame.is_imputed.any()
    assert not frame.timestamp.eq("2024-03-22T14:00:00+07:00").any()
    assert frame.loc[frame.timestamp.str.contains("14:31"), "is_imputed"].tolist() == [True]


def test_task3_adapter_accepts_unverified_xd_and_records_it_as_incomplete():
    references = [_record(symbol, start="16:00", end="16:00", kind="daily_references",
        source="yahoo_finance", session="external_daily", reference_kind="yahoo_external_daily",
        fields={"open": 100., "high": 101., "low": 99., "close": 100.},
        event_day=date(2026, 11, 6)) for symbol in TASK3_EXTERNAL]
    for symbol, event in (("^N225", "07:00"), ("^HSI", "08:30")):
        references.append(_record(symbol, start=event, end=event, kind="daily_references",
            source="yahoo_finance", session="external_daily", reference_kind="yahoo_external_daily",
            fields={"open": 100., "high": 101., "low": 99., "close": 100.}))
    snapshot, slot = _snapshot(references, round_name="morning", task="task3")
    adapter = Task3V9Adapter(BUNDLES / "task3_v9")
    prepared = adapter.prepare(snapshot, build_batch_e_registry().resolve(slot, POLICY).release)
    assert prepared["xd_verified"] is False
    assert prepared["xd_events"] == []


def test_task3_adapter_recognizes_symbol_scoped_xd_evidence_from_snapshot():
    references = [_record(symbol, start="16:00", end="16:00", kind="daily_references",
        source="yahoo_finance", session="external_daily", reference_kind="yahoo_external_daily",
        fields={"open": 100., "high": 101., "low": 99., "close": 100.},
        event_day=date(2026, 11, 6)) for symbol in TASK3_EXTERNAL]
    evidence = _record("ADVANC", start="09:47", end="09:47", kind="daily_references",
        source="local_xd_evidence", session="evidence", reference_kind="xd_ledger_complete",
        fields={"complete_through_target": 1.}, event_day=DAY)
    evidence = SnapshotRecord(**{**evidence.__dict__,
        "units": (("complete_through_target", "evidence_flag"),),
        "provider_symbol": "ADVANC"})
    for symbol, event in (("^N225", "07:00"), ("^HSI", "08:30")):
        references.append(_record(symbol, start=event, end=event, kind="daily_references",
            source="yahoo_finance", session="external_daily", reference_kind="yahoo_external_daily",
            fields={"open": 100., "high": 101., "low": 99., "close": 100.}))
    snapshot, slot = _snapshot([*references, evidence], round_name="morning", task="task3")
    adapter = Task3V9Adapter(BUNDLES / "task3_v9")
    prepared = adapter.prepare(snapshot, build_batch_e_registry().resolve(slot, POLICY).release)
    assert prepared["xd_verified"] is True
    assert prepared["xd_events"] == []


def test_task3_adapter_accepts_missing_same_day_index_opens_for_model_fallback():
    history = [_record(symbol, start="16:00", end="16:00", kind="daily_references",
        source="yahoo_finance", session="external_daily", reference_kind="yahoo_external_daily",
        fields={"open": 100., "high": 101., "low": 99., "close": 100.},
        event_day=date(2026, 11, 6)) for symbol in TASK3_EXTERNAL]
    snapshot, slot = _snapshot([_record(), *history], round_name="afternoon", task="task3")
    adapter = Task3V9Adapter(BUNDLES / "task3_v9")
    prepared = adapter.prepare(snapshot, build_batch_e_registry().resolve(slot, POLICY).release)
    assert not prepared["yahoo"].trade_date.eq(DAY.isoformat()).any()


def test_task3_adapter_requires_both_same_day_index_opens():
    reference = _record("^HSI", start="08:30", end="08:30", kind="daily_references",
        source="yahoo_finance", session="external_daily", reference_kind="yahoo_external_daily",
        fields={"open": 100., "high": 101., "low": 99., "close": 100.})
    history = [_record(symbol, start="16:00", end="16:00", kind="daily_references",
        source="yahoo_finance", session="external_daily", reference_kind="yahoo_external_daily",
        fields={"open": 100., "high": 101., "low": 99., "close": 100.},
        event_day=date(2026, 11, 6)) for symbol in TASK3_EXTERNAL]
    snapshot, slot = _snapshot([_record(), reference, *history], round_name="afternoon", task="task3")
    prepared = Task3V9Adapter(BUNDLES / "task3_v9").prepare(
        snapshot, build_batch_e_registry().resolve(slot, POLICY).release)
    assert "^HSI" in set(prepared["yahoo"].loc[prepared["yahoo"].trade_date.eq(DAY.isoformat()), "symbol"])
    assert "^N225" not in set(prepared["yahoo"].loc[prepared["yahoo"].trade_date.eq(DAY.isoformat()), "symbol"])


def test_task3_metadata_pins_actual_fallback_and_open_substitution_provenance():
    from hashlib import sha256

    hsi = _record("^HSI", start="08:30", end="08:30", kind="daily_references",
        source="yahoo_finance", session="external_daily", reference_kind="yahoo_external_daily",
        fields={"open": 100., "high": 101., "low": 99., "close": 100.})
    snapshot, _ = _snapshot([hsi], round_name="morning", task="task3")
    metadata = _task3_model_metadata(BUNDLES / "task3_v9", "ols_atc", DAY, snapshot,
                                    {"^HSI"}, False, [])
    assert metadata["actual_model"] == "ols_atc" and metadata["shrinkage"] == 0.7
    assert metadata["model_file_sha256"] == sha256(
        (BUNDLES / "task3_v9/bundle/models.joblib").read_bytes()).hexdigest()
    path = metadata["input_path"]["external_daily"]
    assert path["^HSI"]["state"] == "OPEN_AVAILABLE"
    assert path["^N225"]["state"] == "OPEN_MISSING_STATUS_UNVERIFIED"
    assert path["^N225"]["substitution"] == {
        "field": "n225", "value": 0.0, "reason": "missing_open_market_status_unverified"}
    assert metadata["input_path"]["s50"]["state"] == "NOT_USED_BY_ACTUAL_MODEL"

    primary = _task3_model_metadata(BUNDLES / "task3_v9", "huber_lite", DAY, snapshot,
                                   {"^HSI"}, True, [])
    assert primary["release_id"] == "task3-v9.2-morning-huber-lite-2026-11-11"
    assert primary["input_path"]["s50"]["state"] == "NOT_REQUIRED_FOR_MODEL"


def test_task3_v92_morning_primary_runs_without_s50_or_peer_features():
    import json

    package = BUNDLES / "task3_v9"
    model_module = _load_task3_modules(package)[1]
    examples = json.loads((package / "examples.json").read_text())
    request = next(item["request"] for item in examples if item["request"]["round"] == "morning")
    assert "fut_post" not in request["features"] and "peer_prev" not in request["features"]
    result = model_module.predict(request)
    assert result["model"] == "huber_lite"
    assert "missing_for_primary" not in result


def test_task3_v92_preserves_v9_fallbacks_and_afternoon_models():
    import joblib

    bundle = BUNDLES / "task3_v9/bundle"
    original = joblib.load(bundle / "models_v9_prereg_20261109.joblib")
    current = joblib.load(bundle / "models.joblib")
    unchanged = (
        "morning/ols_atc/KBANK", "morning/ols_atc/ADVANC", "afternoon/hgb/pooled",
        "afternoon/ols_small/KBANK", "afternoon/ols_small/ADVANC",
    )
    assert all(joblib.hash(original[key]) == joblib.hash(current[key]) for key in unchanged)


def test_same_day_external_open_requires_an_explicit_allowance_and_cutoff_receipt():
    slot = next(item for item in round_slots_for_date(DAY) if item.task == "task3" and item.round == "morning")
    event = "2026-11-09T08:30:00+07:00"
    reference = {"kind": "daily_references", "data_kind": "daily_reference", "symbol": "^HSI",
        "provider_symbol": "^HSI", "source": "yahoo_finance", "interval": "1d", "trade_date": DAY.isoformat(),
        "event_start": event, "event_end": event, "received_at": "2026-11-09T08:45:00+07:00",
        "ingested_at": "2026-11-09T09:00:00+07:00", "timestamp_convention": "reference_event",
        "price_basis": "raw", "fields": {"open": 100.}, "units": {"open": "index_points"},
        "content_hash": "b" * 64, "revision_id": "hsi-open", "revision_no": 0, "complete": True,
        "session": "external_daily", "quality": "degraded", "reference_kind": "yahoo_external_daily"}
    requirement = InputRequirement(kind="daily_references", symbols=("^HSI",), source="yahoo_finance",
        interval="1d", lookback_days=3, fields=("open",), min_records=1,
        sessions=("external_daily",), qualities=("degraded",), reference_kind="yahoo_external_daily",
        allow_same_day=True)
    provider = RecordsInputProvider((reference,), provenance="fixture")
    snapshot = build_snapshot(provider, slot, (requirement,), event_cutoff_at=slot.event_cutoff_at,
                              receipt_cutoff_at=slot.receipt_cutoff_at)
    assert len(snapshot.records) == 1
    with pytest.raises(SnapshotError, match="input_coverage_missing"):
        build_snapshot(provider, slot, (InputRequirement(**{**requirement.__dict__, "allow_same_day": False}),),
                       event_cutoff_at=slot.event_cutoff_at, receipt_cutoff_at=slot.receipt_cutoff_at)
    late = RecordsInputProvider(({**reference, "received_at": "2026-11-09T09:20:00+07:00",
                                 "ingested_at": "2026-11-09T09:20:00+07:00"},), provenance="fixture")
    with pytest.raises(SnapshotError, match="input_coverage_missing"):
        build_snapshot(late, slot, (requirement,), event_cutoff_at=slot.event_cutoff_at,
                       receipt_cutoff_at=slot.receipt_cutoff_at)


def test_snapshot_provider_queries_the_declared_source_only():
    slot = next(item for item in round_slots_for_date(DAY)
                if item.task == "task2" and item.round == "afternoon")
    requirement = InputRequirement(kind="daily_references", symbols=("^GSPC",),
        source="yahoo_finance", interval="1d", lookback_days=3, fields=("close",), min_records=1,
        sessions=("external_daily",), qualities=("degraded",), reference_kind="yahoo_external_daily")
    wrong_source = _record("^GSPC", start="16:00", end="16:00", kind="daily_references",
        source="set_web_daily", session="external_daily", reference_kind="yahoo_external_daily",
        fields={"close": 100.}, event_day=date(2026, 11, 6))
    wrong_source = {**wrong_source.__dict__,
        **{key: getattr(wrong_source, key).isoformat() for key in
           ("event_start", "event_end", "received_at", "ingested_at")},
        "fields": dict(wrong_source.fields), "units": dict(wrong_source.units)}
    provider = RecordsInputProvider((wrong_source,), provenance="fixture")
    with pytest.raises(SnapshotError, match="input_coverage_missing"):
        build_snapshot(provider, slot, (requirement,), event_cutoff_at=slot.event_cutoff_at,
                       receipt_cutoff_at=slot.receipt_cutoff_at)


def test_supabase_input_reader_accepts_peer_yahoo_bars_and_same_day_open_rows(monkeypatch):
    storage = SupabaseStorage("https://example.invalid", "test-key")
    received = "2026-11-09T08:45:00+07:00"
    market_rows = [{"symbol": symbol, "source_symbol": symbol + ".BK", "source": "yahoo_chart_1m",
        "trade_date": DAY.isoformat(), "timestamp": "2026-11-09T10:00:00+07:00",
        "bar_end": "2026-11-09T10:01:00+07:00", "open": 100., "high": 101., "low": 99.,
        "close": 100., "volume": 10., "received_at": "2026-11-09T10:01:00+07:00",
        "recorded_at": "2026-11-09T10:02:00+07:00", "content_hash": "a" * 64,
        "data_kind": "provider_1m_bar", "quality": "degraded", "is_complete": True}
        for symbol in ("KKP", "TISCO")]
    monkeypatch.setattr(storage, "_complete_pages", lambda *_args, **_kwargs: market_rows)
    bars = storage.read_bars(("KKP", "TISCO"), "1m",
        (datetime.fromisoformat("2026-11-09T09:00:00+07:00"), datetime.fromisoformat("2026-11-09T12:30:00+07:00")),
        datetime.fromisoformat("2026-11-09T12:50:00+07:00"))
    assert {row["symbol"] for row in bars.records} == {"KKP", "TISCO"}

    external = [{"symbol": "^N225", "trade_date": DAY.isoformat(), "open": 100., "high": 101.,
        "low": 99., "close": 100., "volume": None, "retrieved_at": received, "file_sha256": "b" * 64}]
    monkeypatch.setattr(storage, "_complete_pages", lambda *_args, **_kwargs: external)
    references = storage.read_daily_references(("^N225",), (DAY, DAY),
        datetime.fromisoformat("2026-11-09T09:20:00+07:00"), source="yahoo_finance")
    assert references.records[0]["reference_kind"] == "yahoo_external_daily"
    assert references.records[0]["event_end"] == "2026-11-09T07:00:00+07:00"
    assert references.records[0]["received_at"] == received


def test_task3_afternoon_adapter_keeps_unverified_xd_visible_when_preparing():
    records = []
    price = 100.0
    for minute in range(150):
        start_dt = datetime.combine(DAY, time(10, 0), tzinfo=THAI) + timedelta(minutes=minute)
        end_dt = start_dt + timedelta(minutes=1)
        price += 0.01
        fields = {"open": price - .01, "high": price + .02, "low": price - .02,
                  "close": price, "volume": 100.}
        records.append(_record(start=start_dt.strftime("%H:%M"), end=end_dt.strftime("%H:%M"), fields=fields))
    records.extend(_record(symbol=symbol, start="16:00", end="16:00", kind="daily_references",
        source="yahoo_finance", session="external_daily", reference_kind="yahoo_external_daily",
        fields={"open": 100., "high": 101., "low": 99., "close": 100.},
        event_day=date(2026, 11, 6)) for symbol in TASK3_EXTERNAL)
    records.extend(_record(symbol=symbol, start=clock, end=clock, kind="daily_references",
        source="yahoo_finance", session="external_daily", reference_kind="yahoo_external_daily",
        fields={"open": 100., "high": 101., "low": 99., "close": 100.})
        for symbol, clock in (("^N225", "07:00"), ("^HSI", "08:30")))
    snapshot, slot = _snapshot(records, round_name="afternoon", task="task3")
    adapter = Task3V9Adapter(BUNDLES / "task3_v9")
    release = build_batch_e_registry().resolve(slot, POLICY).release
    prepared = adapter.prepare(snapshot, release)
    assert prepared["xd_verified"] is False
