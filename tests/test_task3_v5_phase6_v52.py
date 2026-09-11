"""Focused correctness tests for the predeclared Task 3 v5.2 M6 audit."""

from pathlib import Path

import numpy as np
import pytest
import yaml

from src.task3.versions5.pipeline.phase6_v52 import (
    _base_from_shrunk,
    _variation_definitions,
    adjacent_value,
    compare_procedures,
    evaluate_unresolved,
    tick_size,
)

CONFIG = yaml.safe_load(
    Path("src/task3/versions5/configs/phase6_v52.yaml").read_text(encoding="utf-8")
)


def _metrics(rmse: float, fold_values: list[float], mae: float = 1.0):
    return {
        "aggregate": {"rmse": rmse, "mae": mae, "rows": 12},
        "folds": {str(index): {"rmse": value} for index, value in enumerate(fold_values, 1)},
    }


def test_tick_table_boundaries_are_exact():
    prices = np.array([0, 1.99, 2, 4.99, 5, 9.99, 10, 24.99, 25, 99.99,
                       100, 199.99, 200, 399.99, 400])
    expected = np.array([.01, .01, .02, .02, .05, .05, .10, .10, .25, .25,
                         .50, .50, 1., 1., 2.])
    assert np.array_equal(tick_size(prices), expected)
    with pytest.raises(ValueError):
        tick_size([-1])


def test_adjacent_values_require_a_registered_interior_selection():
    grid = [0.0, 0.05, 0.1, 0.25]
    assert adjacent_value(grid, 0.1, -1) == 0.05
    assert adjacent_value(grid, 0.1, 1) == 0.25
    with pytest.raises(ValueError):
        adjacent_value(grid, 0.0, -1)
    with pytest.raises(ValueError):
        adjacent_value(grid, 0.2, 1)


def test_recovering_base_prediction_round_trips_registered_shrinkage():
    cutoff = np.array([100.0, 200.0])
    base = np.array([102.0, 196.0])
    shrunk = cutoff + 0.1 * (base - cutoff)
    assert np.allclose(_base_from_shrunk(cutoff, shrunk, 0.1), base)
    with pytest.raises(ValueError):
        _base_from_shrunk(cutoff, cutoff, 0.0)


def test_paired_comparison_counts_strict_fold_wins():
    candidate = _metrics(0.99, [0.9, 1.0, 1.1, 0.8])
    reference = _metrics(1.0, [1.0, 1.0, 1.0, 1.0])
    result = compare_procedures(candidate, reference)
    assert result["rmse_improvement"] == pytest.approx(0.01)
    assert result["fold_wins"] == 2


def test_unresolved_gate_requires_b0_eligibility_and_material_improvement():
    b0 = _metrics(1.0, [1.0] * 4, mae=1.0)
    pinned = _metrics(0.99, [0.99] * 4, mae=1.0)
    variation = _metrics(0.98, [0.98] * 4, mae=1.0)
    result = evaluate_unresolved(variation, b0, pinned, CONFIG["outer"]["gates"], 0.01)
    assert result["b0_gate"]["eligible"]
    assert result["unresolved"]

    mae_failure = _metrics(0.97, [0.97] * 4, mae=1.02)
    failed = evaluate_unresolved(mae_failure, b0, pinned, CONFIG["outer"]["gates"], 0.01)
    assert not failed["b0_gate"]["eligible"]
    assert not failed["unresolved"]


def test_exact_nested_scope_and_budget_are_frozen():
    definitions = _variation_definitions(CONFIG)
    assert len(definitions) == 8
    assert sum(row["kind"] == "TARGET" for row in definitions) == 3
    assert sum(row["kind"] == "FEATURE_ABLATION" for row in definitions) == 5
    assert CONFIG["budget"]["fits_per_pass_maximum"] == 1424
    assert CONFIG["budget"]["total_fits_maximum"] == 2848
    assert CONFIG["final_test"] == "LOCKED_NOT_READ"
