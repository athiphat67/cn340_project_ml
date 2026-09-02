"""Stage ``develop`` — one governed M9 candidate validation run.

The stage consumes a passed ``audit`` run, resolves its ``build`` ancestor, and
runs exactly one ``(symbol, config_id, model_variant)`` tuple.  The validation
ledger is appended before OOF work; labels are joined only after all 510
predictions and the M9 leakage gates exist.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from .. import paths as pipeline_paths
from .. import runtime as runtime_module
from ..config import load_frozen_config
from ..contracts import load_json, sha256_canonical
from ..errors import ContractError
from ..evaluate import inference, metrics, models, runner, slices
from ..gates import controls, leakage, report as gate_report_module
from ..govern import ledger, manifest as manifest_module
from ..io import writers
from ..schemas import PREDICTION_FRAME, SAMPLE_FRAME, SCORE_FRAME
from ..seal import SEAL_BOUNDARY
from ..seeds import seed_record
from .build import registry_handles

STAGE = "develop"
PARENT_STAGE = "audit"
MODEL_STAGE = "develop"
BOOTSTRAP_BLOCK_ID = "OOF"
BOOTSTRAP_STAGE = "bootstrap"
BOOTSTRAP_CONFIG_ID = "PAIRED_INFERENCE"
LEDGER_NAME = "validation_ledger.jsonl"


def _verified_document(path: Path) -> dict[str, Any]:
    writers.verify_artifact(path)
    return load_json(path)


def _parents(
    artifacts_root: Path,
    parent_run_id: str,
    *,
    symbol: str,
    config_sha256: str,
) -> tuple[dict[str, Any], dict[str, Any], pipeline_paths.RunPaths, str]:
    """Verify the audit/build lineage and return the build sample digest."""
    _, stage, _ = pipeline_paths.parse_run_id(parent_run_id)
    if stage != PARENT_STAGE:
        raise ContractError(
            "develop consumes a passed audit run",
            first_bad_key="--parent-run-id",
            expected=PARENT_STAGE,
            actual=stage,
        )
    audit_paths = pipeline_paths.run_paths(artifacts_root, parent_run_id)
    audit_manifest = _verified_document(audit_paths.manifest)
    audit_report = _verified_document(audit_paths.gate_report)
    if (
        audit_report.get("verdict") != "PASS"
        or dict(audit_report.get("phase5_exit") or {}).get("status") != "PASS"
        or bool(audit_report.get("metrics_opened"))
    ):
        raise ContractError(
            "develop requires a passed pre-metric Phase 5 audit",
            first_bad_key=parent_run_id,
            expected={"verdict": "PASS", "phase5_exit": "PASS", "metrics_opened": False},
            actual={
                "verdict": audit_report.get("verdict"),
                "phase5_exit": dict(audit_report.get("phase5_exit") or {}).get("status"),
                "metrics_opened": audit_report.get("metrics_opened"),
            },
        )
    if str(dict(audit_manifest.get("config") or {}).get("sha256")) != config_sha256:
        raise ContractError(
            "audit and develop use different frozen configurations",
            first_bad_key="config.sha256",
            expected=config_sha256,
            actual=dict(audit_manifest.get("config") or {}).get("sha256"),
        )
    if symbol not in tuple(str(value) for value in audit_manifest.get("symbols") or ()):
        raise ContractError(
            "symbol is outside the audited run",
            first_bad_key=symbol,
            expected=list(audit_manifest.get("symbols") or ()),
            actual=symbol,
        )
    build_run_id = str(audit_manifest.get("parent_run_id") or "")
    _, build_stage, _ = pipeline_paths.parse_run_id(build_run_id)
    if build_stage != "build":
        raise ContractError(
            "audit manifest has no build ancestor",
            first_bad_key="audit.parent_run_id",
            expected="build",
            actual=build_stage,
        )
    build_paths = pipeline_paths.run_paths(artifacts_root, build_run_id)
    build_manifest = _verified_document(build_paths.manifest)
    sample_path = build_paths.sample(symbol)
    sample_sha256 = writers.verify_artifact(sample_path)
    recorded = dict(build_manifest.get("artifacts") or {}).get(sample_path.name)
    if recorded != sample_sha256:
        raise ContractError(
            "build manifest does not pin the sample consumed by develop",
            first_bad_key=sample_path.name,
            expected=recorded,
            actual=sample_sha256,
        )
    return audit_manifest, audit_report, build_paths, sample_sha256


def _environment(
    fingerprint: runtime_module.RuntimeFingerprint | None,
) -> tuple[dict[str, Any], str]:
    observed = fingerprint or runtime_module.fingerprint()
    document = observed.as_dict()
    document["env_sha256"] = observed.env_sha256
    return document, observed.env_sha256


def run(
    config_path: Path | str,
    *,
    parent_run_id: str,
    symbol: str,
    config_id: str,
    model_variant: str,
    actor: str,
    reason: str,
    run_id: str | None = None,
    root: Path | None = None,
    artifacts_root: Path | None = None,
    fingerprint: runtime_module.RuntimeFingerprint | None = None,
    bootstrap_replications: int = inference.DEFAULT_REPLICATIONS,
) -> dict[str, Any]:
    """Run one pre-registered candidate through governed OOF development."""
    started_at = manifest_module.utc_now()
    root = Path(root) if root is not None else pipeline_paths.repo_root()
    config = load_frozen_config(Path(config_path))
    if not actor.strip() or not reason.strip():
        raise ContractError(
            "develop ledger access needs an actor and reason",
            first_bad_key="--actor" if not actor.strip() else "--reason",
            expected="non-empty text",
            actual="empty",
        )
    symbol = str(symbol).upper()
    config_id = str(config_id).upper()
    variant = str(model_variant).upper()
    if symbol not in config.symbols:
        raise ContractError(
            "develop symbol is outside the frozen config",
            first_bad_key=symbol,
            expected=list(config.symbols),
            actual=symbol,
        )

    verified = config.verify_pins(root=root, require_pinned=True)
    handles = registry_handles(config, root)
    split_registry = handles["split"]
    split_registry.verify_inputs(root=root)
    fold_section = split_registry.require_folds()
    specification = models.specification(
        config_id, variant, symbol=symbol, feature_registry=handles["feature"]
    )
    if config_id not in models.CANDIDATE_REGISTRY:
        raise ContractError(
            "stage develop accepts candidate configurations C05-C19",
            first_bad_key=config_id,
            expected=list(models.CANDIDATE_REGISTRY),
            actual=config_id,
        )
    models.assert_runnable(specification)
    specification_hash = models.specification_sha256(
        config_id, variant, symbol=symbol, feature_registry=handles["feature"]
    )

    code_hash = manifest_module.code_sha256(Path(__file__).resolve().parent.parent)
    run_id = run_id or pipeline_paths.make_run_id(STAGE, code_hash)
    _, run_stage, _ = pipeline_paths.parse_run_id(run_id)
    if run_stage != STAGE:
        raise ContractError(
            "run id belongs to a different stage",
            run_id=run_id,
            first_bad_key="run_id",
            expected=STAGE,
            actual=run_stage,
        )
    artifacts_root = Path(artifacts_root) if artifacts_root else pipeline_paths.artifact_root(root)
    audit_manifest, audit_report, build_paths, sample_sha256 = _parents(
        artifacts_root,
        parent_run_id,
        symbol=symbol,
        config_sha256=config.config_sha256,
    )
    environment, environment_hash = _environment(fingerprint)
    registry_hashes = {
        "split": split_registry.sha256,
        "fold": config.registries["fold"].sha256,
        "feature": handles["feature"].sha256,
        "session_schedule": handles["schedule_sha256"],
        "completeness": handles["completeness"].sha256,
    }
    input_hashes = {
        name.split(":", 1)[-1]: digest
        for name, digest in verified.items()
        if name.startswith("input:")
    }
    seed_set = {
        "base_seed": config.base_seed,
        "derived": {
            str(block["block_id"]): seed_record(
                symbol, config_id, variant, str(block["block_id"]), MODEL_STAGE
            )
            for block in fold_section["fit_blocks"]
        },
        "bootstrap": seed_record(
            symbol,
            BOOTSTRAP_CONFIG_ID,
            "OOF",
            BOOTSTRAP_BLOCK_ID,
            BOOTSTRAP_STAGE,
        ),
    }
    data_hash = sha256_canonical(
        {"build_run_id": build_paths.run_id, "sample_sha256": sample_sha256}
    )
    validation_ledger = pipeline_paths.records_root(root) / LEDGER_NAME
    run_paths = pipeline_paths.create_run_dir(artifacts_root, run_id)
    permit = ledger.append_access(
        validation_ledger,
        actor=actor,
        reason=reason,
        symbol=symbol,
        config_id=config_id,
        config_sha256=specification_hash,
        model_variant=variant,
        feature_set=str(specification["feature_set"]),
        hashes={
            "feature": handles["feature"].sha256,
            "split": split_registry.sha256,
            "data": data_hash,
            "code": code_hash,
            "environment": environment_hash,
        },
        seed_set=seed_set,
        run_id=run_id,
    )

    # The ledger permit exists before the development sample enters memory.
    sample = pd.read_parquet(build_paths.sample(symbol))
    SAMPLE_FRAME.validate(sample)

    candidate = runner.run_candidate_oof_predictions(
        sample,
        fold_section,
        feature_registry=handles["feature"],
        config_id=config_id,
        model_variant=variant,
        run_id=run_id,
        permit=permit,
    )
    runs = {config_id: candidate}
    gate_results = [
        leakage.gate_m9_fit_scope(sample=sample, fold_section=fold_section, runs=runs),
        leakage.gate_m9_time_split(sample=sample, fold_section=fold_section, runs=runs),
        leakage.gate_m9_target_and_fallback(sample=sample, runs=runs),
        controls.nc3_shifted_target(champion_state="PENDING_PROVISIONAL_DEV_CHAMPION"),
        controls.nc4_domain_controls(blocked_families=("F2", "F3")),
    ]
    inherited = {
        gate_id: str(payload.get("status"))
        for gate_id, payload in dict(audit_report.get("gates") or {}).items()
    }
    audit_gate_sha256 = writers.read_sidecar(
        pipeline_paths.run_paths(artifacts_root, parent_run_id).gate_report
    )
    report_hashes = {
        "inputs": input_hashes,
        "registries": registry_hashes,
        "parent_audit": audit_gate_sha256,
        "sample": sample_sha256,
    }
    premetric_report = gate_report_module.build_report(
        stage=STAGE,
        run_id=run_id,
        parent_run_id=parent_run_id,
        symbols=[symbol],
        results=gate_results,
        hashes=report_hashes,
        metrics_opened=False,
        inherited_phase5=inherited,
    )

    # Persist pre-metric evidence before a hard gate can stop the run.
    if premetric_report["blocking_failures"]:
        gate_write = writers.write_json(run_paths.gate_report, premetric_report)
        ledger.append_outcome(
            validation_ledger,
            permit=permit,
            status="INVALID",
            artifact_hashes={gate_write.path.name: gate_write.sha256},
            row_counts={"predictions": len(candidate.predictions), "row_scores": 0},
            gate_results={gate.gate_id: gate.status for gate in gate_results},
            metrics={},
        )
        gate_report_module.assert_all_pass(premetric_report)

    scores = runner.build_row_scores(
        candidate.predictions,
        sample,
        fold_section,
        permit=permit,
        specification_sha256=specification_hash,
        feature_set=str(specification["feature_set"]),
    )
    bootstrap_seed = int(seed_set["bootstrap"]["derived_seed"])
    bootstrap = inference.paired_bootstrap(
        scores,
        replications=int(bootstrap_replications),
        expected_block_length=inference.DEFAULT_BLOCK_LENGTH,
        random_state=bootstrap_seed,
        fold_local=True,
    )
    decision = inference.development_decision(scores, bootstrap=bootstrap)
    panel = metrics.metric_panel(scores)
    metric_document = {
        "protocol_version": config.protocol_version,
        "evaluation_window": "S1_GOLD_DEV_OOF",
        "panel": panel,
        "slices": slices.mandatory_slices(scores),
        "inference": {
            "bootstrap": bootstrap,
            "dm_hln": {
                "status": "DEFERRED_UNTIL_DEV_CHAMPION_FREEZE",
                "reason": "protocol 9.3 runs DM-HLN only after champion freeze",
            },
        },
        "decision": decision,
        "selection_scope": "ONE_CONFIG_RUN — registry-wide champion not selected here",
        "known_limitations": list(models.blockers(specification)),
    }
    final_report = gate_report_module.build_report(
        stage=STAGE,
        run_id=run_id,
        parent_run_id=parent_run_id,
        symbols=[symbol],
        results=gate_results,
        hashes=report_hashes,
        metrics_opened=True,
        inherited_phase5=inherited,
    )

    artifacts: dict[str, str] = {}
    prediction_write = writers.write_parquet(
        run_paths.predictions(symbol, config_id, variant),
        candidate.predictions,
        schema=PREDICTION_FRAME,
    )
    score_write = writers.write_parquet(
        run_paths.row_scores(symbol, config_id, variant), scores, schema=SCORE_FRAME
    )
    metric_write = writers.write_json(
        run_paths.metrics(symbol, config_id, variant), metric_document
    )
    gate_write = writers.write_json(run_paths.gate_report, final_report)
    for written in (prediction_write, score_write, metric_write, gate_write):
        artifacts[str(written.path.relative_to(run_paths.root))] = written.sha256
    for block_id in sorted(candidate.model_artifacts):
        model_write = writers.write_bytes(
            run_paths.model(symbol, config_id, block_id),
            candidate.model_artifacts[block_id],
        )
        transform_write = writers.write_bytes(
            run_paths.transform(symbol, config_id, block_id),
            candidate.transform_artifacts[block_id],
        )
        artifacts[str(model_write.path.relative_to(run_paths.root))] = model_write.sha256
        artifacts[str(transform_write.path.relative_to(run_paths.root))] = transform_write.sha256

    manifest = manifest_module.build_manifest(
        stage=STAGE,
        run_id=run_id,
        parent_run_id=parent_run_id,
        config=config,
        symbols=[symbol],
        started_at=started_at,
        finished_at=manifest_module.utc_now(),
        cutoff={
            "max_trade_date": str(
                dict(audit_manifest.get("cutoff") or {}).get(
                    "max_trade_date", SEAL_BOUNDARY.isoformat()
                )
            ),
            "seal_boundary": SEAL_BOUNDARY.isoformat(),
            "access": "PRE_SEAL_S1_DEVELOPMENT",
            "cutoff_rule": "inherited from the audited build lineage",
        },
        input_hashes=input_hashes,
        registry_hashes=registry_hashes,
        code_hash=code_hash,
        environment=environment,
        artifacts=artifacts,
        resolved_params={
            "specification": specification,
            "specification_sha256": specification_hash,
            "build_run_id": build_paths.run_id,
            "sample_sha256": sample_sha256,
            "audit_gate_sha256": audit_gate_sha256,
            "validation_access_seq": permit.access_seq,
            "validation_identity_sha256": permit.identity_sha256,
            "bootstrap_replications": int(bootstrap_replications),
            "bootstrap_expected_block_length": inference.DEFAULT_BLOCK_LENGTH,
            "metrics_opened": True,
        },
        rates={
            "gates": {gate.gate_id: gate.status for gate in gate_results},
            "verdict": final_report["verdict"],
            "decision": decision["status"],
            "rmse_raw": panel["magnitude"]["rmse_raw"],
            "r2_os": panel["relative_skill"]["r2_os"],
        },
        folds={
            "status": split_registry.fold_status,
            "sha256": config.registries["fold"].sha256,
            "n_folds": len(fold_section["folds"]),
            "n_fit_blocks": len(fold_section["fit_blocks"]),
        },
        fits={
            "status": "FIT",
            "config_id": config_id,
            "model_variant": variant,
            "blocks": list(candidate.fits),
        },
        seeds=seed_set,
    )
    manifest_module.validate_manifest(manifest)
    manifest_write = writers.write_json(run_paths.manifest, manifest)
    artifacts[manifest_write.path.name] = manifest_write.sha256
    ledger.append_outcome(
        validation_ledger,
        permit=permit,
        status=decision["status"],
        artifact_hashes=artifacts,
        row_counts={"predictions": len(candidate.predictions), "row_scores": len(scores)},
        gate_results={gate.gate_id: gate.status for gate in gate_results},
        metrics={
            "rmse_raw": panel["magnitude"]["rmse_raw"],
            "r2_os": panel["relative_skill"]["r2_os"],
            "bootstrap_ci95": bootstrap["r2_os"]["ci95"],
            "decision": decision["status"],
        },
    )
    return {
        "run_id": run_id,
        "run_dir": str(run_paths.root),
        "parent_run_id": parent_run_id,
        "verdict": final_report["verdict"],
        "gates": {gate.gate_id: gate.status for gate in gate_results},
        "decision": decision["status"],
        "artifacts": dict(artifacts),
    }
