from datetime import date, datetime, timedelta
import json

import pytest

from src.live_fetcher.market_data import set_xd_ledger as xd
from src.live_fetcher.operations import auto_backfill
from src.live_fetcher.operations.local_fallback import LocalProvider

THAI = xd.THAI
CHECKED = datetime(2026, 12, 12, 8, 0, tzinfo=THAI)


def check(at=CHECKED, events=(("ADVANC", "2026-08-19", 8.69), ("KBANK", "2026-12-15", 2.0))):
    return {"version": 1, "source": "SET_RIGHTS_BENEFITS", "symbols": ["ADVANC", "KBANK"],
            "checked_at": at.isoformat(),
            "events": [{"symbol": s, "xd_date": d, "dividend_thb": v} for s, d, v in events]}


def ledger(tmp_path, *checks):
    path = tmp_path / "checks.jsonl"
    path.write_text("".join(json.dumps(item) + "\n" for item in checks))
    return path


def test_page_items_keep_cash_dividends_and_ignore_meetings():
    items = ["19 Aug 2026\nXD\nCash Dividend\n8.69 Baht", "27 Feb 2026\nXM\nAgenda\n-",
             "1 Feb 2026\nXD\nCash Dividend\n1,027.41 Baht"]
    assert xd.parse_items(items) == [{"xd_date": "2026-08-19", "dividend_thb": 8.69},
                                     {"xd_date": "2026-02-01", "dividend_thb": 1027.41}]


@pytest.mark.parametrize("items", [[], ["27 Feb 2026\nXM\nAgenda\n-"], ["19 Aug 2026\nXD\nStock Dividend\n10 : 1"],
                                   ["19 Aug 2026\nXD\nCash Dividend\n-"]])
def test_unclear_page_rejects_the_whole_check(items):
    with pytest.raises(ValueError):
        xd.parse_items(items)


def test_check_is_appended_once_per_day(tmp_path):
    path, calls = tmp_path / "x/checks.jsonl", []
    def reader(at):
        return lambda: calls.append(at) or check(at)
    xd.refresh(CHECKED, path=path, reader=reader(CHECKED))
    assert xd.refresh(CHECKED + timedelta(hours=3), path=path, reader=reader(CHECKED))["skipped"] == "checked_today"
    first = path.read_text()
    xd.refresh(CHECKED + timedelta(days=1), path=path, reader=reader(CHECKED + timedelta(days=1)))
    assert len(calls) == 2 and path.read_text().startswith(first)


def test_check_covers_past_targets_and_seven_days_ahead(tmp_path):
    path = ledger(tmp_path, check())
    def kinds(target, received=CHECKED + timedelta(days=10)):
        return [(r["symbol"], r["reference_kind"]) for r in
                xd.records(("KBANK",), (target - timedelta(days=31), target), received, path=path)]
    complete, dividend = ("KBANK", "xd_ledger_complete"), ("KBANK", "xd_dividend")
    assert kinds(date(2026, 12, 9)) == [complete]
    assert kinds(date(2026, 12, 15)) == kinds(date(2026, 12, 19)) == [complete, dividend]
    assert kinds(date(2026, 12, 20)) == []
    assert kinds(date(2026, 12, 9), CHECKED - timedelta(minutes=1)) == []


def test_latest_check_replaces_the_dividend_list(tmp_path):
    later = check(CHECKED + timedelta(days=1), (("ADVANC", "2026-08-19", 8.69), ("KBANK", "2026-12-16", 3.0)))
    path = ledger(tmp_path, check(), later)
    rows = xd.records(("KBANK",), (date(2026, 12, 1), date(2026, 12, 16)), CHECKED + timedelta(days=2), path=path)
    assert [(r["trade_date"], r["fields"]) for r in rows if r["reference_kind"] == "xd_dividend"] == [
        ("2026-12-16", {"dividend_thb": 3.0})]


def test_damaged_lines_are_ignored(tmp_path):
    path = ledger(tmp_path, check(), {"version": 2})
    path.write_text(path.read_text() + '{"version": 1, "sou')
    assert len(xd.load_checks(path)) == 1


def test_provider_prefers_the_page_check_and_falls_back_to_the_document(tmp_path, monkeypatch):
    provider = object.__new__(LocalProvider)
    span = (date(2026, 11, 9), date(2026, 11, 10))
    received = datetime(2026, 12, 12, 9, tzinfo=THAI)
    def read():
        return provider.read_daily_references(("ADVANC",), span, received, source="local_xd_evidence")
    monkeypatch.setattr(xd, "LEDGER_PATH", ledger(tmp_path, check()))
    assert read().provenance == "set-rights-benefits:daily-check"
    monkeypatch.setattr(xd, "LEDGER_PATH", tmp_path / "missing.jsonl")
    fallback = read()
    assert fallback.provenance.startswith("local-settrade-x-calendar") and len(fallback.records) == 1


def test_failed_page_is_not_reopened_before_the_retry_delay(monkeypatch):
    calls = []
    def broken(now):
        calls.append(now)
        raise RuntimeError("blocked")
    monkeypatch.setattr(xd, "refresh", broken)
    monkeypatch.setitem(auto_backfill.STATUS, "xd_failed_at", None)
    for minutes in (0, 5, 31):
        with pytest.raises(RuntimeError):
            auto_backfill.refresh_xd_ledger(CHECKED + timedelta(minutes=minutes))
    assert len(calls) == 2
