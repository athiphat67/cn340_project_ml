"""Assemble the two selected historical models for offline shadow inference."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

import torch

from .build_advanc_resnet50_shadow import golden_fixture
from torch import nn
from torchvision.models import efficientnet_b0
from .finetune_same_bar_stft import ResNetTransfer
from .predict_live import BAR_COLUMNS
from .predict_return_weighted_shadow import PACKAGE, PACKAGE_ID, predict
ARTIFACTS = Path("D:/codex-runtime/task2-resnet-extension/return_weighted_test")
REPORTS = Path(__file__).parent / "reports" / "return_weighted_test"
from .run_same_bar_stft_control import write_json
from .run_same_bar_stft_frozen_test import digest

TORCH_HOME = Path("D:/codex-runtime/task2-same-bar-finetune/torch")
B0 = Path("D:/codex-runtime/task2-resnet-extension/weights/efficientnet_b0_rwightman-7f5810bc.pth")


def build(destination):
    if destination.exists():
        raise FileExistsError("Shadow package already exists")
    frozen = json.loads((ARTIFACTS / "manifest.json").read_text(encoding="utf-8"))
    report = json.loads((REPORTS / "report.json").read_text(encoding="utf-8"))
    if not report["test_scored"] or report["manifest_sha256"] != digest(ARTIFACTS / "manifest.json"):
        raise ValueError("Historical report does not match frozen checkpoints")
    if report["provenance"] != frozen["provenance"]:
        raise ValueError("Historical protocol does not match frozen checkpoints")
    candidates = {"ADVANC": "efficientnet_b0", "KBANK": "resnet18"}
    selected = frozen["provenance"]["candidates"]
    if any([symbol, arch, "close_to_close"] not in selected for symbol, arch in candidates.items()):
        raise ValueError("Selected candidates differ from validation")
    r18 = TORCH_HOME / "hub" / "checkpoints" / "resnet18-f37072fd.pth"
    if not digest(B0).startswith("7f5810bc") or not digest(r18).startswith("f37072fd"):
        raise ValueError("ImageNet pretrained weight hash mismatch")
    os.environ["TORCH_HOME"] = str(TORCH_HOME)
    base = frozen["provenance"]["protocol"]
    schedule = base["control"]["sessions"]
    manifest = {
        "package_id": PACKAGE_ID, "deployment_status": "shadow", "timezone": "Asia/Bangkok",
        "input": "close_to_close", "target_kind": "observed_m1_bar_proxy", "threshold": .5,
        "targets": {"morning": "M1 close ending 12:30 > M1 open starting 10:00",
                    "afternoon": "M1 close ending 16:30 > M1 open starting 14:30"},
        "sessions": schedule, "spectrogram": base["control"]["spectrogram"],
        "input_shape": [3, 17, 9], "channels": ["real", "imaginary", "observed_fraction"],
        "bar_columns": list(BAR_COLUMNS), "calendar_columns": ["trade_date"], "seeds": [42, 43],
        "training": base["training"], "fit_rows": frozen["fit_rows"],
        "loss": {"name": "return_weighted_bce", "strength": .5, "cap": 3.0},
        "limitations": ["Historical M1 close is a proxy for official settlement.",
                        "Both candidates failed all-three-benchmark qualification on historical test.",
                        "Historical test dates have been exposed in earlier experiments.",
                        "Research shadow use only; monitor no-signal, coverage and execution."],
        "models": {}, "file_sha256": {},
        "provenance": {"frozen_manifest_sha256": digest(ARTIFACTS / "manifest.json"),
                       "historical_report_sha256": digest(REPORTS / "report.json"),
                       "imagenet_sha256": {"efficientnet_b0": digest(B0), "resnet18": digest(r18)}},
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent, prefix=".return-shadow-") as stage:
        out = Path(stage) / destination.name
        out.mkdir()
        for symbol, arch in candidates.items():
            if symbol == "ADVANC":
                backbone = efficientnet_b0(weights=None)
                backbone.load_state_dict(torch.load(B0, map_location="cpu", weights_only=True))
                backbone.features[0][0].stride = (1, 1)
                prefix_model = nn.Sequential(*backbone.features[:7])
            else:
                prefix_model = ResNetTransfer("resnet18").prefix
            prefix = f"{symbol}_prefix.pt"
            torch.save(prefix_model.state_dict(), out / prefix)
            manifest["file_sha256"][prefix] = digest(out / prefix)
            checkpoints = {}
            for session in ("morning", "afternoon"):
                checkpoints[session] = {}
                for seed in (42, 43):
                    name = f"{symbol}_{arch}_close_to_close_{session}_{seed}.pt"
                    if digest(ARTIFACTS / name) != frozen["checkpoint_sha256"][name]:
                        raise ValueError(f"Frozen checkpoint mismatch: {name}")
                    copyfile(ARTIFACTS / name, out / name)
                    manifest["file_sha256"][name] = digest(out / name)
                    checkpoints[session][str(seed)] = name
            manifest["models"][symbol] = {"candidate": f"{symbol}_{arch}_return_weighted",
                "architecture": arch, "prefix": prefix, "checkpoints": checkpoints,
                "historical_test": report["results"][symbol][arch + "/close_to_close"]}
            del prefix_model
        write_json(out / "manifest.json", manifest)
        date = "2025-06-30"
        golden = {"fixture": {"calendar": ["2025-06-27", date],
                              "blocks": [["2025-06-27T14:30:00+07:00", 120],
                                         [f"{date}T10:00:00+07:00", 150],
                                         [f"{date}T14:30:00+07:00", 3]]},
                  "score_absolute_tolerance": .001, "cases": []}
        torch.set_num_threads(1)
        for symbol in candidates:
            for session, time, late in (("morning", "09:29", "2025-06-27T16:30:00+07:00"),
                                        ("afternoon", "12:59", f"{date}T12:30:00+07:00")):
                for is_late in (False, True):
                    case = {"id": f"{symbol}_{session}_{'late' if is_late else 'forecast'}",
                            "symbol": symbol, "date": date, "session": session,
                            "as_of": f"{date}T{time}:{'45' if is_late else '00'}+07:00"}
                    if is_late:
                        case["late_bar_end"] = late
                    bars, calendar = golden_fixture(golden, case)
                    bars["symbol"] = symbol
                    case["expected"] = predict(bars, calendar, symbol=symbol, date=date, session=session,
                                               as_of=case["as_of"], package=out)
                    expected = "no_signal" if is_late else "forecast"
                    if case["expected"]["status"] != expected:
                        raise ValueError(f"Golden case {case['id']} expected {expected}")
                    golden["cases"].append(case)
        write_json(out / "golden_cases.json", golden)
        manifest["file_sha256"]["golden_cases.json"] = hashlib.sha256(
            (out / "golden_cases.json").read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        write_json(out / "manifest.json", manifest)
        (out / "requirements.txt").write_text(
            "--extra-index-url https://download.pytorch.org/whl/cu126\n"
            "torch==2.13.0+cu126\ntorchvision==0.28.0+cu126\nnumpy==2.4.6\npandas==3.0.6\nscipy==1.17.1\n",
            encoding="utf-8")
        (out / "predict.py").write_text(
            "from pathlib import Path\nimport sys\n\n"
            "sys.path.insert(0, str(Path(__file__).resolve().parents[5]))\n"
            "from src.task2.session_cnn.predict_return_weighted_shadow import main\n\n"
            "if __name__ == '__main__':\n    main()\n", encoding="utf-8")
        (out / "README.md").write_text("""# Return-weighted two-stock shadow package

This package requires the project repository on PYTHONPATH. Run from its root.
Install the pinned dependencies in requirements.txt in Python 3.11. Model
inference uses CPU and loads local prefixes and two seed checkpoints offline.

    python -m src.task2.session_cnn.predict_return_weighted_shadow --symbol ADVANC --session morning --date 2025-06-30 --as-of 2025-06-30T09:29:00+07:00 --bars bars.csv --calendar calendar.csv --package src/task2/session_cnn/live_candidates/return_weighted_shadow

Use ADVANC or KBANK and morning or afternoon. The afternoon as-of window is
12:59 through before 13:00 Bangkok time. Morning is 09:29 through before 09:30.
The calendar CSV needs a sorted unique trade_date column with the previous
scheduled trading date and target date. See manifest.json for the bar schema,
threshold, model files, feature geometry, hashes and historical metrics.
Bar timestamps and available_at must be timezone-aware. Inputs are observed
complete M1 bars and the actual first-availability timestamp. Morning uses
the prior scheduled session's last 96 returns. Afternoon uses the same day's
morning session. An incomplete eligible history returns no_signal.

The afternoon target is the M1 close ending 16:30 greater than the M1 open
starting 14:30. The morning target is the M1 close ending 12:30 greater than
the M1 open starting 10:00. These are M1 proxies for official prices. Scores
are mean sigmoid scores of the two checkpoints and Up means score >= 0.50.

Models were trained through 2025-05-27. Both failed the full benchmark on
historical test dates which were exposed in other experiments. This package
is for shadow testing and requires a fresh forward evaluation. The 8 golden
cases and fixture are in golden_cases.json. The package is versioned with its model checkpoints in this repository.
""", encoding="utf-8")
        out.rename(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=PACKAGE)
    args = parser.parse_args()
    build(args.output)


if __name__ == "__main__":
    main()
