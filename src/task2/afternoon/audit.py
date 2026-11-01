"""Produce reproducible development-only admission evidence before training.

Exit 0: audited inputs pass the registered admission gates.
Exit 2: evidence was written successfully, but training remains blocked.
Malformed data or existing output paths raise an error instead of overwriting.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import yaml

from .contract import ContractError, load_contract
from .data import KEY, afternoon_candidates, morning_bars, read_development
from .features import build_features, model_feature_columns
from .target import build_target

BAR_COLUMNS = [*KEY, "timestamp", "bar_end", "open", "high", "low", "close", "is_complete"]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_audit(config: str | Path, output: str | Path | None = None) -> dict:
    contract = load_contract(config)
    s = contract.settings
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output = Path(output) if output else contract.root / s["output_root"] / run_id
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite audit evidence: {output}")
    paths = {name: contract.input_path(name) for name in ("daily", "minute", "comparison")}
    daily = read_development(paths["daily"], contract, [*KEY, "close", "source"])
    minute = read_development(paths["minute"], contract, BAR_COLUMNS)
    comparison = read_development(paths["comparison"], contract, BAR_COLUMNS)
    morning = morning_bars(minute, contract)
    candidates = afternoon_candidates(minute, contract)
    comparison_candidates = afternoon_candidates(comparison, contract)
    features = build_features(daily[[*KEY, "close"]], minute, contract)
    if features.empty:
        raise ContractError("No eligible morning observations to audit")
    columns = model_feature_columns(features)
    features["all_features_finite"] = np.isfinite(features[columns].to_numpy(dtype=float)).all(axis=1)
    features["development_date_eligible"] = features.trade_date >= contract.date("development_start")

    joined = candidates.merge(comparison_candidates[[*KEY, "candidate_open"]], on=KEY,
                              how="inner", suffixes=("_1m", "_10m"), validate="one_to_one")
    if len(joined):
        joined["candidate_prices_match"] = np.isclose(joined.candidate_open_1m, joined.candidate_open_10m,
                                                       rtol=0, atol=1e-9)
    else:
        joined["candidate_prices_match"] = pd.Series(dtype=bool)

    # Quality reconciliation only; a last minute quote is not substituted for
    # an official close, and no classification labels are produced from it.
    local_clock = minute.timestamp.dt.tz_convert(s["timezone"]).dt.time
    closing = minute.loc[local_clock >= contract.clock("morning_end")].sort_values("timestamp").groupby(KEY).tail(1)
    closing = closing[[*KEY, "timestamp", "close"]].rename(columns={"close": "last_observed_quote"})
    closing = closing.merge(daily, on=KEY, how="inner", validate="one_to_one")
    closing["quote_matches_daily_close"] = np.isclose(closing.last_observed_quote.astype(float), closing.close.astype(float), rtol=0, atol=1e-9)

    labels_admitted = False
    label_path = contract.input_path("official_labels")
    verified_label_count = 0
    label_counts = {}
    if label_path:
        label_cols = pq.read_schema(label_path).names
        labels = read_development(label_path, contract, label_cols)
        build_target(labels)
        verified_label_count = len(labels)
        label_counts = labels.groupby("symbol").size().to_dict()
        # Every feature candidate must have a verified target; admitting a
        # convenient subset would silently change the evaluated population.
        eligible = features.loc[features.development_date_eligible & features.minimum_morning_bars_met & features.all_features_finite, KEY]
        check = eligible.merge(labels[KEY], on=KEY, how="left", indicator=True, validate="one_to_one")
        labels_admitted = len(check) > 0 and check._merge.eq("both").all()

    blockers = contract.blockers(official_labels_admitted=labels_admitted)
    coverage = []
    for symbol in s["symbols"]:
        m = minute.loc[minute.symbol == symbol]
        f = features.loc[features.symbol == symbol]
        c = candidates.loc[candidates.symbol == symbol]
        cross = joined.loc[joined.symbol == symbol]
        close_check = closing.loc[closing.symbol == symbol]
        ready = f.development_date_eligible & f.minimum_morning_bars_met & f.all_features_finite
        record = {
            "symbol": symbol, "audit_minute_rows": len(m), "audit_days": int(m.trade_date.nunique()),
            "first_audit_date": str(m.trade_date.min().date()) if len(m) else None,
            "last_audit_date": str(m.trade_date.max().date()) if len(m) else None,
            "morning_days": len(f), "morning_bars_median": float(f.morning_observed_bars.median()) if len(f) else None,
            "provisional_feature_complete_development_days": int(ready.sum()),
            "opening_window_candidate_days": len(c),
            "candidate_in_random_window_days": int(c.candidate_starts_within_random_window.sum()),
            "comparison_overlap_days": len(cross),
            "candidate_price_disagreement_days": int((~cross.candidate_prices_match).sum()),
            "daily_close_comparison_days": len(close_check),
            "last_quote_disagrees_with_daily_close_days": int((~close_check.quote_matches_daily_close).sum()),
            "verified_afternoon_label_days": int(label_counts.get(symbol, 0)),
        }
        if m.empty or not ready.any():
            blockers.append(f"NO_USABLE_DEVELOPMENT_FEATURE_ROWS_{symbol}")
        coverage.append(record)

    input_evidence = {}
    for name, path in paths.items():
        parquet = pq.ParquetFile(path)
        input_evidence[name] = {"path": str(path), "sha256": sha256(path),
                                "total_rows_metadata_only": parquet.metadata.num_rows,
                                "columns": parquet.schema_arrow.names}
    manifests = {}
    for name in ("minute_manifest", "comparison_manifest"):
        path = contract.input_path(name)
        manifests[name] = {"path": str(path), "sha256": sha256(path),
                           "warnings": json.loads(path.read_text(encoding="utf-8")).get("warnings", [])}
    report = {
        "run_id": run_id, "status": "BLOCKED_FOR_TRAINING" if blockers else "ADMITTED_FOR_REGISTERED_EXPERIMENTS",
        "task": "Task 2 afternoon", "target": "official raw close > actual raw afternoon open; ties=Not Up",
        "prediction_deadline_exclusive": s["prediction_deadline_exclusive"],
        "primary_metric": s["evaluation"]["primary_metric"],
        "goal_per_symbol_exclusive": s["evaluation"]["accuracy_goal_exclusive"],
        "audit_start": s["audit_start"], "development_start": s["development_start"],
        "protected_start": s["protected_start"], "protected_price_rows_analyzed": 0,
        "split_registered": s["evaluation"]["protocol_registered"], "model_trained": False, "test_evaluated": False,
        "classification_metrics": None, "blocking_reasons": blockers, "coverage": coverage,
        "feature_columns": columns, "feature_status": "PROVISIONAL_UNLABELED",
        "candidate_prices_are_official_open": False,
        "inputs": input_evidence, "source_manifests": manifests,
        "config_sha256": sha256(Path(config)), "output": str(output.resolve()),
        "label_input_rows": verified_label_count,
        "runtime": {"python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__},
        "module_sha256": {p.name: sha256(p) for p in Path(__file__).parent.glob("*.py")},
    }
    output.mkdir(parents=True, exist_ok=False)
    (output / "audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    pd.DataFrame(coverage).to_csv(output / "coverage.csv", index=False)
    features.to_parquet(output / "provisional_unlabeled_features.parquet", index=False)
    candidates.to_csv(output / "opening_candidates_NOT_LABELS.csv", index=False)
    joined.to_csv(output / "cross_source_candidates_NOT_LABELS.csv", index=False)
    closing.to_csv(output / "daily_close_reconciliation.csv", index=False)
    (output / "config_snapshot.yaml").write_text(yaml.safe_dump(s, allow_unicode=True, sort_keys=False), encoding="utf-8")
    artifacts = {p.name: sha256(p) for p in output.iterdir() if p.is_file()}
    (output / "checksums.json").write_text(json.dumps(artifacts, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--output")
    args = parser.parse_args()
    report = run_audit(args.config, args.output)
    print(json.dumps({key: report[key] for key in ("status", "output", "coverage", "blocking_reasons")}, ensure_ascii=False, indent=2))
    return 2 if report["blocking_reasons"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
