# 07: v2-style reports — diagnostics, feature panels, comparison

**Type:** task
**Status:** ready-for-agent

**What to build:** the end-to-end behavior this ticket makes work, from the user's perspective:
the same visual and CSV reporting v2 produced — per-symbol diagnostics and feature-report panels
with auto-flag leakage gates, the `leaderboard_v3.csv` appended by runs, and a v2↔v3 comparison
report — written into the isolated v3 reports directory.

**Blocked by:** #03 (Baseline training + run seam).

- [ ] Per symbol: a diagnostics panel (close history, return histogram, volatility, volume, class
      balance, calendar heatmap) plus a feature report (distributions, correlation heatmap, top
      violins, ACF) are generated in the v3 reports directory.
- [ ] Auto-flag markdown files report Section-3-style gates (Up share, feature-label correlation,
      separation, drift) with pass/stop outcomes per symbol.
- [ ] The run entry point appends one row per run to `leaderboard_v3.csv` with train/val metrics.
- [ ] A v2↔v3 comparison markdown summarizes per-symbol/model validation metrics (regenerate after
      loss/scheduler/ensemble/HPO runs so it reflects the final v3 pipeline).