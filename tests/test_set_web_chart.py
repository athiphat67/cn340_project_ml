from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from src.live_fetcher.market_data import set_web_chart as sw
from src.live_fetcher.market_data.source_merge import merge_by_trade_date
from src.live_fetcher.operations import activity, auto_backfill

THAI = ZoneInfo("Asia/Bangkok")
DAY = date(2026, 12, 14)


def at(hh, mm):
    return datetime(2026, 12, 14, hh, mm, tzinfo=THAI)


def chart(points):
    """SET-like payload: one entry per minute, price/volume null when nothing traded."""
    return {"prior": 328, "quotations": [
        {"datetime": stamp.isoformat(), "localDatetime": stamp.replace(tzinfo=None).isoformat(),
         "price": price, "volume": volume} for stamp, price, volume in points]}


def yahoo_rows(n=30, start=(10, 0), close=lambda i: 100 + (i % 3) * 0.5):
    first = at(*start)
    return [{"timestamp": (first + timedelta(minutes=i)).isoformat(), "close": close(i), "volume": 1000.0}
            for i in range(n)]


class FakeStore:
    def __init__(self, yahoo):
        self.yahoo, self.appended = yahoo, []

    def provider_bar_rows(self, symbol, *, trade_date=None, limit=500, source="yahoo_chart_1m"):
        return self.yahoo

    def append_provider_bars(self, rows):
        self.appended.extend(rows)
        return len(rows)


def reader_for(payloads, fetched_at):
    return lambda symbols: {"fetched_at": fetched_at.isoformat(), "charts": payloads}


def test_parse_keeps_priced_minutes_and_counts_null_volume_as_zero():
    points = sw.parse_points(chart([(at(9, 59), 328, 65100), (at(10, 0), 327, 88100), (at(10, 1), 327, None),
                                    (at(16, 59), None, None)]), DAY)
    assert points == [(at(9, 59), 328.0, 65100.0), (at(10, 0), 327.0, 88100.0), (at(10, 1), 327.0, 0.0)]


def test_rows_are_flat_closed_regular_session_bars():
    points = [(at(9, 59), 328.0, 65100.0), (at(10, 0), 327.0, 88100.0), (at(12, 29), 331.0, 0.0),
              (at(12, 30), 331.0, 0.0), (at(14, 17), 333.0, 600.0)]
    rows = sw.to_rows(points, "ADVANC", at(14, 17) + timedelta(seconds=20))
    assert [r["timestamp"][11:16] for r in rows] == ["10:00", "12:29"]  # pre-open, break and open minute dropped
    first = rows[0]
    assert (first["open"], first["high"], first["low"], first["close"], first["volume"]) == (327, 327, 327, 327, 88100)
    assert first["source"] == sw.SOURCE and first["source_symbol"] == "ADVANC" and first["bar_end"][11:16] == "10:01"


def test_check_passes_tick_differences_and_float32_yahoo_prices():
    yahoo = {datetime.fromisoformat(r["timestamp"]): r for r in yahoo_rows(close=lambda i: 42.9000015)}
    points = [(stamp, 42.9 if i % 3 else 42.95, 1000.0) for i, stamp in enumerate(sorted(yahoo))]
    verdict = sw.check(points, yahoo)
    assert verdict["status"] == "PASS" and verdict["close_match"] > 0.6 and verdict["close_near"] == 1


def test_check_rejects_other_price_or_volume_scale():
    yahoo = {datetime.fromisoformat(r["timestamp"]): r for r in yahoo_rows()}
    wrong_price = [(stamp, row["close"] * 1.1, 1000.0) for stamp, row in yahoo.items()]
    wrong_volume = [(stamp, row["close"], 100000.0) for stamp, row in yahoo.items()]
    assert sw.check(wrong_price, yahoo)["reason"] == "closes_do_not_match_yahoo"
    assert sw.check(wrong_volume, yahoo)["reason"] == "volume_scale_mismatch"
    assert sw.check(wrong_price[:5], yahoo)["status"] == "PASS"  # too little overlap to judge


def test_refresh_appends_checked_rows_and_isolates_bad_symbols():
    yahoo = yahoo_rows()
    good = chart([(datetime.fromisoformat(r["timestamp"]), r["close"], 1000) for r in yahoo]
                 + [(at(10, 30), 101, 500), (at(10, 31), 101, 700)])
    bad = chart([(datetime.fromisoformat(r["timestamp"]), r["close"] * 2, 1000) for r in yahoo])
    store = FakeStore(yahoo)
    result = sw.refresh(store, ["ADVANC", "KBANK", "BBL"], DAY,
                        reader=reader_for({"ADVANC": good, "KBANK": bad, "BBL": {"error": 403}},
                                          at(10, 31) + timedelta(seconds=30)))
    assert result["status"] == "PARTIAL"
    assert result["symbols"]["ADVANC"]["status"] == "PASS" and result["symbols"]["ADVANC"]["rows"] == 31
    assert result["symbols"]["KBANK"]["status"] == "REJECTED"
    assert result["symbols"]["BBL"]["status"] == "FAILED"
    assert {r["symbol"] for r in store.appended} == {"ADVANC"}  # 10:31 had not closed at 10:31:30


def merged_record(source, hh, mm, symbol="ADVANC"):
    return {"symbol": symbol, "trade_date": DAY.isoformat(), "source": source, "event_start": at(hh, mm).isoformat()}


def test_merge_uses_set_web_only_after_the_last_yahoo_bar_and_after_settrade():
    yahoo = [merged_record("yahoo_chart_1m", 12, m) for m in range(20)]
    settrade = [merged_record("settrade_open_api_1m", 12, 25)]
    set_web = [merged_record(sw.SOURCE, 12, m) for m in range(15, 30)]
    merged = merge_by_trade_date([], yahoo, settrade, set_web)
    sources = {r["event_start"][11:16]: r["source"] for r in merged}
    assert sources["12:19"] == "yahoo_chart_1m"
    assert sources["12:20"] == sw.SOURCE and sources["12:29"] == sw.SOURCE
    assert sources["12:25"] == "settrade_open_api_1m"
    assert len(merged) == 30


def test_backfill_runs_set_web_only_in_trading_hours():
    store = FakeStore([])
    reader = reader_for({"ADVANC": chart([(at(10, 0), 327, 100)])}, at(10, 2))
    assert auto_backfill.refresh_set_web(store, ["ADVANC"], at(9, 30), reader=reader)["skipped"] == "outside_trading_hours"
    assert auto_backfill.refresh_set_web(store, ["ADVANC"], datetime(2026, 12, 13, 11, 0, tzinfo=THAI),
                                         reader=reader)["skipped"] == "not_a_trading_day"
    result = auto_backfill.refresh_set_web(store, ["ADVANC"], at(10, 2), reader=reader)
    assert result["set_web_status"] == "PASS" and result["appended"] == 1 and result["last_bar"][11:16] == "10:00"


def test_activity_text_for_set_web():
    assert activity.describe_set_web({"appended": 3, "last_bar": "2026-12-14T12:29:00+07:00",
                                      "symbols": {"ADVANC": {"status": "PASS"}}}) == ("SET web: 3 new bars, up to 12:29", "info")
    text, level = activity.describe_set_web({"appended": 0, "symbols": {"KBANK": {"status": "REJECTED"}}})
    assert level == "warn" and "KBANK" in text
    assert activity.describe_set_web({"error": "RuntimeError: x"})[1] == "warn"


class TwoSourceStore:
    def __init__(self, yahoo, set_web):
        self.rows = {"yahoo_chart_1m": yahoo, sw.SOURCE: set_web}

    def provider_bar_rows(self, symbol, *, trade_date=None, limit=500, source="yahoo_chart_1m"):
        return self.rows[source]


def bars(minutes, close=100.0, volume=1000.0):
    return [{"timestamp": at(10, m).isoformat(), "close": close, "volume": volume} for m in minutes]


def test_daily_check_reports_agreement_and_warns_without_blocking():
    good = TwoSourceStore(bars(range(30)), bars(range(30)))
    item = sw.daily_check(good, ["ADVANC"], DAY)["symbols"]["ADVANC"]
    assert item["status"] == "OK" and item["close_match"] == 1 and item["volume_ratio"] == 1
    gappy = TwoSourceStore(bars(range(0, 30, 2), volume=1000.0), bars(range(30)))  # Yahoo lacks half the minutes
    item = sw.daily_check(gappy, ["ADVANC"], DAY)["symbols"]["ADVANC"]
    assert item["status"] == "WARN" and set(item["warnings"]) == {"volume_differs", "yahoo_missing_minutes"}
    assert item["missing_minutes"] == 15
    off = TwoSourceStore(bars(range(30), close=110.0), bars(range(30)))
    assert sw.daily_check(off, ["ADVANC"], DAY)["symbols"]["ADVANC"]["warnings"] == ["closes_differ"]
    empty = TwoSourceStore(bars(range(30)), [])
    assert sw.daily_check(empty, ["ADVANC"], DAY)["symbols"]["ADVANC"]["status"] == "NO_DATA"


def test_backfill_checks_yahoo_once_after_the_close(tmp_path):
    store = TwoSourceStore(bars(range(30)), bars(range(30)))
    assert auto_backfill.check_yahoo(store, ["ADVANC"], at(16, 50), directory=tmp_path)["skipped"] == "not_after_close"
    result = auto_backfill.check_yahoo(store, ["ADVANC"], at(17, 20), directory=tmp_path)
    assert result["ok"] == 1 and result["warnings"] == {} and (tmp_path / "2026-12-14.json").is_file()
    assert auto_backfill.check_yahoo(store, ["ADVANC"], at(17, 25), directory=tmp_path)["skipped"] == "checked_today"
