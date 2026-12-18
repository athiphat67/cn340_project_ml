from src.live_fetcher.market_data import supabase_storage as storage_module
from src.live_fetcher.market_data.supabase_storage import SupabaseStorage


def row(symbol, day, minute, dataset="d1", interval="1m", imputed=False):
    stamp = f"{day}T10:{minute:02d}:00+07:00"
    return {"dataset_id": dataset, "source": "pi_securities_mt5", "symbol": symbol, "interval": interval,
            "timestamp": stamp, "bar_end": stamp, "trade_date": day, "open": 1, "high": 1, "low": 1,
            "close": 1, "volume": 1, "session": "morning", "is_imputed": imputed, "is_complete": True,
            "raw_sha256": "x", "source_row_number": minute, "source_timezone": "Asia/Bangkok",
            "received_at": "2026-11-16T00:00:00+00:00", "recorded_at": "2026-11-16T00:00:00+00:00"}


class FakeStore(SupabaseStorage):
    def __init__(self, rows, newest="2026-11-16T00:00:00+00:00"):
        super().__init__("http://db.test", "key")
        self.rows, self.newest, self.page_calls = rows, newest, 0

    def _request(self, method, table, *, query=None, rows=None, prefer=None, response_headers=None):
        params = dict(query)
        if params["select"] == "recorded_at":
            response_headers["content-range"] = f"0-0/{len(self.rows)}"
            return [{"recorded_at": self.newest}]
        self.page_calls += 1
        offset = int(params["offset"])
        page = sorted(self.rows, key=lambda r: (r["symbol"], r["interval"], r["timestamp"], r["dataset_id"]))
        page = page[offset:offset + 1000]
        response_headers["content-range"] = (f"{offset}-{offset + len(page) - 1}/{len(self.rows)}"
                                             if page else f"*/{len(self.rows)}")
        return page


def reset(monkeypatch, tmp_path):
    monkeypatch.setattr(storage_module, "PI_MT5_CACHE_DIR", tmp_path)
    storage_module._PI_MT5_MEMORY.clear()
    storage_module._PI_MT5_FINGERPRINT.clear()


ROWS = [row("KBANK", "2026-11-10", 1), row("ADVANC", "2026-11-10", 2, "d2"), row("ADVANC", "2026-11-10", 2, "d1"),
        row("ADVANC", "2026-11-12", 3), row("ADVANC", "2026-11-14", 4, imputed=True),
        row("ADVANC", "2026-11-13", 5, interval="1d")]


def test_filters_like_the_server_query_and_keeps_every_revision(monkeypatch, tmp_path):
    reset(monkeypatch, tmp_path)
    store = FakeStore(ROWS)
    got = store.pi_mt5_bars(("KBANK", "ADVANC"), "2026-11-10", "2026-11-12", intervals=("1m",),
                            include_imputed=False)
    assert [(r["symbol"], r["trade_date"], r["dataset_id"]) for r in got] == [
        ("ADVANC", "2026-11-10", "d1"), ("ADVANC", "2026-11-10", "d2"), ("ADVANC", "2026-11-12", "d1"),
        ("KBANK", "2026-11-10", "d1")]
    assert len(store.pi_mt5_bars(("ADVANC",), "2026-11-10", "2026-11-14", intervals=("1m",),
                                 include_imputed=True)) == 4
    assert store.pi_mt5_bars(("ADVANC",), "2026-11-10", "2026-11-14", intervals=("1d",))[0]["interval"] == "1d"


def test_disk_cache_is_reused_by_a_new_process_and_rebuilt_on_change(monkeypatch, tmp_path):
    reset(monkeypatch, tmp_path)
    FakeStore(ROWS).pi_mt5_bars(("ADVANC",), "2026-11-10", "2026-11-12")
    storage_module._PI_MT5_MEMORY.clear()
    storage_module._PI_MT5_FINGERPRINT.clear()
    again = FakeStore(ROWS)
    again.pi_mt5_bars(("ADVANC",), "2026-11-10", "2026-11-12")
    assert again.page_calls == 0
    storage_module._PI_MT5_FINGERPRINT.clear()
    changed = FakeStore(ROWS + [row("ADVANC", "2026-11-12", 9, "d3")], newest="2026-12-01T00:00:00+00:00")
    assert len(changed.pi_mt5_bars(("ADVANC",), "2026-11-12", "2026-11-12")) == 2
    assert changed.page_calls == 1


def test_returned_rows_are_copies(monkeypatch, tmp_path):
    reset(monkeypatch, tmp_path)
    store = FakeStore(ROWS)
    store.pi_mt5_bars(("KBANK",), "2026-11-10", "2026-11-10")[0]["close"] = 999
    assert store.pi_mt5_bars(("KBANK",), "2026-11-10", "2026-11-10")[0]["close"] == 1
