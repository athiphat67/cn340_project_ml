"""Synthetic-fixture tests for the bounded S1 snapshot (IMPLEMENTATION.md §2, §8).

No real input is opened here. IDs refer to the M1 test registry.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from src.task3.versions4.pipeline.snapshot import (SnapshotError, build, require_ready,
                                                   validate, verify)
from src.task3.versions4.pipeline.snapshot.build import read_unit

BANGKOK = ZoneInfo("Asia/Bangkok")
START, END = date(2021, 1, 4), date(2021, 1, 5)
SYMBOL = "AAA"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _stamp(day: date, hour: int, minute: int) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=BANGKOK)


def _epoch(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, tzinfo=BANGKOK).timestamp())


def _intraday_table() -> pa.Table:
    rows = [
        (date(2020, 12, 31), 15, 58),  # before the window: must never be written
        (START, 15, 58),
        (START, 15, 59),               # the boundary bar itself (M1-29)
        (START, 16, 0),
        (END, 15, 59),
    ]
    return pa.table(
        {
            "timestamp": pa.array([_stamp(day, h, m) - timedelta(minutes=1) for day, h, m in rows],
                                  pa.timestamp("us", tz="Asia/Bangkok")),
            "bar_end": pa.array([_stamp(day, h, m) for day, h, m in rows],
                                pa.timestamp("us", tz="Asia/Bangkok")),
            "trade_date": pa.array([day for day, _, _ in rows], pa.date32()),
            "symbol": pa.array([SYMBOL] * len(rows), pa.string()),
            "source": pa.array(["mt5"] * len(rows), pa.string()),
            "close": pa.array([Decimal(f"1{index}.5") for index in range(len(rows))],
                              pa.decimal128(38, 15)),
        }
    )


def _gold_table() -> pa.Table:
    days = [date(2020, 12, 31), START, END, date(2023, 1, 2)]
    return pa.table(
        {
            "trade_date": pa.array(days, pa.date32()),
            "symbol": pa.array([SYMBOL] * len(days), pa.string()),
            "source": pa.array(["setsmart_eod"] * len(days), pa.string()),
            "close": pa.array([Decimal(value) for value in ("101.5", "102.5", "103.5", "104.5")],
                                pa.decimal128(38, 15)),
        }
    )


def _silver_payload() -> dict:
    days = [date(2020, 12, 31), START, END]
    return {
        "chart": {
            "result": [
                {
                    "meta": {"symbol": SYMBOL, "exchangeTimezoneName": "Asia/Bangkok"},
                    "timestamp": [_epoch(day) for day in days],
                    "events": {
                        "dividends": {
                            str(_epoch(date(2020, 6, 1))): {"amount": 0.5,
                                                            "date": _epoch(date(2020, 6, 1))},
                            str(_epoch(START)): {"amount": 1.25, "date": _epoch(START)},
                        }
                    },
                    "indicators": {
                        "quote": [{"open": [1.0, 2.0, 3.0], "high": [1.5, 2.5, 3.5],
                                   "low": [0.5, 1.5, 2.5], "close": [1.2, 2.2, 3.2],
                                   "volume": [10, 20, 30]}],
                        "adjclose": [{"adjclose": [1.1, 2.1, 3.1]}],
                    },
                }
            ],
            "error": None,
        }
    }


def _setsmart_records(flag: str) -> list[dict]:
    """One SETSMART EOD series; the 2020-12-31 record must be dropped by the bounds."""
    numeric = {"open": 1.0, "high": 2.0, "low": 0.5, "average": 1.2, "prior": 1.45,
               "bvps": 10.0, "dividendYield": 3.0, "marketCap": 1.0e9, "pbv": 1.1, "pe": 12.0,
               "aomValue": 1.0, "aomVolume": 2.0, "totalValue": 3.0, "totalVolume": 4.0,
               "trValue": None, "trVolume": None, "volumeTurnover": 0.5}
    return [{"symbol": SYMBOL, "date": day.isoformat(), "adjustedPriceFlag": flag,
             "securityType": "CS", "close": 1.5 if flag == "N" else 1.4, **numeric}
            for day in (date(2020, 12, 31), START, END)]


def _schema_fields(table: pa.Table) -> list[dict]:
    return [{"name": field.name, "type": str(field.type), "nullable": field.nullable}
            for field in table.schema]


@pytest.fixture
def case(tmp_path: Path) -> dict:
    """Write a complete synthetic input set and return its paths."""
    root = tmp_path / "inputs"
    root.mkdir()
    intraday, gold = _intraday_table(), _gold_table()
    intraday_path, gold_path = root / "intraday.parquet", root / "gold.parquet"
    pq.write_table(intraday, intraday_path)
    pq.write_table(gold, gold_path)
    silver_path = root / "silver.json"
    silver_path.write_text(json.dumps(_silver_payload()), encoding="utf-8")
    silver_digest = _sha256(silver_path)
    eod = {}
    for flag in ("N", "Y"):
        eod[flag] = root / f"eod_{flag}.json"
        eod[flag].write_text(json.dumps(_setsmart_records(flag)), encoding="utf-8")

    lineage_path = root / "lineage.json"
    # The recorded lists are deliberately misaligned: the digest of silver.json sits
    # at index 0 while its path sits at index 1, so positional pairing is wrong.
    lineage_path.write_text(json.dumps({
        SYMBOL: {"raw_files": ["eod.json", "silver.json"],
                 "raw_sha256": [silver_digest, "0" * 64]},
        "BBB": {"raw_files": ["other.json"], "raw_sha256": ["1" * 64]},
    }), encoding="utf-8")

    manifest_path = root / "manifest.json"
    manifest = {
        "status": "APPROVED",
        "protocol_revision": "test-revision",
        "scope": "S1_CALIBRATION",
        "audit_train_start": START.isoformat(),
        "audit_train_end": END.isoformat(),
        "bounds_inclusive": True,
        "row_read_authorized": True,
        "lineage": {"path": str(lineage_path), "sha256": _sha256(lineage_path)},
        "inputs": [
            {"role": "intraday", "path": str(intraday_path), "symbols": [SYMBOL],
             "sha256": _sha256(intraday_path), "allowed_source": None,
             "schema": _schema_fields(intraday)},
            {"role": "gold_labels", "path": str(gold_path), "symbols": [SYMBOL],
             "sha256": _sha256(gold_path), "allowed_source": "setsmart_eod",
             "schema": _schema_fields(gold)},
            {"role": "silver_labels", "path": str(silver_path), "symbols": [SYMBOL],
             "sha256": silver_digest, "allowed_source": "yahoo_chart", "schema": []},
            {"role": "setsmart_eod_raw", "path": str(eod["N"]), "symbols": [SYMBOL],
             "sha256": _sha256(eod["N"]), "allowed_source": "setsmart_eod", "schema": []},
            {"role": "setsmart_eod_adjusted", "path": str(eod["Y"]), "symbols": [SYMBOL],
             "sha256": _sha256(eod["Y"]), "allowed_source": "setsmart_eod", "schema": []},
        ],
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    registry_path = root / "registry.json"
    registry_path.write_text(json.dumps({"registry_id": "test", "contains_prices": False}),
                             encoding="utf-8")
    config_path = root / "config.yaml"
    config_path.write_text(yaml.safe_dump({
        "snapshot_id": "s1_test",
        "protocol_revision": "test-revision",
        "scope": "S1_CALIBRATION",
        "bounds": {"start": START, "end": END, "inclusive": True},
        "cutoff": {"field": "bar_end", "time": "15:59:00", "boundary": "AT_OR_BEFORE",
                   "partitions": ["AT_OR_BEFORE_15_59", "AFTER_15_59"]},
        "streams": {"intraday": [SYMBOL], "gold_labels": [SYMBOL], "silver_labels": [SYMBOL],
                    "setsmart_eod_raw": [SYMBOL], "setsmart_eod_adjusted": [SYMBOL]},
        "ca_from_role": "silver_labels",
        "output_root": str(tmp_path / "out"),
        "registry": str(registry_path),
        "verify": {"sample_rows_per_unit": 4},
    }), encoding="utf-8")
    return {"config": config_path, "manifest": manifest_path, "manifest_body": manifest,
            "lineage": lineage_path, "silver": silver_path, "eod": eod, "out": tmp_path / "out"}


def _rewrite(path: Path, mutate) -> None:
    body = json.loads(path.read_text(encoding="utf-8"))
    mutate(body)
    path.write_text(json.dumps(body), encoding="utf-8")


def _run(case: dict):
    spec = validate(case["config"], case["manifest"])
    build(spec)
    return spec, verify(spec)


def test_snapshot_ready_end_to_end(case):
    """Happy path: every gate passes and no row outside S1 is written."""
    spec, evidence = _run(case)
    assert evidence["status"] == "READY"
    assert evidence["out_of_bounds_rows"] == 0
    assert evidence["field_equality"]["verdict"] == "PASS"
    assert evidence["field_equality"]["rows_checked"] > 0
    require_ready(spec.target)

    for unit in spec.target.rglob("part.parquet"):
        table = read_unit(unit)
        column = "ex_date_partition_only" if "ca/" in unit.as_posix() else "trade_date"
        assert all(START <= day <= END for day in table.column(column).to_pylist())


def test_m1_29_boundary_bar_belongs_to_at_or_before(case):
    """M1-29 · a bar ending exactly at 15:59:00 is a candidate origin."""
    spec, _ = _run(case)
    early = spec.target / "intraday/source=mt5/symbol=AAA/trade_date=2021-01-04"
    at_or_before = read_unit(early / "cutoff_partition=AT_OR_BEFORE_15_59/part.parquet")
    after = read_unit(early / "cutoff_partition=AFTER_15_59/part.parquet")
    minutes = sorted(value.minute for value in at_or_before.column("bar_end").to_pylist())
    assert minutes == [58, 59]
    assert [value.hour for value in after.column("bar_end").to_pylist()] == [16]


def test_m1_30_ca_ledger_is_bounded_raw_and_underived(case):
    """M1-30 · the ledger keeps the raw epoch, drops out-of-window ex-dates, derives nothing."""
    spec, _ = _run(case)
    ledger = read_unit(spec.target / "ca/symbol=AAA/part.parquet")
    assert ledger.num_rows == 1
    row = ledger.to_pylist()[0]
    assert row["ex_date_epoch"] == _epoch(START)
    assert row["amount"] == 1.25
    assert not {"delta", "adj_ratio", "adj_factor"} & set(ledger.schema.names)


def test_m1_31_setsmart_pair_reaches_the_ca_purpose(case):
    """M1-31 · Q10 needs prior/dividendYield and both eod flags, bounded to S1 (S25 step 4)."""
    spec, _ = _run(case)
    for flag in ("N", "Y"):
        table = read_unit(spec.target / f"ca_setsmart/symbol=AAA/adjusted={flag}/part.parquet")
        assert table.num_rows == 2  # the 2020-12-31 record is outside the window
        assert set(table.column("adjustedPriceFlag").to_pylist()) == {flag}
        assert {"prior", "dividendYield", "close"} <= set(table.schema.names)


def test_m1_31_a_mislabelled_eod_series_stops_the_build(case):
    """M1-31 · an adjusted series that carries flag N is refused, not silently stored."""
    case["eod"]["Y"].write_text(json.dumps(_setsmart_records("N")), encoding="utf-8")
    _rewrite(case["manifest"], lambda body: body["inputs"][4].__setitem__(
        "sha256", _sha256(case["eod"]["Y"])))
    spec = validate(case["config"], case["manifest"])
    with pytest.raises(SnapshotError) as raised:
        build(spec)
    assert raised.value.stage == "setsmart"
    assert (spec.target / "FAILED.json").exists()


def test_m1_24_silver_binding_never_uses_list_order(case):
    """M1-24 · membership in the symbol's own lineage is the only admissible binding."""
    _rewrite(case["lineage"], lambda body: body[SYMBOL].__setitem__("raw_sha256", ["0" * 64, "2" * 64]))
    _rewrite(case["manifest"], lambda body: body["lineage"].__setitem__(
        "sha256", _sha256(case["lineage"])))
    with pytest.raises(SnapshotError) as raised:
        validate(case["config"], case["manifest"])
    assert raised.value.stage == "silver_binding"


def test_m1_24_input_digest_mismatch_stops_the_run(case):
    """M1-24 · a file that does not match its recorded digest is refused."""
    _rewrite(case["manifest"], lambda body: body["inputs"][0].__setitem__("sha256", "3" * 64))
    with pytest.raises(SnapshotError) as raised:
        validate(case["config"], case["manifest"])
    assert raised.value.stage == "input"


def test_draft_manifest_and_revision_drift_are_refused(case):
    """The manifest has to be approved and pinned to the config's protocol revision."""
    _rewrite(case["manifest"], lambda body: body.__setitem__("status", "DRAFT_NOT_EXECUTABLE"))
    with pytest.raises(SnapshotError) as raised:
        validate(case["config"], case["manifest"])
    assert raised.value.stage == "manifest"

    _rewrite(case["manifest"], lambda body: body.update(
        {"status": "APPROVED", "protocol_revision": "v4-protocol-draft-12"}))
    with pytest.raises(SnapshotError) as raised:
        validate(case["config"], case["manifest"])
    assert "protocol revisions" in raised.value.reason


def test_output_root_override_must_match_the_config(case):
    """One source of truth for the output root."""
    with pytest.raises(SnapshotError) as raised:
        validate(case["config"], case["manifest"], output_root=Path("/tmp/elsewhere"))
    assert raised.value.stage == "config"


def test_m1_23_existing_snapshot_is_never_resumed(case):
    """M1-23 · a second run into the same snapshot id stops before it writes."""
    spec, _ = _run(case)
    with pytest.raises(SnapshotError) as raised:
        validate(case["config"], case["manifest"])
    assert raised.value.stage == "target"
    with pytest.raises(SnapshotError):
        build(spec)


def test_m1_22_audit_reader_refuses_a_snapshot_that_is_not_ready(tmp_path):
    """M1-22 · no READY.json, or a FAILED.json present, means the audit may not read."""
    snapshot = tmp_path / "snap"
    snapshot.mkdir()
    with pytest.raises(SnapshotError):
        require_ready(snapshot)
    (snapshot / "READY.json").write_text("{}", encoding="utf-8")
    require_ready(snapshot)
    (snapshot / "FAILED.json").write_text("{}", encoding="utf-8")
    with pytest.raises(SnapshotError):
        require_ready(snapshot)


def test_m1_25_a_mutated_unit_fails_verification(case):
    """M1-25 · changing a copied value breaks the digest and the field-equality gate."""
    spec = validate(case["config"], case["manifest"])
    build(spec)
    unit = spec.target / "labels_gold/symbol=AAA/trade_date=2021-01-04/part.parquet"
    table = read_unit(unit)
    mutated = table.set_column(table.schema.get_field_index("close"), "close",
                               pa.array([Decimal("999.5")], pa.decimal128(38, 15)))
    pq.write_table(mutated, unit)
    with pytest.raises(SnapshotError):
        verify(spec)
    assert (spec.target / "FAILED.json").exists()
    with pytest.raises(SnapshotError):
        require_ready(spec.target)


def test_m1_27_failure_records_carry_no_rows(case):
    """M1-27 · a FAILED record names the unit, never the data in it."""
    spec = validate(case["config"], case["manifest"])
    build(spec)
    unit = spec.target / "labels_gold/symbol=AAA/trade_date=2021-01-04/part.parquet"
    table = read_unit(unit)
    pq.write_table(table.set_column(table.schema.get_field_index("close"), "close",
                                    pa.array([Decimal("999.5")], pa.decimal128(38, 15))), unit)
    with pytest.raises(SnapshotError):
        verify(spec)
    record = json.loads((spec.target / "FAILED.json").read_text(encoding="utf-8"))
    assert "999.5" not in json.dumps(record)
    assert all(isinstance(value, (str, int, bool)) for value in record["context"].values())
