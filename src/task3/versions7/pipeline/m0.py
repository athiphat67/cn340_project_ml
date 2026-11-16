"""Task 3 v7 M0: full-day labels, F0-v7, three image variants, XD price check, B0 on dev + E13 rows.

Nothing is fitted and no model is trained. Next-session closes are read for the labels (y,
y_adj), for the B0 / B0+XD scores and for the XD price-drop check (E4-c). Development partition
plus the 2017-2020 train-only extension (E13); the loader refuses any path containing "sealed". Run:

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions7.pipeline.m0 \
        --config src/task3/versions7/configs/m0.yaml --run-id v7-m0-YYYYMMDD-a

`_digest`, `_read_development` and `load_population` are adapted from
`src/task3/versions6/pipeline/m0.py`, `block_indices` from `versions6/pipeline/m3_analysis.py`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

from src.task3.versions7.pipeline.features import FEATURE_NAMES, build_f0
from src.task3.versions7.pipeline.images import SESSIONS, ImageSpec, day_window, spectrogram_image
from src.task3.versions7.pipeline.xd import amounts, load_ledger


def _digest(lines: list[str]) -> str:
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def _read_development(path: Path) -> pd.DataFrame:
    if any(part.lower() == "sealed" for part in path.resolve().parts):
        raise ValueError(f"M0 refuses sealed path: {path}")
    return pd.read_parquet(path)


def block_indices(n: int, block: int, resamples: int, seed: int) -> np.ndarray:
    """(resamples, n) moving-block bootstrap indices over a time-ordered series."""
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n - block + 1, size=(resamples, int(np.ceil(n / block))))
    return (starts[:, :, None] + np.arange(block)).reshape(resamples, -1)[:, :n]


def load_population(config: dict[str, Any]) -> pd.DataFrame:
    """Origin -> next-session pairs of v5.3, checked against its frozen digests."""
    calendar_path = Path(config["data"]["calendar"]["path"])
    if hashlib.sha256(calendar_path.read_bytes()).hexdigest() != config["data"]["calendar"]["sha256"]:
        raise ValueError("calendar SHA-256 differs from the config")
    calendar = json.loads(calendar_path.read_text())["dates"]
    folds = json.loads(Path(config["population"]["fold_manifest"]).read_text())["folds"]
    origins = sorted({d for f in folds for key in ("train_dates", "purged_dates", "validation_dates")
                      for d in f[key]})
    position = {day: i for i, day in enumerate(calendar)}
    targets = [calendar[position[day] + 1] for day in origins]
    pop = config["population"]
    checks = {
        "sessions": len(origins) == pop["expected_sessions"],
        "origin_dates_sha256": _digest(origins) == pop["origin_dates_sha256"],
        "origin_target_pair_sha256": _digest([f"{o}->{t}" for o, t in zip(origins, targets)])
        == pop["origin_target_pair_sha256"],
    }
    if not all(checks.values()):
        raise ValueError(f"population differs from v5.3: {checks}")
    fold_of = {d: f["fold_id"] for f in folds for d in f["validation_dates"]}
    fold1_train = set(folds[0]["train_dates"])
    return pd.DataFrame({
        "origin": pd.to_datetime(origins).date,
        "target": pd.to_datetime(targets).date,
        "validation_fold": [fold_of.get(d, 0) for d in origins],
        "fold1_train": [d in fold1_train for d in origins],
    })


def extension_population(bars: pd.DataFrame, close: pd.Series, end_exclusive) -> tuple[pd.DataFrame, dict[str, str]]:
    """E13-c: train-only origins before `end_exclusive`, kept only where the two sources agree.

    `bars` holds the extension and the development bars of one symbol, so the last extension
    origin can see its next 1m session. An origin t is kept when it has a daily close, the next
    daily session equals the next 1m session, and the ATC bar close equals the daily close on
    both t and t+1. Nothing is repaired; a failing origin is dropped and its reason returned.
    """
    days = sorted(set(bars.loc[bars["session"].isin(SESSIONS), "trade_date"]))
    atc = bars.loc[bars["session"] == "closing_label"].groupby("trade_date")["close"].last().astype(float)
    official = list(close.index)
    next_official = dict(zip(official[:-1], official[1:]))
    next_intraday = dict(zip(days[:-1], days[1:]))
    keep, dropped = [], {}
    for t in (d for d in days if d < end_exclusive):
        target = next_official.get(t)
        if t not in close.index:
            dropped[str(t)] = "no daily close"
        elif target is None or target != next_intraday.get(t):
            dropped[str(t)] = f"next session: daily {target}, 1m {next_intraday.get(t)}"
        elif atc.get(t) != close[t] or atc.get(target) != close[target]:
            dropped[str(t)] = "ATC bar close differs from the daily close on t or t+1"
        else:
            keep.append((t, target))
    return pd.DataFrame(keep, columns=["origin", "target"]), dropped


def lag1_autocorr(returns: np.ndarray) -> float:
    if len(returns) < 3 or returns.std() == 0.0:
        return float("nan")
    return float(np.corrcoef(returns[:-1], returns[1:])[0, 1])


def build_images(bars: pd.DataFrame, population: pd.DataFrame, spec: ImageSpec):
    by_day = {day: rows for day, rows in bars.groupby("trade_date", sort=False)}
    images, facts = [], []
    for origin in population["origin"]:
        window = day_window(by_day[origin], spec)
        real = window.returns[window.n_pad:]
        images.append(spectrogram_image(window.returns, spec))
        facts.append({
            "origin": origin,
            "n_available": window.n_available,
            "n_pad": window.n_pad,
            "filled_minutes": window.filled_minutes,
            "last_close": window.last_close,
            "window_rv": float(np.sqrt(np.sum(window.returns ** 2))),
            "lag1_autocorr": lag1_autocorr(real),
        })
    return np.stack(images), pd.DataFrame(facts)


def image_summary(images: np.ndarray, facts: pd.DataFrame, spec: ImageSpec) -> dict[str, Any]:
    log_power = images[:, 1:, :]
    dead = np.isclose(log_power, np.log(spec.eps), atol=1e-4).all(axis=1)  # no price change in the frame
    return {
        "shape": list(images.shape[1:]),
        "images": int(len(images)),
        "finite": bool(np.isfinite(images).all()),
        "padded_days": int((facts["n_pad"] > 0).sum()),
        "max_pad": int(facts["n_pad"].max()),
        "n_available_quantiles": {str(q): int(v) for q, v in
                                  facts["n_available"].quantile([0.01, 0.05, 0.5]).round().items()},
        "lag1_autocorr_mean": round(float(facts["lag1_autocorr"].mean()), 4),
        "lag1_autocorr_p5_p95": [round(float(v), 4) for v in facts["lag1_autocorr"].quantile([0.05, 0.95])],
        "dead_frame_share": round(float(dead.mean()), 4),
        "mean_log_power_by_bin": np.round(log_power.mean(axis=(0, 2)), 2).tolist(),
        "direction_row_std": round(float(images[:, 0, :].std()), 5),
    }


def build_dataset(symbol: str, population: pd.DataFrame, bars: pd.DataFrame, daily: pd.DataFrame,
                  ledger: pd.DataFrame, cutoff: time, rho: float) -> pd.DataFrame:
    """One row per origin: closes, F0-v7, y, y_adj and the XD amounts (E1, E3, E6)."""
    close = daily.loc[daily["symbol"] == symbol].set_index("trade_date")["close"].astype(float)
    origins, targets = list(population["origin"]), list(population["target"])
    data = population[["origin", "target", "validation_fold", "segment"]].copy()
    data["close_t"] = data["origin"].map(close)
    data["close_next"] = data["target"].map(close)
    f0 = build_f0(bars, daily, symbol, cutoff).reindex(origins)
    for name in FEATURE_NAMES + ["cutoff_price"]:
        data[name] = f0[name].to_numpy()
    adj = amounts(ledger, symbol, origins, targets)
    data["xd_all_thb"] = adj["all_thb"].to_numpy()
    data["xd_offset_thb"] = adj["offset_thb"].to_numpy()
    data["xd_flag_mismatch"] = adj["flag_mismatch"].to_numpy()
    data["y"] = np.log(data["close_next"] / data["close_t"])
    data["y_adj"] = np.log((data["close_next"] + rho * data["xd_all_thb"]) / data["close_t"])
    if data[["close_t", "close_next", *FEATURE_NAMES]].isna().any().any():
        raise ValueError(f"{symbol}: missing closes or features")
    return data


def xd_price_check(data: pd.DataFrame, daily: pd.DataFrame, ledger: pd.DataFrame, symbol: str,
                   cfg: dict[str, Any]) -> pd.DataFrame:
    """E4-c: drop = C_t - C_{t+1} against the dividend D on every dev XD event."""
    close = daily.loc[daily["symbol"] == symbol].set_index("trade_date")["close"].astype(float)
    xd_days = set(ledger.loc[ledger["symbol"] == symbol, "xd_date"])
    change = close.diff().where(~close.index.isin(xd_days))  # the change that ends on each day
    sd = change.rolling(cfg["sd_window"], min_periods=cfg["sd_window"] // 2).std()
    events = data[data["xd_all_thb"] > 0].copy()
    events["symbol"] = symbol
    events["drop_thb"] = events["close_t"] - events["close_next"]
    events["ratio"] = events["drop_thb"] / events["xd_all_thb"]
    events["sd_thb"] = events["origin"].map(sd)
    events["flag"] = (events["drop_thb"] - events["xd_all_thb"]).abs() > cfg["flag_sd_multiple"] * events["sd_thb"]
    return events[["symbol", "origin", "target", "xd_all_thb", "xd_offset_thb", "close_t", "close_next",
                   "drop_thb", "ratio", "sd_thb", "flag"]]


def median_ci(values: np.ndarray, resamples: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    medians = np.median(values[rng.integers(0, len(values), (resamples, len(values)))], axis=1)
    return {"n": int(len(values)), "median": round(float(np.median(values)), 3),
            "ci95": [round(float(v), 3) for v in np.percentile(medians, [2.5, 97.5])]}


def score(data: pd.DataFrame, rho: float) -> dict[str, Any]:
    """RMSE in THB of B0 (p = C_t) against B0+XD (p = C_t - rho * offset) on the rows given."""
    truth = data["close_next"].to_numpy()
    p0 = data["close_t"].to_numpy()
    p1 = p0 - rho * data["xd_offset_thb"].to_numpy()
    p_all = p0 - rho * data["xd_all_thb"].to_numpy()  # sensitivity: also the events E3-c rules out
    rmse = lambda p: float(np.sqrt(np.mean((p - truth) ** 2)))
    return {"days": int(len(data)),
            "xd_events": int((data["xd_all_thb"] > 0).sum()),
            "xd_events_used": int((data["xd_offset_thb"] > 0).sum()),
            "rmse_b0": round(rmse(p0), 4), "rmse_b0_xd": round(rmse(p1), 4),
            "rmse_b0_xd_all_events": round(rmse(p_all), 4),
            "xd_gain_pct": round(100 * (1 - rmse(p1) / rmse(p0)), 3)}


def log_rmse_pooled(frames: dict[str, pd.DataFrame], rho: float) -> dict[str, float]:
    """E11-b unit: squared log error averaged over the two stocks per day, then RMSE over days."""
    err = lambda p, f: (np.log(p) - np.log(f["close_next"].to_numpy())) ** 2
    b0 = np.mean([err(f["close_t"].to_numpy(), f) for f in frames.values()], axis=0)
    xd = np.mean([err(f["close_t"].to_numpy() - rho * f["xd_offset_thb"].to_numpy(), f)
                  for f in frames.values()], axis=0)
    return {"rmse_log_b0": round(float(np.sqrt(b0.mean())), 6),
            "rmse_log_b0_xd": round(float(np.sqrt(xd.mean())), 6)}


def atc_jump_corr(frames: dict[str, pd.DataFrame], cfg: dict[str, Any]) -> dict[str, Any]:
    """E6-b (exploratory): corr(atc_jump, y_adj) with a moving-block bootstrap over days.

    The pooled row needs the stocks on the same days, so it is skipped when they are not aligned.
    """
    def corr_ci(x: np.ndarray, y: np.ndarray) -> dict[str, Any]:
        idx = block_indices(len(x), cfg["block"], cfg["resamples"], cfg["seed"])
        xs, ys = x[idx], y[idx]
        xs, ys = xs - xs.mean(-1, keepdims=True), ys - ys.mean(-1, keepdims=True)
        boot = (xs * ys).sum(-1) / np.sqrt((xs ** 2).sum(-1) * (ys ** 2).sum(-1))
        return {"n": int(len(x)), "corr": round(float(np.corrcoef(x, y)[0, 1]), 4),
                "ci95": [round(float(v), 4) for v in np.percentile(boot, [2.5, 97.5])]}

    out = {s: corr_ci(f["atc_jump"].to_numpy(), f["y_adj"].to_numpy()) for s, f in frames.items()}
    if len({tuple(f["origin"]) for f in frames.values()}) == 1:
        # standardise each stock first so ADVANC's larger moves do not dominate
        z = lambda v: (v - v.mean()) / v.std()
        xs = np.stack([z(f["atc_jump"].to_numpy()) for f in frames.values()])
        ys = np.stack([z(f["y_adj"].to_numpy()) for f in frames.values()])
        idx = block_indices(xs.shape[1], cfg["block"], cfg["resamples"], cfg["seed"])
        boot = np.array([np.corrcoef(xs[:, i].ravel(), ys[:, i].ravel())[0, 1] for i in idx[:2000]])
        out["pooled"] = {"corr": round(float(np.corrcoef(xs.ravel(), ys.ravel())[0, 1]), 4),
                         "ci95_2000_resamples": [round(float(v), 4) for v in np.percentile(boot, [2.5, 97.5])]}
    return out


def plot_diagnostics(spectra: dict, examples: dict, path_spectra: Path, path_examples: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, len(spectra), figsize=(6 * len(spectra), 4), constrained_layout=True)
    for ax, (symbol, variants) in zip(np.atleast_1d(axes), spectra.items()):
        for variant, (freq, power) in variants.items():
            ax.plot(freq, power, marker="o", label=variant)
        ax.set(title=f"{symbol}: mean log power by frequency", xlabel="cycles per minute", ylabel="mean log power")
        ax.legend(title="variant")
    fig.savefig(path_spectra, dpi=120)
    plt.close(fig)

    fig, axes = plt.subplots(len(examples), 3, figsize=(13, 3.6 * len(examples)), constrained_layout=True)
    for row, (symbol, (day, by_variant)) in zip(np.atleast_2d(axes), examples.items()):
        for ax, (variant, image) in zip(row, by_variant.items()):
            ax.imshow(image[1:], origin="lower", aspect="auto", cmap="magma")
            ax.set_title(f"{symbol} {day} variant {variant}", fontsize=9)
            ax.set(xlabel="frame", ylabel="frequency row (0 = lowest)")
    fig.savefig(path_examples, dpi=120)
    plt.close(fig)


def _check_extension(config: dict[str, Any]) -> tuple[Path, Any]:
    ext = config["extension"]
    root = Path(ext["root"])
    manifest = json.loads((root / "manifest.json").read_text())
    for symbol in config["symbols"]:
        if hashlib.sha256((root / f"intraday_{symbol}.parquet").read_bytes()).hexdigest() \
                != manifest["sources"][symbol]["sha256"]:
            raise ValueError(f"{symbol}: extension file differs from its data-phase manifest")
    return root, pd.Timestamp(manifest["extension_end_exclusive"]).date()


def run(config_path: Path, run_id: str) -> dict[str, Any]:
    config = yaml.safe_load(config_path.read_text())
    out = Path(config["artifacts"]["root"]) / run_id / "m0"
    if out.exists():
        raise FileExistsError(f"run output already exists: {out}")
    cutoff = time.fromisoformat(config["image"]["cutoff"])
    rho = config["xd"]["rho"]
    dev_population = load_population(config).assign(segment="dev")
    root = Path(config["data"]["snapshot_root"])
    ext_root, ext_end = _check_extension(config)
    if ext_end != dev_population["origin"].min():
        raise ValueError("extension must end where the development population starts")
    daily = _read_development(root / "official_daily.parquet")
    ledger = load_ledger(Path(config["data"]["xd_ledger"]))
    out.mkdir(parents=True)

    summary: dict[str, Any] = {"run_id": run_id,
                               "population": {"dev_sessions": len(dev_population), "digests_match_v53": True},
                               "symbols": {}}
    frames, events, spectra, examples = {}, [], {}, {}
    for symbol in config["symbols"]:
        bars = pd.concat([_read_development(ext_root / f"intraday_{symbol}.parquet"),
                          _read_development(root / f"intraday_{symbol}.parquet")], ignore_index=True)
        close = daily.loc[daily["symbol"] == symbol].set_index("trade_date")["close"].astype(float).sort_index()
        ext_population, dropped = extension_population(bars, close, ext_end)
        if len(ext_population) != config["extension"]["expected_origins"][symbol]:
            raise ValueError(f"{symbol}: {len(ext_population)} extension origins, config expects "
                             f"{config['extension']['expected_origins'][symbol]}")
        population = pd.concat([
            ext_population.assign(validation_fold=-1, fold1_train=True, segment="pre2021"),  # train-only (E13-a)
            dev_population,
        ], ignore_index=True)
        data = build_dataset(symbol, population, bars, daily, ledger, cutoff, rho)
        data.to_parquet(out / f"dataset_{symbol}.parquet", index=False)
        frames[symbol] = data
        events.append(xd_price_check(data, daily, ledger, symbol, config["xd"]).assign(
            segment=lambda x: x["origin"].map(dict(zip(data["origin"], data["segment"])))))

        atc = bars.loc[bars["session"] == "closing_label"].groupby("trade_date")["close"].last().astype(float)
        has_bar = data["origin"].isin(atc.index)
        official_matches_atc = int((data.loc[has_bar, "origin"].map(atc) == data.loc[has_bar, "close_t"]).sum())

        segments = {name: (data["segment"] == name).to_numpy() for name in ("pre2021", "dev")}
        per_variant, spectra[symbol] = {}, {}
        images_by_variant = {}
        for variant in config["image"]["variants"]:
            spec = ImageSpec(variant=variant, cutoff=cutoff, eps=config["image"]["eps"])
            images, facts = build_images(bars, population, spec)
            np.save(out / f"images_{variant}_{symbol}.npy", images)
            facts.assign(segment=data["segment"].to_numpy()).to_parquet(
                out / f"facts_{variant}_{symbol}.parquet", index=False)
            per_variant[variant] = {name: image_summary(images[mask], facts[mask].reset_index(drop=True), spec)
                                    for name, mask in segments.items()}
            images_by_variant[variant] = (images, facts)
            bins = np.arange(1, spec.stft_window // 2 + 1)
            scale = 1 if variant != "C" else 5  # cycles per minute: bin / (stft_window * minutes per sample)
            spectra[symbol][variant] = (bins / (spec.stft_window * scale),
                                        images[segments["dev"], 1:, :].mean(axis=(0, 2)))
        raw_images, raw_facts = images_by_variant["raw"]
        pool = (population["fold1_train"].to_numpy() & segments["dev"]
                & (raw_facts["n_pad"] == 0).to_numpy())
        ranked = raw_facts[pool].sort_values("window_rv")
        pick = ranked.index[len(ranked) // 2]
        examples[symbol] = (str(raw_facts.loc[pick, "origin"]),
                            {v: images_by_variant[v][0][pick] for v in images_by_variant})

        dev = data[segments["dev"]]
        summary["symbols"][symbol] = {
            "origins": {"pre2021": int(segments["pre2021"].sum()), "dev": int(segments["dev"].sum()),
                        "pre2021_dropped": dropped},
            "cutoff_price_matches_image_last_close": int((data["cutoff_price"].to_numpy()
                                                          == raw_facts["last_close"].to_numpy()).sum()),
            "official_close_vs_atc_bar": {"days_with_bar": int(has_bar.sum()),
                                          "equal": official_matches_atc,
                                          "days_without_bar": int((~has_bar).sum())},
            "xd_flag_mismatches_vs_ledger": int(data["xd_flag_mismatch"].sum()),
            "late_or_unannounced_events": int(((data["xd_all_thb"] > 0) & (data["xd_offset_thb"] == 0)).sum()),
            "feature_mean_std": {name: {n: [round(float(data.loc[m, n].mean()), 5),
                                            round(float(data.loc[m, n].std()), 5)] for n in FEATURE_NAMES}
                                 for name, m in segments.items()},
            "b0": {"pre2021": score(data[segments["pre2021"]], rho), "dev": score(dev, rho),
                   **{f"fold{k}": score(dev[dev["validation_fold"] == k], rho) for k in (1, 2, 3, 4)}},
            "images": per_variant,
        }
    plot_diagnostics(spectra, examples, out / "spectra.png", out / "examples.png")

    check = pd.concat(events, ignore_index=True)
    check.to_csv(out / "xd_price_check.csv", index=False)
    boot = config["bootstrap"]
    ratio_ci = {}
    for segment in ("pre2021", "dev", "all"):
        part = check if segment == "all" else check[check["segment"] == segment]
        ratio_ci[segment] = {**{s: median_ci(part.loc[part["symbol"] == s, "ratio"].to_numpy(),
                                             boot["resamples"], boot["seed"]) for s in config["symbols"]},
                             "pooled": median_ci(part["ratio"].to_numpy(), boot["resamples"], boot["seed"]),
                             "drop_sum_over_dividend_sum": round(float(part["drop_thb"].sum()
                                                                       / part["xd_all_thb"].sum()), 3)}
    summary["xd_price_check"] = {
        "ratio_median_ci": ratio_ci,
        "flagged": check.loc[check["flag"], ["symbol", "target", "xd_all_thb", "drop_thb", "sd_thb"]]
        .assign(target=lambda x: x["target"].astype(str)).round(3).to_dict("records"),
    }
    dev_frames = {s: f[f["segment"] == "dev"].reset_index(drop=True) for s, f in frames.items()}
    summary["b0_pooled_log_dev"] = log_rmse_pooled(dev_frames, rho)
    summary["atc_jump_corr_with_y_adj"] = {
        "dev": atc_jump_corr(dev_frames, boot),
        "pre2021": atc_jump_corr({s: f[f["segment"] == "pre2021"].reset_index(drop=True)
                                  for s, f in frames.items()}, boot),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.config, args.run_id), indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
