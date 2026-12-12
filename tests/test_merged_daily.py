from src.live_fetcher.operations.local_fallback import (
    MERGED_DAILY_KIND, MERGED_DAILY_SOURCE, derive_merged_daily,
)


def bar(source, day, hhmm, close, volume, *, session="morning", symbol="KBANK"):
    start = f"{day}T{hhmm}:00+07:00"
    hh, mm = map(int, hhmm.split(":"))
    end = f"{day}T{hh + (mm + 1) // 60:02d}:{(mm + 1) % 60:02d}:00+07:00"
    stamp = f"{day}T10:00:00+00:00"
    return {"kind": "bars", "source": source, "symbol": symbol, "trade_date": day, "session": session,
            "event_start": start, "event_end": end, "received_at": stamp, "ingested_at": stamp,
            "revision_id": f"{source}:{day}:{hhmm}", "content_hash": f"{day}{hhmm}", "is_imputed": False,
            "fields": {"open": close, "high": close + 1, "low": close - 1, "close": close, "volume": volume}}


def d1(day, *, close, volume, open_=100.0, high=103.0, low=99.0):
    return {"symbol": "KBANK", "trade_date": day, "open": open_, "high": high, "low": low,
            "close": close, "real_volume": volume, "received_at_utc": f"{day}T10:00:00+00:00"}


def by_day(rows):
    return {row["trade_date"]: row for row in rows}


def test_each_origin_is_labelled_and_crosscheck_rules_hold():
    mt5_ok = [bar("pi_securities_mt5", "2026-11-13", "10:00", 100, 5),
              bar("pi_securities_mt5", "2026-11-13", "16:36", 102, 7, session="auction")]
    mt5_bad = [bar("pi_securities_mt5", "2026-11-14", "10:00", 100, 5)]
    mt5_no_d1 = [bar("pi_securities_mt5", "2026-11-16", "10:00", 100, 5),
                 bar("pi_securities_mt5", "2026-11-16", "16:36", 101, 2, session="auction")]
    yahoo = [bar("yahoo_chart_1m", "2026-11-17", "10:00", 100, 5),
             bar("yahoo_chart_1m", "2026-11-17", "16:29", 104, 3, session="afternoon"),
             bar("yahoo_chart_1m", "2026-11-17", "16:36", 999, 9, session="auction")]
    rows = derive_merged_daily(mt5_ok + mt5_bad + mt5_no_d1 + yahoo, [
        d1("2026-11-13", close=102.0, volume=12, high=103.0, low=99.0),
        d1("2026-11-14", close=999.0, volume=5)])
    days = by_day(rows)
    assert set(days) == {"2026-11-13", "2026-11-16", "2026-11-17"}  # D1 mismatch stays excluded
    assert all(r["source"] == MERGED_DAILY_SOURCE and r["reference_kind"] == MERGED_DAILY_KIND for r in rows)
    assert days["2026-11-16"]["revision_id"].startswith("mt5-1m-derived-no-d1:")
    assert days["2026-11-16"]["fields"]["close"] == 101
    assert days["2026-11-17"]["revision_id"].startswith("yahoo-1m-derived:")
    # Yahoo days use regular sessions only.
    assert days["2026-11-17"]["fields"]["close"] == 104 and days["2026-11-17"]["fields"]["volume"] == 8
