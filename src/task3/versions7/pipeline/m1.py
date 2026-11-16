"""Task 3 v7 M1: train every step of the decomposition table on dev, estimate lambda, pick the variant.

Reads the accepted M0 artifacts (dev rows + the 2017-2020 train-only rows of E13). Three stages:

    train_a   CNNs: hybrid V-A / V-C / raw and image-only V-A / V-C, 4 folds x 10 seeds (E14: M1-a)
    train_b   hybrid trained on y instead of y_adj for the chosen variant (E14: M1-g)
    analyze   OLS, drift, lambda (E5-a), variant (E14: M1-h), decomposition table, diagnostics

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions7.pipeline.m1 \
        --config src/task3/versions7/configs/m1.yaml --run-id v7-m1-YYYYMMDD-a --stage train_a

Fold membership comes from the fold manifest, never from `validation_fold`, because 0 there also
marks purged days; `pre2021` rows are train rows of every fold (M0 review §5). Every scaler is
fit on the fold's inner-train. Nothing here touches the evaluation window (E10): the loader only
reads M0 artifacts, which end at the last development validation day.

`inner_split` is adapted from `src/task3/versions6/pipeline/m1.py`, `dm` from
`versions6/pipeline/m3_analysis.py`; `block_indices` comes from `versions7/pipeline/m0.py`.
"""

from __future__ import annotations

import argparse
import copy
import json
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd
import torch
import yaml
from scipy.stats import norm, t as student_t
from torch import nn

from src.task3.versions7.pipeline.features import FEATURE_NAMES
from src.task3.versions7.pipeline.m0 import block_indices
from src.task3.versions7.pipeline.model import SpectrogramNet

IMAGE_VARIANTS = ("raw", "A", "C")


# --------------------------------------------------------------------------------------- data

def load_data(config: dict[str, Any]) -> dict[str, Any]:
    """Both stocks stacked: frame, images per variant, numbers (F0-v7 + symbol flag). Joins on origin."""
    m0 = Path(config["m0_run"])
    if any(part.lower() == "sealed" for part in m0.resolve().parts):
        raise ValueError(f"M1 refuses sealed path: {m0}")
    frames, images = [], {v: [] for v in IMAGE_VARIANTS}
    for flag, symbol in enumerate(config["symbols"]):
        data = pd.read_parquet(m0 / f"dataset_{symbol}.parquet")
        for variant in IMAGE_VARIANTS:
            facts = pd.read_parquet(m0 / f"facts_{variant}_{symbol}.parquet")
            if list(facts["origin"].astype(str)) != list(data["origin"].astype(str)):
                raise ValueError(f"{symbol}/{variant}: image rows are not in dataset order")
            array = np.load(m0 / f"images_{variant}_{symbol}.npy")
            if len(array) != len(data):
                raise ValueError(f"{symbol}/{variant}: {len(array)} images for {len(data)} rows")
            images[variant].append(array)
        frames.append(data.assign(symbol=symbol, flag=float(flag)))
    frame = pd.concat(frames, ignore_index=True)
    frame["origin"], frame["target"] = frame["origin"].astype(str), frame["target"].astype(str)
    if frame[FEATURE_NAMES + ["y", "y_adj", "close_t", "close_next"]].isna().any().any():
        raise ValueError("M0 dataset has missing values")
    return {"frame": frame,
            "image": {v: np.concatenate(a).astype(np.float32) for v, a in images.items()},
            "numbers": np.column_stack([frame[FEATURE_NAMES].to_numpy(dtype=np.float64), frame["flag"]]),
            "f0": frame[FEATURE_NAMES].to_numpy(dtype=np.float64)}


def inner_split(dates: Sequence[str], val_share: float, gap: int) -> dict[str, list[str]]:
    """Last val_share of a fold's train dates (by time) is inner-val; `gap` sessions before it are dropped."""
    n_val = int(round(len(dates) * val_share))
    cut = len(dates) - n_val
    return {"inner_train": list(dates[:cut - gap]), "gap": list(dates[cut - gap:cut]),
            "inner_val": list(dates[cut:])}


def fold_rows(frame: pd.DataFrame, fold: dict[str, Any], cfg: dict[str, Any]) -> dict[str, np.ndarray]:
    """Row indices of a fold from the manifest (M1-d). Train = pre2021 rows + the fold's train dates;
    purged days are in neither train nor validation; inner-val is the last 20% of train dates, both stocks."""
    origin = frame["origin"]
    train = (frame["segment"] == "pre2021").to_numpy() | origin.isin(fold["train_dates"]).to_numpy()
    val = origin.isin(fold["validation_dates"]).to_numpy()
    if (train & val).any() or origin.isin(fold["purged_dates"])[train].any():
        raise ValueError("fold train, validation and purged dates overlap")
    parts = inner_split(sorted(set(origin[train])), cfg["val_share"], cfg["gap_sessions"])
    pick = lambda dates: np.flatnonzero(origin.isin(dates).to_numpy() & train)
    return {"train": np.flatnonzero(train), "inner_train": pick(parts["inner_train"]),
            "gap": pick(parts["gap"]), "inner_val": pick(parts["inner_val"]), "val": np.flatnonzero(val)}


def scalers(data: dict[str, Any], variant: str, rows: np.ndarray, label: str) -> dict[str, Any]:
    """Everything fitted on one row set (the fold's inner-train): image bin mean/std, number mean/std, y scale."""
    image, numbers, y = data["image"][variant][rows], data["numbers"][rows], data["frame"][label].to_numpy()[rows]
    return {"row_mean": image.mean(axis=(0, 2), keepdims=True), "row_std": image.std(axis=(0, 2), keepdims=True) + 1e-8,
            "num_mean": numbers.mean(axis=0), "num_std": numbers.std(axis=0) + 1e-8, "y_scale": float(y.std())}


# ------------------------------------------------------------------------------------- training

def _tensor(array: np.ndarray) -> torch.Tensor:
    return torch.as_tensor(np.ascontiguousarray(array), dtype=torch.float32)


def fit_predict(data: dict[str, Any], rows: dict[str, np.ndarray], kind: str, variant: str, label: str,
                seed: int, cfg: dict[str, Any]) -> dict[str, Any]:
    """Fit on inner-train, early-stop on inner-val, predict every train and validation row of the fold.

    Adapted from `versions6/pipeline/m2.py::fit_predict` (regression head, MSE): y is divided by its
    inner-train std with no mean shift, so y-hat = 0 stays B0."""
    sc = scalers(data, variant, rows["inner_train"], label)
    y = data["frame"][label].to_numpy(dtype=np.float64)

    def prep(idx: np.ndarray) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        x = (data["image"][variant][idx] - sc["row_mean"]) / sc["row_std"]
        return (_tensor(x[:, None]), _tensor((data["numbers"][idx] - sc["num_mean"]) / sc["num_std"]),
                _tensor(y[idx] / sc["y_scale"]))

    (xi_tr, xn_tr, y_tr), (xi_va, xn_va, y_va) = prep(rows["inner_train"]), prep(rows["inner_val"])
    torch.manual_seed(seed)
    net = SpectrogramNet(kind, data["image"][variant].shape[1:], n_numbers=data["numbers"].shape[1])
    opt = torch.optim.AdamW(net.parameters(), lr=cfg["lr"], weight_decay=cfg["weight_decay"])
    loss_fn = nn.MSELoss()
    generator = torch.Generator().manual_seed(seed)
    best, best_state, best_epoch = float("inf"), copy.deepcopy(net.state_dict()), 0
    for epoch in range(cfg["max_epochs"]):
        net.train()
        order = torch.randperm(len(y_tr), generator=generator)
        for start in range(0, len(order), cfg["batch_size"]):
            batch = order[start:start + cfg["batch_size"]]
            if len(batch) < 2:  # BatchNorm needs more than one row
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
    idx = np.concatenate([rows["train"], rows["val"]])
    xi, xn, _ = prep(idx)
    with torch.no_grad():
        y_hat = net(xi, xn).numpy().astype(np.float64) * sc["y_scale"]
    state = {"state_dict": copy.deepcopy(net.state_dict()), "kind": kind, "variant": variant, "label": label,
             "seed": seed, "image_shape": tuple(data["image"][variant].shape[1:]),
             "n_numbers": data["numbers"].shape[1], **sc}
    return {"idx": idx, "y_hat": y_hat, "n_train_rows": len(rows["train"]), "epochs_run": epoch + 1,
            "best_epoch": best_epoch, "inner_val_mse": best, "inner_val_zero_mse": float(np.mean(y_va.numpy() ** 2)),
            "state": state}


def predict_state(state: dict[str, Any], image: np.ndarray, numbers: np.ndarray) -> np.ndarray:
    """y-hat of a network saved by `fit_predict`, scaled with the statistics it was fitted with (M2, M3)."""
    net = SpectrogramNet(state["kind"], state["image_shape"], n_numbers=state["n_numbers"])
    net.load_state_dict(state["state_dict"])
    net.eval()
    x = (image - state["row_mean"]) / state["row_std"]
    with torch.no_grad():
        out = net(_tensor(x[:, None]), _tensor((numbers - state["num_mean"]) / state["num_std"]))
    return out.numpy().astype(np.float64) * state["y_scale"]


_STATE: dict[str, Any] = {}


def _init_worker(config: dict[str, Any]) -> None:
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(1)
    _setup(config)


def _setup(config: dict[str, Any]) -> None:
    data = load_data(config)
    folds = json.loads(Path(config["population"]["fold_manifest"]).read_text())["folds"]
    _STATE.update(config=config, data=data,
                  rows={f["fold_id"]: fold_rows(data["frame"], f, config["inner_split"]) for f in folds})


def _job(spec: tuple[str, str, str, int, int]) -> dict[str, Any]:
    kind, variant, label, fold, seed = spec
    result = fit_predict(_STATE["data"], _STATE["rows"][fold], kind, variant, label, seed, _STATE["config"]["train"])
    n_train = result["n_train_rows"]
    table = pd.DataFrame({"kind": kind, "variant": variant, "label": label, "fold": fold, "seed": seed,
                          "row": result["idx"], "split": np.where(np.arange(len(result["idx"])) < n_train, "train", "val"),
                          "y_hat": result["y_hat"]})
    info = {k: result[k] for k in ("epochs_run", "best_epoch", "inner_val_mse", "inner_val_zero_mse")}
    return {"table": table, "info": {"kind": kind, "variant": variant, "label": label, "fold": fold, "seed": seed, **info}}


def jobs_for(config: dict[str, Any], stage: str, variant: str | None) -> list[tuple[str, str, str, int, int]]:
    folds = [1, 2, 3, 4]
    if stage == "train_a":
        combos = [("hybrid", v, "y_adj") for v in (*config["variants"], config["sensitivity_image"])]
        combos += [("image", v, "y_adj") for v in config["variants"]]
    elif stage == "train_b":
        if variant not in config["variants"]:
            raise ValueError(f"--variant must be one of {config['variants']}")
        combos = [("hybrid", variant, "y")]
    else:
        raise ValueError(stage)
    return [(k, v, lab, f, s) for k, v, lab in combos for f in folds for s in config["seeds"]]


def train(config: dict[str, Any], out: Path, stage: str, variant: str | None) -> None:
    path = out / f"predictions_{stage}.parquet"
    if path.exists():
        raise FileExistsError(f"{path} already exists")
    jobs = jobs_for(config, stage, variant)
    tables, infos = [], []
    if config["workers"] > 1:
        pool = ProcessPoolExecutor(config["workers"], mp_context=get_context("spawn"),
                                   initializer=_init_worker, initargs=(config,))
        results = pool.map(_job, jobs)
    else:
        torch.use_deterministic_algorithms(True)
        torch.set_num_threads(1)
        _setup(config)
        results = map(_job, jobs)
    for n, result in enumerate(results, 1):
        tables.append(result["table"])
        infos.append(result["info"])
        i = result["info"]
        print(f"[{n}/{len(jobs)}] {i['kind']} {i['variant']} {i['label']} fold {i['fold']} seed {i['seed']}: "
              f"epochs {i['epochs_run']} best {i['best_epoch']} val {i['inner_val_mse']:.4f} "
              f"(zero {i['inner_val_zero_mse']:.4f})", flush=True)
    pd.concat(tables, ignore_index=True).to_parquet(path, index=False)
    (out / f"runs_{stage}.json").write_text(json.dumps(infos, indent=1))


# ------------------------------------------------------------------------------------ analysis

def snap_lambda(slope: float, grid: Sequence[float]) -> float:
    """E5-a: round down into the grid; slope <= 0 gives the smallest value, above the top gives the top."""
    return max([g for g in grid if g <= slope], default=min(grid))


def dm_hln(d: np.ndarray, lag: int) -> tuple[float | None, float | None]:
    """One-sided DM on d = loss(candidate) - loss(comparator): Newey-West (Bartlett) variance, Harvey-Leybourne-Newbold
    correction, t_{n-1} p-value (E11-c). (None, None) when the two series are identical."""
    n = len(d)
    centred = d - d.mean()
    lrv = centred @ centred / n
    for k in range(1, lag + 1):
        lrv += 2 * (1 - k / (lag + 1)) * (centred[k:] @ centred[:-k]) / n
    if lrv <= 1e-300:
        return None, None
    stat = d.mean() / np.sqrt(lrv / n) * np.sqrt((n - 1) / n)
    return float(stat), float(student_t.cdf(stat, n - 1))


def compare(candidate: np.ndarray, reference: np.ndarray, st: dict[str, Any], boot: np.ndarray) -> dict[str, Any]:
    """Skill (1 - RMSE ratio on daily squared log error) with a moving-block CI, DM, wins and top-day share."""
    d = candidate - reference
    stat, p = dm_hln(d, st["lag"])
    skill = 1 - np.sqrt(candidate.mean() / reference.mean())
    draws = 1 - np.sqrt(candidate[boot].mean(axis=1) / reference[boot].mean(axis=1))
    gain = -d
    top = np.sort(gain)[::-1][:st["top_days"]].sum()
    return {"skill_pct": float(100 * skill), "ci95_pct": [float(100 * q) for q in np.percentile(draws, [2.5, 97.5])],
            "dm_stat": stat, "dm_p": p, "wins": int((d < 0).sum()), "losses": int((d > 0).sum()),
            "ties": int((d == 0).sum()), "top_days_share_of_gain": float(top / gain.sum()) if gain.sum() > 0 else None}


class Grid:
    """Validation rows of both stocks on one (symbols, days) grid, in time order."""

    def __init__(self, frame: pd.DataFrame, folds: list[dict[str, Any]], symbols: list[str]) -> None:
        fold_of = {d: f["fold_id"] for f in folds for d in f["validation_dates"]}
        picked = [frame[(frame["symbol"] == s) & frame["origin"].isin(fold_of)].sort_values("origin").index.to_numpy()
                  for s in symbols]
        self.idx = np.stack(picked)
        origins = frame.loc[self.idx[0], "origin"].to_numpy()
        if any((frame.loc[row, "origin"].to_numpy() != origins).any() for row in self.idx[1:]):
            raise ValueError("the stocks do not share their validation days")
        self.origins = origins
        self.fold = np.array([fold_of[o] for o in origins])
        self.symbols = symbols
        self.close = frame["close_t"].to_numpy()[self.idx]
        self.next = frame["close_next"].to_numpy()[self.idx]
        self.offset = frame["xd_offset_thb"].to_numpy()[self.idx]
        self.xd_all = frame["xd_all_thb"].to_numpy()[self.idx]

    def price(self, y_hat: np.ndarray | float, rho: float) -> np.ndarray:
        return self.close * np.exp(y_hat) - rho * self.offset

    def log_loss(self, price: np.ndarray) -> np.ndarray:
        return (np.log(price) - np.log(self.next)) ** 2

    def rmse_thb(self, price: np.ndarray, mask: np.ndarray | None = None) -> list[float]:
        err = (price - self.next) ** 2
        return [float(np.sqrt(e[mask].mean() if mask is not None else e.mean())) for e in err]


def demeaned(pred: pd.DataFrame, grid: Grid) -> np.ndarray:
    """(stocks, days) y-hat of one prediction set minus its fold's train mean (E5-b)."""
    train_mean = pred[pred["split"] == "train"].groupby("fold")["y_hat"].mean()
    val = pred[pred["split"] == "val"].set_index("row")["y_hat"]
    if val.index.has_duplicates:
        raise ValueError("a validation row was predicted twice")
    y_hat = val.reindex(grid.idx.ravel()).to_numpy().reshape(grid.idx.shape)
    if not np.isfinite(y_hat).all():
        raise ValueError("a validation row has no finite prediction (technical failure)")
    return y_hat - train_mean.reindex(grid.fold).to_numpy()[None, :]


def ols_f0(data: dict[str, Any], rows: dict[int, dict[str, np.ndarray]], grid: Grid) -> tuple[np.ndarray, dict]:
    """F0-linear (E6-c, M1-e): OLS with intercept on the 8 numbers, standardised on the fold's train rows of
    both stocks, no symbol flag. Returns the demeaned validation y-hat and the standardised coefficients."""
    y_adj = data["frame"]["y_adj"].to_numpy()
    out, coefs = np.zeros(grid.idx.shape), {}
    for fold, r in rows.items():
        x = data["f0"][r["train"]]
        mu, sd = x.mean(axis=0), x.std(axis=0) + 1e-8
        a = np.column_stack([np.ones(len(x)), (x - mu) / sd])
        beta = np.linalg.lstsq(a, y_adj[r["train"]], rcond=None)[0]
        sel = grid.fold == fold
        out[:, sel] = beta[0] + ((data["f0"][grid.idx[:, sel]] - mu) / sd) @ beta[1:] - (a @ beta).mean()
        coefs[fold] = dict(zip(FEATURE_NAMES, map(float, beta[1:])))
    return out, coefs


def drift(data: dict[str, Any], rows: dict[int, dict[str, np.ndarray]], grid: Grid) -> np.ndarray:
    """M1-b: y-hat = mean y_adj of the fold's train rows of that stock (pre2021 included)."""
    frame, out = data["frame"], np.zeros(grid.idx.shape)
    for fold, r in rows.items():
        train = frame.iloc[r["train"]]
        for s, symbol in enumerate(grid.symbols):
            out[s, grid.fold == fold] = train.loc[train["symbol"] == symbol, "y_adj"].mean()
    return out


def estimate_lambda(x: np.ndarray, y: np.ndarray, st: dict[str, Any], grid_values: Sequence[float]) -> dict[str, Any]:
    """E5-a: slope through the origin of the label on demeaned y-hat over all stocks and folds, snapped down.
    The CI is a moving-block bootstrap over days, for the record only."""
    slope = float((x * y).sum() / (x * x).sum())
    xy, xx = (x * y).sum(axis=0), (x * x).sum(axis=0)
    boot = block_indices(x.shape[1], st["block"], st["resamples"], st["seed"])
    draws = xy[boot].sum(axis=1) / xx[boot].sum(axis=1)
    return {"slope": slope, "slope_ci95": [float(q) for q in np.percentile(draws, [2.5, 97.5])],
            "lambda": snap_lambda(slope, grid_values), "rows": int(x.size)}


def table_rows(name: str, step: str, grid: Grid, price: np.ndarray, refs: dict[str, np.ndarray],
               st: dict[str, Any], boot: np.ndarray, lam: float | None) -> list[dict[str, Any]]:
    """One row per stock plus pooled for a model's price, against each reference loss (B0, B0+XD)."""
    loss = grid.log_loss(price)
    rmse = grid.rmse_thb(price)
    rows = []
    for scope in (*grid.symbols, "pooled"):
        k = grid.symbols.index(scope) if scope != "pooled" else None
        series = loss[k] if k is not None else loss.mean(axis=0)
        row = {"model": name, "step": step, "scope": scope, "lambda": lam,
               "rmse_thb": rmse[k] if k is not None else None, "rmse_log": float(np.sqrt(series.mean()))}
        for ref_name, ref in refs.items():
            ref_series = ref[k] if k is not None else ref.mean(axis=0)
            c = compare(series, ref_series, st, boot)
            row.update({f"vs_{ref_name}_{key}": value for key, value in c.items() if key != "ci95_pct"},
                       **{f"vs_{ref_name}_ci_lo": c["ci95_pct"][0], f"vs_{ref_name}_ci_hi": c["ci95_pct"][1]})
        rows.append(row)
    return rows


def analyze(config: dict[str, Any], out: Path) -> dict[str, Any]:
    data = load_data(config)
    frame = data["frame"]
    folds = json.loads(Path(config["population"]["fold_manifest"]).read_text())["folds"]
    rows = {f["fold_id"]: fold_rows(frame, f, config["inner_split"]) for f in folds}
    grid = Grid(frame, folds, config["symbols"])
    st, rho, lam_grid = config["stats"], config["xd"]["rho"], config["lambda_grid"]
    boot = block_indices(grid.fold.size, st["block"], st["resamples"], st["seed"])
    y_adj = frame["y_adj"].to_numpy()[grid.idx]

    pred = pd.concat([pd.read_parquet(p) for p in sorted(out.glob("predictions_train_[ab].parquet"))], ignore_index=True)
    models: dict[str, dict[str, Any]] = {}
    ols, coefs = ols_f0(data, rows, grid)
    models["f0_linear"] = {"x": ols, "label": "y_adj", "seeds": None}
    for (kind, variant, label), part in pred.groupby(["kind", "variant", "label"]):
        seeds = sorted(part["seed"].unique())
        if seeds != sorted(config["seeds"]):
            raise ValueError(f"{kind}/{variant}/{label}: seeds {seeds} differ from the config")
        ens = part.groupby(["fold", "row", "split"], as_index=False)["y_hat"].mean()
        models[f"{kind}_{variant}" + ("_nodiv" if label == "y" else "")] = {
            "x": demeaned(ens, grid), "label": label,
            "seeds": {s: demeaned(part[part["seed"] == s], grid) for s in seeds}}

    lambdas = {}
    for name, m in models.items():
        target = frame[m["label"]].to_numpy()[grid.idx]
        lambdas[name] = estimate_lambda(m["x"], target, st, lam_grid)
        m["y_hat"] = lambdas[name]["lambda"] * m["x"]

    # M1-h: variant by pooled log RMSE of the shrunk hybrid, tie goes to V-A
    pooled = {v: float(np.sqrt(grid.log_loss(grid.price(models[f"hybrid_{v}"]["y_hat"], rho)).mean()))
              for v in config["variants"]}
    best = min(pooled.values())
    tied = [v for v in config["variants"] if np.isclose(pooled[v], best, rtol=1e-9, atol=0)]
    chosen = "A" if "A" in tied else tied[0]
    nodiv = [n for n in models if n.endswith("_nodiv")]
    if nodiv and nodiv[0] != f"hybrid_{chosen}_nodiv":
        raise ValueError(f"stage train_b ran for {nodiv[0]} but M1-h chooses V-{chosen}; log it, move predictions_train_b.parquet aside and rerun train_b with --variant {chosen}")

    b0 = grid.log_loss(grid.price(0.0, 0.0))
    b0_xd = grid.log_loss(grid.price(0.0, rho))
    refs = {"b0": b0, "b0xd": b0_xd}
    table = (table_rows("b0", "0", grid, grid.price(0.0, 0.0), {"b0xd": b0_xd}, st, boot, None)
             + table_rows("b0_xd", "1", grid, grid.price(0.0, rho), refs, st, boot, None)
             + table_rows("drift", "2", grid, grid.price(drift(data, rows, grid), rho), refs, st, boot, None))
    def step_of(name: str) -> str:
        if name == "f0_linear":
            return "3"
        if name in (f"image_{chosen}", f"hybrid_{chosen}"):
            return "4" if name.startswith("image") else "5"
        return "4-sens" if name.startswith("image") else "5-sens"

    for name, m in models.items():
        table += table_rows(name, step_of(name), grid, grid.price(m["y_hat"], rho), refs, st, boot,
                            lambdas[name]["lambda"])
    rho_alt = config["xd"]["rho_sensitivity"]
    table += table_rows(f"b0_xd_rho{rho_alt}", "sens", grid, grid.price(0.0, rho_alt), refs, st, boot, None)
    table += table_rows(f"hybrid_{chosen}_rho{rho_alt}", "sens", grid,
                        grid.price(models[f"hybrid_{chosen}"]["y_hat"], rho_alt), refs, st, boot,
                        lambdas[f"hybrid_{chosen}"]["lambda"])
    decomposition = pd.DataFrame(table)
    decomposition.to_csv(out / "decomposition.csv", index=False)

    # step 6: what the image adds on top of the numbers (hybrid minus F0-linear)
    f0_loss = grid.log_loss(grid.price(models["f0_linear"]["y_hat"], rho))
    hybrid_loss = grid.log_loss(grid.price(models[f"hybrid_{chosen}"]["y_hat"], rho))
    step6 = {}
    for k, scope in [*enumerate(grid.symbols), (None, "pooled")]:
        pick = (lambda a: a[k]) if k is not None else (lambda a: a.mean(axis=0))
        step6[scope] = compare(pick(hybrid_loss), pick(f0_loss), st, boot)

    per_fold = {name: {fold: grid.rmse_thb(grid.price(m["y_hat"], rho), grid.fold == fold)
                       for fold in sorted(set(map(int, grid.fold)))} for name, m in models.items()}
    per_fold["b0"] = {fold: grid.rmse_thb(grid.price(0.0, 0.0), grid.fold == fold) for fold in sorted(set(map(int, grid.fold)))}
    per_fold["b0_xd"] = {fold: grid.rmse_thb(grid.price(0.0, rho), grid.fold == fold) for fold in sorted(set(map(int, grid.fold)))}
    seed_spread = {}
    for name, m in models.items():
        if m["seeds"]:
            lam = lambdas[name]["lambda"]
            rm = [float(np.sqrt(grid.log_loss(grid.price(lam * x, rho)).mean())) for x in m["seeds"].values()]
            seed_spread[name] = {"pooled_log_rmse_min": min(rm), "max": max(rm), "std": float(np.std(rm, ddof=1))}

    runs = [r for p in sorted(out.glob("runs_train_*.json")) for r in json.loads(p.read_text())]
    epochs = pd.DataFrame(runs).groupby(["kind", "variant", "label"])[["best_epoch", "epochs_run"]].agg(["mean", "min", "max"])
    lam_doc = {"grid": lam_grid, "models": lambdas, "chosen_variant": chosen, "pooled_log_rmse_by_variant": pooled,
               "rule": "M1-h: pooled log RMSE of hybrid after demean + lambda + XD; tie -> V-A"}
    (out / "lambda.json").write_text(json.dumps(lam_doc, indent=1))
    gains = decomposition[(decomposition["scope"] == "pooled") & (decomposition["step"].str.startswith(("3", "4", "5")))]
    summary = {"chosen_variant": chosen, "lambda": {n: v["lambda"] for n, v in lambdas.items()},
               "validation_days": int(grid.fold.size), "xd_events_in_validation": {
                   s: int((grid.xd_all[k] > 0).sum()) for k, s in enumerate(grid.symbols)},
               "step6_hybrid_vs_f0_linear": step6, "f0_coefficients_by_fold": coefs,
               "per_fold_rmse_thb": per_fold, "seed_spread": seed_spread,
               "epochs": json.loads(epochs.to_json()) if len(runs) else None,
               "check_leakage_if_skill_vs_b0xd_above_pct": 1.0,
               "max_pooled_skill_vs_b0xd_pct": float(gains["vs_b0xd_skill_pct"].max())}
    (out / "analysis_summary.json").write_text(json.dumps(summary, indent=1, default=str))
    return summary


def run(config_path: Path, run_id: str, stage: str, variant: str | None) -> None:
    config = yaml.safe_load(config_path.read_text())
    out = Path(config["artifacts"]["root"]) / run_id / "m1"
    out.mkdir(parents=True, exist_ok=True)
    if stage == "analyze":
        print(json.dumps(analyze(config, out), indent=1, default=str))
    else:
        train(config, out, stage, variant)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--stage", choices=["train_a", "train_b", "analyze"], required=True)
    parser.add_argument("--variant", help="train_b only: the variant M1-h chose")
    args = parser.parse_args()
    run(args.config, args.run_id, args.stage, args.variant)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
