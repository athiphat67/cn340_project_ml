import json
import subprocess
import sys

import pytest
import torch

from src.task2.session_cnn.build_advanc_resnet50_shadow import golden_fixture
from src.task2.session_cnn.predict_return_weighted_shadow import PACKAGE, load_manifest, load_verified, predict


@pytest.fixture(scope="module")
def goldens():
    torch.set_num_threads(1)
    return json.loads((PACKAGE / "golden_cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("index", range(8))
def test_offline_golden_cases(goldens, index, monkeypatch):
    def reject_download(*args, **kwargs):
        raise AssertionError("Inference attempted a download")
    monkeypatch.setattr(torch.hub, "download_url_to_file", reject_download)
    case = goldens["cases"][index]
    bars, calendar = golden_fixture(goldens, case)
    bars["symbol"] = case["symbol"]
    actual = predict(bars, calendar, symbol=case["symbol"], date=case["date"], session=case["session"],
                     as_of=case["as_of"], package=PACKAGE)
    assert actual.keys() == case["expected"].keys()
    for key, expected in case["expected"].items():
        if key == "score_up":
            assert actual[key] == pytest.approx(expected, abs=goldens["score_absolute_tolerance"])
        else:
            assert actual[key] == expected


def test_deadline_and_tampered_hash_rejected(goldens):
    case = goldens["cases"][0]
    bars, calendar = golden_fixture(goldens, case)
    with pytest.raises(ValueError, match="As-of"):
        predict(bars, calendar, symbol="ADVANC", date=case["date"], session="morning",
                as_of=case["date"] + "T09:30:00+07:00")
    manifest = load_manifest(PACKAGE)
    filename = manifest["models"]["ADVANC"]["prefix"]
    corrupt = {**manifest, "file_sha256": {**manifest["file_sha256"], filename: "0" * 64}}
    with pytest.raises(ValueError, match="hash mismatch"):
        load_verified(PACKAGE, corrupt, filename)


@pytest.mark.parametrize("symbol", ["ADVANC", "KBANK"])
def test_csv_command(goldens, symbol, tmp_path):
    case = next(c for c in goldens["cases"] if c["symbol"] == symbol and c["id"].endswith("morning_forecast"))
    bars, calendar = golden_fixture(goldens, case)
    bars["symbol"] = symbol
    bars_path, calendar_path = tmp_path / "bars.csv", tmp_path / "calendar.csv"
    bars.to_csv(bars_path, index=False)
    calendar.to_frame().to_csv(calendar_path, index=False)
    command = [sys.executable, "-B", "-m", "src.task2.session_cnn.predict_return_weighted_shadow",
               "--symbol", symbol, "--session", "morning", "--date", case["date"], "--as-of", case["as_of"],
               "--bars", str(bars_path), "--calendar", str(calendar_path), "--package", str(PACKAGE)]
    result = json.loads(subprocess.run(command, check=True, capture_output=True, text=True).stdout)
    assert result["status"] == "forecast"
    assert result["score_up"] == pytest.approx(case["expected"]["score_up"], abs=.001)
