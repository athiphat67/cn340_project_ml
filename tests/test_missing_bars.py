from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.live_fetcher.market_data.contracts import SnapshotRecord
from src.live_fetcher.prediction.input_snapshot import SnapshotError
from src.live_fetcher.prediction.missing_bars import prepare_session_bars, session_bounds

TZ = ZoneInfo("Asia/Bangkok")
START = datetime(2026, 11, 9, 10, 0, tzinfo=TZ)


def bar(minute, close=100, received=None, session="morning"):
    start = START + timedelta(minutes=minute)
    return SnapshotRecord(kind="bars", data_kind="provider_1m_bar", symbol="ADVANC",
        provider_symbol="ADVANC.BK", source="yahoo", interval="1m", trade_date="2026-11-09",
        event_start=start, event_end=start + timedelta(minutes=1),
        received_at=received or start + timedelta(minutes=1),
        ingested_at=received or start + timedelta(minutes=1), timestamp_convention="bar_open",
        price_basis="raw", fields=tuple((k, close if k != "volume" else 10) for k in
            ("open", "high", "low", "close", "volume")), units=(), content_hash="a" * 64,
        revision_id=str(minute), revision_no=0, complete=True, session=session, quality="healthy")


def prepare(records, **overrides):
    args = dict(symbol="ADVANC", source="yahoo", session="morning", start=START,
                end=START + timedelta(minutes=5), event_cutoff=START + timedelta(minutes=4),
                receipt_cutoff=START + timedelta(minutes=4))
    args.update(overrides)
    return prepare_session_bars(records, **args)


def test_fill_preserves_origin_and_respects_cutoffs():
    first = bar(0)
    late = bar(2, close=200, received=START + timedelta(minutes=5))
    result = prepare([first, late, bar(4)])
    assert len(result) == 4
    assert [r.imputed for r in result] == [False, True, True, True]
    assert (result[1].open, result[1].high, result[1].low, result[1].close, result[1].volume) == (100, 100, 100, 100, 0)
    assert result[1].origin is first


def test_leading_gaps_and_other_sessions_not_filled():
    result = prepare([bar(1), bar(0, session="afternoon")])
    assert result[0].start == START + timedelta(minutes=1)
    assert not result[0].imputed


def test_reject_duplicate_and_cross_day_session():
    with pytest.raises(SnapshotError, match="duplicate"):
        prepare([bar(0), bar(0)])
    with pytest.raises(SnapshotError, match="bounds"):
        prepare([], end=START + timedelta(days=1, minutes=1))


def test_reference_grid_tracks_historical_afternoon_session():
    assert session_bounds(datetime(2024, 3, 22).date(), "afternoon") == (time(14, 30), time(16, 30))
    assert session_bounds(datetime(2024, 3, 25).date(), "afternoon") == (time(14), time(16, 30))
