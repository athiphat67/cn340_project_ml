"""G2 - Label, basis & corporate action (docs/04 section 5, E2.1-E2.6).
Zone: A (full) + count in B; never touches S2_SEALED.

The corporate-action ledger reaches `2026-08-20`, so it is the one input of this
script that used to cross the seal. `common.load_ca_ledger` now bounds it: events
dated after `2025-08-25` are dropped and the summary blocks computed over them
are withheld, so E2.3 and E2.6 report the visible window, not the whole ledger.
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

import common as c


def e21_closing_label_vs_official(symbol: str, bars: pd.DataFrame, labels: pd.DataFrame) -> dict:
    closing = bars[bars["session"] == "closing_label"][["trade_date", "close"]].rename(columns={"close": "closing_label_close"})
    lab = labels[labels["symbol"] == symbol][["trade_date", "close", "source"]].rename(columns={"close": "official_close"})
    merged = closing.merge(lab, on="trade_date", how="inner")
    merged["match"] = (merged["closing_label_close"] - merged["official_close"]).abs() < 0.005

    out = {"n_joined": int(merged.shape[0])}
    for src, sub in merged.groupby("source"):
        out[src] = {
            "n": int(sub.shape[0]),
            "pct_match": round(100 * sub["match"].mean(), 3),
            "mismatch_sample": sub[~sub["match"]].head(5)[["trade_date", "closing_label_close", "official_close"]].to_dict("records"),
        }
    return out


def e22_label_source_boundary(symbol: str, labels: pd.DataFrame) -> dict:
    lab = labels[labels["symbol"] == symbol].sort_values("trade_date")
    boundary = date(2021, 1, 4)
    before = lab[lab["trade_date"] < boundary]["source"].unique().tolist()
    after = lab[lab["trade_date"] >= boundary]["source"].unique().tolist()
    exact_switch_row = lab[lab["trade_date"] == boundary]
    return {
        "sources_before_boundary": before,
        "sources_on_and_after_boundary": after,
        "boundary_date": str(boundary),
        "row_at_boundary_source": exact_switch_row["source"].tolist(),
        "clean_switch": before == ["yahoo_chart"] and "setsmart_eod" in after and "yahoo_chart" not in after,
    }


def e23_adjusted_price_parity(ledger: dict) -> dict:
    """The ledger's own parity verdict, or the reason it is not available.

    `adjusted_price_parity` compares 1,369 daily rows per symbol — S1 plus the
    sealed year — so it is a statement about S2 rows and `common.load_ca_ledger`
    withholds it until the seal opens (docs/04 section 1.1 item 2).
    """
    value = ledger.get("adjusted_price_parity", {})
    if value == c.WITHHELD:
        return {
            "status": c.WITHHELD,
            "reason": "computed over a window that includes S2_SEALED",
            "reopen_at": "confirm-predict, after the champion is frozen",
        }
    return value


def _xd_tables(ledger: dict):
    events = ledger["events"]
    benefit_sign = [e for e in events if e["source"] == "setsmart_historical_trading.benefit_sign"]
    yahoo = [e for e in events if e["source"] == "yahoo_chart.events"]
    benefit_dates = {(e["symbol"], e["event_date"]) for e in benefit_sign}
    yahoo_amount = {(e["symbol"], e["event_date"]): e["amount"] for e in yahoo}
    return benefit_sign, yahoo, benefit_dates, yahoo_amount


def e24_xd_unknown(ledger: dict) -> dict:
    _, _, benefit_dates, yahoo_amount = _xd_tables(ledger)
    is_xd_dates = benefit_dates | set(yahoo_amount.keys())

    out = {}
    for symbol in c.SYMBOLS:
        sym_xd = sorted(d for (s, d) in is_xd_dates if s == symbol)
        unknown = [d for d in sym_xd if (symbol, d) not in yahoo_amount]
        s0_s1_unknown = [d for d in unknown if date.fromisoformat(d) <= c.S1_END]
        out[symbol] = {
            "n_is_xd_dates_total": len(sym_xd),
            "n_XD_UNKNOWN_total": len(unknown),
            "n_XD_UNKNOWN_in_S0_S1": len(s0_s1_unknown),
            "XD_UNKNOWN_dates_in_S0_S1": s0_s1_unknown,
        }
    return out


def e25_ca_window_open(ledger: dict, xd_unknown: dict) -> dict:
    """f0c_ca_window_open registry formula (docs/03a line 177):
    int(any(xd_unknown[t-60:t])) -- a CAUSAL, backward-looking window over the
    60 preceding trading days plus the current day (61 total), not a
    symmetric +/-30 calendar window."""
    import pyarrow.parquet as pq

    out = {}
    for symbol in c.SYMBOLS:
        unknown_dates = set(date.fromisoformat(d) for d in xd_unknown[symbol]["XD_UNKNOWN_dates_in_S0_S1"])

        raw_dates = pd.Series(
            pq.read_table(c.BARS_10M[symbol], columns=["trade_date"]).column("trade_date").to_pandas()
        ).unique()
        raw_dates = sorted(d for d in raw_dates if d <= c.S1_END)  # trading-day index order

        if not unknown_dates:
            out[symbol] = {"prevalence_pct": 0.0, "n_days_in_window": 0, "n_total_days": len(raw_dates)}
            continue

        flagged = [False] * len(raw_dates)
        unknown_idx = [i for i, d in enumerate(raw_dates) if d in unknown_dates]
        for idx in unknown_idx:
            for j in range(idx, min(idx + 61, len(raw_dates))):
                flagged[j] = True
        in_window = sum(flagged)

        out[symbol] = {
            "prevalence_pct": round(100 * in_window / len(raw_dates), 2),
            "n_days_in_window": in_window,
            "n_total_days": len(raw_dates),
            "window_definition": "causal, t-60..t in trading-day index (61 days), per registry formula",
        }
    return out


def e26_xd_event_counts(ledger: dict) -> dict:
    """XD event counts over the visible window only.

    The ledger reaches `2026-08-20`, i.e. into `S2_SEALED`. The existence and the
    date of an XD event inside the sealed window is row-level information about
    it, so the counts below are taken after `common.load_ca_ledger` drops those
    events; `event_visibility` records how many were withheld. The protocol's
    "48 + 40 = 88" is the whole-ledger figure and is no longer the comparable
    number — it is kept here as the pre-fix reference only.
    """
    benefit_sign, yahoo, _, _ = _xd_tables(ledger)
    boundary = "2021-02-19"
    yahoo_in_official_era = [e for e in yahoo if e["event_date"] >= boundary]
    return {
        "visibility": ledger.get("event_visibility", {}),
        "XD_OFFICIAL_benefit_sign_count_visible": len(benefit_sign),
        "XD_UNVERIFIED_yahoo_count_visible": len(yahoo),
        "total_visible": len(benefit_sign) + len(yahoo),
        "protocol_claim_whole_ledger_pre_fix": "48 + 40 = 88 events",
        "yahoo_events_overlapping_official_era_diagnostic": len(yahoo_in_official_era),
    }


def run() -> dict:
    ledger = c.load_ca_ledger()
    labels = c.load_labels()
    report = {"E2.3_adjusted_price_parity": e23_adjusted_price_parity(ledger)}
    xd_unknown = e24_xd_unknown(ledger)
    report["E2.4_xd_unknown"] = xd_unknown
    report["E2.5_ca_window_open"] = e25_ca_window_open(ledger, xd_unknown)
    report["E2.6_xd_event_counts"] = e26_xd_event_counts(ledger)

    report["E2.1_closing_label_vs_official"] = {}
    report["E2.2_label_source_boundary"] = {}
    for symbol in c.SYMBOLS:
        bars = c.load_10m(symbol)
        report["E2.1_closing_label_vs_official"][symbol] = e21_closing_label_vs_official(symbol, bars, labels)
        report["E2.2_label_source_boundary"][symbol] = e22_label_source_boundary(symbol, labels)

    c.save_json(report, "g2_label_basis.json")
    return report


if __name__ == "__main__":
    r = run()
    import json

    print(json.dumps(r, indent=2, default=str, ensure_ascii=False)[:3000])
