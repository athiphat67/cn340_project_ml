"""M4 configuration: the M2 wiring plus the registry that D-1..D-4 pinned.

The YAML wires a run. ``m4_specs.json`` holds the four values M3 left open and
is refused while unsigned — except for the rehearsal, whose scope scores no
validation day and exists to prove the machinery before the signature matters.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ..m2.config import TRAINING_PREFIX, M2Config
from ..m2.config import load_config as load_m2_config
from ..snapshot.spec import SnapshotError, sha256_file


@dataclass(frozen=True)
class M4Config:
    """Everything a run needs; attribute lookups fall through to the M2 config."""

    base: M2Config
    specs: dict[str, Any]
    specs_path: Path
    specs_sha256: str
    rehearsal_blocks: int

    def __getattr__(self, name: str) -> Any:
        return getattr(self.base, name)

    @property
    def is_rehearsal(self) -> bool:
        return self.base.scope == TRAINING_PREFIX

    @property
    def d1(self) -> dict[str, Any]:
        return self.specs["D1_sample_size"]

    @property
    def d2(self) -> dict[str, Any]:
        return self.specs["D2_competition"]

    @property
    def d3(self) -> dict[str, Any]:
        return self.specs["D3_spec_parameters"]

    @property
    def d4(self) -> dict[str, Any]:
        return self.specs["D4_decision_values"]

    @property
    def inner(self) -> dict[str, Any]:
        """Inner-CV layout, owned by m3_hypotheses.json and read from there."""
        return self.hypotheses["selection"]["inner_cv"]

    @property
    def mirrors(self) -> dict[str, Any]:
        return self.specs["values_mirrored_from_m3"]

    @property
    def acceptance_margin(self) -> float:
        """R1' — how far the inner winner must beat B1_DRIFT, in THB."""
        return float(self.mirrors["acceptance_margin_thb"])

    @property
    def hypotheses(self) -> dict[str, Any]:
        return self.specs["_m3"]


def load_config(path: Path) -> M4Config:
    path = Path(path)
    base = load_m2_config(path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))

    for key in ("m4_specs", "m3_hypotheses"):
        if key not in raw:
            raise SnapshotError("config", "an M4 registry path is absent", key=key)
    specs_path = Path(raw["m4_specs"])
    specs = json.loads(specs_path.read_text(encoding="utf-8"))
    specs["_m3"] = json.loads(Path(raw["m3_hypotheses"]).read_text(encoding="utf-8"))

    status = specs.get("status")
    if status != "PINNED" and base.scope != TRAINING_PREFIX:
        raise SnapshotError(
            "m4_specs",
            "the M4 registry is not signed; only the training-prefix rehearsal may run "
            "against a draft, because it scores no validation day",
            status=status, scope=base.scope)

    _assert_mirrors(specs)
    return M4Config(
        base=base,
        specs=specs,
        specs_path=specs_path,
        specs_sha256=sha256_file(specs_path),
        rehearsal_blocks=int(raw.get("rehearsal_blocks", 1)),
    )


def _assert_mirrors(specs: dict[str, Any]) -> None:
    """A mirrored number must still appear in the m3 sentence it was taken from.

    m3 states three of its values in prose. Parsing a sentence at run time is
    worse than mirroring the number, but a silent mirror can drift; this turns
    drift into a refusal instead of a wrong run.
    """
    mirrors = specs["values_mirrored_from_m3"]
    m3 = specs["_m3"]
    for key, source in (("acceptance_margin_thb", "acceptance_margin_source"),
                        ("fs10_membership_margin_thb", "fs10_membership_margin_source"),
                        ("v13_min_non_zero_rows", "v13_min_non_zero_rows_source")):
        node: Any = m3
        for step in mirrors[source].split("."):
            node = node[step]
        text = str(mirrors[key])
        if text.rstrip("0").rstrip(".") not in str(node) and text not in str(node):
            raise SnapshotError("m4_specs", "a mirrored m3 value has drifted",
                                key=key, mirror=mirrors[key], source=mirrors[source])
