"""Load and validate the frozen run configuration (core_structure section 7).

The config file holds **pointers and policy only**: registry and input paths
with their SHA-256 pins, runtime policy, the base seed and the symbol list.
Split dates, fold boundaries, the 0.8 completeness threshold, feature caps and
estimator hyperparameters are *not* config — they live in the registry artifacts
and in the protocol, and are read from there (core_structure rule 2).

The config identity is the SHA-256 of its canonical form (protocol 12.1): a
different config hash is a different run.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

from . import PROTOCOL_VERSION
from . import runtime as runtime_module
from .contracts import (
    PIN_STATE_PINNED,
    UNBUILT_PIN_STATES,
    Pin,
    load_yaml,
    normalize_hash,
    sha256_canonical,
    verify_pins,
)
from .errors import ContractError
from .seeds import BASE_SEED

REQUIRED_TOP_LEVEL: tuple[str, ...] = (
    "protocol_version",
    "python",
    "registries",
    "inputs",
    "runtime",
    "seeds",
    "symbols",
)
REQUIRED_REGISTRIES: tuple[str, ...] = ("split", "fold", "feature", "session_schedule")
REQUIRED_INPUTS: tuple[str, ...] = ("I1", "I2", "I3", "I4", "I5", "I6", "I7")

#: Keys that would move a scientific rule into config. Their presence anywhere in
#: the file is a contract violation (core_structure section 7).
FORBIDDEN_KEYS: frozenset[str] = frozenset(
    {
        "splits",
        "split_dates",
        "start_date",
        "end_date",
        "folds",
        "fold_dates",
        "embargo",
        "embargo_days",
        "purge",
        "purge_days",
        "fit_block",
        "block_size",
        "warmup_days",
        "expected_bars",
        "completeness_threshold",
        "threshold",
        "feature_cap",
        "caps",
        "features",
        "hyperparameters",
        "hyperparams",
        "model_params",
        "params",
        "budget",
        "metrics",
    }
)


@dataclass(frozen=True)
class RuntimePolicy:
    tz: str
    n_jobs: int
    dtype: str

    def as_dict(self) -> dict[str, Any]:
        return {"tz": self.tz, "n_jobs": self.n_jobs, "dtype": self.dtype}


@dataclass(frozen=True)
class FrozenConfig:
    """Immutable view of ``configs/frozen_task3_v3.yaml``."""

    path: Path
    protocol_version: str
    python: str
    registries: Mapping[str, Pin]
    inputs: Mapping[str, Pin]
    runtime: RuntimePolicy
    base_seed: int
    symbols: tuple[str, ...]
    config_sha256: str
    raw: Mapping[str, Any]

    def pins(self) -> tuple[Pin, ...]:
        """Every *verifiable* artifact of this config, in name order.

        Registries that protocol 1.4 still lists as ``NOT_CREATED`` /
        ``DEFINED_NOT_BUILT`` are reported by :attr:`unbuilt` instead; they carry
        no digest, so verifying them is meaningless until they exist.
        """
        return tuple(
            sorted(
                (
                    pin
                    for pin in (*self.inputs.values(), *self.registries.values())
                    if pin.is_pinned
                ),
                key=lambda pin: pin.name,
            )
        )

    @property
    def unbuilt(self) -> tuple[Pin, ...]:
        """Registries declared in the config but not built yet (protocol 1.4)."""
        return tuple(
            sorted(
                (pin for pin in self.registries.values() if not pin.is_pinned),
                key=lambda pin: pin.name,
            )
        )

    def verify_pins(
        self, root: Path | None = None, *, require_pinned: bool = False
    ) -> dict[str, str]:
        """Verify I1-I7 and the registries; a mismatch stops the run (protocol 3.10).

        ``require_pinned=True`` additionally refuses to run while any registry is
        still unbuilt — the state every stage from ``build`` onward needs.
        """
        if require_pinned and self.unbuilt:
            missing = self.unbuilt[0]
            raise ContractError(
                "registry is declared but not built yet",
                first_bad_key=missing.name,
                expected=PIN_STATE_PINNED,
                actual=missing.state,
            )
        return verify_pins(self.pins(), root=root)

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "protocol_version": self.protocol_version,
            "python": self.python,
            "config_sha256": self.config_sha256,
            "symbols": list(self.symbols),
            "base_seed": self.base_seed,
            "runtime": self.runtime.as_dict(),
            "registries": {
                name: {
                    "path": str(pin.path),
                    "sha256": pin.sha256 if pin.is_pinned else pin.state,
                }
                for name, pin in sorted(self.registries.items())
            },
            "inputs": {
                name: {"path": str(pin.path), "sha256": pin.sha256}
                for name, pin in sorted(self.inputs.items())
            },
        }


def _require_mapping(payload: Any, key: str) -> Mapping[str, Any]:
    if not isinstance(payload, Mapping):
        raise ContractError(
            "config section must be a mapping",
            first_bad_key=key,
            expected="mapping",
            actual=type(payload).__name__,
        )
    return payload


def _forbidden_scan(payload: Any, trail: tuple[str, ...] = ()) -> None:
    """Reject rule-bearing keys anywhere in the config tree."""
    if isinstance(payload, Mapping):
        for key, value in payload.items():
            name = str(key)
            if name in FORBIDDEN_KEYS:
                raise ContractError(
                    "rule-bearing key is not allowed in config",
                    first_bad_key=".".join((*trail, name)),
                    expected="value read from registry artifact or protocol",
                    actual=name,
                )
            _forbidden_scan(value, (*trail, name))
    elif isinstance(payload, (list, tuple)):
        for index, value in enumerate(payload):
            _forbidden_scan(value, (*trail, str(index)))


def _pins(
    section: Mapping[str, Any],
    required: tuple[str, ...],
    role: str,
    *,
    allow_unbuilt: bool = False,
) -> dict[str, Pin]:
    pins: dict[str, Pin] = {}
    for name in required:
        if name not in section:
            raise ContractError(
                "config section is missing a required entry",
                first_bad_key=f"{role}.{name}",
                expected=list(required),
                actual=sorted(str(key) for key in section),
            )
    for key in sorted(str(key) for key in section):
        entry = section[key]
        if not isinstance(entry, Mapping) or "path" not in entry or "sha256" not in entry:
            raise ContractError(
                "pin entry needs both path and sha256",
                first_bad_key=f"{role}.{key}",
                expected="{path, sha256}",
                actual=entry,
            )
        declared = str(entry["sha256"])
        if allow_unbuilt and declared in UNBUILT_PIN_STATES:
            pins[key] = Pin(
                name=f"{role}:{key}",
                path=Path(str(entry["path"])),
                sha256="",
                role=role,
                state=declared,
            )
            continue
        pins[key] = Pin(
            name=f"{role}:{key}",
            path=Path(str(entry["path"])),
            sha256=normalize_hash(entry["sha256"], name=f"{role}.{key}"),
            role=role,
            state=PIN_STATE_PINNED,
        )
    return pins


def _runtime_policy(section: Mapping[str, Any]) -> RuntimePolicy:
    expected = {
        "tz": runtime_module.TIMEZONE,
        "n_jobs": runtime_module.N_JOBS,
        "dtype": runtime_module.DTYPE,
    }
    for key, want in expected.items():
        if key not in section:
            raise ContractError(
                "runtime policy is missing a pinned field",
                first_bad_key=f"runtime.{key}",
                expected=want,
                actual=None,
            )
        if section[key] != want:
            raise ContractError(
                "runtime policy does not match protocol 12.1",
                first_bad_key=f"runtime.{key}",
                expected=want,
                actual=section[key],
            )
    return RuntimePolicy(
        tz=str(section["tz"]), n_jobs=int(section["n_jobs"]), dtype=str(section["dtype"])
    )


def _symbols(payload: Any) -> tuple[str, ...]:
    if not isinstance(payload, (list, tuple)) or not payload:
        raise ContractError(
            "symbols must be a non-empty list",
            first_bad_key="symbols",
            expected="list of symbols",
            actual=payload,
        )
    symbols = tuple(str(symbol) for symbol in payload)
    if len(set(symbols)) != len(symbols):
        raise ContractError(
            "symbols must be unique",
            first_bad_key="symbols",
            expected="unique symbols",
            actual=list(symbols),
        )
    for symbol in symbols:
        if not symbol.isalnum() or not symbol.isupper():
            raise ContractError(
                "symbol must be an uppercase alphanumeric ticker",
                first_bad_key="symbols",
                expected="uppercase alphanumeric",
                actual=symbol,
            )
    return symbols


def load_frozen_config(
    path: Path | str, *, expected_protocol_version: str = PROTOCOL_VERSION
) -> FrozenConfig:
    """Load, validate and hash the frozen config; any violation stops the run."""
    path = Path(path)
    payload = load_yaml(path)
    payload = _require_mapping(payload, str(path))

    missing = [key for key in REQUIRED_TOP_LEVEL if key not in payload]
    if missing:
        raise ContractError(
            "config is missing required sections",
            first_bad_key=missing[0],
            expected=list(REQUIRED_TOP_LEVEL),
            actual=sorted(str(key) for key in payload),
        )

    _forbidden_scan(payload)

    protocol_version = str(payload["protocol_version"])
    if protocol_version != expected_protocol_version:
        raise ContractError(
            "config belongs to a different protocol version",
            first_bad_key="protocol_version",
            expected=expected_protocol_version,
            actual=protocol_version,
        )

    python = str(payload["python"])
    required_python = ".".join(str(part) for part in runtime_module.REQUIRED_PYTHON)
    if python != required_python:
        raise ContractError(
            "config pins the wrong python version",
            first_bad_key="python",
            expected=required_python,
            actual=python,
        )

    seeds_section = _require_mapping(payload["seeds"], "seeds")
    if "base_seed" not in seeds_section:
        raise ContractError(
            "config is missing the base seed",
            first_bad_key="seeds.base_seed",
            expected=BASE_SEED,
            actual=None,
        )
    base_seed = seeds_section["base_seed"]
    if base_seed != BASE_SEED:
        raise ContractError(
            "base seed is fixed by protocol 12.1",
            first_bad_key="seeds.base_seed",
            expected=BASE_SEED,
            actual=base_seed,
        )

    registries = _pins(
        _require_mapping(payload["registries"], "registries"),
        REQUIRED_REGISTRIES,
        "registry",
        allow_unbuilt=True,
    )
    inputs = _pins(_require_mapping(payload["inputs"], "inputs"), REQUIRED_INPUTS, "input")

    return FrozenConfig(
        path=path,
        protocol_version=protocol_version,
        python=python,
        registries=MappingProxyType(registries),
        inputs=MappingProxyType(inputs),
        runtime=_runtime_policy(_require_mapping(payload["runtime"], "runtime")),
        base_seed=int(base_seed),
        symbols=_symbols(payload["symbols"]),
        config_sha256=sha256_canonical(payload),
        raw=MappingProxyType(dict(payload)),
    )
