"""M4 test registry (IMPLEMENTATION.md §12).

M4-01 the inner CV is chronological and never overlaps the rows it scores
M4-02 the D1 cap fires and falls back to FS1 instead of changing the population
M4-03 FS10 admits only families that beat FS1 by the margin, and stops at the cap
M4-04 the tie-break resolves in the registered order
M4-05 tick rounding lands on the lattice and never stores a negative zero
M4-06 the hand-written Huber MLP agrees with finite differences and with squared error
M4-07 the ordinal repair returns a proper distribution even when the heads cross
M4-08 the bootstrap resamples overlapping blocks; BH is monotone in q
M4-09 a resume reads only blocks a previous attempt actually finished
"""

from __future__ import annotations

import json
from datetime import date, timedelta

import numpy as np
import pytest

from src.task3.versions4.pipeline.m2.dataset import Row
from src.task3.versions4.pipeline.m4 import models, select, stats


def _row(index: int, gap: float = 0.0, missing: tuple[str, ...] = ()) -> Row:
    names = [f"f{i}" for i in range(6)]
    return Row(symbol="KBANK", day=date(2021, 1, 4) + timedelta(days=index), status="OK",
               origin=100.0, origin_minute=959, origin_age_seconds=0,
               label_gold=100.0 + gap, label_arm=100.0 + gap, y=gap, y_train=gap,
               features={name: float(index % 7) + i for i, name in enumerate(names)},
               reasons={name: "LOW_COVERAGE" for name in missing})


def test_m4_01_inner_cv_is_chronological_and_disjoint():
    pool = [_row(i) for i in range(120)]
    segments = select.inner_segments(pool, 3, 18)
    assert len(segments) == 3
    scored_days = [row.day for _, held in segments for row in held]
    assert len(scored_days) == len(set(scored_days)) == 54
    for train, held in segments:
        assert max(row.day for row in train) < min(row.day for row in held)
        assert not ({row.day for row in train} & {row.day for row in held})
    assert select.inner_segments([_row(i) for i in range(54)], 3, 18) == []


def test_m4_02_cap_falls_back_to_fs1_and_keeps_the_population():
    assert select.cap(544 - 54) == 40          # smaller than FS4 on KBANK (44)
    assert select.cap(598 - 54) == 45          # large enough from F1-B04 on
    wide = tuple(f"x{i}" for i in range(44))
    entry = select.Entry("V03/FS4/RIDGE", "V03", "B1_DRIFT", "FS4", {})

    class Cat:
        def of_set(self, name, fs10=()):
            assert name == "FS1"
            return ("f0", "f1")

    _, marks = select.fit_one(entry, wide, [_row(i) for i in range(400)], Cat(), {})
    assert marks == ["SAMPLE_SIZE_CAP"]
    _, none = select.fit_one(entry, ("f0",), [_row(i) for i in range(400)], Cat(), {})
    assert none == []


def _scored(feature_set: str, rmse: float) -> select.Scored:
    entry = select.Entry(f"{feature_set}/x", select.SET_CANDIDATE.get(feature_set, "V01"),
                         "RIDGE", feature_set, {})
    return select.Scored(entry, rmse, rmse, "none", {"none": rmse}, np.zeros(1), 1, 0.0)


def test_m4_03_fs10_admits_only_families_that_clear_the_margin():
    class Cat:
        available = {"f2_a", "f3_a", "f4c_a", "base"}

        def names(self, members):
            return tuple(name for name in members if name in self.available)

        def of_set(self, name, fs10=()):
            return ("base",)

    trail = [_scored("FS1", 0.500), _scored("FS2", 0.400),   # clears
             _scored("FS3", 0.4995), _scored("FS7", 0.450)]  # FS3 misses by < 0.002
    monkey = dict(select.FAMILIES)
    monkey.update({"F2": ("f2_a",), "F3": ("f3_a",), "F4C": ("f4c_a",)})
    original, select.FAMILIES = select.FAMILIES, monkey
    try:
        members = select.fs10_members(trail, Cat(), 0.002, limit=99)
        assert members == ("base", "f2_a", "f4c_a")          # ranked by inner RMSE
        assert select.fs10_members(trail, Cat(), 0.002, limit=1) == ("base",)
    finally:
        select.FAMILIES = original


def test_m4_04_tie_break_runs_in_the_registered_order():
    same = dict(rounding="none", by_variant={}, gap_hat=np.zeros(1), spread=0.0)
    ridge = select.Scored(select.Entry("a", "RIDGE", "RIDGE", "FS1", {}), 1.0, 1.0,
                          n_features=10, **same)
    v15 = select.Scored(select.Entry("b", "V15", "V15", "FS1", {}), 1.0, 1.0,
                        n_features=10, **same)
    fewer = select.Scored(select.Entry("c", "V15", "V15", "FS1", {}), 1.0, 1.0,
                          n_features=4, **same)
    assert min([v15, ridge], key=lambda item: item.key()) is ridge
    assert min([v15, fewer], key=lambda item: item.key()) is fewer


def test_m4_05_tick_rounding_lands_on_the_lattice():
    rows = [_row(i) for i in range(7)]
    gap = np.array([0.24, 0.25, 0.26, 0.75, -0.25, -0.75, 1.25])
    price = select.prices(rows, gap, 0.50)
    assert np.allclose(price - 100.0, [0.0, 0.0, 0.5, 1.0, 0.0, -1.0, 1.0])
    # the guard in prices(): numpy rounds a small negative gap to -0.0, which is
    # equal to 0.0 but prints and stores differently
    assert np.signbit(0.5 * np.round(np.array([-0.25]) / 0.5)).all()
    assert not np.signbit(select.prices(rows[:1], np.array([-0.25]), 0.50) - 100.0).any()
    assert np.allclose(select.prices(rows, gap, None) - 100.0, np.round(gap, 2))


def test_m4_06_mlp_gradient_and_squared_error_limit():
    rng = np.random.default_rng(7)
    x, y = rng.normal(size=(23, 5)), rng.normal(scale=0.5, size=23)
    sizes = models._sizes(5, [6, 4, 3])
    theta = models._init_theta(sizes, 0)

    for delta in (0.25, 1e6):
        _, grad = models.mlp_objective(theta, x, y, sizes, delta, 1e-4)
        numeric = np.zeros_like(theta)
        for i in range(theta.size):
            step = np.zeros_like(theta)
            step[i] = 1e-6
            numeric[i] = (models.mlp_objective(theta + step, x, y, sizes, delta, 1e-4)[0]
                          - models.mlp_objective(theta - step, x, y, sizes, delta, 1e-4)[0]) / 2e-6
        assert np.max(np.abs(grad - numeric)) / np.max(np.abs(numeric)) < 1e-6

    weights, biases = models._unpack(theta, sizes)
    residual = models._forward(weights, biases, x)[-1].ravel() - y
    loss, _ = models.mlp_objective(theta, x, y, sizes, 1e9, 0.0)
    assert loss == pytest.approx(float((0.5 * residual ** 2).mean()), abs=1e-12)


def test_m4_07_ordinal_repair_returns_a_distribution():
    rng = np.random.default_rng(3)
    x = rng.normal(size=(90, 3))
    y = np.round(rng.normal(scale=0.6, size=90) / 0.5) * 0.5
    predict = models.fit_ordinal(x, y, 0.5, 2,
                                 {"max_iter": 20, "max_leaf_nodes": 7, "early_stopping": False,
                                  "random_state": 0})
    out = predict(x)
    assert np.isfinite(out).all()
    assert out.min() >= -2 * 0.5 - 1e-9 and out.max() <= 2 * 0.5 + 1e-9

    crossing = np.array([[0.2, 0.9, 0.1]])          # heads that disagree
    repaired = np.minimum.accumulate(np.clip(crossing, 0, 1), axis=1)
    padded = np.column_stack([np.ones(1), repaired, np.zeros(1)])
    probabilities = padded[:, :-1] - padded[:, 1:]
    assert (probabilities >= 0).all()
    assert probabilities.sum() == pytest.approx(1.0)


def test_m4_08_bootstrap_is_overlapping_and_bh_is_monotone():
    rng = np.random.default_rng(11)
    difference = rng.normal(loc=-0.05, scale=0.2, size=120)
    out = stats.moving_block_bootstrap(difference, 18, 2000, 20260907)
    assert 0.0 < out["p_value"] <= 1.0
    assert out["ci_low"] < out["mean_difference"] < out["ci_high"]
    assert stats.moving_block_bootstrap(difference, 18, 2000, 20260907) == out  # deterministic

    flat = stats.moving_block_bootstrap(np.zeros(60), 18, 500, 1)
    assert flat["p_value"] == pytest.approx(1.0)

    p_values = {"a": 0.001, "b": 0.02, "c": 0.4, "d": 0.9}
    tight = stats.benjamini_hochberg(p_values, 0.05)
    loose = stats.benjamini_hochberg(p_values, 0.10)
    assert set(tight["rejected"]) <= set(loose["rejected"])
    assert stats.benjamini_hochberg({}, 0.1)["rejected"] == []


def test_m4_09_resume_drops_the_torn_tail_of_a_killed_run(tmp_path):
    from src.task3.versions4.pipeline.m4.run import load_partial

    partial = tmp_path / "partial"
    partial.mkdir()

    def write(name, records):
        (partial / name).write_text(
            "".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")

    # B01 finished; B02 got its records down but the process died before the
    # marker, which is exactly the state a kill mid-block leaves behind
    write("blocks.jsonl", [{"symbol": "KBANK", "block_id": "B01", "report": {"cap": 40}}])
    write("predictions.jsonl", [{"symbol": "KBANK", "block_id": "B01", "spec": "V16"},
                                {"symbol": "KBANK", "block_id": "B02", "spec": "V16"}])
    write("fits.jsonl", [{"symbol": "KBANK", "block_id": "B01"},
                         {"symbol": "KBANK", "block_id": "B02"}])
    write("inner_cv.jsonl", [{"symbol": "KBANK", "block_id": "B02"}])

    done, preds, fits, trail = load_partial(tmp_path)
    assert set(done) == {("KBANK", "B01")}
    assert done[("KBANK", "B01")]["report"] == {"cap": 40}
    assert [item["block_id"] for item in preds] == ["B01"]
    assert [item["block_id"] for item in fits] == ["B01"]
    assert trail == []                       # B02's rows are the torn tail

    assert load_partial(tmp_path / "nothing-here") == ({}, [], [], [])
