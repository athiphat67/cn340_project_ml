"""Stage ``audit`` — the gate that closes Phase 5 (protocol 10, 12.2).

The stage consumes the artifacts of one ``build`` run and answers one question:
may anything downstream read a metric from them? It computes **no metric of any
model** — that is the whole point of running it before ``develop`` (protocol
12.2), and ``gate_report.json`` says so in ``metrics_opened``.

Order, and why it is this order:

1. verify the config pins and load the registries the same way ``build`` does,
   so that ``T10-G0`` compares like with like;
2. read the parent run: its manifest, its sidecars and its two frames per
   symbol. Nothing is recomputed yet;
3. run the gates that only need those frames — ``T10-G0``, ``T10-G1``,
   ``T10-G3``, ``T10-G5``, the ``PS-G3`` soft stop and ``NC1``;
4. **rebuild**. ``T10-G2``, ``T10-G6`` and ``NC2`` are claims about the build
   itself, so the stage re-runs :func:`~..build.sample.build_sample` on the same
   inputs and on three perturbed ones, and hands the frames to the gates. The
   replay is written with the same writer the build used, so ``T10-G6`` compares
   file digests and not just values;
5. write ``gate_report.json`` and ``run_manifest.json`` — **then** stop the run
   if a blocking gate failed. Protocol 10.3 wants the evidence to outlive the
   failure, so the report is never the thing that is lost when the run turns
   ``INVALID``.

Every read is bounded at the parent's own ``max_trade_date``; ``S2_SEALED`` stays
closed here as it was in ``build`` (protocol 3.9).
"""

from __future__ import annotations

import tempfile
from datetime import date
from pathlib import Path
from typing import Any, Mapping, Sequence

import pandas as pd

from .. import paths as pipeline_paths
from .. import runtime as runtime_module
from ..build.completeness import CompletenessPolicy
from ..build.sample import DEFAULT_FEATURE_SET, PEER_SYMBOLS, SampleBuild, build_sample
from ..config import load_frozen_config
from ..errors import ContractError, Task3Error
from ..gates import controls, leakage, report as gate_report_module
from ..govern import manifest as manifest_module
from ..io import loaders, writers
from ..schemas import SAMPLE_FRAME
from ..seal import SEAL_BOUNDARY
from ..seeds import seed_record
from .build import registry_handles

STAGE = "audit"
PARENT_STAGE = "build"

BLOCKED_FAMILIES: tuple[str, ...] = ()

#: State of the champion ``NC3`` needs (protocol 11, freeze record).
CHAMPION_STATE = "NO_DEV_CHAMPION — model selection begins at M7"


def _read_manifest(run_paths: pipeline_paths.RunPaths) -> dict[str, Any]:
    """Read the parent run's manifest, or stop before anything else is read."""
    from ..contracts import load_json

    if not run_paths.manifest.is_file():
        raise ContractError(
            "parent run has no manifest",
            gate_id=leakage.GATE_CONTRACT,
            first_bad_key=str(run_paths.manifest),
            expected="run_manifest.json",
            actual="missing",
        )
    return load_json(run_paths.manifest)


def _read_parent(
    run_paths: pipeline_paths.RunPaths,
    symbols: Sequence[str],
    *,
    manifest: Mapping[str, Any],
) -> dict[str, Any]:
    """Read the parent run's sidecars and frames."""
    sidecars: dict[str, str] = {}
    for name in sorted(dict(manifest.get("artifacts") or {})):
        path = run_paths.root / name
        sidecars[name] = writers.read_sidecar(path) if path.is_file() else "MISSING"

    samples: dict[str, pd.DataFrame] = {}
    features: dict[str, pd.DataFrame] = {}
    for symbol in symbols:
        for kind, target, path in (
            ("sample", samples, run_paths.sample(symbol)),
            ("features", features, run_paths.features(symbol)),
        ):
            if not path.is_file():
                raise ContractError(
                    "parent run is missing an artifact this audit needs",
                    gate_id=leakage.GATE_CONTRACT,
                    first_bad_key=str(path),
                    expected=f"{kind}_{symbol}.parquet",
                    actual="missing",
                )
            target[symbol] = pd.read_parquet(path)
    return {
        "manifest": dict(manifest),
        "sidecars": sidecars,
        "samples": samples,
        "features": features,
    }


def _build_one(
    *,
    symbol: str,
    bars: pd.DataFrame,
    labels: pd.DataFrame,
    events: Any,
    handles: Mapping[str, Any],
    policy: CompletenessPolicy,
    split_registry: Any,
    max_trade_date: date,
    feature_set: str,
    peer_bars: Mapping[str, pd.DataFrame] | None = None,
) -> SampleBuild:
    return build_sample(
        symbol=symbol,
        bars=bars,
        labels=labels,
        ca_events=events,
        schedule=handles["schedule"],
        policy=policy,
        split_registry=split_registry,
        feature_registry=handles["feature"],
        max_trade_date=max_trade_date,
        feature_set=feature_set,
        peer_bars=peer_bars,
    )


def _replay(
    builds: Mapping[str, SampleBuild],
    *,
    feature_set: str,
    max_trade_date: date,
) -> dict[str, dict[str, Any]]:
    """Write the rebuilt artifacts to a scratch directory and hash the bytes.

    Values that are equal are not the claim protocol 12.1 makes; *bytes* are.
    The scratch directory is thrown away — nothing here is an artifact of this
    run, and writing it into the run directory would make a replay look like a
    second build.
    """
    replays: dict[str, dict[str, Any]] = {}
    with tempfile.TemporaryDirectory(prefix="task3-v3-replay-") as scratch:
        root = Path(scratch)
        for symbol in sorted(builds):
            build = builds[symbol]
            sample = writers.write_parquet(
                root / f"sample_{symbol}.parquet", build.sample, schema=SAMPLE_FRAME, sidecar=False
            )
            features = writers.write_parquet(
                root / f"features_{symbol}.parquet", build.features, sidecar=False
            )
            replays[sample.path.name] = {"sha256": sample.sha256, "note": "rebuilt sample"}
            replays[features.path.name] = {
                "sha256": features.sha256,
                "note": "rebuilt feature audit frame",
            }
        document = {
            "stage": PARENT_STAGE,
            "feature_set": feature_set,
            "max_trade_date": max_trade_date.isoformat(),
            "symbols": {symbol: builds[symbol].report for symbol in sorted(builds)},
        }
        result = writers.write_json(root / "build_report.json", document, sidecar=False)
        replays[result.path.name] = {"sha256": result.sha256, "note": "rebuilt build report"}
    return replays


def _variant_builds(
    *,
    symbols: Sequence[str],
    bars: Mapping[str, pd.DataFrame],
    labels: pd.DataFrame,
    events: Any,
    handles: Mapping[str, Any],
    policy: CompletenessPolicy,
    split_registry: Any,
    max_trade_date: date,
    feature_set: str,
    peer_bars: Mapping[str, pd.DataFrame],
) -> dict[str, dict[str, Any]]:
    """Rebuild every ``T10-G2`` variant; a failed rebuild is reported, not raised."""
    schedule = handles["schedule"]
    transforms = {
        leakage.VARIANT_SEALED_APPENDED: lambda frame: leakage.append_sealed_rows(
            frame, boundary=max_trade_date
        ),
        leakage.VARIANT_PERTURBED: lambda frame: leakage.perturb_post_cutoff(frame, schedule),
        leakage.VARIANT_DELETED: lambda frame: leakage.delete_post_cutoff(frame, schedule),
    }
    variants: dict[str, dict[str, Any]] = {}
    for name, transform in transforms.items():
        variants[name] = {}
        for symbol in symbols:
            try:
                variants[name][symbol] = _build_one(
                    symbol=symbol,
                    bars=transform(bars[symbol]),
                    labels=labels,
                    events=events,
                    handles=handles,
                    policy=policy,
                    split_registry=split_registry,
                    max_trade_date=max_trade_date,
                    feature_set=feature_set,
                    peer_bars=(
                        {peer: transform(frame) for peer, frame in peer_bars.items()}
                        if symbol == "KBANK"
                        else None
                    ),
                ).sample
            except Task3Error as error:
                variants[name][symbol] = error.to_record()
    return variants


def run(
    config_path: Path | str,
    *,
    parent_run_id: str,
    run_id: str | None = None,
    root: Path | None = None,
    artifacts_root: Path | None = None,
    window_days: int = controls.DEFAULT_WINDOW_DAYS,
    fingerprint: runtime_module.RuntimeFingerprint | None = None,
) -> dict[str, Any]:
    """Run stage ``audit`` against the artifacts of ``parent_run_id``."""
    started_at = manifest_module.utc_now()
    root = Path(root) if root is not None else pipeline_paths.repo_root()
    config = load_frozen_config(Path(config_path))

    _, parent_stage, _ = pipeline_paths.parse_run_id(parent_run_id)
    if parent_stage != PARENT_STAGE:
        raise ContractError(
            "audit consumes a build run",
            first_bad_key="--parent-run-id",
            expected=PARENT_STAGE,
            actual=parent_stage,
        )

    verified = config.verify_pins(root=root)
    handles = registry_handles(config, root)
    split_registry = handles["split"]
    split_registry.verify_inputs(root=root)
    fold_pin = config.registries["fold"]
    fold_section = split_registry.require_folds() if fold_pin.is_pinned else None
    policy = CompletenessPolicy(**handles["completeness"].policy_kwargs())

    artifacts_root = Path(artifacts_root) if artifacts_root else pipeline_paths.artifact_root(root)
    parent_paths = pipeline_paths.run_paths(artifacts_root, parent_run_id)

    # The subject of an audit is the whole parent run. Auditing a subset of its
    # symbols and reporting PASS would be partial evidence for a claim protocol
    # 10.1 makes about both of them, and T10-G6 could not replay a build report
    # it had only half rebuilt.
    manifest_document = _read_manifest(parent_paths)
    wanted = tuple(str(symbol) for symbol in manifest_document.get("symbols") or ())
    unknown = [symbol for symbol in wanted if symbol not in config.symbols]
    if not wanted or unknown:
        raise ContractError(
            "the parent run does not name symbols this config knows",
            gate_id=leakage.GATE_CONTRACT,
            first_bad_key=unknown[0] if unknown else "symbols",
            expected=list(config.symbols),
            actual=list(wanted),
        )
    parent = _read_parent(parent_paths, wanted, manifest=manifest_document)
    manifest = parent["manifest"]
    samples, features = parent["samples"], parent["features"]

    # The replay runs with the *parent's* parameters, not with this stage's
    # defaults: a replay that changed a parameter would prove nothing.
    feature_set = str(
        dict(manifest.get("resolved_params") or {}).get("feature_set", DEFAULT_FEATURE_SET)
    )
    max_trade_date = date.fromisoformat(
        str(dict(manifest.get("cutoff") or {}).get("max_trade_date", SEAL_BOUNDARY.isoformat()))
    )

    registry_hashes = {
        "split": split_registry.sha256,
        "feature": handles["feature"].sha256,
        "session_schedule": handles["schedule_sha256"],
        "completeness": handles["completeness"].sha256,
        "fold": fold_pin.sha256 if fold_pin.is_pinned else fold_pin.state,
    }
    input_hashes = {
        name.split(":", 1)[-1]: digest
        for name, digest in verified.items()
        if name.startswith("input:")
    }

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
    run_dir = pipeline_paths.create_run_dir(artifacts_root, run_id)

    try:
        fit_scope_result = (
            leakage.gate_fit_scope(samples=samples, fold_section=fold_section)
            if fold_section is not None
            else leakage.gate_fit_scope(samples=samples, block_size=60)
        )
        time_split_result = leakage.gate_time_split(
            fold_state=fold_pin.state,
            fold_section=fold_section,
            samples=samples if fold_section is not None else None,
        )
        results = [
            leakage.gate_contract(
                manifest=manifest,
                parent_run_id=parent_run_id,
                run_dir=parent_paths.root,
                sidecars=parent["sidecars"],
                verified_inputs=input_hashes,
                registry_hashes=registry_hashes,
                samples=samples,
                split_registry=split_registry,
                max_trade_date=max_trade_date,
            ),
            leakage.gate_cutoff(
                samples=samples,
                features=features,
                schedule=handles["schedule"],
                feature_registry=handles["feature"],
            ),
            fit_scope_result,
            time_split_result,
            leakage.gate_target_and_fallback(samples=samples),
            leakage.correlation_audit(samples),
            controls.nc1_forbidden_canary(
                samples=samples,
                features=features,
                schedule=handles["schedule"],
                feature_registry=handles["feature"],
            ),
        ]

        # --- rebuilds: T10-G2, T10-G6 and NC2 are claims about the build ---
        labels = loaders.load_labels(
            config, max_trade_date=max_trade_date, root=root, symbols=wanted, verify=False
        )
        ledger = loaders.load_ca_ledger(
            config, max_event_date=max_trade_date, root=root, verify=False
        )
        events = ledger["events"]
        bars = {
            symbol: loaders.load_bars(
                config, symbol, max_trade_date=max_trade_date, root=root, verify=False
            )
            for symbol in wanted
        }
        needs_peers = feature_set in {"FS2", "FS3"} and "KBANK" in wanted
        peer_bars = (
            {
                peer: loaders.load_peer_bars(
                    config,
                    peer,
                    max_trade_date=max_trade_date,
                    root=root,
                    verify=False,
                )
                for peer in PEER_SYMBOLS
            }
            if needs_peers
            else {}
        )
        replay_builds = {
            symbol: _build_one(
                symbol=symbol,
                bars=bars[symbol],
                labels=labels,
                events=events,
                handles=handles,
                policy=policy,
                split_registry=split_registry,
                max_trade_date=max_trade_date,
                feature_set=feature_set,
                peer_bars=peer_bars if symbol == "KBANK" else None,
            )
            for symbol in wanted
        }
        results.append(
            leakage.gate_reproducibility(
                replays=_replay(
                    replay_builds, feature_set=feature_set, max_trade_date=max_trade_date
                ),
                recorded=dict(manifest.get("artifacts") or {}),
            )
        )

        rebuilt = {symbol: build.sample for symbol, build in replay_builds.items()}
        invariance_result = leakage.gate_invariance(
                baseline=rebuilt,
                variants=_variant_builds(
                    symbols=wanted,
                    bars=bars,
                    labels=labels,
                    events=events,
                    handles=handles,
                    policy=policy,
                    split_registry=split_registry,
                    max_trade_date=max_trade_date,
                    feature_set=feature_set,
                    peer_bars=peer_bars,
                ),
                n_days={symbol: int(len(frame)) for symbol, frame in rebuilt.items()},
            )
        results.append(invariance_result)

        as_of = {
            symbol: controls.as_of_day(samples[symbol], n_days=window_days)
            for symbol in wanted
        }
        nc2_builds: dict[str, Any] = {}
        for symbol in wanted:
            perturbed_bars, perturbed_labels = controls.perturb_after(
                bars[symbol],
                labels,
                schedule=handles["schedule"],
                as_of=as_of[symbol],
                symbol=symbol,
            )
            try:
                perturbed_peers = {}
                if symbol == "KBANK":
                    for peer, frame in peer_bars.items():
                        perturbed_peers[peer], _ = controls.perturb_after(
                            frame,
                            labels,
                            schedule=handles["schedule"],
                            as_of=as_of[symbol],
                            symbol=peer,
                        )
                nc2_builds[symbol] = _build_one(
                    symbol=symbol,
                    bars=perturbed_bars,
                    labels=perturbed_labels,
                    events=events,
                    handles=handles,
                    policy=policy,
                    split_registry=split_registry,
                    max_trade_date=max_trade_date,
                    feature_set=feature_set,
                    peer_bars=perturbed_peers if symbol == "KBANK" else None,
                ).sample
            except Task3Error as error:
                nc2_builds[symbol] = error.to_record()
        results.append(
            controls.nc2_future_perturbation(
                baseline=samples, rebuilt=nc2_builds, as_of=as_of
            )
        )
        results.append(controls.nc3_shifted_target(champion_state=CHAMPION_STATE))
        peer_xd_proxy = None
        if feature_set in {"FS2", "FS3"} and "KBANK" in replay_builds:
            peer_xd_proxy = replay_builds["KBANK"].report["diagnostics"]["peer_xd_proxy"]
        results.append(
            controls.nc4_domain_controls(
                blocked_families=BLOCKED_FAMILIES,
                wavelet_full_truncated_equal=(
                    not invariance_result.failed if feature_set == "FS3" else None
                ),
                peer_xd_proxy=peer_xd_proxy,
            )
        )

        document = gate_report_module.build_report(
            stage=STAGE,
            run_id=run_id,
            parent_run_id=parent_run_id,
            symbols=wanted,
            results=results,
            hashes={
                "inputs": input_hashes,
                "registries": registry_hashes,
                "parent_artifacts": dict(manifest.get("artifacts") or {}),
            },
            metrics_opened=False,
        )
        gate_result = writers.write_json(run_dir.gate_report, document)
        artifacts = {gate_result.path.name: gate_result.sha256}

        environment = (fingerprint or runtime_module.fingerprint()).as_dict()
        environment["env_sha256"] = (fingerprint or runtime_module.fingerprint()).env_sha256
        run_manifest = manifest_module.build_manifest(
            stage=STAGE,
            run_id=run_id,
            parent_run_id=parent_run_id,
            config=config,
            symbols=wanted,
            started_at=started_at,
            finished_at=manifest_module.utc_now(),
            cutoff={
                "max_trade_date": max_trade_date.isoformat(),
                "seal_boundary": SEAL_BOUNDARY.isoformat(),
                "access": "PRE_SEAL_ROW_LEVEL",
                "cutoff_rule": "inherited from the parent build run (protocol 4.2)",
            },
            input_hashes=input_hashes,
            registry_hashes=registry_hashes,
            code_hash=code_hash,
            environment=environment,
            artifacts=artifacts,
            resolved_params={
                "feature_set": feature_set,
                "parent_run_id": parent_run_id,
                "fit_block_days": (
                    int(fold_section["policy"]["fit_block_days"])
                    if fold_section is not None
                    else manifest_module.NOT_APPLICABLE
                ),
                "nc2_future_days": int(window_days),
                "nc2_as_of": {symbol: str(day) for symbol, day in sorted(as_of.items())},
                "invariance_variants": dict(leakage.VARIANT_POLICY),
                "metrics_opened": False,
                "estimators": manifest_module.NOT_APPLICABLE,
            },
            rates={
                "gates": {gate.gate_id: gate.status for gate in results},
                "verdict": document["verdict"],
                "phase5_exit": document["phase5_exit"]["status"],
            },
            seeds={
                "base_seed": config.base_seed,
                "derived": {
                    symbol: seed_record(
                        symbol,
                        controls.NC2_CONFIG_ID,
                        controls.RUN_ROLE,
                        controls.NC2_BLOCK_ID,
                        controls.NC2_STAGE,
                    )
                    for symbol in wanted
                },
            },
            folds=(
                {
                    "status": split_registry.fold_status,
                    "sha256": fold_pin.sha256,
                    "n_folds": len(fold_section["folds"]),
                    "n_fit_blocks": len(fold_section["fit_blocks"]),
                }
                if fold_section is not None
                else {
                    "status": fold_pin.state,
                    "reason": "the fold table is built by M6 (03b 6.12)",
                }
            ),
            fits={
                "status": "NO_FIT",
                "reason": "stage audit computes no metric and fits no model (12.2)",
            },
        )
        manifest_module.validate_manifest(run_manifest)
        manifest_result = writers.write_json(run_dir.manifest, run_manifest)
        artifacts[manifest_result.path.name] = manifest_result.sha256
    except BaseException:
        try:
            run_dir.root.rmdir()
        except OSError:
            pass
        raise

    summary = {
        "run_id": run_id,
        "run_dir": str(run_dir.root),
        "parent_run_id": parent_run_id,
        "verdict": document["verdict"],
        "gates": {gate.gate_id: gate.status for gate in results},
        "artifacts": dict(artifacts),
        "report": document,
    }
    # The evidence is on disk; only now may the run stop (protocol 10.3).
    gate_report_module.assert_all_pass(document)
    return summary
