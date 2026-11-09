import numpy as np
import pandas as pd
import pytest
import torch

from src.task2.session_cnn.run_same_bar_stft_frozen_test import (
    checkpoint_names, frozen_cohort, frozen_split, read_plan, score_ensemble,
)


def test_frozen_split_uses_equal_length_refit_and_disjoint_test():
    dates = np.asarray(pd.bdate_range("2020-01-01", periods=103).strftime("%Y-%m-%d"))
    fit, test = frozen_split(dates, {"split_percent": [70, 75, 80, 85]})
    assert list(fit) == list(dates[15:87])
    assert list(test) == list(dates[87:])
    assert fit[-1] < test[0]


def test_frozen_cohort_can_forecast_without_a_settlement():
    dates = np.array(["2025-05-27", "2025-05-28", "2025-05-29"])
    maps = {"close_to_close": {(day, "morning"): 1 for day in dates},
            "same_bar": {(day, "morning"): 1 for day in dates[1:]}}
    assert list(frozen_cohort(maps, "morning", dates)) == list(dates[1:])


def test_plan_locks_both_advanc_architectures_and_eight_checkpoints():
    plan = read_plan()
    assert plan["symbol"] == "ADVANC"
    assert plan["input"] == "close_to_close"
    assert plan["threshold"] == 0.50
    assert len(checkpoint_names(plan, ["morning", "afternoon"], [42, 43])) == 8


def test_score_ensemble_uses_saved_normalization_and_equal_seed_weights():
    x = np.ones((2, 3, 17, 9), dtype=np.float32)
    states = [{"mean": torch.full((1, 3, 17, 1), value), "std": torch.ones(1, 3, 17, 1)}
              for value in (0.0, 1.0)]
    seen = []

    def predict(normalized, state):
        seen.append(normalized.copy())
        return normalized[:, 0, 0, 0]

    scores = score_ensemble(x, states, predict)
    np.testing.assert_array_equal(scores, [0.5, 0.5])
    np.testing.assert_array_equal(seen[0], 1)
    np.testing.assert_array_equal(seen[1], 0)
    with pytest.raises(ValueError, match="nonempty"):
        score_ensemble(x, [], predict)
