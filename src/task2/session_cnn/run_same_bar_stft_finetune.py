"""Replay both pretrained ResNets on Ticket 01's matched validation slots."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import torch
import torchvision
from torch.hub import get_dir
from urllib.parse import urlsplit

from .finetune_same_bar_stft import ARCHITECTURES, ResNetTransfer, fit_fold
from .run_same_bar_stft_control import (
    REPORTS as CONTROL_REPORTS, collect_market, evaluate, implementation_hashes, load_config, rolling_plan,
    trade_metrics, write_json,
)
from .same_bar_stft import INPUTS


ROOT = Path(__file__).parent
CONFIG = ROOT / "same_bar_stft_finetune.json"
ARTIFACTS = ROOT / "artifacts" / "same_bar_stft_finetune"
REPORTS = ROOT / "reports" / "same_bar_stft_finetune"


def read_config() -> dict:
    return {**json.loads(CONFIG.read_text(encoding="utf-8")),
            "normalization_floor": load_config()["training"]["normalization_floor"]}


def matched_dates(maps: dict, session: str, returns: pd.Series, train_dates: np.ndarray,
                  validation_dates: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    shared = {date for date, name in maps[INPUTS[0]] if name == session and (date, name) in maps[INPUTS[1]]}
    training = returns.reindex(train_dates).dropna().index
    fit = training[training.isin(shared)].to_numpy()
    validation = validation_dates[np.isin(validation_dates, sorted(shared))]
    return fit, validation


def source_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def evaluate_architecture(symbol: str, architecture: str, model: ResNetTransfer, prices: dict, maps: dict,
                          folds: list, control_slots: pd.DataFrame, config: dict, device: torch.device,
                          weights: Path, digests: dict) -> tuple[dict, pd.DataFrame]:
    training, threshold = load_config()["training"], load_config()["training"]["threshold"]
    timeline = pd.concat([prices[session].rename_axis("date").reset_index().assign(session=session)
                          for session in prices], ignore_index=True)
    prediction_frames, results = [], []
    for number, fold in enumerate(folds, start=1):
        summary = {"fold": number, "train_calendar": [str(fold.train_dates[0]), str(fold.train_dates[-1])],
                   "validation_calendar": [str(fold.validation_dates[0]), str(fold.validation_dates[-1])],
                   "sessions": {}}
        fold_frames = []
        for session, endpoints in prices.items():
            fit, validation = matched_dates(maps, session, endpoints["session_return"], fold.train_dates, fold.validation_dates)
            expected = control_slots.loc[control_slots["symbol"].eq(symbol) & control_slots["session"].eq(session)
                                         & control_slots["fold"].eq(number)]
            for arm in INPUTS:
                if sorted(validation.tolist()) != sorted(expected.loc[expected["input"].eq(arm), "date"].tolist()):
                    raise ValueError(f"Validation slots differ from Ticket 01 for {symbol}/{session}/fold {number}/{arm}")
            target = endpoints.loc[fit, "session_return"].gt(0).to_numpy()
            metrics = {}
            for arm in INPUTS:
                x = np.stack([maps[arm][date, session] for date in (*fit, *validation)])

                def save(seed: int, state: dict) -> None:
                    filename = f"{architecture}_{symbol}_{session}_{arm}_fold{number}_seed{seed}.pt"
                    path = weights / filename
                    torch.save({**state, "architecture": architecture, "weights": config["weights"],
                                "symbol": symbol, "session": session, "input": arm, "seed": seed, "fold": number,
                                "fit_calendar": summary["train_calendar"]}, path)
                    digests[filename] = source_hash(path)

                scores = fit_fold(model, x, target, config, training["seeds"], device, save)
                scores = pd.Series(scores, index=validation, name="score_up")
                metrics[arm] = evaluate(endpoints.loc[fold.validation_dates], scores, threshold)
                fold_frames.append(scores.rename_axis("date").reset_index().assign(
                    architecture=architecture, symbol=symbol, session=session, input=arm, fold=number,
                    up=scores.ge(threshold).to_numpy(),
                ))
            summary["sessions"][session] = {"matched_fit_rows": len(fit), "inputs": metrics}
        predictions = pd.concat(fold_frames, ignore_index=True)
        prediction_frames.append(predictions)
        period = timeline.loc[timeline["date"].isin(fold.validation_dates)]
        summary["trading"] = {arm: trade_metrics(period, rows[["date", "session", "up"]])
                              for arm, rows in predictions.groupby("input")}
        results.append(summary)
        print(symbol, architecture, "fold", number, json.dumps(summary, allow_nan=False), flush=True)

    predictions = pd.concat(prediction_frames, ignore_index=True)
    dates = np.concatenate([fold.validation_dates for fold in folds])
    period = timeline.loc[timeline["date"].isin(dates)]
    stitched = {}
    for arm, rows in predictions.groupby("input"):
        stitched[arm] = {"trading": trade_metrics(period, rows[["date", "session", "up"]]), "sessions": {}}
        for session, slots in rows.groupby("session"):
            stitched[arm]["sessions"][session] = evaluate(prices[session].loc[dates], slots.set_index("date")["score_up"], threshold)
    return {"folds": results, "stitched_validation": stitched}, predictions


def run(release: Path, control_dir: Path) -> None:
    from pyarrow.parquet import read_table

    control_cfg = load_config()
    fine_cfg = read_config()
    if ARTIFACTS.exists() or REPORTS.exists():
        raise FileExistsError("Fine-tuning outputs already exist")
    control_file = control_dir / "report.json"
    slots_file = control_dir / "predictions.csv"
    control = json.loads(control_file.read_text(encoding="utf-8"))
    control_slots = pd.read_csv(slots_file, dtype={"date": str})
    if control["config"] != control_cfg or control["implementation_sha256"] != implementation_hashes():
        raise ValueError("Ticket 01 controls do not match the active implementation/configuration")
    paths, dates = {}, set()
    for symbol in control_cfg["symbols"]:
        path = release / "1m" / control["sources"][symbol]["file"]
        if source_hash(path) != control["sources"][symbol]["sha256"]:
            raise ValueError(f"Source release differs from Ticket 01 for {symbol}")
        paths[symbol] = path
        days = read_table(path, columns=["trade_date"])["trade_date"].unique().to_pylist()
        dates.update(str(day) for day in days if str(day) < control_cfg["partial_date"])
    calendar = np.asarray(sorted(dates))
    folds, held_out = rolling_plan(calendar, control_cfg)
    if held_out != control["held_out_start"]:
        raise ValueError("Held-out boundary differs from Ticket 01")
    development = calendar[calendar < held_out]

    device = torch.device("cuda")
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    torch.use_deterministic_algorithms(True)
    torch.backends.cudnn.benchmark = False
    metadata = {"experiment": "same_bar_stft_finetune", "control_config": control_cfg, "finetune": fine_cfg,
                "control_report_sha256": source_hash(control_file), "control_predictions_sha256": source_hash(slots_file),
                "sources": control["sources"], "held_out_start": held_out, "test_scored": False,
                "historical_receipt_proxy": control["historical_receipt_proxy"], "device": str(device),
                "gpu": torch.cuda.get_device_name(device), "torch": torch.__version__, "torchvision": torchvision.__version__,
                "control_implementation_sha256": implementation_hashes(),
                "finetune_implementation_sha256": {name: source_hash(ROOT / name) for name in
                                                   ("finetune_same_bar_stft.py", "run_same_bar_stft_finetune.py")},
                "pretrained": {}}
    models = {}
    for architecture in fine_cfg["architectures"]:
        model = ResNetTransfer(architecture, weights=fine_cfg["weights"])
        weights = ARCHITECTURES[architecture][1][fine_cfg["weights"]]
        filename = Path(urlsplit(weights.url).path).name
        metadata["pretrained"][architecture] = {"url": weights.url, "sha256": source_hash(Path(get_dir()) / "checkpoints" / filename)}
        models[architecture] = model

    ARTIFACTS.parent.mkdir(parents=True, exist_ok=True)
    REPORTS.parent.mkdir(parents=True, exist_ok=True)
    with (TemporaryDirectory(dir=ARTIFACTS.parent, prefix=".finetune-") as weights_root,
          TemporaryDirectory(dir=REPORTS.parent, prefix=".finetune-") as report_root):
        weights_dir, report_dir = Path(weights_root) / ARTIFACTS.name, Path(report_root) / REPORTS.name
        weights_dir.mkdir()
        report_dir.mkdir()
        predictions, digests, results = [], {}, {}
        for symbol, path in paths.items():
            prices, maps = collect_market(path, symbol, development, held_out, control_cfg)
            results[symbol] = {}
            for architecture, model in models.items():
                results[symbol][architecture], scores = evaluate_architecture(
                    symbol, architecture, model, prices, maps, folds, control_slots, fine_cfg, device, weights_dir, digests,
                )
                predictions.append(scores)
                model.cpu()
        pd.concat(predictions, ignore_index=True).to_csv(report_dir / "predictions.csv", index=False)
        write_json(report_dir / "report.json", {**metadata, "symbols": results})
        write_json(weights_dir / "manifest.json", {**metadata, "checkpoint_sha256": digests})
        weights_dir.rename(ARTIFACTS)
        try:
            report_dir.rename(REPORTS)
        except OSError:
            ARTIFACTS.rename(weights_dir)
            raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", required=True, type=Path)
    parser.add_argument("--control-dir", default=CONTROL_REPORTS, type=Path)
    args = parser.parse_args()
    if not torch.cuda.is_available():
        parser.error("CUDA is required for this fine-tuning run")
    run(args.release, args.control_dir)


if __name__ == "__main__":
    main()
