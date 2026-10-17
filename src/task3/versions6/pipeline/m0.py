"""Task 3 v6 M0: build every development image and report data issues.

No labels are fitted and no model is trained. Next-session closes are read only for the
large-move / XD diagnostic. Run:

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.versions6.pipeline.m0 \
        --config src/task3/versions6/configs/m0.yaml --run-id v6-m0-YYYYMMDD-a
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

from src.task3.versions6.pipeline.images import (
    ImageSpec,
    day_window,
    eligible_bars,
    spectrogram_image,
)

# SET tick-size bands (lower bound THB, tick THB); fixed exchange rule.
TICK_BANDS = ((0, 0.01), (2, 0.02), (5, 0.05), (10, 0.10), (25, 0.25),
              (100, 0.50), (200, 1.00), (400, 2.00))


def tick_size(price: float) -> float:
    return [tick for floor, tick in TICK_BANDS if price >= floor][-1]


def _digest(lines: list[str]) -> str:
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def _read_development(path: Path) -> pd.DataFrame:
    if any(part.lower() == "sealed" for part in path.resolve().parts):
        raise ValueError(f"M0 refuses sealed path: {path}")
    return pd.read_parquet(path)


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


def build_symbol(bars: pd.DataFrame, population: pd.DataFrame, spec: ImageSpec):
    by_day = {day: rows for day, rows in bars.groupby("trade_date", sort=False)}
    images, facts = [], []
    for origin in population["origin"]:
        rows = by_day[origin]
        window = day_window(rows, spec)
        eligible = eligible_bars(rows, spec.cutoff).sort_values("timestamp")
        start = pd.to_datetime(eligible["timestamp"])
        afternoon = start[eligible["session"] == "afternoon"]
        images.append(spectrogram_image(window.returns, spec))
        facts.append({
            "origin": origin,
            "n_available": window.n_available,
            "n_pad": window.n_pad,
            "filled_minutes": window.filled_minutes,
            "zero_return_share": float(np.mean(window.returns[window.n_pad:] == 0.0)),
            "window_rv": float(np.sqrt(np.sum(window.returns ** 2))),
            "last_close": window.last_close,
            "cutoff_price_v52": float(eligible["close"].astype(float).iloc[-1]),
            "first_bar": start.iloc[0].strftime("%H:%M"),
            "afternoon_first_bar": afternoon.iloc[0].strftime("%H:%M") if len(afternoon) else None,
        })
    return np.stack(images), pd.DataFrame(facts)


def large_moves(facts: pd.DataFrame, population: pd.DataFrame, daily: pd.DataFrame,
                events: pd.DataFrame, symbol: str, threshold: int) -> dict[str, Any]:
    close = daily.loc[daily["symbol"] == symbol].set_index("trade_date")["close"].astype(float)
    frame = facts.assign(target=population["target"].to_numpy())
    frame["target_close"] = frame["target"].map(close)
    frame["ticks"] = (frame["target_close"] - frame["last_close"]) / frame["last_close"].map(tick_size)
    dividend_days = set(events.loc[(events["symbol"] == symbol)
                                   & (events["event_type"] == "dividends"), "event_date"])
    frame["dividend_on_target"] = frame["target"].isin(dividend_days)
    large = frame[frame["ticks"].abs() >= threshold]
    return {
        "missing_target_close": int(frame["target_close"].isna().sum()),
        "dividend_target_days": int(frame["dividend_on_target"].sum()),
        "mean_ticks_on_dividend_days": round(float(frame.loc[frame["dividend_on_target"], "ticks"].mean()), 2),
        "large_moves": int(len(large)),
        "large_moves_on_dividend_days": int(large["dividend_on_target"].sum()),
        "largest": large.reindex(large["ticks"].abs().sort_values(ascending=False).index)
        .head(5)[["origin", "target", "ticks", "dividend_on_target"]]
        .assign(origin=lambda x: x["origin"].astype(str), target=lambda x: x["target"].astype(str),
                ticks=lambda x: x["ticks"].round(1))
        .to_dict("records"),
    }


def plot_samples(images: np.ndarray, facts: pd.DataFrame, population: pd.DataFrame,
                 symbol: str, n: int, path: Path) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    candidates = facts[population["fold1_train"].to_numpy() & (facts["n_pad"] == 0).to_numpy()]
    ranked = candidates.sort_values("window_rv")
    picks = list(ranked.index[:n]) + list(ranked.index[-n:])
    fig, axes = plt.subplots(2, n, figsize=(4 * n, 6), constrained_layout=True)
    for ax, index in zip(axes.ravel(), picks):
        kind = "quiet" if index in ranked.index[:n] else "volatile"
        ax.imshow(images[index][1:], origin="lower", aspect="auto", cmap="magma")
        ax.set_title(f"{symbol} {facts.loc[index, 'origin']} ({kind})\nRV {facts.loc[index, 'window_rv']:.4f}",
                     fontsize=9)
        ax.set_xlabel("frame (8 min, last = 15:28-15:59)")
        ax.set_ylabel("frequency row (0 = 32-min period, 15 = 2-min)")
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return [str(facts.loc[i, "origin"]) for i in picks]


def run(config_path: Path, run_id: str) -> dict[str, Any]:
    config = yaml.safe_load(config_path.read_text())
    out = Path(config["artifacts"]["root"]) / run_id / "m0"
    if out.exists():
        raise FileExistsError(f"run output already exists: {out}")
    image_cfg = config["image"]
    spec = ImageSpec(cutoff=time.fromisoformat(image_cfg["cutoff"]), window=image_cfg["window"],
                     stft_window=image_cfg["stft_window"], hop=image_cfg["hop"], eps=image_cfg["eps"])
    population = load_population(config)
    root = Path(config["data"]["snapshot_root"])
    daily = _read_development(root / "official_daily.parquet")
    events = pd.DataFrame(json.loads(Path(config["data"]["corporate_actions"]).read_text())["events"])
    events["event_date"] = pd.to_datetime(events["event_date"]).dt.date
    out.mkdir(parents=True)

    summary: dict[str, Any] = {"run_id": run_id, "image_shape": list(spec.shape),
                               "population": {"sessions": len(population), "digests_match_v53": True},
                               "symbols": {}}
    for symbol in config["symbols"]:
        images, facts = build_symbol(_read_development(root / f"intraday_{symbol}.parquet"), population, spec)
        np.save(out / f"images_{symbol}.npy", images)
        facts.to_parquet(out / f"facts_{symbol}.parquet", index=False)
        year = pd.to_datetime(facts["origin"]).dt.year
        log_power = images[:, 1:, :]
        dead = np.isclose(log_power, np.log(spec.eps), atol=1e-4).all(axis=1)  # no price change in frame
        summary["symbols"][symbol] = {
            "images": int(len(images)),
            "finite": bool(np.isfinite(images).all()),
            "last_close_matches_v52_cutoff_price": int((facts["last_close"] == facts["cutoff_price_v52"]).sum()),
            "padded_days": int((facts["n_pad"] > 0).sum()),
            "max_pad": int(facts["n_pad"].max()),
            "padded_days_by_year": facts[facts["n_pad"] > 0].groupby(year).size().to_dict(),
            "n_available_quantiles": facts["n_available"].quantile([0.01, 0.05, 0.5]).round().astype(int)
            .to_dict(),
            "filled_minute_share": round(float(facts["filled_minutes"].sum()
                                               / (facts["n_available"] + 2).sum()), 4),
            "zero_return_share_mean": round(float(facts["zero_return_share"].mean()), 3),
            "afternoon_first_bar_mode_by_year": facts.groupby(year)["afternoon_first_bar"]
            .agg(lambda s: s.mode().iat[0]).to_dict(),
            "first_bar_range": [facts["first_bar"].min(), facts["first_bar"].max()],
            "mean_log_power_by_bin": np.round(log_power.mean(axis=(0, 2)), 2).tolist(),
            "dead_frame_share": round(float(dead.mean()), 4),
            "days_with_dead_frame": int(dead.any(axis=1).sum()),
            "direction_row_std": round(float(images[:, 0, :].std()), 5),
            "xd_and_large_moves": large_moves(facts, population, daily, events, symbol,
                                              config["diagnostics"]["large_move_ticks"]),
            "sample_days": plot_samples(images, facts, population, symbol,
                                        config["diagnostics"]["samples_per_kind"],
                                        out / f"samples_{symbol}.png"),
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
