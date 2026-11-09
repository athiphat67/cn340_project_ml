"""Refit the fixed ADVANC ResNeXt candidate and score its historical test."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import torch

from .finetune_resnet_extension import ExtensionTransfer
from .finetune_same_bar_stft import fit_fold
from .run_resnet_extension import read_extension, verified_weight
from .run_same_bar_stft_control import collect_market, evaluate, trade_metrics, write_json
from .run_same_bar_stft_frozen_test import digest, frozen_cohort, protocol, score_ensemble

ROOT = Path(__file__).parent
ARTIFACTS = ROOT / "artifacts" / "resnext_frozen_test"
REPORTS = ROOT / "reports" / "resnext_frozen_test"
EXTENSION_REPORT = ROOT / "reports" / "resnet_extension" / "report.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["fit", "score"])
    parser.add_argument("--release", type=Path, required=True)
    args = parser.parse_args()
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is required")
    torch.use_deterministic_algorithms(True)
    torch.backends.cudnn.benchmark = False
    metadata, path, calendar, train, test = protocol(args.release)
    extension = json.loads(EXTENSION_REPORT.read_text(encoding="utf-8"))
    if extension["test_scored"] or extension["held_out_start"] != str(test[0]):
        raise ValueError("Validation report has a different test boundary")
    for name, expected in extension["implementation_sha256"].items():
        if digest(ROOT / name) != expected:
            raise ValueError(f"Validation implementation changed: {name}")
    spec = read_extension()["architectures"]["resnext50_32x4d"]
    weight, weight_sha = verified_weight(Path(read_extension()["runtime_root"]), spec)
    if weight_sha != extension["architectures"]["resnext50_32x4d"].get("sha256", weight_sha):
        raise ValueError("Pretrained weights differ from validation")
    reference = json.loads((ROOT / "reports" / "resnet_extension" / "resnext50_32x4d" / "report.json").read_text(encoding="utf-8"))
    if reference["metadata"]["pretrained"]["sha256"] != weight_sha:
        raise ValueError("Pretrained weights differ from validation")
    control = metadata["control"]
    seeds = control["training"]["seeds"]
    device = torch.device("cuda")
    model = ExtensionTransfer("resnext50_32x4d", weight).to(device).eval()
    provenance = {"base_protocol": metadata, "extension_report_sha256": digest(EXTENSION_REPORT),
                  "validation_report_sha256": digest(ROOT / "reports" / "resnet_extension" / "resnext50_32x4d" / "report.json"),
                  "runner_sha256": digest(Path(__file__)), "pretrained_sha256": weight_sha}
    if args.phase == "fit":
        if ARTIFACTS.exists() or REPORTS.exists():
            raise FileExistsError("Frozen outputs already exist")
        prices, maps = collect_market(path, "ADVANC", calendar[calendar < str(test[0])], str(test[0]), control)
        ARTIFACTS.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=ARTIFACTS.parent, prefix=".resnext-fit-") as stage:
            out = Path(stage) / ARTIFACTS.name
            out.mkdir()
            counts = {}
            for session, rows in prices.items():
                eligible = frozen_cohort(maps, session, train)
                returns = rows.loc[eligible, "session_return"].dropna()
                x = np.stack([maps["close_to_close"][day, session] for day in returns.index])
                y = returns.gt(0).to_numpy()
                counts[session] = len(y)
                def save(seed, state):
                    torch.save(state, out / f"{session}_seed{seed}.pt")
                fit_fold(model, np.concatenate([x, x[:1]]), y, metadata["transfer"], seeds, device, save)
                print("Fitted", session, len(y), flush=True)
            hashes = {p.name: digest(p) for p in out.glob("*.pt")}
            write_json(out / "manifest.json", {"protocol": provenance, "fit_rows": counts, "checkpoints": hashes})
            out.rename(ARTIFACTS)
        return

    if REPORTS.exists():
        raise FileExistsError("Test report already exists")
    manifest = json.loads((ARTIFACTS / "manifest.json").read_text(encoding="utf-8"))
    if manifest["protocol"] != provenance:
        raise ValueError("Frozen fit protocol changed")
    expected_names = {f"{session}_seed{seed}.pt" for session in control["sessions"] for seed in seeds}
    if set(manifest["checkpoints"]) != expected_names:
        raise ValueError("Incomplete checkpoints")
    for name, sha in manifest["checkpoints"].items():
        if digest(ARTIFACTS / name) != sha:
            raise ValueError(f"Checkpoint mismatch: {name}")
    prices, maps = collect_market(path, "ADVANC", calendar, control["partial_date"], control)
    timeline = pd.concat([rows.loc[test].rename_axis("date").reset_index().assign(session=session)
                          for session, rows in prices.items()], ignore_index=True)
    sessions, frames = {}, []
    with torch.inference_mode():
        for session, rows in prices.items():
            eligible = frozen_cohort(maps, session, test)
            tensors = np.stack([maps["close_to_close"][day, session] for day in eligible])
            states = [torch.load(ARTIFACTS / f"{session}_seed{seed}.pt", map_location="cpu", weights_only=True)
                      for seed in seeds]
            def predict(values, state):
                model.load_delta(state["delta"])
                chunks = [model(model.encode(chunk.to(device))).sigmoid().cpu()
                          for chunk in torch.from_numpy(values).split(metadata["transfer"]["microbatch_size"])]
                return torch.cat(chunks).numpy()
            scores = pd.Series(score_ensemble(tensors, states, predict), index=eligible, name="score_up")
            sessions[session] = evaluate(rows.loc[test], scores, 0.5)
            actual = rows.loc[eligible, "session_return"]
            frames.append(pd.DataFrame({"date": eligible, "session": session, "score_up": scores.to_numpy(),
                                        "up": scores.ge(0.5).to_numpy(), "session_return": actual.to_numpy()}))
    signals = pd.concat(frames, ignore_index=True)
    trading = trade_metrics(timeline, signals[["date", "session", "up"]])
    REPORTS.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=REPORTS.parent, prefix=".resnext-score-") as stage:
        out = Path(stage) / REPORTS.name
        out.mkdir()
        signals.to_csv(out / "predictions.csv", index=False)
        write_json(out / "report.json", {"protocol": provenance, "fit_rows": manifest["fit_rows"],
                   "test_scored": True, "manifest_sha256": digest(ARTIFACTS / "manifest.json"),
                   "sessions": sessions, "trading": trading})
        out.rename(REPORTS)
    print(json.dumps({"sessions": sessions, "trading": trading}, indent=2), flush=True)


if __name__ == "__main__":
    main()
