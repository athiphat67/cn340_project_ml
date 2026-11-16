"""How well can an equal-weight basket of large caps stand in for the SET index?

M2 needs a market information family, and the MT5 feed carries no index. The
substitute is a market factor built from the cross-section we do have. This study
measures how much of the SET index's daily variation such a basket reproduces, so
the basket is sized on evidence instead of hope.

Development window only. Reads no target label and no sealed date. Daily raw
closes from Yahoo are used as a cheap stand-in for the intraday basket the feature
would actually use, so treat the numbers as an upper-bound guide, not the feature's
own quality. Never use `adjclose`: its values are restated by later dividends.

    python -m src.task3.versions5.studies.market_proxy_tracking
"""

from __future__ import annotations

import datetime as dt
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

DEV_START, DEV_END = dt.date(2021, 1, 4), dt.date(2025, 8, 25)
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}
OUTPUT = Path(__file__).with_name("market_proxy_tracking.json")

# Verified 2026-09-10: continuously listed across the development window with no
# split or stock dividend. GULF (2025-04-03), OR (2021-02-11), DELTA (10:1 split
# 2023-04-28) and GLOBAL (annual stock dividend) are excluded for that reason.
BANKS = ["KBANK", "BBL", "KTB", "KKP", "TISCO", "BAY"]
NON_BANKS = ["ADVANC", "PTT", "AOT", "CPALL", "SCC", "PTTEP", "BDMS", "CPN", "MINT",
             "TU", "IVL", "BEM", "KTC", "EA", "HMPRO", "CRC", "TOP", "BGRIM",
             "RATCH", "LH", "AWC", "GPSC"]

LADDER = {
    "have_now_4": ["KBANK", "ADVANC", "BBL", "KTB"],
    "plus_banks_7": ["KBANK", "ADVANC", "BBL", "KTB", "KKP", "TISCO", "BAY"],
    "plus_ptt_aot_cpall_10": ["KBANK", "ADVANC", "BBL", "KTB", "KKP", "TISCO", "BAY",
                              "PTT", "AOT", "CPALL"],
    "plus_scc_pttep_bdms_13": ["KBANK", "ADVANC", "BBL", "KTB", "KKP", "TISCO", "BAY",
                               "PTT", "AOT", "CPALL", "SCC", "PTTEP", "BDMS"],
    "plus_cpn_mint_tu_ivl_17": ["KBANK", "ADVANC", "BBL", "KTB", "KKP", "TISCO", "BAY",
                                "PTT", "AOT", "CPALL", "SCC", "PTTEP", "BDMS",
                                "CPN", "MINT", "TU", "IVL"],
}


def daily_raw_close(symbol: str) -> pd.Series:
    period1 = int(dt.datetime(2021, 1, 1).timestamp())
    period2 = int(dt.datetime(DEV_END.year, DEV_END.month, DEV_END.day).timestamp())
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}"
           f"?period1={period1}&period2={period2}&interval=1d")
    payload = json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20))
    result = payload["chart"]["result"][0]
    index = [dt.datetime.utcfromtimestamp(stamp).date() for stamp in result["timestamp"]]
    close = result["indicators"]["quote"][0]["close"]  # raw close; adjclose is look-ahead
    series = pd.Series(close, index=index, dtype="float64").dropna()
    return series[(series.index >= DEV_START) & (series.index <= DEV_END)]


def run() -> dict:
    prices = {}
    for symbol in BANKS + NON_BANKS:
        prices[symbol] = daily_raw_close(f"{symbol}.BK")
        time.sleep(0.3)
    index = daily_raw_close("^SET.BK")

    frame = pd.DataFrame(prices).dropna(how="any")
    frame = frame.loc[frame.index.isin(index.index)]
    index_return = np.log(index).diff().reindex(frame.index).dropna()
    returns = np.log(frame).diff().reindex(index_return.index)

    def correlation(basket: list[str]) -> float:
        members = [name for name in basket if name in returns.columns]
        combined = returns[members].mean(axis=1)
        usable = combined.notna() & index_return.notna()
        return float(np.corrcoef(combined[usable], index_return[usable])[0, 1])

    baskets = {name: {"members": members, "n": len(members),
                      "correlation": round(correlation(members), 4),
                      "r_squared": round(correlation(members) ** 2, 4)}
               for name, members in LADDER.items()}
    for name, members in (("all_clean", list(returns.columns)),
                          ("non_banks_only", [c for c in returns.columns if c not in BANKS])):
        baskets[name] = {"members": members, "n": len(members),
                         "correlation": round(correlation(members), 4),
                         "r_squared": round(correlation(members) ** 2, 4)}

    report = {
        "study": "equal-weight large-cap basket versus the SET index",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "window": {"start": DEV_START.isoformat(), "end": DEV_END.isoformat(),
                   "aligned_trading_days": int(len(index_return))},
        "method": ("daily log returns of raw closes, equal weight across basket members, "
                   "Pearson correlation against the SET index over the development window"),
        "caveats": [
            "daily close-to-close is a stand-in for the intraday open-to-cutoff basket the "
            "feature would use; treat these numbers as a sizing guide, not the feature's own quality",
            "equal weight, while the SET index is capitalisation weighted",
            "Yahoo raw close only; adjclose is restated by later dividends and is look-ahead",
        ],
        "baskets": baskets,
    }
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    result = run()
    print(f"{'basket':26} {'n':>3} {'corr':>8} {'R2':>8}")
    for name, payload in result["baskets"].items():
        print(f"{name:26} {payload['n']:3d} {payload['correlation']:8.4f} {payload['r_squared']:8.4f}")
