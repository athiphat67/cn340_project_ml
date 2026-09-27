"""T01: 10m->30m resampler, canonical session grid, split manifest."""

from __future__ import annotations

from datetime import time

import pandas as pd
import pytest

from conftest import make_10m_fixture
from v3_arch import build_splits_30m, session


def _to_time(h: int, m: int) -> time:
    return time(hour=h, minute=m)


class TestCanonicalGrid:
    def test_eleven_bars_per_day(self):
        assert len(session.BAR_TIMES) == 11
        assert session.MORNING_BAR_TIMES == (
            _to_time(9, 30), _to_time(10, 0), _to_time(10, 30),
            _to_time(11, 0), _to_time(11, 30), _to_time(12, 0),
        )
        assert session.AFTERNOON_BAR_TIMES == (
            _to_time(14, 0), _to_time(14, 30), _to_time(15, 0),
            _to_time(15, 30), _to_time(16, 0),
        )

    def test_cutoff_is_last_feature_bar(self):
        assert session.CUTOFF_TIME == _to_time(16, 0)
        assert session.is_cutoff_bar(session.AFTERNOON_BAR_TIMES[-1])


class TestResampler:
    def test_resamples_to_eleven_rows_per_day(self):
        df = make_10m_fixture(dates=["2024-03-04", "2024-03-05"])
        out = build_splits_30m.resample_30m(df)
        assert out["trade_date"].nunique() == 2
        assert out.groupby("trade_date").size().tolist() == [11, 11]

    def test_bar_times_are_canonical(self):
        df = make_10m_fixture(dates=["2024-03-04"])
        out = build_splits_30m.resample_30m(df)
        actual = sorted(out["timestamp"].dt.strftime("%H:%M").tolist())
        assert actual == [bt.strftime("%H:%M") for bt in session.BAR_TIMES]

    def test_no_lunch_bars(self):
        df = make_10m_fixture(dates=["2024-03-04"])
        out = build_splits_30m.resample_30m(df)
        minutes = out["timestamp"].dt.hour * 60 + out["timestamp"].dt.minute
        assert not ((minutes >= session.LUNCH_START_MINUTES + 30) & (minutes < session.LUNCH_END_MINUTES)).any()

    def test_16h_bar_close_matches_source_set_close(self):
        # The canonical 16:00 bar must fold in the 16:30 closing bar so its close
        # equals the SET daily close (last source close of the day).
        df = make_10m_fixture(dates=["2024-03-04"])
        set_close = df[df["session"] == "closing_label"]["close"].iloc[0]
        out = build_splits_30m.resample_30m(df)
        target_bar = out[(out["trade_date"].astype(str) == "2024-03-04")]
        row = target_bar[target_bar["timestamp"].dt.hour == 16].iloc[0]
        assert abs(row["close"] - set_close) < 1e-9

    def test_aggregation_semantics(self):
        dates = ["2024-03-04"]
        df = make_10m_fixture(dates=dates, seed=1)
        twenty_min = df[(df["trade_date"].astype(str) == dates[0])][
            (df["timestamp"].dt.hour == 10) & (df["timestamp"].dt.minute.isin([0, 10, 20]))
        ]
        out = build_splits_30m.resample_30m(df)
        row = out[
            (out["trade_date"].astype(str) == dates[0]) & (out["timestamp"].dt.hour == 10)
        ].iloc[0]
        assert abs(row["open"] - twenty_min["open"].iloc[0]) < 1e-9
        assert abs(row["close"] - twenty_min["close"].iloc[-1]) < 1e-9
        assert abs(row["high"] - twenty_min["high"].max()) < 1e-9
        assert abs(row["low"] - twenty_min["low"].min()) < 1e-9
        assert abs(row["volume"] - twenty_min["volume"].sum()) < 1e-9

    def test_drops_outside_session_bars(self):
        df = make_10m_fixture(dates=["2024-03-04"])
        extra = df.iloc[[0]].copy()
        extra["timestamp"] = extra["timestamp"].dt.normalize() + pd.Timedelta(hours=13)  # 13:00 lunch
        df = pd.concat([df, extra], ignore_index=True)
        out = build_splits_30m.resample_30m(df)
        assert out.groupby("trade_date").size().iloc[0] == 11

    def test_missing_column_rejected(self):
        df = make_10m_fixture(dates=["2024-03-04"]).drop(columns=["volume"])
        with pytest.raises(ValueError):
            build_splits_30m.resample_30m(df)

    def test_incomplete_session_is_identified(self):
        df = make_10m_fixture(dates=["2024-03-04", "2024-03-05"])
        missing_bar = (
            (df["trade_date"].astype(str) == "2024-03-05")
            & (df["timestamp"].dt.hour == 10)
            & (df["timestamp"].dt.minute.isin([0, 10, 20]))
        )
        out = build_splits_30m.resample_30m(df.loc[~missing_bar])
        complete, rejected = build_splits_30m.reject_incomplete_sessions(out)
        assert complete["trade_date"].astype(str).unique().tolist() == ["2024-03-04"]
        assert rejected == [
            {
                "trade_date": "2024-03-05",
                "observed_bars": 10,
                "missing_bar_times": ["10:00"],
            }
        ]


class TestSplitsBuild:
    def _write_masters(self, master_dir: Path, dates: list[str]):
        for sym, seed in (("KBANK", 1), ("ADVANC", 2)):
            make_10m_fixture(sym, dates=dates, seed=seed).to_parquet(
                master_dir / f"{sym}.parquet", index=False
            )

    def test_manifest_and_combined_files(self, tmp_path):
        master_dir = tmp_path / "masters"
        master_dir.mkdir()
        out_dir = tmp_path / "splits"
        dates = [f"2024-03-{day:02d}" for day in range(4, 14)]  # 10 days
        self._write_masters(master_dir, dates)
        manifest_path = build_splits_30m.build_splits(
            master_dir,
            {"KBANK": "KBANK.parquet", "ADVANC": "ADVANC.parquet"},
            out_dir,
            ["KBANK", "ADVANC"],
            0.70,
            0.15,
            0.15,
            {"train": "train.parquet", "valid": "valid.parquet", "test": "test.parquet"},
        )
        import json

        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert data["pipeline_version"] == "v3"
        assert data["interval"] == "30min"
        assert set(data["combined"]) == {"train", "valid", "test"}
        # 10 days split 70/15/15 -> train=7, valid=2, test=1; two symbols.
        assert data["combined"]["train"]["rows"] == 2 * 7 * 11
        assert data["combined"]["valid"]["rows"] == 2 * 2 * 11
        assert data["combined"]["test"]["rows"] == 2 * 1 * 11
        assert (out_dir / "train.parquet").exists()
        assert (out_dir / "valid.parquet").exists()
        assert (out_dir / "test.parquet").exists()
        assert (out_dir / "KBANK_train.parquet").exists()
        assert (out_dir / "KBANK_valid.parquet").exists()
        assert (out_dir / "KBANK_test.parquet").exists()
        assert data["per_symbol"][0]["split"] == "train"
        assert data["quality"]["rejected_incomplete_sessions"] == []
        assert set(data["source_sha256"]) == {"KBANK", "ADVANC"}

    def test_quality_filter_does_not_move_split_boundaries(self, tmp_path):
        master_dir = tmp_path / "masters"
        master_dir.mkdir()
        out_dir = tmp_path / "splits"
        dates = [f"2024-03-{day:02d}" for day in range(4, 14)]
        self._write_masters(master_dir, dates)
        path = master_dir / "KBANK.parquet"
        frame = pd.read_parquet(path)
        last_day = frame["trade_date"].max()
        drop = (
            (frame["trade_date"] == last_day)
            & (frame["timestamp"].dt.hour == 10)
            & frame["timestamp"].dt.minute.isin([0, 10, 20])
        )
        frame.loc[~drop].to_parquet(path, index=False)

        manifest_path = build_splits_30m.build_splits(
            master_dir,
            {"KBANK": "KBANK.parquet", "ADVANC": "ADVANC.parquet"},
            out_dir,
            ["KBANK", "ADVANC"],
            0.70,
            0.15,
            0.15,
            {"train": "train.parquet", "valid": "valid.parquet", "test": "test.parquet"},
        )
        import json

        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        kbank_test = next(
            row for row in data["per_symbol"]
            if row["symbol"] == "KBANK" and row["split"] == "test"
        )
        assert kbank_test["boundary_start"] == "2024-03-13"
        assert kbank_test["boundary_end"] == "2024-03-13"
        assert kbank_test["days"] == 0
        assert data["quality"]["rejected_incomplete_sessions"][-1]["split"] == "test"
