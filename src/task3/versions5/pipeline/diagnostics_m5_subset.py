"""Diagnostic-only: the full nested M5 Ridge procedure on the five-feature subsets.

REPORT_ONLY. Doc 21's forward/backward search found a five-feature minimum under the
unshrunk alpha=1 anchor. This asks whether that gap survives the procedure actually
frozen -- nested alpha/lambda selection -- on the same 741 development rows. It reuses
the M6 nested-variation runner unchanged and never reads the final test.

Harness equality: the eleven-feature cell must reproduce the accepted M5 metrics
exactly, otherwise the run aborts.
"""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import yaml

from .dataquality import code_digests
from .peer_snapshot import write_json
from .phase4_v52 import _build_matrices
from .phase5_v52 import _gate, _metrics
from .phase6_v52 import B0, PINNED, _pinned_predictions, _run_nested_variations, compare_procedures
from .v52_runner import Context

# Forward and backward agree at n=5 on both symbols
# (artifacts/task3/v5_2/diag-selection-20260912/results.json).
TOP5 = {
    "KBANK": ["return_5d", "open_to_cutoff_return", "opening30_return",
              "last30m_return", "cutoff_position_in_session_range"],
    "ADVANC": ["overnight_gap", "open_to_cutoff_return", "opening30_return",
               "last30m_return", "cutoff_position_in_session_range"],
}


def run(output_dir: Path, config_path: Path) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(output_dir)
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    context = Context(Path(config["base_config"]))
    matrices, _, _, loaded = _build_matrices(context, config)
    pinned = _pinned_predictions(config)
    full = [*config["features"]["f0"], *config["features"]["f1"]]
    reference = json.loads(Path(config["m5_reference"]["metrics"]).read_text())
    gates = config["outer"]["gates"]
    output_dir.mkdir(parents=True)

    results: dict[str, Any] = {
        "role": "REPORT_ONLY_DIAGNOSTIC",
        "procedure": "nested M5_RIDGE (alpha x lambda), M6 runner, config " + str(config_path),
        "final_test_status": "NOT_READ_BY_THIS_RUN",
        "code_digests": code_digests(),
        "loaded_paths": loaded,
        "per_symbol": {},
    }
    selections_out, fits = [], 0
    for symbol in context.symbols:
        if not set(TOP5[symbol]) <= set(full):
            raise ValueError(f"{symbol}: subset outside the frozen pool")
        cfg = copy.deepcopy(config)
        cfg["target_variants"] = []
        cfg["feature_ablations"] = {
            "FULL11": [],
            "TOP5": [name for name in full if name not in TOP5[symbol]],
        }
        cfg["budget"]["nested_variants"] = 2
        one = SimpleNamespace(symbols=[symbol], folds=context.folds)
        outer, _, selections, _, fit_count, failures = _run_nested_variations(one, matrices, cfg)
        if failures:
            raise RuntimeError(f"{symbol}: technical failures {failures}")
        fits += fit_count
        selections_out.extend(selections)

        pinned_symbol = pinned.loc[pinned.symbol == symbol]
        b0 = _metrics(pinned_symbol.loc[pinned_symbol.variation == B0], "outer_fold")
        m5 = _metrics(pinned_symbol.loc[pinned_symbol.variation == PINNED], "outer_fold")
        full11 = _metrics(outer.loc[outer.variation == "FULL11"], "outer_fold")
        top5 = _metrics(outer.loc[outer.variation == "TOP5"], "outer_fold")
        if full11 != reference[symbol]["M5_RIDGE"] or b0 != reference[symbol][B0]:
            raise AssertionError(f"{symbol}: FULL11 does not reproduce accepted M5 metrics")
        if top5["aggregate"]["rows"] != 741:
            raise AssertionError(f"{symbol}: expected 741 rows")
        results["per_symbol"][symbol] = {
            "top5_features": TOP5[symbol],
            "b0": b0["aggregate"],
            "full11_m5": {"metrics": full11, "b0_gate": _gate(full11, b0, gates)},
            "top5_m5": {"metrics": top5, "b0_gate": _gate(top5, b0, gates)},
            "top5_vs_full11": compare_procedures(top5, m5),
            "selected": [
                {"variation": row["variation"], "outer_fold": row["outer_fold"],
                 "outcome": row["outcome"], "alpha": (row.get("setting") or {}).get("alpha"),
                 "lambda": row.get("lambda")}
                for row in selections
            ],
        }
        print(f"Finished {symbol}", flush=True)
    results["fit_count"] = fits
    write_json(output_dir / "results.json", results)
    write_json(output_dir / "selection_records.json", selections_out)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path,
                        default=Path("src/task3/versions5/configs/phase6_v52.yaml"))
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    results = run(args.output_dir, args.config)
    print(json.dumps({
        symbol: {
            "b0_rmse": node["b0"]["rmse"],
            "full11": node["full11_m5"]["b0_gate"],
            "top5": node["top5_m5"]["b0_gate"],
            "top5_vs_full11": node["top5_vs_full11"],
            "selected": node["selected"],
        }
        for symbol, node in results["per_symbol"].items()
    }, indent=2))


if __name__ == "__main__":
    main()
