from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from src.live_fetcher.market_data import settrade_openapi as st
from src.live_fetcher.market_data.source_merge import merge_by_trade_date
from src.live_fetcher.prediction.missing_bars import prepare_session_bars
from src.live_fetcher.prediction.input_snapshot import _record

THAI = ZoneInfo("Asia/Bangkok")
DAY = date(2026, 12, 14)


def at(hh, mm):
    return datetime(2026, 12, 14, hh, mm, tzinfo=THAI)


def yahoo_rows(n=30, start=(10, 0)):
    first = at(*start)
    return [{"timestamp": (first + timedelta(minutes=i)).isoformat(), "close": 100 + i * 0.25,
             "volume": 1000 + i} for i in range(n)]


def candles(rows, label_shift=1, price=lambda r: r["close"], vol=lambda r: r["volume"], extra=0):
    """Settrade-like column payload labelled by bar end (label_shift=1)."""
    stamps = [datetime.fromisoformat(r["timestamp"]) + timedelta(minutes=label_shift) for r in rows]
    stamps += [stamps[-1] + timedelta(minutes=i + 1) for i in range(extra)]
    closes = [price(r) for r in rows] + [200.0 + i for i in range(extra)]
    vols = [vol(r) for r in rows] + [500.0] * extra
    return {"time": [int(s.timestamp()) for s in stamps], "open": closes, "high": closes, "low": closes,
            "close": closes, "volume": vols}


class FakeStore:
    def __init__(self, yahoo):
        self.yahoo, self.appended = yahoo, []

    def provider_bar_rows(self, symbol, *, trade_date=None, limit=500, source="yahoo_chart_1m"):
        return self.yahoo

    def append_provider_bars(self, rows):
        self.appended.extend(rows)
        return len(rows)


class FakeMarket:
    def __init__(self, payload):
        self.payload = payload

    def get_candlestick(self, **_):
        return self.payload


def run(payload, yahoo, tmp_path, now=at(12, 40)):
    store = FakeStore(yahoo)
    result = st.refresh(store, ["ADVANC"], DAY, market_data=FakeMarket(payload),
                        alignment_path=tmp_path / "a.json", clock=lambda: now)
    return result, store


def test_without_credentials_nothing_is_called():
    assert st.refresh(None, ["ADVANC"], DAY, env={}) == {"status": "NOT_CONFIGURED"}


def test_bar_end_labels_are_aligned_to_yahoo_bar_open(tmp_path):
    yahoo = yahoo_rows()
    result, store = run(candles(yahoo, extra=5), yahoo, tmp_path)
    assert result["symbols"]["ADVANC"]["status"] == "PASS"
    assert result["symbols"]["ADVANC"]["offset"] == -1
    assert store.appended[0]["timestamp"] == at(10, 0).isoformat()
    assert store.appended[-1]["timestamp"] == at(10, 34).isoformat()
    assert all(r["source"] == st.SOURCE and r["source_symbol"] == "ADVANC" for r in store.appended)


def test_mismatched_prices_are_rejected_and_nothing_is_written(tmp_path):
    yahoo = yahoo_rows()
    result, store = run(candles(yahoo, price=lambda r: r["close"] + 1), yahoo, tmp_path)
    assert result["symbols"]["ADVANC"] == {"status": "REJECTED", "reason": "closes_do_not_match_yahoo",
                                           "candles": 30}
    assert store.appended == [] and result["status"] == "PARTIAL"


def test_volume_in_other_units_is_rejected(tmp_path):
    yahoo = yahoo_rows()
    result, store = run(candles(yahoo, vol=lambda r: r["volume"] / 100), yahoo, tmp_path)
    assert result["symbols"]["ADVANC"]["reason"] == "volume_scale_mismatch" and store.appended == []


def test_unclosed_bar_and_off_session_minutes_are_dropped(tmp_path):
    yahoo = yahoo_rows(n=20, start=(12, 10))
    result, store = run(candles(yahoo, extra=5), yahoo, tmp_path, now=at(12, 31))
    # 12:10..12:29 are in session; candles after 12:30 are outside the morning session.
    assert store.appended[-1]["timestamp"] == at(12, 29).isoformat()


def test_saved_alignment_is_reused_when_yahoo_has_no_bars_yet(tmp_path):
    yahoo = yahoo_rows()
    run(candles(yahoo), yahoo, tmp_path)
    result, store = run(candles(yahoo), [], tmp_path)
    assert result["symbols"]["ADVANC"]["status"] == "PASS" and result["symbols"]["ADVANC"]["offset"] == -1


def test_never_verified_and_no_yahoo_writes_nothing(tmp_path):
    result, store = run(candles(yahoo_rows()), [], tmp_path)
    assert result["symbols"]["ADVANC"]["status"] == "UNVERIFIED" and store.appended == []


def record(source, minute, close=100.0, day="2026-12-14"):
    start = at(*minute)
    return {"kind": "bars", "data_kind": "provider_1m_bar", "symbol": "ADVANC", "provider_symbol": "ADVANC",
            "source": source, "interval": "1m", "trade_date": day, "event_start": start.isoformat(),
            "event_end": (start + timedelta(minutes=1)).isoformat(),
            "received_at": (start + timedelta(minutes=2)).isoformat(),
            "ingested_at": (start + timedelta(minutes=2)).isoformat(), "timestamp_convention": "bar_open",
            "price_basis": "raw", "fields": {k: close for k in ("open", "high", "low", "close")} | {"volume": 1.0},
            "units": {k: "THB" for k in ("open", "high", "low", "close")} | {"volume": "shares"}, "content_hash": "a" * 64, "revision_id": f"{source}{minute}", "revision_no": 0,
            "complete": True, "session": "morning", "quality": "degraded", "reference_kind": None,
            "is_imputed": False}


def test_merge_uses_settrade_only_after_the_last_yahoo_bar():
    yahoo = [record("yahoo_chart_1m", (10, m)) for m in range(0, 20)]
    settrade = [record("settrade_open_api_1m", (10, m)) for m in range(10, 30)]
    merged = merge_by_trade_date([], yahoo, settrade)
    assert [r["source"] for r in merged].count("settrade_open_api_1m") == 10
    assert min(r["event_start"] for r in merged if r["source"] == "settrade_open_api_1m") == at(10, 20).isoformat()


def test_session_bars_join_yahoo_and_settrade_without_filling_the_tail():
    rows = [_record(r) for r in merge_by_trade_date(
        [], [record("yahoo_chart_1m", (10, m)) for m in range(0, 20)],
        [record("settrade_open_api_1m", (10, m), 101.0) for m in range(20, 30)])]
    bars = prepare_session_bars(rows, symbol="ADVANC", source=frozenset({"yahoo_chart_1m", "settrade_open_api_1m"}),
                                session="morning", start=at(10, 0), end=at(12, 30),
                                event_cutoff=at(10, 30), receipt_cutoff=at(12, 0))
    assert len(bars) == 30 and not any(b.imputed for b in bars)
    assert bars[-1].close == 101.0
