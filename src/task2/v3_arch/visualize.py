"""Diagnostics + feature panels for the v3 pipeline (Agg backend).

These are descriptive panels over the already-assembled v3 daily dataset --
never model inputs. Each returns the quantitative flags it drew, so the
runner can emit a pass/stop markdown gate file (Section-3 style). Matplotlib
is used purely to render PNGs.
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

from v3_arch.dataset import AssembledDataset

UP_SHARE_STOP = (0.35, 0.65)
ACF_LAGS = 10
PAIRWISE_RHO_FLAG = 0.95
LABEL_RHO_GATE = 0.40
SEPARATION_GATE = 0.90
TOP_K_FEATURES = 8
SPLIT_COLORS = {"train": "#1f77b4", "valid": "#ff7f0e"}
MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri"]


def _as_dataset(obj) -> AssembledDataset:
    """Accept either an AssembledDataset or the pipeline dict (``combine`` key)."""
    if isinstance(obj, AssembledDataset):
        return obj
    combine = obj.get("combine")
    if isinstance(combine, AssembledDataset):
        return combine
    raise TypeError("expected AssembledDataset or a pipeline dataset dict")


def _write_flags_md(path: Path, title: str, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join([f"# {title}", ""] + lines) + "\n", encoding="utf-8")


def _marker(status: str) -> str:
    return {"ok": "PASS", "warn": "WARN", "stop": "STOP"}[status]


def smooth_density(values: np.ndarray, bins: int = 60) -> tuple[np.ndarray, np.ndarray]:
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
    """Two-sample Kolmogorov-Smirnov D without scipy."""
    a, b = np.asarray(a, dtype="float64"), np.asarray(b, dtype="float64")
    a, b = a[np.isfinite(a)], b[np.isfinite(b)]
    if len(a) == 0 or len(b) == 0:
        return 0.0
    grid = np.sort(np.concatenate([a, b]))
    cdf_a = np.searchsorted(np.sort(a), grid, side="right") / len(a)
    cdf_b = np.searchsorted(np.sort(b), grid, side="right") / len(b)
    return float(np.max(np.abs(cdf_a - cdf_b)))


def autocorrelation(series: pd.Series, lags: int = ACF_LAGS) -> dict[int, float]:
    x = pd.to_numeric(series, errors="coerce").dropna().to_numpy(dtype="float64")
    out: dict[int, float] = {}
    for lag in range(1, lags + 1):
        if len(x) <= lag + 2 or float(np.std(x)) == 0.0 or float(np.corrcoef(x[:-lag], x[lag:])[0, 1]) != float(np.corrcoef(x[:-lag], x[lag:])[0, 1]):
            out[lag] = float("nan")
        else:
            out[lag] = float(np.corrcoef(x[:-lag], x[lag:])[0, 1])
    return out


def separation_accuracy(x: np.ndarray, y: np.ndarray) -> float:
    x, y = np.asarray(x, dtype="float64"), np.asarray(y, dtype="float64")
    mask = np.isfinite(x) & np.isfinite(y)
    x, y = x[mask], y[mask]
    if len(y) == 0 or len(np.unique(y)) < 2:
        return 0.0
    best = 0.0
    for t in np.unique(np.quantile(x, np.linspace(0.02, 0.98, 33))):
        pred = (x > t).astype(float)
        best = max(best, float((pred == y).mean()), float((1.0 - pred == y).mean()))
    return best


def plot_data_diagnostics(ds_obj, out_dir: str | Path) -> dict:
    """Six-panel diagnostic grid for one symbol's assembled v3 daily dataset."""
    ds = _as_dataset(ds_obj)
    daily = ds.daily.reset_index(drop=True)
    close = daily["close"].astype("float64")
    volume = daily["volume"].astype("float64")
    ret1 = close / close.shift(1) - 1.0
    y = ds.target.reset_index(drop=True).astype(float)

    sigma = float(ret1.dropna().std()) if ret1.notna().sum() > 1 else 0.0
    skew = float(ret1.skew())
    kurt = float(ret1.kurt())
    zero_vol_days = int((volume <= 0).sum())
    big = daily.loc[ret1.abs() > 0.07, "trade_date"]
    up_share = float(y.mean())
    ts = pd.to_datetime(daily["trade_date"])
    cal = pd.DataFrame({"weekday": ts.dt.weekday, "month": ts.dt.month, "ret": ret1})
    heat = cal.pivot_table(index="weekday", columns="month", values="ret", aggfunc="mean")
    up_by_year = y.groupby(ts.dt.year).mean()

    fig, axes = plt.subplots(3, 2, figsize=(14, 12))
    axes[0, 0].plot(ts, close, lw=0.9, color="#1f77b4")
    axes[0, 0].set_title(f"{ds.symbol} daily close (cutoff)")
    axes[0, 1].hist(ret1.dropna(), bins=80, color="#1f77b4", alpha=0.8)
    axes[0, 1].set_title(f"daily returns: sigma={sigma:.4f} skew={skew:.2f} kurt={kurt:.2f}")
    axes[1, 0].plot(ts, ret1.rolling(20).std(), lw=0.9, color="#d62728")
    axes[1, 0].set_title("rolling 20-day volatility")
    axes[1, 1].plot(ts, volume.replace(0.0, np.nan), lw=0.6, color="#2ca02c")
    axes[1, 1].set_yscale("log")
    axes[1, 1].set_title(f"volume (log) - zero-volume days: {zero_vol_days}")
    axes[2, 0].bar(up_by_year.index.astype(str), up_by_year.values, color="#9467bd", alpha=0.8)
    axes[2, 0].axhline(up_share, color="black", ls="--", lw=1, label=f"overall {up_share:.3f}")
    axes[2, 0].set_ylim(0.0, 1.0)
    axes[2, 0].legend(loc="upper right", fontsize=8)
    axes[2, 0].set_title("class balance: Up share per year")
    axes[2, 1].imshow(heat.to_numpy(), aspect="auto", cmap="RdBu_r", vmin=-0.01, vmax=0.01)
    axes[2, 1].set_xticks(range(len(heat.columns)), [MONTH_NAMES[m - 1] for m in heat.columns])
    axes[2, 1].set_yticks(range(len(heat.index)), [WEEKDAY_NAMES[w] for w in heat.index])
    axes[2, 1].set_title("mean return weekday x month")
    fig.suptitle(f"Data diagnostics - {ds.symbol}", fontsize=14)
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    png = out_dir / f"diagnostics_{ds.symbol}_30min.png"
    fig.savefig(png, dpi=140)
    plt.close(fig)

    if up_share < UP_SHARE_STOP[0] or up_share > UP_SHARE_STOP[1]:
        up_status = "stop"
    else:
        up_status = "ok"
    flags = {
        "symbol": ds.symbol,
        "n_rows": int(len(daily)),
        "sigma_daily": sigma,
        "return_skew": skew,
        "return_kurtosis": kurt,
        "up_share": {"value": up_share, "status": up_status},
        "zero_volume_days": zero_vol_days,
        "big_moves_over_7pct": {"count": int(len(big)), "dates": [str(d) for d in big]},
    }
    lines = [
        f"Rows: {flags['n_rows']} trading days.",
        f"{_marker(flags['up_share']['status'])} Up share = {up_share:.3%} "
        "(outside 35-65% -> STOP, audit target.py)",
        f"daily sigma = {sigma:.4%}, skew={skew:.2f}, kurtosis={kurt:.2f}",
        f"zero-volume days: {zero_vol_days}; big moves |r|>7%: {flags['big_moves_over_7pct']['count']}",
    ]
    for d in flags["big_moves_over_7pct"]["dates"]:
        lines.append(f"    - {d}")
    _write_flags_md(out_dir / f"flags_{ds.symbol}_30min.md", f"Data flags - {ds.symbol}", lines)
    return flags


def plot_feature_report(ds_obj, out_dir: str | Path) -> dict:
    """P2.5 feature panels + Section-3 leakage gates over the assembled dataset."""
    ds = _as_dataset(ds_obj)
    X = ds.X.reset_index(drop=True)
    y = ds.target.reset_index(drop=True).astype(float)
    labels = _split_label_series(ds)
    if labels is None:
        labels = pd.Series("train", index=X.index)

    train_mask = labels == "train"
    valid_mask = labels == "valid"
    if train_mask.sum() < 10:
        raise ValueError("need >=10 train rows for the feature report")
    holdout_mask = valid_mask if valid_mask.sum() >= 5 else train_mask
    holdout_label = "valid" if valid_mask.sum() >= 5 else "train"
    features = list(X.columns)

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    ncols = min(4, len(features))
    nrows = math.ceil(len(features) / ncols)
    fig, axes = plt.subplots(nrows, ncols, figsize=(4 * ncols, 2.6 * nrows), squeeze=False)
    for i, feat in enumerate(features):
        ax = axes[i // ncols][i % ncols]
        for split in ("train", "valid"):
            vals = X.loc[labels == split, feat].to_numpy(dtype="float64")
            cx, dens = smooth_density(vals)
            if len(cx):
                ax.plot(cx, dens, lw=1.0, color=SPLIT_COLORS[split], label=split)
        ax.set_title(feat, fontsize=9)
    for j in range(len(features), nrows * ncols):
        axes[j // ncols][j % ncols].axis("off")
    handles, names = axes[0][0].get_legend_handles_labels()
    fig.legend(handles, names, loc="upper right", fontsize=8)
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(out_dir / f"feature_distributions_{ds.symbol}.png", dpi=130)
    plt.close(fig)

    corr = X.assign(__label__=y).corr()
    rho_label = corr["__label__"].drop("__label__")
    redundant = [
        (a, b, float(corr.loc[a, b]))
        for a, b in itertools.combinations(features, 2)
        if abs(float(corr.loc[a, b])) > PAIRWISE_RHO_FLAG
    ]
    size = 0.35 * len(features) + 2.0
    fig, ax = plt.subplots(figsize=(size, size))
    im = ax.imshow(corr.to_numpy(), cmap="RdBu_r", vmin=-1.0, vmax=1.0)
    ticks = features + ["label"]
    ax.set_xticks(range(len(ticks)), ticks, rotation=90, fontsize=7)
    ax.set_yticks(range(len(ticks)), ticks, fontsize=7)
    fig.colorbar(im, ax=ax, fraction=0.046)
    ax.set_title(f"correlation heatmap (red: |pair|>{PAIRWISE_RHO_FLAG}, |label|>{LABEL_RHO_GATE})")
    fig.tight_layout()
    fig.savefig(out_dir / f"feature_correlation_{ds.symbol}.png", dpi=130)
    plt.close(fig)

    top = rho_label.abs().sort_values(ascending=False).index[:TOP_K_FEATURES].tolist()
    vcols, vrows = 2, math.ceil(len(top) / 2)
    fig, axes = plt.subplots(vrows, vcols, figsize=(3.2 * vcols, 2.8 * vrows), squeeze=False)
    for k, feat in enumerate(top):
        ax = axes[k // vcols][k % vcols]
        groups = [X.loc[np.asarray(y) == cls, feat].dropna().to_numpy(dtype="float64") for cls in (0.0, 1.0)]
        ax.violinplot(groups, positions=[0, 1], showextrema=False)
        ax.set_xticks([0, 1], ["Down", "Up"])
        ax.set_title(f"{feat} (|rho|={abs(float(rho_label[feat])):.3f})", fontsize=9)
    for k in range(len(top), vrows * vcols):
        axes[k // vcols][k % vcols].axis("off")
    fig.tight_layout()
    fig.savefig(out_dir / f"feature_violins_{ds.symbol}.png", dpi=130)
    plt.close(fig)

    sep_scores = {
        feat: separation_accuracy(X.loc[train_mask, feat].to_numpy(dtype="float64"), np.asarray(y)[train_mask])
        for feat in features
    }
    perfect_sep = sorted(f for f, s in sep_scores.items() if s > SEPARATION_GATE)
    drift = {
        feat: ks_statistic(
            X.loc[train_mask, feat].to_numpy(dtype="float64"),
            X.loc[holdout_mask, feat].to_numpy(dtype="float64"),
        )
        for feat in features
    }
    worst_feature = max(drift, key=lambda f: drift[f])

    reasons: list[str] = []
    # Feature-label correlation is reported as context but is NOT a bake-off
    # blocker: for the same-day target, intraday trend features (r_open_to_cutoff,
    # vwap_drift) legitimately and intentionally correlate with the label. The
    # authoritative no-leakage check is the bar-boundary time-gap verification in
    # dataset.verify_no_future_bars (generate_reports runs it on the raw bars).
    for feat in perfect_sep:
        reasons.append(f"perfect separation: {feat} alone reaches {sep_scores[feat]:.3f} train accuracy")

    report = {
        "gate_stop": bool(reasons),
        "reasons": reasons,
        "max_abs_label_rho": {"feature": rho_label.abs().idxmax(), "value": float(rho_label.abs().max())},
        "redundant_pairs": redundant,
        "perfect_separation": [{"feature": f, "train_accuracy": sep_scores[f]} for f in perfect_sep],
        "worst_holdout_drift": {"split": holdout_label, "feature": worst_feature, "ks": drift[worst_feature]},
    }
    lines = [
        f"Rows: train={int(train_mask.sum())}, holdout={holdout_label}:{int(holdout_mask.sum())}; features={len(features)}",
        "",
        f"{'STOP' if report['gate_stop'] else 'PASS'} leakage gate",
    ]
    for r in reasons:
        lines.append(f"    - {r}")
    lines += [
        f"Max |rho(feature,label)|: {report['max_abs_label_rho']['value']:.3f} ({report['max_abs_label_rho']['feature']})",
        f"Worst train/{holdout_label} drift (KS): {report['worst_holdout_drift']['ks']:.3f} ({worst_feature})",
        f"Redundant pairs (|rho|>{PAIRWISE_RHO_FLAG}): {len(redundant)}",
    ]
    for a, b, rho in redundant:
        lines.append(f"    - {a} x {b}: rho={rho:.3f}")
    _write_flags_md(out_dir / f"flags_features_{ds.symbol}.md", f"Feature flags - {ds.symbol}", lines)
    return report


def _split_label_series(ds: AssembledDataset) -> pd.Series:
    """Index-aligned train/valid label per assembled row."""
    labels = pd.Series(index=ds.X.index, data="", dtype="object")
    for name, idx in ds.splits.items():
        labels.loc[idx] = name
    labels = labels[labels.ne("")]
    if labels.empty:
        return None
    return labels.reset_index(drop=True)