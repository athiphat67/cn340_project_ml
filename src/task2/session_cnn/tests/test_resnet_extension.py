import hashlib

import pytest
import torch

pytest.importorskip("timm")
from src.task2.session_cnn.finetune_resnet_extension import ExtensionTransfer
from src.task2.session_cnn.run_resnet_extension import verified_weight


@pytest.mark.parametrize("architecture", ["resnet101", "resnest50d", "wide_resnet50_2", "resnext50_32x4d"])
def test_backbone_preserves_grid_and_restores_delta(architecture):
    model = ExtensionTransfer(architecture).eval()
    assert all(not parameter.requires_grad for parameter in model.prefix.parameters())
    with torch.no_grad():
        encoded = model.encode(torch.randn(2, 3, 17, 9))
        original = model(encoded)
        state = model.delta()
        model.head.bias.add_(1)
        model.load_delta(state)
        restored = model(encoded)
    assert original.shape == (2,)
    torch.testing.assert_close(original, restored)


def test_weight_hash_rejects_changed_file(tmp_path):
    directory = tmp_path / "weights"
    directory.mkdir()
    path = directory / "model.bin"
    path.write_bytes(b"original")
    spec = {"file": path.name, "sha256_prefix": hashlib.sha256(b"original").hexdigest()}
    assert verified_weight(tmp_path, spec)[0] == path
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="hash mismatch"):
        verified_weight(tmp_path, spec)
