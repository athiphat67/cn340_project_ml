"""Fit and replay the 12:59 afternoon shadow candidates on the M1 release."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn

from ..build_session_stft import TIMEZONE
from ..cnn_arch.spectral import SpectralNormalizer
from .afternoon_morning_1259 import ARTIFACTS, CONTEXT_COLUMNS, load_contract, morning_features
from .context import fit_scaler, scale
from .data import endpoint_prices
from .models import make_model
from .predict_live import BAR_COLUMNS, observed_snapshot


REPORTS = ARTIFACTS.parent.parent / "reports" / ARTIFACTS.name


def observed_market(path: Path, symbol: str, partial_date: str) -> Iterator[pd.DataFrame]:
    """Validate complete day blocks without materializing the full M1 release."""
    from pyarrow.parquet import ParquetFile

    columns = [column for column in BAR_COLUMNS if column != "available_at"]
    def validate(raw: pd.DataFrame) -> pd.DataFrame:
        if not raw["symbol"].eq(symbol).all():
            raise ValueError(f"Incorrect symbol in {path.name}")
        for field in ("timestamp", "bar_end"):
            clock = pd.to_datetime(raw[field], utc=True).dt.tz_convert(TIMEZONE)
            raw[field] = clock.dt.strftime("%Y-%m-%dT%H:%M:%S+07:00")
        if not raw["timestamp"].str[:10].eq(raw["trade_date"]).all():
            raise ValueError(f"Trade date mismatch in {path.name}")
        raw[["open", "high", "low", "close"]] = raw[["open", "high", "low", "close"]].astype(float)
        raw["available_at"] = raw["bar_end"]  # Historical first-receipt proxy.
        dates = raw["trade_date"].unique()
        return observed_snapshot(raw, symbol, dates, pd.Timestamp(f"{dates[-1]}T23:59", tz=TIMEZONE))

    carry = None
    for batch in ParquetFile(path).iter_batches(batch_size=16_384, columns=["trade_date", *columns]):
        raw = batch.to_pandas()
        raw["trade_date"] = raw["trade_date"].astype(str)
        raw = raw.loc[raw["trade_date"].lt(partial_date)]
        if carry is not None:
            raw = pd.concat([carry, raw], ignore_index=True)
        if raw.empty:
            continue
        if not raw["timestamp"].is_monotonic_increasing:
            raise ValueError(f"Expected chronologically ordered bars in {path.name}")
        last_date = raw["trade_date"].eq(raw["trade_date"].iloc[-1])
        carry = raw.loc[last_date].copy()
        if not last_date.all():
            yield validate(raw.loc[~last_date].copy())
    if carry is not None:
        yield validate(carry)


def prepare_market(blocks: Iterator[pd.DataFrame], dates: np.ndarray, symbol: str, contract: dict
                   ) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    am_prices, pm_prices, feature_rows = [], [], {}
    spectra, contexts = [], []
    end = contract["morning"]["exit"]
    for observed in blocks:
        days = observed["trade_date"].unique()
        am_prices.append(endpoint_prices(observed, contract["morning"], days))
        pm_prices.append(endpoint_prices(observed, contract["afternoon"], days))
        morning_bars = observed.loc[observed["bar_end"].str[11:16].le(end)]
        for date, daily in morning_bars.groupby("trade_date", sort=True):
            inputs = morning_features(daily, symbol, date, contract)
            if inputs is not None:
                spectrum, context = inputs
                feature_rows[date] = len(spectra)
                spectra.append(spectrum[0])
                contexts.append(context.iloc[0].to_numpy(dtype=float))
    if not spectra:
        raise ValueError(f"No eligible morning inputs for {symbol}")
    morning = pd.concat(am_prices).reindex(dates)
    afternoon = pd.concat(pm_prices).reindex(dates)
    slots = afternoon.assign(
        session_return=np.log(afternoon["close"] / afternoon["open"]),
        holding_return=np.log(morning["open"].shift(-1) / afternoon["open"]),
        holding_resolves_on=pd.Series(dates, index=dates).shift(-1),
        feature_row=[feature_rows.get(date, -1) for date in dates],
    )
    return slots, np.stack(spectra), np.stack(contexts)


def fit_weights(fit: pd.DataFrame, before: str, symbol: str, cfg: dict
                ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Build the direction and optional holding weights strictly within a fit prefix."""
    direction = fit["session_return"].gt(0).to_numpy()
    if not direction.any() or direction.all():
        raise ValueError("Both direction classes are required in each fit")
    direction_weight = np.where(direction, (~direction).sum() / direction.sum(), 1.0)
    held = fit["holding_return"].where(fit["holding_resolves_on"].lt(before)).to_numpy(dtype=float)
    resolved = np.isfinite(held)
    hold_weight = np.zeros(len(fit))
    if symbol == "KBANK":
        spec = cfg["kbank_return_weighting"]
        magnitude = fit["session_return"].abs().to_numpy()
        raw = 1 + spec["strength"] * np.minimum(magnitude / np.median(magnitude[magnitude > 0]), spec["cap"])
        for label in (direction, ~direction):
            direction_weight[label] *= raw[label] / raw[label].mean()
        magnitude = np.abs(held[resolved])
        if (magnitude > 0).any():
            scaled = np.minimum(magnitude / np.median(magnitude[magnitude > 0]), cfg["kbank_holding_loss"]["cap"])
            hold_weight[resolved] = scaled / scaled.mean()
    return direction_weight, held > 0, hold_weight, resolved


def fit_and_score(slots: pd.DataFrame, spectra: np.ndarray, context: np.ndarray, *, symbol: str,
                  start: str, stop: str | None, contract: dict, device: torch.device
                  ) -> tuple[pd.Series, list[dict], int]:
    cfg = contract["training"]
    eligible = slots["feature_row"].ge(0)
    fit = slots.loc[eligible & slots["session_return"].notna() & (slots.index < start)]
    score = slots.loc[eligible & (slots.index >= start)]
    if stop is not None:
        score = score.loc[score.index < stop]
    if fit.empty or score.empty:
        raise ValueError(f"Empty fit or scoring segment for {symbol} starting {start}")
    fit_rows, score_rows = fit["feature_row"].to_numpy(), score["feature_row"].to_numpy()
    norm = SpectralNormalizer(cfg["normalization_floor"]).fit(spectra[fit_rows])
    context_mean, context_std = fit_scaler(context[fit_rows])

    def tensor(values: np.ndarray) -> torch.Tensor:
        return torch.tensor(values, dtype=torch.float32, device=device)

    x, x_score = tensor(norm.transform(spectra[fit_rows])), tensor(norm.transform(spectra[score_rows]))
    c = tensor(scale(context[fit_rows], context_mean, context_std))
    c_score = tensor(scale(context[score_rows], context_mean, context_std))
    y = tensor(fit["session_return"].gt(0).to_numpy())
    weight, hold_label, hold_weight, resolved = map(tensor, fit_weights(fit, start, symbol, cfg))
    batch_size = cfg["batch_size"]
    microbatch = min(batch_size, cfg["cuda_microbatch_size"]) if device.type == "cuda" else batch_size
    all_scores, states = [], []
    for seed in cfg["seeds"]:
        torch.manual_seed(seed)
        base = make_model("resnet", spectra.shape[1], cfg["width"], cfg["dropout"])
        direction = base[-1]
        branch = nn.Sequential(nn.Linear(len(CONTEXT_COLUMNS), cfg["context_width"]), nn.ReLU(),
                               nn.Linear(cfg["context_width"], direction.in_features))
        model = nn.ModuleDict({"features": base[:-1], "direction": direction, "context": branch}).to(device)
        optimizer = torch.optim.AdamW(model.parameters(), lr=cfg["learning_rate"], weight_decay=cfg["weight_decay"],
                                      foreach=False)
        generator = torch.Generator(device=device).manual_seed(seed)
        for _ in range(cfg["epochs"]):
            for batch in torch.randperm(len(x), device=device, generator=generator).split(batch_size):
                optimizer.zero_grad(set_to_none=True)
                holding_count = resolved[batch].sum().clamp_min(1)
                for rows in batch.split(microbatch):
                    hidden = model["features"](x[rows]) + model["context"](c[rows])
                    logits = model["direction"](hidden).squeeze(-1)
                    bce = nn.functional.binary_cross_entropy_with_logits
                    loss = (bce(logits, y[rows], reduction="none") * weight[rows]).sum() / len(batch)
                    if symbol == "KBANK":
                        penalty = bce(logits, hold_label[rows], reduction="none") * hold_weight[rows]
                        loss = loss + cfg["kbank_holding_loss"]["weight"] * penalty.sum() / holding_count
                    loss.backward()
                optimizer.step()
        if not torch.isfinite(loss).item():
            raise ValueError("Nonfinite training loss")
        model.eval()
        with torch.inference_mode():
            probabilities = []
            for sx, sc in zip(x_score.split(microbatch), c_score.split(microbatch), strict=True):
                hidden = model["features"](sx) + model["context"](sc)
                probabilities.append(model["direction"](hidden).squeeze(-1).sigmoid().cpu())
            all_scores.append(torch.cat(probabilities))
        states.append({
            "state": {key: value.cpu() for key, value in model.state_dict().items()},
            "cfg": cfg, "auxiliary_weight": 0.0, "seed": seed, "mean": torch.from_numpy(norm.mean),
            "std": torch.from_numpy(norm.std), "context_columns": list(CONTEXT_COLUMNS),
            "context_width": cfg["context_width"], "context_mean": torch.from_numpy(context_mean),
            "context_std": torch.from_numpy(context_std),
        })
    mean = torch.stack(all_scores).mean(0).numpy()
    if not np.isfinite(mean).all():
        raise ValueError("Nonfinite replay scores")
    return pd.Series(mean, index=score.index, name="score_up"), states, len(fit)


def evaluate(slots: pd.DataFrame, scores: pd.Series, threshold: float) -> dict:
    joined = slots.join(scores)
    checked = joined.loc[joined["score_up"].notna() & joined["session_return"].notna()]
    actual, decision = checked["session_return"].gt(0), checked["score_up"].ge(threshold)
    tp, tn = int((actual & decision).sum()), int((~actual & ~decision).sum())
    fp, fn = int((~actual & decision).sum()), int((actual & ~decision).sum())
    up_recall = tp / (tp + fn) if tp + fn else None
    not_up_recall = tn / (tn + fp) if tn + fp else None
    return {
        "start": slots.index[0], "end": slots.index[-1], "dates": len(slots),
        "forecasts": len(scores), "forecast_coverage": len(scores) / len(slots), "scored": len(checked),
        "actual_up": tp + fn, "actual_not_up": tn + fp, "predicted_up": tp + fp,
        "balanced_accuracy": (up_recall + not_up_recall) / 2 if up_recall is not None and not_up_recall is not None else None,
        "up_recall": up_recall, "not_up_recall": not_up_recall,
        "f1_up": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
    }


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def run(release: Path, device: torch.device) -> None:
    from pyarrow.parquet import read_table

    contract = load_contract()
    if ARTIFACTS.exists() or REPORTS.exists():
        raise FileExistsError("Afternoon training outputs already exist")
    sources, paths_by_symbol, day_sets = {}, {}, []
    partial_date = contract["training"]["partial_date"]
    for symbol in contract["models"]:
        paths = list((release / "1m").glob(f"{symbol}_1M_*.parquet"))
        if len(paths) != 1:
            raise ValueError(f"Expected exactly one M1 Parquet file for {symbol}")
        path = paths[0]
        paths_by_symbol[symbol] = path
        days = read_table(path, columns=["trade_date"])["trade_date"].unique().to_pylist()
        day_sets.append([str(day) for day in days if str(day) < partial_date])
        with path.open("rb") as source:
            sources[symbol] = {"file": path.name, "sha256": hashlib.file_digest(source, "sha256").hexdigest()}
    dates = np.unique(np.concatenate(day_sets))
    cuts = [dates[len(dates) * p // 100] for p in contract["training"]["boundaries"]]
    windows = list(zip(cuts, [*cuts[1:], None], strict=True))
    manifest = {"contract": contract, "sources": sources, "models": {}}
    report = {"contract": contract["contract_id"], "target_kind": contract["target_kind"],
              "historical_receipt_proxy": "bar_end", "calendar": "union_of_master_trade_dates",
              "evaluation_kind": "historical_replay_not_blind_forward_test",
              "torch": torch.__version__, "device": str(device),
              "gpu": torch.cuda.get_device_name(device) if device.type == "cuda" else None,
              "cudnn_enabled": device.type == "cuda" and torch.backends.cudnn.enabled, "models": {}}
    exports, forecasts = {}, {}
    for symbol, spec in contract["models"].items():
        blocks = observed_market(paths_by_symbol[symbol], symbol, partial_date)
        slots, spectra, context = prepare_market(blocks, dates, symbol, contract)
        if spectra.shape[1] != spec["channels"]:
            raise ValueError(f"Unexpected channel count for {symbol}")
        results, score_blocks = [], []
        for fold, (start, stop) in enumerate(windows, start=1):
            scores, states, n_fit = fit_and_score(slots, spectra, context, symbol=symbol, start=start, stop=stop,
                                                   contract=contract, device=device)
            period = slots.loc[slots.index >= start] if stop is None else slots.loc[(slots.index >= start) & (slots.index < stop)]
            metrics = evaluate(period, scores, spec["threshold"])
            results.append({**metrics, "fit_rows": n_fit, "fold": fold if stop else None})
            score_blocks.append(scores.to_frame().assign(period=f"fold_{fold}" if stop else "historical_test"))
            print(symbol, score_blocks[-1]["period"].iloc[0], metrics, flush=True)
        exports[symbol] = states
        forecasts[symbol] = slots[["open", "close", "session_return"]].join(pd.concat(score_blocks)).loc[dates >= cuts[0]]
        report["models"][symbol] = {"validation": results[:-1], "historical_test": results[-1],
                                    "threshold": spec["threshold"]}
    ARTIFACTS.mkdir(parents=True)
    REPORTS.mkdir(parents=True)
    for symbol, states in exports.items():
        checksums = {}
        for state in states:
            path = ARTIFACTS / f"{symbol}_{state['seed']}.pt"
            torch.save(state, path)
            checksums[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest["models"][symbol] = {"candidate": f"{symbol}_afternoon_1259_signed_stft",
                                      "fitted_before": cuts[-1], "checkpoint_sha256": checksums}
        forecasts[symbol].to_csv(REPORTS / f"{symbol}_predictions.csv", index_label="date")
    write_json(REPORTS / "report.json", report)
    write_json(ARTIFACTS / "manifest.json", manifest)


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
