"""A synthetic I1-I7 universe the whole pipeline can be run against.

The fixture is generated, never copied from the real data: ``tests/fixtures``
may not carry row-level ``S2_SEALED`` values (core_structure section 9), and a
generated universe is also the only kind whose leaks are known in advance.

What it contains, and why each part is shaped that way:

* **the bar grid is real** — 10:00-12:30 and 14:30-16:30 in ten-minute bars, so
  twenty-five of them end at or before ``c_t = 15:59``. The session must still
  be observed to close at 16:30 or every day would look like an unpublished
  early close and ``E4`` would empty the population (protocol 3.6);
* **every day carries a ``closing_label`` bar** ending at 16:40 — the answer.
  Step 4 of protocol 4.2 has to drop it, and the gates of protocol 10 have
  something to catch when it does not;
* **the registries are the real ones**: the session schedule and the feature
  registry are read from the repository, and the split and completeness
  registries are built by their own one-shot builders.

``build_repo`` returns everything a stage needs; :func:`run_build` and
:func:`run_audit` drive the CLI the way a person would.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Mapping, Sequence

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from src.task3.versions3.pipeline import cli, paths as pipeline_paths
from src.task3.versions3.pipeline.config import load_frozen_config
from src.task3.versions3.pipeline.contracts import sha256_file
from src.task3.versions3.pipeline.io import registries, writers

BANGKOK = "Asia/Bangkok"
SYMBOLS: tuple[str, ...] = ("ADVANC", "KBANK")
FIRST_DAY = date(2021, 1, 4)
#: Enough eligible rows for the three synthetic fit blocks of ``T10-G3``
#: (3 x 60 after the warmup the split registry applies).
N_DAYS = 300
PRICE_TYPE = pa.decimal128(18, 4)
BASES: Mapping[str, Decimal] = {"ADVANC": Decimal("180.00"), "KBANK": Decimal("130.00")}
PEER_BASES: Mapping[str, Decimal] = {"BBL": Decimal("150.00"), "KTB": Decimal("20.00")}

#: Bar endpoints of one full regime-A day.
BAR_ENDS: tuple[time, ...] = tuple(
    [(datetime(2021, 1, 4, 10, 0) + timedelta(minutes=10 * step)).time() for step in range(16)]
    + [(datetime(2021, 1, 4, 14, 30) + timedelta(minutes=10 * step)).time() for step in range(13)]
)


def trading_days(first: date = FIRST_DAY, count: int = N_DAYS) -> list[date]:
    days: list[date] = []
    day = first
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def stamp(day: date, moment: time) -> pd.Timestamp:
    return pd.Timestamp(
        year=day.year,
        month=day.month,
        day=day.day,
        hour=moment.hour,
        minute=moment.minute,
        tz=BANGKOK,
    )


def bar_records(symbol: str, days: Sequence[date], base: Decimal) -> list[dict[str, Any]]:
    """One symbol's 10m bars, including the post-cutoff answer bar."""
    rows: list[dict[str, Any]] = []
    price = base
    for index, day in enumerate(days):
        for step, end in enumerate(BAR_ENDS):
            price = price + Decimal("0.01") * Decimal((index + step) % 7 - 3)
            rows.append(
                {
                    "symbol": symbol,
                    "trade_date": day,
                    "timestamp": stamp(day, end) - pd.Timedelta(minutes=10),
                    "bar_end": stamp(day, end),
                    "session": "morning" if end < time(13, 0) else "afternoon",
                    "open": price,
                    "high": price + Decimal("0.05"),
                    "low": price - Decimal("0.05"),
                    "close": price,
                }
            )
        rows.append(
            {
                "symbol": symbol,
                "trade_date": day,
                "timestamp": stamp(day, time(16, 30)),
                "bar_end": stamp(day, time(16, 40)),
                "session": "closing_label",
                "open": price,
                "high": price + Decimal("0.05"),
                "low": price - Decimal("0.05"),
                "close": price + Decimal("0.02"),
            }
        )
    return rows


BAR_SCHEMA = pa.schema(
    [
        ("symbol", pa.large_string()),
        ("trade_date", pa.date32()),
        ("timestamp", pa.timestamp("us", tz=BANGKOK)),
        ("bar_end", pa.timestamp("us", tz=BANGKOK)),
        ("session", pa.large_string()),
        ("open", PRICE_TYPE),
        ("high", PRICE_TYPE),
        ("low", PRICE_TYPE),
        ("close", PRICE_TYPE),
    ]
)

LABEL_SCHEMA = pa.schema(
    [
        ("symbol", pa.large_string()),
        ("trade_date", pa.date32()),
        ("source", pa.large_string()),
        ("close", PRICE_TYPE),
    ]
)


def bar_frame(symbol: str, days: Sequence[date] | None = None) -> pd.DataFrame:
    """The bar frame of one symbol, as the loaders would hand it over."""
    days = list(days or trading_days())
    return pd.DataFrame.from_records(bar_records(symbol, days, BASES[symbol]))


def label_records(days: Sequence[date]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for symbol, base in BASES.items():
        for index, day in enumerate(days):
            rows.append(
                {
                    "symbol": symbol,
                    "trade_date": day,
                    "source": "setsmart_eod",
                    "close": base + Decimal("0.01") * Decimal(index % 11),
                }
            )
    return rows


def _write_config(root: Path, digests: Mapping[str, str]) -> Path:
    path = root / "src/task3/versions3/configs/frozen_task3_v3.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    body = [
        "protocol_version: task3-v3",
        'python: "3.11"',
        "registries:",
        f"  split:            {{path: registries/split_registry.json, sha256: {digests['split']}}}",
        f"  fold:             {{path: registries/split_registry.json, sha256: {digests['split_fold']}}}",
        f"  feature:          {{path: registries/feature_registry.yaml, sha256: {digests['feature']}}}",
        f"  session_schedule: {{path: registries/session_schedule_registry.json, sha256: {digests['schedule']}}}",
        f"  completeness:     {{path: registries/completeness_policy.json, sha256: {digests['completeness']}}}",
        "inputs:",
        f"  I1: {{path: inputs/ADVANC.parquet, sha256: {digests['I1']}}}",
        f"  I2: {{path: inputs/KBANK.parquet, sha256: {digests['I2']}}}",
        f"  I3: {{path: inputs/labels.parquet, sha256: {digests['I3']}}}",
        f"  I4: {{path: inputs/ca_ledger.json, sha256: {digests['I4']}}}",
        f"  I5: {{path: inputs/holidays.csv, sha256: {digests['I5']}}}",
        f"  I6: {{path: inputs/BBL.parquet, sha256: {digests['I6']}}}",
        f"  I7: {{path: inputs/KTB.parquet, sha256: {digests['I7']}}}",
        "runtime: {tz: Asia/Bangkok, n_jobs: 1, dtype: float64}",
        "seeds:   {base_seed: 3403}",
        "symbols: [ADVANC, KBANK]",
        "",
    ]
    path.write_text("\n".join(body), encoding="utf-8")
    return path


@dataclass(frozen=True)
class SyntheticRepo:
    """A repository root the stages can be pointed at."""

    root: Path
    config_path: Path
    days: tuple[date, ...]
    split_registry: Any

    def artifacts(self, name: str) -> Path:
        return self.root / name


def build_repo(root: Path, *, days: Sequence[date] | None = None) -> SyntheticRepo:
    """Write a complete synthetic repository under ``root``."""
    root = Path(root)
    (root / ".git").mkdir(parents=True, exist_ok=True)
    (root / "inputs").mkdir(parents=True, exist_ok=True)
    (root / "registries").mkdir(parents=True, exist_ok=True)

    days = list(days or trading_days())
    for symbol in SYMBOLS:
        pq.write_table(
            pa.Table.from_pandas(
                pd.DataFrame.from_records(bar_records(symbol, days, BASES[symbol])),
                schema=BAR_SCHEMA,
                preserve_index=False,
            ),
            root / f"inputs/{symbol}.parquet",
        )
    for symbol, base in PEER_BASES.items():
        pq.write_table(
            pa.Table.from_pandas(
                pd.DataFrame.from_records(bar_records(symbol, days, base)),
                schema=BAR_SCHEMA,
                preserve_index=False,
            ),
            root / f"inputs/{symbol}.parquet",
        )
    pq.write_table(
        pa.Table.from_pandas(
            pd.DataFrame.from_records(label_records(days)),
            schema=LABEL_SCHEMA,
            preserve_index=False,
        ),
        root / "inputs/labels.parquet",
    )
    (root / "inputs/ca_ledger.json").write_text(
        json.dumps({"status": "FIXTURE", "events": []}), encoding="utf-8"
    )
    (root / "inputs/holidays.csv").write_text("date\n2022-01-03\n", encoding="utf-8")

    repo = pipeline_paths.repo_root(Path(__file__))
    (root / "registries/session_schedule_registry.json").write_text(
        (repo / "src/task3/versions3/registries/session_schedule_registry.json").read_text(
            encoding="utf-8"
        ),
        encoding="utf-8",
    )
    (root / "registries/feature_registry.yaml").write_text(
        (repo / "src/task3/versions3/docs/feature_registry.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    digests = {
        "I1": sha256_file(root / "inputs/ADVANC.parquet"),
        "I2": sha256_file(root / "inputs/KBANK.parquet"),
        "I3": sha256_file(root / "inputs/labels.parquet"),
        "I4": sha256_file(root / "inputs/ca_ledger.json"),
        "I5": sha256_file(root / "inputs/holidays.csv"),
        "I6": sha256_file(root / "inputs/BBL.parquet"),
        "I7": sha256_file(root / "inputs/KTB.parquet"),
        "feature": sha256_file(root / "registries/feature_registry.yaml"),
        "schedule": sha256_file(root / "registries/session_schedule_registry.json"),
        "split": "DEFINED_NOT_BUILT",
        "split_fold": "DEFINED_NOT_BUILT",
        "completeness": "DEFINED_NOT_BUILT",
    }
    config = load_frozen_config(_write_config(root, digests))
    schedule, _ = registries.load_session_schedule(
        root / "registries/session_schedule_registry.json"
    )
    split_result = writers.write_json(
        root / "registries/split_registry.json",
        registries.build_split_registry(
            config, schedule=schedule, root=root, created_at="2026-09-02T00:00:00Z"
        ),
    )
    completeness_result = writers.write_json(
        root / "registries/completeness_policy.json",
        registries.build_completeness_policy(
            config, schedule=schedule, root=root, created_at="2026-09-02T00:00:00Z"
        ),
    )
    digests["split"] = split_result.sha256
    digests["completeness"] = completeness_result.sha256
    config_path = _write_config(root, digests)
    return SyntheticRepo(
        root=root,
        config_path=config_path,
        days=tuple(days),
        split_registry=registries.load_split_registry(root / "registries/split_registry.json"),
    )


def run_build(repo: SyntheticRepo, *, artifacts: str = "artifacts") -> Path:
    """Run stage ``build`` and return its RUN_ID directory."""
    code = cli.main(
        [
            "build",
            "--config",
            str(repo.config_path),
            "--root",
            str(repo.root),
            "--artifacts-root",
            str(repo.root / artifacts),
        ]
    )
    if code != 0:
        raise AssertionError(f"stage build failed with exit code {code}")
    return sorted((repo.root / artifacts).iterdir())[-1]


def run_audit(
    repo: SyntheticRepo,
    parent_run_id: str,
    *,
    artifacts: str = "artifacts",
    extra: Sequence[str] = (),
) -> int:
    """Run stage ``audit`` against ``parent_run_id`` and return its exit code."""
    return cli.main(
        [
            "audit",
            "--config",
            str(repo.config_path),
            "--root",
            str(repo.root),
            "--artifacts-root",
            str(repo.root / artifacts),
            "--parent-run-id",
            parent_run_id,
            *extra,
        ]
    )
