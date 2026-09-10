"""Price-basis, point-in-time, and corrected diagnostic audit for V3.4."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from ..minute_research.data import write_json
from ..target import official_set_tick_size


def build(config: dict, root: Path, output: Path) -> dict:
    daily = pd.read_parquet(root / config["daily_dataset"] / "daily_reference.parquet")
    official = pd.read_parquet(
        root / config["official_primary_daily"],
        filters=[("trade_date", "<", pd.Timestamp(config["sealed_start"]))])
    primary = daily.loc[daily.symbol.isin(config["primary_symbols"])].copy()
    overlap = primary.merge(
        official[["symbol", "trade_date", "close"]],
        on=["symbol", "trade_date"], suffixes=("_setsmart", "_official"),
        validate="one_to_one")
    close_error = np.abs(overlap.close_setsmart - overlap.close_official)
    mid = (primary.bid + primary.offer) / 2
    spread = primary.offer - primary.bid
    ticks = pd.Series([
        float(official_set_tick_size(value, trade_date=date))
        for value, date in zip(mid, primary.trade_date, strict=True)
    ], index=primary.index)
    spread_ticks = spread / ticks
    vwap = 1000 * primary.total_value_m_baht / primary.total_volume_k_shares
    vwap_gap_bps = 1e4 * (primary.close / vwap - 1)
    result = {
        "status": "PASS_WITH_UNRESOLVED_POINT_IN_TIME_BASIS",
        "sealed_test_materialized_or_scored": False,
        "official_reference_rows_loaded": int(len(official)),
        "official_reference_max_date_loaded": str(official.trade_date.max().date()),
        "sealed_reference_rows_loaded": int(
            (official.trade_date >= pd.Timestamp(config["sealed_start"])).sum()),
        "setsmart_price_basis": sorted(primary.price_basis.unique().tolist()),
        "overlap_rows": int(len(overlap)),
        "official_close_exact_fraction": float((close_error <= 1e-12).mean()),
        "maximum_official_close_error_baht": float(close_error.max()),
        "nonpositive_spread_rows": int((spread <= 0).sum()),
        "close_outside_bid_offer_rows": int(
            ((primary.close < primary.bid) | (primary.close > primary.offer)).sum()),
        "nonintegral_spread_tick_rows": int(
            (~np.isclose(spread_ticks, np.round(spread_ticks), atol=1e-8)).sum()),
        "vwap_gap_bps": {
            "median": float(vwap_gap_bps.median()),
            "p01": float(vwap_gap_bps.quantile(.01)),
            "p99": float(vwap_gap_bps.quantile(.99)),
        },
        "publication_timestamp_available": False,
        "corporate_action_metadata_in_setsmart_archive": False,
        "conclusion": (
            "Primary SETSMART closes match the available primary daily reference "
            "on overlap and quote arithmetic is internally consistent. The archive "
            "declares adjusted prices but contains neither original publication "
            "timestamps nor corporate-action metadata, so historical point-in-time "
            "adjustment validity cannot be proven from these files. V3.4 adds no "
            "SETSMART feature and keeps V3 inputs unchanged."),
    }
    if (result["sealed_reference_rows_loaded"]
            or result["official_close_exact_fraction"] != 1.0
            or result["nonpositive_spread_rows"]
            or result["close_outside_bid_offer_rows"]
            or result["nonintegral_spread_tick_rows"]):
        raise ValueError("Price-basis arithmetic audit failed")
    write_json(output / "price_basis_audit.json", result)
    lines = [
        "# Task 1 V3.4 price-basis audit", "",
        f"Status: **{result['status']}**", "",
        f"- Exact primary close matches: {result['official_close_exact_fraction']:.2%} over {result['overlap_rows']:,} rows",
        f"- Nonpositive spreads: {result['nonpositive_spread_rows']}",
        f"- Close outside Bid/Offer: {result['close_outside_bid_offer_rows']}",
        f"- Nonintegral spread in official ticks: {result['nonintegral_spread_tick_rows']}",
        "", result["conclusion"], "",
        "All daily model fields in V3.1/V3.2 were shifted by one symbol trading day. That establishes date ordering, but the supplied archive alone cannot establish whether adjusted historical values were known in the same form on each original date.",
    ]
    (output / "PRICE_BASIS_AUDIT.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    return result
