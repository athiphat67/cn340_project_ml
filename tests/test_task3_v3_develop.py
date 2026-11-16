"""Stage-contract tests for Task 3 v3 M9 ``develop``."""

from __future__ import annotations

import inspect
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pandas as pd

from src.task3.versions3.pipeline import cli, paths
from src.task3.versions3.pipeline.errors import ContractError
from src.task3.versions3.pipeline.evaluate import inference
from src.task3.versions3.pipeline.gates.report import PHASE5_BLOCKING
from src.task3.versions3.pipeline.io import writers
from src.task3.versions3.pipeline.io.registries import load_feature_registry
from src.task3.versions3.pipeline.stages import develop
from src.task3.versions3.pipeline.evaluate import folds
from tests.test_task3_v3_folds import eligible_dates

ROOT = Path(__file__).resolve().parents[1]
FEATURE_REGISTRY = load_feature_registry(
    ROOT / "src/task3/versions3/docs/feature_registry.yaml"
)


class DevelopCliContractTest(unittest.TestCase):
    def test_parser_accepts_one_complete_candidate_identity(self) -> None:
        args = cli.build_parser().parse_args(
            [
                "develop",
                "--config",
                "frozen.yaml",
                "--parent-run-id",
                "20260902T120000Z-audit-12345678",
                "--symbol",
                "ADVANC",
                "--config-id",
                "C05",
                "--model-variant",
                "A",
                "--actor",
                "owner",
                "--reason",
                "registered M9 run",
            ]
        )
        self.assertEqual(args.stage, "develop")
        self.assertEqual(args.symbols, ["ADVANC"])
        self.assertEqual(args.config_id, "C05")

    def test_develop_refuses_an_incomplete_identity_before_loading_config(self) -> None:
        args = cli.build_parser().parse_args(["develop", "--config", "missing.yaml"])
        with self.assertRaises(ContractError):
            cli._dispatch_develop(args, None)

    def test_public_stage_keeps_the_protocol_bootstrap_default(self) -> None:
        default = inspect.signature(develop.run).parameters["bootstrap_replications"].default
        self.assertEqual(default, inference.DEFAULT_REPLICATIONS)
        self.assertEqual(default, 10_000)


class DevelopParentContractTest(unittest.TestCase):
    def test_parent_must_be_a_passed_audit_that_has_not_opened_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            artifact_root = Path(directory)
            run_id = "20260902T120000Z-audit-12345678"
            audit = paths.create_run_dir(artifact_root, run_id)
            config_hash = "a" * 64
            writers.write_json(
                audit.manifest,
                {
                    "config": {"sha256": config_hash},
                    "symbols": ["ADVANC"],
                    "parent_run_id": "20260902T110000Z-build-12345678",
                },
            )
            writers.write_json(
                audit.gate_report,
                {
                    "verdict": "PASS",
                    "phase5_exit": {"status": "PASS"},
                    "metrics_opened": True,
                },
            )
            with self.assertRaisesRegex(ContractError, "pre-metric"):
                develop._parents(
                    artifact_root,
                    run_id,
                    symbol="ADVANC",
                    config_sha256=config_hash,
                )


class DevelopStageFixtureTest(unittest.TestCase):
    def test_fixture_run_writes_governed_candidate_artifacts_and_outcome(self) -> None:
        s1_days = eligible_dates()["ADVANC"]
        fold_section = folds.build_fold_section(
            {"ADVANC": s1_days},
            s0_eligible_counts={"ADVANC": 3},
            target_derived_lookbacks=(1, 5, 22),
            target_horizon_days=0,
        )
        s0_days = tuple(
            stamp.date() for stamp in pd.bdate_range(end="2020-12-30", periods=3)
        )
        days = s0_days + s1_days
        size = len(days)
        level = pd.Series(
            [Decimal("100.00") + Decimal(index) / Decimal(100) for index in range(size)],
            dtype="object",
        )
        sample = pd.DataFrame(
            {
                "symbol": pd.Series(["ADVANC"] * size, dtype="string"),
                "trade_date": days,
                "split_id": pd.Series(
                    ["S0_SILVER_TRAIN"] * len(s0_days)
                    + ["S1_GOLD_DEV"] * len(s1_days),
                    dtype="string",
                ),
                "fallback_layer": pd.Series([1] * size, dtype="int64"),
                "L": level,
                "P": level + Decimal("0.20"),
                "y": pd.Series([0.20] * size, dtype="float64"),
                "session_schedule_v": pd.Series(["A"] * size, dtype="string"),
                "calendar_authority": pd.Series(
                    ["CALENDAR_OFFICIAL"] * size, dtype="string"
                ),
                "label_source": pd.Series(["setsmart_eod"] * size, dtype="string"),
                "feature_history_tier": pd.Series(["GOLD"] * size, dtype="string"),
                "tick_band": pd.Series(["TICK_0.25"] * size, dtype="string"),
                "SHORT_SESSION": pd.Series([False] * size, dtype="bool"),
                "DATA_INCOMPLETE": pd.Series([False] * size, dtype="bool"),
                "XD_OFFICIAL": pd.Series([False] * size, dtype="bool"),
                "XD_UNVERIFIED": pd.Series([False] * size, dtype="bool"),
                "XD_UNKNOWN": pd.Series([False] * size, dtype="bool"),
                "L_lag_bars": pd.Series([0] * size, dtype="int64"),
            }
        )
        for index, feature in enumerate(
            FEATURE_REGISTRY.ids("F0") + FEATURE_REGISTRY.ids("F0C")
        ):
            sample[feature] = np.linspace(
                index / 100.0, 1.0 + index / 100.0, size, dtype="float64"
            )
        sample["f0c_ca_window_open"] = 0.0

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".git").mkdir()
            artifact_root = root / "artifacts"
            build_id = "20260902T110000Z-build-12345678"
            audit_id = "20260902T120000Z-audit-12345678"
            run_id = "20260902T130000Z-develop-12345678"
            build_paths = paths.create_run_dir(artifact_root, build_id)
            sample_write = writers.write_parquet(build_paths.sample("ADVANC"), sample)
            audit_paths = paths.create_run_dir(artifact_root, audit_id)
            writers.write_json(audit_paths.gate_report, {"fixture": True})

            class FakeSplit:
                sha256 = "b" * 64
                fold_status = "BUILT"

                @staticmethod
                def verify_inputs(*, root: Path) -> None:
                    return None

                @staticmethod
                def require_folds() -> dict:
                    return fold_section

            class FakeRuntime:
                @staticmethod
                def as_dict() -> dict:
                    return {"tz": "Asia/Bangkok", "n_jobs": 1, "dtype": "float64"}

            class FakeConfig:
                protocol_version = "task3-v3"
                path = root / "frozen.yaml"
                config_sha256 = "a" * 64
                python = "3.11"
                runtime = FakeRuntime()
                base_seed = 3403
                symbols = ("ADVANC", "KBANK")
                registries = {"fold": SimpleNamespace(sha256="b" * 64)}

                @staticmethod
                def verify_pins(*, root: Path, require_pinned: bool) -> dict[str, str]:
                    return {"input:I1": "c" * 64}

            fingerprint = SimpleNamespace(
                as_dict=lambda: {"python_version": "3.11.15"},
                env_sha256="d" * 64,
            )
            audit_manifest = {
                "cutoff": {"max_trade_date": "2025-08-25"},
                "parent_run_id": build_id,
            }
            audit_report = {
                "gates": {
                    gate_id: {"status": "PASS"} for gate_id in PHASE5_BLOCKING
                }
            }
            handles = {
                "split": FakeSplit(),
                "feature": FEATURE_REGISTRY,
                "schedule_sha256": "e" * 64,
                "completeness": SimpleNamespace(sha256="f" * 64),
            }
            with (
                mock.patch.object(develop, "load_frozen_config", return_value=FakeConfig()),
                mock.patch.object(develop, "registry_handles", return_value=handles),
                mock.patch.object(
                    develop,
                    "_parents",
                    return_value=(
                        audit_manifest,
                        audit_report,
                        build_paths,
                        sample_write.sha256,
                    ),
                ),
                mock.patch.object(
                    develop,
                    "SAMPLE_FRAME",
                    SimpleNamespace(validate=lambda frame: None),
                ),
            ):
                summary = develop.run(
                    root / "frozen.yaml",
                    parent_run_id=audit_id,
                    symbol="ADVANC",
                    config_id="C05",
                    model_variant="A",
                    actor="owner",
                    reason="M9 fixture",
                    run_id=run_id,
                    root=root,
                    artifacts_root=artifact_root,
                    fingerprint=fingerprint,
                    bootstrap_replications=100,
                )

            run_dir = Path(summary["run_dir"])
            self.assertEqual(summary["verdict"], "PASS")
            self.assertTrue((run_dir / "metrics_ADVANC_C05_A.json").is_file())
            self.assertEqual(len(list((run_dir / "models").glob("*.joblib"))), 24)
            self.assertEqual(len(list((run_dir / "transforms").glob("*.joblib"))), 24)
            metric = json.loads(
                (run_dir / "metrics_ADVANC_C05_A.json").read_text(encoding="utf-8")
            )
            self.assertEqual(metric["inference"]["bootstrap"]["replications"], 100)
            records = [
                json.loads(line)
                for line in (root / "src/task3/versions3/records/validation_ledger.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
            ]
            self.assertEqual([record["record_type"] for record in records], ["ACCESS", "OUTCOME"])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
