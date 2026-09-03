"""P1.5/P2.5 panel generation and Section 3 gate evaluation on real splits.

Usage::

    python -m task2.generate_reports --config config_task2.yaml

Writes diagnostics + feature-report panels and flags into the configured
``reports_dir`` (gitignored). Exit code 1 when any STOP-level flag fires
(Up share outside 35–65%, feature-label |ρ| > 0.40, perfect separation);
modeling must not start in that case.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from v2_arch.config import get_section, load_config
from v2_arch.load_data import combine_splits, load_split_frames
from v2_arch.pipeline import assemble_symbol_dataset
from v2_arch.visualize import plot_data_diagnostics, plot_feature_report


def _load_symbol_frame(cfg: dict, symbol: str) -> pd.DataFrame:
    data_cfg = get_section(cfg, "data")
    interval = str(data_cfg.get("interval", "1d"))
    frames = load_split_frames(data_cfg["split_dir"], dict(data_cfg["split_files"]), interval=interval)
    combined = combine_splits(frames)
    sub = combined[combined["symbol"] == symbol].reset_index(drop=True)
    if sub.empty:
        raise ValueError(f"no rows for symbol {symbol} in splits")
    return sub


def generate_all(config_path: str | Path) -> list[dict]:
    """Generate every panel + flags file; return per-symbol results with stop reasons."""
    cfg = load_config(config_path)
    data_cfg = get_section(cfg, "data")
    symbols = [str(s) for s in data_cfg["symbols"]]
    out_dir = Path(get_section(cfg, "paths")["reports_dir"])

    results: list[dict] = []
    for symbol in symbols:
        frame = _load_symbol_frame(cfg, symbol)
        diag = plot_data_diagnostics(frame, symbol, str(data_cfg.get("interval", "1d")), out_dir)
        ds = assemble_symbol_dataset(cfg, symbol)
        feat = plot_feature_report(
            ds["X_all"],
            pd.Series(ds["y_all"]),
            pd.Series(ds["labels_all"]),
            out_dir,
            symbol=symbol,
        )

        stop_reasons: list[str] = []
        if diag["up_share"]["status"] == "stop":
            stop_reasons.append(
                f"{symbol}: Up share {diag['up_share']['value']:.3%} outside 35–65% — audit target.py"
            )
        stop_reasons.extend(f"{symbol}: {reason}" for reason in feat["reasons"])
        results.append(
            {"symbol": symbol, "diagnostics": diag, "feature_report": feat, "stop_reasons": stop_reasons}
        )
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Task 2 P1.5/P2.5 report generator + leakage gates")
    parser.add_argument("--config", default=None, help="path to task2 YAML config")
    args = parser.parse_args(argv)
    config_path = args.config or str(Path(__file__).with_name("config_task2.yaml"))

    def ascii_only(text: str) -> str:
        return text.encode("ascii", "replace").decode("ascii")

    results = generate_all(config_path)
    for result in results:
        diag = result["diagnostics"]
        feat = result["feature_report"]
        print(f"[{result['symbol']}] rows={diag['n_rows']} sigma={diag['sigma_daily']['value']:.4%} "
              f"up_share={diag['up_share']['value']:.3%} big_moves={diag['big_moves_over_7pct']['count']} "
              f"max_abs_label_rho={feat['max_abs_label_rho']['value']:.3f} "
              f"worst_{feat['worst_holdout_drift']['split']}_drift={feat['worst_holdout_drift']['ks']:.3f}")

    blockers = [reason for result in results for reason in result["stop_reasons"]]
    if blockers:
        print("GATES FAILED - modeling must STOP:")
        for reason in blockers:
            print(f"    - {ascii_only(reason)}")
        return 1
    print("ALL GATES PASS - bake-off may proceed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
