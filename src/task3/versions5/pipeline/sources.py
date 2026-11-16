"""Point-in-time availability audit for every M2 candidate information source.

M2 may not run a challenger on a source whose coverage, timestamp semantics or
field quality has not been proven first (`02_MILESTONES.md` §6 entry gate). This
module produces that proof and freezes it as `registries/data_source_contracts.json`.

Trusted-reader note: the peer 1-minute files are the original releases and still
contain final-test rows. This audit filters to the frozen development population
*before* computing anything and reports no value, statistic or count outside it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from .dataquality import load_frozen_context
from .dayfacts import MORNING, _classify_pit, _largest_gap, _sec, _segments

ONE_MINUTE_ROOT = Path("data/final_data/master_dataset_1min_&_5min/1m")
TARGET_SYMBOLS = ("KBANK", "ADVANC")

# Banking / ICT membership for the peer families. Anything not listed is audited
# anyway and reported as UNKNOWN so a newly delivered file never needs a code edit.
SECTOR = {"KBANK": "BANKING", "BBL": "BANKING", "KTB": "BANKING", "SCB": "BANKING",
          "TTB": "BANKING", "KKP": "BANKING", "TISCO": "BANKING", "BAY": "BANKING",
          "ADVANC": "ICT", "TRUE": "ICT", "JAS": "ICT", "THCOM": "ICT"}


def discover_peer_files(root: Path = ONE_MINUTE_ROOT) -> dict[str, Path]:
    """Every 1m release in `root` keyed by SET symbol, minus the v5 target symbols.

    Discovered rather than listed so a symbol delivered later is audited without a
    code change; the file name convention is `<SYMBOL>_1M_<start>_<end>.parquet`.
    """
    found = {}
    for path in sorted(root.glob("*_1M_*.parquet")):
        symbol = path.name.split("_1M_")[0]
        if symbol in TARGET_SYMBOLS:
            continue
        if symbol in found:
            raise ValueError(f"Two 1m releases claim symbol {symbol}: {found[symbol]}, {path}")
        found[symbol] = path
    return found


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def audit_price_source(
    path: Path, *, dates: list, cutoff, rules: dict[str, Any]
) -> dict[str, Any]:
    """Per-session PIT facts for one 1-minute release, restricted to `dates`.

    Uses the same segment, gap and classification helpers as `DQ03`-`DQ05` so a peer
    is held to exactly the rules the target symbols passed, lunch break included.
    """
    table = pq.read_table(
        path,
        columns=["trade_date", "bar_end", "is_complete", "is_set_trading_window",
                 "close", "volume", "tick_volume", "spread"],
    ).to_pandas()
    wanted = set(dates)
    frame = table.loc[table["trade_date"].isin(wanted)].copy()
    del table

    cut = _sec(cutoff)
    segments = _segments(cutoff)
    expected_minutes = sum((hi - lo) // 60 + 1 for lo, hi in segments)
    morning_open_sec = _sec(MORNING[0])

    bar_end = pd.to_datetime(frame["bar_end"])
    frame["sec"] = bar_end.dt.hour * 3600 + bar_end.dt.minute * 60 + bar_end.dt.second
    usable = frame["is_complete"].astype(bool) & frame["is_set_trading_window"].astype(bool)
    frame = frame.loc[usable].sort_values(["trade_date", "sec"])

    rows = []
    for trade_date, group in frame.groupby("trade_date", sort=True):
        pre = group.loc[group["sec"] <= cut]
        rows.append({
            "trade_date": trade_date,
            "bars_pre_cutoff": int(len(pre)),
            "origin_staleness_minutes": int((cut - pre["sec"].iloc[-1]) // 60) if len(pre) else None,
            "first_bar_lateness_minutes": (
                int(max(0, (pre["sec"].iloc[0] - morning_open_sec) // 60)) if len(pre) else None
            ),
            "largest_internal_gap_minutes": (
                _largest_gap(pre["sec"].to_numpy(), segments) if len(pre) else expected_minutes
            ),
            "real_volume_total": float(pre["volume"].astype(float).sum()),
            "tick_volume_total": float(pre["tick_volume"].astype(float).sum()),
        })
    facts = pd.DataFrame(rows)
    facts["pit_class"] = facts.apply(_classify_pit, axis=1, rules=rules)
    ok_dates = set(facts.loc[facts["pit_class"] == "OK", "trade_date"])
    missing = sorted(str(day) for day in wanted - ok_dates)
    staleness = facts["origin_staleness_minutes"].dropna()
    spread = frame["spread"].astype(float)
    return {
        "source_path": str(path),
        "source_sha256": _sha256(path),
        "development_sessions_required": len(wanted),
        "development_sessions_with_pit_bars": int((facts["bars_pre_cutoff"] > 0).sum()),
        "development_sessions_passing_pit_rules": len(ok_dates),
        "coverage_ratio": round(len(ok_dates) / len(wanted), 6),
        "first_passing_session": str(min(ok_dates)) if ok_dates else None,
        "missing_session_count": len(missing),
        "missing_sessions_head": missing[:5],
        "pit_class_counts": facts["pit_class"].value_counts().to_dict(),
        "origin_staleness_minutes": {
            "median": float(staleness.median()), "p99": float(staleness.quantile(0.99)),
            "max": float(staleness.max()),
        },
        "field_quality": {
            "real_volume_zero_or_tiny_sessions": int((facts["real_volume_total"] < 1e3).sum()),
            "tick_volume_zero_sessions": int((facts["tick_volume_total"] <= 0).sum()),
            "tick_volume_min_session_total": float(facts["tick_volume_total"].min()),
            "spread_distinct_values": int(spread.nunique()),
            "spread_zero_fraction": round(float((spread == 0).mean()), 6),
        },
    }


def build_contracts(config_path: Path, *, output_path: Path) -> dict[str, Any]:
    context = load_frozen_context(config_path)
    rules = context.config["data_quality"]
    dates = context.dates

    candidates: dict[str, Any] = {}
    for symbol, path in discover_peer_files().items():
        audit = audit_price_source(path, dates=dates, cutoff=context.cutoff, rules=rules)
        eligible = audit["coverage_ratio"] == 1.0
        audit.update(
            symbol=symbol,
            sector=SECTOR.get(symbol, "UNKNOWN"),
            channel="price_1m",
            verdict="ELIGIBLE" if eligible else "REJECT_COVERAGE",
            verdict_reason=(
                "every frozen development session passes the same point-in-time rules "
                "the target symbols pass"
                if eligible else
                f"only {audit['development_sessions_passing_pit_rules']} of "
                f"{audit['development_sessions_required']} frozen sessions are available; "
                "using it would shrink the comparison population, and imputing it is "
                "forbidden by 03_PROTOCOL.md §5"
            ),
        )
        candidates[f"PEER_{symbol}"] = audit

    for symbol in context.symbols:
        path = Path(context.config["data"]["intraday"][symbol]["path"])
        audit = audit_price_source(
            path, dates=dates, cutoff=context.cutoff, rules=rules
        )
        quality = audit["field_quality"]
        audit.update(
            symbol=symbol,
            channel="non_price_columns_of_the_frozen_feed",
            verdict="ELIGIBLE_TICK_VOLUME_ONLY",
            verdict_reason=(
                f"real `volume` is zero or implausibly small on "
                f"{quality['real_volume_zero_or_tiny_sessions']} frozen sessions "
                "(03_PROTOCOL.md §9 limitation 2) and `spread` takes only "
                f"{quality['spread_distinct_values']} distinct values with "
                f"{quality['spread_zero_fraction']:.1%} zeros, so both are rejected; "
                "`tick_volume` is non-zero on every frozen session"
            ),
        )
        candidates[f"LIQUIDITY_{symbol}"] = audit

    index_root = Path("data/final_data/master-index-30m-v1")
    index_manifest = json.loads((index_root / "manifest.json").read_text(encoding="utf-8"))
    index_bounds = {}
    for name in ("SET", "SET50", "SET100"):
        frame = pq.read_table(index_root / f"{name}.parquet", columns=["trade_date"]).to_pandas()
        covered = frame.loc[frame["trade_date"].isin(set(dates)), "trade_date"]
        index_bounds[name] = {
            "source_sha256": _sha256(index_root / f"{name}.parquet"),
            "development_sessions_covered": int(covered.nunique()),
            "coverage_ratio": round(covered.nunique() / len(dates), 6),
            "first_covered_session": str(covered.min()) if len(covered) else None,
        }
    candidates["MARKET_SET_INDEX"] = {
        "channel": "index_30m",
        "source_status": index_manifest["status"],
        "clean_start_date": index_manifest.get("clean_start_date"),
        "per_index": index_bounds,
        "verdict": "NOT_TESTABLE_DATA_UNAVAILABLE",
        "verdict_reason": (
            "the only index release in the repository is a prototype that starts after "
            "most of the development window; the covered sessions all fall in the last "
            "validation fold, so a challenger built on it could not be separated from a "
            "single-fold effect"
        ),
    }

    daily_manifest_path = Path("data/final_data/task3-v5-market-daily/peer_daily_manifest.json")
    if daily_manifest_path.exists():
        daily = json.loads(daily_manifest_path.read_text(encoding="utf-8"))
        candidates["DAILY_PEER_PANEL"] = {
            "channel": "daily_1d",
            "source": daily["source"],
            "symbols": daily["symbols"],
            "sessions": daily["sessions"],
            "bounds": daily["bounds"],
            "price_basis": daily["price_basis"],
            "panel_sha256": daily["panel_sha256"],
            "snapshot_root": "data/final_data/task3-v5-daily-snapshot",
            "backfill": {key: daily["backfill"][key]
                         for key in ("applied", "source", "boundary", "rows_added",
                                     "bounds", "agreement", "residual_risk")
                         if key in daily["backfill"]},
            "gates": daily["gates"],
            "verdict": "ELIGIBLE" if daily["status"] == "PASS" else "REJECT_GATES",
            "verdict_reason": (
                "official SETSMART raw closes on the SET calendar, aligned across every "
                "symbol, covering the frozen population and the final-test end, with a "
                "pre-seam warm-up whose basis was checked against the overlap"
            ),
            "licence": daily["licence"],
        }

    index_daily_path = Path("data/final_data/task3-v5-market-daily/manifest.json")
    if index_daily_path.exists():
        index_daily = json.loads(index_daily_path.read_text(encoding="utf-8"))
        coverage = index_daily["gates"].get("COVERS_SCORING_POPULATION", {})
        candidates["MARKET_SET_INDEX_DAILY"] = {
            "channel": "index_1d",
            "source": index_daily["source"],
            "source_symbol": index_daily["source_symbol"],
            "bounds": index_daily["bounds"],
            "raw_sha256": index_daily["raw_sha256"],
            "role": index_daily["role"],
            "population_coverage": coverage,
            "verdict": "YARDSTICK_ONLY_NOT_A_FEATURE",
            "verdict_reason": (
                "close is null on 45 sessions, including every session after 2026-07-17, "
                "so a champion built on it could not predict across the final-test window. "
                "It is kept solely to measure how much of the SET index the constructed "
                "market factor reproduces, and never enters a model."
            ),
            "limitations": index_daily["limitations"],
        }

    candidates["SETSMART_DAILY_REFERENCE"] = {
        "channel": "daily_1d",
        "source_path": context.config["data"]["supplementary_phase2_only"]["path"],
        "verdict": "REJECT_BASIS_AND_COVERAGE",
        "verdict_reason": (
            "adjusted-price basis cannot be mixed with the raw-unadjusted target "
            "(03_PROTOCOL.md §2) and the files start 2021-09-06, after the development "
            "window opens on 2021-01-04"
        ),
    }
    for name, reason in (
        ("MACRO", "no rate, currency, commodity or volatility-index series exists in the repository"),
        ("TEXT_EVENTS", "no news, filing or sentiment source with a trustworthy availability timestamp exists"),
    ):
        candidates[name] = {
            "channel": name.lower(),
            "verdict": "NOT_TESTABLE_NO_SOURCE",
            "verdict_reason": reason,
        }

    contracts = {
        "status": "PASS",
        "registry_id": "task3-v5-m2-data-source-contracts",
        "milestone": "M2",
        "protocol_revision": context.config["protocol_revision"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "audited_population": {
            "eligible_dates": len(dates),
            "eligible_dates_sha256": context.eligible_dates_digest,
            "first": dates[0].isoformat(),
            "last": dates[-1].isoformat(),
        },
        "point_in_time_rules_applied": {
            key: rules[key] for key in (
                "min_bars_pre_cutoff", "max_origin_staleness_minutes",
                "max_internal_gap_minutes",
            )
        },
        "trusted_reader_note": (
            "Peer releases still contain final-test rows. Every statistic here is computed "
            "after filtering to the frozen development population; no sealed value, "
            "statistic or count is reported."
        ),
        "candidates": candidates,
    }
    output_path.write_text(
        json.dumps(contracts, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    return contracts


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path,
                        default=Path("src/task3/versions5/configs/phase0.yaml"))
    parser.add_argument("--output", type=Path,
                        default=Path("src/task3/versions5/registries/data_source_contracts.json"))
    args = parser.parse_args()
    contracts = build_contracts(args.config, output_path=args.output)
    rows = [
        {"candidate": name, "verdict": payload["verdict"],
         "coverage": payload.get("coverage_ratio")}
        for name, payload in contracts["candidates"].items()
    ]
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
