import json

from api.batch_e_replay import read_latest_replay


def report(**overrides):
    return {
        "contract_version": "cn340-two-round-v1",
        "execution_mode": "REPLAY_EVENT_TIME_ONLY",
        "slots": [],
        "metrics": [],
        **overrides,
    }


def test_replay_endpoint_returns_latest_valid_report_without_database(tmp_path):
    (tmp_path / "20261108.json").write_text(json.dumps(report()), encoding="utf-8")
    (tmp_path / "20261109.json").write_text(json.dumps(report(status="complete")), encoding="utf-8")
    (tmp_path / "20261110.json").write_text("not json", encoding="utf-8")

    status, payload = read_latest_replay(tmp_path)

    assert status == 200
    assert payload["status"] == "complete"


def test_replay_endpoint_rejects_live_or_wrong_contract_reports(tmp_path):
    (tmp_path / "20261109.json").write_text(
        json.dumps(report(execution_mode="LIVE")), encoding="utf-8"
    )

    status, payload = read_latest_replay(tmp_path)

    assert status == 404
    assert payload["status"] == "unavailable"


def test_replay_endpoint_handles_absent_directory(tmp_path):
    status, payload = read_latest_replay(tmp_path / "missing")

    assert status == 404
    assert "No local" in payload["reason"]
