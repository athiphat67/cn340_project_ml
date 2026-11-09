"""Exercise the early-deadline release from the CLI and its versioned weights."""

import json
import subprocess
import sys

import pytest

from src.task2.session_cnn.predict_live import CANDIDATES
from src.task2.session_cnn.tests.test_live_golden_cases import build_fixture, load_goldens


@pytest.mark.parametrize("case_id", ["advanc_morning", "advanc_afternoon", "kbank_morning", "kbank_afternoon"])
def test_released_predeadline_forecast(case_id, tmp_path):
    fixtures = load_goldens()
    golden = json.loads((CANDIDATES / "predeadline_morning_context_goldens.json").read_text(encoding="utf-8"))
    source = next(case for case in fixtures["cases"] if case["id"] == case_id)
    expected = next(case["expected"] for case in golden["cases"] if case["fixture_case"] == case_id)
    bars, calendar = build_fixture(fixtures, source)
    bars_path = tmp_path / "bars.csv"
    bars.to_csv(bars_path, index=False)
    manifest = json.loads((CANDIDATES / "manifest.json").read_text(encoding="utf-8"))
    key = "morning_0929" if expected["session"] == "morning" else "afternoon_morning_1259"
    profile = manifest["predeadline_packages"][key]
    assert (CANDIDATES / profile["manifest"]).is_file()
    assert expected["cutoff"][11:16] == profile["cutoff"]
    assert expected["submit_before"][11:16] == profile["submit_before"]

    command = [
        sys.executable, "-B", "-m", profile["inference_module"], "--symbol", expected["symbol"],
        "--date", expected["date"], "--as-of", expected["as_of"], "--bars", str(bars_path),
    ]
    if profile["requires_calendar"]:
        calendar_path = tmp_path / "calendar.csv"
        calendar.to_csv(calendar_path, index=False)
        command.extend(["--calendar", str(calendar_path)])
    actual = json.loads(subprocess.check_output(command, text=True))
    assert actual.pop("score_up") == pytest.approx(expected["score_up"], abs=golden["score_absolute_tolerance"], rel=0)
    assert actual == {key: value for key, value in expected.items() if key != "score_up"}
