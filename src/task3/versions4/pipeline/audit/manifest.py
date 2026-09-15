"""Manifest validation for the audit (IMPLEMENTATION.md §4.2).

A draft manifest, a revision that drifts from the config, an unresolved binding
or a digest that no longer matches all stop the audit before any check reports.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..snapshot.spec import sha256_file
from .config import AuditConfig
from .reader import Blocker

REQUIRED_FIELDS = ("status", "protocol_revision", "scope", "audit_train_start",
                   "audit_train_end", "row_read_authorized", "inputs")


def load_manifest(path: Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def validate_manifest(cfg: AuditConfig, manifest: dict[str, Any]) -> Blocker | None:
    missing = [field for field in REQUIRED_FIELDS if field not in manifest]
    if missing:
        return Blocker("Q02", "MANIFEST_INCOMPLETE", f"missing fields: {sorted(missing)}")
    if manifest["status"] != "APPROVED":
        return Blocker("Q02", "MANIFEST_NOT_APPROVED", f"status is {manifest['status']}")
    if manifest["row_read_authorized"] is not True:
        return Blocker("Q02", "ROWS_NOT_AUTHORISED", "the manifest does not authorise row reads")
    if manifest["protocol_revision"] != cfg.protocol_revision:
        return Blocker("Q02", "REVISION_DRIFT",
                       f"manifest {manifest['protocol_revision']} vs config {cfg.protocol_revision}")
    if manifest["scope"] != cfg.scope:
        return Blocker("Q02", "SCOPE_MISMATCH", f"manifest scope is {manifest['scope']}")
    if (str(manifest["audit_train_start"]), str(manifest["audit_train_end"])) != (
            cfg.audit_train_start.isoformat(), cfg.audit_train_end.isoformat()):
        return Blocker("Q02", "BOUNDS_MISMATCH", "manifest bounds differ from the config bounds")

    for entry in manifest["inputs"]:
        path = Path(entry["path"])
        if not path.exists():
            return Blocker("Q02", "INPUT_MISSING", f"{entry['role']} input is absent")
        if entry.get("path_hash_binding") == "PENDING":
            return Blocker("Q02", "BINDING_UNRESOLVED",
                           f"{entry['role']} still has an unresolved path to hash binding")
        if sha256_file(path) != entry["sha256"]:
            return Blocker("Q02", "DIGEST_MISMATCH", f"{entry['role']} input changed since approval")
    return None
