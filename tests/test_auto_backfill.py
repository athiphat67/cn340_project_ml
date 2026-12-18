from datetime import date, datetime

import pytest

from src.live_fetcher.operations import auto_backfill
from src.live_fetcher.prediction.prediction_schedule import THAI

SETTINGS = {"interval_seconds": 300, "external_lookback_days": 160, "bar_symbols": ["ADVANC", "KBANK"]}


@pytest.fixture(autouse=True)
def no_browser(monkeypatch, tmp_path):
    monkeypatch.setattr(auto_backfill, "refresh_xd_ledger", lambda now: {"skipped": "test"})
    monkeypatch.setattr(auto_backfill, "refresh_set_web", lambda *a, **k: {"skipped": "test"})
    monkeypatch.setattr(auto_backfill, "check_yahoo", lambda *a, **k: {"skipped": "test"})
    monkeypatch.setattr(auto_backfill, "AUTO_DIR", tmp_path / "auto_backfill")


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


def _fake_run(monkeypatch, appended):
    """refresh_bars with a fake Yahoo download that writes one raw and one csv folder."""
    import src.data_ingestion.intraday_1m.collector as collector
    import src.data_ingestion.intraday_1m.supabase_import as importer
    monkeypatch.setattr(auto_backfill, "_latest_date", lambda *a, **k: date(2026, 12, 11))
    def fake_collect(download, *, end_date, raw_root, symbols, start_date):
        raw = raw_root / "run1"
        raw.mkdir(parents=True)
        (raw / "manifest.json").write_text("{}")
        return [], {"manifest": {"run_id": "run1", "raw_run_dir": str(raw), "requested_start": "2026-12-11"}}
    monkeypatch.setattr(collector, "collect", fake_collect)
    monkeypatch.setattr(collector, "write_outputs",
                        lambda rows, result, csv_dir, charts: csv_dir.mkdir(parents=True))
    monkeypatch.setattr(importer, "prepare_import", lambda manifest, csv_dir: ([{"row": 1}], None))
    monkeypatch.setattr(importer, "import_to_supabase", lambda rows, storage: appended)
    return auto_backfill.refresh_bars(object(), ["ADVANC"], date(2026, 12, 11))


def test_a_run_that_appends_nothing_keeps_no_files(monkeypatch):
    result = _fake_run(monkeypatch, appended=0)
    assert result["kept_files"] is False
    assert not (auto_backfill.AUTO_DIR / "raw" / "run1").exists()
    assert not (auto_backfill.AUTO_DIR / "csv" / "run1").exists()


def test_a_run_with_new_rows_keeps_its_files(monkeypatch):
    result = _fake_run(monkeypatch, appended=5)
    assert result["kept_files"] is True
    assert (auto_backfill.AUTO_DIR / "raw" / "run1" / "manifest.json").exists()
    assert (auto_backfill.AUTO_DIR / "csv" / "run1").is_dir()


def test_prune_removes_only_folders_older_than_keep_days(tmp_path):
    import os
    root = tmp_path / "auto"
    now = datetime(2026, 12, 15, 12, 0, tzinfo=THAI)
    old = now.timestamp() - 4 * 86400
    folders = {name: root / name for name in ("raw/old", "raw/new", "csv/old", "external/old", "legacy_run")}
    for path in folders.values():
        path.mkdir(parents=True)
    for name in ("raw/old", "csv/old", "external/old", "legacy_run"):
        os.utime(folders[name], (old, old))
    (root / "note.txt").write_text("not a run folder")
    assert auto_backfill.prune_raw(now, 3, root) == 4
    assert folders["raw/new"].exists() and (root / "note.txt").exists()
    assert all((root / name).is_dir() for name in ("raw", "csv", "external"))
    assert auto_backfill.prune_raw(now, 3, tmp_path / "missing") == 0


def test_run_once_prunes_old_files(monkeypatch):
    monkeypatch.setattr(auto_backfill, "refresh_bars", lambda *_: {"rows": 0})
    monkeypatch.setattr(auto_backfill, "refresh_external", lambda *_: {"rows": 0})
    monkeypatch.setattr(auto_backfill, "warm_mt5_cache", lambda store: {})
    status = auto_backfill.run_once(object(), now=datetime(2026, 12, 11, 9, 0, tzinfo=THAI), settings=SETTINGS)
    assert status["parts"]["prune_raw"] == {"status": "PASS", "removed": 0}
