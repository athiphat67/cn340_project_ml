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
