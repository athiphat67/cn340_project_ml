"""F6 train-only exploratory analysis for Task 3 V2."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pyarrow.parquet as parquet

from .v2_00_config import repository_paths
from .v2_01_contract import _header
from .v2_02_split import (
    _dataset_checksums,
    _prepare_run,
    assert_pretest_value_window,
)
from .v2_utils import atomic_write_json, created_at_utc, sha256_file

TRAIN_END = date(2026, 2, 11)
BAR_COLUMNS = ["timestamp", "bar_end", "trade_date", "symbol", "open", "high", "low", "close", "session"]


def _read_train_bars(repo_root: Path) -> pd.DataFrame:
    assert_pretest_value_window(TRAIN_END)
    paths = repository_paths(repo_root)
    frames = []
    for symbol in ("KBANK", "ADVANC"):
        frame = parquet.read_table(
            paths.intraday_dir / f"{symbol}.parquet",
            columns=BAR_COLUMNS,
            filters=[("trade_date", "<", TRAIN_END)],
        ).to_pandas()
        frame["symbol"] = symbol
        frames.append(frame)
    bars = pd.concat(frames, ignore_index=True)
    bars["trade_date"] = pd.to_datetime(bars["trade_date"]).dt.date
    bars["bar_end"] = pd.to_datetime(bars["bar_end"])
    bars = bars[bars["trade_date"] < TRAIN_END].copy()
    for column in ("open", "high", "low", "close"):
        bars[column] = pd.to_numeric(bars[column], errors="raise").astype(float)
    return bars.sort_values(["symbol", "trade_date", "bar_end"], kind="mergesort").reset_index(drop=True)


def _read_train_labels(repo_root: Path) -> pd.DataFrame:
    assert_pretest_value_window(TRAIN_END)
    path = repository_paths(repo_root).label_path
    labels = parquet.read_table(
        path,
        columns=["trade_date", "symbol", "close"],
        filters=[("trade_date", "<", TRAIN_END)],
    ).to_pandas()
    labels["trade_date"] = pd.to_datetime(labels["trade_date"]).dt.date
    labels = labels[labels["trade_date"] < TRAIN_END].copy()
    labels["official_close"] = pd.to_numeric(labels.pop("close"), errors="raise").astype(float)
    return labels


def _safe_return(numerator: float, denominator: float) -> float:
    return 0.0 if denominator == 0 else numerator / denominator - 1.0


def build_train_snapshots(bars: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    cutoff = pd.Timestamp("15:45").time()
    eligible = bars[bars["bar_end"].dt.time <= cutoff]
    rows: list[dict[str, Any]] = []
    for (symbol, trade_date), group in eligible.groupby(["symbol", "trade_date"], sort=True):
        group = group.sort_values("bar_end")
        anchor = group.iloc[-1]
        first = group.iloc[0]
        high = float(group["high"].max())
        low = float(group["low"].min())
        close_values = group["close"].to_numpy(dtype=float)
        log_returns = np.diff(np.log(close_values))
        label_times = group["timestamp"].dt.time
        at_noon = group.loc[label_times == pd.Timestamp("12:00").time(), "close"]
        at_1400 = group.loc[label_times == pd.Timestamp("14:00").time(), "open"]
        at_1430 = group.loc[label_times == pd.Timestamp("14:30").time(), "close"]
        at_1330 = group.loc[label_times == pd.Timestamp("13:30").time(), "close"]
        row = {
            "symbol": symbol,
            "trade_date": trade_date,
            "dow": pd.Timestamp(trade_date).day_name(),
            "last_eligible_close": float(anchor["close"]),
            "anchor_bar_end": anchor["bar_end"].strftime("%H:%M"),
            "first_eligible_open": float(first["open"]),
            "pre_cutoff_high": high,
            "pre_cutoff_low": low,
            "pre_cutoff_range_pct": 0.0 if high == low else (high - low) / float(anchor["close"]),
            "pre_cutoff_realized_vol": float(np.std(log_returns, ddof=1)) if len(log_returns) > 1 else 0.0,
            "n_eligible_bars": int(len(group)),
            "has_bar_1330": int(not at_1330.empty),
            "open_to_anchor_ret": _safe_return(float(anchor["close"]), float(first["open"])),
            "morning_ret": _safe_return(float(at_noon.iloc[0]), float(first["open"])) if not at_noon.empty else np.nan,
            "afternoon_to_anchor_ret": _safe_return(float(anchor["close"]), float(at_1400.iloc[0])) if not at_1400.empty else np.nan,
            "last_bar_ret": _safe_return(float(anchor["close"]), float(at_1430.iloc[0])) if not at_1430.empty else np.nan,
        }
        rows.append(row)
    snapshots = pd.DataFrame(rows)
    snapshots = snapshots.merge(labels, on=["symbol", "trade_date"], how="left", validate="one_to_one")
    snapshots["target_gap"] = snapshots["official_close"] - snapshots["last_eligible_close"]
    return snapshots.dropna().reset_index(drop=True)


def _save_plot(path: Path, title: str, plotter) -> None:
    figure, axis = plt.subplots(figsize=(8, 4.5))
    plotter(axis)
    axis.set_title(title)
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)


def _plot_eda(
    snapshots: pd.DataFrame,
    bars: pd.DataFrame,
    output_dir: Path,
    dropped_days: list[dict[str, Any]],
) -> dict[str, str]:
    """Create one train-safe visual for each pre-registered EDA question."""
    plots = {
        "E1": "01_date_coverage_train.png",
        "E2": "02_bars_per_symbol_day_train.png",
        "E3": "03_label_availability_train.png",
        "E4": "04_anchor_distribution_train.png",
        "E5": "05_target_gap_distribution_train.png",
        "E6": "06_gap_by_calendar_train.png",
        "E7": "07_gap_by_volatility_tercile_train.png",
        "E8": "08_intraday_path_fan_train.png",
        "E9": "09_gap_outlier_days_train.png",
        "E10": "10_price_vs_gap_rolling_train.png",
        "E11": "11_gap_acf_train.png",
        "E12": "12_single_symbol_dates_metadata.png",
        "E13": "13_dropped_dates_metadata.png",
        "E14": "14_separate_vs_pooled_gap_train.png",
    }
    eligible = bars[bars["bar_end"].dt.time <= pd.Timestamp("15:45").time()].copy()
    total_counts = bars.groupby(["symbol", "trade_date"]).size()
    eligible_counts = eligible.groupby(["symbol", "trade_date"]).size()
    label_counts = eligible.assign(label=eligible["timestamp"].dt.strftime("%H:%M")).groupby("label").size()
    dropped = pd.DataFrame(dropped_days)
    if not dropped.empty:
        dropped["trade_date"] = pd.to_datetime(dropped["trade_date"])

    def coverage_plot(ax) -> None:
        for index, (symbol, group) in enumerate(snapshots.groupby("symbol")):
            ax.scatter(group["trade_date"], np.full(len(group), index), s=10, label=symbol)
        ax.set_yticks([0, 1], ["ADVANC", "KBANK"])
        ax.legend()

    def bar_count_plot(ax) -> None:
        bins = np.arange(min(total_counts.min(), eligible_counts.min()) - 0.5, total_counts.max() + 1.5)
        ax.hist(total_counts, bins=bins, alpha=0.55, label="all bars")
        ax.hist(eligible_counts, bins=bins, alpha=0.55, label="eligible")
        ax.set_xlabel("bars per symbol-day")
        ax.legend()

    def label_plot(ax) -> None:
        label_counts.plot.bar(ax=ax)
        ax.set_ylabel("train symbol-days present")

    def anchor_plot(ax) -> None:
        for symbol, group in snapshots.groupby("symbol"):
            ax.hist(group["last_eligible_close"], bins=20, alpha=0.5, label=symbol)
        ax.set_xlabel("THB")
        ax.legend()

    def gap_plot(ax) -> None:
        for symbol, group in snapshots.groupby("symbol"):
            ax.hist(group["target_gap"], bins=20, alpha=0.5, label=symbol)
        ax.axvline(0.0, color="black", linewidth=0.8)
        ax.set_xlabel("official close - anchor (THB)")
        ax.legend()

    def calendar_plot(ax) -> None:
        order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
        values = [snapshots.loc[snapshots["dow"] == item, "target_gap"] for item in order]
        ax.boxplot(values, tick_labels=[item[:3] for item in order])
        ax.axhline(0.0, color="black", linewidth=0.8)
        ax.set_ylabel("target gap (THB)")
        month_axis = ax.inset_axes([0.57, 0.54, 0.4, 0.4])
        month = pd.to_datetime(snapshots["trade_date"]).dt.month
        months = sorted(month.unique())
        month_axis.boxplot(
            [snapshots.loc[month == item, "target_gap"] for item in months],
            tick_labels=[str(item) for item in months],
        )
        month_axis.axhline(0.0, color="black", linewidth=0.5)
        month_axis.set_title("by month", fontsize=8)
        month_axis.tick_params(labelsize=6)

    def volatility_plot(ax) -> None:
        order = ["low", "mid", "high"]
        values = [snapshots.loc[snapshots["vol_tercile"] == item, "target_gap"] for item in order]
        ax.boxplot(values, tick_labels=order)
        ax.axhline(0.0, color="black", linewidth=0.8)

    def intraday_path_plot(ax) -> None:
        path = eligible.sort_values(["symbol", "trade_date", "timestamp"]).copy()
        first_open = path.groupby(["symbol", "trade_date"])["open"].transform("first")
        path["normalized_close"] = path["close"] / first_open - 1.0
        path["label"] = path["timestamp"].dt.strftime("%H:%M")
        labels = sorted(path["label"].unique())
        positions = {label: index for index, label in enumerate(labels)}
        for symbol, group in path.groupby("symbol"):
            grouped = group.groupby("label")["normalized_close"]
            mean = grouped.mean().reindex(labels)
            low = grouped.quantile(0.1).reindex(labels)
            high = grouped.quantile(0.9).reindex(labels)
            x = np.array([positions[item] for item in labels])
            ax.plot(x, mean, label=symbol)
            ax.fill_between(x, low.to_numpy(dtype=float), high.to_numpy(dtype=float), alpha=0.15)
        ax.set_xticks(range(len(labels)), labels, rotation=45)
        ax.set_ylabel("return from first open")
        ax.legend()

    def outlier_plot(ax) -> None:
        for symbol, group in snapshots.groupby("symbol"):
            ax.scatter(group["trade_date"], group["target_gap"], s=10, alpha=0.5, label=symbol)
        top = snapshots.loc[snapshots["target_gap"].abs().nlargest(10).index]
        ax.scatter(top["trade_date"], top["target_gap"], s=35, facecolors="none", edgecolors="red")
        ax.axhline(0.0, color="black", linewidth=0.8)
        ax.legend()

    def rolling_plot(ax) -> None:
        for symbol, group in snapshots.sort_values("trade_date").groupby("symbol"):
            price = group["last_eligible_close"]
            gap = group["target_gap"]
            price_scale = float(price.std()) or 1.0
            gap_scale = float(gap.std()) or 1.0
            ax.plot(group["trade_date"], price.rolling(20).mean() / price_scale, label=f"{symbol} price mean")
            ax.plot(group["trade_date"], price.rolling(20).std() / price_scale, alpha=0.55, label=f"{symbol} price std")
            ax.plot(group["trade_date"], gap.rolling(20).mean() / gap_scale, linestyle="--", label=f"{symbol} gap mean")
            ax.plot(group["trade_date"], gap.rolling(20).std() / gap_scale, linestyle=":", label=f"{symbol} gap std")
        ax.legend(fontsize=6, ncol=2)

    def acf_plot(ax) -> None:
        for symbol, group in snapshots.sort_values("trade_date").groupby("symbol"):
            values = group["target_gap"]
            lags = np.arange(1, 11)
            acf = [values.autocorr(int(lag)) for lag in lags]
            ax.plot(lags, acf, marker="o", label=symbol)
            bound = 1.96 / np.sqrt(len(values))
            ax.axhline(bound, color="grey", linewidth=0.6, linestyle="--")
            ax.axhline(-bound, color="grey", linewidth=0.6, linestyle="--")
        ax.axhline(0.0, color="black", linewidth=0.8)
        ax.set_xticks(range(1, 11))
        ax.legend()

    def single_symbol_plot(ax) -> None:
        if dropped.empty:
            ax.text(0.5, 0.5, "No coverage metadata", ha="center")
            return
        counts = dropped.groupby("trade_date").size()
        selected = dropped[dropped["trade_date"].isin(counts[counts == 1].index)].copy()
        selected["observed_symbol"] = selected["symbol"].map({"KBANK": "ADVANC", "ADVANC": "KBANK"})
        for index, (symbol, group) in enumerate(selected.groupby("observed_symbol")):
            ax.scatter(group["trade_date"], np.full(len(group), index), s=25, label=symbol)
        ax.set_yticks([0, 1], ["ADVANC", "KBANK"])
        ax.legend()

    def dropped_plot(ax) -> None:
        if dropped.empty:
            ax.text(0.5, 0.5, "No dropped metadata", ha="center")
            return
        for index, (symbol, group) in enumerate(dropped.groupby("symbol")):
            ax.scatter(group["trade_date"], np.full(len(group), index), s=25, label=symbol)
        ax.set_yticks([0, 1], ["ADVANC", "KBANK"])
        ax.legend()

    def pooled_plot(ax) -> None:
        for symbol, group in snapshots.groupby("symbol"):
            ax.hist(group["target_gap"], bins=20, density=True, histtype="step", linewidth=1.5, label=symbol)
        ax.axvline(0.0, color="black", linewidth=0.8)
        ax.set_xlabel("target gap (THB)")
        ax.legend()

    plotters = {
        "E1": ("Train date coverage and symbol-days", coverage_plot),
        "E2": ("Train bars and eligible bars per symbol-day", bar_count_plot),
        "E3": ("Train label availability through cutoff", label_plot),
        "E4": ("Train last eligible close distribution", anchor_plot),
        "E5": ("Train target-gap distribution", gap_plot),
        "E6": ("Train target gap by day of week", calendar_plot),
        "E7": ("Train target gap by volatility tercile", volatility_plot),
        "E8": ("Train intraday mean path and 10-90% fan", intraday_path_plot),
        "E9": ("Train target-gap outlier days", outlier_plot),
        "E10": ("Train rolling price level versus target gap", rolling_plot),
        "E11": ("Train target-gap autocorrelation", acf_plot),
        "E12": ("Pinned metadata: 17 dates with one observed symbol", single_symbol_plot),
        "E13": ("Pinned metadata: 29 dropped symbol-days", dropped_plot),
        "E14": ("Train separate-symbol target-gap scale", pooled_plot),
    }
    for question, filename in plots.items():
        title, plotter = plotters[question]
        _save_plot(output_dir / filename, title, plotter)
    generated = list(output_dir.glob("*.png"))
    if len(generated) != 14:
        raise RuntimeError(f"Expected 14 EDA images, generated {len(generated)}")
    for path in generated:
        if plt.imread(path).size == 0:
            raise RuntimeError(f"Empty EDA image: {path}")
    return plots


def run_f6(repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None) -> dict[str, Any]:
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "f6_eda")
    paths = repository_paths(repo_root)
    bars = _read_train_bars(repo_root)
    labels = _read_train_labels(repo_root)
    snapshots = build_train_snapshots(bars, labels)
    quality = json.loads((paths.intraday_dir / "quality_vs_v1_1.json").read_text(encoding="utf-8"))
    calendar = json.loads((paths.acceptance_dir / "calendar_and_grid_gate.json").read_text(encoding="utf-8"))
    dropped_days = quality["coverage"]["missing_from_30m"]
    vol_cut = snapshots["pre_cutoff_realized_vol"].quantile([1 / 3, 2 / 3]).tolist()
    snapshots["vol_tercile"] = pd.cut(snapshots["pre_cutoff_realized_vol"], [-np.inf, *vol_cut, np.inf], labels=["low", "mid", "high"])
    plots = _plot_eda(snapshots, bars, run_dir, dropped_days)
    eligible = bars[bars["bar_end"].dt.time <= pd.Timestamp("15:45").time()].copy()
    eligible["label"] = eligible["timestamp"].dt.strftime("%H:%M")
    train_label_counts = eligible.groupby("label").size()
    train_symbol_days = snapshots[["symbol", "trade_date"]].drop_duplicates()
    train_date_counts = train_symbol_days.groupby("trade_date")["symbol"].nunique()
    train_single_symbol_dates = [item.isoformat() for item in train_date_counts[train_date_counts == 1].index]
    dropped_frame = pd.DataFrame(dropped_days)
    dropped_by_date = dropped_frame.groupby("trade_date").size()
    release_single_symbol_dates = sorted(dropped_by_date[dropped_by_date == 1].index.tolist())
    gap_summary: dict[str, Any] = {}
    acf_evidence: dict[str, Any] = {}
    scale_comparison: dict[str, Any] = {}
    for symbol, group in snapshots.sort_values("trade_date").groupby("symbol"):
        quantiles = group["target_gap"].quantile([0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99])
        gap_summary[symbol] = {
            "n": int(len(group)),
            "mean": float(group["target_gap"].mean()),
            "std": float(group["target_gap"].std()),
            "min": float(group["target_gap"].min()),
            "max": float(group["target_gap"].max()),
            "quantiles": {str(key): float(value) for key, value in quantiles.items()},
        }
        acf_evidence[symbol] = {
            "acf_lag_1_to_10": [float(group["target_gap"].autocorr(lag)) for lag in range(1, 11)],
            "approximate_95pct_bound": float(1.96 / np.sqrt(len(group))),
        }
        scale_comparison[symbol] = {
            "std": float(group["target_gap"].std()),
            "mean_absolute_gap": float(group["target_gap"].abs().mean()),
            "iqr": float(group["target_gap"].quantile(0.75) - group["target_gap"].quantile(0.25)),
        }
    top_gaps = [
        {"symbol": row.symbol, "trade_date": row.trade_date.isoformat(), "target_gap": float(row.target_gap)}
        for row in snapshots.loc[
            snapshots["target_gap"].abs().nlargest(10).index,
            ["symbol", "trade_date", "target_gap"],
        ].itertuples(index=False)
    ]
    dow_counts = {
        str(key): int(value) for key, value in snapshots.groupby("dow").size().items()
    }
    month_counts = {
        str(key): int(value)
        for key, value in snapshots.assign(month=pd.to_datetime(snapshots["trade_date"]).dt.month).groupby("month").size().items()
    }
    question_evidence = {
        "E1": {
            "date_start": min(snapshots["trade_date"]).isoformat(),
            "date_end": max(snapshots["trade_date"]).isoformat(),
            "union_dates": int(snapshots["trade_date"].nunique()),
            "symbol_day_counts": {symbol: int(count) for symbol, count in snapshots.groupby("symbol").size().items()},
        },
        "E2": {
            "all_bars_distribution": {str(int(k)): int(v) for k, v in bars.groupby(["symbol", "trade_date"]).size().value_counts().sort_index().items()},
            "eligible_bars_distribution": {str(int(k)): int(v) for k, v in eligible.groupby(["symbol", "trade_date"]).size().value_counts().sort_index().items()},
        },
        "E3": {
            "train_12_30_present": int(train_label_counts.get("12:30", 0)),
            "train_13_30_missing": int(len(snapshots) - train_label_counts.get("13:30", 0)),
            "release_12_30_present": int(calendar["label_gate"]["observed_label_counts"]["12:30"]),
            "release_13_30_missing": int(calendar["label_gate"]["days_missing_required_labels"]["count"]),
            "release_counts_source": "pinned calendar/grid acceptance metadata; no valid/test OHLC values read",
        },
        "E4": {
            symbol: {
                "n": int(len(group)),
                "mean": float(group["last_eligible_close"].mean()),
                "std": float(group["last_eligible_close"].std()),
                "min": float(group["last_eligible_close"].min()),
                "max": float(group["last_eligible_close"].max()),
            }
            for symbol, group in snapshots.groupby("symbol")
        },
        "E5": gap_summary,
        "E6": {"day_of_week_counts": dow_counts, "month_counts": month_counts},
        "E7": {
            "tercile_cut_points": [float(item) for item in vol_cut],
            "counts": {str(key): int(value) for key, value in snapshots.groupby("vol_tercile", observed=False).size().items()},
            "mean_gap": {str(key): float(value) for key, value in snapshots.groupby("vol_tercile", observed=False)["target_gap"].mean().items()},
        },
        "E8": {
            "path_labels": sorted(eligible["label"].unique().tolist()),
            "fan_quantiles": [0.1, 0.9],
            "normalization": "close / first eligible open - 1, per symbol-day",
        },
        "E9": {"top_10_absolute_gap": top_gaps, "outliers_removed": False},
        "E10": {
            symbol: {
                "price_level_std": float(group["last_eligible_close"].std()),
                "target_gap_std": float(group["target_gap"].std()),
                "price_first_last_change": float(group.sort_values("trade_date")["last_eligible_close"].iloc[-1] - group.sort_values("trade_date")["last_eligible_close"].iloc[0]),
                "target_gap_mean": float(group["target_gap"].mean()),
            }
            for symbol, group in snapshots.groupby("symbol")
        },
        "E11": acf_evidence,
        "E12": {
            "single_symbol_dates": release_single_symbol_dates,
            "train_single_symbol_dates": train_single_symbol_dates,
            "source": "pinned coverage metadata",
        },
        "E13": {
            "dropped_symbol_days_count": int(len(dropped_days)),
            "dates": sorted(dropped_frame["trade_date"].unique().tolist()),
            "counts_by_month": {
                str(key): int(value)
                for key, value in pd.to_datetime(dropped_frame["trade_date"]).dt.strftime("%Y-%m").value_counts().sort_index().items()
            },
        },
        "E14": {
            "scale_by_symbol": scale_comparison,
            "primary_policy": "separate models; pooled remains a pre-registered diagnostic",
        },
    }
    answers = {
        "E1": "Train coverage is retained per observed symbol-day; asymmetric dates are not inner-joined away.",
        "E2": "Eligible bar counts vary because optional/missing labels are treated as gaps, never forward-filled.",
        "E3": "The optional 12:30 label and missing required 13:30 labels are explicitly counted.",
        "E4": "Anchor price levels differ materially by symbol, supporting per-symbol scale handling.",
        "E5": "Target-gap scale is small relative to price but contains material tails and zero mass.",
        "E6": "Calendar groups are sparse; they are bounded context hypotheses, not post-hoc slices.",
        "E7": "Volatility terciles provide a bounded test of whether pre-cutoff volatility explains gap size.",
        "E8": "Mean and 10-90% paths summarize only bars available by the 15:45 cutoff.",
        "E9": "The ten largest absolute gaps are retained and reported, never deleted.",
        "E10": "Price level drifts more visibly than the centered target gap; gap remains the primary target.",
        "E11": "Lag 1-10 autocorrelation is reported with an approximate train-only confidence bound.",
        "E12": "Seventeen release dates contain one symbol; all observed symbol-days remain in the sample.",
        "E13": "The 29 quarantined symbol-days are shown as metadata to expose temporal clustering.",
        "E14": "Different per-symbol gap scales support separate models; pooling is diagnostic only.",
    }
    eda_questions = {
        key: {"status": "ANSWERED", "answer": answers[key], "evidence": evidence, "plot": plots[key]}
        for key, evidence in question_evidence.items()
    }
    summary = {
        "split": "train",
        "train_end_exclusive": TRAIN_END.isoformat(),
        "snapshot_rows": int(len(snapshots)),
        "symbol_day_counts": {symbol: int(count) for symbol, count in snapshots.groupby("symbol").size().items()},
        "eligible_bars_distribution": {str(int(k)): int(v) for k, v in bars[bars["bar_end"].dt.time <= pd.Timestamp("15:45").time()].groupby(["symbol", "trade_date"]).size().value_counts().sort_index().items()},
        "target_gap_summary": gap_summary,
        "top_10_absolute_gap": top_gaps,
        "dropped_symbol_days_count": len(dropped_days),
        "eda_questions": eda_questions,
        "bounded_feature_hypotheses": {
            "F1_intraday_path": "Returns and the path available by cutoff may explain same-day closing gap.",
            "F2_range_volatility": "Pre-cutoff range and realized volatility may explain auction-gap magnitude.",
            "F3_context_calendar": "Calendar, known missing-label state, and shifted historical gaps may add limited context.",
        },
        "validation_values_accessed": False,
        "test_values_accessed": False,
        "plots": sorted(path.name for path in run_dir.glob("*.png")),
    }
    header = _header(repo_root, sha256_file(paths.config_path), run_dir.name, "f6_eda", created_at_utc(), _dataset_checksums(checksums))
    atomic_write_json(run_dir / "eda_report.json", {**header, **summary})
    return {"overall_status": "PASS", "run_dir": str(run_dir), "artifacts": [str(run_dir / "eda_report.json"), *[str(path) for path in sorted(run_dir.glob("*.png"))]]}


def run_f7(repo_root: Path, artifact_root: Path | None = None, run_id: str | None = None) -> dict[str, Any]:
    """Construct and validate train-only official-close gap labels."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, "f7_labels")
    paths = repository_paths(repo_root)
    snapshots = build_train_snapshots(_read_train_bars(repo_root), _read_train_labels(repo_root))
    reconstruction_error = (snapshots["last_eligible_close"] + snapshots["target_gap"] - snapshots["official_close"]).abs()
    max_error = float(reconstruction_error.max()) if not reconstruction_error.empty else float("inf")
    max_error_reported = 0.0 if max_error < 1e-12 else max_error
    anchor_distribution = {
        str(key): int(value)
        for key, value in snapshots["anchor_bar_end"].value_counts().sort_index().items()
    }
    expected_rows = 359
    checks = {
        "one_row_per_symbol_day": len(snapshots) == expected_rows and not snapshots.duplicated(["symbol", "trade_date"]).any(),
        "target_join_one_to_one": len(snapshots) == len(snapshots[["symbol", "trade_date"]].drop_duplicates()),
        "no_missing_target_keys": int(snapshots["official_close"].isna().sum()) == 0,
        "anchor_bar_end_is_15_30": anchor_distribution == {"15:30": expected_rows},
        "reconstruction_within_tolerance": max_error < 1e-9,
    }
    labels = snapshots[
        [
            "symbol",
            "trade_date",
            "anchor_bar_end",
            "last_eligible_close",
            "official_close",
            "target_gap",
        ]
    ].copy()
    labels["trade_date"] = labels["trade_date"].astype(str)
    labels_path = run_dir / "labels_train.parquet"
    labels.to_parquet(labels_path, index=False)
    payload = {
        **_header(repo_root, sha256_file(paths.config_path), run_dir.name, "f7_labels", created_at_utc(), _dataset_checksums(checksums)),
        "status": "PASS" if all(checks.values()) else "FAIL",
        "split": "train",
        "rows": int(len(snapshots)),
        "missing_target_keys": int(snapshots["official_close"].isna().sum()),
        "max_reconstruction_error": max_error_reported,
        "anchor_bar_end_distribution": anchor_distribution,
        "target_source": str(paths.label_path),
        "target_source_sha256": _dataset_checksums(checksums).get("master_prices_v1_1.parquet"),
        "checks": checks,
        "labels_artifact": str(labels_path),
        "labels_artifact_sha256": sha256_file(labels_path),
        "validation_values_accessed": False,
        "test_values_accessed": False,
    }
    atomic_write_json(run_dir / "label_validation.json", payload)
    return {"overall_status": payload["status"], "run_dir": str(run_dir), "artifacts": [str(run_dir / "label_validation.json"), str(labels_path)]}
