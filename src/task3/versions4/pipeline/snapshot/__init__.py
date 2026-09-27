"""Bounded S1 snapshot preparation (protocol §3.8 / S20, IMPLEMENTATION.md §2).

The originals hold one row group per file, so a bounded read cannot be proven
before decode (`Q01_BLOCKED`). This package copies the S1 calibration window
into read units whose bounds are provable from the path alone.

Nothing here normalises, imputes, de-duplicates, fills bars or converts a
timezone: it selects rows and copies fields verbatim.
"""

from .spec import SnapshotError, SnapshotSpec, validate
from .build import build
from .verify import require_ready, verify

__all__ = [
    "SnapshotError",
    "SnapshotSpec",
    "validate",
    "build",
    "verify",
    "require_ready",
]
