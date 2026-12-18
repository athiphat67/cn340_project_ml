from src.live_fetcher.market_data.source_merge import (
    MEMBER_SOURCES, MERGED_SOURCE, latest_mt5_revisions, merge_by_trade_date,
)
from src.live_fetcher.prediction.input_snapshot import _accepted_sources


def bar(source, symbol, day, minute, *, session="morning", received="2026-12-11T09:00:00+00:00",
        revision="r1", close=100.0):
    start = f"{day}T10:{minute:02d}:00+07:00"
    return {"source": source, "symbol": symbol, "trade_date": day, "event_start": start,
            "received_at": received, "ingested_at": received, "revision_id": revision,
            "session": session, "fields": {"close": close}}


def test_mt5_day_wins_and_sources_never_mix_within_a_day():
    mt5 = [bar("pi_securities_mt5", "KBANK", "2026-11-13", m) for m in range(3)]
    yahoo = [bar("yahoo_chart_1m", "KBANK", day, m) for day in ("2026-11-13", "2026-11-17") for m in range(3)]
    merged = merge_by_trade_date(mt5, yahoo)
    by_day = {}
    for record in merged:
        by_day.setdefault(record["trade_date"], set()).add(record["source"])
    assert by_day == {"2026-11-13": {"pi_securities_mt5"}, "2026-11-17": {"yahoo_chart_1m"}}
    assert len(merged) == 6


def test_choice_is_per_symbol():
    mt5 = [bar("pi_securities_mt5", "KBANK", "2026-11-13", 0)]
    yahoo = [bar("yahoo_chart_1m", s, "2026-11-13", 0) for s in ("KBANK", "TISCO")]
    merged = merge_by_trade_date(mt5, yahoo)
    assert {(r["symbol"], r["source"]) for r in merged} == {
        ("KBANK", "pi_securities_mt5"), ("TISCO", "yahoo_chart_1m")}


def test_auction_only_mt5_day_does_not_hide_yahoo_regular_session():
    mt5 = [bar("pi_securities_mt5", "KBANK", "2026-11-17", 0, session="auction")]
    yahoo = [bar("yahoo_chart_1m", "KBANK", "2026-11-17", 0)]
    assert [r["source"] for r in merge_by_trade_date(mt5, yahoo)] == ["yahoo_chart_1m"]


def test_duplicate_mt5_imports_keep_only_latest_revision():
    old = bar("pi_securities_mt5", "ADVANC", "2026-11-13", 0, received="2026-11-13T09:00:00+00:00",
              revision="a", close=99.0)
    new = bar("pi_securities_mt5", "ADVANC", "2026-11-13", 0, received="2026-11-14T09:00:00+00:00",
              revision="b", close=100.0)
    assert latest_mt5_revisions([old, new, old]) == [new]


def test_snapshot_accepts_members_only_for_merged_contract():
    assert _accepted_sources(MERGED_SOURCE) == MEMBER_SOURCES
    assert _accepted_sources("yahoo_chart_1m") == frozenset({"yahoo_chart_1m"})
