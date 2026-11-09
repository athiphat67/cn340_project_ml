"""Verify the earlier deadline against the frozen morning forecast contract."""

import json
import subprocess
import sys

import pytest
import torch

from src.task2.session_cnn.predict_live import load_manifest, predict
from src.task2.session_cnn.predict_predeadline import predict_morning
from src.task2.session_cnn.tests.test_live_golden_cases import build_fixture, load_goldens


@pytest.fixture(params=("advanc_morning", "kbank_morning"))
def morning_case(request):
    golden = load_goldens()
    case = next(item for item in golden["cases"] if item["id"] == request.param)
    bars, calendar = build_fixture(golden, case)
    return bars, calendar, case


def test_early_morning_matches_frozen_candidate(morning_case):
    bars, calendar, case = morning_case
    symbol, date = case["symbol"], case["date"]
    device = torch.device("cpu")
    as_of = f"{date}T09:29:30+07:00"
    original = predict(bars, calendar, load_manifest(symbol), date=date, session="morning",
                       as_of=case["as_of"], device=device)
    early = predict_morning(bars, calendar, symbol=symbol, date=date, as_of=as_of, device=device)
    assert original["status"] == "forecast"
    assert early == {
        **original, "as_of": as_of, "cutoff": f"{date}T09:29:00+07:00",
        "contract": "task2-signed-stft-shadow-morning-0929-v1", "submit_before": f"{date}T09:30:00+07:00",
    }


def test_early_morning_excludes_bars_after_cutoff(morning_case):
    bars, calendar, case = morning_case
    symbol, date = case["symbol"], case["date"]
    args = dict(symbol=symbol, date=date, as_of=f"{date}T09:29:45+07:00", device=torch.device("cpu"))
    expected = predict_morning(bars, calendar, **args)
    same_day = bars["timestamp"].str.startswith(date)
    bars.loc[same_day, "close"] = 900.0
    assert predict_morning(bars, calendar, **args) == expected
    # A prior-session bar received between cutoff and deadline is still too late for the snapshot.
    last_prior_bar = bars.loc[~same_day].index[-1]
    bars.loc[last_prior_bar, "available_at"] = f"{date}T09:29:30+07:00"
    result = predict_morning(bars, calendar, **args)
    assert result["status"] == "no_signal"
    assert result["decision"] is None


@pytest.mark.parametrize("time, error", [
    ("09:28:59+07:00", "between"),
    ("09:30:00+07:00", "before 09:30"),
    ("02:30:00+00:00", "before 09:30"),
    ("09:31:00+07:00", "before 09:30"),
    ("09:29:00", "timezone-aware"),
])
def test_early_morning_rejects_invalid_decision_time(time, error):
    with pytest.raises(ValueError, match=error):
        predict_morning(None, None, symbol="ADVANC", date="2025-06-30", as_of=f"2025-06-30T{time}",
                        device=torch.device("cpu"))


def test_cli_scores_morning_from_csv(tmp_path):
    golden = load_goldens()
    case = next(item for item in golden["cases"] if item["id"] == "advanc_morning")
    bars, calendar = build_fixture(golden, case)
    bars_path, calendar_path = tmp_path / "bars.csv", tmp_path / "calendar.csv"
    bars.to_csv(bars_path, index=False)
    calendar.to_csv(calendar_path, index=False)
    output = subprocess.check_output([
        sys.executable, "-B", "-m", "src.task2.session_cnn.predict_predeadline",
        "--symbol", "ADVANC", "--date", case["date"], "--as-of", f"{case['date']}T09:29:00+07:00",
        "--bars", str(bars_path), "--calendar", str(calendar_path),
    ], text=True)
    result = json.loads(output)
    assert result["status"] == "forecast"
    assert result["decision"] == case["expected"]["decision"]
    assert result["score_up"] == pytest.approx(case["expected"]["score_up"], abs=golden["score_absolute_tolerance"], rel=0)
