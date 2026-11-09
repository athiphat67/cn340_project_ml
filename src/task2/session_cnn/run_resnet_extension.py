"""Compare additional ResNet backbones on the existing matched validation folds."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import timm
import torch
import torchvision

from .finetune_resnet_extension import ExtensionTransfer
from .run_same_bar_stft_control import (
    REPORTS as CONTROL_REPORTS, collect_market, implementation_hashes, load_config, rolling_plan, write_json,
)
from .run_same_bar_stft_finetune import (
    REPORTS as TRANSFER_REPORTS, evaluate_architecture, read_config, source_hash,
)


ROOT = Path(__file__).parent
CONFIG = ROOT / "resnet_extension.json"
REPORTS = ROOT / "reports" / "resnet_extension"


def read_extension() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def verified_weight(root: Path, spec: dict) -> tuple[Path, str]:
    name = spec["file"]
    if Path(name).name != name:
        raise ValueError("Expected a local weights filename")
    path = root / "weights" / name
    actual = source_hash(path)
    if not actual.startswith(spec["sha256_prefix"]):
        raise ValueError(f"Pretrained weight hash mismatch for {name}")
    return path, actual


def run_architecture(architecture: str, spec: dict, runtime: Path, markets: dict, folds: list,
                     slots: pd.DataFrame, common: dict, device: torch.device) -> tuple[dict, pd.DataFrame]:
    path, sha = verified_weight(runtime, spec)
    fit_cfg = {**common["training_budget"], "weights": spec["weights"]}
    metadata = {**common, "architecture": architecture, "pretrained": {**spec, "sha256": sha}}
    archive = runtime / "checkpoints" / architecture
    reports = REPORTS / architecture
    if archive.exists() or reports.exists():
        manifest = json.loads((archive / "manifest.json").read_text(encoding="utf-8"))
        saved = json.loads((reports / "report.json").read_text(encoding="utf-8"))
        if manifest["metadata"] != metadata or saved["metadata"] != metadata:
            raise ValueError(f"Cannot resume {architecture} with different settings or data")
        if source_hash(archive / "manifest.json") != saved["checkpoint_manifest_sha256"]:
            raise ValueError(f"Cannot resume {architecture} with a different checkpoint manifest")
        return saved["symbols"], pd.read_csv(reports / "predictions.csv")

    model = ExtensionTransfer(architecture, path)
    results, predictions, hashes = {}, [], {}
    archive.parent.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    with (TemporaryDirectory(dir=archive.parent, prefix=".fit-") as weights_stage,
          TemporaryDirectory(dir=REPORTS, prefix=".score-") as report_stage):
        weights, staged_report = Path(weights_stage) / architecture, Path(report_stage) / architecture
        weights.mkdir()
        staged_report.mkdir()
        for symbol, (prices, maps) in markets.items():
            results[symbol], rows = evaluate_architecture(
                symbol, architecture, model, prices, maps, folds, slots, fit_cfg, device, weights, hashes,
            )
            predictions.append(rows)
        rows = pd.concat(predictions, ignore_index=True)
        write_json(weights / "manifest.json", {"metadata": metadata, "checkpoint_sha256": hashes})
        rows.to_csv(staged_report / "predictions.csv", index=False)
        write_json(staged_report / "report.json", {
            "metadata": metadata, "symbols": results, "checkpoint_manifest_sha256": source_hash(weights / "manifest.json"),
        })
        weights.rename(archive)
        try:
            staged_report.rename(reports)
        except OSError:
            archive.rename(weights)
            raise
    print("Saved", architecture, len(hashes), "checkpoints", flush=True)
    return results, rows


def run(release: Path, runtime: Path) -> None:
    from pyarrow.parquet import read_table

    if (REPORTS / "report.json").exists():
        raise FileExistsError("The full extension report already exists")
    extension = read_extension()
    control_cfg = load_config()
    budget = {key: value for key, value in read_config().items() if key not in ("architectures", "weights")}
    control_path = CONTROL_REPORTS / "report.json"
    slots_path = CONTROL_REPORTS / "predictions.csv"
    prior_path = TRANSFER_REPORTS / "report.json"
    control = json.loads(control_path.read_text(encoding="utf-8"))
    prior = json.loads(prior_path.read_text(encoding="utf-8"))
    if (control["test_scored"] or prior["test_scored"] or control_cfg != control["config"]
            or prior["control_report_sha256"] != source_hash(control_path)
            or prior["control_predictions_sha256"] != source_hash(slots_path)
            or control["implementation_sha256"] != implementation_hashes()
            or budget != {key: value for key, value in prior["finetune"].items() if key not in ("architectures", "weights")}):
        raise ValueError("Active data, configuration or training budget differs from the baseline reports")
    slots = pd.read_csv(slots_path, dtype={"date": str})
    paths, dates = {}, set()
    for symbol, info in control["sources"].items():
        path = release / "1m" / info["file"]
        if source_hash(path) != info["sha256"]:
            raise ValueError(f"M1 data hash differs from Ticket 01 for {symbol}")
        paths[symbol] = path
        days = read_table(path, columns=["trade_date"])["trade_date"].unique().to_pylist()
        dates.update(str(day) for day in days if str(day) < control_cfg["partial_date"])
    calendar = np.asarray(sorted(dates))
    folds, held_out = rolling_plan(calendar, control_cfg)
    if held_out != control["held_out_start"] or held_out != prior["held_out_start"]:
        raise ValueError("Held-out boundary differs from the baseline reports")

    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    torch.use_deterministic_algorithms(True)
    torch.backends.cudnn.benchmark = False
    device = torch.device("cuda")
    common = {
        "control_config": control_cfg, "training_budget": budget, "sources": control["sources"],
        "held_out_start": held_out, "test_scored": False,
        "historical_receipt_proxy": control["historical_receipt_proxy"], "device": str(device),
        "gpu": torch.cuda.get_device_name(device), "torch": torch.__version__,
        "torchvision": torchvision.__version__, "timm": timm.__version__,
        "control_report_sha256": source_hash(control_path), "control_predictions_sha256": source_hash(slots_path),
        "prior_transfer_report_sha256": source_hash(prior_path),
        "implementation_sha256": {name: source_hash(ROOT / name) for name in (
            "finetune_resnet_extension.py", "run_resnet_extension.py",
            "finetune_same_bar_stft.py", "run_same_bar_stft_finetune.py",
        )},
    }
    development = calendar[calendar < held_out]
    markets = {symbol: collect_market(path, symbol, development, held_out, control_cfg)
               for symbol, path in paths.items()}
    results = {symbol: {} for symbol in paths}
    predictions = []
    for architecture, spec in extension["architectures"].items():
        report, rows = run_architecture(architecture, spec, runtime, markets, folds, slots, common, device)
        for symbol, metrics in report.items():
            results[symbol][architecture] = metrics
        predictions.append(rows)
        torch.cuda.empty_cache()
    pd.concat(predictions, ignore_index=True).to_csv(REPORTS / "predictions.csv", index=False)
    write_json(REPORTS / "report.json", {**common, "architectures": extension["architectures"], "symbols": results})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", required=True, type=Path)
    parser.add_argument("--runtime-root", type=Path, default=Path(read_extension()["runtime_root"]))
    args = parser.parse_args()
    if not torch.cuda.is_available():
        parser.error("CUDA is required for this experiment")
    run(args.release, args.runtime_root)


if __name__ == "__main__":
    main()
