"""Public source-to-report campaign; execute durations in descending order."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import traceback
import platform

import optuna
import numpy as np
import pandas as pd
import sklearn
import torch
import yaml

from .comparison import compare_model
from .config import ROOT, TARGET, default_config, load_config, smoke_config, validate_config
from .data import prepare_source, prepare_data, frame_hash
from .reporting import write_json, write_summary
from spectral_v2_arch.runtime import runtime_info


def implementation_hash() -> str:
    digest = hashlib.sha256()
    root = ROOT / "src/task2"
    for directory in ["noon_arch", "v3_arch", "v3_arch/models", "histgb_arch",
                      "next_day_arch", "paper_cnn_arch", "spectral_v2_arch"]:
        for path in sorted((root / directory).glob("*.py")):
            digest.update(str(path.relative_to(root)).encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def run_campaign(cfg: dict, output: Path, *, sources: dict | None = None) -> dict:
    if cfg.get("profile") == "morning-dual-v1":
        from dual_metric_arch.run_campaign import run_campaign as run_experiment
        return run_experiment(cfg, output, sources=sources)
    validate_config(cfg)
    if platform.python_version_tuple()[:2] != ("3", "11"):
        raise RuntimeError("campaign requires Python 3.11")
    if output.exists():
        raise FileExistsError(f"campaign output already exists: {output}")
    # Fail device validation before creating a run that cannot train.
    if any(cfg[name]["training"]["device"] == "cuda" for name in ["tabular", "paper"]) and not torch.cuda.is_available():
        raise RuntimeError("CUDA requested but unavailable")
    output.mkdir(parents=True)
    (output / "configuration.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    fingerprint = implementation_hash()
    config_hash = hashlib.sha256(yaml.safe_dump(cfg, sort_keys=True).encode()).hexdigest()
    status = {"status": "running", "full_campaign_complete": False, "test_scored": False,
              "target": TARGET, "information_boundary": "completed_session", "mode": cfg["mode"],
              "implementation_hash": fingerprint, "configuration_hash": config_hash, "completed": []}
    status["runtime"] = {**runtime_info(cfg["paper"]), "python": platform.python_version(),
                         "numpy": np.__version__, "pandas": pd.__version__, "sklearn": sklearn.__version__,
                         "optuna": optuna.__version__}
    write_json(output / "status.json", status)
    records, prepared, hashes, identities, source_paths = [], {}, {}, {}, {}
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    torch.set_num_threads(cfg["paper"]["training"]["torch_threads"])
    try:
        for symbol in cfg["symbols"]:
            if sources is None:
                source_dir = Path(cfg["source_dir"])
                if not source_dir.is_absolute():
                    source_dir = ROOT / source_dir
                path = source_dir / cfg["source_files"][symbol]
                hashes[symbol] = hashlib.sha256(path.read_bytes()).hexdigest()
                frame = pd.read_parquet(path)
                if hashlib.sha256(path.read_bytes()).hexdigest() != hashes[symbol]:
                    raise RuntimeError("source changed while being read")
                source_paths[symbol] = path
            else:
                frame = sources[symbol]
                hashes[symbol] = frame_hash(frame)
            if set(frame.symbol.unique()) != {symbol}:
                raise ValueError("source symbol does not match requested stock")
            prepared[symbol] = prepare_source(frame, cfg)
        write_json(output / "sources.json", {"sha256": hashes, "boundaries": cfg["split_boundaries"]})
        for interval in cfg["timeframes"]:
            stage = output / f"{interval}m"
            stage.mkdir()
            for symbol in cfg["symbols"]:
                print(f"Preparing {symbol} {interval}m fixed-time features", flush=True)
                data = prepare_data(prepared[symbol], symbol, cfg, interval)
                old_identity = identities.setdefault(symbol, data.identity_hash)
                if data.identity_hash != old_identity:
                    raise ValueError("sample identities changed across candle durations")
                data.identity.to_csv(stage / f"{symbol}_identities.csv", index=False)
                write_json(stage / f"{symbol}_data.json", {"identity_hash": data.identity_hash,
                           "exclusions": data.exclusions, "input_shapes": {k: list(v.shape) for k, v in data.inputs.items()},
                           "missing_features": {k: int(pd.isna(v).sum()) for k, v in data.inputs.items()}})
                provenance = {"source_hash": hashes[symbol], "configuration_hash": config_hash,
                              "implementation_hash": fingerprint, "identity_hash": data.identity_hash,
                              "target": TARGET, "interval": interval, "coverage": cfg["coverage"],
                              "test_scored": False}
                for model in cfg["models"]:
                    status["current"] = {"interval": interval, "symbol": symbol, "model": model}
                    write_json(output / "status.json", status)
                    record = compare_model(data, model, interval, cfg, stage, provenance)
                    records.append(record)
                    status["completed"].append({"interval": interval, "symbol": symbol, "model": model,
                                                 "restoration_verified": record["restoration_verified"]})
                    write_summary(output, records, cfg["mode"])
                    write_json(output / "status.json", status)
                    print(f"Completed {symbol} {model} {interval}m: mean BA={record['mean_balanced_accuracy']:.4f}, "
                          f"accuracy={record['mean_accuracy']:.4f}", flush=True)
        if implementation_hash() != fingerprint:
            raise RuntimeError("implementation changed during run; campaign cannot be certified complete")
        if any(hashlib.sha256(path.read_bytes()).hexdigest() != hashes[symbol]
               for symbol, path in source_paths.items()):
            raise RuntimeError("source changed during run; campaign cannot be certified complete")
        expected = len(cfg["symbols"]) * len(cfg["models"]) * len(cfg["timeframes"])
        if len(records) != expected or not all(row["restoration_verified"] for row in records):
            raise RuntimeError("incomplete campaign or unverified models")
        status.update(status="complete" if cfg["mode"] == "full" else "smoke_complete",
                      full_campaign_complete=cfg["mode"] == "full" and expected == 50)
        write_json(output / "status.json", status)
        return {**status, "records": records}
    except BaseException as error:
        status.update(status="failed", error=str(error), traceback=traceback.format_exc())
        write_json(output / "status.json", status)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cuda")
    args = parser.parse_args()
    cfg = load_config(args.config) if args.config else default_config()
    if args.smoke:
        cfg = smoke_config(cfg, args.device)
    else:
        for name in ["tabular", "paper"]:
            cfg[name]["training"]["device"] = args.device
    output = args.output or ROOT / cfg["output_dir"]
    if args.smoke and args.output is None:
        output = output.with_name(output.name + "_smoke")
    run_campaign(cfg, output)


if __name__ == "__main__":
    main()
