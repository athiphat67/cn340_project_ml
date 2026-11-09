"""Bundle the frozen ADVANC ResNet-50 for offline CPU shadow scoring."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import numpy as np
import pandas as pd
import torch

from ..build_session_stft import MINUTE, TIMEZONE
from .finetune_same_bar_stft import ResNetTransfer
from .predict_advanc_resnet50_shadow import PACKAGE, PACKAGE_ID, predict
from .predict_live import BAR_COLUMNS
from .run_same_bar_stft_control import write_json
from .run_same_bar_stft_frozen_test import ARTIFACTS, REPORTS, digest


def golden_fixture(golden: dict, case: dict) -> tuple[pd.DataFrame, pd.Series]:
    """Rebuild the synthetic CSV snapshot without depending on market data."""
    fixture = golden["fixture"]
    starts = pd.DatetimeIndex([stamp for start, count in fixture["blocks"]
                              for stamp in pd.date_range(start, periods=count, freq=MINUTE)])
    i = np.arange(len(starts), dtype=float)
    opening = 100.0 + i * 0.013 + 0.08 * np.sin(i / 4.0)
    close = opening + 0.02 * np.cos(i / 3.0)
    bars = pd.DataFrame({
        "symbol": "ADVANC", "timestamp": starts.map(lambda stamp: stamp.isoformat()),
        "bar_end": (starts + MINUTE).map(lambda stamp: stamp.isoformat()),
        "available_at": (starts + MINUTE).map(lambda stamp: stamp.isoformat()),
        "open": opening, "high": np.maximum(opening, close) + 0.02,
        "low": np.minimum(opening, close) - 0.02, "close": close,
        "is_complete": True, "is_imputed": False,
    })
    if "late_bar_end" in case:
        bars.loc[bars["bar_end"].eq(case["late_bar_end"]), "available_at"] = case["as_of"]
    return bars, pd.Series(fixture["calendar"], name="trade_date")


def write_goldens(output: Path) -> None:
    date = "2025-06-30"
    golden = {
        "fixture": {"calendar": ["2025-06-27", date],
                    "blocks": [["2025-06-27T14:30:00+07:00", 120],
                               [f"{date}T10:00:00+07:00", 150], [f"{date}T14:30:00+07:00", 3]]},
        "score_absolute_tolerance": 0.001,
        "cases": [
            {"id": "morning_forecast", "date": date, "session": "morning", "as_of": f"{date}T09:29:00+07:00"},
            {"id": "afternoon_forecast", "date": date, "session": "afternoon", "as_of": f"{date}T12:59:00+07:00"},
            {"id": "morning_late_bar", "date": date, "session": "morning", "as_of": f"{date}T09:29:45+07:00",
             "late_bar_end": "2025-06-27T16:30:00+07:00"},
            {"id": "afternoon_late_bar", "date": date, "session": "afternoon", "as_of": f"{date}T12:59:45+07:00",
             "late_bar_end": f"{date}T12:30:00+07:00"},
        ],
    }
    for case in golden["cases"]:
        bars, calendar = golden_fixture(golden, case)
        result = predict(bars, calendar, date=case["date"], session=case["session"],
                         as_of=case["as_of"], package=output)
        expected_status = "no_signal" if "late_bar_end" in case else "forecast"
        if result["status"] != expected_status:
            raise ValueError(f"Synthetic {case['id']} failed to produce {expected_status}")
        case["expected"] = result
    write_json(output / "golden_cases.json", golden)


def build(destination: Path) -> None:
    if destination.exists():
        raise FileExistsError("ADVANC shadow package already exists")
    frozen_file = ARTIFACTS / "manifest.json"
    frozen = json.loads(frozen_file.read_text(encoding="utf-8"))
    report_path = REPORTS / "report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    protocol = frozen["protocol"]
    plan, control = protocol["plan"], protocol["control"]
    result = report["results"]["resnet50"]
    if (plan["symbol"], plan["input"], plan["threshold"]) != ("ADVANC", "close_to_close", 0.50):
        raise ValueError("Unexpected frozen ADVANC candidate")
    if (frozen["test_scored"] or not report["test_scored"] or report["frozen_manifest_sha256"] != digest(frozen_file)
            or report["protocol"] != protocol or not result["passes_both_benchmarks"]):
        raise ValueError("Historical report does not qualify the supplied frozen checkpoints")
    pretrained = protocol["pretrained"]
    base = Path(torch.hub.get_dir()) / "checkpoints" / Path(urlsplit(pretrained["url"]).path).name
    if digest(base) != pretrained["sha256"]:
        raise ValueError("Pinned ImageNet base hash differs from Ticket 04")

    seeds = control["training"]["seeds"]
    sessions = control["sessions"]
    if seeds != [42, 43] or set(sessions) != {"morning", "afternoon"}:
        raise ValueError("Expected two frozen seeds for each deployment round")
    names = [f"resnet50_{session}_seed{seed}.pt" for session in sessions for seed in seeds]
    model = ResNetTransfer("resnet50", weights=protocol["transfer"]["weights"]).eval()
    manifest = {
        "package_id": PACKAGE_ID, "deployment_status": "shadow", "symbol": "ADVANC", "architecture": "resnet50",
        "candidate": "ADVANC_resnet50_close_to_close_ticket04", "input": plan["input"], "threshold": plan["threshold"],
        "target_kind": control["target_kind"], "timezone": TIMEZONE, "sessions": sessions,
        "targets": {"morning": "M1 close ending 12:30 > M1 open starting 10:00",
                    "afternoon": "M1 close ending 16:30 > M1 open starting 14:30"},
        "input_shape": [3, 17, 9], "channels": ["real", "imaginary", "observed_fraction"],
        "spectrogram": control["spectrogram"], "seeds": seeds,
        "bar_columns": list(BAR_COLUMNS), "calendar_columns": ["trade_date"],
        "output": {"status": ["forecast", "no_signal"], "decisions": ["Not Up", "Up"],
                   "score_up": "arithmetic mean of the two seed sigmoid scores"},
        "training": protocol["training"], "fit_rows": frozen["fit_rows"],
        "historical_test": {**protocol["historical_test"], "results": result},
        "provenance": {"frozen_manifest_sha256": digest(frozen_file), "historical_report_sha256": digest(report_path),
                       "pretrained": pretrained},
        "file_hash_policy": "SHA-256 of raw checkpoint bytes or JSON bytes with CRLF converted to LF",
        "file_sha256": {},
    }

    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent, prefix=".advanc-shadow-") as stage:
        output = Path(stage) / destination.name
        output.mkdir()
        torch.save(model.prefix.state_dict(), output / "prefix.pt")
        manifest["file_sha256"]["prefix.pt"] = digest(output / "prefix.pt")
        for name in names:
            source = ARTIFACTS / name
            if digest(source) != frozen["checkpoint_sha256"][name]:
                raise ValueError(f"Frozen weight hash mismatch for {name}")
            copyfile(source, output / name)
            manifest["file_sha256"][name] = frozen["checkpoint_sha256"][name]
        write_json(output / "manifest.json", manifest)
        write_goldens(output)
        golden_bytes = (output / "golden_cases.json").read_bytes().replace(b"\r\n", b"\n")
        manifest["file_sha256"]["golden_cases.json"] = hashlib.sha256(golden_bytes).hexdigest()
        write_json(output / "manifest.json", manifest)
        output.rename(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=PACKAGE.parent.parent / "artifacts" / PACKAGE.name)
    args = parser.parse_args()
    torch.set_num_threads(1)
    build(args.output)
    print(args.output, flush=True)


if __name__ == "__main__":
    main()
