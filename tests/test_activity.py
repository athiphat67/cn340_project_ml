import json

from src.live_fetcher.operations import activity, workbench


def test_since_returns_only_new_lines_in_order():
    first = activity.log("one")
    second = activity.log("two", "ok")
    feed = activity.since(first)
    assert [line["text"] for line in feed["lines"]] == ["two"]
    assert feed["last"] == second and feed["lines"][0]["level"] == "ok"
    assert activity.since(second)["lines"] == []


def test_slot_lines_are_logged_only_inside_a_predict_job():
    start = activity.since()["last"]
    row = {"task": "task3", "symbol": "KBANK", "round": "morning", "inference": "PASS",
           "output": {"predicted_close": 249.0}}
    activity.slot_finished(row, 3.0)
    assert activity.since(start)["lines"] == []
    with activity.job("predict"):
        activity.slot_started(row)
        activity.slot_finished(row, 3.04)
        activity.slot_finished({**row, "task": "task2", "output": {"label": "Up", "probability_up": 0.51},
                                "warning": "outside_training_gate:endpoint"}, 1.9)
        activity.slot_finished({**row, "inference": "BLOCKED", "reason": "no bars"}, 0.2)
    texts = [(line["level"], line["text"]) for line in activity.since(start)["lines"]]
    assert texts == [
        ("info", "KBANK Close price (morning): reading inputs and running the model…"),
        ("ok", "KBANK Close price (morning) -> 249.00 THB · 3.0 s"),
        ("warn", "KBANK Direction (morning) -> Up (P(Up) 0.51) · 1.9 s · warning: outside_training_gate:endpoint"),
        ("error", "KBANK Close price (morning): not predicted · no bars"),
    ]
    assert not activity.active()


def test_yahoo_and_save_descriptions():
    assert activity.describe_yahoo({"bars_1m": {"skipped": "refreshed_recently"}})[0].startswith("Yahoo: bars refreshed less than 60 s ago")
    assert activity.describe_yahoo({"bars_1m": {"appended": 16, "from": "2026-12-14"}})[0] == "Yahoo: 16 new 1-minute bars (from 2026-12-14)"
    assert activity.describe_yahoo({"skipped": "still_refreshing"})[1] == "warn"
    assert activity.describe_settrade({"skipped": "not_configured"}) == "Settrade: not configured, skipped"
    slots = [{"inference": "PASS"}] * 3 + [{"inference": "BLOCKED"}]
    assert activity.describe_saved({"slots": slots, "save_status": "SAVED"}, 18.4) == ("Saved 3/4 predictions · total 18.4 s", "warn")


def test_predict_streams_progress_lines_from_the_subprocess(tmp_path, monkeypatch):
    script = tmp_path / "fake_preview.py"
    script.write_text(
        "import json\n"
        "print(json.dumps({'progress':'slot_started','task':'task2','symbol':'ADVANC','round':'morning'}), flush=True)\n"
        "print(json.dumps({'progress':'slot_finished','task':'task2','symbol':'ADVANC','round':'morning',"
        "'inference':'PASS','seconds':1.5,'output':{'label':'Up','probability_up':0.6}}), flush=True)\n"
        "print(json.dumps({'trade_date':'2026-12-14','round':'morning','task':'task2','symbol':'ADVANC','inference':'PASS'}))\n")
    import sys
    start = activity.since()["last"]
    with activity.job("predict"):
        rows = workbench._run_preview_command([sys.executable, str(script)], "2026-12-14", "morning", ["task2"], ["ADVANC"])
    assert rows[0]["inference"] == "PASS"
    assert [line["text"] for line in activity.since(start)["lines"]][-1] == "ADVANC Direction (morning) -> Up (P(Up) 0.60) · 1.5 s"


def test_activity_endpoint_and_predict_lines(monkeypatch):
    from src.live_fetcher.operations.server import Application
    app = Application(object(), None, "fetch-secret")
    start = activity.since()["last"]
    status, _, body = app.handle("GET", f"/api/workbench/activity?since={start}", {})
    assert status == 200 and json.loads(body) == {"lines": [], "last": start}
    assert app.handle("GET", "/api/workbench/activity?since=x", {})[0] == 400

    seen = []
    def fake_preview(day, round_name, *args, **kwargs):
        seen.append(activity.active())
        return {"trade_date": day, "slots": [{"inference": "PASS"}] * 4, "save_status": "SAVED"}
    monkeypatch.setattr(workbench, "preview_snapshot", fake_preview)
    monkeypatch.setenv("CN340_LOCAL_WORKBENCH", "0")
    status, _, _ = app.handle("POST", "/api/workbench/preview", {"origin": "http://localhost:7860"},
                              json.dumps({"date": "2026-12-11", "round": "morning"}).encode())
    texts = [line["text"] for line in activity.since(start)["lines"]]
    assert status == 200 and texts[0] == "Predict morning 2026-12-11: started"
    assert texts[1] == "Past date: using stored bars only (no refresh)"
    assert texts[-1].startswith("Saved 4/4 predictions")
    assert not activity.active()

    after = activity.since()["last"]
    app.handle("POST", "/api/workbench/preview", {"origin": "http://localhost:7860"},
               json.dumps({"date": "2026-12-11", "round": "morning", "check_only": True}).encode())
    assert [line["source"] for line in activity.since(after)["lines"]] == ["check"]
    assert seen == [True, False]  # slot steps are logged for Predict only
