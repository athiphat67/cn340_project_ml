"""Create the 14 reusable Task 3 EDA figures.

The figures are intentionally train-only.  The released ``test.parquet`` is sealed
until final evaluation, and ``valid.parquet`` is not used for exploratory plots.
The one split overview figure uses only Parquet footer row counts and configured
date windows, so it does not inspect test values.

Run from the repository root::

    python -m src.task3.versions1.eda_14_plots

Use ``--output-dir`` to write the images somewhere else.  Re-running the command
refreshes the 14 named PNG files in that directory.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
import pyarrow.parquet as parquet

from .p00_config import (
    PACKAGE_DIR,
    SPLITS,
    Task3Config,
    build_arg_parser,
    config_from_args,
)
from .p02_data import SYMBOL_COLOURS, compute_gaps, load_split, order_rows, to_numeric


FIGURE_DPI = 140
FIGURE_METADATA = {"Software": None}
PRICE_FIELDS = ("open", "high", "low", "close")
NUMERIC_FIELDS = (*PRICE_FIELDS, "volume")
FIGURE_NAMES = (
    "01_close_history_train.png",
    "02_ohlc_history_train.png",
    "03_volume_history_train.png",
    "04_moving_average_train.png",
    "05_daily_return_history_train.png",
    "06_close_distribution_train.png",
    "07_daily_return_distribution_train.png",
    "08_close_boxplot_by_year_train.png",
    "09_volume_vs_close_train.png",
    "10_correlation_heatmap_train.png",
    "11_trading_gap_distribution_train.png",
    "12_missing_values_train.png",
    "13_split_overview_metadata.png",
    "14_rolling_volatility_train.png",
)


def _groups(frame: pd.DataFrame) -> list[tuple[str, pd.DataFrame]]:
    """Return sorted symbol groups with chronological rows."""
    ordered = order_rows(frame)
    return [
        (str(symbol), group.reset_index(drop=True))
        for symbol, group in ordered.groupby("symbol", observed=True, sort=True)
    ]


def _colour(symbol: str) -> str:
    """Return the repository-standard colour, with a stable fallback."""
    return SYMBOL_COLOURS.get(symbol, "#2ca02c")


def _finish(figure: plt.Figure, path: Path) -> None:
    """Save one deterministic PNG and close its figure."""
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.tight_layout()
    figure.savefig(path, format="png", dpi=FIGURE_DPI, metadata=FIGURE_METADATA)
    plt.close(figure)


def _time_axis(group: pd.DataFrame) -> pd.Series:
    """Convert the released trade date column to a plotting-friendly datetime series."""
    return pd.to_datetime(group["trade_date"])


def _plot_close_history(frame: pd.DataFrame, path: Path) -> None:
    groups = _groups(frame)
    figure, axes = plt.subplots(len(groups), 1, figsize=(12, 7), sharex=True, squeeze=False)
    for axis, (symbol, group) in zip(axes[:, 0], groups, strict=True):
        axis.plot(_time_axis(group), group["close"], color=_colour(symbol), linewidth=0.9)
        axis.set_title(f"{symbol} — closing price over time")
        axis.set_ylabel("THB")
        axis.grid(alpha=0.25)
    axes[-1, 0].set_xlabel("Trade date")
    _finish(figure, path)


def _plot_ohlc_history(frame: pd.DataFrame, path: Path) -> None:
    groups = _groups(frame)
    figure, axes = plt.subplots(len(groups), 1, figsize=(12, 8), sharex=True, squeeze=False)
    for axis, (symbol, group) in zip(axes[:, 0], groups, strict=True):
        for field in PRICE_FIELDS:
            axis.plot(_time_axis(group), group[field], linewidth=0.7, label=field.upper())
        axis.set_title(f"{symbol} — OHLC history")
        axis.set_ylabel("THB")
        axis.grid(alpha=0.25)
        axis.legend(ncol=4, loc="upper left", frameon=False)
    axes[-1, 0].set_xlabel("Trade date")
    _finish(figure, path)


def _plot_volume_history(frame: pd.DataFrame, path: Path) -> None:
    groups = _groups(frame)
    figure, axes = plt.subplots(len(groups), 1, figsize=(12, 7), sharex=True, squeeze=False)
    for axis, (symbol, group) in zip(axes[:, 0], groups, strict=True):
        axis.bar(_time_axis(group), group["volume"], width=1.5, color=_colour(symbol), alpha=0.75)
        axis.set_title(f"{symbol} — daily trading volume")
        axis.set_ylabel("Volume")
        axis.grid(alpha=0.25, axis="y")
    axes[-1, 0].set_xlabel("Trade date")
    _finish(figure, path)


def _plot_moving_average(frame: pd.DataFrame, path: Path) -> None:
    groups = _groups(frame)
    figure, axes = plt.subplots(len(groups), 1, figsize=(12, 7), sharex=True, squeeze=False)
    for axis, (symbol, group) in zip(axes[:, 0], groups, strict=True):
        dates = _time_axis(group)
        axis.plot(dates, group["close"], color="#777777", linewidth=0.65, label="Close")
        axis.plot(dates, group["close"].rolling(7, min_periods=7).mean(), label="MA 7")
        axis.plot(dates, group["close"].rolling(30, min_periods=30).mean(), label="MA 30")
        axis.set_title(f"{symbol} — trailing moving averages")
        axis.set_ylabel("THB")
        axis.grid(alpha=0.25)
        axis.legend(ncol=3, loc="upper left", frameon=False)
    axes[-1, 0].set_xlabel("Trade date")
    _finish(figure, path)


def _plot_daily_return_history(frame: pd.DataFrame, path: Path) -> None:
    groups = _groups(frame)
    figure, axes = plt.subplots(len(groups), 1, figsize=(12, 7), sharex=True, squeeze=False)
    for axis, (symbol, group) in zip(axes[:, 0], groups, strict=True):
        returns = group["close"].pct_change() * 100
        axis.plot(_time_axis(group), returns, color=_colour(symbol), linewidth=0.7)
        axis.axhline(0, color="black", linewidth=0.6)
        axis.set_title(f"{symbol} — daily return")
        axis.set_ylabel("Percent")
        axis.grid(alpha=0.25)
    axes[-1, 0].set_xlabel("Trade date")
    _finish(figure, path)


def _plot_close_distribution(frame: pd.DataFrame, path: Path) -> None:
    groups = _groups(frame)
    figure, axes = plt.subplots(1, len(groups), figsize=(11, 4), squeeze=False)
    for axis, (symbol, group) in zip(axes[0], groups, strict=True):
        axis.hist(group["close"], bins=35, color=_colour(symbol), alpha=0.85)
        axis.set_title(f"{symbol} — close distribution")
        axis.set_xlabel("THB")
        axis.set_ylabel("Rows")
        axis.grid(alpha=0.25)
    _finish(figure, path)


def _plot_return_distribution(frame: pd.DataFrame, path: Path) -> None:
    groups = _groups(frame)
    figure, axes = plt.subplots(1, len(groups), figsize=(11, 4), squeeze=False)
    for axis, (symbol, group) in zip(axes[0], groups, strict=True):
        returns = group["close"].pct_change().dropna() * 100
        axis.hist(returns, bins=55, color=_colour(symbol), alpha=0.85)
        axis.set_title(f"{symbol} — daily return distribution")
        axis.set_xlabel("Percent")
        axis.set_ylabel("Rows")
        axis.grid(alpha=0.25)
    _finish(figure, path)


def _plot_close_boxplot_by_year(frame: pd.DataFrame, path: Path) -> None:
    groups = _groups(frame)
    figure, axes = plt.subplots(1, len(groups), figsize=(13, 5), squeeze=False)
    for axis, (symbol, group) in zip(axes[0], groups, strict=True):
        years = pd.to_datetime(group["trade_date"]).dt.year
        labels = sorted(years.unique())
        values = [group.loc[years == year, "close"].to_numpy() for year in labels]
        axis.boxplot(values, tick_labels=[str(year) for year in labels], showfliers=True)
        axis.set_title(f"{symbol} — close by year")
        axis.set_xlabel("Year")
        axis.set_ylabel("THB")
        axis.tick_params(axis="x", rotation=45)
        axis.grid(alpha=0.25, axis="y")
    _finish(figure, path)


def _plot_volume_vs_close(frame: pd.DataFrame, path: Path) -> None:
    groups = _groups(frame)
    figure, axes = plt.subplots(1, len(groups), figsize=(11, 4), squeeze=False)
    for axis, (symbol, group) in zip(axes[0], groups, strict=True):
        axis.scatter(group["volume"], group["close"], s=10, alpha=0.45, color=_colour(symbol))
        axis.set_title(f"{symbol} — volume vs close")
        axis.set_xlabel("Volume")
        axis.set_ylabel("Close (THB)")
        axis.grid(alpha=0.25)
    _finish(figure, path)


def _plot_correlation_heatmap(frame: pd.DataFrame, path: Path) -> None:
    groups = _groups(frame)
    figure, axes = plt.subplots(1, len(groups), figsize=(11, 4.5), squeeze=False)
    for axis, (symbol, group) in zip(axes[0], groups, strict=True):
        correlation = group[list(NUMERIC_FIELDS)].corr()
        image = axis.imshow(correlation, cmap="coolwarm", vmin=-1, vmax=1)
        labels = [field.upper() for field in NUMERIC_FIELDS]
        axis.set_xticks(range(len(labels)), labels=labels, rotation=45, ha="right")
        axis.set_yticks(range(len(labels)), labels=labels)
        for row in range(len(labels)):
            for column in range(len(labels)):
                axis.text(column, row, f"{correlation.iloc[row, column]:.2f}", ha="center", va="center", fontsize=8)
        axis.set_title(f"{symbol} — feature correlation")
        figure.colorbar(image, ax=axis, fraction=0.046, pad=0.04)
    _finish(figure, path)


def _plot_trading_gap_distribution(frame: pd.DataFrame, path: Path) -> None:
    groups = _groups(compute_gaps(frame))
    figure, axes = plt.subplots(1, len(groups), figsize=(11, 4), squeeze=False)
    for axis, (symbol, group) in zip(axes[0], groups, strict=True):
        gaps = group["prev_gap_days"].dropna().astype(int)
        counts = gaps.value_counts().sort_index()
        axis.bar(counts.index.astype(str), counts.to_numpy(), color=_colour(symbol))
        axis.set_title(f"{symbol} — gap from previous trading row")
        axis.set_xlabel("Calendar days")
        axis.set_ylabel("Rows")
        axis.grid(alpha=0.25, axis="y")
    _finish(figure, path)


def _plot_missing_values(frame: pd.DataFrame, path: Path) -> None:
    columns = list(frame.columns)
    missing = frame[columns].isna().sum().sort_values(ascending=False)
    figure, axis = plt.subplots(figsize=(13, 5))
    axis.bar(missing.index, missing.to_numpy(), color="#7f7f7f")
    axis.set_title("Missing values in the train split")
    axis.set_xlabel("Column")
    axis.set_ylabel("Missing rows")
    axis.tick_params(axis="x", rotation=70)
    axis.grid(alpha=0.25, axis="y")
    _finish(figure, path)


def _read_split_row_counts(config: Task3Config) -> dict[str, int]:
    """Read only Parquet footer row counts, including the sealed test split."""
    return {split: int(parquet.read_metadata(config.paths.split_file(split)).num_rows) for split in SPLITS}


def _plot_split_overview(config: Task3Config, path: Path) -> None:
    counts = _read_split_row_counts(config)
    figure, axis = plt.subplots(figsize=(10, 5))
    labels = list(SPLITS)
    bars = axis.bar(labels, [counts[split] for split in labels], color=["#1f77b4", "#ff7f0e", "#2ca02c"])
    axis.set_title("Evaluation split overview (metadata only)")
    axis.set_xlabel("Split")
    axis.set_ylabel("Rows")
    axis.grid(alpha=0.25, axis="y")
    for bar, split in zip(bars, labels, strict=True):
        window = config.evaluation_splits[split]
        start = window["start_date"].isoformat()
        end = window["end_date_exclusive"].isoformat()
        axis.text(bar.get_x() + bar.get_width() / 2, bar.get_height(), f"{counts[split]:,}\n{start} to\n{end} (exclusive)", ha="center", va="bottom", fontsize=8)
    _finish(figure, path)


def _plot_rolling_volatility(frame: pd.DataFrame, path: Path) -> None:
    groups = _groups(frame)
    figure, axes = plt.subplots(len(groups), 1, figsize=(12, 7), sharex=True, squeeze=False)
    for axis, (symbol, group) in zip(axes[:, 0], groups, strict=True):
        returns = group["close"].pct_change() * 100
        volatility = returns.rolling(30, min_periods=30).std()
        axis.plot(_time_axis(group), volatility, color=_colour(symbol), linewidth=0.9)
        axis.set_title(f"{symbol} — 30-row rolling return volatility")
        axis.set_ylabel("Std. dev. (%)")
        axis.grid(alpha=0.25)
    axes[-1, 0].set_xlabel("Trade date")
    _finish(figure, path)


def render_14_plots(config: Task3Config, output_dir: Path) -> list[Path]:
    """Load train once and render all 14 figures into ``output_dir``."""
    train = order_rows(to_numeric(load_split(config, "train")))
    output_dir.mkdir(parents=True, exist_ok=True)
    renderers = (
        _plot_close_history,
        _plot_ohlc_history,
        _plot_volume_history,
        _plot_moving_average,
        _plot_daily_return_history,
        _plot_close_distribution,
        _plot_return_distribution,
        _plot_close_boxplot_by_year,
        _plot_volume_vs_close,
        _plot_correlation_heatmap,
        _plot_trading_gap_distribution,
        _plot_missing_values,
        _plot_split_overview,
        _plot_rolling_volatility,
    )
    written: list[Path] = []
    for name, renderer in zip(FIGURE_NAMES, renderers, strict=True):
        path = output_dir / name
        if renderer is _plot_split_overview:
            renderer(config, path)
        else:
            renderer(train, path)
        written.append(path)
    return written


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse the common Task 3 options plus the image output directory."""
    parser = build_arg_parser(__doc__ or "Create Task 3 EDA plots")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PACKAGE_DIR / "eda_images",
        help="Directory for the 14 PNG files (default: src/task3/versions1/eda_images)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Create and report the 14 Task 3 EDA images."""
    args = parse_args(argv)
    config = config_from_args(args)
    paths = render_14_plots(config, args.output_dir)
    print(f"Created {len(paths)} EDA images in {args.output_dir.resolve()}")
    for path in paths:
        print(path.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
