"""``run_manifest.json`` — the identity of one run (protocol 12.3).

Protocol 12.3 lists what a manifest must pin, and treats a record that is
missing a required field as ``INVALID`` rather than as something to be completed
later. Every key of :data:`REQUIRED_FIELDS` is therefore always written: a stage
that has nothing to say about folds or fits writes an explicit
``NOT_APPLICABLE`` reason instead of leaving the key out, so a reader can tell
"this run had no fit blocks" from "somebody forgot".

The manifest never contains its own hash — the digest lives in the
``run_manifest.sha256`` sidecar, which is why ``writers.write_json`` is called
with the sidecar enabled (protocol 12.3).

``code_sha256`` hashes the pipeline sources themselves. It is what makes the
``RUN_ID`` suffix meaningful: two runs with the same inputs and different code
are different runs (protocol 12.1).
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from ..contracts import sha256_canonical, sha256_file
from ..errors import ContractError

#: Every key protocol 12.3 requires on a manifest.
REQUIRED_FIELDS: tuple[str, ...] = (
    "protocol_version",
    "task",
    "stage",
    "run_id",
    "parent_run_id",
    "symbols",
    "config",
    "timestamps",
    "cutoff",
    "hashes",
    "folds",
    "fits",
    "seeds",
    "resolved_params",
    "rates",
    "artifacts",
    "environment",
)

NOT_APPLICABLE = "NOT_APPLICABLE"

#: Source files whose digest defines the code identity of a run.
CODE_GLOB = "**/*.py"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def code_files(package_root: Path) -> dict[str, str]:
    """Digest every pipeline source file, keyed by its path in the package."""
    package_root = Path(package_root)
    digests: dict[str, str] = {}
    for path in sorted(package_root.glob(CODE_GLOB)):
        if "__pycache__" in path.parts:
            continue
        digests[str(path.relative_to(package_root))] = sha256_file(path)
    if not digests:
        raise ContractError(
            "no pipeline source file was found to hash",
            first_bad_key=str(package_root),
            expected="the pipeline package directory",
            actual="empty",
        )
    return digests


def code_sha256(package_root: Path | None = None) -> str:
    """Identity of the code that produced a run (protocol 12.1)."""
    root = Path(package_root) if package_root is not None else Path(__file__).resolve().parent.parent
    return sha256_canonical(code_files(root))


def build_manifest(
    *,
    stage: str,
    run_id: str,
    config: Any,
    symbols: Sequence[str],
    started_at: str,
    finished_at: str,
    cutoff: Mapping[str, Any],
    input_hashes: Mapping[str, str],
    registry_hashes: Mapping[str, str],
    code_hash: str,
    environment: Mapping[str, Any],
    artifacts: Mapping[str, str],
    resolved_params: Mapping[str, Any],
    rates: Mapping[str, Any],
    parent_run_id: str | None = None,
    folds: Mapping[str, Any] | None = None,
    fits: Mapping[str, Any] | None = None,
    seeds: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble the manifest document of one run (protocol 12.3)."""
    document: dict[str, Any] = {
        "protocol_version": config.protocol_version,
        "task": "task3",
        "stage": stage,
        "run_id": run_id,
        "parent_run_id": parent_run_id,
        "symbols": list(symbols),
        "config": {
            "path": str(config.path),
            "sha256": config.config_sha256,
            "python": config.python,
            "runtime": config.runtime.as_dict(),
        },
        "timestamps": {"started_at": started_at, "finished_at": finished_at},
        "cutoff": dict(cutoff),
        "hashes": {
            "inputs": dict(sorted(input_hashes.items())),
            "registries": dict(sorted(registry_hashes.items())),
            "code": code_hash,
            "environment": environment.get("env_sha256", NOT_APPLICABLE),
        },
        "folds": dict(folds) if folds is not None else {"status": NOT_APPLICABLE},
        "fits": dict(fits) if fits is not None else {"status": NOT_APPLICABLE},
        "seeds": dict(seeds)
        if seeds is not None
        else {"base_seed": config.base_seed, "derived": {}},
        "resolved_params": dict(resolved_params),
        "rates": dict(rates),
        "artifacts": dict(sorted(artifacts.items())),
        "environment": dict(environment),
    }
    missing = [key for key in REQUIRED_FIELDS if key not in document]
    if missing:
        raise ContractError(
            "run manifest is missing a required field",
            run_id=run_id,
            first_bad_key=missing[0],
            expected=list(REQUIRED_FIELDS),
            actual=sorted(document),
        )
    return document


def validate_manifest(document: Mapping[str, Any]) -> None:
    """Refuse a manifest that protocol 12.3 would call ``INVALID``."""
    missing = [key for key in REQUIRED_FIELDS if key not in document]
    if missing:
        raise ContractError(
            "run manifest is missing a required field",
            first_bad_key=missing[0],
            expected=list(REQUIRED_FIELDS),
            actual=sorted(str(key) for key in document),
        )
    for group in ("inputs", "registries"):
        if not document["hashes"].get(group):
            raise ContractError(
                "run manifest records no hash for a pinned group",
                first_bad_key=group,
                expected="at least one digest",
                actual="empty",
            )
