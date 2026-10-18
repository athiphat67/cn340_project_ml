from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.task3.versions7.pipeline.features import FEATURE_NAMES
from src.task3.versions7.pipeline.m1 import (
    IMAGE_VARIANTS,
    Grid,
    demeaned,
    dm_hln,
    estimate_lambda,
    fit_predict,
    fold_rows,
    inner_split,
    jobs_for,
    load_data,
    ols_f0,
    scalers,
    snap_lambda,
)

MANIFEST = Path("src/task3/versions5_3/registries/development_folds_v53.json")
SPLIT = {"val_share": 0.2, "gap_sessions": 1}
STATS = {"block": 5, "resamples": 200, "seed": 340}


def _manifest_frame() -> tuple[pd.DataFrame, list[dict]]:
    """Two stocks over every manifest date plus 12 pre2021 origins; values are irrelevant here."""
    folds = json.loads(MANIFEST.read_text())["folds"]
    dev = sorted({d for f in folds for k in ("train_dates", "purged_dates", "validation_dates") for d in f[k]})
    pre = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2020-12-10", periods=12)]
    rows = [{"symbol": s, "origin": d, "segment": "pre2021" if d in pre else "dev"}
            for s in ("KBANK", "ADVANC") for d in pre + dev]
    return pd.DataFrame(rows), folds


def test_fold_rows_follow_the_manifest_not_validation_fold() -> None:
    frame, folds = _manifest_frame()
    for fold in folds:
        r = fold_rows(frame, fold, SPLIT)
        origin = frame["origin"]
        train, val = set(r["train"]), set(r["val"])
        assert not train & val
        assert not origin.iloc[list(train)].isin(fold["purged_dates"]).any()
        assert not origin.iloc[list(val)].isin(fold["purged_dates"]).any()
        assert set(np.flatnonzero(frame["segment"] == "pre2021")) <= train  # E13-a: in every fold
        assert not (frame["segment"].iloc[list(val)] == "pre2021").any()
        # inner pieces partition the train rows except the gap, and inner-val is the latest in time
        parts = [set(r[k]) for k in ("inner_train", "gap", "inner_val")]
        assert set.union(*parts) == train and sum(map(len, parts)) == len(train)
        assert origin.iloc[r["inner_train"]].max() < origin.iloc[r["gap"]].min() <= origin.iloc[r["inner_val"]].min()
        assert origin.iloc[r["inner_val"]].min() > origin.iloc[r["inner_train"]].max()


def test_inner_split_sizes_match_the_milestone_table() -> None:
    frame, folds = _manifest_frame()
    frame = frame.assign(origin=frame["origin"])  # 12 pre2021 stand in for 907; only the rule is checked
    r = fold_rows(frame, folds[0], SPLIT)
    n_dates = len(set(frame["origin"].iloc[r["train"]]))
    assert len(r["inner_val"]) == 2 * int(round(n_dates * 0.2))
    assert len(r["gap"]) == 2  # one session, both stocks


def test_inner_split_gap_and_share() -> None:
    parts = inner_split([f"d{i:02d}" for i in range(50)], 0.2, 1)
    assert len(parts["inner_val"]) == 10 and parts["gap"] == ["d39"] and len(parts["inner_train"]) == 39


def _synthetic(n: int = 90, seed: int = 0) -> tuple[dict, dict]:
    rng = np.random.default_rng(seed)
    frame = pd.DataFrame({"y": rng.normal(0, 0.01, n), "y_adj": rng.normal(0, 0.01, n)})
    data = {"frame": frame, "numbers": rng.normal(size=(n, 9)), "f0": rng.normal(size=(n, 8)),
            "image": {"A": rng.normal(size=(n, 17, 27)).astype(np.float32),
                      "C": rng.normal(size=(n, 5, 21)).astype(np.float32)}}
    rows = {"train": np.arange(0, 60), "inner_train": np.arange(0, 45), "gap": np.array([45]),
            "inner_val": np.arange(46, 60), "val": np.arange(60, 80)}
    return data, rows


def test_scalers_ignore_every_row_outside_inner_train() -> None:
    data, rows = _synthetic()
    before = scalers(data, "A", rows["inner_train"], "y_adj")
    data["image"]["A"][45:] += 100.0  # gap, inner-val, validation, everything after
    data["numbers"][45:] += 100.0
    data["frame"].loc[45:, "y_adj"] += 1.0
    after = scalers(data, "A", rows["inner_train"], "y_adj")
    for key in before:
        np.testing.assert_array_equal(before[key], after[key])


@pytest.mark.parametrize("variant,kind", [("A", "hybrid"), ("C", "hybrid"), ("C", "image")])
def test_fit_predict_is_deterministic_and_covers_train_and_val(variant: str, kind: str) -> None:
    data, rows = _synthetic()
    cfg = {"lr": 1e-3, "weight_decay": 1e-4, "batch_size": 16, "max_epochs": 3, "patience": 2}
    a = fit_predict(data, rows, kind, variant, "y_adj", 340, cfg)
    b = fit_predict(data, rows, kind, variant, "y_adj", 340, cfg)
    c = fit_predict(data, rows, kind, variant, "y_adj", 341, cfg)
    np.testing.assert_array_equal(a["y_hat"], b["y_hat"])
    assert not np.array_equal(a["y_hat"], c["y_hat"])
    assert sorted(a["idx"]) == sorted(np.concatenate([rows["train"], rows["val"]]))
    assert np.isfinite(a["y_hat"]).all()


def test_validation_rows_do_not_change_the_fitted_network() -> None:
    data, rows = _synthetic()
    cfg = {"lr": 1e-3, "weight_decay": 1e-4, "batch_size": 16, "max_epochs": 3, "patience": 2}
    base = fit_predict(data, rows, "hybrid", "A", "y_adj", 340, cfg)
    data["image"]["A"][rows["val"]] += 5.0
    data["numbers"][rows["val"]] += 5.0
    data["frame"].loc[rows["val"], "y_adj"] += 1.0
    moved = fit_predict(data, rows, "hybrid", "A", "y_adj", 340, cfg)
    train = np.isin(base["idx"], rows["train"])
    np.testing.assert_array_equal(base["y_hat"][train], moved["y_hat"][train])  # E13-a, M0 review §5.2


def _grid_frame() -> tuple[pd.DataFrame, list[dict], Grid]:
    """Two stocks over 8 validation days in 2 folds, plus 6 train days; prices are made up."""
    rng = np.random.default_rng(1)
    days = [f"2022-01-{d:02d}" for d in range(3, 17)]
    folds = [{"fold_id": 1, "validation_dates": days[6:10]}, {"fold_id": 2, "validation_dates": days[10:14]}]
    frame = pd.DataFrame([{"symbol": s, "origin": d, "close_t": 100.0 + i, "close_next": 100.0 + i + rng.normal(),
                           "xd_offset_thb": 2.0 if (s == "KBANK" and d == days[7]) else 0.0,
                           "xd_all_thb": 2.0 if (s == "KBANK" and d == days[7]) else 0.0}
                          for s in ("KBANK", "ADVANC") for i, d in enumerate(days)])
    return frame, folds, Grid(frame, folds, ["KBANK", "ADVANC"])


def test_grid_price_applies_the_xd_offset_after_the_exponential() -> None:
    frame, _, grid = _grid_frame()
    assert grid.idx.shape == (2, 8)
    price = grid.price(0.01, 0.9)
    np.testing.assert_allclose(price, grid.close * np.exp(0.01) - 0.9 * grid.offset)
    assert grid.offset.sum() == 2.0 and grid.price(0.0, 0.0).tolist() == grid.close.tolist()


def test_demeaned_subtracts_the_folds_train_mean_and_keeps_every_row() -> None:
    frame, folds, grid = _grid_frame()
    rows = []
    for fold, mean in ((1, 0.5), (2, 1.5)):
        for r in range(len(frame)):
            rows.append({"fold": fold, "row": r, "split": "train", "y_hat": mean})  # train mean = mean
        for r in grid.idx[:, grid.fold == fold].ravel():
            rows.append({"fold": fold, "row": r, "split": "val", "y_hat": mean + 0.25})
    out = demeaned(pd.DataFrame(rows), grid)
    assert out.shape == (2, 8)
    np.testing.assert_allclose(out, 0.25)
    with pytest.raises(ValueError):  # a missing validation row is a technical failure, not a drop
        demeaned(pd.DataFrame(rows[:-1]), grid)


def test_ols_f0_does_not_see_validation_rows() -> None:
    rng = np.random.default_rng(2)
    n = 200
    frame = pd.DataFrame({"symbol": ["KBANK"] * n, "origin": [f"d{i:03d}" for i in range(n)],
                          "y_adj": rng.normal(0, 0.01, n)})
    data = {"frame": frame, "f0": rng.normal(size=(n, 8))}
    frame_grid = frame.assign(close_t=100.0, close_next=100.0, xd_offset_thb=0.0, xd_all_thb=0.0)
    folds = [{"fold_id": 1, "validation_dates": list(frame["origin"][150:])}]
    grid = Grid(frame_grid, folds, ["KBANK"])
    rows = {1: {"train": np.arange(150)}}
    _, base = ols_f0(data, rows, grid)
    data["frame"].loc[150:, "y_adj"] += 1.0
    data["f0"][150:] += 9.0
    _, moved = ols_f0(data, rows, grid)
    assert base == moved
    assert set(base[1]) == set(FEATURE_NAMES)  # 8 numbers, no symbol flag (M1-e)


@pytest.mark.parametrize("slope,expected", [(-0.3, 0.0), (0.0, 0.0), (0.04, 0.0), (0.07, 0.05), (0.1, 0.1),
                                            (0.19, 0.1), (0.2, 0.2), (0.3, 0.2)])
def test_lambda_snaps_down_into_the_grid(slope: float, expected: float) -> None:
    assert snap_lambda(slope, [0.0, 0.05, 0.1, 0.2]) == expected


def test_estimate_lambda_recovers_the_slope_through_the_origin() -> None:
    rng = np.random.default_rng(3)
    x = rng.normal(size=(2, 100))
    out = estimate_lambda(x, 0.07 * x, STATS, [0.0, 0.05, 0.1, 0.2])
    assert out["slope"] == pytest.approx(0.07) and out["lambda"] == 0.05
    assert out["slope_ci95"][0] <= 0.07 <= out["slope_ci95"][1] and out["rows"] == 200
    assert estimate_lambda(x, -x, STATS, [0.0, 0.05, 0.1, 0.2])["lambda"] == 0.0


def test_dm_hln_identical_losses_and_a_clear_winner() -> None:
    same = np.abs(np.random.default_rng(4).normal(size=100))
    assert dm_hln(same - same, 3) == (None, None)
    rng = np.random.default_rng(5)
    stat, p = dm_hln(-0.5 + rng.normal(0, 0.1, 100), 3)
    assert stat < 0 and p < 0.001
    _, p_worse = dm_hln(0.5 + rng.normal(0, 0.1, 100), 3)
    assert p_worse > 0.99


def test_jobs_count_matches_the_milestone() -> None:
    config = {"variants": ["A", "C"], "sensitivity_image": "raw", "seeds": list(range(340, 350))}
    a, b = jobs_for(config, "train_a", None), jobs_for(config, "train_b", "C")
    assert len(a) == 200 and len(set(a)) == 200 and len(b) == 40
    assert {j[2] for j in a} == {"y_adj"} and {j[2] for j in b} == {"y"}
    with pytest.raises(ValueError):
        jobs_for(config, "train_b", "raw")


def _write_m0(root: Path, shuffle_facts: bool = False) -> dict:
    root.mkdir(parents=True)
    rng = np.random.default_rng(6)
    for symbol in ("KBANK", "ADVANC"):
        data = pd.DataFrame({"origin": [f"2021-01-{d:02d}" for d in range(4, 14)], "segment": "dev",
                             "target": [f"2021-01-{d:02d}" for d in range(5, 15)], "y": rng.normal(size=10), "y_adj": rng.normal(size=10),
                             "close_t": 100.0, "close_next": 100.0, **{n: rng.normal(size=10) for n in FEATURE_NAMES}})
        data.to_parquet(root / f"dataset_{symbol}.parquet")
        for v in IMAGE_VARIANTS:
            facts = data[["origin"]].iloc[::-1] if shuffle_facts and v == "C" else data[["origin"]]
            facts.to_parquet(root / f"facts_{v}_{symbol}.parquet")
            np.save(root / f"images_{v}_{symbol}.npy", rng.normal(size=(10, 5, 21)).astype(np.float32))
    return {"m0_run": str(root), "symbols": ["KBANK", "ADVANC"]}


def test_load_data_joins_images_to_rows_by_origin(tmp_path: Path) -> None:
    data = load_data(_write_m0(tmp_path / "ok"))
    assert len(data["frame"]) == 20 and data["numbers"].shape == (20, 9) and data["f0"].shape == (20, 8)
    assert data["numbers"][:, -1].tolist() == [0.0] * 10 + [1.0] * 10  # KBANK = 0, ADVANC = 1
    assert all(len(a) == 20 for a in data["image"].values())
    with pytest.raises(ValueError, match="dataset order"):
        load_data(_write_m0(tmp_path / "shuffled", shuffle_facts=True))


def test_load_data_refuses_sealed_paths(tmp_path: Path) -> None:
    config = _write_m0(tmp_path / "sealed" / "m0")
    with pytest.raises(ValueError, match="sealed"):
        load_data(config)
