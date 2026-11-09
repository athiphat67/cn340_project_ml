"""Transfer ImageNet ResNets to the signed M1 spectrogram grid."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import torch
from torch import nn
from torchvision.models import ResNet18_Weights, ResNet50_Weights, resnet18, resnet50

from .run_same_bar_stft_control import fit_scaler_for_fold


ARCHITECTURES = {"resnet18": (resnet18, ResNet18_Weights), "resnet50": (resnet50, ResNet50_Weights)}


class ResNetTransfer(nn.Module):
    """Keep the ImageNet stem filters, retain the M1 grid, and fit the final residual block."""

    def __init__(self, architecture: str, pretrained: bool = True, weights: str = "IMAGENET1K_V1") -> None:
        super().__init__()
        builder, weight_enum = ARCHITECTURES[architecture]
        backbone = builder(weights=weight_enum[weights] if pretrained else None)
        backbone.conv1.stride = (1, 1)
        self.prefix = nn.Sequential(backbone.conv1, backbone.bn1, backbone.relu,
                                    backbone.layer1, backbone.layer2, backbone.layer3, *backbone.layer4[:-1])
        self.prefix.requires_grad_(False)
        self.block = backbone.layer4[-1]
        self.head = nn.Linear(backbone.fc.in_features, 1)
        self.initial_block = self._snapshot(self.block)
        self.eval()

    @staticmethod
    def _snapshot(module: nn.Module) -> dict[str, torch.Tensor]:
        return {name: value.detach().to(device="cpu", copy=True) for name, value in module.state_dict().items()}

    def encode(self, inputs: torch.Tensor) -> torch.Tensor:
        return self.prefix(inputs)

    def pooled(self, encoded: torch.Tensor) -> torch.Tensor:
        return self.block(encoded).mean(dim=(-2, -1))

    def forward(self, encoded: torch.Tensor) -> torch.Tensor:
        return self.head(self.pooled(encoded)).flatten()

    def reset(self) -> None:
        self.block.load_state_dict(self.initial_block)
        self.head.reset_parameters()

    def delta(self) -> dict:
        return {"block": self._snapshot(self.block), "head": self._snapshot(self.head)}

    def load_delta(self, delta: dict) -> None:
        self.block.load_state_dict(delta["block"])
        self.head.load_state_dict(delta["head"])


def fit_fold(model: ResNetTransfer, tensors: np.ndarray, labels: np.ndarray, config: dict, seeds: list[int],
             device: torch.device, save: Callable[[int, dict], None]) -> np.ndarray:
    n_train = len(labels)
    if not 0 < labels.sum() < n_train < len(tensors):
        raise ValueError("Need both classes in training and a nonempty validation block")
    if any(config[name] <= 0 for name in ("head_epochs", "finetune_epochs", "batch_size", "microbatch_size")):
        raise ValueError("Fine-tuning budget must be positive")
    cfg = config
    norm = fit_scaler_for_fold(tensors, np.arange(n_train), cfg["normalization_floor"])
    features = torch.from_numpy(norm.transform(tensors))
    size = cfg["microbatch_size"]
    model.to(device).eval()
    # Frozen activations are identical across seeds in a fold.
    with torch.no_grad():
        encoded = torch.cat([model.encode(chunk.to(device)) for chunk in features.split(size)])
        model.block.load_state_dict(model.initial_block)
        pooled = torch.cat([model.pooled(chunk) for chunk in encoded[:n_train].split(size)])
    target = torch.tensor(labels, dtype=torch.float32, device=device)
    weight = torch.tensor((n_train - labels.sum()) / labels.sum(), dtype=torch.float32, device=device)
    criterion = nn.BCEWithLogitsLoss(pos_weight=weight, reduction="sum")
    outputs = []
    for seed in seeds:
        torch.manual_seed(seed)
        model.reset()
        generator = torch.Generator(device=device).manual_seed(seed)
        head_group = {"params": list(model.head.parameters()), "lr": cfg["head_learning_rate"]}
        for phase, epochs in (("head", cfg["head_epochs"]), ("block", cfg["finetune_epochs"])):
            groups = [head_group.copy()]
            if phase == "block":
                groups.append({"params": list(model.block.parameters()), "lr": cfg["block_learning_rate"]})
            optimizer = torch.optim.AdamW(groups, weight_decay=cfg["weight_decay"], foreach=False)
            for _ in range(epochs):
                order = torch.randperm(n_train, generator=generator, device=device)
                for batch in order.split(cfg["batch_size"]):
                    optimizer.zero_grad(set_to_none=True)
                    for rows in batch.split(size):
                        logits = model.head(pooled[rows]).flatten() if phase == "head" else model(encoded[rows])
                        loss = criterion(logits, target[rows]) / len(batch)
                        loss.backward()
                    optimizer.step()
            if not torch.isfinite(loss).item():
                raise ValueError("Nonfinite fine-tuning loss")
        with torch.inference_mode():
            outputs.append(torch.cat([model(chunk).sigmoid().cpu() for chunk in encoded[n_train:].split(size)]))
        save(seed, {"delta": model.delta(), "mean": torch.from_numpy(norm.mean), "std": torch.from_numpy(norm.std)})
    scores = torch.stack(outputs).mean(dim=0).numpy()
    if not np.isfinite(scores).all():
        raise ValueError("Nonfinite validation scores")
    return scores
