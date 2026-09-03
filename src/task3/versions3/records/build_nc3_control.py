"""Run the NC3 shifted-target negative control (protocol 10.2).

Run from the repository root:

    .venv/bin/python -m src.task3.versions3.records.build_nc3_control \
        --actor <NAME> --reason "<WHY>"

For each frozen champion this refits the *same* specification 20 times, each
time with the training target circular-shifted by 22k trading days inside every
fit block, and scores each placebo on the same 510 OOF rows with the same
eligibility rule. Nothing else changes: same features, same hyperparameters,
same folds, same bootstrap contract.

If any placebo clears the protocol 9.1 gate the control returns
``NEGATIVE_CONTROL_ALERT`` -- what the champion measured was not skill, and
protocol 10.2 stops selection until that is explained.

Every placebo touches OOF rows, so every one gets its own ACCESS/OUTCOME pair
in the validation ledger with ``run_role=negative_control``. That role is what
keeps them out of champion selection; they share the champion's ``config_id``
because they *are* the same specification.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

import pandas as pd
import yaml

from ..pipeline import paths as pipeline_paths
from ..pipeline import runtime as runtime_module
from ..pipeline.config import load_frozen_config
from ..pipeline.contracts import sha256_canonical
from ..pipeline.errors import ContractError, Task3Error, exit_code_for
from ..pipeline.evaluate import inference, metrics, models, runner
from ..pipeline.gates import controls
from ..pipeline.gates.report import STATUS_PASS
from ..pipeline.govern import ledger, manifest as manifest_module
from ..pipeline.io import writers
from ..pipeline.stages.build import registry_handles
from ..pipeline.schemas import PREDICTION_FRAME, SCORE_FRAME
from ..pipeline.seeds import seed_record

CONFIG_SUBPATH = Path("src/task3/versions3/configs/frozen_task3_v3.yaml")
FREEZE_SUBPATH = Path("src/task3/versions3/records/freeze_record.yaml")
LEDGER_NAME = "validation_ledger.jsonl"
STAGE = "develop"
MODEL_STAGE = "develop"
BOOTSTRAP_CONFIG_ID = "PAIRED_INFERENCE"
BOOTSTRAP_BLOCK_ID = "OOF"
BOOTSTRAP_STAGE = "bootstrap"


def _champions(freeze_path: Path) -> dict[str, dict[str, Any]]:
    """Read the frozen champions; NC3 has no subject without them."""
    if not freeze_path.exists():
        raise ContractError(
            "NC3 needs a frozen champion to control",
            first_bad_key=str(freeze_path),
            expected="an existing freeze record",
            actual="missing",
        )
    document = yaml.safe_load(freeze_path.read_text(encoding="utf-8"))
    champions: dict[str, dict[str, Any]] = {}
    for symbol, entry in sorted(dict(document.get("champions") or {}).items()):
        specification = dict(entry.get("specification") or {})
        if not specification:
            continue  # a B0_RW fallback has no fitted specification to shift
        evidence = dict(entry.get("development_evidence") or {})
        champions[symbol] = {
            "config_id": str(specification["config_id"]),
            "model_variant": str(specification["model_variant"]),
            "feature_set": str(specification["feature_set"]),
            "build_run_id": str(evidence["build_run_id"]),
            "champion_run_id": str(evidence["run_id"]),
            "rmse_raw": float(evidence["rmse_raw"]),
            "r2_os": float(evidence["r2_os"]),
        }
    if not champions:
        raise ContractError(
            "the freeze record holds no fitted champion",
            first_bad_key=str(freeze_path),
            expected="at least one DEV_CHAMPION with a specification",
            actual="only fallbacks",
        )
    return champions


def _one_placebo(
    *,
    symbol: str,
    champion: Mapping[str, Any],
    shift_k: int,
    sample: pd.DataFrame,
    fold_section: Mapping[str, Any],
    handles: Mapping[str, Any],
    config: Any,
    root: Path,
    artifacts_root: Path,
    ledger_path: Path,
    code_hash: str,
    environment_hash: str,
    data_hash: str,
    specification_hash: str,
    actor: str,
    reason: str,
    replications: int,
) -> dict[str, Any]:
    """Ledger, run and score one circular-shift placebo."""
    config_id = str(champion["config_id"])
    variant = str(champion["model_variant"])
    run_id = pipeline_paths.make_run_id(STAGE, code_hash)
    seed_set = {
        "base_seed": config.base_seed,
        "derived": {
            str(block["block_id"]): seed_record(
                symbol,
                config_id,
                variant,
                str(block["block_id"]),
                f"nc3_shift_{shift_k:02d}",
            )
            for block in fold_section["fit_blocks"]
        },
        "bootstrap": seed_record(
            symbol, BOOTSTRAP_CONFIG_ID, "OOF", BOOTSTRAP_BLOCK_ID, BOOTSTRAP_STAGE
        ),
    }
    run_paths = pipeline_paths.create_run_dir(artifacts_root, run_id)
    permit = ledger.append_access(
        ledger_path,
        actor=actor,
        reason=f"{reason} — NC3 circular-shift placebo k={shift_k} (22*{shift_k} days)",
        symbol=symbol,
        config_id=config_id,
        config_sha256=specification_hash,
        model_variant=variant,
        feature_set=str(champion["feature_set"]),
        hashes={
            "feature": handles["feature"].sha256,
            "split": handles["split"].sha256,
            "data": data_hash,
            "code": code_hash,
            "environment": environment_hash,
        },
        seed_set=seed_set,
        run_id=run_id,
        run_role=ledger.RUN_ROLE_NEGATIVE_CONTROL,
    )
    placebo = runner.run_nc3_placebo(
        sample,
        fold_section,
        feature_registry=handles["feature"],
        config_id=config_id,
        model_variant=variant,
        shift_k=shift_k,
        run_id=run_id,
        permit=permit,
    )
    scores = runner.build_row_scores(
        placebo.predictions,
        sample,
        fold_section,
        permit=permit,
        specification_sha256=specification_hash,
        feature_set=str(champion["feature_set"]),
    )
    bootstrap = inference.paired_bootstrap(
        scores,
        replications=replications,
        expected_block_length=inference.DEFAULT_BLOCK_LENGTH,
        random_state=int(seed_set["bootstrap"]["derived_seed"]),
        fold_local=True,
    )
    decision = inference.development_decision(scores, bootstrap=bootstrap)
    panel = metrics.metric_panel(scores)
    decision["rmse_raw"] = panel["magnitude"]["rmse_raw"]
    decision["shift_k"] = shift_k
    decision["shift_days"] = runner.NC3_SHIFT_UNIT * shift_k

    prediction_write = writers.write_parquet(
        run_paths.predictions(symbol, config_id, variant),
        placebo.predictions,
        schema=PREDICTION_FRAME,
    )
    score_write = writers.write_parquet(
        run_paths.row_scores(symbol, config_id, variant), scores, schema=SCORE_FRAME
    )
    metric_write = writers.write_json(
        run_paths.metrics(symbol, config_id, variant),
        {
            "evaluation_window": "S1_GOLD_DEV_OOF",
            "run_role": ledger.RUN_ROLE_NEGATIVE_CONTROL,
            "control": "NC3_SHIFTED_TARGET",
            "shift_k": shift_k,
            "shift_days": runner.NC3_SHIFT_UNIT * shift_k,
            "champion_run_id": champion["champion_run_id"],
            "panel": panel,
            "inference": {"bootstrap": bootstrap},
            "decision": decision,
            "selection_scope": "NEGATIVE_CONTROL — never eligible for selection",
        },
    )
    artifacts = {
        str(written.path.relative_to(run_paths.root)): written.sha256
        for written in (prediction_write, score_write, metric_write)
    }
    ledger.append_outcome(
        ledger_path,
        permit=permit,
        status=str(decision["status"]),
        artifact_hashes=artifacts,
        row_counts={
            "predictions": len(placebo.predictions),
            "row_scores": len(scores),
        },
        gate_results={"NC3_SHIFTED_TARGET": "PLACEBO_RUN"},
        metrics={
            "rmse_raw": panel["magnitude"]["rmse_raw"],
            "r2_os": decision["pooled_r2_os"],
            "bootstrap_ci95": list(dict(bootstrap["r2_os"])["ci95"]),
            "decision": decision["status"],
            "shift_k": shift_k,
        },
    )
    decision["run_id"] = run_id
    return decision


def main(argv: Sequence[str] | None = None) -> int:
    fingerprint = runtime_module.enforce()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--actor", required=True, help="who ran the control")
    parser.add_argument("--reason", required=True, help="validation-ledger reason")
    parser.add_argument(
        "--symbol",
        action="append",
        dest="symbols",
        default=None,
        help="restrict to one symbol; repeatable",
    )
    parser.add_argument(
        "--artifacts-root", default=None, help="artifact root (default: <root>/artifacts/task3/v3)"
    )
    parser.add_argument(
        "--ledger-path", default=None, help="validation ledger (default: the committed one)"
    )
    parser.add_argument(
        "--shift",
        action="append",
        dest="shifts",
        type=int,
        default=None,
        help="restrict to one shift k; repeatable (smoke tests only)",
    )
    parser.add_argument(
        "--replications",
        type=int,
        default=inference.DEFAULT_REPLICATIONS,
        help="paired bootstrap replications (protocol 9.2 fixes 10,000)",
    )
    args = parser.parse_args(argv)

    root = pipeline_paths.repo_root()
    config = load_frozen_config(root / CONFIG_SUBPATH)
    verified = config.verify_pins(root=root, require_pinned=True)
    handles = registry_handles(config, root)
    handles["split"].verify_inputs(root=root)
    fold_section = handles["split"].require_folds()
    artifacts_root = (
        Path(args.artifacts_root) if args.artifacts_root else pipeline_paths.artifact_root(root)
    )
    ledger_path = (
        Path(args.ledger_path)
        if args.ledger_path
        else pipeline_paths.records_root(root) / LEDGER_NAME
    )
    shifts = tuple(args.shifts) if args.shifts else runner.NC3_SHIFTS
    code_hash = manifest_module.code_sha256(
        (root / "src/task3/versions3/pipeline").resolve()
    )
    observed = fingerprint or runtime_module.fingerprint()
    environment_hash = observed.env_sha256

    champions = _champions(root / FREEZE_SUBPATH)
    wanted = {str(name).upper() for name in (args.symbols or champions)}
    results: dict[str, Any] = {}
    for symbol in sorted(set(champions) & wanted):
        champion = champions[symbol]
        build_paths = pipeline_paths.run_paths(artifacts_root, champion["build_run_id"])
        sample_path = build_paths.sample(symbol)
        sample_sha256 = writers.verify_artifact(sample_path)
        sample = pd.read_parquet(sample_path)
        specification_hash = models.specification_sha256(
            champion["config_id"],
            champion["model_variant"],
            symbol=symbol,
            feature_registry=handles["feature"],
        )
        data_hash = sha256_canonical(
            {"build_run_id": champion["build_run_id"], "sample_sha256": sample_sha256}
        )
        print(
            f"\n=== NC3 {symbol} {champion['config_id']}/{champion['model_variant']} "
            f"({champion['feature_set']}) — champion RMSE {champion['rmse_raw']:.7f} ==="
        )
        decisions: list[dict[str, Any]] = []
        for shift_k in shifts:
            decision = _one_placebo(
                symbol=symbol,
                champion=champion,
                shift_k=shift_k,
                sample=sample,
                fold_section=fold_section,
                handles=handles,
                config=config,
                root=root,
                artifacts_root=artifacts_root,
                ledger_path=ledger_path,
                code_hash=code_hash,
                environment_hash=environment_hash,
                data_hash=data_hash,
                specification_hash=specification_hash,
                actor=args.actor,
                reason=args.reason,
                replications=int(args.replications),
            )
            decisions.append(decision)
            lower = decision["bootstrap_lower_r2_os"]
            print(
                f"  k={shift_k:2d} shift={runner.NC3_SHIFT_UNIT * shift_k:3d}d  "
                f"{decision['status']:14s} R2_OS={decision['pooled_r2_os'] * 100:8.3f}%  "
                f"CI95_lower={'n/a' if lower is None else format(lower * 100, '8.3f') + '%'}  "
                f"positive_folds={decision['positive_folds']}/3"
            )
        gate = controls.nc3_shifted_target(
            champion_state="DEV_CHAMPION_FROZEN", placebo_decisions=decisions
        )
        eligible = [d["shift_k"] for d in decisions if d["status"] == "DEV_ELIGIBLE"]
        print(
            f"  -> {gate.gate_id} {gate.status}  "
            f"alert={gate.evidence.get('alert_status')}  "
            f"eligible_placebos={eligible or 'none'}"
        )
        results[symbol] = {
            "gate": gate,
            "decisions": decisions,
            "champion": champion,
            "worst_placebo_r2_os": max(
                float(d["pooled_r2_os"] or 0.0) for d in decisions
            ),
        }

    print("\n=== NC3 summary ===")
    verdict = STATUS_PASS
    for symbol, entry in sorted(results.items()):
        gate = entry["gate"]
        if gate.status != STATUS_PASS:
            verdict = gate.status
        print(
            f"  {symbol:7s} {gate.status:16s} "
            f"champion R2_OS={entry['champion']['r2_os'] * 100:.3f}%  "
            f"worst placebo R2_OS={entry['worst_placebo_r2_os'] * 100:.3f}%"
        )
    print(f"  verdict: {verdict}")
    return 0 if verdict == STATUS_PASS else 3


if __name__ == "__main__":  # pragma: no cover - CLI
    try:
        raise SystemExit(main())
    except Task3Error as error:  # pragma: no cover - CLI
        print(json.dumps(error.to_record(), indent=2, sort_keys=True))
        raise SystemExit(exit_code_for(error)) from error
