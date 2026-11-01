"""Provisional, completed-morning SET/sector context without changing dates."""

from __future__ import annotations

import json
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from .audit import sha256
from .contract import ContractError
from .data import validate_bars


def add_context(dataset: pd.DataFrame, contract, settings: dict):
    if settings.get("semantics") != "PROVISIONAL_USER_APPROVED_FILE_TIME_ASSUMPTION":
        raise ContractError("Context source must retain the approved provisional time status")
    path = contract.root / settings["path"]
    columns = ["context_symbol", "trade_date", "timestamp", "bar_end", "open", "high", "low", "close", "is_complete"]
    frame = pq.read_table(path, columns=columns, filters=[
        ("trade_date", ">=", contract.date("audit_start").to_pydatetime()),
        ("trade_date", "<", contract.date("protected_start").to_pydatetime()),
        ("context_symbol", "in", settings["symbols"]),
    ]).to_pandas()
    frame["trade_date"] = pd.to_datetime(frame.trade_date).dt.normalize().astype("datetime64[ns]")
    validate_bars(frame.rename(columns={"context_symbol": "symbol"}), contract, allowed_symbols=settings["symbols"])
    if not frame.empty and frame.trade_date.max() >= contract.date("protected_start"):
        raise ContractError("Protected context rows reached analysis")
    start = pd.Timestamp(settings["earliest_bucket_start"]).time()
    end = frame.bar_end.dt.tz_convert(contract.settings["timezone"]).dt.time
    keep = ((frame.timestamp.dt.tz_convert(contract.settings["timezone"]).dt.time >= start) &
            (end <= contract.clock("morning_end")) & frame.is_complete.eq(True))
    frame = frame.loc[keep].sort_values(["context_symbol", "timestamp"])
    result, names = dataset.copy(), []
    coverage = {}
    for symbol in settings["symbols"]:
        rows = []
        prefix = "ctx_" + symbol.lower() + "_"
        for day, group in frame.loc[frame.context_symbol == symbol].groupby("trade_date", sort=True):
            opening, closing = float(group.open.iloc[0]), float(group.close.iloc[-1])
            high, low = float(group.high.max()), float(group.low.min())
            late = group.loc[group.timestamp.dt.tz_convert(contract.settings["timezone"]).dt.time >= contract.clock("late_start")]
            returns = np.diff(np.log(group.close.astype(float).to_numpy()))
            rows.append({"trade_date": day,
                         prefix+"return": closing/opening-1,
                         prefix+"range": (high-low)/opening,
                         prefix+"position": (closing-low)/(high-low) if high > low else .5,
                         prefix+"volatility": float(np.sqrt(np.square(returns).sum())),
                         prefix+"late_return": float(late.close.iloc[-1])/float(late.open.iloc[0])-1 if len(late) else np.nan})
        values = pd.DataFrame(rows, columns=["trade_date", *[prefix+n for n in ["return", "range", "position", "volatility", "late_return"]]])
        result = result.merge(values, on="trade_date", how="left", validate="many_to_one")
        result[prefix+"relative_stock_return"] = result.morning_return-result[prefix+"return"]
        names.extend([c for c in result if c.startswith(prefix)])
        coverage[symbol] = int(result[prefix+"return"].notna().sum())
    evidence = {"path": str(path), "sha256": sha256(path), "coverage_rows": coverage,
                "status": "PROVISIONAL_TIME_AND_PRICE_SEMANTICS", "volume_used": False}
    if settings.get("manifest"):
        manifest = contract.root / settings["manifest"]
        evidence["source_manifest_sha256"] = sha256(manifest)
        evidence["source_warnings"] = json.loads(manifest.read_text(encoding="utf-8")).get("warnings", [])
    return result, names, evidence
