"""Supported two-round dispatch. JSON lines report each slot as soon as it finishes."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from contextvars import copy_context
from datetime import datetime, date, UTC
from dataclasses import asdict
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time
import tempfile
from threading import Lock

from ..prediction.batch_e_adapters import build_batch_e_registry, BUNDLES, _load_task3_modules
from ..prediction.durable_outbox import DurablePredictionOutbox, configured_outbox_path
from ..prediction.input_snapshot import build_snapshot, FileInputProvider, RecordsInputProvider, InputSnapshot, _record
from ..prediction.prediction_runner import RoundRunState, run_round_batch
from ..prediction.prediction_schedule import THAI, load_round_policy, round_slots_for_date, due_rounds
from ..prediction.source_policy import configure_registry, load_source_policy, admitted_mt5_volume_unit, DEFAULT_PATH
from ..market_data.supabase_storage import SupabaseStorage

_PRINT_LOCK = Lock()


def emit(row):
    with _PRINT_LOCK:
        print(json.dumps(row, default=str, separators=(",", ":")), flush=True)


def load_credentials():
    from dotenv import dotenv_values
    path = Path(__file__).resolve().parents[3] / ".env"
    if path.exists():
        if path.stat().st_mode & 0o077:
            raise ValueError(".env must have mode 0600")
        for name in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"):
            if not os.environ.get(name):
                value = dotenv_values(path).get(name)
                if value:
                    os.environ[name] = value


def storage(dataset_id=None, source_policy_path=DEFAULT_PATH):
    load_credentials()
    from urllib.parse import urlparse
    policy = load_source_policy(source_policy_path)
    expected = policy.get("supabase_project_ref")
    if not expected or urlparse(os.environ.get("SUPABASE_URL", "")).hostname != expected + ".supabase.co":
        raise ValueError("Supabase project does not match the explicit source policy")
    return SupabaseStorage(os.environ.get("SUPABASE_URL", ""),
        os.environ.get("SUPABASE_SERVICE_ROLE_KEY", ""), mt5_dataset_id=dataset_id,
        mt5_volume_unit=admitted_mt5_volume_unit(policy))


@contextmanager
def execution_owner(directory=None, *, global_storage=None):
    """One supervised execution owner; separate slots share this process lock."""
    directory = directory or configured_outbox_path()
    with (directory / "execution-owner.lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("another prediction owner is active") from None
        if global_storage is None:
            yield
        else:
            from .global_lease import DatabaseExecutionLease
            with DatabaseExecutionLease(global_storage):
                yield


def warm_models():
    import importlib
    import sys
    import torch
    from scripts.verify_batch_e_handoffs import verify
    from ..model_bundles.batch_e.task2_afternoon_v37_v40.predict import load_model
    verified = verify()
    for symbol in ("ADVANC", "KBANK"):
        load_model(symbol)
    candidates = BUNDLES / "task2_cnn_morning/peer_src/task2/session_cnn/live_candidates"
    if str(candidates.parents[2]) not in sys.path:
        sys.path.insert(0, str(candidates.parents[2]))
    cnn = importlib.import_module("task2.session_cnn.predict_live")
    loaded = []
    for symbol in ("ADVANC", "KBANK"):
        manifest = cnn.load_manifest(symbol, root=candidates)
        for name in manifest["checkpoint_files_by_session"]["morning"]:
            loaded.append(cnn.load_checkpoint(candidates / symbol / name,
                manifest["checkpoint_sha256"][name], torch.device("cpu")))
    warm_models.loaded_checkpoints = loaded
    _, model, _ = _load_task3_modules(BUNDLES / "task3_v9")
    model.models()
    return verified


def frozen_snapshot(directory, slot, release, reason, provider, *, validate=None):
    """Fsync once on the verified outbox disk; restart never refreshes frozen inputs."""
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.resolve().parent != directory.parent.resolve():
        raise ValueError("snapshot directory escapes the persistent outbox")
    key = hashlib.sha256(json.dumps(slot.identity).encode()).hexdigest()
    path = directory / (key + ".json")
    release_hash = hashlib.sha256(json.dumps(asdict(release), sort_keys=True, default=str).encode()).hexdigest()
    dataset_id = getattr(provider, "mt5_dataset_id", None)
    dataset_id = dataset_id if isinstance(dataset_id, str) else None
    if path.exists():
        wrapper = json.loads(path.read_text())
        body = wrapper["evidence"]
        digest = hashlib.sha256(json.dumps(body, sort_keys=True, default=str, allow_nan=False).encode()).hexdigest()
        if (digest != wrapper["sha256"] or body["release_sha256"] != release_hash or body["readiness_reason"] != reason
                or body.get("dataset_id") != dataset_id):
            raise ValueError("frozen snapshot evidence or release mismatch")
        raw = body["snapshot"]
        records = []
        for record in raw["records"]:
            record["fields"], record["units"] = dict(record["fields"]), dict(record["units"])
            records.append(_record(record))
        snapshot = InputSnapshot(tuple(raw["slot_identity"]), datetime.fromisoformat(raw["event_cutoff_at"]),
            datetime.fromisoformat(raw["receipt_cutoff_at"]), tuple(records), tuple(tuple(x) for x in raw["coverage"]), raw["snapshot_id"])
        if snapshot.slot_identity != slot.identity or snapshot.event_cutoff_at != slot.event_cutoff_at or snapshot.receipt_cutoff_at != slot.receipt_cutoff_at:
            raise ValueError("frozen snapshot boundary mismatch")
        return snapshot
    snapshot = build_snapshot(provider, slot, release.inputs,
        event_cutoff_at=slot.event_cutoff_at, receipt_cutoff_at=slot.receipt_cutoff_at)
    if validate is not None:
        validate(snapshot)
    body = {"release_sha256": release_hash, "readiness_reason": reason,
            "dataset_id": dataset_id, "frozen_at": datetime.now(THAI).isoformat(), "snapshot": asdict(snapshot)}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, default=str, allow_nan=False).encode()).hexdigest()
    payload = json.dumps({"sha256": digest, "evidence": body}, sort_keys=True, default=str, allow_nan=False).encode()
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temporary, path)
        fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return snapshot


def prepare_slots(slots, registry, provider, states, *, now=None, snapshot_directory=None):
    policy = load_round_policy()
    for slot in slots:
        moment = now or datetime.now(THAI)
        if moment < slot.receipt_cutoff_at:
            yield {**slot.as_dict(), "status": "AWAITING_RECEIPT_CUTOFF"}
            continue
        ready = registry.resolve(slot, policy)
        if ready.release is None or ready.state.value != "READY":
            yield {**slot.as_dict(), "status": "BLOCKED", "reason": ready.reason}
            continue
        state = states.setdefault(slot.identity, RoundRunState())
        try:
            if slot.identity not in state.snapshots:
                def validate(snapshot):
                    state.prepared[slot.identity] = (snapshot.snapshot_id, ready.adapter.prepare(snapshot, ready.release))
                snapshot = frozen_snapshot(snapshot_directory, slot, ready.release, ready.reason, provider, validate=validate) if snapshot_directory else build_snapshot(
                    provider, slot, ready.release.inputs, event_cutoff_at=slot.event_cutoff_at, receipt_cutoff_at=slot.receipt_cutoff_at)
                state.snapshots[slot.identity] = (ready.release, snapshot)
            snapshot = state.snapshots[slot.identity][1]
            # Validate feature input types before the inference window, without scoring.
            if slot.identity not in state.prepared:
                state.prepared[slot.identity] = (snapshot.snapshot_id, ready.adapter.prepare(snapshot, ready.release))
            yield {**slot.as_dict(), "status": "PREPARED", "snapshot_id": snapshot.snapshot_id,
                   "records": len(snapshot.records), "execution_window_open": moment < slot.deadline_at}
        except Exception as error:
            yield {**slot.as_dict(), "status": "BLOCKED", "reason": str(error),
                   "error_type": type(error).__name__}


def dispatch_slots(slots, *, registry, provider_factory, outbox=None, states=None,
                   execution_mode="LIVE", now=None, on_slot=emit, defer_delivery=False):
    """I/O and persistence of one slot cannot delay another slot's inference."""
    states = states if states is not None else {}
    policy = load_round_policy()
    def run(slot):
        store = provider_factory()
        if execution_mode == "LIVE" and outbox.get_pending(slot.identity) is None and outbox.latest_confirmed(slot.identity) is None:
            prepared = list(prepare_slots((slot,), registry, store, states,
                snapshot_directory=outbox.directory / "snapshots"))[0]
            if prepared["status"] != "PREPARED":
                row = {**prepared, "execution_status": "BLOCKED", "persisted": False, "prediction": None}
                on_slot(row)
                return {"slots": [row]}
        return run_round_batch(registry=registry, provider=store,
            state=states.setdefault(slot.identity, RoundRunState()), storage=store if execution_mode == "LIVE" else None,
            outbox=outbox, policy=policy, rounds=(slot.round,), slot_keys=(slot.identity,),
            execution_mode=execution_mode, now=now,
            trade_date=slot.trade_date if execution_mode == "REPLAY" else None, on_slot=on_slot,
            defer_delivery=defer_delivery)
    rows = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(copy_context().run, run, slot): slot for slot in slots}
        for future in as_completed(futures):
            slot = futures[future]
            try:
                rows.extend(future.result()["slots"])
            except Exception as error:
                row = {**slot.as_dict(), "execution_status": "UNRESOLVED",
                       "persisted": False, "prediction": None, "reason": type(error).__name__}
                rows.append(row)
                on_slot(row)
    return rows


class Supervisor:
    """One owner, preloaded artifacts and frozen per-slot preparation across ticks."""
    def __init__(self):
        self.policy = load_round_policy()
        self.source_path = os.environ.get("CN340_SOURCE_POLICY", DEFAULT_PATH)
        self.registry = configure_registry(build_batch_e_registry(self.policy), self.policy,
            load_source_policy(self.source_path, fallback=os.environ.get("CN340_USE_YAHOO_FALLBACK") == "1"))
        self.dataset = os.environ.get("CN340_MT5_DATASET_ID")
        self.outbox = DurablePredictionOutbox(configured_outbox_path())
        self.states = {}
        self.state_day = datetime.now(THAI).date()
        self.recovery_pool = ThreadPoolExecutor(max_workers=1)
        self.recovery = None
        self.last_recovery = float('-inf')
        warm_models()

    def reconcile(self):
        from .runtime import reconcile_pending_round_writes
        if self.recovery is not None and not self.recovery.done():
            return {"status": "RUNNING"}
        if self.recovery is not None:
            try:
                emit({"recovery": self.recovery.result()})
            except Exception as error:
                emit({"recovery": {"status": "PARTIAL_FAILURE", "error": type(error).__name__}})
            self.recovery = None
        if time.monotonic() - self.last_recovery < 60:
            return {"status": "WAITING_RETRY_BACKOFF"}
        self.last_recovery = time.monotonic()
        self.recovery = self.recovery_pool.submit(copy_context().run, reconcile_pending_round_writes, on_slot=emit)
        return {"status": "RUNNING"}

    def prepare(self, *, rounds):
        self._roll_day()
        slots = tuple(s for s in round_slots_for_date(datetime.now(THAI).date(), policy=self.policy)
                      if s.round in rounds)
        for row in prepare_slots(slots, self.registry, storage(self.dataset, self.source_path), self.states,
                                 snapshot_directory=self.outbox.directory / "snapshots"):
            emit(row)

    def run(self, *, rounds):
        self._roll_day()
        slots = tuple(s for s in round_slots_for_date(datetime.now(THAI).date(), policy=self.policy)
                      if s.round in rounds)
        rows = dispatch_slots(slots, registry=self.registry, provider_factory=lambda: storage(self.dataset, self.source_path),
            outbox=self.outbox, states=self.states)
        ok = all(r.get("result_availability") == "PERSISTED_ON_TIME" for r in rows)
        return {"status": "ok" if ok else "PARTIAL_FAILURE", "slots": rows,
                "expected_slots": len(slots), "rows_created": sum(r.get("persisted") is True for r in rows)}

    def _roll_day(self):
        today = datetime.now(THAI).date()
        if today != self.state_day:
            self.states.clear()
            self.state_day = today


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check", "prepare", "run", "recover", "status", "replay"))
    parser.add_argument("--round", choices=("morning", "afternoon"))
    parser.add_argument("--source-policy", type=Path, default=DEFAULT_PATH)
    parser.add_argument("--mt5-dataset")
    parser.add_argument("--fallback", action="store_true", help="select the preconfigured whole-source Yahoo fallback; never mix M1 sources")
    parser.add_argument("--check-inputs", action="store_true", help="read-only preview with actual availability bounds; never freezes early")
    parser.add_argument("--date", type=date.fromisoformat)
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--event-time-replay", action="store_true", help="synthetic receipt proxy for rehearsal only; never LIVE evidence")
    args = parser.parse_args(argv)
    if args.command != "replay" and (args.date or args.inputs or args.event_time_replay):
        parser.error("historical dates and supplied snapshots are replay-only")
    if args.command == "status":
        path = configured_outbox_path() / "prediction-outbox.sqlite3"
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
            for key, generated, acknowledged in db.execute(
                    "SELECT request_key,generated_at,acknowledged_at FROM prediction_outbox"):
                emit({"request_key": key, "generated_at": generated, "acknowledged_at": acknowledged})
        return 0
    if args.command == "recover":
        from .runtime import reconcile_pending_round_writes
        owner_store = storage(args.mt5_dataset, args.source_policy)  # Validate credentials/project without loading models.
        with execution_owner(global_storage=owner_store):
            result = reconcile_pending_round_writes(on_slot=emit)
            emit(result)
            return 0 if result.get("status") == "ok" else 1
    mode = "REPLAY" if args.command == "replay" else "LIVE"
    policy = load_round_policy()
    day = args.date or datetime.now(THAI).date()
    registry = configure_registry(build_batch_e_registry(policy), policy,
        load_source_policy(args.source_policy, fallback=args.fallback), execution_mode=mode, trade_date=day)
    slots = tuple(s for s in round_slots_for_date(day, policy=policy) if not args.round or s.round == args.round)
    warm_models()
    if mode == "REPLAY":
        if not args.date or not args.inputs:
            parser.error("replay requires --date and --inputs; never writes LIVE rows")
        provider = FileInputProvider(args.inputs)
        if args.event_time_replay:
            records = [{**r, "received_at": r["event_end"], "ingested_at": r["event_end"]}
                       for r in provider.records]
            provider = RecordsInputProvider(tuple(records), provenance="REPLAY_EVENT_TIME_PROXY_NOT_LIVE:" + str(args.inputs))
            emit({"receipt_semantics": "SYNTHETIC_EVENT_TIME_PROXY_NOT_PIT", "execution_mode": "REPLAY"})
        rows = []
        for name in ("morning", "afternoon"):
            selected = tuple(s for s in slots if s.round == name)
            if selected:
                rows.extend(dispatch_slots(selected, registry=registry, provider_factory=lambda: provider,
                    execution_mode=mode, now=selected[0].inference_start_at))
        emit({"execution_mode": mode, "slots": len(rows), "succeeded": sum(r.get("execution_status") == "SUCCEEDED" for r in rows)})
        return 0 if rows and all(r.get("execution_status") == "SUCCEEDED" for r in rows) else 1
    store = storage(args.mt5_dataset, args.source_policy)
    if args.command == "check":
        directory = configured_outbox_path()
        store._request("GET", "prediction_round_slots", query=[("select", "contract_version"), ("limit", "1")])
        emit({"status": "CHECKED", "persistent_outbox": str(directory),
              "releases": [{**s.as_dict(), "readiness": registry.resolve(s, policy).state.value,
                            "input_state": "NOT_CHECKED", "reason": registry.resolve(s, policy).reason} for s in slots]})
        blocked = False
        if args.check_inputs:
            for slot in slots:
                ready = registry.resolve(slot, policy)
                try:
                    if ready.state.value != "READY" or ready.release is None:
                        raise ValueError(ready.reason)
                    moment = datetime.now(THAI)
                    preview = build_snapshot(store, slot, ready.release.inputs,
                        event_cutoff_at=min(moment, slot.event_cutoff_at),
                        receipt_cutoff_at=min(moment, slot.receipt_cutoff_at))
                    ready.adapter.prepare(preview, ready.release)
                    emit({"task":slot.task,"symbol":slot.symbol,"round":slot.round,
                          "status":"PREVIEW_READY_NOT_FROZEN","records":len(preview.records)})
                except Exception as error:
                    blocked = True
                    emit({"task":slot.task,"symbol":slot.symbol,"round":slot.round,
                          "status":"BLOCKED","reason":str(error)})
        return 1 if blocked else 0
    with execution_owner(global_storage=store):
        if args.command == "recover":
            from .runtime import reconcile_pending_round_writes
            emit(reconcile_pending_round_writes(on_slot=emit))
            return 0
        outbox = DurablePredictionOutbox(configured_outbox_path())
        states = {}
        if args.command == "prepare":
            for row in prepare_slots(slots, registry, store, states, snapshot_directory=outbox.directory / "snapshots"):
                emit(row)
            emit({"note": "standalone prepare is a diagnostic; supervised worker retains frozen snapshots in memory"})
            return 0
        due = due_rounds(datetime.now(THAI), policy=policy)
        selected = tuple(s for s in slots if s.round in due and datetime.now(THAI) >= s.inference_start_at)
        if not selected:
            emit({"status": "NOT_DUE", "slots": 0})
            return 1
        rows = dispatch_slots(selected, registry=registry, provider_factory=lambda: storage(args.mt5_dataset, args.source_policy),
                              states=states, outbox=outbox)
        return 0 if rows and all(r.get("result_availability") == "PERSISTED_ON_TIME" for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
