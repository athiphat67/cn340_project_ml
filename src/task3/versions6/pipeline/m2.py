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
from src.task3.versions6.pipeline.images import ImageSpec
from src.task3.versions6.pipeline.m0 import _read_development, build_symbol, load_population
from src.task3.versions6.pipeline.m1 import KEYS, build_labels, evaluate_gates, inner_split, score
from src.task3.versions6.pipeline.model import SpectrogramNet

MODES = ("hybrid", "image", "numbers")


def assemble(config: dict[str, Any]) -> dict[str, Any]:
    """Rows of both symbols stacked: images, 8 raw numbers (F0 + symbol flag), y and the label frame."""
    cutoff = time.fromisoformat(config["label"]["cutoff"])
    img = config["image"]
    spec = ImageSpec(cutoff=time.fromisoformat(img["cutoff"]), window=img["window"],
                     stft_window=img["stft_window"], hop=img["hop"], eps=img["eps"])
    population = load_population(config)
    root = Path(config["data"]["snapshot_root"])
    daily = _read_development(root / "official_daily.parquet")
    images, numbers, frames = [], [], []
    for flag, symbol in enumerate(config["symbols"]):
        bars = _read_development(root / f"intraday_{symbol}.parquet")
        labels = build_labels(bars, daily, population, symbol, cutoff)
        image, _ = build_symbol(bars, population, spec)
        f0 = build_f0(bars, daily, symbol, cutoff).reindex(population["origin"])
        if f0.isna().any().any():  # a technical failure to report, never a row to drop (D6)
            raise ValueError(f"{symbol}: F0 missing on {int(f0.isna().any(axis=1).sum())} origins")
        images.append(image)
        numbers.append(np.column_stack([f0.to_numpy(dtype=np.float64), np.full(len(f0), float(flag))]))
        frames.append(labels)
    return {"image": np.concatenate(images).astype(np.float32), "numbers": np.concatenate(numbers),
            "frame": pd.concat(frames, ignore_index=True), "feature_names": FEATURE_NAMES + ["symbol_flag"]}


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
                mode: str, seed: int, cfg: dict[str, Any]) -> dict[str, Any]:
    """Fit on inner-train `train`, early-stop on `val`, return y-hat for `test` plus diagnostics."""
    image, numbers, y = data["image"], data["numbers"], data["frame"]["y"].to_numpy(dtype=np.float64)
    row_mean = image[train].mean(axis=(0, 2), keepdims=True)
    row_std = image[train].std(axis=(0, 2), keepdims=True) + 1e-8
    num_mean, num_std = numbers[train].mean(axis=0), numbers[train].std(axis=0) + 1e-8
    head = cfg.get("head", "regression")
    hl = cfg.get("hl_gauss")
    # regression: y / std, no mean shift so y-hat = 0 stays B0 · hlgauss: raw y, the bins are in log-return units
    y_scale = float(y[train].std()) if head == "regression" else 1.0

    def prep(rows: np.ndarray) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        return (_tensor(((image[rows] - row_mean) / row_std)[:, None]),
                _tensor((numbers[rows] - num_mean) / num_std),
                _tensor(y[rows] / y_scale if head == "regression" else hl_gauss_targets(y[rows], hl)))

    (xi_tr, xn_tr, y_tr), (xi_va, xn_va, y_va), (xi_te, xn_te, _) = prep(train), prep(val), prep(test)
    torch.manual_seed(seed)
    net = SpectrogramNet(mode, n_numbers=numbers.shape[1], n_out=1 if head == "regression" else hl["bins"])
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
    with torch.no_grad():
        out = net(xi_te, xn_te)
        y_hat = (out.numpy().astype(np.float64) * y_scale if head == "regression"
                 else (torch.softmax(out, dim=1) @ centers).numpy().astype(np.float64))
    # "zero" baseline: y-hat = 0 for regression; the training-label average distribution for HL-Gauss
    zero_loss = (float(np.mean(y_va.numpy() ** 2)) if head == "regression"
                 else float(-(y_va * torch.log(y_tr.mean(dim=0, keepdim=True).clamp_min(1e-12))).sum(dim=1).mean()))
    return {"y_hat": y_hat, "epochs_run": epoch + 1, "best_epoch": best_epoch,
            "inner_val_mse": best, "inner_val_zero_mse": zero_loss,
            "parameters": int(sum(p.numel() for p in net.parameters())), "y_scale": y_scale}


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
    out.mkdir(parents=True)

    records, runs = [], []
    for fold in folds:
        parts = inner_split(fold["train_dates"], config["inner_split"]["val_share"],
                            config["inner_split"]["gap_sessions"])
        rows = {name: np.flatnonzero(frame["origin"].isin(pd.to_datetime(dates).date).to_numpy())
                for name, dates in (("train", parts["inner_train"]), ("val", parts["inner_val"]),
                                    ("test", fold["validation_dates"]))}
        for mode in MODES:
            for seed in config["seeds"]:
                result = fit_predict(data, rows["train"], rows["val"], rows["test"], mode, seed, cfg)
                test = frame.iloc[rows["test"]]
                records.append(test[KEYS + ["last_close", "target_close"]].assign(
                    mode=mode, seed=seed,
                    predicted=test["last_close"].to_numpy() * np.exp(result["y_hat"])))
                runs.append({"fold": fold["fold_id"], "mode": mode, "seed": seed,
                             **{k: v for k, v in result.items() if k != "y_hat"},
                             "n_train": len(rows["train"]), "n_val": len(rows["val"]),
                             "n_test": len(rows["test"])})
                print(f"fold {fold['fold_id']} {mode:7s} seed {seed}: epochs {result['epochs_run']:3d} "
                      f"best {result['best_epoch']:3d} val {result['inner_val_mse']:.4f} "
                      f"(zero-pred {result['inner_val_zero_mse']:.4f})", flush=True)
    predictions = pd.concat(records, ignore_index=True)
    predictions.to_parquet(out / "predictions.parquet", index=False)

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
