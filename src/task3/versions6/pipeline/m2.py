"""Task 3 v6 M2: first end-to-end run of the D9 network on every fold x seed.

Trains hybrid, image-only and numbers-only (D6) on the pooled KBANK + ADVANC rows, one model
per (mode, outer fold, seed). All fitting uses the fold's inner-train; inner-val only stops
training; outer validation is predicted once and never used to choose anything (D8).

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions6.pipeline.m2 \
        --config src/task3/versions6/configs/m2.yaml --run-id v6-m2-YYYYMMDD-a
"""

from __future__ import annotations

import argparse
import copy
import json
from datetime import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
import yaml
from torch import nn

from src.task3.versions6.pipeline.features import FEATURE_NAMES, build_f0
from src.task3.versions6.pipeline.images import (
    ImageSpec,
    day_window,
    spectrogram_image,
    volume_image,
    volume_window,
)
from src.task3.versions6.pipeline.m0 import _read_development, build_symbol, load_population
from src.task3.versions6.pipeline.m1 import (
    KEYS,
    build_labels,
    evaluate_gates,
    inner_split,
    last_close_at_cutoff,
    score,
)
from src.task3.versions6.pipeline.model import SpectrogramNet

MODES = ("hybrid", "image", "numbers")


def _day_images(bars: pd.DataFrame, spec: ImageSpec) -> dict:
    """1-day image of every day that has bars; days that cannot be built are absent (H3 prior days)."""
    images = {}
    for day, rows in bars.groupby("trade_date", sort=False):
        try:
            images[day] = spectrogram_image(day_window(rows, spec).returns, spec)
        except ValueError:
            pass
    return images


def _volume_images(bars: pd.DataFrame, population: pd.DataFrame, spec: ImageSpec, eps: float) -> np.ndarray:
    by_day = {day: rows for day, rows in bars.groupby("trade_date", sort=False)}
    return np.stack([volume_image(volume_window(by_day[o], spec), spec, eps) for o in population["origin"]])


def _prior_day_stack(bars: pd.DataFrame, population: pd.DataFrame, spec: ImageSpec, calendar: list[str],
                     days: int) -> tuple[np.ndarray, np.ndarray]:
    """(N, days, 17, 27) images of t-days+1 .. t by SET calendar, and an (N, days) mask of absent days (H3)."""
    available = _day_images(bars, spec)
    position = {day: i for i, day in enumerate(calendar)}
    stack = np.zeros((len(population), days, spec.shape[0], spec.shape[1]), dtype=np.float32)
    missing = np.zeros((len(population), days), dtype=bool)
    for row, origin in enumerate(population["origin"]):
        for slot in range(days):
            index = position[str(origin)] - (days - 1 - slot)
            day = pd.Timestamp(calendar[index]).date() if index >= 0 else None
            if day in available:
                stack[row, slot] = available[day]
            else:
                missing[row, slot] = True
    return stack, missing


def _peer_rows(root: str, population: pd.DataFrame, spec: ImageSpec, cutoff: time,
               flags: list[float]) -> dict[str, Any]:
    """Rows of the peer stocks: training-only in H4, scored as unseen stocks in M4. `flags` are the
    symbol columns given to every peer row. Official close = the closing_label bar's close, which
    equals official_daily on every day KBANK / ADVANC have one (M3 check: 0 mismatches)."""
    images, numbers, frames, counts = [], [], [], {}
    for path in sorted(Path(root).glob("*_1m.parquet")):
        symbol = path.name.split("_")[0]
        bars = _read_development(path)
        closing = bars.loc[bars["session"] == "closing_label"].sort_values("timestamp")
        official = closing.groupby("trade_date")["close"].last().astype(float)
        daily = pd.DataFrame({"symbol": symbol, "trade_date": official.index, "close": official.to_numpy()})
        f0 = build_f0(bars, daily, symbol, cutoff)
        days = set(bars["trade_date"].unique())
        keep = [bool(o in days and o in f0.index and np.isfinite(f0.loc[o].to_numpy()).all() and t in official.index)
                for o, t in zip(population["origin"], population["target"])]
        sub = population[keep].reset_index(drop=True)
        counts[symbol] = len(sub)
        if sub.empty:
            continue
        images.append(build_symbol(bars, sub, spec)[0])
        numbers.append(np.column_stack([f0.reindex(sub["origin"]).to_numpy(dtype=np.float64),
                                        np.tile(np.asarray(flags, dtype=np.float64), (len(sub), 1))]))
        frames.append(build_labels(bars, daily, sub.assign(validation_fold=-1), symbol, cutoff))
    return {"image": np.concatenate(images).astype(np.float32), "numbers": np.concatenate(numbers),
            "frame": pd.concat(frames, ignore_index=True), "rows_per_peer": counts}


def _spec(config: dict[str, Any]) -> ImageSpec:
    img = config["image"]
    return ImageSpec(cutoff=time.fromisoformat(img["cutoff"]), window=img["window"],
                     stft_window=img["stft_window"], hop=img["hop"], eps=img["eps"])


def assemble(config: dict[str, Any]) -> dict[str, Any]:
    """Rows of the target symbols stacked: images, raw numbers (F0 + symbol flag), y and the label frame.

    Config switches, one per M3 hypothesis: image.volume (H2), image.days (H3), peers (H4)."""
    cutoff = time.fromisoformat(config["label"]["cutoff"])
    img = config["image"]
    spec = _spec(config)
    population = load_population(config)
    root = Path(config["data"]["snapshot_root"])
    daily = _read_development(root / "official_daily.parquet")
    calendar = json.loads(Path(config["data"]["calendar"]["path"]).read_text())["dates"]
    peers = config.get("peers")
    images, numbers, frames, missing = [], [], [], []
    for flag, symbol in enumerate(config["symbols"]):
        bars = _read_development(root / f"intraday_{symbol}.parquet")
        labels = build_labels(bars, daily, population, symbol, cutoff)
        image, _ = build_symbol(bars, population, spec)
        f0 = build_f0(bars, daily, symbol, cutoff).reindex(population["origin"])
        if f0.isna().any().any():  # a technical failure to report, never a row to drop (D6)
            raise ValueError(f"{symbol}: F0 missing on {int(f0.isna().any(axis=1).sum())} origins")
        if img.get("volume"):
            image = np.stack([image, _volume_images(bars, population, spec, img["volume_eps"])], axis=1)
            missing.append(np.zeros((len(image), 2), dtype=bool))
        elif img.get("days", 1) > 1:
            image, gone = _prior_day_stack(bars, population, spec, calendar, img["days"])
            missing.append(gone)
        images.append(image)
        columns = [f0.to_numpy(dtype=np.float64), np.full((len(f0), 1), float(flag))]
        if peers:  # two symbol columns: is_ADVANC, is_peer
            columns.append(np.zeros((len(f0), 1)))
        numbers.append(np.column_stack(columns))
        frames.append(labels.assign(is_peer=False))
    names = FEATURE_NAMES + (["is_second_symbol", "is_peer"] if peers else ["symbol_flag"])
    data = {"image": np.concatenate(images).astype(np.float32), "numbers": np.concatenate(numbers),
            "frame": pd.concat(frames, ignore_index=True), "feature_names": names}
    if missing:
        data["missing"] = np.concatenate(missing)
    if peers:
        extra = _peer_rows(peers["root"], population, spec, cutoff, [0.0, 1.0])
        data["image"] = np.concatenate([data["image"], extra["image"]])
        data["numbers"] = np.concatenate([data["numbers"], extra["numbers"]])
        data["frame"] = pd.concat([data["frame"], extra["frame"].assign(is_peer=True)], ignore_index=True)
        data["rows_per_peer"] = extra["rows_per_peer"]
    return data


def _tensor(array: np.ndarray) -> torch.Tensor:
    return torch.as_tensor(np.ascontiguousarray(array), dtype=torch.float32)


def hl_gauss(hl: dict[str, Any]) -> tuple[torch.Tensor, float]:
    """Bin edges over the y range and the Gaussian sigma of the H6 label (D1a)."""
    edges = torch.linspace(hl["lo"], hl["hi"], hl["bins"] + 1, dtype=torch.float64)
    return edges, hl["sigma_ratio"] * (hl["hi"] - hl["lo"]) / hl["bins"]


def hl_gauss_targets(y: np.ndarray, hl: dict[str, Any]) -> np.ndarray:
    """Gaussian around y integrated over each bin, renormalised; y beyond the range is clipped to it."""
    edges, sigma = hl_gauss(hl)
    centre = torch.as_tensor(np.clip(y, hl["lo"], hl["hi"]), dtype=torch.float64)[:, None]
    cdf = torch.special.ndtr((edges[None] - centre) / sigma)
    probs = cdf[:, 1:] - cdf[:, :-1]
    return (probs / probs.sum(dim=1, keepdim=True)).numpy()


def fit_predict(data: dict[str, Any], train: np.ndarray, val: np.ndarray, test: np.ndarray,
                mode: str, seed: int, cfg: dict[str, Any],
                extra: tuple[np.ndarray, np.ndarray] | None = None) -> dict[str, Any]:
    """Fit on inner-train `train`, early-stop on `val`, return y-hat for `test` plus diagnostics.

    `extra` = raw (image, numbers) of rows outside `data` (M4 unseen peers); they are scaled with the
    same inner-train statistics and predicted by the same stopped network as `test`."""
    image, numbers, y = data["image"], data["numbers"], data["frame"]["y"].to_numpy(dtype=np.float64)
    channels = image.ndim == 4  # H2 / H3: (N, C, 17, 27); M2 keeps the (N, 17, 27) path untouched
    missing = data.get("missing")
    if channels:
        stats = [(image[r, c].mean(axis=(0, 2)), image[r, c].std(axis=(0, 2)))
                 for c in range(image.shape[1])
                 for r in [train[~missing[train, c]] if missing is not None else train]]
        row_mean = np.stack([m for m, _ in stats])[None, :, :, None]
        row_std = np.stack([sd for _, sd in stats])[None, :, :, None] + 1e-8
    else:
        row_mean = image[train].mean(axis=(0, 2), keepdims=True)
        row_std = image[train].std(axis=(0, 2), keepdims=True) + 1e-8
    num_mean, num_std = numbers[train].mean(axis=0), numbers[train].std(axis=0) + 1e-8
    head = cfg.get("head", "regression")
    hl = cfg.get("hl_gauss")
    # regression: y / std, no mean shift so y-hat = 0 stays B0 · hlgauss: raw y, the bins are in log-return units
    y_scale = float(y[train].std()) if head == "regression" else 1.0

    def prep(rows: np.ndarray) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        x = (image[rows] - row_mean) / row_std
        if channels:
            if missing is not None:
                x[missing[rows]] = 0.0  # an absent day is the training mean after standardising
        else:
            x = x[:, None]
        return (_tensor(x),
                _tensor((numbers[rows] - num_mean) / num_std),
                _tensor(y[rows] / y_scale if head == "regression" else hl_gauss_targets(y[rows], hl)))

    (xi_tr, xn_tr, y_tr), (xi_va, xn_va, y_va), (xi_te, xn_te, _) = prep(train), prep(val), prep(test)
    torch.manual_seed(seed)
    net = SpectrogramNet(mode, n_numbers=numbers.shape[1], n_out=1 if head == "regression" else hl["bins"],
                         n_channels=image.shape[1] if channels else 1)
    opt = torch.optim.AdamW(net.parameters(), lr=cfg["lr"], weight_decay=cfg["weight_decay"])
    if head == "regression":
        loss_fn = nn.MSELoss()
    else:
        loss_fn = lambda out, target: -(target * torch.log_softmax(out, dim=1)).sum(dim=1).mean()
        centers = ((hl_gauss(hl)[0][:-1] + hl_gauss(hl)[0][1:]) / 2).to(torch.float32)
    generator = torch.Generator().manual_seed(seed)
    best, best_state, best_epoch = float("inf"), copy.deepcopy(net.state_dict()), 0
    for epoch in range(cfg["max_epochs"]):
        net.train()
        order = torch.randperm(len(y_tr), generator=generator)
        for start in range(0, len(order), cfg["batch_size"]):
            batch = order[start:start + cfg["batch_size"]]
            if len(batch) < 2:  # BatchNorm needs >1 row
                continue
            opt.zero_grad()
            loss_fn(net(xi_tr[batch], xn_tr[batch]), y_tr[batch]).backward()
            opt.step()
        net.eval()
        with torch.no_grad():
            val_loss = float(loss_fn(net(xi_va, xn_va), y_va))
        if val_loss < best:
            best, best_state, best_epoch = val_loss, copy.deepcopy(net.state_dict()), epoch
        elif epoch - best_epoch >= cfg["patience"]:
            break
    net.load_state_dict(best_state)
    net.eval()
    decode = lambda out: (out.numpy().astype(np.float64) * y_scale if head == "regression"
                          else (torch.softmax(out, dim=1) @ centers).numpy().astype(np.float64))
    with torch.no_grad():
        y_hat = decode(net(xi_te, xn_te))
        y_hat_extra = None
        if extra is not None:
            if channels and missing is not None:
                raise ValueError("extra rows are not supported with absent-day channels")
            xe = (extra[0] - row_mean) / row_std
            y_hat_extra = decode(net(_tensor(xe if channels else xe[:, None]),
                                     _tensor((extra[1] - num_mean) / num_std)))
    # "zero" baseline: y-hat = 0 for regression; the training-label average distribution for HL-Gauss
    zero_loss = (float(np.mean(y_va.numpy() ** 2)) if head == "regression"
                 else float(-(y_va * torch.log(y_tr.mean(dim=0, keepdim=True).clamp_min(1e-12))).sum(dim=1).mean()))
    state = {"state_dict": copy.deepcopy(net.state_dict()), "mode": mode, "head": head, "n_numbers": numbers.shape[1],
             "n_out": 1 if head == "regression" else hl["bins"], "n_channels": image.shape[1] if channels else 1,
             "row_mean": row_mean, "row_std": row_std, "num_mean": num_mean, "num_std": num_std, "y_scale": y_scale}
    return {"y_hat": y_hat, "y_hat_extra": y_hat_extra, "state": state, "epochs_run": epoch + 1, "best_epoch": best_epoch,
            "inner_val_mse": best, "inner_val_zero_mse": zero_loss,
            "parameters": int(sum(p.numel() for p in net.parameters())), "y_scale": y_scale}


def predict_from_state(state: dict[str, Any], image: np.ndarray, numbers: np.ndarray) -> np.ndarray:
    """y-hat of a stopped network saved by `fit_predict` (M5 stage B), same scaling as at fit time."""
    if state["head"] != "regression":
        raise ValueError("M5 scores the M2 regression head only")
    net = SpectrogramNet(state["mode"], n_numbers=state["n_numbers"], n_out=state["n_out"],
                         n_channels=state["n_channels"])
    net.load_state_dict(state["state_dict"])
    net.eval()
    x = (image - state["row_mean"]) / state["row_std"]
    with torch.no_grad():
        out = net(_tensor(x if image.ndim == 4 else x[:, None]),
                  _tensor((numbers - state["num_mean"]) / state["num_std"]))
    return out.numpy().astype(np.float64) * state["y_scale"]


def mean_score(scores: list[dict[str, Any]]) -> dict[str, Any]:
    """Seed-mean of a stochastic comparator, in the layout evaluate_gates expects."""
    def avg(path: tuple[str, ...], key: str) -> float:
        return float(np.mean([_dig(s, path)[key] for s in scores]))
    return {"pooled": {k: avg(("pooled",), k) for k in ("rmse", "mae")},
            "folds": {f: {"rmse": avg(("folds", f), "rmse")} for f in scores[0]["folds"]}}


def _dig(obj: dict[str, Any], path: tuple[str, ...]) -> dict[str, Any]:
    for key in path:
        obj = obj[key]
    return obj


def run(config_path: Path, run_id: str) -> dict[str, Any]:
    config = yaml.safe_load(config_path.read_text())
    out = Path(config["artifacts"]["root"]) / run_id / config["milestone"].lower()
    if out.exists():
        raise FileExistsError(f"run output already exists: {out}")
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(1)
    data = assemble(config)
    frame = data["frame"]
    folds = json.loads(Path(config["population"]["fold_manifest"]).read_text())["folds"]
    cfg = config["train"]
    scored = config.get("score_peers")  # M4: peers never trained on, scored on the outer-validation days
    peers = (_peer_rows(scored["root"], load_population(config), _spec(config),
                        time.fromisoformat(config["label"]["cutoff"]), [scored["symbol_flag"]]) if scored else None)
    out.mkdir(parents=True)

    records, runs, peer_records = [], [], []
    for fold in folds:
        parts = inner_split(fold["train_dates"], config["inner_split"]["val_share"],
                            config["inner_split"]["gap_sessions"])
        # peer rows (H4) are training-only; early stopping and scoring see KBANK / ADVANC only
        on = lambda dates: frame["origin"].isin(pd.to_datetime(dates).date).to_numpy()
        target = ~frame["is_peer"].to_numpy(dtype=bool)
        rows = {"train": np.flatnonzero(on(parts["inner_train"])),
                "val": np.flatnonzero(on(parts["inner_val"]) & target),
                "test": np.flatnonzero(on(fold["validation_dates"]) & target)}
        peer_rows = (np.flatnonzero(peers["frame"]["origin"].isin(pd.to_datetime(fold["validation_dates"]).date)
                                    .to_numpy()) if peers else None)
        for mode in MODES:
            for seed in config["seeds"]:
                result = fit_predict(data, rows["train"], rows["val"], rows["test"], mode, seed, cfg,
                                     extra=(peers["image"][peer_rows], peers["numbers"][peer_rows]) if peers else None)
                if peers:
                    peer_records.append(peers["frame"].iloc[peer_rows][["symbol", "origin", "target", "last_close",
                                                                        "target_close", "y"]]
                                        .assign(fold=fold["fold_id"], mode=mode, seed=seed, y_hat=result["y_hat_extra"]))
                test = frame.iloc[rows["test"]]
                records.append(test[KEYS + ["last_close", "target_close"]].assign(
                    mode=mode, seed=seed,
                    predicted=test["last_close"].to_numpy() * np.exp(result["y_hat"])))
                runs.append({"fold": fold["fold_id"], "mode": mode, "seed": seed,
                             **{k: v for k, v in result.items() if k not in ("y_hat", "y_hat_extra", "state")},
                             "n_train": len(rows["train"]), "n_val": len(rows["val"]),
                             "n_test": len(rows["test"])})
                print(f"fold {fold['fold_id']} {mode:7s} seed {seed}: epochs {result['epochs_run']:3d} "
                      f"best {result['best_epoch']:3d} val {result['inner_val_mse']:.4f} "
                      f"(zero-pred {result['inner_val_zero_mse']:.4f})", flush=True)
    predictions = pd.concat(records, ignore_index=True)
    predictions.to_parquet(out / "predictions.parquet", index=False)
    if peers:
        pd.concat(peer_records, ignore_index=True).to_parquet(out / "peer_predictions.parquet", index=False)

    summary: dict[str, Any] = {"run_id": run_id, "seeds": config["seeds"], "runs": runs, "symbols": {}}
    for symbol in config["symbols"]:
        sym = predictions[predictions["symbol"] == symbol]
        b0 = score(sym[(sym["mode"] == "hybrid") & (sym["seed"] == config["seeds"][0])]
                   .assign(predicted=lambda x: x["last_close"]))
        per_mode = {m: [score(sym[(sym["mode"] == m) & (sym["seed"] == s)]) for s in config["seeds"]]
                    for m in MODES}
        gates = {"H1_hybrid_vs_b0": evaluate_gates(per_mode["hybrid"], b0, config["gates"]),
                 "H5_hybrid_vs_numbers": evaluate_gates(per_mode["hybrid"], mean_score(per_mode["numbers"]),
                                                        config["gates"]),
                 "numbers_vs_b0": evaluate_gates(per_mode["numbers"], b0, config["gates"]),
                 "image_vs_b0": evaluate_gates(per_mode["image"], b0, config["gates"])}
        if config.get("reference_predictions"):  # M3: variant hybrid vs the accepted M2 hybrid (seed-mean)
            reference = pd.read_parquet(config["reference_predictions"])
            reference = reference[(reference["symbol"] == symbol) & (reference["mode"] == "hybrid")]
            keys = lambda f: sorted(map(tuple, f[KEYS].drop_duplicates().astype(str).to_numpy()))
            if keys(reference) != keys(sym):
                raise ValueError("reference run covers different rows than this run")
            ref_scores = [score(reference[reference["seed"] == s]) for s in config["seeds"]]
            gates["variant_hybrid_vs_reference_hybrid"] = evaluate_gates(
                per_mode["hybrid"], mean_score(ref_scores), config["gates"])
        summary["symbols"][symbol] = {
            "b0": b0,
            "modes": {m: {"seed_rmse": [s["pooled"]["rmse"] for s in per_mode[m]],
                          "rmse_mean": float(np.mean([s["pooled"]["rmse"] for s in per_mode[m]])),
                          "rmse_std": float(np.std([s["pooled"]["rmse"] for s in per_mode[m]], ddof=1)),
                          "mae_mean": float(np.mean([s["pooled"]["mae"] for s in per_mode[m]])),
                          "mean_signed_error": float(np.mean([s["pooled"]["mean_signed_error"]
                                                              for s in per_mode[m]]))}
                      for m in MODES},
            "gates": gates}
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    run(args.config, args.run_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
