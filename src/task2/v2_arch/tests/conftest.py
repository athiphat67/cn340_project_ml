"""Shared fixtures for the Task 2 test suite (build guide section 1.3)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

SRC_DIR = Path(__file__).resolve().parents[2]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

try:
    import torch

    torch.set_num_threads(1)
except ImportError:
    torch = None


def make_daily_fixture(
    symbol: str = "KBANK",
    start: str = "2024-01-01",
    end: str = "2024-12-31",
    seed: int = 7,
) -> pd.DataFrame:
    """Deterministic daily OHLCV fixture: geometric walk, sigma~1.5%/day,
    lognormal volume, occasional gap opens."""
    rng = np.random.default_rng(seed)
    days = pd.bdate_range(start, end)
    n = len(days)
    log_ret = rng.normal(0.0002, 0.015, size=n)
    close = 100.0 * np.exp(np.cumsum(log_ret))
    prev_close = np.concatenate([[100.0], close[:-1]])
    gap_mask = rng.random(n) < 0.10
    gap = np.where(gap_mask, rng.normal(0.0, 0.008, size=n), 0.0)
    open_ = prev_close * np.exp(gap)
    upper = np.abs(rng.normal(0.0, 0.004, size=n)) + 0.0005
    lower = np.abs(rng.normal(0.0, 0.004, size=n)) + 0.0005
    high = np.maximum(open_, close) * (1.0 + upper)
    low = np.minimum(open_, close) * (1.0 - lower)
    volume = rng.lognormal(mean=13.0, sigma=0.6, size=n).round()
    stamps = [d.replace(hour=17, minute=0).tz_localize("Asia/Bangkok") for d in days]
    return pd.DataFrame(
        {
            "timestamp": stamps,
            "symbol": symbol,
            "open": open_.round(4),
            "high": high.round(4),
            "low": low.round(4),
            "close": close.round(4),
            "volume": volume.astype("int64"),
        }
    )


INTRADAY_STAMP_MINUTES = [600, 630, 660, 690, 720, 840, 870, 900, 930]


def make_intraday_fixture(
    symbol: str = "KBANK",
    dates: list[str] | None = None,
    seed: int = 11,
    include_break: bool = True,
) -> pd.DataFrame:
    """Session-aware 30-min bars; optionally one deliberate noon-break row."""
    dates = dates or ["2024-03-04", "2024-03-05"]
    rng = np.random.default_rng(seed)
    price = 100.0
    rows = []
    for date_str in dates:
        day = pd.Timestamp(date_str)
        for minutes in INTRADAY_STAMP_MINUTES:
            ret = rng.normal(0.0, 0.0035)
            open_ = price
            close = price * np.exp(ret)
            high = max(open_, close) * 1.001
            low = min(open_, close) * 0.999
            stamp = day.replace(minute=0) + pd.Timedelta(minutes=int(minutes))
            rows.append(
                {
                    "timestamp": stamp.tz_localize("Asia/Bangkok"),
                    "symbol": symbol,
                    "open": round(open_, 4),
                    "high": round(high, 4),
                    "low": round(low, 4),
                    "close": round(close, 4),
                    "volume": int(rng.lognormal(9.0, 0.4)),
                }
            )
            price = close
        if include_break and date_str == dates[0]:
            break_stamp = day.replace(hour=12, minute=30).tz_localize("Asia/Bangkok")
            rows.append(
                {
                    "timestamp": break_stamp,
                    "symbol": symbol,
                    "open": round(price, 4),
                    "high": round(price * 1.001, 4),
                    "low": round(price * 0.999, 4),
                    "close": round(price, 4),
                    "volume": 1000,
                }
            )
    return pd.DataFrame(rows)


@pytest.fixture(scope="session")
def daily_fixture_kbank() -> pd.DataFrame:
    return make_daily_fixture("KBANK", "2016-09-01", "2023-08-20", seed=101)


@pytest.fixture(scope="session")
def daily_fixture_advanc() -> pd.DataFrame:
    return make_daily_fixture("ADVANC", "2016-09-01", "2023-08-20", seed=202)


def write_daily_csv(df: pd.DataFrame, path: Path) -> Path:
    frame = df.copy()
    frame["timestamp"] = frame["timestamp"].map(lambda ts: ts.isoformat())
    frame.to_csv(path, index=False)
    return path


def minimal_valid_frame(n: int = 6, symbol: str = "KBANK") -> pd.DataFrame:
    """Tiny hand-built frame that passes validation, easy to mutate in tests."""
    stamps = [
        pd.Timestamp("2024-06-03 17:00"),
        pd.Timestamp("2024-06-04 17:00"),
        pd.Timestamp("2024-06-05 17:00"),
        pd.Timestamp("2024-06-06 17:00"),
        pd.Timestamp("2024-06-07 17:00"),
        pd.Timestamp("2024-06-10 17:00"),
    ][:n]
    closes = np.linspace(100.0, 105.0, n)
    return pd.DataFrame(
        {
            "timestamp": [s.tz_localize("Asia/Bangkok") for s in stamps],
            "symbol": symbol,
            "open": (closes - 0.5).round(4),
            "high": (closes + 1.0).round(4),
            "low": (closes - 1.0).round(4),
            "close": closes.round(4),
            "volume": np.arange(1_000, 1_000 + 100 * n, 100),
        }
    )


pytest_plugins: list[str] = []


def build_split_env(base_dir: Path, symbol: str = "KBANK", seed: int = 5) -> dict:
    """Write chronological train/valid/test parquet splits + manifest for tests.

    Uses :func:`make_daily_fixture` (one year of business days) split
    70/15/15 by date, mirroring the real manifest schema so the production
    loaders run unmodified.
    """
    base_dir = Path(base_dir)
    df = make_daily_fixture(symbol, "2024-01-01", "2024-12-31", seed=seed)
    dates = pd.DatetimeIndex(df["timestamp"].dt.normalize().unique())
    n = len(dates)
    t_end, v_end = int(n * 0.70), int(n * 0.85)
    windows = {
        "train": {
            "start_date": str(dates[0].date()),
            "end_date_exclusive": str(dates[t_end].date()),
        },
        "valid": {
            "start_date": str(dates[t_end].date()),
            "end_date_exclusive": str(dates[v_end].date()),
        },
        "test": {
            "start_date": str(dates[v_end].date()),
            "end_date_exclusive": str((dates[-1] + pd.Timedelta(days=1)).date()),
        },
    }
    split_dir = base_dir / "splits"
    split_dir.mkdir(parents=True, exist_ok=True)
    slices = {"train": (0, t_end), "valid": (t_end, v_end), "test": (v_end, n)}
    date_sets = {label: set(dates[lo:hi]) for label, (lo, hi) in slices.items()}
    for label in ("train", "valid", "test"):
        part = df[df["timestamp"].dt.normalize().isin(date_sets[label])]
        part.to_parquet(split_dir / f"{label}.parquet", index=False)
    manifest = {"status": "PASS", "windows": windows}
    (split_dir / "split_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return {"split_dir": split_dir, "manifest_path": split_dir / "split_manifest.json", "symbol": symbol}


def make_test_config(output_root: Path, env: dict, training: dict | None = None) -> Path:
    """Dump a fast-training task2 config pointing at the tmp split env."""
    output_root = Path(output_root)
    cfg = {
        "data": {
            "interval": "1d",
            "timezone": "Asia/Bangkok",
            "symbols": [env["symbol"]],
            "split_dir": str(env["split_dir"]),
            "manifest_path": str(env["manifest_path"]),
            "split_files": {"train": "train.parquet", "valid": "valid.parquet", "test": "test.parquet"},
        },
        "features": {
            "groups_enabled": ["momentum", "trend", "oscillator", "volatility", "volume", "gap"],
            "winsorize": {
                "enabled": True,
                "lower_quantile": 0.01,
                "upper_quantile": 0.99,
                "columns": ["r1", "r2", "r5", "r20", "mom_diff_1_5", "gap", "gap_atr", "gap_rv_ratio", "vol_z20", "vol_trend5"],
            },
            "rolling_zscore": {
                "enabled": False,
                "window": 60,
                "columns": ["rv5", "dist_sma20"],
            },
        },
        "seed": 7,
        "paths": {
            "reports_dir": str(output_root / "reports"),
            "experiments_dir": str(output_root / "experiments"),
            "artifacts_dir": str(output_root / "artifacts"),
            "predictions_dir": str(output_root / "predictions"),
        },
        "evaluation": {
            "threshold": 0.5,
            "threshold_sweep": {"start": 0.40, "stop": 0.60, "step": 0.10},
            "threshold_metric": "balanced_accuracy",
        },
        "training": training
        or {"pos_weight": False, "lr": 0.003, "weight_decay": 0.0001, "batch_size": 64, "max_epochs": 4, "patience": 2},
        "models": {
            "mlp": {"dropout": 0.1},
            "gru": {"seq_len": 20, "hidden_size": 16, "num_layers": 1},
        },
    }
    output_root.mkdir(parents=True, exist_ok=True)
    config_path = output_root / "config_task2_test.yaml"
    with open(config_path, "w", encoding="utf-8") as handle:
        yaml.safe_dump(cfg, handle)
    return config_path


@pytest.fixture()
def split_env(tmp_path):
    return build_split_env(tmp_path, seed=5)


def rising_closes_frame(symbol: str = "KBANK", n: int = 120) -> pd.DataFrame:
    """Frame whose close rises every day → Up share ≈ 1 (STOP-flag trigger)."""
    stamps = pd.bdate_range("2024-01-02", periods=n)
    closes = np.linspace(100.0, 200.0, n).round(4)
    opens = closes - 0.5
    return pd.DataFrame(
        {
            "timestamp": [s.tz_localize("Asia/Bangkok") + pd.Timedelta(hours=17) for s in stamps],
            "symbol": symbol,
            "open": opens.round(4),
            "high": (closes + 1.0).round(4),
            "low": (closes - 1.0).round(4),
            "close": closes,
            "volume": np.arange(1_000, 1_000 + 100 * n, 100),
        }
    )
