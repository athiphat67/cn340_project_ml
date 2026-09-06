"""Champion selection (protocol 9.1) and the immutable freeze record (11.4).

Selection reads the row-level score artifacts that ``develop`` already wrote.
It refits nothing, rescores nothing and never re-opens OOF: protocol 9 is a
ranking over evidence that is already immutable, so the only thing this module
adds is the decision itself.

Everything here fails closed. A missing config, an artifact whose bytes no
longer match the digest the ledger recorded, a quarantined run without a
disposition, or an existing freeze record all stop the run rather than produce
a champion that cannot be traced back to its evidence.

``freeze_record.yaml`` is the gate that opens ``confirm-predict`` (records
README). Writing it is a one-way door: once it exists, protocol 1.7/3.9 forbid
changing the champion, features, hyperparameters, thresholds or the selection
rule in response to anything seen later.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Mapping, Sequence

from ..contracts import sha256_file
from ..errors import ContractError
from ..evaluate import inference
from ..evaluate import models as candidate_module
from ..io import writers
from . import ledger
from . import manifest as manifest_module

#: Baselines are comparators, never champions (protocol 9.1). Only the
#: candidate ladder can be selected; ``C00`` is the registered fallback.
SELECTABLE_CONFIGS: tuple[str, ...] = tuple(sorted(candidate_module.CANDIDATE_REGISTRY))
FALLBACK_CONFIG = "C00"

#: Configs a symbol may skip and still count as complete (protocol 11.2).
#: ADVANC never runs the KBANK-only FS2 pair.
NOT_APPLICABLE_BY_SYMBOL: Mapping[str, frozenset[str]] = {
    "ADVANC": frozenset({"C09", "C10"}),
    "KBANK": frozenset(),
}

RECORD_VERSION = "task3-v3-freeze-1"
OOF_ROWS = 510


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read one governance ledger; a malformed line stops the run."""
    if not path.exists():
        raise ContractError(
            "governance ledger is missing",
            first_bad_key=str(path),
            expected="an existing append-only ledger",
            actual="missing",
        )
    records: list[dict[str, Any]] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError as error:
            raise ContractError(
                "ledger line is not valid JSON",
                first_bad_key=[str(path), number],
                expected="one JSON object per line",
                actual=str(error),
            ) from error
    return records


def assert_quarantines_disposed(incidents: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Every quarantined RUN_ID needs a disposition that names it (protocol 10.3).

    ADVANC's strongest candidates sit inside the quarantined batch, so a
    selection that skipped this check would silently promote a run the
    governance record still held back.
    """
    quarantined: set[str] = set()
    disposed: set[str] = set()
    for record in incidents:
        impact = dict(record.get("impact") or {})
        if str(impact.get("governance_eligibility", "")).startswith("QUARANTINED"):
            run_id = record.get("run_id")
            if run_id:
                quarantined.add(str(run_id))
        for run_id in record.get("supersedes_interim_disposition_for") or ():
            disposed.add(str(run_id))
    outstanding = sorted(quarantined - disposed)
    if outstanding:
        raise ContractError(
            "a quarantined run has no final disposition",
            first_bad_key=outstanding[0],
            expected="every QUARANTINED run_id named by a disposition record",
            actual=outstanding,
        )
    return {
        "quarantined_runs": sorted(quarantined),
        "disposed_runs": sorted(quarantined & disposed),
        "status": "ALL_DISPOSED" if quarantined else "NONE_RECORDED",
    }


def verify_run_artifacts(
    artifacts_root: Path, run_id: str, artifact_hashes: Mapping[str, str]
) -> None:
    """Re-hash a run's artifacts against the digests its ledger outcome holds."""
    run_dir = artifacts_root / run_id
    for name, expected in sorted(artifact_hashes.items()):
        path = run_dir / name
        if not path.exists():
            raise ContractError(
                "ledgered artifact is missing from disk",
                first_bad_key=[run_id, name],
                expected=str(expected),
                actual="missing",
            )
        actual = writers.verify_artifact(path)
        if actual != str(expected):
            raise ContractError(
                "ledgered artifact no longer matches its recorded digest",
                first_bad_key=[run_id, name],
                expected=str(expected),
                actual=actual,
            )


def candidate_results(
    ledger_records: Sequence[Mapping[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Collect the selectable outcome of every ``(symbol, config, variant)``."""
    by_symbol: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in ledger_records:
        if str(record.get("record_type")) != "OUTCOME":
            continue
        config_id = str(record.get("config_id"))
        if config_id not in SELECTABLE_CONFIGS:
            continue
        if str(record.get("status")) == "INVALID":
            continue
        # Negative controls share the champion's config_id on purpose -- they
        # are the same specification with a broken target -- so the run role,
        # not the config, is what keeps them out of selection (protocol 10.2).
        if str(record.get("run_role", ledger.RUN_ROLE_CANDIDATE)) != ledger.RUN_ROLE_CANDIDATE:
            continue
        metrics = dict(record.get("metrics") or {})
        by_symbol[str(record.get("symbol"))].append(
            {
                "config_id": config_id,
                "model_variant": str(record.get("model_variant")),
                "status": str(record.get("status")),
                "rmse_raw": float(metrics["rmse_raw"]),
                "r2_os": float(metrics["r2_os"]),
                "run_id": str(record.get("run_id")),
                "access_seq": int(record.get("access_seq")),
                "artifact_hashes": dict(record.get("artifact_hashes") or {}),
                "row_counts": dict(record.get("row_counts") or {}),
            }
        )
    return dict(by_symbol)


def assert_ladder_complete(symbol: str, results: Sequence[Mapping[str, Any]]) -> None:
    """Refuse to select while a registered config for this symbol is unrun."""
    skipped = NOT_APPLICABLE_BY_SYMBOL.get(symbol, frozenset())
    expected = set(SELECTABLE_CONFIGS) - set(skipped)
    missing = sorted(expected - {str(row["config_id"]) for row in results})
    if missing:
        raise ContractError(
            "the applicable candidate registry has not been run to completion",
            first_bad_key=[symbol, missing[0]],
            expected=sorted(expected),
            actual=missing,
        )


def assert_oof_rows(symbol: str, results: Sequence[Mapping[str, Any]]) -> None:
    """Every selectable outcome must carry the registered 510 OOF rows."""
    for row in results:
        counts = dict(row.get("row_counts") or {})
        if int(counts.get("row_scores", -1)) != OOF_ROWS:
            raise ContractError(
                "a selectable outcome does not carry the registered OOF row count",
                first_bad_key=[symbol, row["config_id"], row["model_variant"]],
                expected=OOF_ROWS,
                actual=counts.get("row_scores"),
            )


def select(symbol: str, results: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Apply the protocol 9.1 ranking and return the decision with its evidence."""
    assert_ladder_complete(symbol, results)
    assert_oof_rows(symbol, results)
    ranked = sorted(results, key=lambda row: (float(row["rmse_raw"]), str(row["config_id"])))
    eligible = [row for row in ranked if str(row["status"]) == "DEV_ELIGIBLE"]
    chosen = inference.select_champion(results)
    if str(chosen.get("status")) == "FALLBACK_NO_ELIGIBLE_CANDIDATE":
        return {
            "symbol": symbol,
            "outcome": "FALLBACK_B0_RW",
            "config_id": FALLBACK_CONFIG,
            "algorithm": "B0_RW",
            "rule": "protocol 9.1: no candidate met all four conditions, so B0_RW is frozen",
            "n_eligible": 0,
            "ranking": ranked,
        }
    runner_up = next(
        (
            row
            for row in eligible
            if (str(row["config_id"]), str(row["model_variant"]))
            != (str(chosen["config_id"]), str(chosen["model_variant"]))
        ),
        None,
    )
    margin = (
        None
        if runner_up is None
        else float(runner_up["rmse_raw"]) - float(chosen["rmse_raw"])
    )
    return {
        "symbol": symbol,
        "outcome": "DEV_CHAMPION",
        "config_id": str(chosen["config_id"]),
        "model_variant": str(chosen["model_variant"]),
        "rmse_raw": float(chosen["rmse_raw"]),
        "r2_os": float(chosen["r2_os"]),
        "run_id": str(chosen["run_id"]),
        "access_seq": int(chosen["access_seq"]),
        "rule": "protocol 9.1: lowest RMSE_raw among DEV_ELIGIBLE candidates",
        "n_eligible": len(eligible),
        "margin_over_runner_up": margin,
        "runner_up": (
            None
            if runner_up is None
            else {
                "config_id": str(runner_up["config_id"]),
                "model_variant": str(runner_up["model_variant"]),
                "rmse_raw": float(runner_up["rmse_raw"]),
            }
        ),
        "tie_break_used": margin is not None and margin <= inference.TIE_TOLERANCE,
        "ranking": ranked,
    }


def _run_manifest(artifacts_root: Path, run_id: str) -> dict[str, Any]:
    path = artifacts_root / run_id / "run_manifest.json"
    writers.verify_artifact(path)
    return json.loads(path.read_text(encoding="utf-8"))


def _champion_pin(
    artifacts_root: Path, decision: Mapping[str, Any], metrics_name: str
) -> dict[str, Any]:
    """Pin everything protocol 11.4 requires for one symbol's champion."""
    run_id = str(decision["run_id"])
    document = _run_manifest(artifacts_root, run_id)
    resolved = dict(document.get("resolved_params") or {})
    specification = dict(resolved.get("specification") or {})
    hashes = dict(document.get("hashes") or {})
    features = list(specification.get("features") or ())
    return {
        "specification": {
            "symbol": decision["symbol"],
            "config_id": specification.get("config_id"),
            "model_variant": specification.get("model_variant"),
            "feature_set": specification.get("feature_set"),
            "algorithm": specification.get("algorithm"),
            "target": specification.get("target"),
            "standardize": specification.get("standardize"),
            "features": features,
            "n_features": len(features),
        },
        "resolved_parameters": dict(specification.get("parameters") or {}),
        "training_history_rule": {
            "model_variant": specification.get("model_variant"),
            "meaning": (
                "A adds the eligible S0_SILVER_TRAIN history to S1_GOLD_DEV; "
                "B trains on the official-only S1_GOLD_DEV rows"
            ),
        },
        "fallback": {
            "config_id": FALLBACK_CONFIG,
            "algorithm": "B0_RW",
            "applies_when": (
                "protocol 9.4 returns INCONCLUSIVE, NOT_SUPPORTED or INVALID on S2_SEALED"
            ),
        },
        "development_evidence": {
            "run_id": run_id,
            "access_seq": decision["access_seq"],
            "evaluation_window": "S1_GOLD_DEV_OOF",
            "oof_rows": OOF_ROWS,
            "rmse_raw": decision["rmse_raw"],
            "r2_os": decision["r2_os"],
            "score_artifact": metrics_name,
            "score_artifact_sha256": writers.read_sidecar(
                artifacts_root / run_id / metrics_name
            ),
            "run_manifest_sha256": writers.read_sidecar(
                artifacts_root / run_id / "run_manifest.json"
            ),
            "parent_audit_run_id": document.get("parent_run_id"),
            "build_run_id": resolved.get("build_run_id"),
            "sample_sha256": resolved.get("sample_sha256"),
        },
        "hashes": {
            "code": hashes.get("code"),
            "environment": hashes.get("environment"),
            "inputs": dict(hashes.get("inputs") or {}),
            "registries": dict(hashes.get("registries") or {}),
        },
        "seeds": dict(document.get("seeds") or {}),
        "selection": {
            key: decision[key]
            for key in (
                "outcome",
                "rule",
                "n_eligible",
                "margin_over_runner_up",
                "runner_up",
                "tie_break_used",
            )
        },
    }


def build_record(
    *,
    root: Path,
    artifacts_root: Path,
    ledger_path: Path,
    incident_path: Path,
    config_sha256: str,
    environment_lock: Mapping[str, str],
    code_commit: str,
    actor: str,
    approval: str,
    created_at: str | None = None,
) -> dict[str, Any]:
    """Assemble the immutable freeze record covering every symbol."""
    ledger_records = load_jsonl(ledger_path)
    incidents = load_jsonl(incident_path)
    quarantine = assert_quarantines_disposed(incidents)

    by_symbol = candidate_results(ledger_records)
    if not by_symbol:
        raise ContractError(
            "no selectable candidate outcome is present in the validation ledger",
            first_bad_key=str(ledger_path),
            expected="at least one C05-C19 OUTCOME record",
            actual=0,
        )

    champions: dict[str, Any] = {}
    selection_log: dict[str, Any] = {}
    for symbol in sorted(by_symbol):
        results = by_symbol[symbol]
        decision = select(symbol, results)
        selection_log[symbol] = {
            "outcome": decision["outcome"],
            "n_candidates": len(results),
            "n_eligible": decision["n_eligible"],
            "ranking": [
                {
                    "config_id": row["config_id"],
                    "model_variant": row["model_variant"],
                    "status": row["status"],
                    "rmse_raw": row["rmse_raw"],
                    "r2_os": row["r2_os"],
                    "run_id": row["run_id"],
                }
                for row in decision["ranking"]
            ],
        }
        if decision["outcome"] != "DEV_CHAMPION":
            champions[symbol] = {
                "outcome": decision["outcome"],
                "config_id": FALLBACK_CONFIG,
                "algorithm": "B0_RW",
                "selection": {"rule": decision["rule"], "n_eligible": 0},
            }
            continue
        chosen = next(
            row
            for row in results
            if row["config_id"] == decision["config_id"]
            and row["model_variant"] == decision["model_variant"]
        )
        verify_run_artifacts(artifacts_root, chosen["run_id"], chosen["artifact_hashes"])
        metrics_name = (
            f"metrics_{symbol}_{decision['config_id']}_{decision['model_variant']}.json"
        )
        champions[symbol] = _champion_pin(artifacts_root, decision, metrics_name)

    return {
        "record_version": RECORD_VERSION,
        "protocol_version": "task3-v3",
        "created_at": created_at or manifest_module.utc_now(),
        "actor": actor,
        "owner_approval": approval,
        "champions": champions,
        "selection_log": selection_log,
        "governance": {
            "config_sha256": config_sha256,
            "code_commit": code_commit,
            "environment_lock": dict(environment_lock),
            # The ledgers are append-only and grow with every governed run, so
            # they carry no sidecar; the head digest is taken from the bytes.
            "ledger_head": {
                "path": str(ledger_path.relative_to(root)),
                "sha256": sha256_file(ledger_path),
                "n_records": len(ledger_records),
                "last_access_seq": max(
                    int(record.get("access_seq", 0)) for record in ledger_records
                ),
            },
            "incident_ledger": {
                "path": str(incident_path.relative_to(root)),
                "sha256": sha256_file(incident_path),
                "n_records": len(incidents),
                "quarantine": quarantine,
            },
        },
        "seal": {
            "s2_visibility_at_freeze": "SEALED_NEVER_OPENED",
            "next_step": (
                "confirm-predict (protocol 6.10): fit R2, write and hash all 242 "
                "predictions, and only then open the S2_SEALED labels"
            ),
        },
        "immutability": (
            "protocol 1.7/3.9: once this record exists the champion, features, "
            "hyperparameters, thresholds and selection rule may not change in "
            "response to anything observed later"
        ),
    }


def write_record(path: Path, record: Mapping[str, Any]) -> writers.WriteResult:
    """Write ``freeze_record.yaml`` once; an existing record is never replaced."""
    import yaml

    if path.exists():
        raise ContractError(
            "the champion freeze record already exists and is immutable",
            first_bad_key=str(path),
            expected="no freeze record before the freeze",
            actual="present",
        )
    text = yaml.safe_dump(
        json.loads(json.dumps(record)), sort_keys=True, allow_unicode=True, width=100
    )
    return writers.write_text(path, text)
