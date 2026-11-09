"""Verify deadlines, point-in-time inputs and the offline ADVANC package."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pandas as pd
import pytest
import torch

pytest.importorskip("torchvision")

from src.task2.session_cnn.build_advanc_resnet50_shadow import golden_fixture
from src.task2.session_cnn.predict_advanc_resnet50_shadow import (
    PACKAGE, decision_times, history_day, load_manifest, load_verified, predict,
)
from src.task2.session_cnn.run_same_bar_stft_frozen_test import digest


DATE = "2025-06-30"
SCHEDULE = {"sessions": {
    "morning": {"cutoff": "09:29", "submit_before": "09:30"},
    "afternoon": {"cutoff": "12:59", "submit_before": "13:00"},
}}


@pytest.mark.parametrize("session,clock", [
    ("morning", "09:28:59+07:00"), ("morning", "09:30:00+07:00"),
    ("afternoon", "12:58:59+07:00"), ("afternoon", "13:00:00+07:00"),
    ("afternoon", "06:00:00+00:00"), ("morning", "09:29:00"),
])
def test_rejects_early_late_and_naive_requests(session, clock):
    with pytest.raises(ValueError, match="As-of time"):
        decision_times(SCHEDULE, DATE, session, f"{DATE}T{clock}")


def test_uses_previous_scheduled_date_and_requires_target_in_calendar():
    calendar = pd.Series(["2025-06-26", "2025-06-27", DATE])
    assert history_day(calendar, DATE, "morning") == "2025-06-27"
    assert history_day(calendar, DATE, "afternoon") == DATE
    with pytest.raises(ValueError, match="previous scheduled"):
        history_day(calendar.iloc[-1:], DATE, "morning")
    with pytest.raises(ValueError, match="scheduled trading date"):
        history_day(calendar, "2025-06-29", "afternoon")


@pytest.fixture(scope="module")
def goldens():
    path = PACKAGE / "golden_cases.json"
    if not path.is_file():
        pytest.skip("Build the ADVANC shadow package to run package integration tests")
    return json.loads(path.read_text(encoding="utf-8"))


def assert_golden(actual, expected, tolerance):
    assert actual.keys() == expected.keys()
    for field, value in expected.items():
        if field == "score_up":
            assert actual[field] == pytest.approx(value, abs=tolerance, rel=0)
        else:
            assert actual[field] == value


@pytest.mark.parametrize("index", range(4))
def test_packaged_golden_cases_are_offline(goldens, index, monkeypatch):
    def reject_download(*args, **kwargs):
        raise AssertionError("Inference attempted to fetch weights")

    monkeypatch.setattr(torch.hub, "download_url_to_file", reject_download)
    case = goldens["cases"][index]
    bars, calendar = golden_fixture(goldens, case)
    result = predict(bars, calendar, date=case["date"], session=case["session"], as_of=case["as_of"])
    assert_golden(result, case["expected"], goldens["score_absolute_tolerance"])


def test_future_prices_are_excluded_and_empty_history_returns_no_signal(goldens):
    case = goldens["cases"][1]
    bars, calendar = golden_fixture(goldens, case)
    args = {"date": case["date"], "session": case["session"], "as_of": case["as_of"]}
    baseline = predict(bars, calendar, **args)
    future = bars["timestamp"].str[11:16].ge("14:30") & bars["timestamp"].str.startswith(DATE)
    bars.loc[future, "close"] = 999
    assert predict(bars, calendar, **args) == baseline
    assert predict(bars.loc[future], calendar, **args)["status"] == "no_signal"


def test_package_hashes_detect_a_mismatched_checkpoint(goldens):
    manifest = load_manifest(PACKAGE)
    assert set(manifest["file_sha256"]) == {
        "prefix.pt", "golden_cases.json", "resnet50_morning_seed42.pt", "resnet50_morning_seed43.pt",
        "resnet50_afternoon_seed42.pt", "resnet50_afternoon_seed43.pt",
    }
    for name, expected in manifest["file_sha256"].items():
        if name.endswith(".json"):
            content = (PACKAGE / name).read_bytes().replace(b"\r\n", b"\n")
            assert hashlib.sha256(content).hexdigest() == expected
        else:
            assert digest(PACKAGE / name) == expected
    name = "resnet50_morning_seed42.pt"
    corrupt = {**manifest, "file_sha256": {**manifest["file_sha256"], name: "0" * 64}}
    with pytest.raises(ValueError, match="hash mismatch"):
        load_verified(PACKAGE, corrupt, name)


@pytest.mark.parametrize("index", [0, 1])
def test_csv_cli_does_not_need_the_torch_weights_cache(goldens, index, tmp_path):
    case = goldens["cases"][index]
    bars, calendar = golden_fixture(goldens, case)
    bars_file, cal_file = tmp_path / "bars.csv", tmp_path / "calendar.csv"
    bars.to_csv(bars_file, index=False)
    calendar.to_csv(cal_file, index=False)
    command = [sys.executable, "-B", "-m", "src.task2.session_cnn.predict_advanc_resnet50_shadow",
               "--session", case["session"], "--date", case["date"], "--as-of", case["as_of"],
               "--bars", str(bars_file), "--calendar", str(cal_file)]
    env = {**os.environ, "TORCH_HOME": str(tmp_path / "empty_cache")}
    output = subprocess.check_output(command, text=True, env=env, timeout=60)
    assert not Path(env["TORCH_HOME"]).exists()
    assert_golden(json.loads(output), case["expected"], goldens["score_absolute_tolerance"])
