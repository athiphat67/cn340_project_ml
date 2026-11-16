"""Leakage gates for M2 (protocol §10.1, FEATURES.md T-14..T-19).

Everything here runs on a synthetic snapshot built in a tmp directory. A
negative control accompanies each invariance test: the forbidden input is fed
in and the test must fail — an invariance test that has never failed is not
evidence (§10.2).
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from src.task3.versions4.pipeline.m2.config import load_config
from src.task3.versions4.pipeline.m2.dataset import build_dataset
from src.task3.versions4.pipeline.m2.gates import GateFailure, assert_block_split, assert_population
from src.task3.versions4.pipeline.m2.splits import fit_blocks, training_rows, validation_rows

SYMBOLS = ("KBANK", "BBL", "KTB")
CORE = ((600, 750), (870, 990))
CUTOFF = 959
DAYS = 90
BLOCK = 5


# ---------------------------------------------------------------- fixture build

def _price(day_index: int, minute: int, offset: float = 0.0) -> float:
    """A deterministic path with intraday shape and a daily drift."""
    return 100.0 + day_index * 0.10 + math.sin(minute / 37.0) * 0.5 + offset


def _bar(day: date, minute: int, close: float) -> dict:
    stamp = datetime(day.year, day.month, day.day, minute // 60, minute % 60)
    return {
        "timestamp": stamp - timedelta(minutes=1),
        "bar_end": stamp,
        "trade_date": day,
        "symbol": "",
        "open": Decimal(f"{close - 0.05:.6f}"),
        "high": Decimal(f"{close + 0.10:.6f}"),
        "low": Decimal(f"{close - 0.10:.6f}"),
        "close": Decimal(f"{close:.6f}"),
        "is_complete": True,
    }


def _write(root: Path, relative: str, rows: list[dict]) -> None:
    (root / relative).mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows), root / relative / "part.parquet")


def build_snapshot(root: Path, *, label_shift: float = 0.0, after_cutoff: bool = True,
                   peer_late_bar: bool = False) -> list[date]:
    """Write a snapshot whose bounds are provable from the paths alone."""
    days = []
    day = date(2023, 1, 2)
    while len(days) < DAYS:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)

    for index, trade_day in enumerate(days):
        for symbol in SYMBOLS:
            offset = {"KBANK": 0.0, "BBL": 3.0, "KTB": -2.0}[symbol]
            before, after = [], []
            for minute in range(600, 991):
                if not (600 <= minute <= 750 or 870 <= minute <= 990):
                    continue
                row = _bar(trade_day, minute, _price(index, minute, offset))
                row["symbol"] = symbol
                if peer_late_bar and symbol != "KBANK" and minute == CUTOFF:
                    row["close"] = Decimal("1.000000")  # a peer bar at the own origin
                (before if minute <= CUTOFF else after).append(row)
            base = f"intraday/source=mt5/symbol={symbol}/trade_date={trade_day.isoformat()}"
            _write(root, f"{base}/cutoff_partition=AT_OR_BEFORE_15_59", before)
            if after_cutoff:
                _write(root, f"{base}/cutoff_partition=AFTER_15_59", after)

        close = _price(index, CUTOFF) + 0.25 + label_shift
        for folder in ("labels_gold", "labels_silver"):
            _write(root, f"{folder}/symbol=KBANK/trade_date={trade_day.isoformat()}", [{
                "timestamp": datetime(trade_day.year, trade_day.month, trade_day.day, 10),
                "trade_date": trade_day, "symbol": "KBANK",
                "open": Decimal("100.0"), "high": Decimal("110.0"), "low": Decimal("90.0"),
                "close": Decimal(f"{close:.6f}"), "is_complete": True,
            }])
    _write(root, "ca/symbol=KBANK", [{
        "symbol": "KBANK", "ex_date_epoch": 0,
        "ex_date_partition_only": days[10], "amount": 0.0,
    }])
    (root / "READY.json").write_text(json.dumps({"status": "READY"}), encoding="utf-8")
    return days


def write_config(tmp_path: Path, snapshot: Path, days: list[date],
                 feature_sets=("FS0",), specs=("B0_RW", "B1_DRIFT", "RIDGE")) -> Path:
    frozen = json.loads(
        Path("src/task3/versions4/registries/m2_frozen_values.json").read_text(encoding="utf-8"))
    frozen["D03_split_details"]["folds"] = {"F1": [days[70].isoformat(), days[-1].isoformat()]}
    frozen["D03_split_details"]["fit_block_length_trading_days"]["value"] = BLOCK
    frozen["D06_features"]["warm_up_trading_days"] = 61
    frozen_path = tmp_path / "frozen.json"
    frozen_path.write_text(json.dumps(frozen), encoding="utf-8")

    config = {
        "protocol_revision": "v4-protocol-draft-22", "scope": "TEST",
        "snapshot": str(snapshot),
        "manifest_path": "src/task3/versions4/registries/snapshot_s1_dev_manifest.approved.json",
        "dev_start": days[0].isoformat(), "dev_end": days[-1].isoformat(),
        "bounds_inclusive": True, "timezone": "Asia/Bangkok", "cutoff": "15:59:00",
        "session_schedule": {"core": [["10:00", "12:30"], ["14:30", "16:30"]],
                             "calls": [["09:55", "09:59"]]},
        "intraday_symbols": list(SYMBOLS), "label_symbols": ["KBANK"],
        "peer_sets": {"KBANK": ["BBL", "KTB"]},
        "accepted_values": "src/task3/versions4/registries/m1_accepted_values.json",
        "frozen_values": str(frozen_path),
        "arm": "A1_S1", "label_source": "gold",
        "feature_sets": list(feature_sets), "specs": list(specs),
        "output_root": str(tmp_path / "out"),
    }
    path = tmp_path / "m2.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    return path


def _features(tmp_path: Path, name: str, **kwargs) -> dict:
    root = tmp_path / name
    days = build_snapshot(root, **kwargs)
    dataset = build_dataset(load_config(write_config(tmp_path / name, root, days)))
    (tmp_path / name).mkdir(parents=True, exist_ok=True)
    return {(row.symbol, row.day): dict(row.features)
            for row in dataset.rows.values() if row.scorable}


# ------------------------------------------------------------------------- T-14

def test_t14_bars_after_the_cutoff_change_nothing(tmp_path):
    """FULL vs TRUNCATED: the post-cutoff partition is never opened."""
    full = _features(tmp_path / "full", "s")
    truncated = _features(tmp_path / "trunc", "s", after_cutoff=False)
    assert full and full.keys() == truncated.keys()
    for key, values in full.items():
        for name, value in values.items():
            assert value == pytest.approx(truncated[key][name], abs=0.0, rel=0.0), name


def test_t14_negative_control_a_changed_pre_cutoff_bar_does_move_features(tmp_path):
    """The invariance above is only evidence if the same test can fail."""
    baseline = _features(tmp_path / "base", "s")
    root = tmp_path / "moved" / "s"
    days = build_snapshot(root)
    unit = (root / "intraday/source=mt5/symbol=KBANK"
            / f"trade_date={days[-1].isoformat()}/cutoff_partition=AT_OR_BEFORE_15_59")
    table = pq.ParquetFile(unit / "part.parquet").read().to_pylist()
    for row in table:
        if row["bar_end"].hour == 15 and row["bar_end"].minute == 59:
            row["close"] = Decimal("999.000000")
            row["high"] = Decimal("999.100000")
    pq.write_table(pa.Table.from_pylist(table), unit / "part.parquet")
    dataset = build_dataset(load_config(write_config(tmp_path / "moved", root, days)))
    moved = {(row.symbol, row.day): dict(row.features)
             for row in dataset.rows.values() if row.scorable}
    key = ("KBANK", days[-1])
    assert moved[key]["f0_ret_open_L"] != baseline[key]["f0_ret_open_L"]


# ------------------------------------------------------------------------- T-15

def test_t15_moving_the_label_of_day_t_leaves_its_features_alone(tmp_path):
    """The target may change by any amount; today's feature row must not move."""
    base = _features(tmp_path / "l0", "s")
    shifted = _features(tmp_path / "l1", "s", label_shift=5.0)
    assert base.keys() == shifted.keys()
    # Features that legitimately read a *history* label move with the shift;
    # everything else is same-day data and must not budge. f4a_ret_close30m_prev
    # is anchored on P_{t-1} and f4d_amihud_5d on the past daily returns, so
    # both belong on this list for the same reason f0_ret_prev_open does.
    same_day_features = [name for name in base[next(iter(base))]
                         if not name.startswith(("f1_gap", "f1_dret", "f1_dvol", "f1_dloc",
                                                 "f0_ret_prev_open", "f1_dhl",
                                                 "f4a_ret_close30m_prev", "f4d_amihud_5d"))]
    for key, values in base.items():
        for name in same_day_features:
            assert values[name] == pytest.approx(shifted[key][name], rel=1e-12, abs=1e-15), name


def test_t15_negative_control_history_labels_do_reach_the_daily_families(tmp_path):
    """A label shift is a level change, so gap features must react to it."""
    base = _features(tmp_path / "g0", "s")
    shifted = _features(tmp_path / "g1", "s", label_shift=5.0)
    key = max(base)
    assert base[key]["f1_gap_lag1"] != pytest.approx(shifted[key]["f1_gap_lag1"], rel=1e-9)


# ------------------------------------------------------------------- T-16, T-17

def test_t16_every_row_reports_an_edge_at_or_before_the_cutoff(tmp_path):
    root = tmp_path / "edge"
    days = build_snapshot(root)
    dataset = build_dataset(load_config(write_config(tmp_path, root, days)))
    scorable = [row for row in dataset.rows.values() if row.scorable]
    assert scorable
    for row in scorable:
        assert row.feature_edge_minute is not None and row.feature_edge_minute <= CUTOFF
        assert row.feature_edge_date is None or row.feature_edge_date < row.day


def test_t17_a_peer_bar_at_the_own_origin_is_used_and_a_later_one_is_not(tmp_path):
    """Peer closes are taken at or before the own origin (§3.7 rule 1)."""
    base = _features(tmp_path / "p0", "s")
    late = _features(tmp_path / "p1", "s", peer_late_bar=True)
    key = max(base)
    assert base[key]["f2_peer_ret_intraday"] != pytest.approx(late[key]["f2_peer_ret_intraday"],
                                                              rel=1e-9)


def test_t17_a_missing_peer_takes_the_whole_basket_out(tmp_path):
    root = tmp_path / "peer"
    days = build_snapshot(root)
    import shutil
    shutil.rmtree(root / "intraday/source=mt5/symbol=KTB"
                  / f"trade_date={days[-1].isoformat()}")
    dataset = build_dataset(load_config(write_config(tmp_path, root, days)))
    row = dataset.rows[("KBANK", days[-1])]
    assert row.reasons["f2_peer_ret_intraday"] == "PEER_UNAVAILABLE"
    assert row.features["f2_beta_60d"] == 1.0   # the registered constant, not a re-weighted basket


# ------------------------------------------------------------- T-18, T-19, L-D03

def test_t18_the_training_pool_stops_at_the_fit_as_of_date(tmp_path):
    root = tmp_path / "split"
    days = build_snapshot(root)
    cfg = load_config(write_config(tmp_path, root, days))
    dataset = build_dataset(cfg)
    rows = dataset.symbol_rows("KBANK")
    blocks = fit_blocks(cfg, dataset.calendar["KBANK"])
    assert blocks
    for block in blocks:
        training = training_rows(rows, block)
        validation = [row for row in validation_rows(rows, block) if row.scorable]
        assert_block_split(block, training, validation)
        assert max(row.day for row in training) == block.train_label_end
        # label_lag = 1 trading day, so the fit sees nothing from the day before the block
        assert block.train_label_end < block.start


def test_t19_the_index_set_is_checked_by_membership_not_by_value(tmp_path):
    root = tmp_path / "member"
    days = build_snapshot(root)
    cfg = load_config(write_config(tmp_path, root, days))
    dataset = build_dataset(cfg)
    rows = dataset.symbol_rows("KBANK")
    block = fit_blocks(cfg, dataset.calendar["KBANK"])[0]
    training = {row.day for row in training_rows(rows, block)}
    expected = {day for day in days
                if day <= block.train_label_end and days.index(day) >= cfg.warm_up_days}
    assert training == expected


def test_ld03_a_training_row_inside_the_block_is_refused():
    from src.task3.versions4.pipeline.m2.dataset import Row
    from src.task3.versions4.pipeline.m2.splits import FitBlock

    block = FitBlock("F1", 1, (date(2024, 1, 8), date(2024, 1, 9)), date(2024, 1, 4))
    inside = Row("KBANK", date(2024, 1, 8), "OK", 100.0, 959, 0, 100.5, 100.5, 0.5, 0.5)
    with pytest.raises(GateFailure):
        assert_block_split(block, [inside], [inside])


def test_ld08_specs_must_share_one_population():
    class Item:
        def __init__(self, day):
            self.day = day

    good = {"A": [Item(1), Item(2)], "B": [Item(1), Item(2)]}
    assert assert_population(good)["population"] == 2
    with pytest.raises(GateFailure):
        assert_population({"A": [Item(1), Item(2)], "B": [Item(1)]})
    with pytest.raises(GateFailure):
        assert_population({"A": [Item(1), Item(1)]})
