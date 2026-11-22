"""Read-only source eligibility and training-prefix signal/quality diagnostics."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from ..preopen_cnn.data import sha256
from ..preopen_cnn.evaluate import chronological_splits
from ..preopen_cnn.features import window_positions
from ..preopen_v3.evaluate import metrics


def context_readiness(config):
    records = []
    for item in config["context_evidence"]:
        path = Path(item["manifest"])
        record = {"name": item["name"], "manifest": str(path), "exists": path.is_file(),
                  "admitted_to_stage1": False,
                  "reason": "Metadata audit only; source/timing approval and historical publication proof required"}
        if path.is_file():
            document = json.loads(path.read_text(encoding="utf-8"))
            record.update(sha256=sha256(path), status=document.get("status"),
                          timestamp_semantics=document.get("output", {}).get("timestamp_semantics"),
                          publication_time_verified=item["publication_time_verified"])
        records.append(record)
    return {"external_prices_read": False, "records": records,
            "not_present_in_registered_inputs": ["verified_pre0830_US_market", "verified_pre0830_FX", "verified_point_in_time_corporate_actions"],
            "conclusion": "No external feature is admitted in stage1; no download, credentials or service mutation"}


def pack_quality(pack, config):
    positions = np.unique(window_positions(pack, np.arange(len(pack)), max(config["lookbacks"])))
    values = pack.observations[positions]
    quality = {"eligible_labels": len(pack), "start": str(pack.target_dates[0].date()),
               "end": str(pack.target_dates[-1].date()), "unique_input_sessions": len(positions),
               "missing_fraction": {name: float(np.isnan(values[:, i]).mean()) for i, name in enumerate(pack.columns)},
               "distinct_finite_values": {name: int(len(np.unique(values[np.isfinite(values[:, i]), i])))
                                          for i, name in enumerate(pack.columns)}}
    training, _ = next(chronological_splits(np.arange(len(pack)), config, inner=False))
    train_values = pack.observations[pack.ends[training]]
    scenario = train_values[:, pack.columns.index("empirical_odd_probability60")]
    finite = np.isfinite(scenario)
    diagnostics = {
        "scope": "Earliest outer training prefix only; descriptive, not a feature-selection or protocol-change rule",
        "labels": len(training), "last_target_date": str(pack.target_dates[training[-1]].date()),
        "odd_share": float(pack.y[training].mean()),
        "scenario_rows": int(finite.sum()),
        "scenario_metrics": metrics(pack.y[training][finite], scenario[finite], config["threshold"]) if finite.any() else None,
        "previous_close_min": float(pack.frame.previous_close.iloc[pack.ends[training]].min()),
        "previous_close_max": float(pack.frame.previous_close.iloc[pack.ends[training]].max()),
        "tick_size_counts": {str(v): int((train_values[:, pack.columns.index("tick_size_baht")] == v).sum())
                             for v in np.unique(train_values[:, pack.columns.index("tick_size_baht")]) if np.isfinite(v)},
    }
    return quality, diagnostics
