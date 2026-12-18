from __future__ import annotations

from datetime import date

import pytest

from src.task3.versions8.pipeline.data_phase import parse_name, read_bars

HEADER = "time,open,high,low,close,Volume\n"


def _csv(*times: str) -> bytes:
    return (HEADER + "".join(f"{t},10,11,9,10.5,100\n" for t in times)).encode()


def test_parse_name_reads_group_sector_symbol_and_timeframe():
    assert parse_name("SET_DATA_EXPORT/STOCK/BANK/SET_DLY_KBANK, 10_f4b36.csv") == {
        "group": "stock", "sector": "BANK", "exchange": "SET_DLY", "symbol": "KBANK", "minutes": 10}
    assert parse_name("SET_DATA_EXPORT/TFEX/TFEX_S501!, 30_9a450.csv")["symbol"] == "S501!"


def test_read_bars_keeps_bangkok_start_and_drops_the_partial_export_day():
    df = read_bars(_csv("2026-08-28T16:45:00+07:00", "2026-08-31T09:45:00+07:00"), 10)
    assert list(df["trade_date"]) == [date(2026, 8, 28)]
    assert df["bar_start"].iat[0].strftime("%H:%M %Z") == "16:45 +07"
    assert (df["bar_end"] - df["bar_start"]).iat[0].seconds == 600


def test_read_bars_refuses_a_file_that_reaches_past_the_cutoff():
    with pytest.raises(ValueError, match="cutoff"):
        read_bars(_csv("2026-08-28T10:00:00+07:00", "2026-09-07T10:00:00+07:00"), 30)
