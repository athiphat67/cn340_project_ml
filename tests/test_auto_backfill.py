from datetime import date, datetime

import pytest

from src.live_fetcher.operations import auto_backfill
from src.live_fetcher.prediction.prediction_schedule import THAI

SETTINGS = {"interval_seconds": 300, "external_lookback_days": 160, "bar_symbols": ["ADVANC", "KBANK"]}


@pytest.fixture(autouse=True)
def no_browser(monkeypatch):
    monkeypatch.setattr(auto_backfill, "refresh_xd_ledger", lambda now: {"skipped": "test"})


def test_one_failing_part_does_not_stop_the_other(monkeypatch):
    calls = []
    monkeypatch.setattr(auto_backfill, "refresh_bars",
                        lambda store, symbols, today: calls.append(("bars", tuple(symbols), today)) or {"rows": 3})
    def broken(*_):
        raise RuntimeError("yahoo down")
    monkeypatch.setattr(auto_backfill, "refresh_external", broken)
    status = auto_backfill.run_once(object(), now=datetime(2026, 12, 11, 9, 0, tzinfo=THAI), settings=SETTINGS)
    assert calls == [("bars", ("ADVANC", "KBANK"), date(2026, 12, 11))]
    assert status["state"] == "PARTIAL"
    assert status["parts"]["bars_1m"]["status"] == "PASS"
    assert status["parts"]["external_daily"]["status"] == "FAILED"
    assert "yahoo down" in status["parts"]["external_daily"]["error"]


def test_concurrent_run_returns_current_status_without_refetching(monkeypatch):
    monkeypatch.setattr(auto_backfill, "refresh_bars", lambda *_: (_ for _ in ()).throw(AssertionError("refetch")))
    auto_backfill._lock.acquire()
    try:
        assert auto_backfill.run_once(object(), settings=SETTINGS) == auto_backfill.STATUS
    finally:
        auto_backfill._lock.release()


def test_refresh_starts_at_oldest_latest_stored_day(monkeypatch):
    latest = {"ADVANC": date(2026, 12, 9), "KBANK": date(2026, 12, 8)}
    monkeypatch.setattr(auto_backfill, "_latest_date", lambda store, table, column, symbol, source=None: latest[symbol])
    seen = {}
    import src.data_ingestion.intraday_1m.collector as collector
    def fake_collect(download, *, end_date, raw_root, symbols, start_date):
        seen.update(start=start_date, symbols=symbols)
        raise RuntimeError("stop after window check")
    monkeypatch.setattr(collector, "collect", fake_collect)
    try:
        auto_backfill.refresh_bars(object(), ["ADVANC", "KBANK"], date(2026, 12, 11))
    except RuntimeError:
        pass
    assert seen == {"start": date(2026, 12, 8), "symbols": ("ADVANC", "KBANK")}


def test_external_daily_is_not_refetched_within_min_interval(monkeypatch):
    calls = []
    monkeypatch.setattr(auto_backfill, "refresh_bars", lambda *_: {"rows": 0})
    monkeypatch.setattr(auto_backfill, "refresh_external", lambda *_: calls.append(1) or {"rows": 1})
    monkeypatch.setitem(auto_backfill.STATUS, "external_refreshed_at", None)
    settings = {**SETTINGS, "external_min_interval_seconds": 3600}
    auto_backfill.run_once(object(), settings=settings)
    second = auto_backfill.run_once(object(), settings=settings)
    assert calls == [1]
    assert second["parts"]["external_daily"]["skipped"] == "refreshed_recently"


def at(day, hour, minute):
    return datetime(2026, 12, day, hour, minute, tzinfo=THAI)


@pytest.mark.parametrize("last, now, due", [
    (None, at(15, 9, 0), True),
    (at(15, 3, 50), at(15, 4, 20), False),   # New York has closed but the scheduled time has not come
    (at(15, 3, 50), at(15, 4, 31), True),    # last night's US close
    (at(15, 4, 31), at(15, 7, 31), True),    # Tokyo open
    (at(15, 7, 31), at(15, 8, 51), True),    # Hong Kong open
    (at(15, 8, 51), at(15, 9, 5), False),
    (at(15, 9, 11), at(15, 12, 50), False),
    (at(14, 23, 0), at(15, 4, 31), True),
])
def test_overseas_history_follows_market_opens_and_closes(monkeypatch, last, now, due):
    monkeypatch.setitem(auto_backfill.STATUS, "external_refreshed_at", last and last.isoformat())
    assert auto_backfill.external_due(now, auto_backfill.DEFAULTS) is due


def test_configured_refresh_times_are_valid():
    assert auto_backfill.load_settings()["external_refresh_times"] == auto_backfill.DEFAULTS["external_refresh_times"]


@pytest.fixture
def click(monkeypatch):
    monkeypatch.setitem(auto_backfill.STATUS, "bars_refreshed_at", None)
    monkeypatch.setitem(auto_backfill.STATUS, "external_refreshed_at", at(14, 12, 40).isoformat())
    return lambda now=at(14, 12, 50): auto_backfill.refresh_yahoo_now(store=object(), now=now, settings=SETTINGS)


def test_click_fetches_bars_once_a_minute(monkeypatch, click):
    calls = []
    monkeypatch.setattr(auto_backfill, "refresh_bars", lambda *a: calls.append(a) or {"rows": 1})
    assert click() == {"bars_1m": {"rows": 1}}
    assert click() == {"bars_1m": {"skipped": "refreshed_recently"}}
    assert len(calls) == 1


def test_click_failure_or_slow_yahoo_never_stops_the_prediction(monkeypatch, click):
    from threading import Event
    release = Event()
    monkeypatch.setattr(auto_backfill, "CLICK_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(auto_backfill, "refresh_bars", lambda *a: release.wait(5) and {"rows": 1})
    assert click() == {"skipped": "still_refreshing"}
    release.set()
    auto_backfill._click_pool.submit(lambda: None).result(timeout=5)
    monkeypatch.setattr(auto_backfill, "CLICK_TIMEOUT_SECONDS", 5)
    monkeypatch.setitem(auto_backfill.STATUS, "bars_refreshed_at", None)
    monkeypatch.setattr(auto_backfill, "refresh_bars", lambda *a: (_ for _ in ()).throw(OSError("yahoo down")))
    assert "yahoo down" in click()["error"]


def test_click_on_a_holiday_fetches_nothing(monkeypatch, click):
    monkeypatch.setattr(auto_backfill, "refresh_bars", lambda *a: (_ for _ in ()).throw(AssertionError("fetched")))
    assert click(at(12, 10, 0)) == {"skipped": "not_a_trading_day"}
