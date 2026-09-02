"""Visualization panels and auto-flag reports for Task 2 (build guide P1.5/P2.5).

Zone discipline does not apply here: these panels are descriptive diagnostics
over already-built features/labels, never model inputs. All thresholds come
from build guide Section 3; every flag is quantified so pass/fail is measured,
not eyeballed.
"""

from __future__ import annotations

import itertools
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from v2_arch.target import build_target

SIGMA_BOUNDS = (0.008, 0.030)
BIG_MOVE_THRESHOLD = 0.07
UP_SHARE_OK = (0.45, 0.55)
UP_SHARE_STOP = (0.35, 0.65)
CELL_ANOMALY = 0.003
PAIRWISE_RHO_FLAG = 0.95
LABEL_RHO_GATE = 0.40
SEPARATION_GATE = 0.90
TOP_K_FEATURES = 8
ACF_LAGS = 10
SPLIT_COLORS = {"train": "#1f77b4", "valid": "#ff7f0e", "test": "#2ca02c"}
MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri"]


def smooth_density(values: np.ndarray, bins: int = 60) -> tuple[np.ndarray, np.ndarray]:
    """Histogram density smoothed with a gaussian kernel (scipy-free KDE view)."""
    values = np.asarray(values, dtype="float64")
    values = values[np.isfinite(values)]
    if len(values) == 0:
        return np.array([]), np.array([])
    counts, edges = np.histogram(values, bins=bins, density=True)
    centers = (edges[:-1] + edges[1:]) / 2.0
    if len(values) < 3 or np.all(counts == counts[0]):
        return centers, counts
    radius = 9
    idx = np.arange(-radius, radius + 1)
    kernel = np.exp(-(idx**2) / (2.0 * 1.5**2))
    kernel /= kernel.sum()
    return centers, np.convolve(counts, kernel, mode="same")


def ks_statistic(a: np.ndarray, b: np.ndarray) -> float:
    """Two-sample Kolmogorov-Smirnov D statistic without scipy."""
    a = np.asarray(a, dtype="float64")
    b = np.asarray(b, dtype="float64")
    a, b = a[np.isfinite(a)], b[np.isfinite(b)]
    if len(a) == 0 or len(b) == 0:
        return 0.0
    grid = np.sort(np.concatenate([a, b]))
    cdf_a = np.searchsorted(np.sort(a), grid, side="right") / len(a)
    cdf_b = np.searchsorted(np.sort(b), grid, side="right") / len(b)
    return float(np.max(np.abs(cdf_a - cdf_b)))


def autocorrelation(series: pd.Series | np.ndarray, lags: int = ACF_LAGS) -> dict[int, float]:
    """ACF at lags 1..lags for a 1-D series; NaN when undefined."""
    x = pd.to_numeric(pd.Series(series), errors="coerce").dropna().to_numpy(dtype="float64")
    out: dict[int, float] = {}
    for lag in range(1, lags + 1):
        if len(x) <= lag + 2 or float(np.std(x)) == 0.0:
            out[lag] = float("nan")
        else:
            out[lag] = float(np.corrcoef(x[:-lag], x[lag:])[0, 1])
    return out


def separation_accuracy(x: np.ndarray, y: np.ndarray) -> float:
    """Best accuracy of any single-threshold rule on one feature (leak scan)."""
    x = np.asarray(x, dtype="float64")
    y = np.asarray(y, dtype="float64")
    mask = np.isfinite(x) & np.isfinite(y)
    x, y = x[mask], y[mask]
    if len(y) == 0 or len(np.unique(y)) < 2:
        return 0.0
    best = 0.0
    cuts = np.unique(np.quantile(x, np.linspace(0.02, 0.98, 33)))
    for t in cuts:
        pred = (x > t).astype(float)
        acc = max(float((pred == y).mean()), float((1.0 - pred == y).mean()))
        best = max(best, acc)
    return best


def _write_flags_md(path: Path, title: str, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "\n".join([f"# {title}", ""] + lines) + "\n"
    path.write_text(body, encoding="utf-8")


def _marker(status: str) -> str:
    return {"ok": "✅", "warn": "⚠️", "stop": "❌"}[status]


def plot_data_diagnostics(df: pd.DataFrame, symbol: str, interval: str, out_dir: str | Path) -> dict:
    """P1.5 six-panel diagnostic grid plus auto flags for one symbol.

    Panels: close history, return histogram (σ/skew/kurtosis annotated),
    rolling 20-day volatility, log volume, class balance overall+per year,
    weekday×month mean-return heatmap. Flags are written to
    ``flags_{symbol}_{interval}.md`` next to the PNG and returned as a dict.
    """
    sub = df[df["symbol"] == symbol].sort_values("timestamp").reset_index(drop=True)
    if sub.empty:
        raise ValueError(f"no rows for symbol {symbol}")
    ts = sub["timestamp"].dt.tz_localize(None)
    close = sub["close"].astype("float64")
    volume = sub["volume"].astype("float64")
    ret1 = close / close.shift(1) - 1.0
    target = build_target(sub)

    sigma = float(ret1.std())
    skew = float(ret1.skew())
    kurt = float(ret1.kurt())
    zero_vol_days = int((volume <= 0).sum())
    big_moves = sub.loc[ret1.abs() > BIG_MOVE_THRESHOLD]
    big_moves_ret = ret1.loc[ret1.abs() > BIG_MOVE_THRESHOLD]
    up_share = float(target.mean())

    cal = pd.DataFrame({"weekday": ts.dt.weekday, "month": ts.dt.month, "ret": ret1})
    heat = cal.pivot_table(index="weekday", columns="month", values="ret", aggfunc="mean")
    anomaly_cells = [
        (int(wd), int(mo), float(val))
        for (wd, mo), val in heat.stack().items()
        if abs(float(val)) > CELL_ANOMALY
    ]

    years = ts.dt.year
    up_by_year = target.groupby(years).mean()

    fig, axes = plt.subplots(3, 2, figsize=(14, 12))
    ax = axes[0, 0]
    ax.plot(ts, close, lw=0.9, color="#1f77b4")
    ax.set_title(f"{symbol} close history ({interval})")

    ax = axes[0, 1]
    ax.hist(ret1.dropna(), bins=80, color="#1f77b4", alpha=0.8)
    ax.set_title(
        f"daily returns: σ={sigma:.4f} skew={skew:.2f} kurt={kurt:.2f}\n"
        f"bounds {SIGMA_BOUNDS[0]:.3%}–{SIGMA_BOUNDS[1]:.3%}"
    )

    ax = axes[1, 0]
    ax.plot(ts, ret1.rolling(20).std(), lw=0.9, color="#d62728")
    ax.set_title("rolling 20-day volatility")

    ax = axes[1, 1]
    ax.plot(ts, volume.replace(0.0, np.nan), lw=0.6, color="#2ca02c")
    ax.set_yscale("log")
    ax.set_title(f"volume (log) — zero-volume days: {zero_vol_days}")

    ax = axes[2, 0]
    ax.bar(up_by_year.index.astype(str), up_by_year.values, color="#9467bd", alpha=0.8)
    ax.axhline(up_share, color="black", ls="--", lw=1, label=f"overall {up_share:.3f}")
    ax.axhspan(UP_SHARE_OK[0], UP_SHARE_OK[1], color="green", alpha=0.10)
    ax.set_ylim(0.0, 1.0)
    ax.legend(loc="upper right", fontsize=8)
    ax.set_title("class balance: Up share per year")

    ax = axes[2, 1]
    data = heat.to_numpy()
    im = ax.imshow(data, aspect="auto", cmap="RdBu_r", vmin=-0.01, vmax=0.01)
    ax.set_xticks(range(len(heat.columns)), [MONTH_NAMES[m - 1] for m in heat.columns])
    ax.set_yticks(range(len(heat.index)), [WEEKDAY_NAMES[w] for w in heat.index])
    fig.colorbar(im, ax=ax, fraction=0.046)
    ax.set_title("mean return weekday×month (red cells = anomaly)")

    fig.suptitle(f"Data diagnostics — {symbol} {interval}", fontsize=14)
    fig.tight_layout(rect=[0, 0, 1, 0.96])

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    png_path = out_dir / f"diagnostics_{symbol}_{interval}.png"
    fig.savefig(png_path, dpi=140)
    plt.close(fig)

    sigma_status = "ok" if SIGMA_BOUNDS[0] <= sigma <= SIGMA_BOUNDS[1] else "warn"
    if up_share < UP_SHARE_STOP[0] or up_share > UP_SHARE_STOP[1]:
        up_status = "stop"
    elif UP_SHARE_OK[0] <= up_share <= UP_SHARE_OK[1]:
        up_status = "ok"
    else:
        up_status = "warn"
    flags = {
        "symbol": symbol,
        "interval": interval,
        "n_rows": int(len(sub)),
        "sigma_daily": {"value": sigma, "status": sigma_status},
        "return_skew": skew,
        "return_kurtosis": kurt,
        "up_share": {"value": up_share, "status": up_status},
        "zero_volume_days": {"count": zero_vol_days, "status": "ok" if zero_vol_days == 0 else "warn"},
        "big_moves_over_7pct": {
            "count": int(len(big_moves)),
            "dates": [str(t.date()) for t in big_moves["timestamp"]],
            "returns": [float(r) for r in big_moves_ret],
            "status": "ok" if len(big_moves) == 0 else "warn",
        },
        "calendar_anomaly_cells": {
            "count": len(anomaly_cells),
            "cells": anomaly_cells,
            "status": "ok" if not anomaly_cells else "warn",
        },
    }

    lines = [
        f"Generated from fixture/data frame — rows: {len(sub)}",
        "",
        f"{_marker(flags['sigma_daily']['status'])} daily σ = {sigma:.4%} "
        f"(bounds {SIGMA_BOUNDS[0]:.2%}–{SIGMA_BOUNDS[1]:.2%}), skew={skew:.2f}, kurtosis={kurt:.2f}",
        f"{_marker(flags['up_share']['status'])} Up share = {up_share:.3%} "
        "(ok 45–55%; 55–65% → use balanced accuracy; outside 35–65% → STOP, audit target.py)",
        f"{_marker(flags['zero_volume_days']['status'])} zero-volume trading days: {zero_vol_days}",
        f"{_marker(flags['big_moves_over_7pct']['status'])} single-day moves |r| > 7% "
        f"(manual review): {len(big_moves)}",
    ]
    for date_str, r in zip(flags["big_moves_over_7pct"]["dates"], flags["big_moves_over_7pct"]["returns"]):
        lines.append(f"    - {date_str}: {r:+.2%}")
    lines.append(
        f"{_marker(flags['calendar_anomaly_cells']['status'])} weekday×month cells with "
        f"|mean| > {CELL_ANOMALY:.2%}: {len(anomaly_cells)}"
    )
    for wd, mo, val in anomaly_cells:
        lines.append(f"    - {WEEKDAY_NAMES[wd]} × {MONTH_NAMES[mo - 1]}: {val:+.3%}")
    _write_flags_md(out_dir / f"flags_{symbol}_{interval}.md", f"Data flags — {symbol} {interval}", lines)
    return flags


def plot_feature_report(
    X: pd.DataFrame,
    y: pd.Series,
    split_labels: pd.Series,
    out_dir: str | Path,
    symbol: str = "UNKNOWN",
) -> dict:
    """P2.5 feature report panels plus Section 3.2 leakage gates.

    Panels (one PNG each): train/val/test KDE overlays per feature, correlation
    heatmap with red-flagged cells, top-|ρ| violins vs label, ACF bars for
    ``r1``/``gap``. Returns ``{"gate_stop": bool, ...}``; a True gate means
    feature-label |ρ| > 0.40 or perfect single-feature separation was found and
    modeling must STOP until investigated (AGENTS.md gate).
    """
    features = list(X.columns)
    if not features:
        raise ValueError("feature report requires at least one column")
    y_arr = np.asarray(pd.to_numeric(pd.Series(y)), dtype="float64")
    labels = pd.Series(split_labels).astype(str).to_numpy()
    if not (len(X) == len(y_arr) == len(labels)):
        raise ValueError("X, y and split_labels must share length")

    train_mask = labels == "train"
    test_mask = labels == "test"
    if train_mask.sum() < 10:
        raise ValueError("need >=10 train rows for the feature report")
    present_splits = [s for s in ("train", "valid", "test") if (labels == s).any()]
    holdout_label = "test" if test_mask.sum() >= 5 else "valid"
    holdout_mask = labels == holdout_label
    if holdout_mask.sum() < 5:
        raise ValueError(f"need >=5 '{holdout_label}' rows for the feature report")

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    n_feat = len(features)
    ncols = min(4, n_feat)
    nrows = math.ceil(n_feat / ncols)
    fig, axes = plt.subplots(nrows, ncols, figsize=(4 * ncols, 2.6 * nrows), squeeze=False)
    for i, feat in enumerate(features):
        ax = axes[i // ncols][i % ncols]
        for split in present_splits:
            vals = X.loc[labels == split, feat].to_numpy(dtype="float64")
            centers, dens = smooth_density(vals)
            if len(centers):
                ax.plot(centers, dens, lw=1.0, color=SPLIT_COLORS[split], label=split)
        ax.set_title(feat, fontsize=9)
    for j in range(i + 1, nrows * ncols):
        axes[j // ncols][j % ncols].axis("off")
    handles, names = axes[0][0].get_legend_handles_labels()
    fig.legend(handles, names, loc="upper right", fontsize=8)
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(out_dir / f"feature_distributions_{symbol}.png", dpi=130)
    plt.close(fig)

    corr = X.assign(__label__=y_arr).corr()
    rho_label = corr["__label__"].drop("__label__")
    redundant_pairs = [
        (a, b, float(corr.loc[a, b]))
        for a, b in itertools.combinations(features, 2)
        if abs(float(corr.loc[a, b])) > PAIRWISE_RHO_FLAG
    ]

    size = 0.35 * len(features) + 2.0
    fig, ax = plt.subplots(figsize=(size, size))
    im = ax.imshow(corr.to_numpy(), cmap="RdBu_r", vmin=-1.0, vmax=1.0)
    tick_names = features + ["label"]
    ax.set_xticks(range(len(tick_names)), tick_names, rotation=90, fontsize=7)
    ax.set_yticks(range(len(tick_names)), tick_names, fontsize=7)
    for i in range(len(tick_names)):
        for j in range(len(tick_names)):
            val = float(corr.iloc[i, j])
            flagged = (
                i != j
                and (
                    abs(val) > PAIRWISE_RHO_FLAG
                    or (i == len(features) or j == len(features)) and abs(val) > LABEL_RHO_GATE
                )
            )
            ax.text(
                j, i, f"{val:.2f}", ha="center", va="center", fontsize=5.5,
                color=("red" if flagged else "black"),
                fontweight=("bold" if flagged else "normal"),
            )
            if flagged:
                ax.add_patch(plt.Rectangle((j - 0.5, i - 0.5), 1, 1, fill=False, edgecolor="red", lw=1.6))
    fig.colorbar(im, ax=ax, fraction=0.046)
    ax.set_title(f"correlation heatmap — red: |pair ρ|>{PAIRWISE_RHO_FLAG} or |label ρ|>{LABEL_RHO_GATE}")
    fig.tight_layout()
    fig.savefig(out_dir / f"feature_correlation_{symbol}.png", dpi=130)
    plt.close(fig)

    top = rho_label.abs().sort_values(ascending=False).index[:TOP_K_FEATURES].tolist()
    vcols = 2
    vrows = math.ceil(len(top) / vcols)
    fig, axes = plt.subplots(vrows, vcols, figsize=(3.2 * vcols, 2.8 * vrows), squeeze=False)
    for k, feat in enumerate(top):
        ax = axes[k // vcols][k % vcols]
        groups = [X.loc[y_arr == cls, feat].dropna().to_numpy(dtype="float64") for cls in (0.0, 1.0)]
        ax.violinplot(groups, positions=[0, 1], showextrema=False)
        ax.set_xticks([0, 1], ["Down", "Up"])
        ax.set_title(f"{feat} (|ρ|={abs(float(rho_label[feat])):.3f})", fontsize=9)
    for k in range(len(top), vrows * vcols):
        axes[k // vcols][k % vcols].axis("off")
    fig.tight_layout()
    fig.savefig(out_dir / f"feature_violins_{symbol}.png", dpi=130)
    plt.close(fig)

    acf_specs = [(name, autocorrelation(X[name])) for name in ("r1", "gap") if name in X.columns]
    if acf_specs:
        width = max(4, 2 + 2 * len(acf_specs))
        fig, ax = plt.subplots(figsize=(width, 3.5))
        offsets = np.arange(1, ACF_LAGS + 1)
        bar_w = 0.8 / len(acf_specs)
        for s_idx, (name, acfs) in enumerate(acf_specs):
            vals = [acfs.get(lag, float("nan")) for lag in range(1, ACF_LAGS + 1)]
            ax.bar(offsets + s_idx * bar_w - 0.4 + bar_w / 2, vals, width=bar_w, label=name)
        ax.axhspan(-0.05, 0.05, color="green", alpha=0.15)
        ax.set_xticks(offsets)
        ax.set_xlabel("lag")
        ax.set_ylabel("autocorrelation")
        ax.legend(fontsize=8)
        ax.set_title("ACF of r1 / gap (green band ±0.05)")
        fig.tight_layout()
        fig.savefig(out_dir / f"feature_acf_{symbol}.png", dpi=130)
        plt.close(fig)

    sep_scores = {
        feat: separation_accuracy(X.loc[train_mask, feat].to_numpy(dtype="float64"), y_arr[train_mask])
        for feat in features
    }
    perfect_sep = sorted(f for f, s in sep_scores.items() if s > SEPARATION_GATE)

    drift = {}
    for feat in features:
        drift[feat] = ks_statistic(
            X.loc[train_mask, feat].to_numpy(dtype="float64"),
            X.loc[holdout_mask, feat].to_numpy(dtype="float64"),
        )
    worst_feature = max(drift, key=lambda f: drift[f])

    reasons: list[str] = []
    for feat, rho in rho_label.items():
        if abs(float(rho)) > LABEL_RHO_GATE:
            reasons.append(f"feature-label |ρ| gate: {feat} ρ={rho:.3f} > {LABEL_RHO_GATE}")
    for feat in perfect_sep:
        reasons.append(f"perfect separation: {feat} alone reaches {sep_scores[feat]:.3f} train accuracy")

    report = {
        "gate_stop": bool(reasons),
        "reasons": reasons,
        "max_abs_label_rho": {"feature": rho_label.abs().idxmax(), "value": float(rho_label.abs().max())},
        "redundant_pairs": redundant_pairs,
        "perfect_separation": [{"feature": f, "train_accuracy": sep_scores[f]} for f in perfect_sep],
        "worst_holdout_drift": {"split": holdout_label, "feature": worst_feature, "ks": drift[worst_feature]},
        "separation_scores": sep_scores,
        "ks_drift": drift,
    }

    lines = [
        f"Rows: train={int(train_mask.sum())}, valid={int((labels == 'valid').sum())}, "
        f"holdout={holdout_label}:{int(holdout_mask.sum())}; features={len(features)}",
        "",
        f"{'❌' if report['gate_stop'] else '✅'} leakage gate: "
        f"{'STOP — investigate before any modeling' if report['gate_stop'] else 'PASS'}",
    ]
    for reason in reasons:
        lines.append(f"    - {reason}")
    lines += [
        "",
        f"Max |ρ(feature,label)|: {report['max_abs_label_rho']['value']:.3f} "
        f"({report['max_abs_label_rho']['feature']})",
        f"Worst train/{holdout_label} drift (KS): {report['worst_holdout_drift']['ks']:.3f} "
        f"({report['worst_holdout_drift']['feature']})",
        f"Redundant pairs (|ρ|>{PAIRWISE_RHO_FLAG}): {len(redundant_pairs)}",
    ]
    for a, b, rho in redundant_pairs:
        lines.append(f"    - {a} × {b}: ρ={rho:.3f}")
    lines.append("Single-feature separation scores (train):")
    for feat in sorted(sep_scores, key=lambda f: -sep_scores[f]):
        mark = " ❌" if sep_scores[feat] > SEPARATION_GATE else ""
        lines.append(f"    - {feat}: {sep_scores[feat]:.3f}{mark}")
    _write_flags_md(out_dir / f"flags_features_{symbol}.md", f"Feature flags — {symbol}", lines)
    return report
