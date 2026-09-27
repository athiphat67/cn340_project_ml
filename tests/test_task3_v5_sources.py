"""Guards for the M2 data-source availability audit.

The audit decides which information families M2 is even allowed to test, so the
thing it must never get wrong is calling a normal SET session unavailable. A real
session has a lunch break; a naive largest-gap rule reads that 120-minute hole as
a feed outage and rejects every peer. These tests pin that behaviour.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from src.task3.versions5.pipeline.sources import audit_price_source
from tests.task3_v5_fixtures import minimal_config

BANGKOK = ZoneInfo("Asia/Bangkok")
CUTOFF = time(15, 59)
RULES = minimal_config(date(2021, 1, 4), date(2021, 1, 8))["data_quality"]


def _session_minutes() -> list[time]:
    """SET continuous session: 10:00-12:30 and 14:30-15:58, lunch break in between."""
    minutes = []
    for start, end in ((time(10, 0), time(12, 30)), (time(14, 30), time(15, 58))):
        clock = datetime.combine(date(2021, 1, 1), start)
        while clock.time() <= end:
            minutes.append(clock.time())
            clock += timedelta(minutes=1)
    return minutes


def _peer_parquet(tmp_path, days: list[date], *, extra: list[time] | None = None):
    rows = []
    for day in days:
        for index, minute in enumerate(_session_minutes() + (extra or [])):
            start = datetime.combine(day, minute, BANGKOK)
            price = 100.0 + index * 0.01
            rows.append({
                "trade_date": day, "bar_end": start + timedelta(minutes=1),
                "is_complete": True, "is_set_trading_window": True, "close": price,
                "volume": 1000.0, "tick_volume": 10.0, "spread": 50.0,
            })
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "peer.parquet"
    pq.write_table(pa.Table.from_pandas(pd.DataFrame(rows), preserve_index=False), path)
    return path


@pytest.fixture
def days() -> list[date]:
    return [date(2021, 1, 4), date(2021, 1, 5), date(2021, 1, 6)]


def test_lunch_break_is_not_an_outage(tmp_path, days):
    audit = audit_price_source(
        _peer_parquet(tmp_path, days), dates=days, cutoff=CUTOFF, rules=RULES
    )
    assert audit["pit_class_counts"] == {"OK": 3}
    assert audit["coverage_ratio"] == 1.0
    assert audit["missing_session_count"] == 0


def test_bars_after_the_cutoff_never_count(tmp_path, days):
    clean = audit_price_source(
        _peer_parquet(tmp_path / "a", days), dates=days, cutoff=CUTOFF, rules=RULES
    )
    poisoned = audit_price_source(
        _peer_parquet(tmp_path / "b", days, extra=[time(15, 59), time(16, 29)]),
        dates=days, cutoff=CUTOFF, rules=RULES,
    )
    assert poisoned["pit_class_counts"] == clean["pit_class_counts"]
    assert poisoned["origin_staleness_minutes"] == clean["origin_staleness_minutes"]


def test_partial_history_fails_coverage(tmp_path, days):
    audit = audit_price_source(
        _peer_parquet(tmp_path, days[1:]), dates=days, cutoff=CUTOFF, rules=RULES
    )
    assert audit["coverage_ratio"] == pytest.approx(2 / 3)
    assert audit["missing_sessions_head"] == ["2021-01-04"]
