"""Shared configuration, paths, run identity and logging for every Task 3 workload."""

from __future__ import annotations

import argparse
import logging
import logging.config
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pyarrow.parquet as parquet
import yaml
from dotenv import load_dotenv

from .utils import (
    build_run_manifest,
    file_sha256,
    json_bytes,
    load_json,
    resolve_code_version,
    write_new,
    write_run_manifest,
)


PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parents[2]
ENV_PATH = PACKAGE_DIR / ".env"
REQUIREMENTS_PATH = PACKAGE_DIR / "requirements_task3.txt"
DEFAULT_CONFIG_PATH = REPO_ROOT / "configs" / "default.yaml"
DEFAULT_SYMBOLS_PATH = REPO_ROOT / "configs" / "symbols.yaml"
DEFAULT_SPLIT_DIR = REPO_ROOT / "data" / "final_data" / "master-prices-v1-splits"
DEFAULT_OUTPUT_ROOT = REPO_ROOT / "data" / "processed" / "task3"

SEED_ENV_VAR = "TASK3_SEED"
LOG_LEVEL_ENV_VAR = "TASK3_LOG_LEVEL"
FALLBACK_SEED = 42
FALLBACK_LOG_LEVEL = "INFO"

RUN_ID_FORMAT = "%Y%m%dT%H%M%S%fZ"
LOGGER_NAME = "src.task3"
SPLITS = ("train", "valid", "test")
INTERVAL = "1d"
SHARED_REQUIREMENTS_LINE = "-r ../../../requirements.tasks.txt"
SCAFFOLD_PHASE = "scaffold"
DESIGN_PHASE = "design"

DEFAULT_ACCEPTANCE_ROOT = REPO_ROOT / "data" / "processed" / "acceptance"
FIELDS_MATRIX_FILENAME = "fields_at_cutoff_matrix.json"
CONTRACT_FILENAME = "contract_confirmation.json"
PRICE_FIELDS = ("open", "high", "low", "close", "volume")

# Values the team approved for Task 3. They are duplicated here on purpose: Phase 1
# has to *confirm* the contract, and a confirmation that reads its own expectation
# from the file under test would accept any future drift silently.
CONTRACT_EXPECTATIONS: dict[str, Any] = {
    "target_name": "same_day_raw_close",
    "target_type": "regression",
    "target_unit": "THB",
    "price_basis": "raw",
    "timezone": "Asia/Bangkok",
    "scheduled_time": "15:45:00",
    "deadline_exclusive": "16:00:00",
    "target_trade_date": "same_day",
    "require_complete_bars": True,
    "blind_test_start": "2026-09-26",
}

FIELD_GROUPS = {
    ("APPROVED", "next_prediction_day"): "usable_from_prior_bars",
    ("APPROVED", "calendar_date"): "join_key",
    ("APPROVED_GATE", "query_time"): "gate",
    ("APPROVED_AS_IDENTIFIER", "with_daily_bar"): "identifier",
    ("APPROVED_AUDIT", "with_daily_bar"): "audit_only",
}


def new_run_id(now: datetime | None = None) -> str:
    """Return a UTC RUN_ID in the ``YYYYMMDDTHHMMSSffffffZ`` data-pipeline format."""
    moment = now or datetime.now(UTC)
    return moment.astimezone(UTC).strftime(RUN_ID_FORMAT)


def load_env(env_path: Path = ENV_PATH) -> None:
    """Load Task 3 V1 environment variables from ``src/task3/versions1/.env`` if present.

    Existing process variables win, so a shell override stays authoritative and
    no secret ever needs to reach a config file.
    """
    load_dotenv(env_path, override=False)


def resolve_seed(override: int | None = None) -> int:
    """Resolve the seed from the CLI, then ``TASK3_SEED``, then the documented default."""
    if override is not None:
        return override
    raw = os.environ.get(SEED_ENV_VAR)
    if raw is None or raw.strip() == "":
        return FALLBACK_SEED
    try:
        return int(raw)
    except ValueError as error:
        raise ValueError(f"{SEED_ENV_VAR} must be an integer: {raw!r}") from error


def resolve_log_level(override: str | None = None) -> str:
    """Resolve the log level from the CLI, then ``TASK3_LOG_LEVEL``, then ``INFO``."""
    candidate = override or os.environ.get(LOG_LEVEL_ENV_VAR) or FALLBACK_LOG_LEVEL
    level = candidate.strip().upper()
    if level not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
        raise ValueError(f"Unsupported log level: {candidate!r}")
    return level


class RunIdFilter(logging.Filter):
    """Attach the current ``run_id`` to every record so logs stay auditable."""

    def __init__(self, run_id: str = "-") -> None:
        super().__init__()
        self.run_id = run_id

    def filter(self, record: logging.LogRecord) -> bool:
        """Stamp the record with this run's id and keep it."""
        record.run_id = self.run_id
        return True


def configure_logging(*, run_id: str, level: str = FALLBACK_LOG_LEVEL) -> logging.Logger:
    """Configure logging once, at the entry point, and return the Task 3 logger.

    Helper functions must not log: per Made With ML, the urge to log inside a
    utility is a sign the utility should be split, so only workflows log here.
    """
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "filters": {"run_id": {"()": RunIdFilter, "run_id": run_id}},
            "formatters": {
                "task3": {
                    "format": "%(asctime)s | %(levelname)-8s | %(name)s | run_id=%(run_id)s | %(message)s",
                    "datefmt": "%Y-%m-%dT%H:%M:%S%z",
                }
            },
            "handlers": {
                "console": {
                    "class": "logging.StreamHandler",
                    "stream": "ext://sys.stdout",
                    "formatter": "task3",
                    "filters": ["run_id"],
                    "level": level,
                }
            },
            "loggers": {LOGGER_NAME: {"handlers": ["console"], "level": level, "propagate": False}},
        }
    )
    return logging.getLogger(LOGGER_NAME)


def load_yaml(path: Path) -> dict[str, Any]:
    """Read a YAML mapping from disk."""
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError(f"Config file must contain a mapping: {path}")
    return loaded


def parse_date(value: str, *, field: str) -> date:
    """Parse an ISO date from config and name the offending field on failure."""
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field} must be an ISO date: {value!r}") from error


def parse_evaluation_splits(config: Mapping[str, Any]) -> dict[str, dict[str, date]]:
    """Read the approved train/valid/test windows without reinterpreting them.

    Boundary validation belongs to the released split artifact; Task 3 only
    mirrors the contract so no module has to hard-code a date.
    """
    raw = config.get("data", {}).get("evaluation_splits")
    if not isinstance(raw, dict):
        raise ValueError("Config must define data.evaluation_splits")
    windows: dict[str, dict[str, date]] = {}
    for split in SPLITS:
        item = raw.get(split)
        if not isinstance(item, dict):
            raise ValueError(f"Missing evaluation split config: {split}")
        windows[split] = {
            "start_date": parse_date(item.get("start_date"), field=f"{split}.start_date"),
            "end_date_exclusive": parse_date(
                item.get("end_date_exclusive"), field=f"{split}.end_date_exclusive"
            ),
        }
    return windows


@dataclass(frozen=True)
class Paths:
    """Every filesystem location Task 3 reads from or writes to."""

    repo_root: Path
    config_path: Path
    symbols_path: Path
    split_dir: Path
    output_root: Path

    def split_file(self, split: str) -> Path:
        """Return the released Parquet file for one evaluation split."""
        if split not in SPLITS:
            raise ValueError(f"Unknown split: {split!r}")
        return self.split_dir / f"{split}.parquet"

    def phase_dir(self, phase: str, run_id: str) -> Path:
        """Return the artifact directory of one phase run."""
        return self.output_root / phase / run_id


@dataclass(frozen=True)
class Task3Config:
    """Resolved configuration for a single Task 3 run."""

    run_id: str
    seed: int
    log_level: str
    code_version: str
    paths: Paths
    symbols: tuple[str, ...]
    intervals: tuple[str, ...]
    timezone: str
    canonical_price_basis: str
    evaluation_splits: Mapping[str, Mapping[str, date]]
    target: Mapping[str, Any]
    prediction: Mapping[str, Any]
    config_sha256: str
    symbols_sha256: str

    def output_dir(self, phase: str) -> Path:
        """Return this run's artifact directory for the given phase."""
        return self.paths.phase_dir(phase, self.run_id)


def load_task3_config(
    *,
    config_path: Path = DEFAULT_CONFIG_PATH,
    symbols_path: Path = DEFAULT_SYMBOLS_PATH,
    split_dir: Path = DEFAULT_SPLIT_DIR,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    run_id: str | None = None,
    seed: int | None = None,
    log_level: str | None = None,
    code_version: str | None = None,
    env_path: Path = ENV_PATH,
) -> Task3Config:
    """Load and validate everything a Task 3 workload needs before it runs.

    The shared contract in ``configs/`` is read-only for Task 3, so mismatches
    are raised here rather than worked around downstream.
    """
    load_env(env_path)
    config = load_yaml(config_path)
    symbols_config = load_yaml(symbols_path)

    data_section = config.get("data", {})
    symbols = tuple(data_section.get("symbols", ()))
    if not symbols:
        raise ValueError("Config must define data.symbols")
    declared = set(symbols_config.get("symbols", {}))
    if declared != set(symbols):
        raise ValueError(
            f"symbols.yaml does not match data.symbols: {sorted(declared)} != {sorted(symbols)}"
        )

    intervals = tuple(data_section.get("intervals", ()))
    if INTERVAL not in intervals:
        raise ValueError(f"Config must offer the {INTERVAL} interval: {intervals}")

    target = config.get("targets", {}).get("task3")
    if not isinstance(target, dict):
        raise ValueError("Config must define targets.task3")
    if target.get("type") != "regression":
        raise ValueError(f"targets.task3.type must be regression: {target.get('type')!r}")

    return Task3Config(
        run_id=run_id or new_run_id(),
        seed=resolve_seed(seed),
        log_level=resolve_log_level(log_level),
        code_version=resolve_code_version(code_version, repo_root=REPO_ROOT),
        paths=Paths(
            repo_root=REPO_ROOT,
            config_path=config_path,
            symbols_path=symbols_path,
            split_dir=split_dir,
            output_root=output_root,
        ),
        symbols=symbols,
        intervals=intervals,
        timezone=data_section.get("timezone", ""),
        canonical_price_basis=data_section.get("canonical_price_basis", ""),
        evaluation_splits=parse_evaluation_splits(config),
        target=target,
        prediction=config.get("prediction", {}),
        config_sha256=file_sha256(config_path),
        symbols_sha256=file_sha256(symbols_path),
    )


def build_arg_parser(description: str) -> argparse.ArgumentParser:
    """Build the argument parser every Task 3 module shares.

    A single parser keeps the CLI of later phases identical, so a run can be
    reproduced from its manifest without reading the module first.
    """
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--symbols-config", type=Path, default=DEFAULT_SYMBOLS_PATH)
    parser.add_argument("--split-dir", type=Path, default=DEFAULT_SPLIT_DIR)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--run-id", default=None, help="Reuse a RUN_ID instead of generating one")
    parser.add_argument("--code-version", default=None, help="Defaults to the current git HEAD")
    parser.add_argument("--seed", type=int, default=None, help=f"Overrides {SEED_ENV_VAR}")
    parser.add_argument("--log-level", default=None, help=f"Overrides {LOG_LEVEL_ENV_VAR}")
    return parser


def config_from_args(args: argparse.Namespace) -> Task3Config:
    """Build a :class:`Task3Config` from parsed command-line arguments."""
    return load_task3_config(
        config_path=args.config,
        symbols_path=args.symbols_config,
        split_dir=args.split_dir,
        output_root=args.output_root,
        run_id=args.run_id,
        seed=args.seed,
        log_level=args.log_level,
        code_version=args.code_version,
    )


def scaffold_checks(config: Task3Config) -> tuple[dict[str, bool], list[str]]:
    """Verify the Phase 0 environment assumptions and report any warning."""
    requirements = REQUIREMENTS_PATH.read_text(encoding="utf-8")
    declared = [
        line.strip()
        for line in requirements.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    checks = {
        "python_3_11": sys.version_info[:2] == (3, 11),
        "shared_requirements_included": SHARED_REQUIREMENTS_LINE in declared,
        "no_task3_only_dependency": declared == [SHARED_REQUIREMENTS_LINE],
        "config_readable": config.config_sha256 != "",
        "split_dir_present": config.paths.split_dir.is_dir(),
        "split_files_present": all(
            config.paths.split_file(split).is_file() for split in SPLITS
        ),
    }
    warnings: list[str] = []
    if not checks["python_3_11"]:
        warnings.append(f"Expected Python 3.11, found {sys.version.split()[0]}")
    if not checks["split_dir_present"] or not checks["split_files_present"]:
        warnings.append(f"Split dataset not found at {config.paths.split_dir}")
    return checks, warnings


def latest_acceptance_dir(root: Path = DEFAULT_ACCEPTANCE_ROOT) -> Path:
    """Return the newest point-in-time acceptance run that carries the field matrix.

    RUN_IDs are UTC timestamps, so the newest directory is the last one in sort order.
    """
    candidates = sorted(
        directory
        for directory in root.glob("*")
        if (directory / FIELDS_MATRIX_FILENAME).is_file()
    )
    if not candidates:
        raise FileNotFoundError(f"No {FIELDS_MATRIX_FILENAME} found under {root}")
    return candidates[-1]


def group_fields_at_cutoff(matrix: Mapping[str, Mapping[str, Any]]) -> dict[str, list[str]]:
    """Group every dataset field by what Task 3 may do with it at the 15:45 cutoff."""
    groups: dict[str, list[str]] = {
        "usable_from_prior_bars": [],
        "join_key": [],
        "gate": [],
        "identifier": [],
        "audit_only": [],
        "forbidden": [],
        "not_present": [],
        "unclassified": [],
    }
    for field, entry in matrix.items():
        status = entry.get("status")
        available_when = entry.get("available_when")
        if status == "NOT_APPROVED":
            group = "forbidden"
        elif status == "NOT_PRESENT":
            group = "not_present"
        elif status == "AUDIT_ONLY":
            group = "audit_only"
        else:
            group = FIELD_GROUPS.get((status, available_when), "unclassified")
        groups[group].append(field)
    return {group: sorted(fields) for group, fields in groups.items()}


def read_v1_schema_fields(path: Path) -> list[str]:
    """Return the column names of a released split file without loading its rows."""
    return list(parquet.read_schema(path).names)


def contract_checks(
    *,
    config: Task3Config,
    groups: Mapping[str, list[str]],
    schema_fields: list[str] | None,
) -> dict[str, bool]:
    """Check the loaded config and field matrix against the approved contract."""
    target = config.target
    prediction = config.prediction
    windows = config.evaluation_splits
    blind_test = prediction.get("blind_test", {})
    expected = CONTRACT_EXPECTATIONS
    return {
        "target_matches_contract": (
            target.get("name") == expected["target_name"]
            and target.get("type") == expected["target_type"]
            and target.get("unit") == expected["target_unit"]
        ),
        "price_basis_is_raw": config.canonical_price_basis == expected["price_basis"],
        "cutoff_matches_contract": (
            prediction.get("scheduled_time") == expected["scheduled_time"]
            and prediction.get("deadline_exclusive") == expected["deadline_exclusive"]
            and prediction.get("target_trade_date") == expected["target_trade_date"]
        ),
        "require_complete_bars": prediction.get("require_complete_bars") is True,
        "splits_are_contiguous": (
            windows["train"]["end_date_exclusive"] == windows["valid"]["start_date"]
            and windows["valid"]["end_date_exclusive"] == windows["test"]["start_date"]
        ),
        "test_ends_where_blind_test_starts": (
            windows["test"]["end_date_exclusive"].isoformat()
            == blind_test.get("start_date")
            == expected["blind_test_start"]
        ),
        "timezone_matches_contract": config.timezone == expected["timezone"],
        "price_fields_are_prior_bar_only": all(
            field in groups["usable_from_prior_bars"] for field in PRICE_FIELDS
        ),
        "adjusted_close_forbidden": "adjusted_close" in groups["forbidden"],
        "adjusted_close_absent_from_v1_schema": (
            schema_fields is not None and "adjusted_close" not in schema_fields
        ),
        "no_fundamental_fields": "fundamental_fields" in groups["not_present"],
        "every_field_classified": not groups["unclassified"],
    }


def build_contract_confirmation(
    *,
    config: Task3Config,
    matrix_path: Path,
    matrix: Mapping[str, Mapping[str, Any]],
    schema_path: Path | None,
    schema_fields: list[str] | None,
) -> dict[str, Any]:
    """Build the Phase 1 confirmation that freezes what Task 3 may use at the cutoff."""
    groups = group_fields_at_cutoff(matrix)
    checks = contract_checks(config=config, groups=groups, schema_fields=schema_fields)
    return {
        "run_id": config.run_id,
        "phase": "phase-1-design",
        "sources": {
            str(config.paths.config_path): config.config_sha256,
            str(config.paths.symbols_path): config.symbols_sha256,
            str(matrix_path): file_sha256(matrix_path),
            **({str(schema_path): file_sha256(schema_path)} if schema_path else {}),
        },
        "contract": {
            "target": dict(config.target),
            "price_basis": config.canonical_price_basis,
            "symbols": list(config.symbols),
            "intervals": list(config.intervals),
            "timezone": config.timezone,
            "prediction": {
                "scheduled_time": config.prediction.get("scheduled_time"),
                "deadline_exclusive": config.prediction.get("deadline_exclusive"),
                "target_trade_date": config.prediction.get("target_trade_date"),
                "require_complete_bars": config.prediction.get("require_complete_bars"),
                "blind_test": dict(config.prediction.get("blind_test", {})),
            },
            "evaluation_splits": {
                split: {
                    "start_date": window["start_date"].isoformat(),
                    "end_date_exclusive": window["end_date_exclusive"].isoformat(),
                }
                for split, window in config.evaluation_splits.items()
            },
        },
        "fields_at_cutoff": groups,
        "v1_schema_fields": schema_fields,
        "schema_fields_not_in_matrix": (
            sorted(set(schema_fields) - set(matrix)) if schema_fields is not None else None
        ),
        "checks": checks,
        "design_constraints": [
            "At 15:45 no bar of the prediction day exists, so every feature must come from"
            " completed prior daily bars only.",
            "adjusted_close is NOT_APPROVED and absent from the V1 schema; it may be neither"
            " feature nor target.",
            "The dataset carries no fundamental field; any future one must be joined on"
            " publication time, not period end.",
            "is_complete is a gate: a row enters the pipeline only when it is true.",
            "retrieved_at and raw_record_id are lineage only and must never become features.",
            "Trading rows are not evenly spaced, so lags are row-based and must be read as"
            " previous trading days, not calendar days.",
            "Schema columns the matrix does not classify are dataset metadata and lineage;"
            " they stay non-features until the team classifies them explicitly.",
        ],
    }


def run_scaffold(config: Task3Config, logger: logging.Logger) -> int:
    """Phase 0 workload: prove the scaffold works by writing a run manifest."""
    started = datetime.now(UTC)
    output_dir = config.output_dir(SCAFFOLD_PHASE)
    logger.info(
        "workload=%s config=%s split_dir=%s output=%s seed=%s",
        SCAFFOLD_PHASE,
        config.paths.config_path,
        config.paths.split_dir,
        output_dir,
        config.seed,
    )

    checks, warnings = scaffold_checks(config)
    if all(checks.values()):
        status = "PASS"
    elif checks["shared_requirements_included"] and checks["no_task3_only_dependency"]:
        status = "PASS_WITH_WARNINGS"
    else:
        status = "FAIL"

    manifest = build_run_manifest(
        run_id=config.run_id,
        phase="phase-0-scaffold",
        code_version=config.code_version,
        config_sha256=config.config_sha256,
        inputs={
            str(config.paths.config_path): config.config_sha256,
            str(config.paths.symbols_path): config.symbols_sha256,
            str(REQUIREMENTS_PATH): file_sha256(REQUIREMENTS_PATH),
        },
        outputs={},
        seed=config.seed,
        status=status,
        warnings=warnings,
        extra={
            "symbols": list(config.symbols),
            "intervals": list(config.intervals),
            "target": dict(config.target),
            "checks": checks,
            "note": "Scaffold run writes only this manifest, so outputs is empty by design.",
        },
    )
    manifest_path = write_run_manifest(output_dir, manifest)
    elapsed = (datetime.now(UTC) - started).total_seconds()
    logger.info(
        "workload=%s status=%s manifest=%s elapsed_seconds=%.3f",
        SCAFFOLD_PHASE,
        status,
        manifest_path,
        elapsed,
    )
    print(manifest_path)
    return 0 if status != "FAIL" else 1


def run_design(
    config: Task3Config,
    logger: logging.Logger,
    *,
    acceptance_dir: Path | None = None,
    acceptance_root: Path = DEFAULT_ACCEPTANCE_ROOT,
) -> int:
    """Phase 1 workload: confirm the approved contract and freeze cutoff availability."""
    started = datetime.now(UTC)
    output_dir = config.output_dir(DESIGN_PHASE)
    source_dir = acceptance_dir or latest_acceptance_dir(acceptance_root)
    matrix_path = source_dir / FIELDS_MATRIX_FILENAME
    train_path = config.paths.split_file("train")
    logger.info(
        "workload=%s acceptance_dir=%s matrix=%s output=%s",
        DESIGN_PHASE,
        source_dir,
        matrix_path,
        output_dir,
    )

    matrix = load_json(matrix_path)
    warnings: list[str] = []
    schema_path: Path | None = train_path if train_path.is_file() else None
    schema_fields = read_v1_schema_fields(train_path) if schema_path else None
    if schema_path is None:
        warnings.append(f"Released split file not found, schema unverified: {train_path}")

    confirmation = build_contract_confirmation(
        config=config,
        matrix_path=matrix_path,
        matrix=matrix,
        schema_path=schema_path,
        schema_fields=schema_fields,
    )
    checks = confirmation["checks"]
    contract_ok = all(
        value for name, value in checks.items() if name != "adjusted_close_absent_from_v1_schema"
    )
    if all(checks.values()):
        status = "PASS"
    elif contract_ok and schema_path is None:
        status = "PASS_WITH_WARNINGS"
    else:
        status = "FAIL"
        warnings.append(
            "Contract confirmation failed: "
            + ", ".join(sorted(name for name, value in checks.items() if not value))
        )

    contract_path = output_dir / CONTRACT_FILENAME
    write_new(contract_path, json_bytes(confirmation))
    manifest = build_run_manifest(
        run_id=config.run_id,
        phase="phase-1-design",
        code_version=config.code_version,
        config_sha256=config.config_sha256,
        inputs={
            str(config.paths.config_path): config.config_sha256,
            str(config.paths.symbols_path): config.symbols_sha256,
            str(matrix_path): file_sha256(matrix_path),
            **({str(train_path): file_sha256(train_path)} if schema_path else {}),
        },
        outputs={CONTRACT_FILENAME: file_sha256(contract_path)},
        seed=config.seed,
        status=status,
        warnings=warnings,
        extra={"checks": checks, "acceptance_dir": str(source_dir)},
    )
    manifest_path = write_run_manifest(output_dir, manifest)
    elapsed = (datetime.now(UTC) - started).total_seconds()
    logger.info(
        "workload=%s status=%s contract=%s manifest=%s elapsed_seconds=%.3f",
        DESIGN_PHASE,
        status,
        contract_path,
        manifest_path,
        elapsed,
    )
    print(contract_path)
    return 0 if status != "FAIL" else 1


def main() -> int:
    """Run one scaffold-level workload: Phase 0 evidence or Phase 1 contract confirmation."""
    parser = build_arg_parser(__doc__ or "Task 3 scaffold")
    parser.add_argument(
        "--phase",
        choices=(SCAFFOLD_PHASE, DESIGN_PHASE),
        default=SCAFFOLD_PHASE,
        help="scaffold writes Phase 0 evidence; design writes the Phase 1 contract",
    )
    parser.add_argument(
        "--acceptance-dir",
        type=Path,
        default=None,
        help="Point-in-time acceptance run to read; defaults to the newest one",
    )
    args = parser.parse_args()
    config = config_from_args(args)
    logger = configure_logging(run_id=config.run_id, level=config.log_level)
    if args.phase == DESIGN_PHASE:
        return run_design(config, logger, acceptance_dir=args.acceptance_dir)
    return run_scaffold(config, logger)


if __name__ == "__main__":
    raise SystemExit(main())
