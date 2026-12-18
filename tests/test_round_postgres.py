"""Real SQL checks in a disposable local cluster; never connects to a project DB.

Set CN340_TEST_PG_BIN to a directory containing initdb, pg_ctl and psql.
Without installed PostgreSQL binaries these tests explicitly skip.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import date
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from uuid import uuid4

import pytest

from src.live_fetcher.market_data.supabase_storage import SupabaseStorage
from src.live_fetcher.prediction.prediction_schedule import round_slots_for_date


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def pg():
    candidates = [Path(os.environ.get("CN340_TEST_PG_BIN", "/nonexistent")),
                  Path("/Applications/Postgres.app/Contents/Versions/18/bin")]
    if shutil.which("initdb"):
        candidates.append(Path(shutil.which("initdb")).parent)
    binary = next((p for p in candidates if all((p / n).is_file()
                   for n in ("initdb", "pg_ctl", "psql"))), None)
    if binary is None:
        pytest.skip("local PostgreSQL binaries unavailable; SQL integration UNVERIFIED")
    # macOS Unix sockets have a 103-byte path limit; pytest's temp root is longer.
    workspace = Path(tempfile.mkdtemp(prefix="cn340-pg-", dir="/tmp"))
    data, socket = workspace / "data", workspace / "socket"
    socket.mkdir()
    def command(args):
        return subprocess.run(args, check=True, text=True, capture_output=True)
    command([str(binary / "initdb"), "-D", str(data), "-U", "postgres", "--no-locale"])
    with (data / "postgresql.conf").open("a") as f:
        f.write(f"\nlisten_addresses=''\nunix_socket_directories='{socket}'\nport=55441\n")
    command([str(binary / "pg_ctl"), "-D", str(data), "-l", str(workspace / "server.log"), "-w", "start"])
    base = [str(binary / "psql"), "-XAt", "-h", str(socket), "-p", "55441",
            "-U", "postgres", "-d", "postgres", "-v", "ON_ERROR_STOP=1"]
    def sql(query, role=None):
        if role:
            assert role in {"service_role", "anon", "authenticated"}
            query = f"set role {role};\n" + query
        return command(base + ["-q", "-c", query]).stdout.strip()
    def rpc(name, payload, role="service_role"):
        assert name in {"record_prediction_round_attempt", "record_prediction_round_outcome"}
        literal = json.dumps(payload).replace("'", "''")
        owned_name = name + "_owned"
        return json.loads(sql(
            f"select public.{owned_name}('{literal}'::jsonb,'{owner_id}'::uuid,{fence})", role,
        ))
    try:
        sql("create role anon; create role authenticated; create role service_role;")
        migrations = sorted((ROOT / "supabase/migrations").glob("0*.sql"))
        assert len(migrations) >= 16
        for path in migrations:
            command(base + ["-f", str(path)])
        owner_id = str(uuid4())
        lease = json.loads(sql(
            f"select public.acquire_prediction_execution_lease('{owner_id}'::uuid,90)",
            "service_role",
        ))
        assert lease["acquired"] is True
        fence = lease["fence"]
        yield sql, rpc
    finally:
        command([str(binary / "pg_ctl"), "-D", str(data), "-m", "immediate", "-w", "stop"])
        shutil.rmtree(workspace)


def request(slot=None, ready=False):
    slot = slot or round_slots_for_date(date(2026, 11, 9))[0]
    identity = {k: slot.as_dict()[k] for k in (
        "contract_version", "trade_date", "symbol", "task", "round",
        "target_definition_id", "calendar_version")}
    state, reason = ("READY", None) if ready else ("PENDING_HANDOFF", "model_handoff_missing")
    identity.update(readiness_state=state, readiness_reason=reason)
    return {"request_key": str(uuid4()), "attempt_id": str(uuid4()), "slot": identity,
        "attempt": {"release_id": "isolated-fixture" if ready else None,
            "release_state": state, "release_reason": reason,
            "input_state": "READY" if ready else "PENDING",
            "execution_status": "SUCCEEDED" if ready else "SCHEDULED", "execution_mode": "LIVE",
            **{k: getattr(slot, k).isoformat() for k in (
                "event_cutoff_at", "receipt_cutoff_at", "inference_start_at", "deadline_at")},
            "issued_at": slot.inference_start_at.isoformat(),
            "input_snapshot_id": "fixture-snapshot" if ready else None,
            "audit": {"snapshot_id": "fixture-snapshot" if ready else None,
                "coverage": [], "source_provenance": [], "execution_mode": "LIVE"},
            "prediction_label": "Up" if ready and slot.task == "task2" else None,
            "probability_up": .6 if ready and slot.task == "task2" else None,
            "predicted_close": 101 if ready and slot.task == "task3" else None}}


def test_eight_slots_pending_and_successful_results(pg):
    sql, rpc = pg
    for slot in round_slots_for_date(date(2026, 11, 9)):
        pending = rpc("record_prediction_round_attempt", request(slot))
        assert all(pending[k] is None for k in ("prediction_label", "probability_up", "predicted_close"))
        success = rpc("record_prediction_round_attempt", request(slot, ready=True))
        assert success["supersedes_attempt_id"] == pending["attempt_id"]
        assert success["audit"]["snapshot_id"] == success["input_snapshot_id"]
    assert sql("select count(*) from prediction_round_slots") == "8"


@pytest.mark.parametrize("bad", ["release", "input", "snapshot", "audit_snapshot", "release_id", "early", "late", "inference_date"])
def test_invalid_success_rolls_back_entire_rpc(pg, bad):
    sql, rpc = pg
    payload = request(ready=True)
    a = payload["attempt"]
    if bad == "release":
        payload["slot"].update(readiness_state="PENDING_HANDOFF", readiness_reason="missing")
        a.update(release_state="PENDING_HANDOFF", release_reason="missing")
    elif bad == "input": a["input_state"] = "PENDING"
    elif bad == "snapshot": a["input_snapshot_id"] = None
    elif bad == "audit_snapshot": a["audit"]["snapshot_id"] = "another-snapshot"
    elif bad == "release_id": a["release_id"] = ""
    elif bad == "early": a["issued_at"] = a["receipt_cutoff_at"]
    elif bad == "late": a["issued_at"] = a["deadline_at"]
    elif bad == "inference_date": a["inference_start_at"] = a["inference_start_at"].replace("2026-11-09", "2026-11-08")
    before = sql("select count(*) from prediction_round_attempts")
    slots_before = sql("select jsonb_agg(to_jsonb(s) order by symbol,task,round) from prediction_round_slots s")
    with pytest.raises(subprocess.CalledProcessError):
        rpc("record_prediction_round_attempt", payload)
    assert sql("select count(*) from prediction_round_attempts") == before
    assert sql("select jsonb_agg(to_jsonb(s) order by symbol,task,round) from prediction_round_slots s") == slots_before
    assert sql(f"select count(*) from prediction_round_attempts where request_key='{payload['request_key']}'") == "0"


def test_concurrent_retry_revision_and_restart_read(pg):
    sql, rpc = pg
    payload = request()
    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = list(pool.map(lambda _: rpc("record_prediction_round_attempt", payload), range(8)))
    assert len({r["attempt_id"] for r in rows}) == 1
    # Every invocation uses a new psql connection, including the recovery read.
    assert rpc("record_prediction_round_attempt", deepcopy(payload)) == rows[0]
    changed = deepcopy(payload)
    changed["attempt"]["input_state"] = "BLOCKED"
    with pytest.raises(subprocess.CalledProcessError): rpc("record_prediction_round_attempt", changed)
    with ThreadPoolExecutor(max_workers=4) as pool:
        revisions = list(pool.map(lambda _: rpc("record_prediction_round_attempt", request()), range(4)))
    assert sorted(r["revision_no"] for r in revisions) == list(range(rows[0]["revision_no"] + 1, rows[0]["revision_no"] + 5))
    assert sql(f"select count(*) from prediction_round_attempts where request_key='{payload['request_key']}'", "service_role") == "1"


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_role_permissions(pg, role):
    sql, rpc = pg
    for table in ("prediction_round_slots", "prediction_round_attempts", "prediction_round_outcomes"):
        with pytest.raises(subprocess.CalledProcessError): sql(f"select * from {table}", role)
        with pytest.raises(subprocess.CalledProcessError): sql(f"delete from {table}", "service_role")
    with pytest.raises(subprocess.CalledProcessError): rpc("record_prediction_round_attempt", request(), role)
    literal = json.dumps(request()).replace("'", "''")
    with pytest.raises(subprocess.CalledProcessError):
        sql(f"select public.record_prediction_round_attempt('{literal}'::jsonb)", "service_role")
    assert sql("select bool_and(relrowsecurity) from pg_class where relname in ('prediction_round_slots','prediction_round_attempts','prediction_round_outcomes')") == "t"


def outcome(slot):
    task2 = slot.task == "task2"
    return {**{k: slot.as_dict()[k] for k in ("contract_version", "trade_date", "symbol", "task", "round", "target_definition_id")},
        "outcome_kind": "morning_terminal_close_1230" if slot.round == "morning" else "official_daily_close_including_auction",
        "actual_value": 102, "value_label": "Up" if task2 else None,
        "value_numeric": None if task2 else 102,
        "reference_kind": ("first_eligible_morning_open" if slot.round == "morning" else "approved_afternoon_open") if task2 else None,
        "reference_value": 100 if task2 else None,
        "provenance": {"source": "isolated-fixture", "received_at": "2026-11-09T18:00:00+07:00",
            "content_hash": "a" * 64, "finality": "final", "policy_version": slot.contract_version,
            "actual_approved": True, "reference_approved": True, "reference_source": "isolated-fixture",
            "reference_content_hash": "b" * 64,
            "reference_bar_start": "2026-11-09T10:00:00+07:00" if slot.round == "morning" else "2026-11-09T13:55:00+07:00",
            "reference_received_at": "2026-11-09T10:01:00+07:00" if slot.round == "morning" else "2026-11-09T13:56:00+07:00",
            "reference_field": "open"}}


def test_all_outcomes_exact_retry_conflict_and_reference_rejection(pg):
    sql, rpc = pg
    for slot in round_slots_for_date(date(2026, 11, 9)):
        payload = outcome(slot)
        first = rpc("record_prediction_round_outcome", payload)
        assert rpc("record_prediction_round_outcome", payload) == first
        bad = deepcopy(payload); bad["actual_value"] = 103
        if slot.task == "task3": bad["value_numeric"] = 103
        with pytest.raises(subprocess.CalledProcessError): rpc("record_prediction_round_outcome", bad)
        if slot.task == "task2":
            bad = deepcopy(payload); bad["provenance"]["reference_approved"] = False
            with pytest.raises(subprocess.CalledProcessError): rpc("record_prediction_round_outcome", bad)
            bad = deepcopy(payload); bad["provenance"]["reference_field"] = "close"
            with pytest.raises(subprocess.CalledProcessError): rpc("record_prediction_round_outcome", bad)
    assert sql("select count(*) from prediction_round_outcomes", "service_role") == "8"


def test_storage_selects_match_actual_sql_columns(pg):
    sql, _ = pg
    storage = SupabaseStorage("https://fixture.invalid", "fixture")
    selects = []
    storage._request = lambda method, table, **kw: selects.append((table, dict(kw["query"])["select"])) or []
    storage.prediction_round_slots(); storage.prediction_round_attempts(); storage.prediction_round_outcomes()
    for table, fields in selects:
        sql(f"select {fields} from public.{table} limit 1", "service_role")


def test_mt5_history_marks_imputation_and_keeps_preopen_out_of_model_view(pg):
    sql, _ = pg
    base = """insert into mt5_batch_e_bars(dataset_id,symbol,interval,timestamp,bar_end,trade_date,
        open,high,low,close,volume,tick_volume,spread,session,is_imputed,is_complete,
        origin_timestamp,raw_file,raw_sha256,source_row_number,source_timezone,timezone_verified,received_at)
        values ('{id}','ADVANC','1m','2026-11-06 09:55+07','2026-11-06 09:56+07','2026-11-06',
        100,100,100,100,1,1,1,'preopen',false,true,'2026-11-06 09:55+07','fixture.csv',
        '{hash}',2,'Asia/Bangkok',false,'2026-11-09 12:00+07')""".format(id='a'*64,hash='b'*64)
    sql(base, 'service_role')
    assert sql("select source from mt5_batch_e_bars where dataset_id='"+'a'*64+"'", 'service_role') == 'pi_securities_mt5'
    assert sql("select count(*) from mt5_batch_e_model_bars where dataset_id='"+'a'*64+"'", 'service_role') == '0'
    invalid=base.replace('09:55','10:01').replace('09:56','10:02').replace("'preopen',false", "'morning',true")
    with pytest.raises(subprocess.CalledProcessError): sql(invalid, 'service_role')
    with pytest.raises(subprocess.CalledProcessError): sql('select * from mt5_batch_e_bars', 'anon')
