"""BCE fitting with an explicit, two-metric chronological selection callback."""
from __future__ import annotations

import time

import numpy as np
import torch

from paper_cnn_arch.training import set_all_seeds, cpu_state
from spectral_v2_arch.runtime import batch_scores, resolve_device, synchronize
from .decision import choose_threshold, decision_key
from .config import threshold_grid
from .models import build_model


def fit_neural(variant, cfg, params, X, y, seed, epochs, interval, *, selection=None):
    """Return CPU weights and BCE/selection history; final refits use fixed epochs."""
    set_all_seeds(seed)
    paper = cfg["paper"]
    torch.set_num_threads(paper["training"]["torch_threads"])
    device = resolve_device(paper)
    model = build_model(variant, tuple(X.shape[1:]), cfg, params, interval).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=params["lr"], weight_decay=params["weight_decay"])
    objective = torch.nn.BCEWithLogitsLoss()
    values, targets = torch.as_tensor(X), torch.as_tensor(y, dtype=torch.float32)
    generator = torch.Generator().manual_seed(seed)
    history, best, best_epoch, stale = [], None, 1, 0
    synchronize(device)
    start = time.perf_counter()
    for epoch in range(epochs):
        model.train()
        total, norm_max = 0., 0.
        for indices in torch.randperm(len(y), generator=generator).split(params["batch_size"]):
            optimizer.zero_grad(set_to_none=True)
            loss = objective(model(values[indices].to(device)), targets[indices].to(device))
            if not torch.isfinite(loss):
                raise ValueError("nonfinite BCE loss")
            loss.backward()
            norm = torch.nn.utils.clip_grad_norm_(model.parameters(), float("inf"), error_if_nonfinite=True)
            norm_max = max(norm_max, float(norm.detach().cpu()))
            optimizer.step()
            total += float(loss.detach().cpu()) * len(indices)
        entry = {"epoch": epoch + 1, "mean_bce": total / len(y), "maximum_gradient_norm": norm_max}
        if selection is not None:
            validation, truth, baselines = selection
            scores = batch_scores(model, validation, device, paper["training"]["inference_batch_size"])
            choice = choose_threshold(truth, scores, baselines, threshold_grid(cfg))
            entry["selection"] = {k: v for k, v in choice.items() if k != "frontier"}
            if best is None or decision_key(choice) > decision_key(best):
                best, best_epoch, stale = choice, epoch + 1, 0
            else:
                stale += 1
        history.append(entry)
        if selection is not None and stale >= paper["training"]["patience"]:
            break
    synchronize(device)
    trace = {"seed": seed, "epochs_completed": len(history), "selected_epochs": best_epoch if selection else epochs,
             "history": history, "seconds": time.perf_counter() - start, "training_loss": "unweighted_bce",
             "parameters": sum(p.numel() for p in model.parameters()), "best_selection": best}
    state = cpu_state(model)
    del model
    return state, trace


def ensemble_scores(bundle: dict, X: np.ndarray) -> np.ndarray:
    """Average the stored seed states without fitting or changing the decision rule."""
    cfg = bundle["configuration"]
    device = resolve_device(cfg["paper"])
    scores = []
    for state in bundle["states"]:
        model = build_model(bundle["variant"], bundle["shape"], cfg, bundle["parameters"], bundle["interval"]).to(device)
        model.load_state_dict(state)
        scores.append(batch_scores(model, X, device, cfg["paper"]["training"]["inference_batch_size"]))
        del model
    return np.mean(scores, axis=0)
