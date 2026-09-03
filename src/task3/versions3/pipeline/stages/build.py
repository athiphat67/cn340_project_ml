"""Stage ``build`` — point-in-time sample and features (protocol 12.2).

The stage is the boundary where files are read and written; everything between
is the pure builder of protocol 4.1. Its order is fixed by the exit gate of
core_structure section 4:

1. verify the pins of I1-I7 and of every registry — a mismatch stops the run
   before a single row is read (protocol 3.10);
2. reserve the ``RUN_ID`` directory, which fails if it already exists
   (artifacts are immutable, protocol 12.3);
3. read the inputs **bounded at the seal boundary** and build each symbol;
4. write ``sample_<sym>.parquet``, ``features_<sym>.parquet``,
   ``build_report.json`` and ``run_manifest.json``, each with its sidecar.

The bound in step 3 is the whole reason this stage cannot see ``S2_SEALED``:
``loaders`` require an explicit ``max_trade_date`` and push it into the Parquet
scan, and anything past :data:`~..seal.SEAL_BOUNDARY` needs a sealed-access
token that only ``confirm-predict`` ever builds (protocol 3.9).

Nothing is written until every symbol has been built. A stage that fails leaves
an empty run directory rather than a half-written sample (protocol 12.2).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Sequence

from .. import paths as pipeline_paths
from .. import runtime as runtime_module
from ..build.completeness import CompletenessPolicy
from ..build.sample import DEFAULT_FEATURE_SET, SampleBuild, build_sample
from ..build.sample import PEER_SYMBOLS
from ..config import FrozenConfig, load_frozen_config
from ..errors import ContractError
from ..govern import manifest as manifest_module
from ..io import loaders, registries, writers
from ..schemas import SAMPLE_FRAME
from ..seal import SEAL_BOUNDARY

STAGE = "build"


def registry_handles(config: FrozenConfig, root: Path) -> dict[str, Any]:
    """Load every registry a stage needs, asserting the pinned digest.

    Shared with stage ``audit``: the gates of protocol 10.1 compare what the
    build recorded against the registries as they are now, which is only a
    comparison if both stages read them the same way.
    """
    handles: dict[str, Any] = {}
    for name in ("split", "feature", "session_schedule", "completeness"):
        if name not in config.registries:
            raise ContractError(
                "config does not pin a registry the build stage needs",
                first_bad_key=name,
                expected=["split", "feature", "session_schedule", "completeness"],
                actual=sorted(config.registries),
            )
    split_pin = config.registries["split"]
    handles["split"] = registries.load_split_registry(
        split_pin.resolve(root), expected_sha256=split_pin.sha256
    )
    feature_pin = config.registries["feature"]
    handles["feature"] = registries.load_feature_registry(
        feature_pin.resolve(root), expected_sha256=feature_pin.sha256
    )
    schedule_pin = config.registries["session_schedule"]
    schedule, schedule_digest = registries.load_session_schedule(
        schedule_pin.resolve(root), expected_sha256=schedule_pin.sha256
    )
    handles["schedule"] = schedule
    handles["schedule_sha256"] = schedule_digest
    completeness_pin = config.registries["completeness"]
    handles["completeness"] = registries.load_completeness_policy(
        completeness_pin.resolve(root), expected_sha256=completeness_pin.sha256
    )
    return handles


def run(
    config_path: Path | str,
    *,
    run_id: str | None = None,
    root: Path | None = None,
    symbols: Sequence[str] | None = None,
    feature_set: str = DEFAULT_FEATURE_SET,
    max_trade_date: date = SEAL_BOUNDARY,
    artifacts_root: Path | None = None,
    fingerprint: runtime_module.RuntimeFingerprint | None = None,
) -> dict[str, Any]:
    """Run stage ``build`` and return its summary."""
    started_at = manifest_module.utc_now()
    root = Path(root) if root is not None else pipeline_paths.repo_root()
    config = load_frozen_config(Path(config_path))

    # 1. pins first: nothing is read before every declared digest matches.
    verified = config.verify_pins(root=root)
    handles = registry_handles(config, root)
    split_registry = handles["split"]
    split_registry.verify_inputs(root=root)
    fold_pin = config.registries["fold"]
    fold_section = split_registry.require_folds() if fold_pin.is_pinned else None

    policy = CompletenessPolicy(**handles["completeness"].policy_kwargs())
    wanted = tuple(symbols) if symbols else config.symbols
    unknown = [symbol for symbol in wanted if symbol not in config.symbols]
    if unknown:
        raise ContractError(
            "symbol is not in the frozen config",
            first_bad_key=unknown[0],
            expected=list(config.symbols),
            actual=unknown,
        )

    # 2. reserve the RUN_ID directory before any work is written.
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
    run_paths = pipeline_paths.create_run_dir(artifacts_root, run_id)

    try:
        # 3. bounded reads, then the one builder of protocol 4.1.
        labels = loaders.load_labels(
            config, max_trade_date=max_trade_date, root=root, symbols=wanted, verify=False
        )
        ledger = loaders.load_ca_ledger(
            config, max_event_date=max_trade_date, root=root, verify=False
        )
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
        builds: list[SampleBuild] = []
        for symbol in wanted:
            bars = loaders.load_bars(
                config, symbol, max_trade_date=max_trade_date, root=root, verify=False
            )
            builds.append(
                build_sample(
                    symbol=symbol,
                    bars=bars,
                    labels=labels,
                    ca_events=ledger["events"],
                    schedule=handles["schedule"],
                    policy=policy,
                    split_registry=split_registry,
                    feature_registry=handles["feature"],
                    max_trade_date=max_trade_date,
                    feature_set=feature_set,
                    peer_bars=peer_bars if symbol == "KBANK" else None,
                )
            )

        # 4. write everything, each artifact with its sha256 sidecar.
        artifacts: dict[str, str] = {}
        for build in builds:
            sample_result = writers.write_parquet(
                run_paths.sample(build.symbol), build.sample, schema=SAMPLE_FRAME
            )
            # The feature audit frame is raw values, per-feature edges and the
            # imputation mask — float64, timestamps and booleans only, whose
            # inferred Parquet types do not depend on the values. It has no
            # declared frame in schemas.py, so it is written by inference.
            feature_result = writers.write_parquet(
                run_paths.features(build.symbol), build.features
            )
            artifacts[sample_result.path.name] = sample_result.sha256
            artifacts[feature_result.path.name] = feature_result.sha256

        # The report carries no run id and no timestamp: protocol 4.10 wants a
        # replay on the same inputs to produce the same bytes, and a run id
        # would make every rebuild differ for no reason. The run identity lives
        # in run_manifest.json.
        report = {
            "stage": STAGE,
            "feature_set": feature_set,
            "max_trade_date": max_trade_date.isoformat(),
            "symbols": {build.symbol: build.report for build in builds},
        }
        report_result = writers.write_json(run_paths.build_report, report)
        artifacts[report_result.path.name] = report_result.sha256

        registry_hashes = {
            "split": split_registry.sha256,
            "feature": handles["feature"].sha256,
            "session_schedule": handles["schedule_sha256"],
            "completeness": handles["completeness"].sha256,
            "fold": fold_pin.sha256 if fold_pin.is_pinned else fold_pin.state,
        }
        environment = (fingerprint or runtime_module.fingerprint()).as_dict()
        environment["env_sha256"] = (
            fingerprint or runtime_module.fingerprint()
        ).env_sha256
        document = manifest_module.build_manifest(
            stage=STAGE,
            run_id=run_id,
            config=config,
            symbols=wanted,
            started_at=started_at,
            finished_at=manifest_module.utc_now(),
            cutoff={
                "max_trade_date": max_trade_date.isoformat(),
                "seal_boundary": SEAL_BOUNDARY.isoformat(),
                "access": "PRE_SEAL_ROW_LEVEL",
                "cutoff_rule": (
                    "c_t = min(15:59:00, scheduled_close(t) - 10m), from the "
                    "session-schedule registry and the trade_date (protocol 4.2)"
                ),
            },
            input_hashes={
                name.split(":", 1)[-1]: digest
                for name, digest in verified.items()
                if name.startswith("input:")
            },
            registry_hashes=registry_hashes,
            code_hash=code_hash,
            environment=environment,
            artifacts=artifacts,
            resolved_params={
                "feature_set": feature_set,
                "n_features": {
                    build.symbol: build.report["n_features"] for build in builds
                },
                "completeness_policy": handles["completeness"].policy_kwargs()
                | {
                    "expected_bar_ends": {
                        regime: [value.isoformat() for value in grid]
                        for regime, grid in handles["completeness"]
                        .policy_kwargs()["expected_bar_ends"]
                        .items()
                    }
                },
                "warmup_days": int(split_registry.warmup_days),
                "estimators": manifest_module.NOT_APPLICABLE,
            },
            rates={
                build.symbol: {
                    split_id: {
                        "fallback_layer": entry["fallback_layer"],
                        "n_data_incomplete": entry["n_data_incomplete"],
                        "imputation_rate": entry["imputation_rate"],
                        "imputation_over_20pct": entry["imputation_over_20pct"],
                    }
                    for split_id, entry in build.report["splits"].items()
                }
                for build in builds
            },
            fits={
                "status": "SAMPLE_ONLY",
                "n_rows": {build.symbol: build.report["n_rows"] for build in builds},
                "keys": "sample_<symbol>.parquet (symbol, trade_date)",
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
        )
        manifest_module.validate_manifest(document)
        manifest_result = writers.write_json(run_paths.manifest, document)
    except BaseException:
        # Leave no half-built RUN_ID behind when the directory is still empty.
        try:
            run_paths.root.rmdir()
        except OSError:
            pass
        raise

    return {
        "run_id": run_id,
        "run_dir": str(run_paths.root),
        "manifest_sha256": manifest_result.sha256,
        "artifacts": artifacts,
        "report": report,
    }
