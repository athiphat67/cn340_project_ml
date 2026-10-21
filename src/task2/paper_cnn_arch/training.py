"""FP32 CUDA mini-batches, inner-only stopping and fresh outer refits."""
from __future__ import annotations

import time

import numpy as np
import torch
from sklearn.metrics import balanced_accuracy_score

from spectral_v2_arch.runtime import batch_scores, resolve_device, synchronize
from v3_arch.models.torch_training import set_all_seeds

from .models import PaperCNN


def fit_model(architecture: str, cfg: dict, params: dict, X: np.ndarray, y: np.ndarray,
              seed: int, epochs: int, validation: tuple[np.ndarray, np.ndarray] | None = None,
              trial=None) -> tuple[PaperCNN, dict]:
    set_all_seeds(seed)
    torch.set_num_threads(cfg["training"]["torch_threads"])
    device = resolve_device(cfg)
    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats(device)
    model = PaperCNN(architecture, tuple(X.shape[1:]), cfg).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=params["lr"], weight_decay=params["weight_decay"])
    objective = torch.nn.BCEWithLogitsLoss()
    values, targets = torch.as_tensor(X), torch.as_tensor(y, dtype=torch.float32)
    generator = torch.Generator().manual_seed(seed)
    best, best_epoch, stale, history = -1.0, 1, 0, []
    synchronize(device)
    start = time.perf_counter()
    for epoch in range(epochs):
        model.train()
        total, maximum_gradient_norm = 0.0, 0.0
        for batch in torch.randperm(len(y), generator=generator).split(params["batch_size"]):
            optimizer.zero_grad(set_to_none=True)
            loss = objective(model(values[batch].to(device)), targets[batch].to(device))
            if not torch.isfinite(loss):
                raise ValueError("nonfinite training loss")
            loss.backward()
            # Infinity leaves finite gradients unchanged while rejecting NaNs/Infs.
            norm = torch.nn.utils.clip_grad_norm_(model.parameters(), float("inf"), error_if_nonfinite=True)
            maximum_gradient_norm = max(maximum_gradient_norm, float(norm.detach().cpu()))
            optimizer.step()
            total += float(loss.detach().cpu()) * len(batch)
        entry = {"epoch": epoch + 1, "mean_bce": total / len(y), "maximum_gradient_norm": maximum_gradient_norm}
        if validation is not None:
            scores = batch_scores(model, validation[0], device, cfg["training"]["inference_batch_size"])
            score = float(balanced_accuracy_score(validation[1], scores >= cfg["evaluation"]["threshold"]))
            entry["inner_balanced_accuracy"] = score
            if trial is not None:
                trial.report(score, epoch)
            if score > best + 1e-12:
                best, best_epoch, stale = score, epoch + 1, 0
            else:
                stale += 1
        history.append(entry)
        if validation is not None and stale >= cfg["training"]["patience"]:
            break
    synchronize(device)
    info = {"seed": seed, "device": device.type, "precision": "float32", "history": history,
            "epochs_completed": len(history), "selected_epochs": best_epoch if validation is not None else epochs,
            "best_inner_balanced_accuracy": best if validation is not None else None,
            "seconds": time.perf_counter() - start, "parameters": sum(p.numel() for p in model.parameters()),
            "peak_allocated_bytes": torch.cuda.max_memory_allocated(device) if device.type == "cuda" else None}
    return model, info


def cpu_state(model: PaperCNN) -> dict:
    return {name: value.detach().cpu().clone() for name, value in model.state_dict().items()}
