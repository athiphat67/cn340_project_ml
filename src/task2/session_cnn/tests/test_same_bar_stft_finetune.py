import numpy as np
import pandas as pd
import pytest
import torch

pytest.importorskip("torchvision")

from src.task2.session_cnn.finetune_same_bar_stft import ResNetTransfer, fit_fold
from src.task2.session_cnn.run_same_bar_stft_finetune import matched_dates, read_config


@pytest.mark.parametrize("name", ["resnet18", "resnet50"])
def test_transfer_preserves_time_axis_and_restores_delta(name):
    torch.manual_seed(5)
    original = ResNetTransfer(name, pretrained=False).eval()
    x = torch.randn(2, 3, 17, 9)
    z = original.encode(x)
    assert z.shape[-1] >= 2
    before = original(z)
    with torch.no_grad():
        original.head.bias.add_(1)
    delta = original.delta()
    assert set(delta) == {"block", "head"}
    torch.manual_seed(5)
    restored = ResNetTransfer(name, pretrained=False).eval()
    restored.load_delta(delta)
    torch.testing.assert_close(restored(restored.encode(x)), before + 1)
    assert all(not p.requires_grad for p in restored.prefix.parameters())


def test_matching_excludes_validation_labels_from_forecast_eligibility():
    y = pd.Series([1.0, -1.0, np.nan], index=["2025-01-01", "2025-01-02", "2025-01-03"])
    maps = {arm: {(day, "morning"): 1 for day in y.index}
            for arm in ("close_to_close", "same_bar")}
    train, val = matched_dates(maps, "morning", y, np.array(y.index[:2]), np.array(y.index[2:]))
    assert list(train) == list(y.index[:2])
    assert list(val) == [y.index[-1]]
    maps["close_to_close"].pop((y.index[-1], "morning"))
    _, val = matched_dates(maps, "morning", y, np.array(y.index[:2]), np.array(y.index[2:]))
    assert len(val) == 0


def test_finetuning_saves_fitted_scales_and_scores_with_no_pretrained_download():
    torch.manual_seed(10)
    model = ResNetTransfer("resnet18", pretrained=False).eval()
    x = np.random.default_rng(2).normal(size=(6, 3, 17, 9)).astype(np.float32)
    x[:, 2] = 1
    cfg = {**read_config(), "head_epochs": 1, "finetune_epochs": 1, "batch_size": 4, "microbatch_size": 2}
    trained = []
    scores = fit_fold(model, x, np.array([0, 1, 0, 1]), cfg, [42], torch.device("cpu"),
                      lambda seed, state: trained.append((seed, state)))
    assert scores.shape == (2,)
    assert np.all((0 <= scores) & (scores <= 1))
    seed, state = trained[0]
    assert seed == 42
    torch.testing.assert_close(state["mean"][0, :2, :, 0], torch.from_numpy(x[:4, :2].mean(axis=(0, 3), dtype=np.float64)))
    assert (state["std"][:, 2] == 1).all()
