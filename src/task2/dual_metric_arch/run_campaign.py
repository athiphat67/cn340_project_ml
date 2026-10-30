"""Execute the four declared stages through the public morning campaign seam."""
from __future__ import annotations

import hashlib
from pathlib import Path
import platform
import shutil
import subprocess
import traceback

import joblib
import numpy as np
import optuna
import pandas as pd
import sklearn
import torch
import yaml

from noon_arch.config import ROOT
from noon_arch.data import prepare_source, prepare_data, frame_hash
from noon_arch.reporting import write_json
from spectral_v2_arch.runtime import runtime_info
from .comparison import compare
from .config import manifest, validate_config, STAGE_VARIANTS
from .reporting import write_summary
from .temporal import build_temporal


def implementation_files():
    base = ROOT / "src/task2"
    directories = ["noon_arch", "dual_metric_arch", "v3_arch", "v3_arch/models", "histgb_arch",
                   "next_day_arch", "paper_cnn_arch", "spectral_v2_arch"]
    return [path for directory in directories for path in sorted((base / directory).glob("*.py"))]


def implementation_hash():
    """Fingerprint the exact reusable runtime sources, including shared user changes."""
    digest = hashlib.sha256()
    for path in implementation_files():
        digest.update(str(path.relative_to(ROOT)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _snapshot(output, fingerprint):
    files = []
    for path in implementation_files():
        relative = path.relative_to(ROOT)
        target = output / "source_snapshot" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        files.append({"path": relative.as_posix(), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()
    write_json(output / "source_snapshot/manifest.json", {"implementation_hash": fingerprint, "commit": commit,
               "files": files, "note": "exact runtime source includes pre-existing user changes; snapshot is not a worktree replacement"})


def run_campaign(cfg: dict, output: Path, *, sources: dict | None = None) -> dict:
    """Execute the declared stage manifest and certify complete, restored evidence."""
    validate_config(cfg)
    output = Path(output).resolve()
    if platform.python_version_tuple()[:2] != ("3", "11"):
        raise RuntimeError("campaign requires Python 3.11")
    if output.exists():
        raise FileExistsError(f"campaign output already exists: {output}")
    runtime = runtime_info(cfg["paper"])
    output.mkdir(parents=True)
    expected = manifest(cfg)
    fingerprint = implementation_hash()
    config_hash = hashlib.sha256(yaml.safe_dump(cfg, sort_keys=True).encode()).hexdigest()
    (output / "configuration.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    status = {"status": "running", "full_campaign_complete": False, "performance_success": False,
              "profile": cfg["profile"], "mode": cfg["mode"], "target": cfg["target"],
              "information_boundary": cfg["information_boundary"], "test_scored": False,
              "implementation_hash": fingerprint, "configuration_hash": config_hash,
              "manifest": expected, "completed": [], "completed_stages": [],
              "runtime": {**runtime, "python": platform.python_version(), "numpy": np.__version__,
                          "pandas": pd.__version__, "sklearn": sklearn.__version__, "optuna": optuna.__version__}}
    write_json(output / "status.json", status)
    records, prepared, hashes, source_paths, identities = [], {}, {}, {}, {}
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    torch.set_num_threads(cfg["paper"]["training"]["torch_threads"])
    try:
        _snapshot(output, fingerprint)
        for symbol in cfg["symbols"]:
            if sources is None:
                path = Path(cfg["source_dir"]) / cfg["source_files"][symbol]
                if not path.is_absolute():
                    path = ROOT / path
                hashes[symbol] = hashlib.sha256(path.read_bytes()).hexdigest()
                frame = pd.read_parquet(path)
                if hashlib.sha256(path.read_bytes()).hexdigest() != hashes[symbol]:
                    raise ValueError("source changed while being read")
                source_paths[symbol] = path
            else:
                frame = sources[symbol]
                hashes[symbol] = frame_hash(frame)
            if set(frame.symbol.unique()) != {symbol}:
                raise ValueError("source symbol mismatch")
            prepared[symbol] = prepare_source(frame, cfg)
        write_json(output / "sources.json", {"sha256": hashes, "boundaries": cfg["split_boundaries"]})
        cache_folder = output / "prepared_data"
        cache_folder.mkdir()
        for stage in cfg["stages"]:
            for interval in cfg["timeframes"]:
                for symbol in cfg["symbols"]:
                    cache = cache_folder / f"{symbol}_{interval}m.joblib"
                    if cache.exists():
                        data = joblib.load(cache)
                    else:
                        print(f"Preparing {symbol} {interval}m common daily samples", flush=True)
                        data = prepare_data(prepared[symbol], symbol, cfg, interval)
                        joblib.dump(data, cache)
                    data.interval = interval
                    if identities.setdefault(symbol, data.identity_hash) != data.identity_hash:
                        raise ValueError("sample identities changed across durations/stages")
                    stage_folder = output / stage / f"{interval}m"
                    stage_folder.mkdir(parents=True, exist_ok=True)
                    data.identity.to_csv(stage_folder / f"{symbol}_identities.csv", index=False)
                    write_json(stage_folder / f"{symbol}_data.json", {"identity_hash": data.identity_hash, "exclusions": data.exclusions})
                    if stage in {"temporal", "blends"} and "temporal" in cfg["variants"]:
                        array_path = cache_folder / f"{symbol}_{interval}m_temporal.npy"
                        if not array_path.exists():
                            values, audit = build_temporal(prepared[symbol], data.identity, cfg, interval)
                            np.save(array_path, values)
                            write_json(array_path.with_suffix(".json"), audit)
                            del values
                        data.inputs["temporal"] = np.load(array_path, mmap_mode="r")
                    variants = (["blend_" + v for v in cfg["variants"]] if stage == "blends"
                                else [v for v in STAGE_VARIANTS[stage] if v in cfg["variants"]])
                    provenance = {"source_hash": hashes[symbol], "configuration_hash": config_hash,
                                  "implementation_hash": fingerprint, "identity_hash": data.identity_hash,
                                  "target": cfg["target"], "information_boundary": cfg["information_boundary"], "interval": interval,
                                  "test_scored": False}
                    for model in variants:
                        status["current"] = {"stage": stage, "interval": interval, "symbol": symbol, "model": model}
                        write_json(output / "status.json", status)
                        record = compare(data, model, stage, cfg, output, provenance)
                        if implementation_hash() != fingerprint:
                            raise ValueError("implementation changed during the campaign")
                        records.append(record)
                        status["completed"].append({**status["current"], "passes": record["passes"], "restoration_verified": True})
                        write_summary(output, records, cfg)
                        write_json(output / "status.json", status)
                        print(f"Completed {stage} {symbol} {model} {interval}m: BA={record['mean_balanced_accuracy']:.4f} "
                              f"accuracy={record['mean_accuracy']:.4f} pass={record['passes']}", flush=True)
                    del data
            status["completed_stages"].append(stage)
            write_json(output / "status.json", status)
        if implementation_hash() != fingerprint or any(hashlib.sha256(p.read_bytes()).hexdigest() != hashes[s] for s, p in source_paths.items()):
            raise ValueError("implementation/source changed during campaign")
        actual_ids = {(r["stage"], r["symbol"], r["interval"], r["model"]) for r in records}
        expected_ids = {(r["stage"], r["symbol"], r["interval"], r["model"]) for r in expected}
        if len(records) != len(expected) or actual_ids != expected_ids or not all(r["restoration_verified"] for r in records):
            raise ValueError("campaign manifest incomplete or restoration unverified")
        full_universe = (cfg["stages"] == list(STAGE_VARIANTS) and cfg["timeframes"] == [30, 15, 10, 5, 1]
                         and set(cfg["symbols"]) == {"KBANK", "ADVANC"}
                         and set(cfg["variants"]) == {"tatane", "proposed", "tatane16", "tatane32", "temporal"})
        by_symbol = {s: any(r["passes"] for r in records if r["symbol"] == s) for s in cfg["symbols"]}
        status.update(status="smoke_complete" if cfg["mode"] == "smoke" else "complete",
                      full_campaign_complete=cfg["mode"] == "full" and full_universe,
                      performance_success=cfg["mode"] == "full" and full_universe and all(by_symbol.values()),
                      descriptive_passes_by_symbol=by_symbol)
        write_json(output / "status.json", status)
        return {**status, "records": records}
    except BaseException as error:
        status.update(status="failed", error=str(error), traceback=traceback.format_exc())
        write_json(output / "status.json", status)
        raise
