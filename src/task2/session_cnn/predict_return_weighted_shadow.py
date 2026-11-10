"""Offline shadow prediction for the selected return-weighted models."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn
from torchvision.models import efficientnet_b0

from ..build_session_stft import TIMEZONE
from .finetune_same_bar_stft import ResNetTransfer
from .predict_advanc_resnet50_shadow import decision_times, history_day
from .predict_live import BAR_COLUMNS, observed_snapshot
from .run_same_bar_stft_frozen_test import digest, score_ensemble
from .same_bar_stft import INPUTS, cutoff_maps

PACKAGE = Path(__file__).parent / "live_candidates" / "return_weighted_shadow"
PACKAGE_ID = "task2-return-weighted-stft-shadow-v1"


class EfficientInference(ResNetTransfer):
    def __init__(self):
        nn.Module.__init__(self)
        backbone = efficientnet_b0(weights=None)
        backbone.features[0][0].stride = (1, 1)
        self.prefix = nn.Sequential(*backbone.features[:7])
        self.block = nn.Sequential(*backbone.features[7:])
        self.head = nn.Linear(backbone.classifier[-1].in_features, 1)
        self.eval()


def load_manifest(package):
    manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
    if (manifest["package_id"], manifest["deployment_status"], manifest["timezone"],
            manifest["input"], manifest["threshold"]) != (PACKAGE_ID, "shadow", TIMEZONE, "close_to_close", .5):
        raise ValueError("Unexpected shadow package contract")
    if set(manifest["models"]) != {"ADVANC", "KBANK"}:
        raise ValueError("Expected both selected models")
    return manifest


def load_verified(package, manifest, name):
    if Path(name).name != name or digest(package / name) != manifest["file_sha256"][name]:
        raise ValueError(f"Checkpoint hash mismatch for {name}")
    return torch.load(package / name, map_location="cpu", weights_only=True, mmap=True)


@torch.inference_mode()
def predict(bars, calendar, *, symbol, date, session, as_of, package=PACKAGE):
    manifest = load_manifest(package)
    if symbol not in manifest["models"]:
        raise ValueError("Expected ADVANC or KBANK")
    cutoff, deadline, current = decision_times(manifest, date, session, as_of)
    history = history_day(calendar, date, session)
    observed = observed_snapshot(bars, symbol, np.asarray([history]), cutoff)
    maps = cutoff_maps(observed, date, history, session, manifest)
    result = {"mode": "shadow", "contract": PACKAGE_ID, "symbol": symbol,
              "candidate": manifest["models"][symbol]["candidate"], "target_kind": manifest["target_kind"],
              "date": date, "session": session, "as_of": current.isoformat(), "cutoff": cutoff.isoformat(),
              "submit_before": deadline.isoformat(), "history_date": history}
    if not all(name in maps for name in INPUTS):
        return {**result, "status": "no_signal", "reason": "insufficient_observed_history", "decision": None}
    spec = manifest["models"][symbol]
    model = EfficientInference() if symbol == "ADVANC" else ResNetTransfer("resnet18", pretrained=False)
    model.eval()
    model.prefix.load_state_dict(load_verified(package, manifest, spec["prefix"]))
    states = [load_verified(package, manifest, spec["checkpoints"][session][str(seed)]) for seed in manifest["seeds"]]

    def score(values, state):
        model.load_delta(state["delta"])
        return model(model.encode(torch.from_numpy(values))).sigmoid().numpy()

    probability = float(score_ensemble(maps["close_to_close"][None], states, score)[0])
    return {**result, "status": "forecast", "score_up": probability, "threshold": manifest["threshold"],
            "decision": "Up" if probability >= manifest["threshold"] else "Not Up"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", required=True, choices=("ADVANC", "KBANK"))
    parser.add_argument("--session", required=True, choices=("morning", "afternoon"))
    parser.add_argument("--date", required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--bars", required=True, type=Path)
    parser.add_argument("--calendar", required=True, type=Path)
    parser.add_argument("--package", type=Path, default=PACKAGE)
    args = parser.parse_args()
    torch.set_num_threads(1)
    try:
        bars = pd.read_csv(args.bars, usecols=BAR_COLUMNS, dtype={"is_complete": bool, "is_imputed": bool})
        calendar = pd.read_csv(args.calendar, usecols=["trade_date"], dtype=str)["trade_date"]
        result = predict(bars, calendar, symbol=args.symbol, date=args.date, session=args.session,
                         as_of=args.as_of, package=args.package)
    except (KeyError, OSError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
