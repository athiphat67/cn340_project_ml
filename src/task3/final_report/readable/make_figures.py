"""Draw the main figure of each readable Task 3 report.

Every number below is copied from that version's own report (final_report_vN.md or the
milestone reports it cites); the run artifacts themselves are gitignored. Re-run with:

    .venv/bin/python src/task3/final_report/readable/make_figures.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

OUT = Path(__file__).parent / "figures"
GREY, BLUE, RED, GREEN = "#8a8a8a", "#2f6db5", "#c0392b", "#2e8b57"
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})


def skill(model, base):
    """Percent RMSE improvement over the baseline (positive = model better)."""
    return 100 * (1 - model / base)


def save(fig, name):
    fig.tight_layout()
    fig.savefig(OUT / name, dpi=160)
    plt.close(fig)


def v3():
    # final_report_v3.md §7.1 (R2_OS vs B0, %) and §7.2 (MAE)
    rows = {
        "ADVANC": [("OLS F0", 4.42), ("Ridge FS1 (champion)", 9.28), ("PCA+Ridge FS3", 8.23),
                   ("ExtraTrees FS3", 8.79), ("MLP FS3", -106.32)],
        "KBANK": [("OLS F0", 3.85), ("Ridge FS1", 6.30), ("PCA+Ridge FS3", 8.52),
                  ("ExtraTrees FS3 (champion)", 12.94), ("ExtraTrees sqrt", 11.76), ("MLP FS3", -284.30)],
    }
    ci = {"ADVANC": (4.62, 14.24), "KBANK": (7.62, 18.25)}
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.4), gridspec_kw={"width_ratios": [1, 1, 0.8]})
    for ax, (sym, data) in zip(axes, rows.items()):
        names = [n for n, _ in data][::-1]
        vals = [v for _, v in data][::-1]
        shown = [max(v, -10) for v in vals]
        colors = [BLUE if "champion" in n else (RED if v < 0 else GREY) for n, v in zip(names, vals)]
        ax.barh(names, shown, color=colors)
        for i, (n, v) in enumerate(zip(names, vals)):
            if v < -10:
                ax.text(-9.5, i, f"{v:.0f}%", va="center", color="white", fontsize=8)
            if "champion" in n:
                lo, hi = ci[sym]
                ax.errorbar(v, i, xerr=[[v - lo], [hi - v]], color="black", capsize=3)
        ax.axvline(0, color="black", lw=0.8)
        ax.set_xlim(-10, 20)
        ax.set_title(f"{sym}: OOF R2_OS vs B0 (510 days)")
        ax.set_xlabel("% squared error removed vs B0 (bar = 95% CI)")
    # RMSE vs MAE change of the champion
    ax = axes[2]
    syms = ["ADVANC", "KBANK"]
    rmse = [skill(1.1839, 1.2430), skill(0.4827, 0.5173)]
    mae = [skill(0.8850, 0.8843), skill(0.3715, 0.3608)]
    x = range(len(syms))
    ax.bar([i - 0.2 for i in x], rmse, 0.4, color=BLUE, label="RMSE")
    ax.bar([i + 0.2 for i in x], mae, 0.4, color=RED, label="MAE")
    ax.axhline(0, color="black", lw=0.8)
    ax.set_xticks(list(x), syms)
    ax.set_ylabel("% better than B0")
    ax.set_title("Champion vs B0")
    ax.legend(frameon=False)
    save(fig, "v3_main.png")


def v4():
    # final_report_v4.md §8.3: PROCEDURE vs B1_DRIFT RMSE per fold
    data = {
        "KBANK": ([0.4123, 0.4695, 0.5719], [0.4218, 0.4929, 0.5699], ["p=0.0058 (F1+F2)", "p=0.557 (F3)"]),
        "ADVANC": ([0.7794, 1.1122, 1.3332], [0.8660, 1.1689, 1.3191], ["p=0.0003 (F1+F2)", "p=0.735 (F3)"]),
    }
    fig, ax = plt.subplots(figsize=(6.5, 3.4))
    folds = ["F1", "F2", "F3 (never seen)"]
    for k, (sym, (proc, b1, _)) in enumerate(data.items()):
        vals = [skill(p, b) for p, b in zip(proc, b1)]
        xs = [i + (k - 0.5) * 0.38 for i in range(3)]
        bars = ax.bar(xs, vals, 0.36, label=sym, color=[BLUE, GREEN][k])
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + (0.3 if v >= 0 else -0.9), f"{v:+.1f}%",
                    ha="center", fontsize=8)
    ax.axhline(0, color="black", lw=0.8)
    ax.set_xticks(range(3), folds)
    ax.set_ylabel("% RMSE better than B1_DRIFT")
    ax.set_ylim(-2.5, 11)
    ax.set_title("v4 procedure wins F1/F2, loses on the untouched F3")
    ax.legend(frameon=False)
    save(fig, "v4_main.png")


def v5():
    # final_report_v5.md §9.5-9.6 (M4 Ridge), §10.4/10.7 (M5), §13.2-13.3 (M7 final test)
    stages = ["Dev: Ridge\n(no shrink)", "Dev: Ridge\n+ shrink (M5)", "Final test\n(M7, 250 days)"]
    rmse = {"KBANK": [0.48, 0.328, 0.830], "ADVANC": [2.06, 0.540, 0.606]}
    ci = {"KBANK": (0.149, 0.537), "ADVANC": (0.282, 0.795)}
    mae = {"KBANK": [7.38, 0.691, 100 * (0.506235 / 0.506000 - 1)],
           "ADVANC": [5.92, 0.532, 100 * (0.892892 / 0.888000 - 1)]}
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.4))
    for k, sym in enumerate(rmse):
        xs = [i + (k - 0.5) * 0.38 for i in range(3)]
        axes[0].bar(xs, rmse[sym], 0.36, label=sym, color=[BLUE, GREEN][k])
        lo, hi = ci[sym]
        v = rmse[sym][1]
        axes[0].errorbar(xs[1], v, yerr=[[v - lo], [hi - v]], color="black", capsize=3)
        axes[1].bar(xs, mae[sym], 0.36, label=sym, color=[BLUE, GREEN][k])
    axes[0].set_title("RMSE improvement vs B0 (bar = 95% CI, dev only)")
    axes[0].set_ylabel("% better than B0")
    axes[1].set_title("MAE change vs B0 (positive = worse)")
    axes[1].set_ylabel("% MAE worse than B0")
    axes[1].axhline(1, color=RED, ls="--", lw=0.8)
    axes[1].text(2.45, 1.2, "1% gate", color=RED, fontsize=8, ha="right")
    for ax in axes:
        ax.set_xticks(range(3), stages)
        ax.axhline(0, color="black", lw=0.8)
        ax.legend(frameon=False)
    save(fig, "v5_main.png")


def v5_3():
    # versions5_3/08_M4_REPORT.md: pooled RMSE, 740 OOF rows per symbol
    b0 = {"KBANK": 1.751544, "ADVANC": 3.167402}
    models = {
        "A01 Ridge": (1.774595, 3.153614), "A02 Decision Tree": (1.789241, 3.220908),
        "A03 ExtraTrees": (1.780973, 3.154680), "A04 Random Forest": (1.813548, 3.203715),
        "A05 XGBoost": (1.820390, 3.219822), "A06 LightGBM": (1.843395, 3.224228),
        "A07 CatBoost": (1.786611, 3.181765), "A08 ANN1": (1.841433, 3.245902),
        "A09 ANN2": (2.124729, 3.671468), "A10 Hurdle": (1.863450, 3.246467),
        "B01 Flat MLP": (2.395125, 4.103638), "B02 GRU": (2.170503, 4.360609),
        "B03 TCN": (2.804124, 4.507012),
    }
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
    names = list(models)[::-1]
    for k, sym in enumerate(b0):
        vals = [skill(models[n][k], b0[sym]) for n in names]
        shown = [max(v, -25) for v in vals]
        ax = axes[k]
        ax.barh(names, shown, color=[GREEN if v > 0 else RED for v in vals])
        for i, v in enumerate(vals):
            if v < -25:
                ax.text(-24.5, i, f"{v:.0f}%", va="center", color="white", fontsize=7)
        ax.axvline(0, color="black", lw=0.8)
        ax.set_xlim(-25, 3)
        ax.set_title(f"{sym}: RMSE vs B0 (740 OOF days)")
        ax.set_xlabel("% better than B0")
    save(fig, "v5_3_main.png")


def v6():
    # final_report_v6.md §10.2 (M4 dev, 10 seeds) and §11.3 (M5 test, 10 seeds); bars = seed SD
    rows = {
        "KBANK": {"Dev (M4)": {"hybrid": (1.7549, 0.0057), "numbers only": (1.7566, 0.0068)},
                  "Test (M5)": {"hybrid": (2.4724, 0.0147), "numbers only": (2.5164, 0.0240),
                                "image only": (2.4742, 0.0098)}},
        "ADVANC": {"Dev (M4)": {"hybrid": (3.1865, 0.0120), "numbers only": (3.1558, 0.0104)},
                   "Test (M5)": {"hybrid": (4.7636, 0.0335), "numbers only": (4.7712, 0.0248),
                                 "image only": (4.7683, 0.0257)}},
    }
    b0 = {"KBANK": {"Dev (M4)": 1.7515, "Test (M5)": 2.4895}, "ADVANC": {"Dev (M4)": 3.1674, "Test (M5)": 4.7512}}
    colors = {"hybrid": BLUE, "numbers only": GREY, "image only": GREEN}
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.4), sharey=True)
    for ax, sym in zip(axes, rows):
        for g, (stage, models) in enumerate(rows[sym].items()):
            for j, (name, (rmse, sd)) in enumerate(models.items()):
                x = g + (j - 1) * 0.25
                base = b0[sym][stage]
                ax.bar(x, skill(rmse, base), 0.23, yerr=100 * sd / base, capsize=3, color=colors[name],
                       label=name if g == 1 else None)
        ax.axhline(0, color="black", lw=0.8)
        ax.set_xticks([0, 1], list(rows[sym]))
        ax.set_title(f"{sym}: RMSE vs B0 (bar = SD over 10 seeds)")
        ax.set_ylabel("% better than B0")
        ax.legend(frameon=False, fontsize=8)
    save(fig, "v6_main.png")


def v7():
    # final_report_v7.md §7.4 (dev) and §9.2 (reuse, E17): pooled skill vs B0+XD with 95% CI
    rows = [
        ("drift", (0.03, -0.06, 0.12), (0.16, -0.03, 0.33)),
        ("F0-linear (numbers)", (0.21, 0.07, 0.37), (0.10, -0.15, 0.36)),
        ("image only V-C", (0.02, -0.02, 0.06), (-0.05, -0.12, 0.01)),
        ("hybrid V-C (main)", (0.07, 0.01, 0.12), (-0.04, -0.18, 0.08)),
        ("hybrid minus F0-linear", (-0.15, -0.30, -0.01), (-0.14, -0.37, 0.06)),
    ]
    fig, ax = plt.subplots(figsize=(6.8, 3.8))
    for i, (name, dev, reuse) in enumerate(rows[::-1]):
        for off, (v, lo, hi), c, lab in [(0.15, dev, BLUE, "dev 740 days (in-sample for lambda)"),
                                         (-0.15, reuse, RED, "reuse 250 days (E17, not clean)")]:
            ax.errorbar(v, i + off, xerr=[[v - lo], [hi - v]], fmt="o", color=c, capsize=3,
                        label=lab if i == 0 else None)
    ax.set_yticks(range(len(rows)), [r[0] for r in rows[::-1]])
    ax.axvline(0, color="black", lw=0.8)
    ax.set_xlabel("% pooled log-RMSE better than B0+XD (95% block-bootstrap CI)")
    ax.set_title("v7: the image adds nothing beyond the numbers")
    ax.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.4, -0.18), ncol=2)
    save(fig, "v7_main.png")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for draw in (v3, v4, v5, v5_3, v6, v7):
        draw()
    assert len(list(OUT.glob("*.png"))) >= 6
    print("wrote", sorted(p.name for p in OUT.glob("*.png")))
