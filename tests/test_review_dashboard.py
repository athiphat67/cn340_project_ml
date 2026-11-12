from api import review


def test_published_stock_symbols_match_local_pi_chart_allowlist():
    import re
    from pathlib import Path

    from src.live_fetcher import LOCAL_PI_CHART_SYMBOLS

    source = (Path(__file__).parents[1] / "public/dashboard/deploy_config.js").read_text(encoding="utf-8")
    match = re.search(r"reviewSymbols\s*=\s*\[([^]]*)\]", source)
    assert match is not None
    published = tuple(re.findall(r"'([A-Z]+)'", match.group(1)))
    assert published == LOCAL_PI_CHART_SYMBOLS


def test_review_requires_bounded_past_date_range(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)

    class Storage:
        def local_first_review(self, start, through):
            assert (start, through) == ("2026-11-09", "2026-11-12")
            return {"runs": [], "attempts": [], "selection_events": [], "outcomes": []}

    status, body = review.read_review({"from": ["2026-11-09"], "through": ["2026-11-12"]}, Storage())
    assert status == 200
    assert body["history"] == []
    assert body["dashboard"]["overview"]["coverage"]["total"] == 0
    assert body["coverage"] == {"at_deadline": {"target_slots": 0, "selected": 0,
        "with_actual": 0, "pending": 0, "unselected": 0, "excluded_retrospective": 0},
        "current_flexible": {"target_slots": 0, "selected": 0, "with_actual": 0,
        "pending": 0, "unselected": 0, "excluded_retrospective": 0},
        "retrospective": {"target_slots": 0, "selected": 0, "with_actual": 0,
        "pending": 0, "unselected": 0, "excluded_retrospective": 0}}


def test_review_xlsx_export_uses_the_read_only_bounded_projection(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)

    class Storage:
        def local_first_review(self, start, through):
            assert (start, through) == ("2026-11-09", "2026-11-12")
            return {"runs": [], "attempts": [], "selection_events": [], "outcomes": []}

    status, workbook = review.export_review({"from": ["2026-11-09"], "through": ["2026-11-12"]}, Storage())
    assert status == 200
    assert workbook.startswith(b"PK")


def test_review_rejects_invalid_or_future_ranges(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    from datetime import datetime as RealDateTime
    from zoneinfo import ZoneInfo

    class FrozenDateTime(RealDateTime):
        @classmethod
        def now(cls, tz=None):
            return RealDateTime(2026, 11, 13, tzinfo=ZoneInfo("Asia/Bangkok")).astimezone(tz)

    monkeypatch.setattr(review, "datetime", FrozenDateTime)

    class Storage:
        def local_first_review(self, *_):
            raise AssertionError("must validate before reading")

    for params in ({"from": ["2026-11-14"], "through": ["2026-11-14"]},
                   {"from": ["2026-11-12"], "through": ["2026-11-09"]},
                   {"from": ["2026-11-09"]}):
        status, _ = review.read_review(params, Storage())
        assert status == 400


def test_candidate_history_preserves_selection_time_and_latest_final_actual(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setattr(review, "summarize_payload", lambda _: {"metrics": [], "coverage": {}, "dashboard": {}})
    event = {"selection_event_id": "event-1", "revision_no": 2, "trade_date": "2026-11-12",
        "round": "morning", "task": "task3", "symbol": "ADVANC", "attempt_id": "attempt-1",
        "candidate_at": "2026-11-12T02:00:00+00:00", "recorded_at": "2026-11-12T02:01:00+00:00"}
    data = {"runs": [{"run_id": "run-1", "mode": "PREVIEW"}],
        "attempts": [{"attempt_id": "attempt-1", "run_id": "run-1", "slot": {"release_id": "release-1"},
            "status": "SAVED", "result": {"output": {"predicted_close": 350}}}],
        "selection_events": [event], "outcomes": [
            {"outcome_id": "provisional", "trade_date": "2026-11-12", "round": "morning", "task": "task3",
                "symbol": "ADVANC", "created_at": "2026-11-12T03:00:00+00:00", "status": "PRELIMINARY",
                "outcome": {"actual_value": 340, "provenance": {"finality": "provisional"}}},
            {"outcome_id": "final", "trade_date": "2026-11-12", "round": "morning", "task": "task3",
                "symbol": "ADVANC", "created_at": "2026-11-12T04:00:00+00:00", "status": "READY",
                "outcome": {"actual_value": 341, "provenance": {"finality": "final", "source": "set_web_daily"}}}]}

    class Storage:
        def local_first_review(self, *_):
            return data

    status, body = review.read_review({"from": ["2026-11-12"], "through": ["2026-11-12"]}, Storage())
    assert status == 200
    row = body["history"][0]
    assert row["candidate_at"] == event["candidate_at"]
    assert row["recorded_at"] == event["recorded_at"]
    assert (row["actual"], row["actual_finality"], row["actual_source"]) == (341, "final", "set_web_daily")


def test_market_chart_uses_latest_local_revision_and_bounds_result(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    rows = [{"timestamp": f"2026-11-12T10:{minute:02}:00+00:00", "close": minute,
             "received_at": "2026-11-12T11:00:00+00:00"} for minute in range(4)]

    class Storage:
        def local_first_market_bars(self, day, symbol, interval):
            assert (day, symbol, interval) == ("2026-11-12", "ADVANC", "1m")
            return rows

    status, body = review.read_review({"market_date": ["2026-11-12"], "symbol": ["ADVANC"],
        "interval": ["1m"], "limit": ["2"]}, Storage())
    assert status == 200
    assert body["candles"] == rows[-2:]
    assert body["received_at"] == rows[-1]["received_at"]


def test_daily_review_chart_reads_only_bounded_local_history(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    calls = []

    class Storage:
        def local_first_market_bars(self, day, symbol, interval):
            calls.append((day, symbol, interval))
            return [{"trade_date": day}]

    status, body = review.read_review({"market_from": ["2026-11-10"], "market_through": ["2026-11-12"],
        "symbol": ["ADVANC"], "interval": ["1d"]}, Storage())
    assert status == 200
    assert [row[0] for row in calls] == ["2026-11-10", "2026-11-11", "2026-11-12"]
    assert [row["trade_date"] for row in body["candles"]] == ["2026-11-10", "2026-11-11", "2026-11-12"]


def test_review_rejects_write_method(monkeypatch):
    from api import fetch, predict

    captured = []
    monkeypatch.setattr(review, "send_json", lambda _handler, status, body: captured.append((status, body)))
    handler = object.__new__(review.handler)
    review.handler.do_POST(handler)
    assert captured[-1][0] == 405

    monkeypatch.setattr(fetch, "send_json", lambda _handler, status, body: captured.append((status, body)))
    fetch.handler.do_POST(object())
    assert captured[-1][0] == 410

    monkeypatch.delenv("FETCH_ENDPOINT_SECRET", raising=False)
    monkeypatch.setattr(predict, "send_json", lambda _handler, status, body: captured.append((status, body)))
    class Request:
        headers = {}
    predict.handler.do_POST(Request())
    assert captured[-1][0] == 401
