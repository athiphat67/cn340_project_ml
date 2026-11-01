"""Small causal CNNs, seed ensembles and chronological early stopping."""
from __future__ import annotations

import copy
import os
import random
from dataclasses import dataclass

os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")

import numpy as np
import torch
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from torch import nn
from torch.nn import functional as F

from .features import SequenceNormalizer, summary_features


class CausalCNN(nn.Module):
    """Local convolutions plus global/last pooling and an explicit latest-state skip."""

    def __init__(self, inputs, width=8, kernel=3, dropout=.25):
        super().__init__()
        self.kernel = kernel
        self.conv1 = nn.Conv1d(inputs, width, kernel)
        self.conv2 = nn.Conv1d(width, width, kernel, dilation=2)
        self.dropout = nn.Dropout(dropout)
        self.output = nn.Linear(2 * width + inputs, 1)

    def encode(self, x):
        h = self.dropout(F.gelu(self.conv1(F.pad(x, (self.kernel - 1, 0)))))
        return self.dropout(F.gelu(self.conv2(F.pad(h, (2 * (self.kernel - 1), 0)))))

    def forward(self, x):
        h = self.encode(x)
        extracted = torch.cat([h.mean(dim=2), h[:, :, -1], x[:, :, -1]], dim=1)
        return self.output(extracted).squeeze(1)


def seed_everything(seed, cpu_threads=2):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    torch.set_num_threads(cpu_threads)
    torch.use_deterministic_algorithms(True)
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = True
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False


def device_for(config):
    requested = config["training"]["device"]
    if requested == "auto":
        return "cuda" if torch.cuda.is_available() else "cpu"
    if requested == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA requested but unavailable")
    return requested


def early_stop_split(indices, config):
    indices = np.asarray(indices, dtype=int)
    if len(indices) < 2 or np.any(np.diff(indices) <= 0):
        raise ValueError("Training indices must be unique and chronological")
    settings = config["training"]
    size = max(settings["early_stop_min_rows"], int(np.ceil(len(indices) * settings["early_stop_fraction"])))
    boundary = len(indices) - size
    fit_end = boundary - config["gap_sessions"]
    if fit_end < 20:
        raise ValueError("Not enough rows for a chronological early-stopping tail")
    return indices[:fit_end], indices[boundary:]


def network_for(spec, inputs):
    return CausalCNN(inputs, spec["width"], spec["kernel"], spec["dropout"])


def _train_network(x, y, spec, config, seed, epochs, validation=None):
    seed_everything(seed, config["training"]["cpu_threads"])
    device = device_for(config)
    net = network_for(spec, x.shape[1]).to(device)
    settings = config["training"]
    optimizer = torch.optim.AdamW(net.parameters(), lr=settings["learning_rate"], weight_decay=spec["weight_decay"])
    xt = torch.as_tensor(x, device=device)
    yt = torch.as_tensor(np.asarray(y, dtype=np.float32), device=device)
    if validation is not None:
        vx = torch.as_tensor(validation[0], device=device)
        vy = torch.as_tensor(np.asarray(validation[1], dtype=np.float32), device=device)
    history, best_epoch, best_loss, stale = [], 1, float("inf"), 0
    for epoch in range(1, epochs + 1):
        net.train()
        order = torch.randperm(len(xt), device=device)
        losses = []
        for indices in order.split(settings["batch_size"]):
            optimizer.zero_grad(set_to_none=True)
            loss = F.binary_cross_entropy_with_logits(net(xt[indices]), yt[indices])
            if not torch.isfinite(loss):
                raise ValueError("Nonfinite CNN training loss")
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), settings["gradient_clip"], error_if_nonfinite=True)
            optimizer.step()
            losses.append((loss.detach(), len(indices)))
        train_loss = float(sum(value * size for value, size in losses).item() / len(xt))
        entry = {"epoch": epoch, "train_loss": train_loss}
        if validation is not None:
            net.eval()
            with torch.inference_mode():
                valid_loss = float(F.binary_cross_entropy_with_logits(net(vx), vy).item())
            if not np.isfinite(valid_loss):
                raise ValueError("Nonfinite CNN validation loss")
            entry["early_tail_loss"] = valid_loss
            if valid_loss < best_loss - settings["min_delta"]:
                best_loss, best_epoch, stale = valid_loss, epoch, 0
            else:
                stale += 1
        history.append(entry)
        if validation is not None and epoch >= settings["min_epochs"] and stale >= settings["patience"]:
            break
    state = {name: tensor.detach().cpu().clone() for name, tensor in net.state_dict().items()}
    return state, best_epoch if validation is not None else epochs, history


@dataclass
class FittedModel:
    spec: dict
    normalizer: SequenceNormalizer
    states: list[dict] | None
    estimator: object | None
    diagnostics: dict


def fit_candidate(pack, indices, spec, config):
    indices = np.asarray(indices, dtype=int)
    if pack.y is None:
        raise ValueError("Training labels required")
    def normalizer():
        return SequenceNormalizer(spec["profile"], spec["normalization"], spec["lookback"],
                                  config["preprocessing"]["correlation_threshold"])
    if spec["kind"] != "cnn":
        prep = normalizer().fit(pack, indices)
        x = summary_features(prep.transform(pack, indices))
        params = {k: v for k, v in spec.items() if k not in ("id", "kind", "profile", "normalization", "lookback")}
        name = params.pop("name")
        if name == "logistic":
            estimator = LogisticRegression(random_state=config["seed"], **params)
        elif name == "forest":
            estimator = RandomForestClassifier(random_state=config["seed"], n_jobs=1, **params)
        elif name == "hist_gradient":
            estimator = HistGradientBoostingClassifier(random_state=config["seed"], early_stopping=False, **params)
        else:
            raise ValueError("Unknown baseline")
        estimator.fit(x, pack.y[indices])
        return FittedModel(copy.deepcopy(spec), prep, None, estimator, {"training_rows": len(indices)})
    early_train, early_valid = early_stop_split(indices, config)
    early_prep = normalizer().fit(pack, early_train)
    early_x = early_prep.transform(pack, early_train)
    early_v = early_prep.transform(pack, early_valid)
    selected_epochs, curves = [], []
    for seed in config["seeds"]:
        _, epochs, curve = _train_network(early_x, pack.y[early_train], spec, config, seed,
                                         config["training"]["max_epochs"], (early_v, pack.y[early_valid]))
        selected_epochs.append(epochs)
        curves.append(curve)
    # Refit preprocessing and a fresh network on ALL permitted training rows.
    # Neither the inner scoring block nor outer validation enters early stopping.
    prep = normalizer().fit(pack, indices)
    x = prep.transform(pack, indices)
    states, final_losses = [], []
    for seed, epochs in zip(config["seeds"], selected_epochs, strict=True):
        state, _, history = _train_network(x, pack.y[indices], spec, config, seed, epochs)
        states.append(state)
        final_losses.append(history[-1]["train_loss"])
    count = sum(parameter.numel() for parameter in network_for(spec, x.shape[1]).parameters())
    return FittedModel(copy.deepcopy(spec), prep, states, None, {
        "training_rows": len(indices), "early_training_rows": len(early_train), "early_tail_rows": len(early_valid),
        "early_tail_start": str(pack.target_dates[early_valid[0]].date()),
        "early_training_end": str(pack.target_dates[early_train[-1]].date()),
        "seeds": config["seeds"], "selected_epochs": selected_epochs, "parameters_per_network": count,
        "final_training_losses": final_losses, "early_curves": curves,
    })


def predict_members(model, pack, indices, config):
    x = model.normalizer.transform(pack, indices)
    if model.estimator is not None:
        classes = list(model.estimator.classes_)
        return model.estimator.predict_proba(summary_features(x))[:, classes.index(1)][None, :]
    device = device_for(config)
    xt = torch.as_tensor(x, device=device)
    probabilities = []
    for state in model.states:
        net = network_for(model.spec, x.shape[1]).to(device)
        net.load_state_dict(state)
        net.eval()
        with torch.inference_mode():
            probabilities.append(torch.sigmoid(net(xt)).cpu().numpy().astype(float))
    return np.stack(probabilities)


def predict_probability(model, pack, indices, config):
    probability = predict_members(model, pack, indices, config).mean(axis=0)
    if not np.isfinite(probability).all() or ((probability < 0) | (probability > 1)).any():
        raise ValueError("Invalid model probability")
    return probability
