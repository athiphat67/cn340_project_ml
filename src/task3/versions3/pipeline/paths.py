"""RUN_ID directories, artifact names and the no-overwrite guard.

core_structure section 6 owns the layout; protocol 12.3 owns the rule that large
artifacts live under ``artifacts/task3/v3/<RUN_ID>/`` (gitignored, immutable)
while small governance records stay under ``src/task3/versions3/records/`` and
are committed. Overwriting an existing RUN_ID or artifact is never allowed:
``writers.py`` (M1) writes to ``.tmp`` and ``os.replace``, and every destination
passes through :func:`guard_new_file` first.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .errors import ArtifactExistsError, ContractError

#: Stage names and their order (protocol 12.2). Semantics may not change here.
STAGES: tuple[str, ...] = (
    "build",
    "audit",
    "develop",
    "confirm-predict",
    "confirm-score",
    "deploy-predict",
)

ARTIFACT_SUBPATH = Path("artifacts") / "task3" / "v3"
VERSION_SUBPATH = Path("src") / "task3" / "versions3"
RECORDS_SUBPATH = VERSION_SUBPATH / "records"
CONFIGS_SUBPATH = VERSION_SUBPATH / "configs"

RUN_ID_PATTERN = re.compile(
    r"^(?P<stamp>\d{8}T\d{6}Z)-(?P<stage>[a-z-]+)-(?P<code_hash>[0-9a-f]{8})$"
)
_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_]*$")
_BLOCK_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.]*$")
_TRADE_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_STAMP_FORMAT = "%Y%m%dT%H%M%SZ"


def check_stage(stage: str) -> str:
    if stage not in STAGES:
        raise ContractError(
            "unknown stage",
            first_bad_key="stage",
            expected=list(STAGES),
            actual=stage,
        )
    return stage


def _token(name: str, value: str) -> str:
    """Validate one artifact-name token; keeps separators and paths unambiguous."""
    if not isinstance(value, str) or not _TOKEN_PATTERN.match(value):
        raise ContractError(
            "artifact name token is not allowed",
            first_bad_key=name,
            expected="alphanumeric token, underscores allowed",
            actual=value,
        )
    return value


def _block_token(value: str) -> str:
    """Validate registry block IDs such as ``FB1.1`` for artifact names."""
    if not isinstance(value, str) or not _BLOCK_TOKEN_PATTERN.match(value):
        raise ContractError(
            "artifact block token is not allowed",
            first_bad_key="block_id",
            expected="alphanumeric block token; underscores and dots allowed",
            actual=value,
        )
    return value


def repo_root(start: Path | None = None) -> Path:
    """Walk up from ``start`` to the repository root (the directory with .git)."""
    current = Path(start or __file__).resolve()
    for candidate in [current, *current.parents]:
        if (candidate / ".git").exists():
            return candidate
    raise ContractError(
        "repository root not found",
        first_bad_key="repo_root",
        expected="a parent directory containing .git",
        actual=str(current),
    )


def artifact_root(root: Path | None = None) -> Path:
    return (Path(root) if root is not None else repo_root()) / ARTIFACT_SUBPATH


def records_root(root: Path | None = None) -> Path:
    return (Path(root) if root is not None else repo_root()) / RECORDS_SUBPATH


def make_run_id(stage: str, code_hash: str, *, now: datetime | None = None) -> str:
    """Build ``<UTC ISO basic>-<stage>-<code_hash8>`` (core_structure section 6)."""
    check_stage(stage)
    digest = str(code_hash).strip().lower()
    if len(digest) < 8 or not re.match(r"^[0-9a-f]{8}", digest):
        raise ContractError(
            "code hash must start with 8 lowercase hex characters",
            first_bad_key="code_hash",
            expected="[0-9a-f]{8}",
            actual=code_hash,
        )
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    stamp = moment.astimezone(timezone.utc).strftime(_STAMP_FORMAT)
    return f"{stamp}-{stage}-{digest[:8]}"


def parse_run_id(run_id: str) -> tuple[datetime, str, str]:
    """Return ``(utc_timestamp, stage, code_hash)`` or stop the run."""
    match = RUN_ID_PATTERN.match(str(run_id))
    if match is None:
        raise ContractError(
            "run id does not match the naming contract",
            first_bad_key="run_id",
            expected="<UTC ISO basic>-<stage>-<code_hash8>",
            actual=run_id,
        )
    stage = check_stage(match.group("stage"))
    stamp = datetime.strptime(match.group("stamp"), _STAMP_FORMAT).replace(
        tzinfo=timezone.utc
    )
    return stamp, stage, match.group("code_hash")


def guard_new_file(path: Path) -> Path:
    """Refuse to hand back a path that already exists (protocol 12.3)."""
    path = Path(path)
    if path.exists():
        raise ArtifactExistsError(
            "artifact already exists and artifacts are immutable",
            first_bad_key=str(path),
            expected="path does not exist",
            actual="present",
        )
    return path


@dataclass(frozen=True)
class RunPaths:
    """Every artifact path of one RUN_ID (core_structure section 6)."""

    run_id: str
    stage: str
    root: Path

    @property
    def manifest(self) -> Path:
        return self.root / "run_manifest.json"

    @property
    def gate_report(self) -> Path:
        return self.root / "gate_report.json"

    @property
    def build_report(self) -> Path:
        return self.root / "build_report.json"

    @property
    def models_dir(self) -> Path:
        return self.root / "models"

    @property
    def transforms_dir(self) -> Path:
        return self.root / "transforms"

    @property
    def blind_dir(self) -> Path:
        return self.root / "blind"

    @staticmethod
    def sidecar(path: Path) -> Path:
        """Return the ``.sha256`` sidecar of an artifact."""
        path = Path(path)
        return path.with_name(path.name + ".sha256")

    def sample(self, symbol: str) -> Path:
        return self.root / f"sample_{_token('symbol', symbol)}.parquet"

    def features(self, symbol: str) -> Path:
        return self.root / f"features_{_token('symbol', symbol)}.parquet"

    def predictions(self, symbol: str, config_id: str, model_variant: str) -> Path:
        key = self._run_key(symbol, config_id, model_variant)
        return self.root / f"predictions_{key}.parquet"

    def row_scores(self, symbol: str, config_id: str, model_variant: str) -> Path:
        key = self._run_key(symbol, config_id, model_variant)
        return self.root / f"row_scores_{key}.parquet"

    def metrics(self, symbol: str, config_id: str, model_variant: str) -> Path:
        key = self._run_key(symbol, config_id, model_variant)
        return self.root / f"metrics_{key}.json"

    def model(self, symbol: str, config_id: str, block_id: str) -> Path:
        return self.models_dir / f"{self._block_key(symbol, config_id, block_id)}.joblib"

    def transform(self, symbol: str, config_id: str, block_id: str) -> Path:
        return self.transforms_dir / f"{self._block_key(symbol, config_id, block_id)}.joblib"

    def s2_predictions(self) -> Path:
        return self.root / "s2_predictions.parquet"

    def s2_scores(self) -> Path:
        return self.root / "s2_scores.parquet"

    def confirmation_report(self) -> Path:
        return self.root / "confirmation_report.json"

    def blind_prediction(self, trade_date: str) -> Path:
        if not _TRADE_DATE_PATTERN.match(str(trade_date)):
            raise ContractError(
                "trade date must be ISO YYYY-MM-DD",
                first_bad_key="trade_date",
                expected="YYYY-MM-DD",
                actual=trade_date,
            )
        return self.blind_dir / str(trade_date) / "prediction.json"

    @staticmethod
    def _run_key(symbol: str, config_id: str, model_variant: str) -> str:
        return "_".join(
            (
                _token("symbol", symbol),
                _token("config_id", config_id),
                _token("model_variant", model_variant),
            )
        )

    @staticmethod
    def _block_key(symbol: str, config_id: str, block_id: str) -> str:
        return "_".join(
            (
                _token("symbol", symbol),
                _token("config_id", config_id),
                _block_token(block_id),
            )
        )


def run_paths(artifacts_root: Path, run_id: str) -> RunPaths:
    """Describe the paths of an existing or future RUN_ID directory."""
    _, stage, _ = parse_run_id(run_id)
    return RunPaths(run_id=run_id, stage=stage, root=Path(artifacts_root) / run_id)


def create_run_dir(artifacts_root: Path, run_id: str) -> RunPaths:
    """Create the RUN_ID directory exclusively; an existing one stops the run."""
    paths = run_paths(artifacts_root, run_id)
    paths.root.parent.mkdir(parents=True, exist_ok=True)
    try:
        paths.root.mkdir()
    except FileExistsError as error:
        raise ArtifactExistsError(
            "run directory already exists; RUN_ID must be unique",
            run_id=run_id,
            first_bad_key=str(paths.root),
            expected="new directory",
            actual="present",
        ) from error
    return paths
