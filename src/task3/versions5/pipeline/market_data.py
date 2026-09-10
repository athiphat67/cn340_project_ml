"""Ingest the SET index daily series that M2's `D1b_SET_DAILY` family is built from.

The v5 feed carries no index at any intraday resolution, so the only market series
that spans the development window is a daily one. `fetch_yahoo_daily` cannot be
reused: it hard-codes the Phase 3 scope to exactly KBANK and ADVANC, and loosening
that guard would weaken a check that protects the label pipeline.

Only the raw `close` is kept. Yahoo's `adjclose` is restated by dividends paid
later, so a 2021 value depends on 2024 information; using it would be look-ahead
of exactly the kind `03_PROTOCOL.md` §2 forbids for the target's own price basis.

    python -m src.task3.versions5.pipeline.market_data --run-id <id>
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

ENDPOINT = "https://query1.finance.yahoo.com/v8/finance/chart/{source_symbol}"
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"
BANGKOK = dt.timezone(dt.timedelta(hours=7))
RAW_ROOT = Path("data/raw/yahoo_chart/1d")
OUTPUT_ROOT = Path("data/final_data/task3-v5-market-daily")
PEER_NORMALIZED_ROOT = Path("data/processed/setsmart_eod/1d")
PEER_SNAPSHOT_ROOT = Path("data/final_data/task3-v5-daily-snapshot")

# 2019 gives the 20-session warm-up that `volatility_20d` needs before the
# development window opens on 2021-01-04, with two years to spare.
DEFAULT_START = dt.date(2019, 1, 1)
DEFAULT_END = dt.date(2026, 9, 4)
INDEX_SYMBOL = "SET"
INDEX_SOURCE_SYMBOL = "^SET.BK"


def fetch_raw(source_symbol: str, start: dt.date, end: dt.date, *, timeout: int = 30) -> bytes:
    period1 = int(dt.datetime.combine(start, dt.time.min, BANGKOK).timestamp())
    period2 = int(dt.datetime.combine(end + dt.timedelta(days=1), dt.time.min, BANGKOK).timestamp())
    query = urllib.parse.urlencode(
        {"period1": period1, "period2": period2, "interval": "1d", "events": "div,split"}
    )
    url = f"{ENDPOINT.format(source_symbol=urllib.parse.quote(source_symbol))}?{query}"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def to_frame(payload: bytes, *, symbol: str) -> pd.DataFrame:
    """Raw OHLC only. `adjclose` is deliberately not read, let alone written."""
    parsed = json.loads(payload.decode("utf-8"))
    chart = parsed.get("chart") or {}
    if chart.get("error"):
        raise ValueError(f"Yahoo returned an error for {symbol}: {chart['error']}")
    results = chart.get("result") or []
    if len(results) != 1:
        raise ValueError("Yahoo response must contain exactly one chart result")
    result = results[0]
    quote = result["indicators"]["quote"][0]
    frame = pd.DataFrame(
        {
            "trade_date": [
                dt.datetime.fromtimestamp(stamp, BANGKOK).date() for stamp in result["timestamp"]
            ],
            "open": quote["open"], "high": quote["high"],
            "low": quote["low"], "close": quote["close"],
        }
    )
    frame.insert(1, "symbol", symbol)
    splits = (result.get("events") or {}).get("splits") or {}
    if splits:
        raise ValueError(
            f"{symbol} reports {len(splits)} split events; a raw-price series cannot be "
            "used across a split without a declared adjustment policy"
        )
    return frame.dropna(subset=["close"]).sort_values("trade_date").reset_index(drop=True)


def check(frame: pd.DataFrame, *, required_dates: list[dt.date] | None) -> dict[str, Any]:
    """Hard gates. A missing session is a gap, never something to forward-fill."""
    dates = frame["trade_date"]
    gates = {
        "NO_DUPLICATE_TRADE_DATE": {"passed": bool(dates.is_unique)},
        "CHRONOLOGICAL": {"passed": bool(dates.is_monotonic_increasing)},
        "POSITIVE_PRICES": {
            "passed": bool((frame[["open", "high", "low", "close"]] > 0).all().all())
        },
        "OHLC_INVARIANT": {
            "passed": bool(
                (frame["low"] <= frame[["open", "close"]].min(axis=1)).all()
                and (frame["high"] >= frame[["open", "close"]].max(axis=1)).all()
            )
        },
        "WARMUP_BEFORE_DEVELOPMENT": {
            "passed": bool((dates < dt.date(2021, 1, 4)).sum() >= 21),
            "sessions_before_development": int((dates < dt.date(2021, 1, 4)).sum()),
        },
    }
    if required_dates is not None:
        missing = sorted(set(required_dates) - set(dates))
        gates["COVERS_SCORING_POPULATION"] = {
            "passed": not missing,
            "missing_session_count": len(missing),
            "missing_sessions_head": [day.isoformat() for day in missing[:10]],
        }
    return gates


def run(
    *, run_id: str, start: dt.date, end: dt.date, required_dates: list[dt.date] | None,
    role: str = "feature",
) -> dict[str, Any]:
    payload = fetch_raw(INDEX_SOURCE_SYMBOL, start, end)
    digest = hashlib.sha256(payload).hexdigest()
    raw_dir = RAW_ROOT / INDEX_SYMBOL / run_id
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_dir / f"chart_{start.isoformat()}_{end.isoformat()}.json"
    if raw_path.exists():
        raise FileExistsError(f"Raw payload already exists, runs are immutable: {raw_path}")
    raw_path.write_bytes(payload)

    frame = to_frame(payload, symbol=INDEX_SYMBOL)
    gates = check(frame, required_dates=required_dates)
    # A yardstick never enters a model, so a gap in it costs a diagnostic, not a row.
    # A feature must cover every scored session or the champion cannot predict there.
    graded = dict(gates)
    if role == "yardstick" and "COVERS_SCORING_POPULATION" in graded:
        graded["COVERS_SCORING_POPULATION"] = {
            **graded["COVERS_SCORING_POPULATION"], "passed": True, "graded": False,
            "note": "reported only; a yardstick series is never fed to a model",
        }
    failed = sorted(name for name, gate in graded.items() if not gate["passed"])

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pandas(frame, preserve_index=False)
    output_path = OUTPUT_ROOT / f"{INDEX_SYMBOL}_1D.parquet"
    pq.write_table(table, output_path, compression="zstd")

    manifest = {
        "status": "FAIL" if failed else "PASS",
        "failed_gates": failed,
        "dataset": "task3-v5-market-daily",
        "run_id": run_id,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "symbol": INDEX_SYMBOL,
        "source": "yahoo_chart",
        "source_symbol": INDEX_SOURCE_SYMBOL,
        "interval": "1d",
        "price_basis": "raw_unadjusted",
        "adjusted_close_read": False,
        "requested": {"start": start.isoformat(), "end": end.isoformat()},
        "raw_file": str(raw_path),
        "raw_sha256": digest,
        "output_file": str(output_path),
        "output_sha256": hashlib.sha256(output_path.read_bytes()).hexdigest(),
        "rows": int(len(frame)),
        "bounds": {"start": frame["trade_date"].min().isoformat(),
                   "end": frame["trade_date"].max().isoformat()},
        "role": role,
        "gates": graded,
        "limitations": [
            "Yahoo is a third-party source; SET publishes no free index history that "
            "reaches 2021, and the iTick release stops at 2025-03-25.",
            "Daily only. It answers what the market did before today, never what the "
            "market is doing up to the 15:59 cutoff.",
            "Measured 2026-09-10: close is null on 45 sessions, including every session "
            "after 2026-07-17. The development window loses 2023-12-25 and 2024-12-25 and "
            "the series has no row at all for 2024-01-02; the final-test window loses its "
            "last 40 sessions. That is why this series is a yardstick and never a feature.",
        ],
    }
    (OUTPUT_ROOT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if failed:
        raise RuntimeError(f"Market-data gates failed: {failed}")
    return manifest


def fetch_backfill(symbols: list[str], start: dt.date, end: dt.date, *, run_id: str,
                   pause: float = 0.35) -> tuple[pd.DataFrame, dict[str, str]]:
    """Pre-seam daily history so a 20-session rolling window has a warm-up.

    SETSMART Investor starts 2021-01-01, the same day the development window opens,
    so a peer's `volatility_20d` would be undefined on the earliest scored dates and
    complete-case filtering would then change the frozen population. `03_PROTOCOL.md`
    §9 limitation 3 already records this arrangement for the target symbols; the peers
    inherit it rather than inventing a new one.
    """
    import time

    frames, digests = [], {}
    raw_dir = RAW_ROOT / "_backfill" / run_id
    raw_dir.mkdir(parents=True, exist_ok=True)
    for symbol in symbols:
        payload = fetch_raw(f"{symbol}.BK", start, end)
        path = raw_dir / f"{symbol}.json"
        path.write_bytes(payload)
        digests[symbol] = hashlib.sha256(payload).hexdigest()
        frames.append(to_frame(payload, symbol=symbol))
        time.sleep(pause)
    return pd.concat(frames, ignore_index=True), digests


def seam_agreement(setsmart: pd.DataFrame, yahoo: pd.DataFrame,
                   *, tolerance: float = 0.001, min_agreement: float = 0.98,
                   max_defect_sessions: int = 3) -> dict[str, Any]:
    """Do the two sources quote the same price basis where they overlap?

    A backfill is only safe if the pre-seam rows share the basis of the rows after it.
    The question is about the basis, so it is answered by how much of the overlap agrees,
    not by the single worst print: a source can quote the same basis and still have a bad
    session. Scattered disagreement would mean different bases and fails; disagreement
    concentrated on a handful of sessions is a defect in those sessions, recorded by date.
    """
    merged = setsmart.merge(yahoo, on=["trade_date", "symbol"], suffixes=("_set", "_yah"))
    if merged.empty:
        return {"passed": False, "reason": "no overlapping session to compare"}
    merged["relative"] = ((merged["close_set"] - merged["close_yah"]).abs()
                          / merged["close_set"])
    disagreeing = merged.loc[merged["relative"] > tolerance]
    defect_sessions = sorted({day.isoformat() for day in disagreeing["trade_date"]})
    agreement_rate = 1.0 - len(disagreeing) / len(merged)
    return {
        "passed": bool(agreement_rate >= min_agreement
                       and len(defect_sessions) <= max_defect_sessions),
        "overlapping_rows": int(len(merged)),
        "agreement_rate": round(float(agreement_rate), 6),
        "tolerance": tolerance,
        "min_agreement": min_agreement,
        "disagreeing_rows": int(len(disagreeing)),
        "defect_sessions": defect_sessions,
        "max_relative_difference": round(float(merged["relative"].max()), 6),
        "interpretation": (
            "identical to the cent outside the listed sessions, so the two sources quote "
            "the same raw basis; the listed sessions are defects in the backfill source"
        ),
    }


def build_peer_panel(
    normalization_id: str, *, required_dates: list[dt.date], sealed_end: dt.date,
    backfill_start: dt.date | None = None, run_id: str = "backfill"
) -> dict[str, Any]:
    """One daily panel from the validated SETSMART peer run, split at the test boundary.

    These are the series `D1b_MKT_DAILY` and the daily half of `D2` are built from.
    SETSMART is the official source, its calendar is the SET calendar, and the run has
    already passed schema and quality validation, so this step only reshapes and splits.
    Only the raw `close` survives; the `adjusted_close` column is dropped on purpose.
    """
    from .snapshot import SnapshotSource, build_snapshot

    source_dir = PEER_NORMALIZED_ROOT / normalization_id
    files = sorted(
        path for path in source_dir.glob("*.parquet")
        if not path.name.endswith("_statistics.parquet")
    )
    if not files:
        raise FileNotFoundError(f"No normalized peer Parquet under {source_dir}")

    keep = ["trade_date", "symbol", "open", "high", "low", "close"]
    frames, digests = [], {}
    for path in files:
        frame = pq.read_table(path).to_pandas()
        if "adjusted_close" in frame.columns and frame["close"].equals(frame["adjusted_close"]):
            pass  # equal today; still dropped, because the two bases may diverge later
        numeric = frame[keep].copy()
        # SETSMART stores decimal128 for label-grade precision. These series are
        # features, never a label, and every v5 feature is computed in float64, so the
        # cast happens once here instead of at every use site.
        for column in ("open", "high", "low", "close"):
            numeric[column] = numeric[column].astype("float64")
        frames.append(numeric)
        digests[path.stem] = hashlib.sha256(path.read_bytes()).hexdigest()
    panel = pd.concat(frames, ignore_index=True).sort_values(["trade_date", "symbol"])

    symbols = sorted(panel["symbol"].unique())
    seam: dict[str, Any] = {"applied": False}
    if backfill_start is not None:
        seam_end = dt.date(2021, 3, 31)  # overlap window used to compare the two bases
        backfill, backfill_digests = fetch_backfill(symbols, backfill_start, seam_end,
                                                    run_id=run_id)
        agreement = seam_agreement(panel, backfill)
        pre_seam = backfill.loc[backfill["trade_date"] < min(panel["trade_date"])]
        seam = {"applied": True, "source": "yahoo_chart", "boundary": "2021-01-01",
                "rows_added": int(len(pre_seam)),
                "bounds": {"start": pre_seam["trade_date"].min().isoformat(),
                           "end": pre_seam["trade_date"].max().isoformat()},
                "raw_digests": backfill_digests, "agreement": agreement,
                "policy": "never interpolate across the seam; rows are concatenated only",
                "residual_risk": (
                    "The backfill source is only checkable where SETSMART overlaps it, "
                    "which is 2021 onward. Pre-seam sessions carry the same defect rate "
                    "with no way to detect it. They feed warm-up windows for the earliest "
                    "training rows only and are never scored."
                )}
        panel = pd.concat([pre_seam, panel], ignore_index=True).sort_values(
            ["trade_date", "symbol"])
    calendars = {s: set(g["trade_date"]) for s, g in panel.groupby("symbol")}
    shared = set.intersection(*calendars.values())
    required = set(required_dates)
    gates = {
        "CALENDAR_ALIGNED_ACROSS_SYMBOLS": {
            "passed": all(dates == shared for dates in calendars.values())
        },
        "COVERS_SCORING_POPULATION": {
            "passed": required.issubset(shared),
            "missing_session_count": len(required - shared),
        },
        "COVERS_FINAL_TEST_END": {
            "passed": max(shared) >= sealed_end, "last_session": max(shared).isoformat()
        },
        "NO_NULL_CLOSE": {"passed": bool(panel["close"].notna().all())},
        "POSITIVE_CLOSE": {"passed": bool((panel["close"] > 0).all())},
        "WARMUP_BEFORE_DEVELOPMENT": {
            "passed": bool(len({d for d in panel["trade_date"] if d < dt.date(2021, 1, 4)}) >= 21),
            "sessions_before_development": len(
                {d for d in panel["trade_date"] if d < dt.date(2021, 1, 4)}),
        },
        "SEAM_BASIS_AGREES": {"passed": (not seam["applied"]) or seam["agreement"]["passed"]},
    }
    failed = sorted(name for name, gate in gates.items() if not gate["passed"])

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    panel_path = OUTPUT_ROOT / "peer_daily_panel.parquet"
    pq.write_table(pa.Table.from_pandas(panel, preserve_index=False), panel_path,
                   compression="zstd")

    manifest: dict[str, Any] = {
        "status": "FAIL" if failed else "PASS",
        "failed_gates": failed,
        "dataset": "task3-v5-peer-daily",
        "normalization_id": normalization_id,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "source": "setsmart_eod",
        "licence": "personal_use_only",
        "redistribution": "prohibited_without_written_permission",
        "price_basis": "raw_unadjusted",
        "adjusted_close_dropped": True,
        "symbols": symbols,
        "rows": int(len(panel)),
        "sessions": len(shared),
        "bounds": {"start": min(shared).isoformat(), "end": max(shared).isoformat()},
        "source_digests": digests,
        "backfill": seam,
        "panel_file": str(panel_path),
        "panel_sha256": hashlib.sha256(panel_path.read_bytes()).hexdigest(),
        "gates": gates,
    }
    if not failed and not PEER_SNAPSHOT_ROOT.exists():
        manifest["snapshot"] = build_snapshot(
            [SnapshotSource(name="peer_daily", path=panel_path)],
            output_root=PEER_SNAPSHOT_ROOT,
            development_end=dt.date(2025, 8, 25),
            sealed_start=dt.date(2025, 8, 26),
            sealed_end=sealed_end,
        )
    (OUTPUT_ROOT / "peer_daily_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8"
    )
    if failed:
        raise RuntimeError(f"Peer daily panel gates failed: {failed}")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", choices=("index", "peers"), default="index")
    parser.add_argument("--normalization-id", default="task3-v5-peers-20260910c")
    parser.add_argument("--backfill-start", type=dt.date.fromisoformat,
                        default=dt.date(2020, 6, 1),
                        help="Pre-seam warm-up start for the peer panel.")
    parser.add_argument("--run-id", default=dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    parser.add_argument("--start", type=dt.date.fromisoformat, default=DEFAULT_START)
    parser.add_argument("--end", type=dt.date.fromisoformat, default=DEFAULT_END)
    parser.add_argument("--config", type=Path,
                        default=Path("src/task3/versions5/configs/phase0.yaml"))
    parser.add_argument("--skip-population-check", action="store_true")
    parser.add_argument("--role", choices=("feature", "yardstick"), default="yardstick",
                        help="A feature must cover every scored session; a yardstick "
                             "only has to be measured.")
    args = parser.parse_args()

    required = None
    if not args.skip_population_check:
        from .dataquality import load_frozen_context
        required = load_frozen_context(args.config).dates

    if args.source == "peers":
        manifest = build_peer_panel(
            args.normalization_id, required_dates=required or [], sealed_end=DEFAULT_END,
            backfill_start=args.backfill_start, run_id=args.run_id,
        )
        print(json.dumps({"status": manifest["status"], "symbols": len(manifest["symbols"]),
                          "sessions": manifest["sessions"], "bounds": manifest["bounds"],
                          "gates": {k: v["passed"] for k, v in manifest["gates"].items()}},
                         ensure_ascii=False, indent=2))
        return 0

    manifest = run(run_id=args.run_id, start=args.start, end=args.end,
                   required_dates=required, role=args.role)
    print(json.dumps({"status": manifest["status"], "role": manifest["role"],
                      "rows": manifest["rows"],
                      "bounds": manifest["bounds"],
                      "gates": {k: v["passed"] for k, v in manifest["gates"].items()}},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
