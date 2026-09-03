"""v3 report generator: diagnostics + feature panels and Section-3 gates.

Usage::

    python -m v3_arch.generate_reports --config v3_arch/config_task2_v3.yaml

Writes PNG/MD panels into ``paths.reports_dir`` (gitignored) for every
configured symbol and prints a per-symbol gate pass/stop summary. Exit code 1
when any symbol fails the leakage gate (feature-label |rho| > 0.40 or perfect
single-feature separation).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from v3_arch.config import get_section, load_config
from v3_arch.pipeline import assemble_symbol_dataset, load_combined_frame
from v3_arch.visualize import plot_data_diagnostics, plot_feature_report
from v3_arch import dataset as ds_mod


def generate_all(config_path: str | Path) -> list[dict]:
    cfg = load_config(config_path)
    data_cfg = get_section(cfg, "data")
    symbols = [str(s) for s in data_cfg["symbols"]]
    out_dir = Path(get_section(cfg, "paths")["reports_dir"])
    lam = float(get_section(cfg, "preprocessing").get("sample_weight_lambda", 0.01))
    combined = load_combined_frame(cfg)

    results: list[dict] = []
    for symbol in symbols:
        ds = assemble_symbol_dataset(cfg, symbol)
        diag = plot_data_diagnostics(ds, out_dir)
        feat = plot_feature_report(ds, out_dir)
        symbol_combined = combined[combined["symbol"] == symbol]
        leak = ds_mod.verify_no_future_bars(ds["combine"].daily, symbol_combined)
        stop_reasons: list[str] = []
        if diag["up_share"]["status"] == "stop":
            stop_reasons.append(f"{symbol}: Up share {diag['up_share']['value']:.3%} outside 35-65% - audit target.py")
        stop_reasons.extend(f"{symbol}: {r}" for r in feat["reasons"])
        stop_reasons.extend(f"{symbol}: time-gap leak: {v}" for v in leak["violations"])
        results.append({"symbol": symbol, "diagnostics": diag, "feature_report": feat, "leak": leak, "stop_reasons": stop_reasons})
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="v3 report generator + leakage gates")
    parser.add_argument("--config", default=None)
    args = parser.parse_args(argv)
    config_path = args.config or str(Path(__file__).with_name("config_task2_v3.yaml"))
    results = generate_all(config_path)
    for r in results:
        d, f = r["diagnostics"], r["feature_report"]
        print(
            f"[{r['symbol']}] rows={d['n_rows']} sigma={d['sigma_daily']:.4%} "
            f"up_share={d['up_share']['value']:.3%} "
            f"max_abs_label_rho={f['max_abs_label_rho']['value']:.3f} "
            f"worst_{f['worst_holdout_drift']['split']}_drift={f['worst_holdout_drift']['ks']:.3f}"
        )
    blockers = [reason for result in results for reason in result["stop_reasons"]]
    if blockers:
        print("GATES FAILED - modeling must STOP:")
        for reason in blockers:
            print(f"    - {reason}")
        return 1
    print("ALL GATES PASS - bake-off may proceed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())