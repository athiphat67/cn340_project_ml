"""Read-boundary tests for the M1 audit (IMPLEMENTATION.md §8, M1-01..M1-05).

Synthetic fixtures only. These cover what the audit is allowed to open, not what
the checks conclude.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from src.task3.versions4.pipeline.audit.config import FORBIDDEN_KEYS, load_config
from src.task3.versions4.pipeline.audit.manifest import validate_manifest
from src.task3.versions4.pipeline.audit.reader import (assert_snapshot_ready, open_unit,
                                                       plan_read)
from src.task3.versions4.pipeline.snapshot.spec import SnapshotError, sha256_file

START, END = date(2021, 1, 4), date(2021, 1, 5)
SYMBOL = "AAA"


def _unit(root: Path, relative: str, table: pa.Table) -> None:
    (root / relative).mkdir(parents=True, exist_ok=True)
    pq.write_table(table, root / relative / "part.parquet")


def _intraday(day: date, minute: int) -> pa.Table:
    return pa.table({
        "timestamp": pa.array([f"2021-01-0{day.day}T15:{minute:02d}:00"], pa.string()),
        "bar_end": pa.array([f"2021-01-0{day.day}T15:{minute:02d}:00"], pa.string()),
        "trade_date": pa.array([day], pa.date32()),
        "symbol": pa.array([SYMBOL], pa.string()),
        "source": pa.array(["mt5"], pa.string()),
    })


@pytest.fixture
def audit(tmp_path: Path) -> dict:
    snapshot = tmp_path / "snap"
    _unit(snapshot, f"intraday/source=mt5/symbol={SYMBOL}/trade_date={START}"
                    "/cutoff_partition=AT_OR_BEFORE_15_59", _intraday(START, 59))
    _unit(snapshot, f"intraday/source=mt5/symbol={SYMBOL}/trade_date={START}"
                    "/cutoff_partition=AFTER_15_59", _intraday(START, 0))
    _unit(snapshot, f"labels_gold/symbol={SYMBOL}/trade_date={START}",
          pa.table({"symbol": pa.array([SYMBOL]), "trade_date": pa.array([START], pa.date32())}))
    (snapshot / "READY.json").write_text("{}", encoding="utf-8")

    input_path = tmp_path / "input.json"
    input_path.write_text("[]", encoding="utf-8")
    manifest_path = tmp_path / "manifest.json"
    manifest = {
        "status": "APPROVED", "protocol_revision": "test-rev", "scope": "S1_CALIBRATION",
        "audit_train_start": START.isoformat(), "audit_train_end": END.isoformat(),
        "row_read_authorized": True,
        "inputs": [{"role": "intraday", "path": str(input_path),
                    "sha256": sha256_file(input_path), "symbols": [SYMBOL], "schema": []}],
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    config_path = tmp_path / "audit.yaml"
    config_path.write_text(yaml.safe_dump({
        "protocol_revision": "test-rev", "scope": "S1_CALIBRATION",
        "manifest_path": str(manifest_path), "snapshot": str(snapshot),
        "audit_train_start": START, "audit_train_end": END, "bounds_inclusive": True,
        "timezone": "Asia/Bangkok", "cutoff": "15:59:00",
        "session_schedule": {"core": [["10:00", "12:30"], ["14:30", "16:30"]],
                             "calls": [["09:55", "09:59"], ["14:00", "14:29"],
                                       ["16:31", "16:41"]]},
        "calendar_evidence": "setsmart_eod_raw", "close_corroboration": "setsmart_eod_raw",
        "intraday_symbols": [SYMBOL], "label_symbols": [SYMBOL],
        "label_sources": {"gold": "setsmart_eod", "silver": "yahoo_chart"},
        "check_ids": ["Q01"], "fail_fast_checks": ["Q01"],
        "output_root": str(tmp_path / "runs"),
    }), encoding="utf-8")
    return {"config": config_path, "manifest": manifest, "manifest_path": manifest_path,
            "snapshot": snapshot, "tmp": tmp_path}


def test_m1_04_origin_never_sees_the_after_cutoff_partition(audit):
    """M1-04 · ORIGIN is limited to AT_OR_BEFORE_15_59 (S20 rule 5)."""
    cfg = load_config(audit["config"])
    origin = plan_read(cfg, "ORIGIN")
    structure = plan_read(cfg, "STRUCTURE")
    assert {unit.cutoff_partition for unit in origin.units} == {"AT_OR_BEFORE_15_59"}
    assert {unit.cutoff_partition for unit in structure.units} == {
        "AT_OR_BEFORE_15_59", "AFTER_15_59"}


def test_m1_03_open_unit_refuses_anything_outside_the_plan(audit):
    """M1-03 · a unit that is not in the plan cannot be decoded."""
    cfg = load_config(audit["config"])
    origin = plan_read(cfg, "ORIGIN")
    after = f"intraday/source=mt5/symbol={SYMBOL}/trade_date={START}/cutoff_partition=AFTER_15_59"
    assert open_unit(origin, origin.units[0].unit_id).num_rows == 1
    with pytest.raises(SnapshotError):
        open_unit(origin, after)


def test_m1_05_out_of_bounds_units_block_the_plan(audit):
    """M1-05 · a day outside the window is never quietly skipped."""
    _unit(audit["snapshot"], f"intraday/source=mt5/symbol={SYMBOL}/trade_date=2020-12-31"
                             "/cutoff_partition=AT_OR_BEFORE_15_59", _intraday(START, 59))
    cfg = load_config(audit["config"])
    blocker = plan_read(cfg, "STRUCTURE")
    assert getattr(blocker, "reason_code", None) == "UNPROVABLE_BOUNDS"


def test_m1_02_purpose_plans_are_built_without_decoding(audit):
    """M1-02 · the plan proof says the bounds came from directory names."""
    cfg = load_config(audit["config"])
    plan = plan_read(cfg, "STRUCTURE")
    assert plan.proof["min_trade_date"] == START.isoformat()
    assert "no row was decoded" in plan.proof["bounds_source"]


def test_m1_22_audit_stops_when_the_snapshot_is_not_ready(audit):
    """M1-22 · a FAILED or missing marker blocks the audit."""
    assert assert_snapshot_ready(audit["snapshot"]) is None
    (audit["snapshot"] / "FAILED.json").write_text("{}", encoding="utf-8")
    blocker = assert_snapshot_ready(audit["snapshot"])
    assert blocker.reason_code == "SNAPSHOT_NOT_READY"


@pytest.mark.parametrize("key", FORBIDDEN_KEYS)
def test_m1_09_a_guessed_threshold_in_the_config_is_rejected(audit, key):
    """M1-09 · the three M1 outputs may never arrive as config inputs."""
    body = yaml.safe_load(audit["config"].read_text(encoding="utf-8"))
    body[key] = 2
    audit["config"].write_text(yaml.safe_dump(body), encoding="utf-8")
    with pytest.raises(SnapshotError) as raised:
        load_config(audit["config"])
    assert key in raised.value.context["keys"]


def test_draft_or_drifted_manifest_blocks_the_audit(audit):
    """A draft manifest, a drifted revision or a changed digest stops everything."""
    cfg = load_config(audit["config"])
    manifest = dict(audit["manifest"])
    assert validate_manifest(cfg, manifest) is None

    assert validate_manifest(cfg, manifest | {"status": "DRAFT_NOT_EXECUTABLE"}).reason_code == \
        "MANIFEST_NOT_APPROVED"
    assert validate_manifest(cfg, manifest | {"protocol_revision": "other"}).reason_code == \
        "REVISION_DRIFT"
    assert validate_manifest(cfg, manifest | {"row_read_authorized": False}).reason_code == \
        "ROWS_NOT_AUTHORISED"

    pending = json.loads(json.dumps(manifest))
    pending["inputs"][0]["path_hash_binding"] = "PENDING"
    assert validate_manifest(cfg, pending).reason_code == "BINDING_UNRESOLVED"
