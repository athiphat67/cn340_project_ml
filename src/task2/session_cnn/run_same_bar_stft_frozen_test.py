"""Freeze both ADVANC candidates and replay the historical test in a separate step."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import numpy as np
import pandas as pd
import torch
from torch import nn

from .models import make_model
from .run_same_bar_stft_control import (
    REPORTS as CONTROL_REPORTS, FixedAdaptiveMean, collect_market, evaluate, implementation_hashes,
    load_config, rolling_plan, trade_metrics, train_and_score, write_json,
)
from .same_bar_stft import INPUTS


ROOT = Path(__file__).parent
PLAN = ROOT / "same_bar_stft_frozen_test.json"
ARTIFACTS = ROOT / "artifacts" / "same_bar_stft_frozen_test"
REPORTS = ROOT / "reports" / "same_bar_stft_frozen_test"
TRANSFER_REPORT = ROOT / "reports" / "same_bar_stft_finetune" / "report.json"


def read_plan() -> dict:
    return json.loads(PLAN.read_text(encoding="utf-8"))


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def frozen_split(dates: np.ndarray, control: dict) -> tuple[np.ndarray, np.ndarray]:
    folds, held_out = rolling_plan(dates, control)
    boundary = np.searchsorted(dates, held_out)
    length = len(folds[0].train_dates)
    return dates[boundary - length:boundary], dates[boundary:]


def frozen_cohort(maps: dict, session: str, dates: np.ndarray) -> np.ndarray:
    return dates[[all((day, session) in maps[arm] for arm in INPUTS) for day in dates]]


def checkpoint_names(plan: dict, sessions: list[str], seeds: list[int]) -> list[str]:
    return [f"{arch}_{session}_seed{seed}.pt"
            for arch in plan["architectures"] for session in sessions for seed in seeds]


def score_ensemble(tensors: np.ndarray, states: list[dict], predict) -> np.ndarray:
    if not len(tensors) or not states:
        raise ValueError("Expected nonempty tensors and checkpoints")
    output = []
    for state in states:
        mean, std = state["mean"].numpy(), state["std"].numpy()
        normalized = ((tensors - mean) / std).astype(np.float32)
        output.append(predict(normalized, state))
    scores = np.stack(output).mean(axis=0)
    if not np.isfinite(scores).all():
        raise ValueError("Nonfinite frozen score")
    return scores


def protocol(release: Path) -> tuple[dict, Path, np.ndarray, np.ndarray, np.ndarray]:
    from pyarrow.parquet import read_table
    from .run_same_bar_stft_finetune import read_config

    plan, control_cfg, transfer_cfg = read_plan(), load_config(), read_config()
    control_file = CONTROL_REPORTS / "report.json"
    control = json.loads(control_file.read_text(encoding="utf-8"))
    transfer = json.loads(TRANSFER_REPORT.read_text(encoding="utf-8"))
    if control["test_scored"] or transfer["test_scored"] or transfer["control_report_sha256"] != digest(control_file):
        raise ValueError("The validation references must share a held-out boundary and have no test scores")
    if control["config"] != control_cfg or transfer["finetune"] != transfer_cfg:
        raise ValueError("Active training parameters differ from the validation references")
    if control["implementation_sha256"] != implementation_hashes():
        raise ValueError("Compact control implementation differs from the validation reference")
    for name, sha in transfer["finetune_implementation_sha256"].items():
        if digest(ROOT / name) != sha:
            raise ValueError(f"Transfer implementation differs from validation for {name}")
    if plan["threshold"] != control_cfg["training"]["threshold"]:
        raise ValueError("Decision threshold differs from the locked validation threshold")

    dates = set()
    paths = {}
    for symbol, info in control["sources"].items():
        path = release / "1m" / info["file"]
        if digest(path) != info["sha256"]:
            raise ValueError(f"M1 release hash differs from validation for {symbol}")
        days = read_table(path, columns=["trade_date"])["trade_date"].unique().to_pylist()
        dates.update(str(day) for day in days if str(day) < control_cfg["partial_date"])
        paths[symbol] = path
    calendar = np.asarray(sorted(dates))
    train, test = frozen_split(calendar, control_cfg)
    if str(test[0]) != control["held_out_start"] or str(test[0]) != transfer["held_out_start"]:
        raise ValueError("Historical test boundary differs from validation")

    metadata = {
        "plan": plan, "control": control_cfg, "transfer": transfer_cfg, "sources": control["sources"],
        "pretrained": transfer["pretrained"]["resnet50"], "control_report_sha256": digest(control_file),
        "transfer_report_sha256": digest(TRANSFER_REPORT),
        "runner_sha256": digest(Path(__file__)),
        "training": {"start": str(train[0]), "end": str(train[-1]), "dates": len(train)},
        "historical_test": {"start": str(test[0]), "end": str(test[-1]), "dates": len(test)},
        "receipt_time_proxy": control["historical_receipt_proxy"],
    }
    return metadata, paths[plan["symbol"]], calendar, train, test


def load_transfer(metadata: dict):
    from .finetune_same_bar_stft import ResNetTransfer

    pretrained = metadata["pretrained"]
    path = Path(torch.hub.get_dir()) / "checkpoints" / Path(urlsplit(pretrained["url"]).path).name
    if digest(path) != pretrained["sha256"]:
        raise ValueError("Pinned ImageNet weights differ from the validation reference")
    return ResNetTransfer("resnet50", weights=metadata["transfer"]["weights"])


def fit(metadata: dict, path: Path, calendar: np.ndarray, train: np.ndarray, device: torch.device) -> None:
    from .finetune_same_bar_stft import fit_fold

    if ARTIFACTS.exists() or REPORTS.exists():
        raise FileExistsError("Frozen test outputs already exist")
    plan, control = metadata["plan"], metadata["control"]
    # No historical test feature or outcome is constructed in the fit step.
    prices, maps = collect_market(path, plan["symbol"], calendar[calendar < metadata["historical_test"]["start"]],
                                  metadata["historical_test"]["start"], control)
    transfer = load_transfer(metadata)
    ARTIFACTS.parent.mkdir(parents=True, exist_ok=True)
    counts = {}
    with TemporaryDirectory(dir=ARTIFACTS.parent, prefix=".frozen-fit-") as stage:
        output = Path(stage) / ARTIFACTS.name
        output.mkdir()
        for session, rows in prices.items():
            eligible = frozen_cohort(maps, session, train)
            returns = rows.loc[eligible, "session_return"].dropna()
            x = np.stack([maps[plan["input"]][day, session] for day in returns.index])
            y = returns.gt(0).to_numpy()
            counts[session] = len(y)
            # Use an in-prefix smoke row to reuse the two existing training entry points.
            _, states = train_and_score(x, np.arange(len(y)), np.array([0]), y, control, device)
            for state in states:
                torch.save(state, output / f"compact_resnet_{session}_seed{state['seed']}.pt")

            def save(seed: int, state: dict) -> None:
                torch.save(state, output / f"resnet50_{session}_seed{seed}.pt")

            fit_fold(transfer, np.concatenate((x, x[:1])), y, metadata["transfer"],
                     control["training"]["seeds"], device, save)
            print("Refit and saved", session, "on", len(y), "eligible labeled dates", flush=True)
        names = checkpoint_names(plan, list(control["sessions"]), control["training"]["seeds"])
        write_json(output / "manifest.json", {"protocol": metadata, "fit_rows": counts, "test_scored": False,
                                             "checkpoint_sha256": {name: digest(output / name) for name in names}})
        output.rename(ARTIFACTS)


def load_frozen(metadata: dict) -> dict:
    manifest = json.loads((ARTIFACTS / "manifest.json").read_text(encoding="utf-8"))
    if manifest["protocol"] != metadata or manifest["test_scored"]:
        raise ValueError("Frozen checkpoints do not match the active protocol")
    control = metadata["control"]
    names = checkpoint_names(metadata["plan"], list(control["sessions"]), control["training"]["seeds"])
    if set(manifest["checkpoint_sha256"]) != set(names):
        raise ValueError("Frozen checkpoint set is incomplete")
    for name in names:
        if digest(ARTIFACTS / name) != manifest["checkpoint_sha256"][name]:
            raise ValueError(f"Frozen checkpoint hash mismatch for {name}")
    return manifest


@torch.inference_mode()
def score(metadata: dict, path: Path, calendar: np.ndarray, test: np.ndarray, device: torch.device) -> None:
    if REPORTS.exists():
        raise FileExistsError("Historical test has already been scored")
    manifest = load_frozen(metadata)
    plan, control = metadata["plan"], metadata["control"]
    prices, maps = collect_market(path, plan["symbol"], calendar, control["partial_date"], control)
    transfer = load_transfer(metadata).to(device).eval()
    results, predictions = {}, []
    timeline = pd.concat([rows.loc[test].rename_axis("date").reset_index().assign(session=session)
                          for session, rows in prices.items()], ignore_index=True)
    for architecture in plan["architectures"]:
        sessions, frames = {}, []
        for session, rows in prices.items():
            eligible = frozen_cohort(maps, session, test)
            tensors = np.stack([maps[plan["input"]][day, session] for day in eligible])
            states = [torch.load(ARTIFACTS / f"{architecture}_{session}_seed{seed}.pt", weights_only=True,
                                 map_location="cpu") for seed in control["training"]["seeds"]]
            compact = architecture == "compact_resnet"
            if compact:
                cfg = control["training"]
                model = make_model("resnet", tensors.shape[1], cfg["width"], cfg["dropout"])
                pool = next(index for index, layer in enumerate(model) if isinstance(layer, nn.AdaptiveAvgPool2d))
                model[pool] = FixedAdaptiveMean(*tensors.shape[-2:])
                model.to(device).eval()

            def predict(values: np.ndarray, state: dict) -> np.ndarray:
                if compact:
                    model.load_state_dict(state["state"])
                    batch_size = control["training"]["batch_size"]
                else:
                    transfer.load_delta(state["delta"])
                    batch_size = metadata["transfer"]["microbatch_size"]
                logits = []
                for chunk in torch.from_numpy(values).split(batch_size):
                    chunk = chunk.to(device)
                    logits.append(model(chunk).flatten() if compact else transfer(transfer.encode(chunk)))
                return torch.cat(logits).sigmoid().cpu().numpy()

            scores = pd.Series(score_ensemble(tensors, states, predict), index=eligible, name="score_up")
            sessions[session] = evaluate(rows.loc[test], scores, plan["threshold"])
            frames.append(scores.rename_axis("date").reset_index().assign(
                session=session, architecture=architecture, up=scores.ge(plan["threshold"]).to_numpy(),
            ))
        signals = pd.concat(frames, ignore_index=True)
        trading = trade_metrics(timeline, signals[["date", "session", "up"]])
        both = all((metrics["balanced_accuracy"] or 0) > 0.5 for metrics in sessions.values())
        results[architecture] = {"sessions": sessions, "trading": trading,
                                 "passes_both_benchmarks": both and trading["beat_buy_and_hold"]}
        predictions.append(signals)
    REPORTS.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=REPORTS.parent, prefix=".frozen-score-") as stage:
        output = Path(stage) / REPORTS.name
        output.mkdir()
        pd.concat(predictions, ignore_index=True).to_csv(output / "predictions.csv", index=False)
        write_json(output / "report.json", {"protocol": metadata, "test_scored": True,
                                           "frozen_manifest_sha256": digest(ARTIFACTS / "manifest.json"),
                                           "fit_rows": manifest["fit_rows"], "results": results})
        output.rename(REPORTS)
    print(json.dumps(results, indent=2, allow_nan=False), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("fit", "score"))
    parser.add_argument("--release", required=True, type=Path)
    args = parser.parse_args()
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    if not torch.cuda.is_available():
        parser.error("CUDA is required for this frozen run")
    torch.use_deterministic_algorithms(True)
    torch.backends.cudnn.benchmark = False
    metadata, path, calendar, train, test = protocol(args.release)
    device = torch.device("cuda")
    if args.phase == "fit":
        fit(metadata, path, calendar, train, device)
    else:
        score(metadata, path, calendar, test, device)


if __name__ == "__main__":
    main()
