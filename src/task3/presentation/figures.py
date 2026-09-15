"""Presentation figures G1-G16 for the Task 3 v5.2 defence deck.

Reads only finished artifacts -- no model is refit. G1-G13 never touch the final test;
G14-G16 re-score or plot its saved predictions after the one recorded opening. G3 is arithmetic on the existing M4 Ridge out-of-fold predictions, because
price-space shrinkage is `L + lambda*(prediction - L)` and needs no new fit.

    OMP_NUM_THREADS=1 .venv/bin/python -m src.task3.presentation.figures
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
import matplotlib.dates
import matplotlib.ticker
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

from src.task3.versions5.pipeline.evaluation import regression_metrics
from src.task3.versions5.pipeline.phase7_v52 import mix_with_b0, tick_size

DIAG = Path("artifacts/task3/v5_2/diag-selection-20260912/results.json")
M4 = Path("artifacts/task3/v5_2/m4-model-run-a-20260910")
CONFIG = Path("src/task3/versions5/configs/phase0_v52.yaml")
SYMBOLS = ("KBANK", "ADVANC")
# Label only these in G2; the rest stay unlabelled dots so the slide stays readable.
G2_LABELLED = {
    "B0_NO_CHANGE": "B0 (no change)",
    "A01_RIDGE": "Ridge",
    "A03_ET": "Extra Trees",
    "A08_ANN1": "ANN1",
    "B02_GRU": "GRU",
}
G2_LABEL_OFFSET = {
    "A01_RIDGE": (11, -13),
    "A03_ET": (11, 7),
    "A08_ANN1": (9, -4),
    "B02_GRU": (-9, -15),
    "B0_NO_CHANGE": (13, -4),
}
MAE_GATE = 1.01  # pooled MAE may degrade by at most 1% against B0
SELECTED_LAMBDA = 0.10
SEARCHED_LAMBDA = (0.0, 0.05, 0.10, 0.25, 0.50, 0.75, 1.00)
NOTE = "Development folds, 741 out-of-fold rows per symbol. Sealed final test not used."

plt.rcParams.update({"font.size": 11, "axes.titlesize": 12, "figure.dpi": 200})


def _panels(title: str, note: str = NOTE, height: float = 4.6):
    figure, axes = plt.subplots(1, 2, figsize=(13.5, height))
    figure.suptitle(title, fontsize=14, fontweight="bold")
    figure.text(0.5, 0.015, note, ha="center", fontsize=9, style="italic", color="#444")
    return figure, axes


def _save(figure, path: Path, rect=(0, 0.05, 1, 0.94)) -> Path:
    figure.tight_layout(rect=rect)
    figure.savefig(path)
    plt.close(figure)
    print(f"wrote {path}")
    return path


def g1_selection_curves(output_dir: Path) -> Path:
    """Forward + backward RMSE against feature count, with the first three picks named."""
    results = json.loads(DIAG.read_text(encoding="utf-8"))
    figure, axes = _panels("G1 — Forward selection and backward elimination agree", height=5.2)

    for axis, symbol in zip(axes, SYMBOLS):
        node = results["per_symbol"][symbol]
        forward, backward = node["forward"], node["backward"]
        b0 = node["b0_no_change"]["rmse"]
        fx = [s["n_features"] for s in forward]
        fy = [s["rmse"] for s in forward]
        bx = [s["n_features"] for s in backward]
        by = [s["rmse"] for s in backward]

        axis.plot(fx, fy, linewidth=5, alpha=0.35, color="#1f77b4", zorder=2,
                  label="Forward (adds features)")
        axis.plot(fx, fy, "o", markersize=5, color="#1f77b4", zorder=3)
        axis.plot(bx, by, linestyle="--", linewidth=1.6, color="#d62728", zorder=4,
                  label="Backward (drops features)")
        axis.plot(bx, by, "s", markersize=4, color="#d62728", zorder=5)
        axis.axhline(b0, linestyle=":", linewidth=1.8, color="#555",
                     label=f"B0 no change ({b0:.4f})")

        span = b0 - min(fy)
        axis.set_ylim(min(fy) - span * 0.30, b0 + span * 0.42)

        best = min(forward, key=lambda step: step["rmse"])
        axis.plot(best["n_features"], best["rmse"], "o", markersize=18,
                  markerfacecolor="none", markeredgecolor="#2ca02c", markeredgewidth=2.5,
                  zorder=6, label=f"Flat region starts (n={best['n_features']})")
        axis.annotate(
            f"n={best['n_features']}: {best['rmse']:.4f}  ({(1 - best['rmse'] / b0) * 100:.2f}% vs B0)",
            xy=(best["n_features"], best["rmse"]), xycoords="data",
            xytext=(0.34, 0.07), textcoords="axes fraction",
            fontsize=9.5, color="#1a6b1a", fontweight="bold",
            arrowprops={"arrowstyle": "->", "color": "#2ca02c", "linewidth": 1.2},
        )

        locked = forward[-1]
        axis.annotate(
            f"locked model\nn=11: {locked['rmse']:.4f}  ({(1 - locked['rmse'] / b0) * 100:.2f}% vs B0)",
            xy=(11, locked["rmse"]), xycoords="data",
            xytext=(0.58, 0.30), textcoords="axes fraction", fontsize=9, color="#333",
            arrowprops={"arrowstyle": "->", "color": "#333", "linewidth": 1.2},
        )

        for rank, step in enumerate(forward[:3]):
            axis.annotate(
                f"{rank + 1}. {step['added']}",
                xy=(step["n_features"], step["rmse"]), xycoords="data",
                xytext=(0.04, 0.60 - 0.075 * rank), textcoords="axes fraction",
                fontsize=8.5, color="#0d3d5c",
                arrowprops={"arrowstyle": "-", "color": "#7fb2d1", "linewidth": 0.9},
            )

        axis.set_title(f"{symbol}")
        axis.set_xlabel("Number of features")
        axis.set_ylabel("Validation RMSE (THB)")
        axis.set_xticks(range(1, 12))
        axis.set_xlim(0.4, 11.8)
        axis.grid(alpha=0.3)
        axis.legend(fontsize=8.5, loc="upper right", framealpha=0.95)
    return _save(figure, output_dir / "G1_selection_curves.png")


# One PNG per symbol, drawn at the exact size of its slot on a 13.333 x 7.5 in slide
# (864 x 318 px at 1920 wide = 144 px/in), so a pt set here is a pt on the slide.
# Use (6.00, 2.35) if the card's title zone is cut from 76 to 56 px.
G1_SLIDE_SIZE = (6.00, 2.21)
G1_SLIDE_DPI = 300
G1_SLIDE_MARGINS = {"left": 0.115, "right": 0.99, "bottom": 0.235, "top": 0.87}
G1_SLIDE_FONTS = {"font.size": 9, "axes.labelsize": 10, "axes.titlesize": 11,
                  "legend.fontsize": 8.5}


def g1_selection_slide(output_dir: Path) -> list[Path]:
    """G1 split into two equal-size slide panels; feature picks go to the caption, not the plot."""
    results = json.loads(DIAG.read_text(encoding="utf-8"))
    paths = []
    with plt.rc_context(G1_SLIDE_FONTS):
        for symbol in SYMBOLS:
            node = results["per_symbol"][symbol]
            forward, backward = node["forward"], node["backward"]
            b0 = node["b0_no_change"]["rmse"]
            fx = [s["n_features"] for s in forward]
            fy = [s["rmse"] for s in forward]

            figure, axis = plt.subplots(figsize=G1_SLIDE_SIZE, dpi=G1_SLIDE_DPI)
            # Fixed margins, not constrained layout: tick labels differ in width per symbol,
            # and the two plot boxes must line up when placed side by side.
            figure.subplots_adjust(**G1_SLIDE_MARGINS)
            axis.plot(fx, fy, "-o", linewidth=2.2, markersize=3.5, color="#1f77b4",
                      label="Forward (adds)", zorder=3)
            axis.plot([s["n_features"] for s in backward], [s["rmse"] for s in backward],
                      "--s", linewidth=1.2, markersize=2.8, color="#d62728",
                      label="Backward (drops)", zorder=4)
            axis.axhline(b0, linestyle=":", linewidth=1.4, color="#555",
                         label=f"B0 no change ({b0:.4f})")

            best = min(forward, key=lambda step: step["rmse"])
            locked = forward[-1]
            axis.plot(best["n_features"], best["rmse"], "o", markersize=10,
                      markerfacecolor="none", markeredgecolor="#2ca02c",
                      markeredgewidth=1.8, zorder=5)
            axis.annotate(f"n={best['n_features']}: {(1 - best['rmse'] / b0) * 100:.2f}% vs B0",
                          xy=(best["n_features"], best["rmse"]), xytext=(0, -13),
                          textcoords="offset points", ha="center", va="top",
                          fontsize=8.5, color="#1a6b1a", fontweight="bold")
            axis.annotate(f"locked n=11: {(1 - locked['rmse'] / b0) * 100:.2f}%",
                          xy=(11, locked["rmse"]), xytext=(-8, 6),
                          textcoords="offset points", ha="right", va="center",
                          fontsize=8.5, color="#333")

            span = b0 - min(fy)
            axis.set_ylim(min(fy) - span * 0.75, b0 + span * 0.15)  # room for the legend
            axis.yaxis.set_major_formatter(matplotlib.ticker.FormatStrFormatter("%.3f"))
            axis.set_xlim(0.5, 11.5)
            axis.set_xticks(range(1, 12))
            axis.set_title(symbol)
            axis.set_xlabel("Number of features")
            axis.set_ylabel("RMSE (THB)")
            axis.grid(alpha=0.3)
            axis.legend(loc="lower right", framealpha=0.95, borderpad=0.3, labelspacing=0.2,
                        handlelength=1.8)

            path = output_dir / f"G1_selection_{symbol}.png"
            figure.savefig(path, dpi=G1_SLIDE_DPI, facecolor="white")  # never bbox_inches="tight"
            plt.close(figure)
            size = plt.imread(path).shape[1::-1]
            assert size == (1800, 663), (path, size)
            picks = ", ".join(f"{rank + 1}. {step['added']}" for rank, step in enumerate(forward[:3]))
            print(f"wrote {path}  caption: first forward picks — {picks}")
            paths.append(path)
    return paths


def _m4_frame(symbol: str) -> pd.DataFrame:
    metrics = json.loads((M4 / "metrics.json").read_text(encoding="utf-8"))[symbol]
    return pd.DataFrame(
        [
            {"model": model, "rmse": node["aggregate"]["rmse"], "mae": node["aggregate"]["mae"]}
            for model, node in metrics.items()
        ]
    )


def g2_rmse_mae_acceptance(output_dir: Path) -> Path:
    """Every M4 procedure in RMSE-MAE space, with the empty acceptance rectangle."""
    figure, axes = _panels(
        "G2 - Why M4 produced no finalist: 13 procedures, all above the MAE ceiling",
        height=5.6,
    )

    for axis, symbol in zip(axes, SYMBOLS):
        frame = _m4_frame(symbol)
        b0 = frame.loc[frame.model == "B0_NO_CHANGE"].iloc[0]
        # The 13 registered candidates: drop B0/B1/B2 and the two non-selectable anchors.
        candidates = frame.loc[~frame.model.str.startswith(("B0_", "B1_", "B2_", "ANCHOR"))]
        rmse_gate, mae_gate = float(b0.rmse), float(b0.mae) * MAE_GATE

        # Zoom on the decision region; the few far-worse procedures are pinned at the edge.
        # Must not clip a procedure that beats B0 on RMSE -- those are the whole point.
        low_x = min(float(candidates.rmse.min()), rmse_gate) * 0.995
        low_y = min(float(candidates.mae.min()), float(b0.mae)) * 0.995
        high_x, high_y = rmse_gate * 1.30, float(b0.mae) * 1.45
        axis.set_xlim(low_x, high_x)
        axis.set_ylim(low_y, high_y)

        axis.add_patch(Rectangle((low_x, low_y), rmse_gate - low_x, mae_gate - low_y,
                                 facecolor="#2ca02c", alpha=0.35, edgecolor="#2ca02c",
                                 linewidth=1.5, zorder=3))
        axis.annotate("acceptance region\n(empty)",
                      xy=((low_x + rmse_gate) / 2, (low_y + mae_gate) / 2), xycoords="data",
                      xytext=(0.12, 0.26), textcoords="axes fraction",
                      fontsize=10, color="#1a6b1a", fontweight="bold", ha="center",
                      arrowprops={"arrowstyle": "->", "color": "#2ca02c", "linewidth": 1.4})
        axis.axvline(rmse_gate, linestyle="--", color="#555", linewidth=1.4)
        axis.annotate(f"B0 RMSE = {rmse_gate:.4f}", xy=(rmse_gate, 0.985),
                      xycoords=("data", "axes fraction"), xytext=(6, 0),
                      textcoords="offset points", fontsize=8.5, color="#555", va="top")
        axis.axhline(mae_gate, linestyle="--", color="#c0392b", linewidth=1.4)
        axis.annotate(f"MAE ceiling = B0 x 1.01 = {mae_gate:.4f}", xy=(0.985, mae_gate),
                      xycoords=("axes fraction", "data"), xytext=(0, 5),
                      textcoords="offset points", fontsize=8.5, color="#c0392b", ha="right")

        inside = candidates.loc[(candidates.rmse <= high_x) & (candidates.mae <= high_y)]
        outside = candidates.drop(inside.index)
        axis.scatter(inside.rmse, inside.mae, s=52, color="#1f77b4", edgecolor="white",
                     linewidth=0.6, zorder=5,
                     label=f"{len(candidates)} registered procedures")
        if len(outside):
            axis.scatter(np.clip(outside.rmse, low_x, high_x * 0.998),
                         np.clip(outside.mae, low_y, high_y * 0.995),
                         s=60, marker=">", color="#7fb2d1", edgecolor="#1f77b4", zorder=5,
                         label=f"{len(outside)} far worse, pinned at edge")
        axis.scatter([b0.rmse], [b0.mae], marker="*", s=380, color="#111", zorder=6,
                     label="B0 no change (the benchmark)")

        for _, row in pd.concat([candidates, b0.to_frame().T]).iterrows():
            if row.model not in G2_LABELLED:
                continue
            offset = G2_LABEL_OFFSET[row.model]
            axis.annotate(G2_LABELLED[row.model],
                          xy=(min(float(row.rmse), high_x * 0.998),
                              min(float(row.mae), high_y * 0.995)),
                          xytext=offset, textcoords="offset points", fontsize=9.5,
                          color="#111", zorder=7,
                          ha="right" if offset[0] < 0 else "left")

        axis.set_title(symbol)
        axis.set_xlabel("Pooled RMSE (THB)  -  lower is better")
        axis.set_ylabel("Pooled MAE (THB)  -  lower is better")
        axis.grid(alpha=0.25)
        axis.legend(fontsize=8, loc="upper center", framealpha=0.95)
    return _save(figure, output_dir / "G2_rmse_mae_acceptance.png", rect=(0, 0.05, 1, 0.93))


def _lambda_curve(symbol: str, grid: np.ndarray) -> dict[str, np.ndarray]:
    frame = pq.read_table(M4 / "predictions.parquet").to_pandas()
    ridge = frame.loc[(frame.symbol == symbol) & (frame.model == "A01_RIDGE")]
    actual = ridge.actual_close.to_numpy(float)
    cutoff = ridge.cutoff_price.to_numpy(float)
    base = ridge.predicted_close.to_numpy(float)
    scored = [
        regression_metrics(actual, mix_with_b0(cutoff, base, float(value)), cutoff) for value in grid
    ]
    return {
        "rows": len(actual),
        "rmse": np.array([row["rmse"] for row in scored]),
        "mae": np.array([row["mae"] for row in scored]),
    }


def g3_lambda_sweep(output_dir: Path) -> Path:
    """RMSE and MAE against the shrinkage weight, and why lambda stops at 0.10."""
    grid = np.linspace(0.0, 1.0, 101)
    figure, axes = _panels(
        "G3 - Why lambda = 0.10: the 1% MAE ceiling, not the RMSE optimum",
        note="Post-hoc arithmetic on the frozen M4 Ridge out-of-fold predictions. The "
             "deployed lambda was chosen by inner CV inside each training prefix, never by "
             "reading this curve; the curve shows which gate was binding.",
        height=5.4,
    )

    summary = {}
    for axis, symbol in zip(axes, SYMBOLS):
        curve = _lambda_curve(symbol, grid)
        searched = _lambda_curve(symbol, np.array(SEARCHED_LAMBDA))
        b0_rmse, b0_mae = curve["rmse"][0], curve["mae"][0]
        ceiling = b0_mae * MAE_GATE
        feasible = grid[curve["mae"] <= ceiling].max()
        best = int(np.argmin(curve["rmse"]))
        summary[symbol] = {
            "rows": curve["rows"],
            "b0_rmse": float(b0_rmse),
            "b0_mae": float(b0_mae),
            "mae_ceiling": float(ceiling),
            "max_feasible_lambda": float(feasible),
            "rmse_optimal_lambda": float(grid[best]),
            "rmse_optimal_mae_degradation_pct": float((curve["mae"][best] / b0_mae - 1) * 100),
            "selected_lambda": SELECTED_LAMBDA,
        }

        axis.axvspan(0, feasible, color="#2ca02c", alpha=0.12, zorder=1,
                     label=f"lambda that passes the MAE gate (<= {feasible:.2f})")
        axis.plot(grid, curve["rmse"], color="#1f77b4", linewidth=2.4, zorder=4,
                  label="RMSE (left axis)")
        axis.plot(SEARCHED_LAMBDA, searched["rmse"], "o", color="#1f77b4", markersize=6,
                  zorder=5, label="lambda values actually searched")
        axis.plot(grid[best], curve["rmse"][best], "X", markersize=13, color="#c0392b",
                  zorder=6)
        axis.annotate(
            f"best RMSE at lambda={grid[best]:.2f}\nrejected: MAE +"
            f"{summary[symbol]['rmse_optimal_mae_degradation_pct']:.1f}%",
            xy=(grid[best], curve["rmse"][best]), xycoords="data",
            xytext=(0.42, 0.30), textcoords="axes fraction", fontsize=9, color="#c0392b",
            arrowprops={"arrowstyle": "->", "color": "#c0392b", "linewidth": 1.2})
        axis.set_ylabel("Pooled RMSE (THB)", color="#1f77b4")
        axis.tick_params(axis="y", labelcolor="#1f77b4")

        right = axis.twinx()
        right.plot(grid, curve["mae"], color="#c0392b", linewidth=2.4, zorder=4,
                   label="MAE (right axis)")
        right.plot(SEARCHED_LAMBDA, searched["mae"], "s", color="#c0392b", markersize=5,
                   zorder=5)
        right.axhline(ceiling, linestyle="--", color="#c0392b", linewidth=1.5, zorder=3)
        right.annotate(f"MAE ceiling = B0 x 1.01", xy=(0.99, ceiling),
                       xycoords=("axes fraction", "data"), xytext=(0, 4),
                       textcoords="offset points", fontsize=8.5, color="#c0392b", ha="right")
        right.set_ylabel("Pooled MAE (THB)", color="#c0392b")
        right.tick_params(axis="y", labelcolor="#c0392b")

        axis.axvline(SELECTED_LAMBDA, color="#1a6b1a", linewidth=2.2, linestyle="--", zorder=6)
        axis.annotate(
            f"selected lambda = {SELECTED_LAMBDA:.2f}\nlargest searched value\nthat clears the gate",
            xy=(SELECTED_LAMBDA, 0.48), xycoords=("data", "axes fraction"),
            xytext=(0.27, 0.56), textcoords="axes fraction", fontsize=9.5,
            color="#1a6b1a", fontweight="bold",
            arrowprops={"arrowstyle": "->", "color": "#1a6b1a", "linewidth": 1.3})
        axis.text(0.012, 0.035, "lambda=0\nis exactly B0", transform=axis.transAxes,
                  fontsize=8.5, color="#444", va="bottom")
        axis.text(0.988, 0.035, "lambda=1 is the\nunshrunk model", transform=axis.transAxes,
                  fontsize=8.5, color="#444", ha="right", va="bottom")

        axis.set_title(symbol)
        axis.set_xlabel("Shrinkage weight lambda")
        axis.set_xlim(-0.02, 1.02)
        axis.grid(alpha=0.25)
        handles, labels = axis.get_legend_handles_labels()
        extra = right.get_legend_handles_labels()
        axis.legend(handles + extra[0], labels + extra[1], fontsize=7.5, loc="upper center",
                    framealpha=1.0)
    (output_dir / "G3_lambda_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return _save(figure, output_dir / "G3_lambda_sweep.png", rect=(0, 0.07, 1, 0.93))


def g4_gap_histogram(output_dir: Path) -> Path:
    """|official close - cutoff price| in SET ticks, on the frozen development population."""
    from src.task3.versions5.pipeline.v52_runner import Context

    context = Context(CONFIG)
    figure, axes = _panels(
        "G4 — Why this problem is hard: the close barely moves after 15:59",
        note=f"Frozen development population, {len(context.dates)} sessions per symbol. "
             "One tick is the smallest price step the exchange allows.",
        height=4.8,
    )

    summary = {}
    for axis, symbol in zip(axes, SYMBOLS):
        frame = context.datasets[symbol]
        cutoff = frame["cutoff_price"].to_numpy(float)
        gap = frame["official_close"].to_numpy(float) - cutoff
        # Bar 0 is an exact non-move only. One ADVANC session sits half a tick away, and
        # rounding it into bar 0 would overstate the no-move share (36.7% -> 36.8%).
        absolute = np.where(gap == 0, 0, np.ceil(np.abs(gap) / tick_size(cutoff))).astype(int)
        counts = pd.Series(absolute).value_counts().sort_index()
        share = counts / counts.sum() * 100
        summary[symbol] = {
            "sessions": int(counts.sum()),
            "zero_tick_share_pct": float(share.get(0, 0.0)),
            "within_one_tick_pct": float(share.loc[share.index <= 1].sum()),
            "tick_size_thb": float(np.median(tick_size(cutoff))),
        }

        bars = axis.bar(share.index, share.to_numpy(), width=0.72, color="#7fb2d1",
                        edgecolor="#1f77b4")
        bars[0].set_color("#c0392b")
        bars[0].set_edgecolor("#7d2019")
        for index, value in zip(share.index, share.to_numpy()):
            if value >= 2:
                axis.text(index, value + 0.8, f"{value:.1f}%", ha="center", fontsize=9)
        axis.set_title(f"{symbol} - median tick {summary[symbol]['tick_size_thb']:.2f} THB; "
                       f"{summary[symbol]['zero_tick_share_pct']:.1f}% of days do not move at all")
        axis.set_xlabel("|official close - cutoff price| in ticks")
        axis.set_ylabel("Share of sessions (%)")
        axis.set_xticks(range(0, int(share.index.max()) + 1))
        axis.set_ylim(0, max(share) * 1.18)
        axis.grid(alpha=0.25, axis="y")
    (output_dir / "G4_gap_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return _save(figure, output_dir / "G4_gap_ticks_histogram.png", rect=(0, 0.06, 1, 0.92))


def g5_timeline(output_dir: Path) -> Path:
    """The four expanding folds as separate rows, plus the sealed test window."""
    results = json.loads(DIAG.read_text(encoding="utf-8"))
    folds = results["folds"]
    figure, axis = plt.subplots(figsize=(13.5, 4.4))
    figure.suptitle("G5 - One expanding-window protocol, one sealed test",
                    fontsize=14, fontweight="bold")

    train_start = pd.Timestamp("2021-01-04")
    seal = pd.Timestamp("2025-08-25")
    test = (pd.Timestamp("2025-08-26"), pd.Timestamp("2026-09-04"))
    labels = []

    for index, fold in enumerate(folds):
        row = len(folds) - index
        start = pd.Timestamp(fold["validation_start"])
        end = pd.Timestamp(fold["validation_end"])
        axis.barh(row, start - train_start, left=train_start, height=0.6,
                  color="#c9dced", edgecolor="#8fb8d8")
        axis.barh(row, end - start, left=start, height=0.6,
                  color="#1f6f95", edgecolor="white")
        axis.text(train_start + (start - train_start) / 2, row, "train",
                  ha="center", va="center", fontsize=9, color="#2b5f80")
        axis.text(start + (end - start) / 2, row, "validate", ha="center", va="center",
                  fontsize=9, color="white", fontweight="bold")
        labels.append((row, f"fold {fold['fold_id']}"))

    axis.barh(0, test[1] - test[0], left=test[0], height=0.6, color="#c0392b",
              edgecolor="white")
    axis.text(test[0] + (test[1] - test[0]) / 2, 0, "SEALED", ha="center", va="center",
              fontsize=11, color="white", fontweight="bold")
    labels.append((0, "final test"))

    axis.axvline(seal, color="#111", linewidth=2.4, zorder=5)
    axis.annotate("25 Aug 2025 - seal", xy=(seal, -0.55), xycoords="data",
                  xytext=(pd.Timestamp("2023-09-01"), -0.62), fontsize=10.5,
                  fontweight="bold", va="center",
                  arrowprops={"arrowstyle": "->", "color": "#111", "linewidth": 1.4})
    axis.text(train_start, len(folds) + 0.62,
              "development: 1,119 sessions, 741 scored out-of-fold   |   "
              "final test: 250 sessions per symbol, read once after the model was frozen",
              fontsize=9.5, color="#444")

    axis.set_yticks([row for row, _ in labels], [text for _, text in labels], fontsize=10)
    axis.set_ylim(-0.95, len(folds) + 0.95)
    axis.set_xlim(train_start - pd.Timedelta(days=60), test[1] + pd.Timedelta(days=60))
    axis.grid(alpha=0.25, axis="x")
    for side in ("left", "right", "top"):
        axis.spines[side].set_visible(False)
    return _save(figure, output_dir / "G5_timeline.png", rect=(0, 0.02, 1, 0.92))


# ---------------------------------------------------------------- M2 data screening (slide 2)

M2 = Path("artifacts/task3/v5_2/m2-intraday-run-c-20260910")  # run-a/b bootstrap CIs are invalid
M2_READINESS = Path("artifacts/task3/v5_2/m2-intraday-readiness-20260910/data_quality_report.json")
M2_NOTE = ("Development folds, 741 out-of-fold rows per symbol (m2-intraday-run-c). "
           "Sealed final test not used.")
RUNGS = ("E01_D0", "E02_MARKET", "E03_MARKET_SECTOR", "E04_MARKET_SECTOR_PEERS")
RUNG_LABEL = {"E01_D0": "D0\ntarget only", "E02_MARKET": "+ Market\n(11 stocks)",
              "E03_MARKET_SECTOR": "+ Sector", "E04_MARKET_SECTOR_PEERS": "+ Peers"}
ANCHORS = {"A0_RIDGE": ("Ridge", "#1f77b4"), "A1_EXTRATREES": ("Extra Trees", "#e67e22")}
M2_GATE = 0.02  # each step must cut pooled RMSE by 2% against the previous step


def _m2_parent(symbol: str, experiment: str) -> str:
    chain = json.loads((M2 / "comparisons.json").read_text(encoding="utf-8"))
    return next(step["parent"] for step in chain["per_symbol"][symbol]["chain"]
                if step["experiment"] == experiment)


def _m2_steps(metrics: dict, symbol: str) -> list[str]:
    return [rung for rung in RUNGS[1:] if symbol in metrics.get(rung, {})]


def g6_m2_rmse_ladder(output_dir: Path) -> Path:
    """RMSE at each information step, the 2% bar each step had to reach, and B0."""
    metrics = json.loads((M2 / "metrics.json").read_text(encoding="utf-8"))
    figure, axes = _panels("G6 — Adding market, sector and peer data never reached the 2% bar",
                           note=M2_NOTE, height=5.2)

    for axis, symbol in zip(axes, SYMBOLS):
        b0 = metrics["E01_D0"][symbol]["B0_NO_CHANGE"]["aggregate"]["rmse"]
        tested = ["E01_D0", *_m2_steps(metrics, symbol)]
        for offset, (anchor, (name, color)) in zip((-0.08, 0.08), ANCHORS.items()):
            xs = [RUNGS.index(rung) + offset for rung in tested]
            ys = [metrics[rung][symbol][anchor]["aggregate"]["rmse"] for rung in tested]
            axis.plot(xs, ys, "-o", color=color, linewidth=2, markersize=8, label=name, zorder=4)
            for rung, x, y in zip(tested[1:], xs[1:], ys[1:]):
                parent = metrics[_m2_parent(symbol, rung)][symbol][anchor]["aggregate"]["rmse"]
                needed = parent * (1 - M2_GATE)
                axis.vlines(x, needed, y, color=color, linestyle=":", linewidth=1.3, zorder=3)
                axis.plot(x, needed, marker="v", markersize=8, markerfacecolor="white",
                          markeredgecolor=color, markeredgewidth=1.6, zorder=5)
        axis.plot([], [], "v", markerfacecolor="white", markeredgecolor="#555",
                  label="needed: 2% below previous step")
        axis.axhline(b0, linestyle="--", color="#c0392b", linewidth=1.8,
                     label=f"B0 no change ({b0:.4f})")

        for rung in RUNGS[len(tested):]:
            axis.text(RUNGS.index(rung), b0, "not testable\n(no eligible ICT peer)",
                      ha="center", va="bottom", fontsize=9, color="#777", style="italic")
        axis.set_xticks(range(len(RUNGS)), [RUNG_LABEL[r] for r in RUNGS], fontsize=9.5)
        axis.set_xlim(-0.5, len(RUNGS) - 0.5)
        axis.set_title(symbol)
        axis.set_ylabel("pooled price RMSE (THB)")
        axis.grid(alpha=0.25, axis="y")
        axis.legend(loc="upper right", fontsize=8.5, framealpha=1.0)
        low, high = axis.get_ylim()
        axis.set_ylim(low, high + (high - low) * 0.25)
    return _save(figure, output_dir / "G6_m2_rmse_ladder.png")


def g7_m2_bootstrap(output_dir: Path) -> Path:
    """Mean squared-error reduction per step with its 90% block-bootstrap interval."""
    metrics = json.loads((M2 / "metrics.json").read_text(encoding="utf-8"))
    support = json.loads((M2 / "supporting_diagnostics.json").read_text(encoding="utf-8"))
    figure, axis = plt.subplots(figsize=(13.5, 5.4))
    figure.suptitle("G7 — Every step's improvement is indistinguishable from noise",
                    fontsize=14, fontweight="bold")
    figure.text(0.5, 0.015, M2_NOTE + "\n2,000 block-bootstrap draws, 10-session blocks "
                "resampled within fold. Supporting evidence only; it cannot override a gate.",
                ha="center", fontsize=9, style="italic", color="#444")

    rows = []
    for symbol in SYMBOLS:
        for rung in _m2_steps(metrics, symbol):
            for anchor, (name, color) in ANCHORS.items():
                entry = support[symbol][f"{rung}/{anchor}"]
                parent = _m2_parent(symbol, rung)
                scale = metrics[parent][symbol][anchor]["aggregate"]["rmse"] ** 2 / 100
                low, high = (value / scale for value in entry["block_bootstrap_90pct"])
                assert low <= entry["mean"] / scale <= high, f"{symbol} {rung} {anchor}: CI misses mean"
                label = f"{symbol}  {RUNG_LABEL[rung].splitlines()[0]} vs {RUNG_LABEL[parent].splitlines()[0]}  ·  {name}"
                rows.append((label, entry["mean"] / scale, low, high,
                             entry["dm_two_sided_pvalue"], color))

    bar = (1 - (1 - M2_GATE) ** 2) * 100  # a 2% RMSE cut is a 3.96% MSE cut
    for position, (label, mean, low, high, pvalue, color) in enumerate(reversed(rows)):
        axis.hlines(position, low, high, color=color, linewidth=3, alpha=0.8)
        axis.plot(mean, position, "o", color=color, markersize=9, zorder=4)
        axis.text(bar + 0.35, position, f"{mean:+.2f}%  [{low:+.2f}, {high:+.2f}]   DM p={pvalue:.2f}",
                  va="center", fontsize=9)
    axis.axvline(0, color="#333", linewidth=1.2)
    axis.axvline(bar, color="#c0392b", linestyle="--", linewidth=1.8)
    axis.text(bar, len(rows) - 0.35, f" 2% RMSE bar = {bar:.2f}% MSE", color="#c0392b",
              fontsize=9.5, fontweight="bold")
    axis.set_yticks(range(len(rows)), [row[0] for row in reversed(rows)], fontsize=9.5)
    axis.set_ylim(-0.7, len(rows) - 0.1)
    axis.set_xlabel("reduction in mean squared error vs previous step, % of previous step's MSE "
                    "(right of 0 = new data helped)")
    left = min(row[2] for row in rows)
    axis.set_xlim(left - 0.8, bar + 5.0)
    axis.grid(alpha=0.25, axis="x")
    for side in ("right", "top"):
        axis.spines[side].set_visible(False)
    return _save(figure, output_dir / "G7_m2_bootstrap_ci.png", rect=(0, 0.07, 1, 0.94))


def g8_m2_fold_changes(output_dir: Path) -> Path:
    """Per-fold RMSE change against the previous step: the stability gate made visible."""
    metrics = json.loads((M2 / "metrics.json").read_text(encoding="utf-8"))
    rows, values = [], []
    for symbol in SYMBOLS:
        for rung in _m2_steps(metrics, symbol):
            parent = _m2_parent(symbol, rung)
            for anchor, (name, _) in ANCHORS.items():
                child = metrics[rung][symbol][anchor]["folds"]
                base = metrics[parent][symbol][anchor]["folds"]
                changes = [(1 - child[f]["rmse"] / base[f]["rmse"]) * 100 for f in sorted(child)]
                wins = sum(change > 0 for change in changes)
                rows.append(f"{symbol}  {RUNG_LABEL[rung].splitlines()[0]}  ·  {name}   ({wins}/4 wins)")
                values.append(changes)
    grid = np.array(values)

    figure, axis = plt.subplots(figsize=(11, 5.6))
    figure.suptitle("G8 — No step won 3 of 4 folds in both models", fontsize=14,
                    fontweight="bold")
    figure.text(0.5, 0.015, M2_NOTE + "\nGreen = step improved that fold; a fold worse "
                "than -5% would fail the stability gate.", ha="center", fontsize=9,
                style="italic", color="#444")
    limit = max(5.0, float(np.abs(grid).max()))
    image = axis.imshow(grid, cmap="RdYlGn", vmin=-limit, vmax=limit, aspect="auto")
    for (row, col), value in np.ndenumerate(grid):
        axis.text(col, row, f"{value:+.1f}%", ha="center", va="center", fontsize=10,
                  fontweight="bold" if value <= -5 else "normal")
    axis.set_xticks(range(grid.shape[1]), [f"fold {i + 1}" for i in range(grid.shape[1])])
    axis.set_yticks(range(len(rows)), rows, fontsize=9.5)
    figure.colorbar(image, ax=axis, fraction=0.03, pad=0.02,
                    label="RMSE change vs previous step (%)")
    return _save(figure, output_dir / "G8_m2_fold_changes.png", rect=(0, 0.07, 1, 0.94))


def g9_m2_zero_gap_decomposition(output_dir: Path) -> Path:
    """KBANK + sector (the closest cell): where its extra squared error over B0 comes from."""
    frame = pd.read_parquet(M2 / "predictions.parquet")
    frame = frame[(frame.experiment == "E03_MARKET_SECTOR") & (frame.symbol == "KBANK")]
    b0 = frame[frame.model == "B0_NO_CHANGE"].set_index("trade_date")
    still = b0.actual_close == b0.cutoff_price
    b0_error = np.square(b0.predicted_close - b0.actual_close)

    figure, axis = plt.subplots(figsize=(11, 5.0))
    figure.suptitle("G9 — Why the closest cell still lost to B0: KBANK + sector",
                    fontsize=14, fontweight="bold")
    figure.text(0.5, 0.015, M2_NOTE + "\nPost-hoc explanation only: this split uses the "
                "realised close and was never used to select, refit or promote anything.",
                ha="center", fontsize=9, style="italic", color="#444")

    names = list(ANCHORS)
    for position, anchor in enumerate(names):
        rows = frame[frame.model == anchor].set_index("trade_date").loc[b0.index]
        extra = np.square(rows.predicted_close - rows.actual_close) - b0_error
        parts = (extra[still].sum() / len(b0), extra[~still].sum() / len(b0))
        total = sum(parts)
        rmse = float(np.sqrt(np.square(rows.predicted_close - rows.actual_close).mean()))
        name, color = ANCHORS[anchor]
        axis.barh(position, parts[0], color=color, height=0.55)
        axis.barh(position, parts[1], left=parts[0], color=color, alpha=0.35, height=0.55,
                  hatch="//", edgecolor="white")
        axis.text(parts[0] / 2, position, f"no-move days\n+{parts[0]:.4f} ({parts[0] / total:.0%})",
                  ha="center", va="center", fontsize=9.5, color="white", fontweight="bold")
        axis.text(total + 0.0002, position,
                  f"moving days {parts[1]:+.4f} ({parts[1] / total:.0%})\n"
                  f"total +{total:.4f} THB²  ->  RMSE {rmse:.6f} vs B0 {np.sqrt(b0_error.mean()):.6f}",
                  va="center", fontsize=9.5)

    axis.set_yticks(range(len(names)), [ANCHORS[a][0] for a in names], fontsize=11)
    axis.invert_yaxis()
    axis.axvline(0, color="#333", linewidth=1.2)
    axis.set_xlim(0, axis.get_xlim()[1] * 1.9)
    axis.set_xlabel(f"extra squared error over B0, averaged over all {len(b0)} rows (THB²)")
    axis.set_title(f"The close did not move on {still.mean():.1%} of these rows, where B0 is exactly right "
                   "and any non-zero forecast only adds error", fontsize=10.5)
    for side in ("right", "top"):
        axis.spines[side].set_visible(False)
    return _save(figure, output_dir / "G9_m2_zero_gap_decomposition.png", rect=(0, 0.08, 1, 0.95))


def g10_peer_coverage(output_dir: Path) -> Path:
    """Development coverage of the 16 delivered peer files and their final-window attestation."""
    report = json.loads(M2_READINESS.read_text(encoding="utf-8"))
    candidates = report["candidates"]
    rows = sorted(candidates.items(),
                  key=lambda item: (item[1]["pit_sessions"]["coverage_ratio"], item[0]))
    required = report["eligible_dates"]

    figure, axis = plt.subplots(figsize=(11, 6.2))
    figure.suptitle(f"G10 — Peer universe audit: {len(report['eligible_symbols'])} of "
                    f"{len(candidates)} files passed the data contract",
                    fontsize=14, fontweight="bold")
    figure.text(0.5, 0.015, f"Coverage = sessions passing the 15:59 point-in-time checks out of "
                f"{required:,} frozen development dates.\nA peer must cover all of them and be "
                "computable on every final-test date.", ha="center", fontsize=9,
                style="italic", color="#444")
    for position, (symbol, node) in enumerate(rows):
        sessions = node["pit_sessions"]
        eligible = node["verdict"] == "ELIGIBLE"
        final_ok = node["final_test_computable_date_attestation"]
        axis.barh(position, sessions["coverage_ratio"] * 100,
                  color="#2e8b57" if eligible else "#c0392b", height=0.65)
        reason = "" if eligible else ("  final window incomplete" if sessions["passing"] == required
                                      else "  development gaps" + ("" if final_ok else " + final window incomplete"))
        axis.text(sessions["coverage_ratio"] * 100 + 0.6, position,
                  f"{sessions['passing']:,}/{required:,}{reason}", va="center", fontsize=9)
    axis.axvline(100, color="#333", linestyle="--", linewidth=1.4)
    axis.set_yticks(range(len(rows)), [symbol for symbol, _ in rows])
    axis.set_xlim(0, 135)
    axis.set_xlabel("development coverage (%)")
    axis.legend(handles=[Rectangle((0, 0), 1, 1, color="#2e8b57", label="passed (used)"),
                         Rectangle((0, 0), 1, 1, color="#c0392b", label="rejected")],
                loc="center right", framealpha=1.0)
    for side in ("right", "top"):
        axis.spines[side].set_visible(False)
    return _save(figure, output_dir / "G10_peer_coverage.png", rect=(0, 0.07, 1, 0.94))


G11_FOLD = 3  # the fold 06_V52_REVISION.md §2.1 quotes


def g11_price_range_shift(output_dir: Path) -> Path:
    """Fold-3 cutoff prices against the training range: why raw price levels were dropped."""
    from src.task3.versions5.pipeline.v52_runner import Context

    context = Context(CONFIG)
    fold = next(f for f in json.loads(DIAG.read_text(encoding="utf-8"))["folds"]
                if f["fold_id"] == G11_FOLD)
    figure, axes = _panels(
        f"G11 — Why scale-free features: fold-{G11_FOLD} validation prices leave the training range",
        note=f"Frozen development population, {len(context.dates)} sessions per symbol, "
             f"cutoff price at 15:59. Sealed final test not used.",
        height=4.8,
    )
    expected = {"ADVANC": 35.7, "KBANK": 0.0}  # 06_V52_REVISION.md §2.1
    for axis, symbol in zip(axes[::-1], SYMBOLS):  # ADVANC, the quoted case, on the left
        frame = context.datasets[symbol]
        dates = pd.to_datetime(frame["trade_date"])
        price = frame["cutoff_price"].to_numpy(float)
        train = ((dates >= fold["train_start"]) & (dates <= fold["train_end"])).to_numpy()
        valid = ((dates >= fold["validation_start"]) & (dates <= fold["validation_end"])).to_numpy()
        low, high = price[train].min(), price[train].max()
        outside = valid & ((price > high) | (price < low))
        share = outside.sum() / valid.sum() * 100
        assert round(share, 1) == expected[symbol], (symbol, share)

        axis.plot(dates, price, color="#ccc", linewidth=0.8, zorder=1,
                  label="later dates (not in fold 3)")
        axis.plot(dates[train], price[train], color="#1f77b4", linewidth=1.1, label="train")
        axis.scatter(dates[valid & ~outside], price[valid & ~outside], s=7, color="#555",
                     label="validation, inside train range", zorder=3)
        axis.scatter(dates[outside], price[outside], s=9, color="#c0392b",
                     label="validation, outside train range", zorder=4)
        axis.axvspan(pd.Timestamp(fold["validation_start"]), pd.Timestamp(fold["validation_end"]),
                     color="#f3d9d5", alpha=0.5, zorder=0)
        for level, text, side in ((high, "train max", "bottom"), (low, "train min", "top")):
            axis.axhline(level, color="#1f77b4", linestyle="--", linewidth=1.1)
            axis.text(dates.iloc[0], level, f" {text} {level:.2f}", va=side, fontsize=8.5,
                      color="#1f77b4")
        axis.set_title(f"{symbol} — {share:.1f}% of {valid.sum()} validation rows outside "
                       f"[{low:.2f}, {high:.2f}]")
        axis.set_ylabel("cutoff price (THB)")
        axis.set_ylim(low - (high - low) * 0.08, None)
        axis.grid(alpha=0.25)
        axis.legend(fontsize=8.5, framealpha=0.95,
                    # empty corner: above ADVANC's early prices, below KBANK's late ones
                    loc="upper left" if symbol == "ADVANC" else "lower right")
    return _save(figure, output_dir / "G11_price_range_shift.png", rect=(0, 0.06, 1, 0.95))


# ---------------------------------------------------------------- M3 feature screening (slide 3b)

M3 = Path("artifacts/task3/v5_2/m3-feature-run-a-20260910")
M3_NOTE = ("Development folds, 741 out-of-fold rows per symbol (m3-feature-run-a). Data fixed at D0; "
           "each family added to F0 separately. Sealed final test not used.")
FAMILIES = {
    "EXP_M3_F1_MOMENTUM_REVERSAL": "F0 + F1\nmomentum / position (4)",
    "EXP_M3_F2_VOLATILITY_STRUCTURE": "F0 + F2\nvolatility structure (3)",
    "EXP_M3_F3_ACTIVITY_MICROSTRUCTURE": "F0 + F3\nactivity (3)",
}


def g12_m3_family_gain(output_dir: Path) -> Path:
    """RMSE improvement of each family over the frozen F0 parent, against the 2% bar."""
    comparisons = json.loads((M3 / "comparisons.json").read_text(encoding="utf-8"))
    gate = comparisons["rules"]["minimum_rmse_improvement"]
    figure, axes = _panels("G12 — Only the momentum family clears the 2% bar over F0",
                           note=M3_NOTE, height=4.6)
    rows = list(FAMILIES)[::-1]  # F1 on top
    for axis, symbol in zip(axes, SYMBOLS):
        node = comparisons["per_symbol"][symbol]["confirmatory"]
        for offset, (anchor, (name, color)) in zip((0.18, -0.18), ANCHORS.items()):
            values = [100 * node[e]["gate_a_incremental"]["per_anchor"][anchor]["rmse_improvement"]
                      for e in rows]
            ys = [i + offset for i in range(len(rows))]
            axis.barh(ys, values, height=0.34, color=color, label=name, zorder=3)
            for y, value in zip(ys, values):
                axis.text(value + (0.12 if value >= 0 else -0.12), y, f"{value:+.2f}%",
                          va="center", ha="left" if value >= 0 else "right", fontsize=9)
        for i, experiment in enumerate(rows):
            decision = node[experiment]["decision"]
            axis.text(5.6, i, decision, va="center", ha="right", fontsize=10, fontweight="bold",
                      color="#1e8449" if decision == "PROMOTE" else "#888")
        axis.axvline(0, color="black", linewidth=1)
        axis.axvline(100 * gate, color="#c0392b", linestyle="--", linewidth=1.6,
                     label=f"needed: +{100 * gate:.0f}% over F0 (both models)")
        axis.set_yticks(range(len(rows)), [FAMILIES[e] for e in rows], fontsize=9.5)
        axis.set_xlim(-3, 5.7)
        axis.set_xlabel("RMSE improvement over F0 parent (%) — right is better")
        axis.set_title(symbol)
        axis.grid(alpha=0.25, axis="x")
    # One shared legend between the title and the panels, so it never covers a bar.
    handles, labels = axes[0].get_legend_handles_labels()
    figure.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 0.925),
                  ncol=3, fontsize=9.5, frameon=False)
    return _save(figure, output_dir / "G12_m3_family_gain.png", rect=(0, 0.05, 1, 0.88))

# The leading M4 procedure per symbol, as decomposed in 13_M4_MODEL_COMPARISON_REPORT.md §4.
G13_LEADER = {"KBANK": ("A03_ET", "Extra Trees"), "ADVANC": ("A01_RIDGE", "Ridge")}


def g13_m4_mae_split(output_dir: Path) -> Path:
    """MAE on no-move vs moving days: the leader wins the moves and loses the still days."""
    frame = pq.read_table(M4 / "predictions.parquet").to_pandas()
    figure, axes = _panels(
        "G13 - Why M4 failed the MAE gate: models win the moving days, lose the still days",
        note=NOTE + " Post-hoc split on the realised close; never used to select anything.",
        height=4.8,
    )

    summary = {}
    for axis, symbol in zip(axes, SYMBOLS):
        model, name = G13_LEADER[symbol]
        rows = frame[frame.symbol == symbol]
        b0 = rows[rows.model == "B0_NO_CHANGE"].set_index("trade_date")
        leader = rows[rows.model == model].set_index("trade_date").loc[b0.index]
        still = (b0.actual_close == b0.cutoff_price).to_numpy()
        b0_error = np.abs(b0.predicted_close - b0.actual_close).to_numpy()
        leader_error = np.abs(leader.predicted_close - leader.actual_close).to_numpy()
        split = {
            "still": (b0_error[still].mean(), leader_error[still].mean()),
            "moving": (b0_error[~still].mean(), leader_error[~still].mean()),
        }
        summary[symbol] = {
            "model": model,
            "rows": len(b0),
            "still_share_pct": float(still.mean() * 100),
            "mae_still_b0": float(split["still"][0]),
            "mae_still_model": float(split["still"][1]),
            "mae_moving_b0": float(split["moving"][0]),
            "mae_moving_model": float(split["moving"][1]),
            "pooled_mae_degradation_pct": float((leader_error.mean() / b0_error.mean() - 1) * 100),
        }

        positions = np.arange(2)
        width = 0.36
        b0_bars = axis.bar(positions - width / 2, [split["still"][0], split["moving"][0]], width,
                           color="#555", label="B0 (no change)")
        model_bars = axis.bar(positions + width / 2, [split["still"][1], split["moving"][1]],
                              width, color="#1f77b4", label=name)
        for bar in (*b0_bars, *model_bars):
            axis.text(bar.get_x() + bar.get_width() / 2, bar.get_height(),
                      f"{bar.get_height():.3f}", ha="center", va="bottom", fontsize=9.5)

        still_cost = split["still"][1]
        moving_gain = (1 - split["moving"][1] / split["moving"][0]) * 100
        axis.annotate(f"B0 is exact: error 0\n{name} adds {still_cost:.3f}",
                      xy=(positions[0], still_cost), xytext=(0, 26),
                      textcoords="offset points", ha="center", fontsize=9.5,
                      color="#c0392b", fontweight="bold")
        axis.annotate(f"{name} {moving_gain:.1f}% lower", xy=(positions[1],
                      split["moving"][0]), xytext=(0, 22), textcoords="offset points",
                      ha="center", fontsize=9.5, color="#1a6b1a", fontweight="bold")

        still_days = int(still.sum())
        axis.set_xticks(positions, [f"Close did not move\n{still_days} days ({still.mean():.1%})",
                                    f"Close moved\n{len(b0) - still_days} days"])
        axis.set_ylim(0, max(split["moving"]) * 1.35)
        axis.set_ylabel("MAE (THB)")
        axis.set_title(f"{symbol}: pooled MAE {summary[symbol]['pooled_mae_degradation_pct']:+.2f}% "
                       "vs B0 (gate +1%)")
        axis.legend(fontsize=9, loc="upper left")
        axis.grid(axis="y", alpha=0.25)
        for side in ("right", "top"):
            axis.spines[side].set_visible(False)

    # The report's §4 numbers; a figure that disagrees with the report must not be written.
    assert round(summary["KBANK"]["mae_still_model"], 4) == 0.1099
    assert round(summary["KBANK"]["mae_moving_b0"], 4) == 0.5998
    assert round(summary["ADVANC"]["mae_moving_model"], 4) == 1.0860
    assert round(summary["ADVANC"]["pooled_mae_degradation_pct"], 2) == 5.92
    (output_dir / "G13_mae_split_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return _save(figure, output_dir / "G13_m4_mae_split.png", rect=(0, 0.06, 1, 0.93))


# G14-G15 read the already-opened final test (access_record.json); they re-score saved
# predictions only. M5 run-a is the report's record (run-b is byte-identical).
M5 = Path("artifacts/task3/v5_2/m5-tuning-run-a-20260911")
FINAL = Path("artifacts/task3/v5_2/final-test-v52-untouched")
TEST_NOTE = ("Final test, 250 sessions per symbol, opened once after the freeze. "
             "Post-hoc split on the realised close; report only.")


def _split_errors(rows: pd.DataFrame, model: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    b0 = rows[rows.procedure == "B0_NO_CHANGE"].set_index("trade_date")
    candidate = rows[rows.procedure == model].set_index("trade_date").loc[b0.index]
    still = (b0.actual_close == b0.cutoff_price).to_numpy()
    return (still, (b0.predicted_close - b0.actual_close).to_numpy(),
            (candidate.predicted_close - candidate.actual_close).to_numpy())


def g14_test_moving_split(output_dir: Path) -> Path:
    """Final test, same split as G13: the shrunk Ridge still wins moves and now barely pays on still days."""
    frame = pq.read_table(FINAL / "evaluated_predictions.parquet").to_pandas()
    cv = pq.read_table(M5 / "predictions.parquet").to_pandas()
    figure, axes = _panels(
        "G14 - Final test: shrinkage keeps the moving-day gain and shrinks the still-day cost",
        note=TEST_NOTE, height=4.8,
    )
    summary = {}
    for axis, symbol in zip(axes, SYMBOLS):
        still, b0_err, model_err = _split_errors(frame[frame.symbol == symbol], "FROZEN_M5_RIDGE")
        rmse = lambda e: float(np.sqrt(np.mean(e ** 2)))
        mae = lambda e: float(np.mean(np.abs(e)))
        # The unshrunk M4 Ridge on the same still days in CV, for the "was / now" note.
        cv_still, _, m4_err = _split_errors(cv[cv.symbol == symbol], "M4_A01_RIDGE")
        summary[symbol] = {
            "rows": int(len(still)), "still_days": int(still.sum()),
            "rmse_model": rmse(model_err), "rmse_b0": rmse(b0_err),
            "rmse_moving_model": rmse(model_err[~still]), "rmse_moving_b0": rmse(b0_err[~still]),
            "mae_still_model": mae(model_err[still]), "mae_moving_model": mae(model_err[~still]),
            "mae_moving_b0": mae(b0_err[~still]),
            "cv_m4_ridge_mae_still": mae(m4_err[cv_still]),
        }
        s = summary[symbol]

        positions = np.arange(2)
        width = 0.36
        b0_bars = axis.bar(positions - width / 2, [0.0, s["mae_moving_b0"]], width,
                           color="#555", label="B0 (no change)")
        model_bars = axis.bar(positions + width / 2, [s["mae_still_model"], s["mae_moving_model"]],
                              width, color="#1f77b4", label="Ridge + shrinkage (lambda 0.10)")
        for bar in (*b0_bars, *model_bars):
            axis.text(bar.get_x() + bar.get_width() / 2, bar.get_height(),
                      f"{bar.get_height():.3f}", ha="center", va="bottom", fontsize=9.5)

        axis.annotate(f"adds only {s['mae_still_model']:.3f}\n"
                      f"(unshrunk M4 Ridge in CV: {s['cv_m4_ridge_mae_still']:.3f})",
                      xy=(positions[0], s["mae_still_model"]), xytext=(0, 30),
                      textcoords="offset points", ha="center", fontsize=9.5,
                      color="#c0392b", fontweight="bold")
        gain = (1 - s["mae_moving_model"] / s["mae_moving_b0"]) * 100
        axis.annotate(f"Ridge {gain:.2f}% lower", xy=(positions[1], s["mae_moving_b0"]),
                      xytext=(0, 22), textcoords="offset points", ha="center", fontsize=9.5,
                      color="#1a6b1a", fontweight="bold")
        axis.set_xticks(positions, [f"Close did not move\n{s['still_days']} days",
                                    f"Close moved\n{s['rows'] - s['still_days']} days"])
        axis.set_ylim(0, s["mae_moving_b0"] * 1.4)
        axis.set_ylabel("MAE (THB)")
        axis.set_title(f"{symbol}: RMSE {s['rmse_model']:.3f} vs B0 {s['rmse_b0']:.3f} "
                       f"({(1 - s['rmse_model'] / s['rmse_b0']) * 100:+.2f}%)")
        axis.legend(fontsize=9, loc="upper left")
        axis.grid(axis="y", alpha=0.25)
        for side in ("right", "top"):
            axis.spines[side].set_visible(False)

    # final_report_v5.md §13.2 and §13.7
    assert round(summary["KBANK"]["rmse_model"], 6) == 0.683479
    assert round(summary["ADVANC"]["rmse_b0"], 6) == 1.249000
    assert round(summary["KBANK"]["rmse_moving_model"], 6) == 0.846367
    assert round(summary["ADVANC"]["rmse_moving_b0"], 6) == 1.581139
    assert (summary["KBANK"]["still_days"], summary["ADVANC"]["still_days"]) == (87, 94)
    (output_dir / "G14_test_split_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return _save(figure, output_dir / "G14_test_moving_split.png", rect=(0, 0.06, 1, 0.93))


def g15_cv_vs_test(output_dir: Path) -> Path:
    """RMSE gain over B0 per outer fold, pooled CV and final test: positive everywhere, no shrink on test."""
    cv = pq.read_table(M5 / "predictions.parquet").to_pandas()
    test = pq.read_table(FINAL / "evaluated_predictions.parquet").to_pandas()
    figure, axes = _panels(
        "G15 - The RMSE gain held in every fold and did not shrink on the sealed test",
        note="Development folds (741 out-of-fold rows, nested M5 Ridge) and final test "
             "(250 sessions, frozen model). Bar = RMSE gain over B0; label under it = MAE change "
             "(red > 1%; the MAE gate is on pooled CV, not per fold).",
        height=4.6,
    )
    gain = lambda b0, m: (1 - np.sqrt(np.mean(m ** 2)) / np.sqrt(np.mean(b0 ** 2))) * 100
    harm = lambda b0, m: (np.mean(np.abs(m)) / np.mean(np.abs(b0)) - 1) * 100
    summary = {}
    for axis, symbol in zip(axes, SYMBOLS):
        rows = cv[cv.symbol == symbol]
        labels, gains, harms = [], [], []
        for fold in sorted(rows.outer_fold.unique()):
            _, b0, model = _split_errors(rows[rows.outer_fold == fold], "M5_RIDGE")
            labels.append(f"fold {fold}")
            gains.append(gain(b0, model))
            harms.append(harm(b0, model))
        for label, source, model_name in (("CV pooled", rows, "M5_RIDGE"),
                                          ("final test", test[test.symbol == symbol], "FROZEN_M5_RIDGE")):
            _, b0, model = _split_errors(source, model_name)
            labels.append(label)
            gains.append(gain(b0, model))
            harms.append(harm(b0, model))
        summary[symbol] = dict(zip(labels, ({"rmse_gain_pct": float(g), "mae_change_pct": float(h)}
                                            for g, h in zip(gains, harms))))

        colors = ["#9ecae1"] * 4 + ["#1f77b4", "#c0392b"]
        bars = axis.bar(labels, gains, color=colors)
        top = max(gains) * 1.3
        for bar, g, h in zip(bars, gains, harms):
            axis.text(bar.get_x() + bar.get_width() / 2, g, f"{g:+.2f}%", ha="center",
                      va="bottom", fontsize=9.5, fontweight="bold")
            axis.text(bar.get_x() + bar.get_width() / 2, -top * 0.08, f"MAE {h:+.2f}%",
                      ha="center", va="top", fontsize=8.5,
                      color="#c0392b" if h > 1 else "#444")
        axis.axhline(0, color="black", linewidth=0.8)
        axis.axvline(4.5, color="#888", linestyle=":", linewidth=1)
        axis.set_ylim(-top * 0.25, top)
        axis.set_ylabel("RMSE gain over B0 (%)")
        axis.set_title(symbol)
        axis.grid(axis="y", alpha=0.25)
        for side in ("right", "top"):
            axis.spines[side].set_visible(False)

    # final_report_v5.md §10.4 and §13.2
    assert round(summary["KBANK"]["CV pooled"]["rmse_gain_pct"], 3) == 0.328
    assert round(summary["ADVANC"]["CV pooled"]["mae_change_pct"], 3) == 0.532
    assert round(summary["KBANK"]["final test"]["rmse_gain_pct"], 2) == 0.83
    assert round(summary["ADVANC"]["final test"]["rmse_gain_pct"], 3) == 0.606
    assert all(v["rmse_gain_pct"] > 0 for s in summary.values() for v in s.values())
    (output_dir / "G15_cv_vs_test_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return _save(figure, output_dir / "G15_cv_vs_test.png", rect=(0, 0.06, 1, 0.94))


def g16_test_actual_vs_prediction(output_dir: Path) -> tuple[Path, Path]:
    """Plot actual close, no-change baseline and frozen Ridge on the final test."""
    frame = pq.read_table(FINAL / "evaluated_predictions.parquet").to_pandas()
    outputs = []
    for symbol in SYMBOLS:
        rows = frame[frame.symbol == symbol]
        b0 = (rows[rows.procedure == "B0_NO_CHANGE"]
              .sort_values("trade_date").set_index("trade_date"))
        ridge = (rows[rows.procedure == "FROZEN_M5_RIDGE"]
                 .sort_values("trade_date").set_index("trade_date"))

        assert len(b0) == len(ridge) == 250
        assert b0.index.equals(ridge.index)
        assert np.array_equal(b0.actual_close.to_numpy(), ridge.actual_close.to_numpy())

        figure, axis = plt.subplots(figsize=(13.5, 5.5))
        dates = pd.to_datetime(b0.index)
        axis.plot(dates, b0.actual_close, color="#111111", linewidth=2.2,
                  label="Actual close", zorder=2)
        axis.plot(dates, b0.predicted_close, color="#e67e22", linewidth=1.6,
                  linestyle="--", marker="x", markersize=4, markevery=12,
                  label="Baseline (no change)", zorder=3)
        axis.plot(dates, ridge.predicted_close, color="#1f77b4", linewidth=1.6,
                  linestyle=":", marker="o", markersize=3, markevery=12,
                  label="Ridge regression", zorder=4)

        axis.set_title(f"{symbol} — Actual vs predicted close on the final test",
                       fontsize=14, fontweight="bold", pad=14)
        axis.set_xlabel("Trade date")
        axis.set_ylabel("Close price (THB)")
        axis.xaxis.set_major_locator(matplotlib.dates.AutoDateLocator(minticks=6, maxticks=10))
        axis.xaxis.set_major_formatter(matplotlib.dates.ConciseDateFormatter(
            axis.xaxis.get_major_locator()))
        axis.grid(alpha=0.25)
        axis.legend(loc="best", framealpha=0.95)
        for side in ("right", "top"):
            axis.spines[side].set_visible(False)
        figure.text(
            0.5, 0.015,
            "Final test: 250 sessions, 26 Aug 2025–4 Sep 2026. "
            "Saved predictions only; the model was not refit.",
            ha="center", fontsize=9, style="italic", color="#444",
        )
        outputs.append(_save(
            figure,
            output_dir / f"G16_actual_vs_prediction_{symbol}.png",
            rect=(0, 0.06, 1, 0.98),
        ))
    return outputs[0], outputs[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path,
                        default=Path("artifacts/task3/v5_2/presentation-figures"))
    parser.add_argument("--only", nargs="*",
                        choices=["g1", "g1_slide", "g2", "g3", "g4", "g5", "g6", "g7", "g8", "g9", "g10", "g11", "g12", "g13", "g14", "g15", "g16"])
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    builders = {
        "g1": g1_selection_curves,
        "g1_slide": g1_selection_slide,
        "g2": g2_rmse_mae_acceptance,
        "g3": g3_lambda_sweep,
        "g4": g4_gap_histogram,
        "g5": g5_timeline,
        "g6": g6_m2_rmse_ladder,
        "g7": g7_m2_bootstrap,
        "g8": g8_m2_fold_changes,
        "g9": g9_m2_zero_gap_decomposition,
        "g10": g10_peer_coverage,
        "g11": g11_price_range_shift,
        "g12": g12_m3_family_gain,
        "g13": g13_m4_mae_split,
        "g14": g14_test_moving_split,
        "g15": g15_cv_vs_test,
        "g16": g16_test_actual_vs_prediction,
    }
    for key in args.only or list(builders):
        builders[key](args.output_dir)


if __name__ == "__main__":
    main()
