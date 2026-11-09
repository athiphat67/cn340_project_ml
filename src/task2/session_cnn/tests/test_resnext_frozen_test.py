import numpy as np
import pytest

from src.task2.session_cnn.run_same_bar_stft_frozen_test import frozen_cohort, score_ensemble


def test_frozen_cohort_requires_both_available_inputs():
    dates = np.array(["2024-01-01", "2024-01-02"])
    maps = {"close_to_close": {(date, "morning"): 1 for date in dates},
            "same_bar": {("2024-01-02", "morning"): 1}}
    assert frozen_cohort(maps, "morning", dates).tolist() == ["2024-01-02"]


def test_ensemble_uses_each_training_normalizer():
    inputs = np.array([[[[3.0]]]], dtype=np.float32)
    import torch
    states = [{"mean": torch.tensor([[[[1.0]]]]), "std": torch.tensor([[[[2.0]]]])},
              {"mean": torch.tensor([[[[2.0]]]]), "std": torch.tensor([[[[1.0]]]])}]
    np.testing.assert_allclose(score_ensemble(inputs, states, lambda x, state: x.flatten()), [1.0])
    with pytest.raises(ValueError):
        score_ensemble(inputs[:0], states, lambda x, state: x)
