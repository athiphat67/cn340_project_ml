"""The only place in the project that creates a seed (protocol 12.1).

Protocol 12.1 fixes ``base_seed = 3403`` and derives the per-run seed as an
unsigned 32-bit integer from the SHA-256 of the canonical string

    task3-v3|symbol|config_id|model_variant|block_id|stage

Both the base seed and every derived seed are recorded in the run manifest.
``np.random.seed()`` at module or global scope is banned: an estimator that
needs ``random_state`` receives it from :func:`derive_seed` and from nowhere
else (core_structure section 8).
"""

from __future__ import annotations

import hashlib
from typing import Any

from . import PROTOCOL_VERSION
from .errors import ContractError

BASE_SEED = 3403
SEED_FIELDS = ("symbol", "config_id", "model_variant", "block_id", "stage")
SEPARATOR = "|"
UINT32_MODULUS = 2**32


def _check_field(name: str, value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ContractError(
            "seed field must be a non-empty string",
            first_bad_key=name,
            expected="non-empty string",
            actual=value,
        )
    if SEPARATOR in value:
        raise ContractError(
            "seed field must not contain the canonical separator",
            first_bad_key=name,
            expected=f"value without {SEPARATOR!r}",
            actual=value,
        )
    return value


def seed_string(
    symbol: str, config_id: str, model_variant: str, block_id: str, stage: str
) -> str:
    """Return the canonical seed string of protocol 12.1."""
    values = (symbol, config_id, model_variant, block_id, stage)
    checked = [_check_field(name, value) for name, value in zip(SEED_FIELDS, values)]
    return SEPARATOR.join([PROTOCOL_VERSION, *checked])


def derive_seed(
    symbol: str, config_id: str, model_variant: str, block_id: str, stage: str
) -> int:
    """Derive the uint32 seed for one (symbol, config, variant, block, stage)."""
    digest = hashlib.sha256(
        seed_string(symbol, config_id, model_variant, block_id, stage).encode("utf-8")
    ).digest()
    return int.from_bytes(digest[:4], "big") % UINT32_MODULUS


def seed_record(
    symbol: str, config_id: str, model_variant: str, block_id: str, stage: str
) -> dict[str, Any]:
    """Return the manifest record holding both base and derived seed."""
    canonical = seed_string(symbol, config_id, model_variant, block_id, stage)
    return {
        "base_seed": BASE_SEED,
        "seed_string": canonical,
        "derived_seed": derive_seed(symbol, config_id, model_variant, block_id, stage),
    }
