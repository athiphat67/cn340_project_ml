import hashlib
import json
from uuid import UUID

import pytest

from src.live_fetcher.operations import workbench_sync


def test_prepare_builds_stable_outbox_identity_and_hash(monkeypatch):
    payload={"runs":[{"run_id":"run-1","mode":"PREVIEW"}],"attempts":[],"selection_events":[]}
    canonical=json.dumps(payload,separators=(",",":"),sort_keys=True,allow_nan=False)
    digest=hashlib.sha256(canonical.encode()).hexdigest()
    statements=[]
    monkeypatch.setattr(workbench_sync.workbench,"ensure_schema",lambda:None)
    def psql(sql):
        statements.append(sql)
        if sql.startswith("select json_build_object('runs'"): return json.dumps(payload)
        if "select json_build_object('payload',payload" in sql:
            return json.dumps({"payload":payload,"payload_sha256":digest,"source_mode":"PREVIEW","status":"PENDING","server_received_at":None})
        return ""
    monkeypatch.setattr(workbench_sync.workbench,"_psql",psql)
    first=workbench_sync.prepare("2026-11-10")
    second=workbench_sync.prepare("2026-11-10")
    selection_query=next(sql for sql in statements if "'selection_events'" in sql)
    assert "'candidate_at',candidate_at" in selection_query
    assert "'recorded_at',coalesce(recorded_at,selected_at)" in selection_query
    assert "'candidate_time_source',candidate_time_source" in selection_query
    assert first["sync_id"]==second["sync_id"]
    UUID(first["sync_id"])
    assert first["payload_sha256"]==digest
    assert sum("insert into public.workbench_sync_outbox" in sql for sql in statements)==2


def test_dispatch_uses_exact_idempotent_receipt_and_records_server_time(monkeypatch):
    payload={"runs":[{"run_id":"run-1"}],"attempts":[],"selection_events":[]}
    canonical=json.dumps(payload,separators=(",",":"),sort_keys=True,allow_nan=False)
    digest=hashlib.sha256(canonical.encode()).hexdigest()
    sync_id="b9b20ee6-34d3-4db5-82e1-f8cb7b7be340"
    envelope={"sync_id":sync_id,"trade_date":"2026-11-10","source_mode":"PREVIEW",
              "payload":payload,"payload_sha256":digest}
    statements=[]
    def psql(sql):
        statements.append(sql)
        return json.dumps(envelope) if "select json_build_object" in sql else ""
    monkeypatch.setattr(workbench_sync.workbench,"_psql",psql)
    class Storage:
        def sync_local_first_envelope(self,request):
            assert request==envelope
            return {**envelope,"server_received_at":"2026-11-10T13:00:00+00:00"}
    result=workbench_sync.dispatch(sync_id,Storage())
    assert result["status"]=="DELIVERED"
    assert result["server_received_at"].endswith("+00:00")
    assert any("status='DELIVERED'" in sql and "server_received_at=" in sql for sql in statements)


def test_prepare_to_dispatch_hashes_the_same_inner_payload(monkeypatch):
    payload={"runs":[{"run_id":"run-1","trade_date":"2026-11-10","mode":"PREVIEW"}],
        "attempts":[],"selection_events":[]}
    canonical=json.dumps(payload,separators=(",",":"),sort_keys=True,allow_nan=False)
    digest=hashlib.sha256(canonical.encode()).hexdigest()
    stored={}
    monkeypatch.setattr(workbench_sync.workbench,"ensure_schema",lambda:None)
    def psql(sql):
        if sql.startswith("select json_build_object('runs'"):return json.dumps(payload)
        if sql.startswith("insert into public.workbench_sync_outbox"):
            encoded=sql.split("values(",1)[1].split(",",3)[3].split("'::jsonb,",1)[0].strip("'").replace("''","'")
            inserted=json.loads(encoded)
            assert inserted==payload
            stored.update(payload=inserted,payload_sha256=digest,source_mode="PREVIEW",status="PENDING",server_received_at=None)
            return ""
        if "select json_build_object('payload',payload" in sql:return json.dumps(stored)
        if "select json_build_object('sync_id',sync_id" in sql:
            return json.dumps({"sync_id":prepared["sync_id"],"trade_date":"2026-11-10",
                "source_mode":"PREVIEW",**stored})
        return ""
    monkeypatch.setattr(workbench_sync.workbench,"_psql",psql)
    prepared=workbench_sync.prepare("2026-11-10")
    class Storage:
        def sync_local_first_envelope(self,envelope):
            assert envelope["payload"]==payload
            assert envelope["payload_sha256"]==digest
            return {**envelope,"server_received_at":"2026-11-10T13:00:00+00:00"}
    assert workbench_sync.dispatch(prepared["sync_id"],Storage())["status"]=="DELIVERED"


def test_dispatch_marks_payload_readback_mismatch_failed(monkeypatch):
    payload={"runs":[],"attempts":[],"selection_events":[]}
    canonical=json.dumps(payload,separators=(",",":"),sort_keys=True,allow_nan=False)
    digest=hashlib.sha256(canonical.encode()).hexdigest()
    envelope={"sync_id":"b9b20ee6-34d3-4db5-82e1-f8cb7b7be340","trade_date":"2026-11-10",
        "source_mode":"PREVIEW","payload":payload,"payload_sha256":digest}
    statements=[]
    def psql(sql):
        statements.append(sql)
        return json.dumps(envelope) if "select json_build_object" in sql else ""
    monkeypatch.setattr(workbench_sync.workbench,"_psql",psql)
    class Storage:
        def sync_local_first_envelope(self,_):return {**envelope,"payload":{"different":True},"server_received_at":"2026-11-10T13:00:00Z"}
    with pytest.raises(Exception,match="readback mismatch"):
        workbench_sync.dispatch(envelope["sync_id"],Storage())
    assert any("status='FAILED'" in sql for sql in statements)


def test_sync_date_only_prepares_until_hosted_gate_is_enabled(monkeypatch):
    envelope={"sync_id":"b9b20ee6-34d3-4db5-82e1-f8cb7b7be340","payload_sha256":"a"*64,"status":"PENDING"}
    monkeypatch.delenv("CN340_LOCAL_FIRST_SYNC_ENABLED",raising=False)
    monkeypatch.setattr(workbench_sync,"prepare",lambda _day:envelope)
    monkeypatch.setattr(workbench_sync,"dispatch",lambda *_args:pytest.fail("hosted write attempted"))
    result=workbench_sync.sync_date("2026-11-10")
    assert result["status"]=="PENDING_APPROVAL"
    assert result["hosted_write"] is False


def test_read_is_select_only_and_does_not_initialize_schema(monkeypatch):
    statements=[]
    monkeypatch.setattr(workbench_sync.workbench,"ensure_schema",
        lambda:pytest.fail("dashboard sync read must not run schema DDL"))
    monkeypatch.setattr(workbench_sync.workbench,"_psql",lambda sql:statements.append(sql) or "")
    assert workbench_sync.read("2026-11-10")==[]
    assert len(statements)==1 and statements[0].lstrip().startswith("select ")


def test_storage_posts_envelope_as_json_object_and_returns_rpc_receipt():
    from types import SimpleNamespace
    from src.live_fetcher.market_data.supabase_storage import SupabaseStorage
    envelope={"sync_id":"b9b20ee6-34d3-4db5-82e1-f8cb7b7be340","trade_date":"2026-11-10",
        "source_mode":"PREVIEW","payload":{"runs":[]},"payload_sha256":"a"*64}
    calls=[]
    class Response:
        headers={}
        def __enter__(self):return self
        def __exit__(self,*_args):return None
        def read(self):return json.dumps(envelope).encode()
    def opener(request,timeout):
        calls.append((request,timeout));return Response()
    storage=SupabaseStorage("https://project.supabase.co","secret",opener=opener)
    assert storage.sync_local_first_envelope(envelope)==envelope
    request,_=calls[0]
    assert request.full_url.endswith("/rpc/sync_local_first_envelope")
    assert json.loads(request.data)=={"p_sync_id":envelope["sync_id"],"p_trade_date":envelope["trade_date"],
        "p_source_mode":envelope["source_mode"],"p_payload":envelope["payload"],
        "p_payload_sha256":envelope["payload_sha256"]}
