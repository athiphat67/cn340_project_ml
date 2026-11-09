"""Run the two Compact ResNet controls on the three sliding validation folds."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import torch
from torch import nn

from ..cnn_arch.spectral import SpectralNormalizer
from ..session_raw_models.strategy import simulate
from .data import endpoint_prices
from .models import make_model
from .same_bar_stft import INPUTS, cutoff_maps
from .train_afternoon_predeadline import evaluate, observed_market, write_json


ROOT = Path(__file__).parent
CONFIG = ROOT / "same_bar_stft_control.json"
ARTIFACTS = ROOT / "artifacts" / "same_bar_stft_control"
REPORTS = ROOT / "reports" / "same_bar_stft_control"


@dataclass(frozen=True)
class PredictionFold:
    train_dates: np.ndarray
    validation_dates: np.ndarray


def load_config() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def rolling_plan(dates: np.ndarray, config: dict) -> tuple[list[PredictionFold], str]:
    if len(dates) < 20 or not np.all(dates[1:] > dates[:-1]):
        raise ValueError("Expected a sorted, unique calendar with at least 20 dates")
    boundaries = config["split_percent"]
    cuts = [len(dates) * p // 100 for p in boundaries]
    if len(cuts) != 4 or boundaries[0] <= 0 or boundaries[-1] >= 100 or any(np.diff(cuts) <= 0):
        raise ValueError("Expected four increasing internal split boundaries")
    length = cuts[0]
    folds = [PredictionFold(dates[start - length:start], dates[start:stop])
             for start, stop in zip(cuts[:-1], cuts[1:], strict=True)]
    return folds, str(dates[cuts[-1]])


def fit_scaler_for_fold(tensors: np.ndarray, train_rows: np.ndarray, floor: float) -> SpectralNormalizer:
    """Fit Real/Imaginary scales on training rows and preserve the coverage channel."""
    norm = SpectralNormalizer(floor).fit(tensors[train_rows, :2])
    norm.mean = np.concatenate((norm.mean, np.zeros_like(norm.mean[:, :1])), axis=1)
    norm.std = np.concatenate((norm.std, np.ones_like(norm.std[:, :1])), axis=1)
    return norm


def collect_market(path: Path, symbol: str, dates: np.ndarray, holdout_start: str, config: dict
                   ) -> tuple[dict[str, pd.DataFrame], dict[str, dict[tuple[str, str], np.ndarray]]]:
    """Read the development prefix and separate feature eligibility from later labels."""
    next_date = dict(zip(dates[:-1], dates[1:], strict=True))
    session_prices = {session: [] for session in config["sessions"]}
    features: dict[str, dict[tuple[str, str], np.ndarray]] = {name: {} for name in INPUTS}
    for observed in observed_market(path, symbol, holdout_start):
        if observed.empty:
            continue
        days = observed["trade_date"].unique()
        for session, schedule in config["sessions"].items():
            session_prices[session].append(endpoint_prices(observed, schedule, days))
        for history_date, daily in observed.groupby("trade_date", sort=True):
            targets = [("afternoon", history_date)]
            if history_date in next_date:
                targets.append(("morning", next_date[history_date]))
            for session, date in targets:
                for name, tensor in cutoff_maps(daily, date, history_date, session, config).items():
                    features[name][date, session] = tensor
    prices = {}
    for session, blocks in session_prices.items():
        if not blocks:
            raise ValueError(f"No observed market data for {symbol}")
        block = pd.concat(blocks).reindex(dates)
        prices[session] = block.assign(session_return=np.log(block["close"] / block["open"]))
    return prices, features


class FixedAdaptiveMean(nn.Module):
    """Apply the same 3ร—3 adaptive averages with deterministic CUDA gradients."""

    def __init__(self, bins: int, frames: int) -> None:
        super().__init__()
        self.register_buffer("frequency", self._weights(bins), persistent=False)
        self.register_buffer("time", self._weights(frames).T.contiguous(), persistent=False)

    @staticmethod
    def _weights(length: int) -> torch.Tensor:
        groups = torch.arange(3)
        index = torch.arange(length)
        left = groups * length // 3
        right = ((groups + 1) * length + 2) // 3
        members = (index >= left[:, None]) & (index < right[:, None])
        return members.float() / (right - left)[:, None]

    def forward(self, values: torch.Tensor) -> torch.Tensor:
        return self.frequency @ (values @ self.time)


def train_and_score(tensors: np.ndarray, train_rows: np.ndarray, score_rows: np.ndarray,
                    labels: np.ndarray, config: dict, device: torch.device) -> tuple[np.ndarray, list[dict]]:
    if not 0 < labels.sum() < len(labels):
        raise ValueError("Each matched training fold needs both classes")
    cfg = config["training"]
    norm = fit_scaler_for_fold(tensors, train_rows, cfg["normalization_floor"])
    train = torch.from_numpy(norm.transform(tensors[train_rows])).to(device)
    score = torch.from_numpy(norm.transform(tensors[score_rows])).to(device)
    target = torch.tensor(labels, dtype=torch.float32, device=device)
    weight = torch.tensor((len(labels) - labels.sum()) / labels.sum(), dtype=torch.float32, device=device)
    scores, checkpoints = [], []
    for seed in cfg["seeds"]:
        torch.manual_seed(seed)
        model = make_model("resnet", tensors.shape[1], cfg["width"], cfg["dropout"])
        pool = next(index for index, layer in enumerate(model) if isinstance(layer, nn.AdaptiveAvgPool2d))
        model[pool] = FixedAdaptiveMean(*tensors.shape[-2:])
        model.to(device)
        optimizer = torch.optim.AdamW(model.parameters(), lr=cfg["learning_rate"],
                                      weight_decay=cfg["weight_decay"], foreach=False)
        generator = torch.Generator(device=device).manual_seed(seed)
        for _ in range(cfg["epochs"]):
            for rows in torch.randperm(len(train), generator=generator, device=device).split(cfg["batch_size"]):
                optimizer.zero_grad(set_to_none=True)
                logits = model(train[rows]).flatten()
                loss = nn.functional.binary_cross_entropy_with_logits(logits, target[rows], pos_weight=weight)
                loss.backward()
                optimizer.step()
        if not torch.isfinite(loss).item():
            raise ValueError("Nonfinite training loss")
        model.eval()
        with torch.inference_mode():
            scores.append(torch.cat([model(batch).flatten().sigmoid().cpu()
                                     for batch in score.split(cfg["batch_size"])]))
        checkpoints.append({"seed": seed, "state": {key: value.cpu() for key, value in model.state_dict().items()},
                            "mean": torch.from_numpy(norm.mean), "std": torch.from_numpy(norm.std)})
    probabilities = torch.stack(scores).mean(dim=0).numpy()
    if not np.isfinite(probabilities).all():
        raise ValueError("Nonfinite validation scores")
    return probabilities, checkpoints


def trade_metrics(prices: pd.DataFrame, signals: pd.DataFrame) -> dict:
    """Compare both strategies on identical observed starting and ending prices."""
    first = prices.loc[prices["session"].eq("morning") & prices["open"].notna(), "date"].min()
    last = prices.loc[prices["session"].eq("afternoon") & prices["close"].notna(), "date"].max()
    if pd.isna(first) or pd.isna(last) or first >= last:
        raise ValueError("No valid shared XIRR boundaries in the validation window")
    eligible = prices.loc[prices["date"].between(first, last), ["date", "session", "open", "close"]]
    fillable = eligible.loc[eligible["open"].notna(), ["date", "session"]]
    actions = fillable.merge(signals, on=["date", "session"], validate="one_to_one")
    return simulate(eligible, actions)[0]


def validate_symbol(symbol: str, prices: dict[str, pd.DataFrame],
                    maps: dict[str, dict[tuple[str, str], np.ndarray]], folds: list[PredictionFold],
                    config: dict, device: torch.device) -> tuple[dict, list[pd.DataFrame], dict]:
    threshold = config["training"]["threshold"]
    results, predictions, checkpoints = [], [], {}
    full_prices = pd.concat([frame.rename_axis("date").reset_index().assign(session=session)
                             for session, frame in prices.items()], ignore_index=True)
    for number, fold in enumerate(folds, start=1):
        row = {"fold": number, "train_calendar": [str(fold.train_dates[0]), str(fold.train_dates[-1])],
               "validation_calendar": [str(fold.validation_dates[0]), str(fold.validation_dates[-1])], "sessions": {}}
        signals: dict[str, list[pd.DataFrame]] = {name: [] for name in INPUTS}
        for session, endpoints in prices.items():
            available = {name: {date for date, signal_session in maps[name] if signal_session == session}
                         for name in INPUTS}
            common = set.intersection(*available.values())
            fit = endpoints.loc[fold.train_dates, "session_return"].dropna()
            train_dates = fit.index[fit.index.isin(common)]
            val_dates = fold.validation_dates[np.isin(fold.validation_dates, sorted(common))]
            if len(train_dates) == 0 or len(val_dates) == 0:
                raise ValueError(f"Empty matched cohort for {symbol} {session} fold {number}")
            labels = fit.loc[train_dates].gt(0).to_numpy()
            train_rows = np.arange(len(train_dates))
            score_rows = np.arange(len(train_dates), len(train_dates) + len(val_dates))
            summaries = {}
            for name in INPUTS:
                tensors = np.stack([maps[name][date, session] for date in (*train_dates, *val_dates)])
                scores, states = train_and_score(tensors, train_rows, score_rows, labels, config, device)
                score = pd.Series(scores, index=val_dates, name="score_up")
                summaries[name] = evaluate(endpoints.loc[fold.validation_dates], score, threshold)
                decision = score.ge(threshold).rename("up").rename_axis("date").reset_index().assign(session=session)
                signals[name].append(decision)
                predictions.append(decision.assign(symbol=symbol, input=name, fold=number, score_up=scores))
                for state in states:
                    key = f"{symbol}_{session}_{name}_fold{number}_seed{state['seed']}.pt"
                    checkpoints[key] = {**state, "symbol": symbol, "session": session, "input": name,
                                        "training": config["training"], "spectrogram": config["spectrogram"],
                                        "fit_calendar": row["train_calendar"]}
            row["sessions"][session] = {
                "matched_fit_rows": len(train_dates),
                "eligible_before_matching": {name: sum(date in eligible_dates for date in fold.validation_dates)
                                             for name, eligible_dates in available.items()},
                "inputs": summaries,
            }
        price_window = full_prices.loc[full_prices["date"].isin(fold.validation_dates)]
        row["trading"] = {name: trade_metrics(price_window, pd.concat(parts, ignore_index=True))
                          for name, parts in signals.items()}
        results.append(row)
        print(symbol, "fold", number, json.dumps(row, allow_nan=False), flush=True)
    validation_dates = np.concatenate([fold.validation_dates for fold in folds])
    price_window = full_prices.loc[full_prices["date"].isin(validation_dates)]
    stitched = pd.concat(predictions, ignore_index=True)
    combined = {}
    for name, stream in stitched.groupby("input"):
        combined[name] = {"trading": trade_metrics(price_window, stream[["date", "session", "up"]]),
                          "sessions": {}}
        for session, rows in stream.groupby("session"):
            scores = rows.set_index("date")["score_up"]
            combined[name]["sessions"][session] = evaluate(prices[session].loc[validation_dates], scores, threshold)
    return {"folds": results, "stitched_validation": combined}, predictions, checkpoints


def implementation_hashes() -> dict[str, str]:
    dependencies = (
        "../build_session_stft.py", "../cnn_arch/models.py", "../cnn_arch/spectral.py",
        "../session_raw_models/strategy.py", "data.py", "models.py", "predict_live.py",
        "train_afternoon_predeadline.py", "same_bar_stft.py", "run_same_bar_stft_control.py",
    )
    return {name: hashlib.sha256((ROOT / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for name in dependencies}


def write_run(report: dict, predictions: list[pd.DataFrame], checkpoints: dict) -> None:
    ARTIFACTS.parent.mkdir(parents=True, exist_ok=True)
    REPORTS.parent.mkdir(parents=True, exist_ok=True)
    with (TemporaryDirectory(dir=ARTIFACTS.parent, prefix=".same-bar-") as weights_root,
          TemporaryDirectory(dir=REPORTS.parent, prefix=".same-bar-") as report_root):
        weights = Path(weights_root) / ARTIFACTS.name
        metrics = Path(report_root) / REPORTS.name
        weights.mkdir()
        metrics.mkdir()
        hashes = {}
        for filename, checkpoint in checkpoints.items():
            path = weights / filename
            torch.save(checkpoint, path)
            with path.open("rb") as payload:
                hashes[filename] = hashlib.file_digest(payload, "sha256").hexdigest()
        pd.concat(predictions, ignore_index=True).to_csv(metrics / "predictions.csv", index=False)
        write_json(metrics / "report.json", report)
        manifest = {key: report[key] for key in ("config", "sources", "input_release", "implementation_sha256")}
        write_json(weights / "manifest.json", {**manifest, "checkpoint_sha256": hashes})
        weights.rename(ARTIFACTS)
        try:
            metrics.rename(REPORTS)
        except OSError:
            ARTIFACTS.rename(weights)
            raise


def run(release: Path, device: torch.device) -> None:
    from pyarrow.parquet import read_table

    if device.type == "cuda":
        os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    torch.use_deterministic_algorithms(True)
    torch.backends.cudnn.benchmark = False
    config = load_config()
    if ARTIFACTS.exists() or REPORTS.exists():
        raise FileExistsError("Same-bar control outputs already exist")
    paths, sources, dates = {}, {}, set()
    for symbol in config["symbols"]:
        matches = list((release / "1m").glob(f"{symbol}_1M_*.parquet"))
        if len(matches) != 1:
            raise ValueError(f"Expected exactly one M1 Parquet file for {symbol}")
        path = matches[0]
        paths[symbol] = path
        days = read_table(path, columns=["trade_date"])["trade_date"].unique().to_pylist()
        dates.update(str(day) for day in days if str(day) < config["partial_date"])
        with path.open("rb") as source:
            sources[symbol] = {"file": path.name, "sha256": hashlib.file_digest(source, "sha256").hexdigest()}
    calendar = np.asarray(sorted(dates))
    folds, holdout_start = rolling_plan(calendar, config)
    development = calendar[calendar < holdout_start]
    report = {"config": config, "sources": sources, "input_release": release.name,
              "implementation_sha256": implementation_hashes(), "historical_receipt_proxy": "bar_end",
              "calendar": "union_of_master_trade_dates", "held_out_start": holdout_start,
              "held_out_dates": len(calendar) - len(development), "test_scored": False,
              "torch": torch.__version__, "device": str(device),
              "gpu": torch.cuda.get_device_name(device) if device.type == "cuda" else None,
              "cudnn_enabled": device.type == "cuda" and torch.backends.cudnn.enabled,
              "deterministic_algorithms": torch.are_deterministic_algorithms_enabled(),
              "cublas_workspace": os.environ.get("CUBLAS_WORKSPACE_CONFIG") if device.type == "cuda" else None,
              "symbols": {}}
    rows, states = [], {}
    for symbol, path in paths.items():
        prices, maps = collect_market(path, symbol, development, holdout_start, config)
        report["symbols"][symbol], predictions, checkpoints = validate_symbol(symbol, prices, maps, folds, config, device)
        rows.extend(predictions)
        states.update(checkpoints)
    write_run(report, rows, states)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", required=True, type=Path)
    parser.add_argument("--device", choices=("cuda", "cpu"), default="cuda")
    parser.add_argument("--disable-cudnn", action="store_true", help="Use CUDA convolution kernels without cuDNN")
    args = parser.parse_args()
    if args.device == "cuda" and not torch.cuda.is_available():
        parser.error("CUDA is required by default and was not detected")
    if args.disable_cudnn:
        torch.backends.cudnn.enabled = False
    run(args.release, torch.device(args.device))


if __name__ == "__main__":
    main()
