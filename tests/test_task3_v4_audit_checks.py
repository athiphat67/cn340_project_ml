"""Check-behaviour tests for the M1 audit (IMPLEMENTATION.md §8).

Synthetic fixtures only. Each test pins one rule the checks must not break:
no invented bars, no inferred schedule, no substituted label source, no
threshold applied, and no event confirmed on evidence it does not have.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from src.task3.versions4.pipeline.audit.ca import q10_corporate_actions
from src.task3.versions4.pipeline.audit.checks import (AuditState, corroborate_clock,
                                                       q03_timezone_session,
                                                       q04_keys_order_duplicates, q05_invariants,
                                                       q06_coverage, q07_origin,
                                                       q08_label_provenance, q09_common_dates,
                                                       scan_calendar_evidence, scan_labels,
                                                       scan_structure)
from src.task3.versions4.pipeline.audit.config import AcceptedValues, load_config
from src.task3.versions4.pipeline.audit.reader import plan_read
from src.task3.versions4.pipeline.snapshot.build import CA_SCHEMA, SETSMART_SCHEMA

BANGKOK = ZoneInfo("Asia/Bangkok")
D1, D2, D3 = date(2021, 1, 4), date(2021, 1, 5), date(2021, 1, 6)
SYMBOL = "AAA"


def _bar(day: date, minute: int, hour: int = 15, **over) -> dict:
    row = {
        "timestamp": datetime(day.year, day.month, day.day, hour, minute, tzinfo=BANGKOK),
        "bar_end": datetime(day.year, day.month, day.day, hour, minute, tzinfo=BANGKOK),
        "trade_date": day, "symbol": SYMBOL, "source": "mt5",
        "open": Decimal("10.0"), "high": Decimal("11.0"), "low": Decimal("9.0"),
        "close": Decimal("10.5"), "volume": Decimal("100"), "tick_volume": Decimal("10"),
        "session": "AFTERNOON", "is_set_trading_window": True, "is_complete": True,
        "timezone_verified": True, "session_verified": True, "source_timezone": "Asia/Bangkok",
        "raw_file": "raw.json", "raw_sha256": "0" * 64,
    }
    return row | over


INTRADAY_SCHEMA = pa.schema([
    ("timestamp", pa.timestamp("us", tz="Asia/Bangkok")),
    ("bar_end", pa.timestamp("us", tz="Asia/Bangkok")), ("trade_date", pa.date32()),
    ("symbol", pa.string()), ("source", pa.string()),
    ("open", pa.decimal128(38, 15)), ("high", pa.decimal128(38, 15)),
    ("low", pa.decimal128(38, 15)), ("close", pa.decimal128(38, 15)),
    ("volume", pa.decimal128(38, 6)), ("tick_volume", pa.decimal128(38, 6)),
    ("session", pa.string()), ("is_set_trading_window", pa.bool_()),
    ("is_complete", pa.bool_()), ("timezone_verified", pa.bool_()),
    ("session_verified", pa.bool_()), ("source_timezone", pa.string()),
    ("raw_file", pa.string()), ("raw_sha256", pa.string()),
])

LABEL_SCHEMA = pa.schema([
    ("trade_date", pa.date32()), ("symbol", pa.string()), ("source", pa.string()),
    ("close", pa.decimal128(38, 15)), ("is_complete", pa.bool_()),
    ("raw_file", pa.string()), ("raw_sha256", pa.string()),
])


def _write(snapshot: Path, relative: str, table: pa.Table) -> None:
    (snapshot / relative).mkdir(parents=True, exist_ok=True)
    pq.write_table(table, snapshot / relative / "part.parquet")


def _intraday(snapshot: Path, day: date, partition: str, rows: list[dict]) -> None:
    _write(snapshot, f"intraday/source=mt5/symbol={SYMBOL}/trade_date={day}"
                     f"/cutoff_partition={partition}",
           pa.Table.from_pylist(rows, schema=INTRADAY_SCHEMA))


def _label(snapshot: Path, folder: str, day: date, source: str) -> None:
    _write(snapshot, f"{folder}/symbol={SYMBOL}/trade_date={day}",
           pa.Table.from_pylist([{"trade_date": day, "symbol": SYMBOL, "source": source,
                                  "close": Decimal("10.5"), "is_complete": True,
                                  "raw_file": "raw.json", "raw_sha256": "0" * 64}],
                                schema=LABEL_SCHEMA))


def _epoch(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, tzinfo=BANGKOK).timestamp())


def _setsmart(snapshot: Path, flag: str, closes: dict[date, float], priors: dict[date, float]):
    rows = [{name: None for name in SETSMART_SCHEMA.names} | {
        "symbol": SYMBOL, "date": day.isoformat(), "trade_date": day,
        "adjustedPriceFlag": flag, "securityType": "CS", "close": closes[day],
        "prior": priors.get(day), "source": "setsmart_eod", "raw_file": "eod.json",
        "raw_sha256": "0" * 64} for day in sorted(closes)]
    _write(snapshot, f"ca_setsmart/symbol={SYMBOL}/adjusted={flag}",
           pa.Table.from_pylist(rows, schema=SETSMART_SCHEMA))


@pytest.fixture
def state(tmp_path: Path) -> AuditState:
    snapshot = tmp_path / "snap"
    # D1: a gap at 15:57, one exact duplicate, one conflicting duplicate, one broken bar.
    _intraday(snapshot, D1, "AT_OR_BEFORE_15_59", [
        _bar(D1, 56), _bar(D1, 58), _bar(D1, 58),
        _bar(D1, 59), _bar(D1, 59, volume=Decimal("999")),
        _bar(D1, 55, high=Decimal("1.0")),
    ])
    _intraday(snapshot, D1, "AFTER_15_59", [_bar(D1, 0, hour=16)])
    # D2: nothing at or before the cutoff at all.
    _intraday(snapshot, D2, "AFTER_15_59", [_bar(D2, 0, hour=16)])
    # D3: the source never confirmed its timezone.
    _intraday(snapshot, D3, "AT_OR_BEFORE_15_59",
              [_bar(D3, 59, timezone_verified=False, session_verified=False)])

    _label(snapshot, "labels_gold", D1, "setsmart_eod")
    _label(snapshot, "labels_gold", D2, "yahoo_chart")     # substituted source
    _label(snapshot, "labels_silver", D1, "yahoo_chart")

    # The daily close matches the last intraday bar of each day, so the clock corroborates.
    closes = {D1: 10.5, D2: 10.5, D3: 10.5}
    # prior on D2 sits below the previous close, so `prior` looks adjusted here and the
    # cash cross-check is exercised rather than declared unusable.
    _setsmart(snapshot, "N", closes, {D1: 9.5, D2: 9.0, D3: 10.0})
    _setsmart(snapshot, "Y", {D1: 9.5, D2: 9.5, D3: 8.0}, {})  # D3 jump nothing explains
    _write(snapshot, f"ca/symbol={SYMBOL}", pa.Table.from_pylist([
        {"symbol": SYMBOL, "ex_date_epoch": _epoch(D1), "ex_date_partition_only": D1,
         "amount": 0.5, "source": "yahoo_chart", "raw_file": "r.json", "raw_sha256": "0" * 64,
         "partition_timezone": "Asia/Bangkok"},
        {"symbol": SYMBOL, "ex_date_epoch": _epoch(D2), "ex_date_partition_only": D2,
         "amount": 0.5, "source": "yahoo_chart", "raw_file": "r.json", "raw_sha256": "0" * 64,
         "partition_timezone": "Asia/Bangkok"},
        {"symbol": SYMBOL, "ex_date_epoch": _epoch(date(2021, 1, 9)),
         "ex_date_partition_only": date(2021, 1, 9), "amount": 0.5, "source": "yahoo_chart",
         "raw_file": "r.json", "raw_sha256": "0" * 64, "partition_timezone": "Asia/Bangkok"},
    ], schema=CA_SCHEMA))
    (snapshot / "READY.json").write_text("{}", encoding="utf-8")

    config_path = tmp_path / "audit.yaml"
    config_path.write_text(yaml.safe_dump({
        "protocol_revision": "test-rev", "scope": "S1_CALIBRATION",
        "manifest_path": str(tmp_path / "manifest.json"), "snapshot": str(snapshot),
        "audit_train_start": D1, "audit_train_end": date(2021, 1, 9), "bounds_inclusive": True,
        "timezone": "Asia/Bangkok", "cutoff": "15:59:00",
        "session_schedule": {"core": [["10:00", "12:30"], ["14:30", "16:30"]],
                             "calls": [["09:55", "09:59"], ["14:00", "14:29"],
                                       ["16:31", "16:41"]]},
        "calendar_evidence": "setsmart_eod_raw", "close_corroboration": "setsmart_eod_raw",
        "intraday_symbols": [SYMBOL], "label_symbols": [SYMBOL],
        "label_sources": {"gold": "setsmart_eod", "silver": "yahoo_chart"},
        "check_ids": ["Q01"], "fail_fast_checks": ["Q01"], "output_root": str(tmp_path / "runs"),
    }), encoding="utf-8")
    cfg = load_config(config_path)
    plans = {purpose: plan_read(cfg, purpose)
             for purpose in ("STRUCTURE", "ORIGIN", "LABEL", "CA")}
    audit_state = AuditState(cfg=cfg, plans=plans, manifest={"inputs": []})
    scan_structure(audit_state)
    scan_calendar_evidence(audit_state)
    corroborate_clock(audit_state)
    return audit_state


def _issues(state: AuditState, code: str) -> list[dict]:
    return [row for row in state.ledgers["issues"] if row["reason_code"] == code]


def test_m1_13_exact_and_conflicting_duplicates_are_separated(state):
    """M1-13 · an exact repeat and a contradiction get different dispositions (S13)."""
    q04_keys_order_duplicates(state)
    assert _issues(state, "EXACT_DUPLICATE") and _issues(state, "CONFLICTING_DUPLICATE")


def test_m1_14_broken_ohlc_rows_are_caught(state):
    """M1-14 · a bar whose high is below its low never passes Q05."""
    result = q05_invariants(state)
    assert result.status == "FAIL"
    assert _issues(state, "OHLC_OR_VOLUME_INVARIANT")[0]["affected_rows"] == 1


def test_m1_12_unverified_timezone_blocks_the_day(state):
    """M1-12 · the schedule is never inferred; the day is BLOCKED_SESSION instead (S14)."""
    result = q03_timezone_session(state)
    assert result.status == "FAIL"
    assert (SYMBOL, D3) in state.blocked_days
    assert (SYMBOL, D1) in state.confirmed_days


def test_m1_11_and_m1_20_gaps_measured_against_the_session_and_blocked_days_never_pass(state):
    """M1-11 · nothing is invented and the midday break is not a gap. M1-20 · Q03 blocks flow."""
    q03_timezone_session(state)
    result = q06_coverage(state)
    rows = {row["trade_date"]: row for row in state.ledgers["coverage"]}
    assert rows[D1.isoformat()]["bars"] == 7            # nothing was invented
    # 10:00-12:30 is 151 minutes and 14:30-16:30 is 121; the break between them is excluded.
    assert rows[D1.isoformat()]["expected_core_minutes"] == 272
    assert 13 * 60 not in state.cfg.session_schedule.expected_minutes
    assert rows[D3.isoformat()]["status"] == "BLOCKED"
    assert result.blocked_by == ("Q03",)


def test_s26_evidence_confirms_a_day_and_names_what_fails(state):
    """S26 · schedule, independent calendar and closing price settle Q03, or say why not."""
    result = q03_timezone_session(state)
    assert (SYMBOL, D1) in state.confirmed_days       # every piece of evidence agreed
    clock = result.scope["source_clock"]["mt5"]
    assert clock["corroborated"] and clock["matched_days"] == clock["tested_days"] > 0
    assert result.scope["reason_counts"] == {"SESSION_FLAG_FALSE": 1}


def test_s26_a_close_that_disagrees_blocks_the_day(state):
    """S26 · if the last bar disagrees with the independent close, the clock is not settled."""
    state.daily_closes[(SYMBOL, D1)] = 99.0
    for facts in state.days.values():
        facts.close_match = None
    corroborate_clock(state)
    q03_timezone_session(state)
    assert (SYMBOL, D1) in state.blocked_days
    assert any(row["reason_code"] == "CLOSE_MISMATCH" for row in state.ledgers["issues"])


def test_m1_08_a_day_without_an_origin_is_named(state):
    """M1-08 · no bar at or before the cutoff means NO_VALID_ORIGIN, not a silent skip."""
    q03_timezone_session(state)
    result = q07_origin(state)
    rows = {row["trade_date"]: row for row in state.ledgers["origins"]}
    assert rows[D2.isoformat()]["status"] == "NO_VALID_ORIGIN"
    assert rows[D1.isoformat()]["origin_age_seconds"] == 0     # last bar ends at 15:59
    # No registry is wired into this fixture, so no threshold is applied at all.
    assert result.scope["staleness_threshold_seconds"] is None
    assert all(row["over_staleness_threshold"] is False for row in state.ledgers["origins"])


def test_m1_15_and_m1_16_label_source_and_common_dates(state):
    """M1-15 · a substituted source is flagged. M1-16 · A1/A3 dates are compared, not assumed."""
    scan_labels(state)
    q08_label_provenance(state)
    q09_common_dates(state)
    assert _issues(state, "UNEXPECTED_LABEL_SOURCE")
    common = state.ledgers["common_dates"][0]
    assert (common["gold_days"], common["silver_days"], common["common_days"]) == (2, 1, 1)
    assert common["gold_only"] == 1


def test_m1_17_18_19_28_corporate_actions_stay_unknown_without_evidence(state):
    """Q10 · off-calendar, mismatched and unexplained-ratio events never read as confirmed."""
    q03_timezone_session(state)
    q10_corporate_actions(state)
    ledger = {row["ex_date"]: row for row in state.ledgers["ca_ledger"]}
    assert {row["prior_semantics"] for row in ledger.values()} == {"ADJUSTED"}
    # D1 has no previous close to compare, but nothing contradicts the event either.
    assert ledger[D1.isoformat()]["cross_check"] == "NOT_AVAILABLE"
    assert ledger[D1.isoformat()]["verdict"] == "CONFIRMED"
    # D2: the adjustment implied by prior is 1.0 against a declared amount of 0.5.
    assert ledger[D2.isoformat()]["cross_check"] == "MISMATCH"
    assert ledger[D2.isoformat()]["verdict"] == "XD_UNKNOWN"
    assert "CROSS_CHECK_MISMATCH" in ledger[D2.isoformat()]["verdict_reason"]
    # 2021-01-09 is not a day the exchange traded in this fixture.
    assert ledger["2021-01-09"]["calendar_status"] == "NOT_A_TRADING_DAY"
    # The D3 ratio jump has no cash dividend behind it.
    assert any(row["trade_date"] == D3.isoformat() and row["verdict"] == "CA_UNKNOWN"
               for row in state.ledgers["ca_ratio_anomalies"])


def test_m1_34_a_dispositioned_day_is_recorded_but_is_not_an_open_blocker(state, tmp_path):
    """M1-34 · S27 · the check still fires; the owner has already decided what happens."""
    registry = tmp_path / "accepted.json"
    registry.write_text(json.dumps({
        "values": {},
        "no_prediction_dates": [{"status": "APPROVED", "symbol": SYMBOL,
                                 "trade_dates": [D3.isoformat()],
                                 "reason": "close mismatch"}],
    }), encoding="utf-8")
    state.cfg = replace(state.cfg, accepted=AcceptedValues.load(registry))

    result = q03_timezone_session(state)
    assert (SYMBOL, D3) in state.dispositioned_days
    assert (SYMBOL, D3) not in state.blocked_days
    assert result.status == "PASS"          # nothing is left unanswered
    assert any(row["disposition"] == "NO_PREDICTION" for row in state.ledgers["issues"])

    q06_coverage(state)
    q07_origin(state)
    rows = {row["trade_date"]: row for row in state.ledgers["coverage"]}
    assert rows[D3.isoformat()]["status"] == "NO_PREDICTION"
    origins = {row["trade_date"]: row for row in state.ledgers["origins"]}
    assert origins[D3.isoformat()]["status"] == "NO_PREDICTION"


def test_no_model_score_or_target_is_produced(state):
    """The audit reports data quality only (§3.5): no target, residual or score anywhere."""
    scan_labels(state)
    q03_timezone_session(state)
    for name in ("target", "y_true", "y_pred", "residual", "rmse", "mae", "score"):
        assert not any(name in key for ledger in state.ledgers.values()
                       for row in ledger for key in row)
