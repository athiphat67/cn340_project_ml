"""G0 - Contract verification (docs/04 section 3, E0.1-E0.5).
Zone: date-level metadata across all splits; row-level values stay <= SEAL_BOUNDARY.
"""
from __future__ import annotations

from datetime import date

import pandas as pd
import pyarrow.parquet as pq

import common as c


def e01_hashes() -> dict:
    return {name: c.sha256_file(path) for name, path in c.INPUTS.items()}


def e02_contract(symbol: str, df: pd.DataFrame) -> dict:
    dup = df.duplicated(subset=["symbol", "interval", "timestamp"]).sum()
    minutes = df["timestamp"].dt.minute
    on_grid = minutes.isin([0, 10, 20, 30, 40, 50])
    off_grid_n = int((~on_grid).sum())
    ohlc_ok = (df["low"] <= df[["open", "close"]].min(axis=1)) & (
        df[["open", "close"]].max(axis=1) <= df["high"]
    )
    a3_fail = df[~ohlc_ok]
    return {
        "symbol": symbol,
        "n_rows": int(df.shape[0]),
        "duplicate_pk_count": int(dup),
        "off_grid_bar_count": off_grid_n,
        "a3_ohlc_violations": int((~ohlc_ok).sum()),
        "a3_violation_sample": a3_fail.head(5)[["trade_date", "timestamp", "open", "high", "low", "close"]].to_dict("records"),
    }


def e03_session_taxonomy(symbol: str, df: pd.DataFrame) -> dict:
    counts = df["session"].value_counts().to_dict()
    intermission = df[df["session"] == "intermission"]
    intermission_bar_end_times = sorted(intermission["bar_end"].dt.strftime("%H:%M").unique().tolist())
    return {
        "symbol": symbol,
        "session_counts": {k: int(v) for k, v in counts.items()},
        "intermission_bar_end_times_seen": intermission_bar_end_times,
        "intermission_all_1400": intermission_bar_end_times == ["14:00"],
    }


def e04_reconciliation() -> dict:
    out = {}
    for symbol in c.SYMBOLS:
        raw_10m_dates = pd.Series(
            pq.read_table(c.BARS_10M[symbol], columns=["trade_date"]).column("trade_date").to_pandas()
        ).unique()
        raw_10m_dates = pd.Series(sorted(raw_10m_dates))

        label_dates = pq.read_table(c.INPUTS["I3_LABELS"], columns=["trade_date", "symbol"]).to_pandas()
        label_dates = label_dates[label_dates["symbol"] == symbol]["trade_date"]
        label_dates = pd.Series(sorted(label_dates.unique()))

        raw_set = set(raw_10m_dates)
        label_set = set(label_dates)
        both = raw_set & label_set
        feature_no_label = sorted(raw_set - label_set)
        label_no_feature = sorted(label_set - raw_set)

        def in_range(dts, start=None, end=None):
            return {d for d in dts if (start is None or d >= start) and (end is None or d <= end)}

        s0_raw = in_range(raw_set, c.UNIVERSE_START[symbol], c.S0_END)
        s0_eligible = in_range(both, c.UNIVERSE_START[symbol], c.S0_END)
        s1_raw = in_range(raw_set, c.S1_START, c.S1_END)
        s1_eligible = in_range(both, c.S1_START, c.S1_END)
        s2_raw = in_range(raw_set, c.S2_START, date(2026, 8, 25))
        s2_eligible = in_range(both, c.S2_START, date(2026, 8, 25))

        out[symbol] = {
            "raw_10m_days_total": len(raw_set),
            "label_days_total": len(label_set),
            "feature_no_label_days": [str(d) for d in feature_no_label],
            "label_no_feature_days_sample": [str(d) for d in label_no_feature[:5]] + (["..."] if len(label_no_feature) > 5 else []),
            "label_no_feature_count": len(label_no_feature),
            "S0_raw_count": len(s0_raw),
            "S0_eligible_count_E1_only": len(s0_eligible),
            "S1_raw_count": len(s1_raw),
            "S1_eligible_count_E1_only": len(s1_eligible),
            "S2_raw_count_dates_only": len(s2_raw),
            "S2_eligible_count_dates_only_E1_only": len(s2_eligible),
            "protocol_claims": {
                "raw_10m_days": 2277 if symbol == "ADVANC" else 2280,
                "S0_eligible": 907 if symbol == "ADVANC" else 910,
                "S1_eligible": 1124,
                "S2_eligible": 242,
            },
        }
    return out


def e05_calendar_derived() -> dict:
    out = {}
    for symbol in c.SYMBOLS:
        raw_10m_dates = pd.Series(
            pq.read_table(c.BARS_10M[symbol], columns=["trade_date"]).column("trade_date").to_pandas()
        ).unique()
        raw_10m_dates = pd.Series(sorted(raw_10m_dates))
        window = raw_10m_dates[(raw_10m_dates >= c.S1_START) & (raw_10m_dates <= date(2021, 12, 30))]
        out[symbol] = {
            "calendar_derived_days_in_S1_2021": int(len(window)),
            "range": [str(c.S1_START), "2021-12-30"],
        }
    return out


def run() -> dict:
    report = {"E0.1_hashes": e01_hashes(), "E0.2": {}, "E0.3": {}}
    for symbol in c.SYMBOLS:
        df = c.load_10m(symbol)
        report["E0.2"][symbol] = e02_contract(symbol, df)
        report["E0.3"][symbol] = e03_session_taxonomy(symbol, df)
    report["E0.4_reconciliation"] = e04_reconciliation()
    report["E0.5_calendar_derived"] = e05_calendar_derived()
    c.save_json(report, "g0_contract.json")
    return report


if __name__ == "__main__":
    r = run()
    import json

    print(json.dumps(r, indent=2, default=str, ensure_ascii=False)[:3000])
