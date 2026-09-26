"""Re-audit the delivered M2 sources on frozen v5.3 development origins."""

from __future__ import annotations

import argparse
import json
from datetime import date, time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

from src.task3.versions5.pipeline.peer_snapshot import read_development
from src.task3.versions5.pipeline.phase2 import daily_member_features
from src.task3.versions5.pipeline.source_audit_v52 import (
    _reconcile_5m,
    _schema_invariants,
    _session_facts,
)
from src.task3.versions5_3.pipeline.m0 import _publish_json, _sha256
from src.task3.versions5_3.pipeline.m1 import _load_context, _load_pinned


def audit(config_path: Path, *, publish_registry: bool = False) -> dict[str, Any]:
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    protocol_spec = config["protocol_config"]
    protocol_path = Path(protocol_spec["path"])
    if _sha256(protocol_path) != protocol_spec["sha256"]:
        raise ValueError("frozen M2 protocol config changed")
    protocol = yaml.safe_load(protocol_path.read_text(encoding="utf-8"))
    datasets, dates, _, loaded, scoring, _, _ = _load_context(config, protocol)
    daily_snapshot = _load_pinned(config["inputs"]["daily_snapshot_manifest"])
    peer_snapshot = _load_pinned(config["inputs"]["peer_snapshot_manifest"])
    prior_daily = _load_pinned(config["inputs"]["prior_daily_source_contract"])
    prior_peers = _load_pinned(config["inputs"]["prior_peer_source_contract"])
    if any(item["status"] != "PASS" for item in (daily_snapshot, peer_snapshot, prior_daily, prior_peers)):
        raise ValueError("source provenance manifest is not PASS")
    start = date.fromisoformat(protocol["periods"]["development_start"])
    end = date.fromisoformat(protocol["periods"]["development_end"])
    cutoff = time.fromisoformat(protocol["prediction"]["information_cutoff"])
    if dates[-1] >= date.fromisoformat(protocol["periods"]["final_test_start"]):
        raise ValueError("M2 source audit reached the final period")

    panel_spec = config["daily_panel"]
    daily_path = Path(panel_spec["path"])
    if _sha256(daily_path) != panel_spec["sha256"]:
        raise ValueError("daily development panel changed")
    if panel_spec["sha256"] != daily_snapshot["sources"]["peer_daily"]["development_sha256"]:
        raise ValueError("daily development panel differs from its snapshot")
    daily_start = date.fromisoformat(
        daily_snapshot["sources"]["peer_daily"]["development_bounds"]["start"]
    )
    if daily_start != date.fromisoformat(panel_spec["history_start"]):
        raise ValueError("daily history start differs from the pinned snapshot")
    daily_table = read_development(daily_path, start=daily_start, end=end, boundary=end)
    loaded.append(str(daily_path))
    panel = daily_table.to_pandas()
    if panel.duplicated(["symbol", "trade_date"]).any():
        raise ValueError("daily panel has duplicate symbol/date keys")
    if not np.isfinite(panel[["open", "high", "low", "close"]].to_numpy(float)).all():
        raise ValueError("daily panel has non-finite prices")
    if (panel[["open", "high", "low", "close"]].to_numpy(float) <= 0).any():
        raise ValueError("daily panel has nonpositive prices")
    daily_members = sorted(set(panel["symbol"]) - set(datasets))
    if not daily_members or prior_daily["candidates"]["DAILY_PEER_PANEL"]["verdict"] != "ELIGIBLE":
        raise ValueError("daily source has no eligible non-target members")
    daily_sources: dict[str, Any] = {}
    for symbol in daily_members:
        series = panel.loc[panel["symbol"] == symbol].sort_values("trade_date").set_index("trade_date")["close"]
        features = daily_member_features(series).reindex(dates)
        full = bool(np.isfinite(features.to_numpy(float)).all())
        daily_sources[symbol] = {
            "verdict": "ELIGIBLE" if full else "DATA_UNAVAILABLE",
            "feature_rows_required": len(dates),
            "feature_rows_finite": int(np.isfinite(features.to_numpy(float)).all(axis=1).sum()),
            "uses_previous_day_only": True,
        }
    if not all(item["verdict"] == "ELIGIBLE" for item in daily_sources.values()):
        raise ValueError("daily panel cannot support the frozen common population")

    peer_sources: dict[str, Any] = {}
    peer_root = Path(config["peer_snapshot_root"]) / "development"
    for key, source in sorted(peer_snapshot["sources"].items()):
        if not key.endswith("_1m"):
            continue
        symbol = key[:-3]
        one_path = peer_root / f"{symbol}_1m.parquet"
        five_path = peer_root / f"{symbol}_5m.parquet"
        five_source = peer_snapshot["sources"][f"{symbol}_5m"]
        if (_sha256(one_path) != source["development_sha256"]
                or _sha256(five_path) != five_source["development_sha256"]):
            raise ValueError(f"peer snapshot changed: {symbol}")
        if (source["source_sha256"] != prior_peers["candidates"][symbol]["source_1m_sha256"]):
            raise ValueError(f"peer source lineage changed: {symbol}")
        one = read_development(one_path, start=start, end=end, boundary=end)
        five = read_development(five_path, start=start, end=end, boundary=end)
        loaded.extend([str(one_path), str(five_path)])
        schema_one = _schema_invariants(one, symbol, "1m")
        schema_five = _schema_invariants(five, symbol, "5m")
        one_frame, five_frame = one.to_pandas(), five.to_pandas()
        facts = _session_facts(one_frame, dates, cutoff, protocol["data_quality"])
        passing = int((facts["pit_class"] == "OK").sum())
        reconciliation = _reconcile_5m(one_frame, five_frame)
        final_dates = bool(source["final_dates_complete"] and five_source["final_dates_complete"])
        eligible = (schema_one["passed"] and schema_five["passed"]
                    and reconciliation["passed"] and passing == len(dates) and final_dates)
        peer_sources[symbol] = {
            "verdict": "ELIGIBLE" if eligible else "DATA_UNAVAILABLE",
            "sessions_required": len(dates),
            "sessions_passing_pit": passing,
            "pit_class_counts": {str(k): int(v) for k, v in facts["pit_class"].value_counts().items()},
            "schema_1m_pass": bool(schema_one["passed"]),
            "schema_5m_pass": bool(schema_five["passed"]),
            "five_minute_reconciliation_pass": bool(reconciliation["passed"]),
            "final_dates_attested": final_dates,
            "development_1m_sha256": source["development_sha256"],
            "development_5m_sha256": five_source["development_sha256"],
            "source_1m_sha256": source["source_sha256"],
        }
        print(f"Audited {symbol}: {peer_sources[symbol]['verdict']} ({passing}/{len(dates)})", flush=True)

    eligible_peers = sorted(name for name, item in peer_sources.items() if item["verdict"] == "ELIGIBLE")
    if len(eligible_peers) < config["intraday"]["minimum_market_members"]:
        raise ValueError("fewer than the predeclared minimum market peers are eligible")
    if any("sealed" in Path(path).parts for path in loaded):
        raise ValueError("source audit loaded a sealed partition")
    result = {
        "manifest_id": "task3-v5.3-m2-source-contracts",
        "status": "PASS",
        "protocol_revision": config["protocol_revision"],
        "origin_target_pair_sha256": scoring["origin_target_pair_sha256"],
        "origin_dates_sha256": scoring["origin_dates_sha256"],
        "scoring_sessions": len(dates),
        "daily_panel_sha256": panel_spec["sha256"],
        "daily_final_computability": "PRIOR_CONTRACT_ELIGIBLE_WITH_PINNED_SOURCE_AND_SNAPSHOT",
        "daily_sources": daily_sources,
        "peer_sources": peer_sources,
        "eligible_market_peers": eligible_peers,
        "loaded_paths": loaded,
        "sealed_paths_loaded": [],
        "source_provenance_sha256": {
            name: item["sha256"] for name, item in config["inputs"].items()
            if name.endswith("snapshot_manifest") or name.startswith("prior_")
        },
    }
    if publish_registry:
        _publish_json(Path(config["source_contract_registry"]), result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--publish-registry", action="store_true")
    args = parser.parse_args()
    result = audit(args.config, publish_registry=args.publish_registry)
    print(json.dumps({"status": result["status"], "eligible_market_peers": result["eligible_market_peers"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
