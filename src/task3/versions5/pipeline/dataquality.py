"""DQ01-DQ10 data readiness gates that must pass before any Task 3 v5 baseline runs.

The phase writes one frozen scoring manifest.  ``phase0`` re-derives the same
population independently and refuses to run when the two disagree, so the
manifest is a checkable contract rather than a comment.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from .dayfacts import PIT_FACTS, RETROSPECTIVE_FACTS, build_day_facts
from .features import FEATURE_NAMES, build_f0_dataset
from .folds import generate_expanding_folds
from .gates import verify_price_basis, verify_timestamp_semantics
from .snapshot import load_development_table


REQUIRED_INTRADAY_COLUMNS = (
    "timestamp", "bar_end", "trade_date", "symbol", "market", "currency", "interval",
    "open", "high", "low", "close", "volume", "tick_volume", "session",
    "is_set_trading_window", "is_complete",
)
REQUIRED_DAILY_COLUMNS = (
    "trade_date", "symbol", "market", "currency", "interval",
    "open", "high", "low", "close", "volume",
)
PRICE_COLUMNS = ("open", "high", "low", "close")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def code_digests() -> dict[str, str]:
    """Per-module digests of the v5 pipeline package.

    Recorded per module rather than as one rollup so that adding a later phase's
    runner does not invalidate the provenance of a run that never imported it.
    """
    return {
        module.name: hashlib.sha256(module.read_bytes()).hexdigest()
        for module in sorted(Path(__file__).parent.glob("*.py"))
    }


def _floats(frame: pd.DataFrame, columns) -> pd.DataFrame:
    out = frame.copy()
    for column in columns:
        out[column] = out[column].astype(float)
    return out


def _quantiles(values: pd.Series, points=(0.01, 0.05, 0.5, 0.9, 0.95, 0.99)) -> dict[str, float]:
    clean = pd.Series(values).astype(float).dropna()
    if clean.empty:
        return {}
    summary = {f"p{int(round(point * 100)):02d}": float(clean.quantile(point)) for point in points}
    summary |= {
        "min": float(clean.min()),
        "max": float(clean.max()),
        "mean": float(clean.mean()),
        "std": float(clean.std(ddof=1)) if len(clean) > 1 else 0.0,
        "count": int(len(clean)),
    }
    return summary


def eligible_dates_digest(dates: list[date]) -> str:
    return hashlib.sha256("\n".join(day.isoformat() for day in dates).encode()).hexdigest()


def derive_eligible_population(
    config: dict[str, Any],
    intraday: dict[str, pa.Table],
    daily_frame: pd.DataFrame,
    *,
    cutoff: time,
    window: tuple[date, date],
) -> tuple[pd.DataFrame, list[date], dict[str, pd.DataFrame], list[date]]:
    """Single definition of the scoring population, shared by the DQ phase and Phase 0.

    Eligibility uses only facts a live system would hold at the cutoff, plus label
    availability and daily warm-up depth. Retrospective quality classes are reported
    but never remove a session, so the population cannot depend on the outcome.
    """
    rules = config["data_quality"]
    required_prior = config["eligibility"]["required_prior_official_closes"]
    facts = pd.concat([
        build_day_facts(table.to_pandas(), daily_frame, symbol=symbol, cutoff=cutoff, rules=rules)
        for symbol, table in intraday.items()
    ], ignore_index=True)
    facts = facts[(facts["trade_date"] >= window[0]) & (facts["trade_date"] <= window[1])].reset_index(drop=True)

    qualified = facts[(facts["pit_class"] == "OK") & (facts["prior_official_closes"] >= required_prior)]
    per_symbol = {symbol: set(group["trade_date"]) for symbol, group in qualified.groupby("symbol")}
    if set(per_symbol) != set(intraday):
        raise ValueError("a symbol has no qualifying session in the development window")
    eligible = sorted(set.intersection(*per_symbol.values()))

    datasets = {}
    for symbol, table in intraday.items():
        frame = build_f0_dataset(table.to_pandas(), daily_frame, symbol=symbol, cutoff=cutoff)
        frame = frame[frame["trade_date"].isin(eligible)].dropna(subset=[*FEATURE_NAMES, "official_close"])
        datasets[symbol] = frame.sort_values("trade_date").reset_index(drop=True)
    complete = sorted(set.intersection(*(set(frame["trade_date"]) for frame in datasets.values())))
    dropped_incomplete = sorted(set(eligible) - set(complete))
    datasets = {symbol: frame[frame["trade_date"].isin(complete)].reset_index(drop=True)
                for symbol, frame in datasets.items()}
    return facts, complete, datasets, dropped_incomplete


@dataclass(frozen=True)
class FrozenContext:
    """Everything a phase runner may read, already checked against the frozen manifests."""

    config: dict[str, Any]
    config_path: Path
    cutoff: time
    symbols: list[str]
    dates: list[date]
    datasets: dict[str, pd.DataFrame]
    facts: pd.DataFrame
    folds: list[dict[str, Any]]
    daily_manifest: dict[str, Any]
    scoring_manifest: dict[str, Any]
    scoring_manifest_path: Path
    fold_manifest_path: Path
    eligible_dates_digest: str
    loaded_paths: list[str]
    dropped_for_incomplete_f0: list[date]


def load_frozen_context(config_path: Path) -> FrozenContext:
    """Load development data and refuse to continue unless it matches every frozen manifest.

    Phase 0 and Phase 1 share this so the population, folds and digests they act on
    cannot drift apart, and so a runner can never quietly score a different set of rows.
    """
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    development_root = Path(config["data"]["snapshot_root"]) / "development"
    symbols = list(config["data"]["symbols"])
    cutoff = time.fromisoformat(config["prediction"]["information_cutoff"])

    loaded_paths: list[str] = []
    intraday = {}
    for symbol in symbols:
        path = development_root / f"intraday_{symbol}.parquet"
        intraday[symbol] = load_development_table(path)
        loaded_paths.append(str(path))
    daily_path = development_root / "official_daily.parquet"
    daily_table = load_development_table(daily_path)
    loaded_paths.append(str(daily_path))

    scoring_manifest_path = Path(config["data_quality"]["scoring_manifest"])
    scoring_manifest = json.loads(scoring_manifest_path.read_text(encoding="utf-8"))
    if scoring_manifest["status"] != "PASS":
        raise ValueError(f"DATA READINESS is {scoring_manifest['status']}; no phase may run")

    facts, dates, datasets, dropped = derive_eligible_population(
        config, intraday, daily_table.to_pandas(), cutoff=cutoff,
        window=(date.fromisoformat(config["periods"]["development_start"]),
                date.fromisoformat(config["periods"]["development_end"])),
    )
    digest = eligible_dates_digest(dates)
    if digest != scoring_manifest["eligible_dates_sha256"]:
        raise ValueError(
            "Re-derived scoring population does not match the frozen manifest "
            f"({digest} != {scoring_manifest['eligible_dates_sha256']})"
        )
    for symbol, frame in datasets.items():
        if frame["trade_date"].tolist() != dates:
            raise ValueError(f"{symbol} F0 complete-case dates differ from the frozen population")

    folds = generate_expanding_folds(
        dates,
        initial_train_sessions=config["folds"]["initial_train_sessions"],
        fold_count=config["folds"]["validation_fold_count"],
    )
    fold_manifest_path = Path(config["folds"]["manifest_path"])
    frozen = json.loads(fold_manifest_path.read_text(encoding="utf-8"))["folds"]
    mismatched = [
        fold["fold_id"] for fold, reference in zip(folds, frozen, strict=True)
        if [fold["train_start"], fold["train_end"]] != reference["train_dates"]
        or [fold["validation_start"], fold["validation_end"]] != reference["validation_dates"]
    ]
    if mismatched:
        raise ValueError(f"Folds {mismatched} differ from the frozen fold manifest")

    return FrozenContext(
        config=config, config_path=config_path, cutoff=cutoff, symbols=symbols,
        dates=dates, datasets=datasets, facts=facts, folds=folds,
        daily_manifest=json.loads(
            Path(config["data"]["official_daily"]["manifest_path"]).read_text(encoding="utf-8")
        ),
        scoring_manifest=scoring_manifest, scoring_manifest_path=scoring_manifest_path,
        fold_manifest_path=fold_manifest_path, eligible_dates_digest=digest,
        loaded_paths=loaded_paths, dropped_for_incomplete_f0=dropped,
    )


# --------------------------------------------------------------------------- DQ01

def dq01_source_contract(config: dict[str, Any], snapshot_manifest: dict[str, Any],
                         daily_manifest: dict[str, Any], intraday: dict[str, pa.Table],
                         daily: pa.Table) -> dict[str, Any]:
    findings: list[str] = []
    sources = {}
    for symbol, spec in config["data"]["intraday"].items():
        path = Path(spec["path"])
        actual = _sha256(path) if path.exists() else None
        pinned = snapshot_manifest["sources"][f"intraday_{symbol}"]["source_sha256"]
        if actual != spec["sha256"]:
            findings.append(f"intraday {symbol} sha256 differs from the pinned config value")
        if pinned != spec["sha256"]:
            findings.append(f"intraday {symbol} sha256 differs from the snapshot manifest")
        table = intraday[symbol]
        scalars = {
            column: sorted(set(table[column].to_pylist()))
            for column in ("market", "currency", "interval", "source", "symbol")
        }
        for column, expected in (("interval", ["1m"]), ("market", ["SET"]),
                                 ("currency", ["THB"]), ("symbol", [symbol])):
            if scalars[column] != expected:
                findings.append(f"intraday {symbol}.{column} = {scalars[column]}, expected {expected}")
        sources[f"intraday_{symbol}"] = {
            "path": str(path), "sha256": actual, "matches_config": actual == spec["sha256"],
            "matches_snapshot_manifest": pinned == spec["sha256"],
            "timezone": str(table.schema.field("bar_end").type.tz),
            "timestamp_semantics": "bar_end = timestamp + 1 minute (verified in DQ02)",
            "price_basis": "raw_unadjusted (MetaTrader raw quotes; verified against the label in DQ08)",
            "scalars": scalars,
            "date_coverage": [str(min(table["trade_date"].to_pylist())), str(max(table["trade_date"].to_pylist()))],
            "rows": table.num_rows,
        }
    daily_path = Path(config["data"]["official_daily"]["path"])
    daily_sha = _sha256(daily_path) if daily_path.exists() else None
    if daily_sha != config["data"]["official_daily"]["sha256"]:
        findings.append("official daily sha256 differs from the pinned config value")
    if daily_manifest.get("output_sha256") != config["data"]["official_daily"]["sha256"]:
        findings.append("official daily sha256 differs from its release manifest")
    basis = verify_price_basis(daily_manifest)
    if not basis["passed"]:
        findings.append(f"official daily price basis is {basis['actual']}, expected raw_unadjusted")
    if daily_manifest.get("release_kind") != "model_ready_final" or not daily_manifest.get("release_approved"):
        findings.append("official daily release is not an approved final release")
    sources["official_daily"] = {
        "path": str(daily_path), "sha256": daily_sha,
        "matches_config": daily_sha == config["data"]["official_daily"]["sha256"],
        "release": daily_manifest.get("dataset_version"),
        "canonical_price_basis": daily_manifest.get("canonical_price_basis"),
        "adjusted_price_policy": daily_manifest.get("adjusted_price_policy"),
        "seam": daily_manifest.get("seam"),
        "source_precedence": daily_manifest.get("source_precedence"),
        "timezone": str(daily.schema.field("timestamp").type.tz),
        "date_coverage": [str(min(daily["trade_date"].to_pylist())), str(max(daily["trade_date"].to_pylist()))],
        "rows": daily.num_rows,
    }
    return {"gate": "DQ01_SOURCE_CONTRACT", "passed": not findings,
            "findings": findings, "sources": sources}


# --------------------------------------------------------------------------- DQ02

def _invariants(frame: pd.DataFrame, key: list[str], label: str) -> dict[str, Any]:
    priced = _floats(frame, [*PRICE_COLUMNS, "volume"])
    violations = {
        "low_above_open": int((priced["low"] > priced["open"]).sum()),
        "open_above_high": int((priced["open"] > priced["high"]).sum()),
        "low_above_close": int((priced["low"] > priced["close"]).sum()),
        "close_above_high": int((priced["close"] > priced["high"]).sum()),
        "low_above_high": int((priced["low"] > priced["high"]).sum()),
        "non_positive_price": int((priced[list(PRICE_COLUMNS)] <= 0).any(axis=1).sum()),
        "negative_volume": int((priced["volume"] < 0).sum()),
        "non_finite": int((~np.isfinite(priced[[*PRICE_COLUMNS, "volume"]].to_numpy())).sum()),
        "null_values": int(frame[[*key, *PRICE_COLUMNS, "volume"]].isna().sum().sum()),
        "duplicate_key": int(frame.duplicated(subset=key).sum()),
        "duplicate_full_row": int(frame.duplicated().sum()),
    }
    return {"scope": label, "rows": int(len(frame)), "violations": violations,
            "zero_volume_rows": int((priced["volume"] == 0).sum()),
            "passed": all(count == 0 for count in violations.values())}


def dq02_schema_invariants(intraday: dict[str, pa.Table], daily: pa.Table) -> dict[str, Any]:
    findings: list[str] = []
    scopes = []
    for symbol, table in intraday.items():
        missing = sorted(set(REQUIRED_INTRADAY_COLUMNS) - set(table.column_names))
        if missing:
            findings.append(f"intraday {symbol} missing columns {missing}")
        semantics = verify_timestamp_semantics(table)
        if not semantics["passed"]:
            findings.append(f"intraday {symbol} failed timestamp semantics: {semantics}")
        frame = table.to_pandas()
        report = _invariants(frame, ["symbol", "bar_end"], f"intraday_{symbol}")
        report["timestamp_semantics"] = semantics
        report["duplicate_bar_start"] = int(frame.duplicated(subset=["symbol", "timestamp"]).sum())
        if not report["passed"] or report["duplicate_bar_start"]:
            findings.append(f"intraday {symbol} invariant violations: {report['violations']}")
        scopes.append(report)
    missing = sorted(set(REQUIRED_DAILY_COLUMNS) - set(daily.column_names))
    if missing:
        findings.append(f"official daily missing columns {missing}")
    daily_frame = daily.to_pandas()
    report = _invariants(daily_frame, ["symbol", "trade_date"], "official_daily")
    if not report["passed"]:
        findings.append(f"official daily invariant violations: {report['violations']}")
    scopes.append(report)
    return {"gate": "DQ02_SCHEMA_INVARIANTS", "passed": not findings,
            "findings": findings, "scopes": scopes,
            "policy": "detect and classify only; no row is deleted by this gate"}


# --------------------------------------------------------------------------- DQ03-DQ05

def dq03_calendar_sessions(facts: pd.DataFrame, daily: pa.Table, window: tuple[date, date]) -> dict[str, Any]:
    findings: list[str] = []
    frame = daily.to_pandas()
    inside = frame[(frame["trade_date"] >= window[0]) & (frame["trade_date"] <= window[1])]
    per_symbol = {symbol: set(group["trade_date"]) for symbol, group in inside.groupby("symbol")}
    calendars_agree = len(set(map(frozenset, per_symbol.values()))) == 1
    if not calendars_agree:
        findings.append("official daily calendars differ between symbols")
    for symbol, group in facts.groupby("symbol"):
        missing = per_symbol[symbol] - set(group["trade_date"])
        if missing:
            findings.append(f"{symbol} official sessions without an intraday day-fact row: {sorted(missing)}")
    flagged = facts[facts["pit_class"] != "OK"]
    return {
        "gate": "DQ03_CALENDAR_SESSION",
        "passed": not findings,
        "findings": findings,
        "official_sessions_in_window": {symbol: len(days) for symbol, days in per_symbol.items()},
        "symbol_calendars_identical": calendars_agree,
        "pit_class_counts": facts["pit_class"].value_counts().to_dict(),
        "retrospective_class_counts": facts["retrospective_class"].value_counts().to_dict(),
        "flagged_sessions": flagged[
            ["symbol", "trade_date", "pit_class", "retrospective_class", "bars_pre_cutoff",
             "first_bar_end_pre_cutoff", "last_bar_end_pre_cutoff", "origin_staleness_minutes",
             "first_bar_lateness_minutes", "largest_internal_gap_minutes",
             "volume_reconciliation_ratio"]
        ].astype({"trade_date": str}).to_dict("records"),
        "calendar_source": (
            "No point-in-time SET half-day/halt calendar is published to this project, so each "
            "session is classified from the pinned data itself: point-in-time facts decide "
            "eligibility, volume reconciliation only separates a halt from a feed outage."
        ),
    }


def dq04_intraday_completeness(facts: pd.DataFrame, rules: dict[str, Any]) -> dict[str, Any]:
    findings = []
    buckets = {}
    for symbol, group in facts.groupby("symbol"):
        fill = group["minute_fill_ratio"]
        buckets[symbol] = {
            ">=0.99": int((fill >= 0.99).sum()), "0.95-0.99": int(((fill >= 0.95) & (fill < 0.99)).sum()),
            "0.90-0.95": int(((fill >= 0.90) & (fill < 0.95)).sum()), "<0.90": int((fill < 0.90).sum()),
        }
    outages = facts[facts["largest_internal_gap_minutes"] > rules["max_internal_gap_minutes"]]
    shared = outages.groupby("trade_date")["symbol"].nunique()
    both = sorted(str(day) for day in shared[shared == facts["symbol"].nunique()].index)
    return {
        "gate": "DQ04_INTRADAY_COMPLETENESS",
        "passed": True,
        "findings": findings,
        "minute_grid_note": (
            "MetaTrader emits a 1-minute bar only when the minute traded, so a missing grid minute "
            "is normally no-trade, not a hole in the feed. Completeness is judged by the longest "
            "internal gap and by volume reconciliation, not by the fill ratio."
        ),
        "minute_fill_buckets": buckets,
        "minute_fill_ratio": {symbol: _quantiles(group["minute_fill_ratio"])
                              for symbol, group in facts.groupby("symbol")},
        "largest_internal_gap_minutes": {symbol: _quantiles(group["largest_internal_gap_minutes"])
                                         for symbol, group in facts.groupby("symbol")},
        "sessions_over_gap_threshold": outages[
            ["symbol", "trade_date", "largest_internal_gap_minutes", "first_bar_lateness_minutes",
             "origin_staleness_minutes", "volume_reconciliation_ratio", "retrospective_class"]
        ].astype({"trade_date": str}).to_dict("records"),
        "outage_affects_every_symbol_on": both,
    }


def dq05_cutoff_origin(facts: pd.DataFrame, rules: dict[str, Any]) -> dict[str, Any]:
    staleness = facts["origin_staleness_minutes"]
    buckets = {
        "0": int((staleness == 0).sum()), "1": int((staleness == 1).sum()),
        "2-5": int(((staleness >= 2) & (staleness <= 5)).sum()),
        "6-15": int(((staleness >= 6) & (staleness <= 15)).sum()),
        "16-30": int(((staleness >= 16) & (staleness <= 30)).sum()),
        ">30": int((staleness > 30).sum()), "no_origin": int(staleness.isna().sum()),
    }
    sensitivity = {}
    total_dates = facts["trade_date"].nunique()
    for threshold in (1, 2, 3, 5, 10, 15, 20, 25, 30, 60):
        bad = set(facts.loc[staleness.isna() | (staleness > threshold), "trade_date"])
        sensitivity[str(threshold)] = total_dates - len(bad)
    return {
        "gate": "DQ05_CUTOFF_ORIGIN_QUALITY",
        "passed": True,
        "findings": [],
        "rule": f"origin_staleness_minutes <= {rules['max_origin_staleness_minutes']}",
        "rule_basis": (
            "The contract is a 15:59 -> official close forecast. An origin more than a quarter of "
            "an hour old changes the horizon materially, so it is a different task."
        ),
        "staleness_buckets_symbol_days": buckets,
        "staleness_quantiles": {symbol: _quantiles(group["origin_staleness_minutes"])
                                for symbol, group in facts.groupby("symbol")},
        "eligible_dates_by_threshold": sensitivity,
        "observed_staleness_values": sorted(int(v) for v in staleness.dropna().unique()),
    }


# --------------------------------------------------------------------------- DQ06 / DQ08

def dq06_label_quality(facts: pd.DataFrame, daily: pa.Table, window: tuple[date, date],
                       tick_decimals: int = 2) -> dict[str, Any]:
    findings = []
    frame = _floats(daily.to_pandas(), [*PRICE_COLUMNS, "volume"])
    inside = frame[(frame["trade_date"] >= window[0]) & (frame["trade_date"] <= window[1])]
    duplicates = int(inside.duplicated(subset=["symbol", "trade_date"]).sum())
    if duplicates:
        findings.append(f"{duplicates} duplicate (symbol, trade_date) label rows")
    missing = int(inside["close"].isna().sum())
    non_positive = int((inside["close"] <= 0).sum())
    off_grid = int((np.abs(inside["close"] * 10 ** tick_decimals
                           - np.round(inside["close"] * 10 ** tick_decimals)) > 1e-6).sum())
    for label, count in (("missing", missing), ("non_positive", non_positive), ("off_tick_grid", off_grid)):
        if count:
            findings.append(f"{count} official closes are {label}")
    outside_range = int((~inside["close"].between(inside["low"], inside["high"])).sum())
    if outside_range:
        findings.append(f"{outside_range} official closes fall outside their own daily high/low")
    audited = facts[facts["has_atc_bar"]]
    mismatch = audited[audited["atc_equals_official_close"] != True]  # noqa: E712
    if len(mismatch):
        findings.append(f"{len(mismatch)} ATC bars disagree with the official close")
    returns = inside.sort_values(["symbol", "trade_date"]).groupby("symbol")["close"].pct_change()
    extreme = inside.assign(overnight_return=returns).reindex(
        returns.abs().sort_values(ascending=False).index
    ).head(10)
    return {
        "gate": "DQ06_LABEL_QUALITY",
        "passed": not findings,
        "findings": findings,
        "label_rows": int(len(inside)),
        "coverage_per_symbol": inside.groupby("symbol")["close"].count().to_dict(),
        "duplicates": duplicates,
        "audit_sample": {
            "method": "every session whose intraday feed carries an at-the-close bar",
            "audited_symbol_days": int(len(audited)),
            "exact_matches": int((audited["atc_equals_official_close"] == True).sum()),  # noqa: E712
            "mismatches": mismatch[["symbol", "trade_date", "atc_close", "official_close"]]
            .astype({"trade_date": str}).to_dict("records"),
        },
        "largest_overnight_moves": extreme[["symbol", "trade_date", "close", "overnight_return"]]
        .astype({"trade_date": str}).to_dict("records"),
    }


def dq08_cross_source_alignment(facts: pd.DataFrame, intraday: dict[str, pa.Table],
                                daily: pa.Table) -> dict[str, Any]:
    findings = []
    daily_frame = daily.to_pandas()
    for symbol, table in intraday.items():
        for column in ("market", "currency"):
            intraday_values = set(table[column].to_pylist())
            daily_values = set(daily_frame.loc[daily_frame["symbol"] == symbol, column])
            if intraday_values != daily_values:
                findings.append(f"{symbol}.{column} differs: intraday {intraday_values} vs daily {daily_values}")
        tz_intraday = str(table.schema.field("bar_end").type.tz)
        if tz_intraday != "Asia/Bangkok":
            findings.append(f"{symbol} intraday timezone is {tz_intraday}")
    scored = facts[facts["cutoff_price"].notna()]
    outside = scored[scored["cutoff_price_inside_daily_range"] != True]  # noqa: E712
    if len(outside):
        findings.append(f"{len(outside)} cutoff prices fall outside the official daily high/low")
    audited = facts[facts["has_atc_bar"]]
    matches = int((audited["atc_equals_official_close"] == True).sum())  # noqa: E712
    if len(audited) and matches != len(audited):
        findings.append("at-the-close bar does not reproduce the official close on every audited day")
    return {
        "gate": "DQ08_CROSS_SOURCE_ALIGNMENT",
        "passed": not findings,
        "findings": findings,
        "atc_close_equals_official_close": {"audited": int(len(audited)), "exact": matches},
        "cutoff_price_inside_daily_range": {
            "checked": int(len(scored)),
            "inside": int((scored["cutoff_price_inside_daily_range"] == True).sum()),  # noqa: E712
            "outside": outside[["symbol", "trade_date", "cutoff_price", "official_low", "official_high"]]
            .astype({"trade_date": str}).to_dict("records"),
        },
        "basis_proof": (
            "The at-the-close 1-minute bar equals the official close to the last decimal on every "
            "audited session, which pins symbol, trade date, timezone, currency, unit and "
            "raw-unadjusted price basis across the two sources simultaneously."
        ),
    }


# --------------------------------------------------------------------------- DQ07

def dq07_point_in_time(intraday: dict[str, pa.Table], daily: pa.Table, *, cutoff: time,
                       dates: list[date]) -> dict[str, Any]:
    findings = []
    checks: dict[str, Any] = {}
    daily_frame = daily.to_pandas()
    cutoff_seconds = cutoff.hour * 3600 + cutoff.minute * 60 + cutoff.second
    sample = set(dates)

    for symbol, table in intraday.items():
        frame = table.to_pandas()
        full = build_f0_dataset(frame, daily_frame, symbol=symbol, cutoff=cutoff)
        full = full[full["trade_date"].isin(sample)].reset_index(drop=True)

        seconds = (frame["bar_end"].dt.hour * 3600 + frame["bar_end"].dt.minute * 60
                   + frame["bar_end"].dt.second)
        truncated = build_f0_dataset(frame[seconds <= cutoff_seconds], daily_frame,
                                     symbol=symbol, cutoff=cutoff)
        truncated = truncated[truncated["trade_date"].isin(sample)].reset_index(drop=True)
        equal_truncated = full.equals(truncated)

        poisoned = frame.copy()
        future = seconds > cutoff_seconds
        for column in PRICE_COLUMNS:
            poisoned.loc[future, column] = poisoned.loc[future, column] * 1000
        poisoned.loc[future, "volume"] = poisoned.loc[future, "volume"] * 1000
        perturbed = build_f0_dataset(poisoned, daily_frame, symbol=symbol, cutoff=cutoff)
        perturbed = perturbed[perturbed["trade_date"].isin(sample)].reset_index(drop=True)
        equal_future = full[FEATURE_NAMES].equals(perturbed[FEATURE_NAMES])

        poisoned_daily = daily_frame.copy()
        same_day = poisoned_daily["trade_date"].isin(sample) & (poisoned_daily["symbol"] == symbol)
        poisoned_daily.loc[same_day, "close"] = poisoned_daily.loc[same_day, "close"] + 100
        label_shift = build_f0_dataset(frame, poisoned_daily, symbol=symbol, cutoff=cutoff)
        label_shift = label_shift[label_shift["trade_date"].isin(sample)].reset_index(drop=True)
        label_moved = bool((label_shift["official_close"] - full["official_close"] == 100).all())
        # Shifting every same-day close also shifts every prior close, so only the
        # features that read no daily history may stay fixed under this perturbation.
        intraday_only = ["cutoff_price", "open_to_cutoff_return", "intraday_range", "realized_volatility"]
        equal_label = full[intraday_only].equals(label_shift[intraday_only])

        closes = daily_frame.loc[daily_frame["symbol"] == symbol].sort_values("trade_date")
        closes = closes.set_index("trade_date")["close"].astype(float)
        manual = {}
        for day in list(sample)[:200]:
            position = closes.index.get_loc(day)
            window = closes.iloc[position - 20:position].to_numpy(dtype=np.float64)
            manual[day] = float(np.std(np.diff(np.log(window)), ddof=1))
        recomputed = full.set_index("trade_date")["volatility_20d"]
        equal_rolling = all(
            np.isclose(recomputed[day], value, rtol=0, atol=1e-12) for day, value in manual.items()
        )

        boundary = frame[seconds <= cutoff_seconds]
        max_bar_end = boundary["bar_end"].dt.time.max()
        same_date = bool((boundary["bar_end"].dt.date == boundary["trade_date"]).all())

        checks[symbol] = {
            "full_equals_truncated": bool(equal_truncated),
            "future_bar_perturbation_is_inert": bool(equal_future),
            "same_day_label_perturbation_is_inert_for_intraday_features": bool(equal_label),
            "same_day_label_perturbation_moved_the_label": label_moved,
            "rolling_window_excludes_prediction_date": bool(equal_rolling),
            "max_eligible_bar_end": str(max_bar_end),
            "eligible_bar_end_never_crosses_midnight": same_date,
            "rows_checked": int(len(full)),
        }
        for name, value in checks[symbol].items():
            if isinstance(value, bool) and not value:
                findings.append(f"{symbol}: {name} failed")
        if max_bar_end > cutoff:
            findings.append(f"{symbol}: an eligible bar ends after the cutoff ({max_bar_end})")

    offsets = {
        "previous_official_close": 1, "previous_day_return": 2,
        "return_5d": 6, "volatility_20d": 20,
    }
    if min(offsets.values()) < 1:
        findings.append("a daily feature reads the prediction date itself")
    checks["declared_daily_lookbacks_are_strictly_prior"] = offsets
    return {"gate": "DQ07_POINT_IN_TIME", "passed": not findings, "findings": findings, "checks": checks}


# --------------------------------------------------------------------------- DQ09 / DQ10

def dq09_feature_history(facts: pd.DataFrame, datasets: dict[str, pd.DataFrame],
                         rules: dict[str, Any], required_prior: int) -> dict[str, Any]:
    findings = []
    readiness = {}
    for symbol, group in facts.groupby("symbol"):
        flags = pd.DataFrame({
            "trade_date": group["trade_date"],
            "has_prev_close": group["prior_official_closes"] >= 1,
            "has_5d_history": group["prior_official_closes"] >= 6,
            "has_20d_history": group["prior_official_closes"] >= required_prior,
            "has_valid_origin": group["pit_class"] == "OK",
            "has_enough_intraday_bars": group["bars_pre_cutoff"] >= rules["min_bars_pre_cutoff"],
        })
        ready = flags.drop(columns="trade_date").all(axis=1)
        readiness[symbol] = {
            "ready_sessions": int(ready.sum()),
            "scorable_start": str(flags.loc[ready, "trade_date"].min()) if ready.any() else None,
            "first_label_date": str(group["trade_date"].min()),
            "blocked_by": {
                column: int((~flags[column]).sum()) for column in flags.columns if column != "trade_date"
            },
        }
    for symbol, frame in datasets.items():
        nulls = frame[FEATURE_NAMES].isna().sum()
        if int(nulls.sum()):
            findings.append(f"{symbol} has null F0 features after eligibility: {nulls[nulls > 0].to_dict()}")
        degenerate = int((frame["realized_volatility"] == 0).sum())
        if degenerate:
            findings.append(f"{symbol} has {degenerate} sessions whose realized volatility is exactly zero")
    return {
        "gate": "DQ09_FEATURE_HISTORY_READINESS",
        "passed": not findings,
        "findings": findings,
        "readiness": readiness,
        "imputation_policy": "none; a session missing any F0 input is not scorable",
    }


def dq10_split_population(dates: list[date], folds: list[dict[str, Any]],
                          datasets: dict[str, pd.DataFrame], periods: dict[str, str],
                          loaded_paths: list[str]) -> dict[str, Any]:
    findings = []
    development_end = date.fromisoformat(periods["development_end"])
    final_start = date.fromisoformat(periods["final_test_start"])
    seen: set[str] = set()
    previous_end = None
    for fold in folds:
        validation = fold["validation_dates"]
        overlap = seen & set(validation)
        if overlap:
            findings.append(f"fold {fold['fold_id']} validation overlaps an earlier fold: {sorted(overlap)}")
        if set(fold["train_dates"]) & set(validation):
            findings.append(f"fold {fold['fold_id']} train and validation overlap")
        if fold["train_end"] >= fold["validation_start"]:
            findings.append(f"fold {fold['fold_id']} is not chronological")
        if previous_end is not None and validation[0] <= previous_end:
            findings.append(f"fold {fold['fold_id']} validation is not contiguous with the previous fold")
        if date.fromisoformat(fold["validation_end"]) > development_end:
            findings.append(f"fold {fold['fold_id']} validation runs past the development end")
        if date.fromisoformat(fold["validation_end"]) >= final_start:
            findings.append(f"fold {fold['fold_id']} validation touches the final-test window")
        seen |= set(validation)
        previous_end = validation[-1]
    covered = sorted(seen)
    expected = [day.isoformat() for day in dates[len(folds[0]["train_dates"]):]]
    if covered != expected:
        findings.append("validation folds do not consume every remaining eligible date exactly once")
    populations = {symbol: [day.isoformat() for day in frame["trade_date"]] for symbol, frame in datasets.items()}
    if len(set(map(tuple, populations.values()))) != 1:
        findings.append("scoring population differs between symbols")
    if next(iter(populations.values())) != [day.isoformat() for day in dates]:
        findings.append("scoring population differs from the eligible date manifest")
    sealed = sorted(path for path in loaded_paths if "sealed" in Path(path).parts)
    if sealed:
        findings.append(f"a sealed partition was loaded: {sealed}")
    return {
        "gate": "DQ10_SPLIT_POPULATION_INTEGRITY",
        "passed": not findings,
        "findings": findings,
        "eligible_dates": len(dates),
        "validation_dates": len(covered),
        "fold_sizes": [
            {"fold_id": fold["fold_id"], "train": len(fold["train_dates"]),
             "validation": len(fold["validation_dates"])} for fold in folds
        ],
        "final_test_window": [periods["final_test_start"], periods["final_test_end"]],
        "sealed_paths_loaded": sealed,
        "inputs_loaded": sorted(loaded_paths),
    }


# --------------------------------------------------------------------------- distributions

def distributions(facts: pd.DataFrame, datasets: dict[str, pd.DataFrame],
                  folds: list[dict[str, Any]], eligible: list[date]) -> dict[str, Any]:
    eligible_facts = facts[facts["trade_date"].isin(eligible)]
    report: dict[str, Any] = {"role": "REPORT_AND_DIAGNOSTIC_ONLY_NO_ROW_IS_DROPPED_HERE"}
    report["price"] = {
        symbol: _quantiles(group["official_close"]) for symbol, group in eligible_facts.groupby("symbol")
    }
    report["daily_close_to_close_return"] = {
        symbol: _quantiles(group.sort_values("trade_date")["official_close"].pct_change())
        for symbol, group in eligible_facts.groupby("symbol")
    }
    report["official_volume"] = {
        symbol: _quantiles(group["official_volume"]) | {
            "zero_volume_sessions": int((group["official_volume"] == 0).sum())
        } for symbol, group in eligible_facts.groupby("symbol")
    }
    report["intraday_volume_field"] = {
        symbol: {
            "sessions_with_all_zero_volume": int((group["intraday_volume_total"] == 0).sum()),
            "volume_reconciliation_ratio": _quantiles(group["volume_reconciliation_ratio"]),
            "sessions_below_1_percent_of_official_volume": int(
                (group["volume_reconciliation_ratio"] < 0.01).sum()
            ),
            "sessions_below_90_percent_of_official_volume": int(
                (group["volume_reconciliation_ratio"] < 0.90).sum()
            ),
        } for symbol, group in eligible_facts.groupby("symbol")
    }
    gap_report = {}
    for symbol, group in eligible_facts.groupby("symbol"):
        gap = group["gap_close_minus_cutoff"].astype(float)
        gap_report[symbol] = _quantiles(gap) | {
            "zero_gap_share": float((gap.abs() < 1e-9).mean()),
            "within_1_tick_share": float((gap.abs() <= tick_size(group["official_close"].median()) + 1e-9).mean()),
            "within_2_ticks_share": float((gap.abs() <= 2 * tick_size(group["official_close"].median()) + 1e-9).mean()),
            "tick_size_used": tick_size(group["official_close"].median()),
        }
    report["gap_close_minus_cutoff"] = gap_report
    report["origin_staleness_minutes"] = {
        symbol: _quantiles(group["origin_staleness_minutes"])
        for symbol, group in eligible_facts.groupby("symbol")
    }
    by_year = eligible_facts.assign(year=[day.year for day in eligible_facts["trade_date"]])
    report["coverage_per_year"] = {
        symbol: group.groupby("year").agg(
            sessions=("trade_date", "size"),
            minute_fill_ratio_median=("minute_fill_ratio", "median"),
            stale_origin_sessions=("origin_staleness_minutes", lambda s: int((s > 0).sum())),
        ).round(4).reset_index().to_dict("records")
        for symbol, group in by_year.groupby("symbol")
    }
    fold_of = {}
    for fold in folds:
        for day in fold["validation_dates"]:
            fold_of[day] = fold["fold_id"]
    tagged = eligible_facts.assign(fold=[fold_of.get(day.isoformat(), 0) for day in eligible_facts["trade_date"]])
    report["coverage_per_fold"] = {
        symbol: group.groupby("fold").agg(
            sessions=("trade_date", "size"),
            minute_fill_ratio_median=("minute_fill_ratio", "median"),
            gap_std=("gap_close_minus_cutoff", "std"),
        ).round(6).reset_index().to_dict("records")
        for symbol, group in tagged.groupby("symbol")
    }
    report["f0_features"] = {
        symbol: {name: _quantiles(frame[name]) for name in FEATURE_NAMES}
        for symbol, frame in datasets.items()
    }
    return report


def tick_size(price: float) -> float:
    """SET tick table for the ranges these two symbols trade in."""
    for ceiling, tick in ((2, 0.01), (5, 0.02), (10, 0.05), (25, 0.10), (100, 0.25),
                          (200, 0.50), (400, 1.00)):
        if price < ceiling:
            return tick
    return 2.00


# --------------------------------------------------------------------------- runner

def run_data_quality(config_path: Path, *, output_dir: Path) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(f"Run output already exists: {output_dir}")
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    rules = config["data_quality"]
    cutoff = time.fromisoformat(config["prediction"]["information_cutoff"])
    window = (date.fromisoformat(config["periods"]["development_start"]),
              date.fromisoformat(config["periods"]["development_end"]))
    snapshot_root = Path(config["data"]["snapshot_root"])
    development_root = snapshot_root / "development"

    loaded_paths: list[str] = []
    intraday = {}
    for symbol in config["data"]["symbols"]:
        path = development_root / f"intraday_{symbol}.parquet"
        intraday[symbol] = load_development_table(path)
        loaded_paths.append(str(path))
    daily_path = development_root / "official_daily.parquet"
    daily_table = load_development_table(daily_path)
    loaded_paths.append(str(daily_path))
    daily_manifest = json.loads(Path(config["data"]["official_daily"]["manifest_path"]).read_text(encoding="utf-8"))
    snapshot_manifest = json.loads((snapshot_root / "snapshot_manifest.json").read_text(encoding="utf-8"))
    daily_frame = daily_table.to_pandas()

    facts, eligible, datasets, dropped_incomplete = derive_eligible_population(
        config, intraday, daily_frame, cutoff=cutoff, window=window
    )
    folds = generate_expanding_folds(eligible,
                                     initial_train_sessions=config["folds"]["initial_train_sessions"],
                                     fold_count=config["folds"]["validation_fold_count"])

    gates = [
        dq01_source_contract(config, snapshot_manifest, daily_manifest, intraday, daily_table),
        dq02_schema_invariants(intraday, daily_table),
        dq03_calendar_sessions(facts, daily_table, window),
        dq04_intraday_completeness(facts, rules),
        dq05_cutoff_origin(facts, rules),
        dq06_label_quality(facts, daily_table, window),
        dq07_point_in_time(intraday, daily_table, cutoff=cutoff, dates=eligible),
        dq08_cross_source_alignment(facts, intraday, daily_table),
        dq09_feature_history(facts, datasets, rules, config["eligibility"]["required_prior_official_closes"]),
        dq10_split_population(eligible, folds, datasets, config["periods"], loaded_paths),
    ]
    status = "PASS" if all(gate["passed"] for gate in gates) else "FAIL"

    output_dir.mkdir(parents=True)
    pq.write_table(pa.Table.from_pandas(facts, preserve_index=False), output_dir / "session_facts.parquet")
    eligible_path = development_root / "eligible_dates.parquet"
    pq.write_table(
        pa.table({"row_id": pa.array(range(len(eligible)), pa.int64()),
                  "trade_date": pa.array(eligible, pa.date32())}),
        eligible_path,
    )
    manifest = {
        "manifest_id": "task3-v5-scoring-manifest",
        "status": status,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "config": str(config_path),
        "config_sha256": _sha256(config_path),
        "protocol_revision": config["protocol_revision"],
        "code_digests": code_digests(),
        "eligibility_rules": {
            "point_in_time_only": True,
            "required_prior_official_closes": config["eligibility"]["required_prior_official_closes"],
            **{key: rules[key] for key in (
                "max_origin_staleness_minutes", "max_first_bar_lateness_minutes",
                "max_internal_gap_minutes", "min_bars_pre_cutoff")},
            "comparison_dates": config["eligibility"]["comparison_dates"],
        },
        "development_window": [window[0].isoformat(), window[1].isoformat()],
        "final_test_window": [config["periods"]["final_test_start"], config["periods"]["final_test_end"]],
        "final_test_status": "LOCKED_NOT_READ",
        "official_sessions": int(facts["trade_date"].nunique()),
        "eligible_dates": len(eligible),
        "scorable_start": eligible[0].isoformat(),
        "scorable_end": eligible[-1].isoformat(),
        "excluded_dates": [
            {"trade_date": str(day),
             "reason": sorted(set(facts.loc[(facts["trade_date"] == day) & (facts["pit_class"] != "OK"), "pit_class"]))
                       or ["INCOMPLETE_F0"],
             "retrospective_class": sorted(set(facts.loc[facts["trade_date"] == day, "retrospective_class"]))}
            for day in sorted(set(facts["trade_date"]) - set(eligible))
        ],
        "dropped_for_incomplete_f0": [str(day) for day in dropped_incomplete],
        "eligible_dates_sha256": eligible_dates_digest(eligible),
        "eligible_dates_parquet": {"path": str(eligible_path), "sha256": _sha256(eligible_path)},
        "folds": [
            {key: value for key, value in fold.items() if key != "train_dates"} | {
                "train_sessions": len(fold["train_dates"]),
                "validation_sessions": len(fold["validation_dates"]),
            } for fold in folds
        ],
        "eligible_dates_list": [day.isoformat() for day in eligible],
    }
    report = {
        "status": status,
        "created_at": manifest["created_at"],
        "protocol_revision": config["protocol_revision"],
        "code_digests": code_digests(),
        "config_sha256": manifest["config_sha256"],
        "gate_status": {gate["gate"]: ("PASS" if gate["passed"] else "FAIL") for gate in gates},
        "fact_taxonomy": {
            "point_in_time_may_gate_eligibility": list(PIT_FACTS),
            "retrospective_report_only": list(RETROSPECTIVE_FACTS),
        },
        "gates": gates,
        "distributions": distributions(facts, datasets, folds, eligible),
    }
    for name, payload in (("data_quality_report.json", report), ("scoring_manifest.json", manifest)):
        (output_dir / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
                                       encoding="utf-8")
    return {"status": status, "gate_status": report["gate_status"], "manifest": {
        key: manifest[key] for key in ("eligible_dates", "scorable_start", "scorable_end",
                                       "excluded_dates", "eligible_dates_sha256")}}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    result = run_data_quality(args.config, output_dir=args.output_dir)
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
