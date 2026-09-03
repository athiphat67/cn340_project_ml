"""T1 unit tests for Task 3 v3 module M0 — Foundation.

Covered by core_structure.md section 9 (row ``test_task3_v3_foundation.py``):
canonicalize/sha256, config validation, RUN_ID paths and ``derive_seed()``,
i.e. the protocol 12.1 side of the pipeline.

Run with ``python -m pytest tests/test_task3_v3_foundation.py``.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pandas as pd

from src.task3.versions3.pipeline import (
    PROTOCOL_VERSION,
    contracts,
    paths,
    runtime,
    schemas,
    seeds,
)
from src.task3.versions3.pipeline.config import (
    FORBIDDEN_KEYS,
    REQUIRED_INPUTS,
    REQUIRED_REGISTRIES,
    load_frozen_config,
)
from src.task3.versions3.pipeline.errors import (
    ArtifactExistsError,
    BudgetError,
    ContractError,
    GateFailure,
    LedgerError,
    SchemaError,
    Task3Error,
    exit_code_for,
)

EMPTY_SHA256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


class TempDirTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def write(self, relative: str, content: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path


class ContractsTest(TempDirTestCase):
    def test_canonical_text_is_sorted_utf8_and_lf(self) -> None:
        text = contracts.canonical_text({"b": 1, "a": "ก"})
        self.assertEqual(text, '{"a":"ก","b":1}\n')
        self.assertTrue(text.endswith("\n"))
        self.assertNotIn("\r", text)

    def test_canonical_hash_ignores_key_order(self) -> None:
        left = contracts.sha256_canonical({"a": 1, "b": {"x": 1, "y": 2}})
        right = contracts.sha256_canonical({"b": {"y": 2, "x": 1}, "a": 1})
        self.assertEqual(left, right)

    def test_canonical_hash_separates_different_payloads(self) -> None:
        self.assertNotEqual(
            contracts.sha256_canonical({"a": 1}), contracts.sha256_canonical({"a": "1"})
        )

    def test_canonical_serializes_dates_paths_and_decimals(self) -> None:
        payload = {
            "d": datetime(2026, 9, 1, tzinfo=timezone.utc).date(),
            "p": Path("a/b.parquet"),
            "q": Decimal("123.450000000000000"),
        }
        self.assertEqual(
            contracts.canonical_text(payload),
            '{"d":"2026-09-01","p":"a/b.parquet","q":"123.450000000000000"}\n',
        )

    def test_canonical_rejects_unhashable_types(self) -> None:
        with self.assertRaises(ContractError):
            contracts.canonical_text({"bad": object()})

    def test_canonical_rejects_nan(self) -> None:
        with self.assertRaises(ValueError):
            contracts.canonical_text({"bad": float("nan")})

    def test_sha256_bytes_matches_reference_vector(self) -> None:
        self.assertEqual(contracts.sha256_bytes(b""), EMPTY_SHA256)

    def test_sha256_file_hashes_real_bytes(self) -> None:
        path = self.write("payload.txt", "hello\n")
        self.assertEqual(
            contracts.sha256_file(path), hashlib.sha256(b"hello\n").hexdigest()
        )

    def test_sha256_file_missing_stops_the_run(self) -> None:
        with self.assertRaises(ContractError) as caught:
            contracts.sha256_file(self.root / "nope.parquet")
        self.assertEqual(caught.exception.actual, "FileNotFoundError")

    def test_normalize_hash_rejects_truncated_document_form(self) -> None:
        with self.assertRaises(ContractError) as caught:
            contracts.normalize_hash("20e2b81d…1d9543", name="I1")
        self.assertEqual(caught.exception.first_bad_key, "I1")

    def test_normalize_hash_accepts_uppercase(self) -> None:
        self.assertEqual(contracts.normalize_hash(EMPTY_SHA256.upper()), EMPTY_SHA256)

    def test_verify_pins_returns_digests_when_every_pin_matches(self) -> None:
        path = self.write("data/i1.parquet", "bars\n")
        pin = contracts.Pin(
            name="input:I1", path=Path("data/i1.parquet"), sha256=contracts.sha256_file(path)
        )
        self.assertEqual(
            contracts.verify_pins([pin], root=self.root), {"input:I1": pin.sha256}
        )

    def test_verify_pins_fails_closed_on_a_changed_byte(self) -> None:
        path = self.write("data/i1.parquet", "bars\n")
        pin = contracts.Pin(
            name="input:I1", path=Path("data/i1.parquet"), sha256=contracts.sha256_file(path)
        )
        path.write_text("bars edited\n", encoding="utf-8")
        with self.assertRaises(ContractError) as caught:
            contracts.verify_pins([pin], root=self.root)
        error = caught.exception
        self.assertEqual(error.first_bad_key, "input:I1")
        self.assertEqual(error.expected, pin.sha256)
        self.assertNotEqual(error.actual, pin.sha256)

    def test_verify_pins_fails_closed_on_a_missing_input(self) -> None:
        pin = contracts.Pin(name="input:I3", path=Path("gone.parquet"), sha256=EMPTY_SHA256)
        with self.assertRaises(ContractError) as caught:
            contracts.verify_pins([pin], root=self.root)
        self.assertEqual(caught.exception.actual, "MISSING")

    def test_verify_pins_rejects_duplicate_names(self) -> None:
        path = self.write("data/i1.parquet", "bars\n")
        digest = contracts.sha256_file(path)
        pin = contracts.Pin(name="input:I1", path=Path("data/i1.parquet"), sha256=digest)
        with self.assertRaises(ContractError):
            contracts.verify_pins([pin, pin], root=self.root)

    def test_load_yaml_reports_a_parse_error_instead_of_raising_yaml(self) -> None:
        path = self.write("bad.yaml", "a: [1,\n")
        with self.assertRaises(ContractError):
            contracts.load_yaml(path)


def _config_text(root: Path, digests: dict[str, str], **overrides: object) -> str:
    payload: dict[str, object] = {
        "protocol_version": PROTOCOL_VERSION,
        "python": "3.11",
        "registries": {
            name: {"path": f"registries/{name}.json", "sha256": digests[name]}
            for name in ("split", "fold", "feature", "session_schedule")
        },
        "inputs": {
            name: {"path": f"data/{name}.bin", "sha256": digests[name]}
            for name in REQUIRED_INPUTS
        },
        "runtime": {"tz": "Asia/Bangkok", "n_jobs": 1, "dtype": "float64"},
        "seeds": {"base_seed": seeds.BASE_SEED},
        "symbols": ["KBANK", "ADVANC"],
    }
    payload.update(overrides)
    return json.dumps(payload, indent=2) + "\n"


class ConfigTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.digests: dict[str, str] = {}
        for name in REQUIRED_INPUTS:
            path = self.write(f"data/{name}.bin", f"{name} bytes\n")
            self.digests[name] = contracts.sha256_file(path)
        for name in ("split", "fold", "feature", "session_schedule"):
            path = self.write(f"registries/{name}.json", json.dumps({"registry": name}) + "\n")
            self.digests[name] = contracts.sha256_file(path)

    def config_path(self, **overrides: object) -> Path:
        # YAML is a superset of JSON, so a JSON body exercises the real loader.
        return self.write(
            "configs/frozen.yaml", _config_text(self.root, self.digests, **overrides)
        )

    def test_valid_config_loads_and_exposes_pins(self) -> None:
        config = load_frozen_config(self.config_path())
        self.assertEqual(config.protocol_version, PROTOCOL_VERSION)
        self.assertEqual(config.symbols, ("KBANK", "ADVANC"))
        self.assertEqual(config.base_seed, seeds.BASE_SEED)
        self.assertEqual(len(config.pins()), len(REQUIRED_INPUTS) + len(REQUIRED_REGISTRIES))
        self.assertEqual(config.runtime.tz, runtime.TIMEZONE)

    def test_config_hash_is_canonical_not_textual(self) -> None:
        first = load_frozen_config(self.config_path())
        reordered = json.loads(_config_text(self.root, self.digests))
        path = self.write(
            "configs/reordered.yaml",
            json.dumps(dict(reversed(list(reordered.items()))), indent=4) + "\n",
        )
        self.assertEqual(load_frozen_config(path).config_sha256, first.config_sha256)

    def test_verify_pins_passes_on_untouched_inputs(self) -> None:
        config = load_frozen_config(self.config_path())
        verified = config.verify_pins(root=self.root)
        self.assertEqual(len(verified), len(REQUIRED_INPUTS) + len(REQUIRED_REGISTRIES))

    def test_verify_pins_fails_closed_when_an_input_changes(self) -> None:
        config = load_frozen_config(self.config_path())
        self.write("data/I3.bin", "relabelled\n")
        with self.assertRaises(ContractError) as caught:
            config.verify_pins(root=self.root)
        self.assertEqual(caught.exception.first_bad_key, "input:I3")

    def test_missing_section_is_reported_with_the_first_bad_key(self) -> None:
        payload = json.loads(_config_text(self.root, self.digests))
        del payload["seeds"]
        path = self.write("configs/missing.yaml", json.dumps(payload) + "\n")
        with self.assertRaises(ContractError) as caught:
            load_frozen_config(path)
        self.assertEqual(caught.exception.first_bad_key, "seeds")

    def test_missing_input_is_rejected(self) -> None:
        payload = json.loads(_config_text(self.root, self.digests))
        del payload["inputs"]["I4"]
        path = self.write("configs/no_i4.yaml", json.dumps(payload) + "\n")
        with self.assertRaises(ContractError) as caught:
            load_frozen_config(path)
        self.assertEqual(caught.exception.first_bad_key, "input.I4")

    def test_rule_bearing_keys_are_rejected(self) -> None:
        with self.assertRaises(ContractError) as caught:
            load_frozen_config(self.config_path(splits={"S1": "2021-01-04"}))
        self.assertEqual(caught.exception.first_bad_key, "splits")

    def test_nested_rule_bearing_key_is_rejected(self) -> None:
        with self.assertRaises(ContractError) as caught:
            load_frozen_config(
                self.config_path(policy={"model": {"hyperparameters": {"alpha": 1}}})
            )
        self.assertEqual(caught.exception.first_bad_key, "policy.model.hyperparameters")

    def test_forbidden_keys_cover_the_documented_examples(self) -> None:
        for key in ("splits", "threshold", "feature_cap", "hyperparameters"):
            self.assertIn(key, FORBIDDEN_KEYS)

    def test_wrong_protocol_version_is_rejected(self) -> None:
        with self.assertRaises(ContractError) as caught:
            load_frozen_config(self.config_path(protocol_version="task3-v2"))
        self.assertEqual(caught.exception.first_bad_key, "protocol_version")

    def test_wrong_python_pin_is_rejected(self) -> None:
        with self.assertRaises(ContractError) as caught:
            load_frozen_config(self.config_path(python="3.12"))
        self.assertEqual(caught.exception.first_bad_key, "python")

    def test_base_seed_is_fixed_by_the_protocol(self) -> None:
        with self.assertRaises(ContractError) as caught:
            load_frozen_config(self.config_path(seeds={"base_seed": 42}))
        self.assertEqual(caught.exception.expected, seeds.BASE_SEED)

    def test_runtime_policy_must_match_protocol_12_1(self) -> None:
        with self.assertRaises(ContractError) as caught:
            load_frozen_config(
                self.config_path(runtime={"tz": "UTC", "n_jobs": 1, "dtype": "float64"})
            )
        self.assertEqual(caught.exception.first_bad_key, "runtime.tz")

    def test_parallel_runtime_is_rejected(self) -> None:
        with self.assertRaises(ContractError) as caught:
            load_frozen_config(
                self.config_path(
                    runtime={"tz": "Asia/Bangkok", "n_jobs": 8, "dtype": "float64"}
                )
            )
        self.assertEqual(caught.exception.first_bad_key, "runtime.n_jobs")

    def test_truncated_pin_is_rejected(self) -> None:
        payload = json.loads(_config_text(self.root, self.digests))
        payload["inputs"]["I1"]["sha256"] = "20e2b81d1d9543"
        path = self.write("configs/short_pin.yaml", json.dumps(payload) + "\n")
        with self.assertRaises(ContractError) as caught:
            load_frozen_config(path)
        self.assertEqual(caught.exception.first_bad_key, "input.I1")

    def test_symbols_must_be_unique_uppercase_tickers(self) -> None:
        with self.assertRaises(ContractError):
            load_frozen_config(self.config_path(symbols=["KBANK", "KBANK"]))
        with self.assertRaises(ContractError):
            load_frozen_config(self.config_path(symbols=["kbank"]))


class PathsTest(TempDirTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.artifacts = self.root / "artifacts" / "task3" / "v3"
        self.run_id = paths.make_run_id(
            "develop", "9f31ab02", now=datetime(2026, 9, 5, 3, 12, tzinfo=timezone.utc)
        )

    def test_run_id_follows_the_naming_contract(self) -> None:
        self.assertEqual(self.run_id, "20260905T031200Z-develop-9f31ab02")

    def test_run_id_round_trips(self) -> None:
        stamp, stage, code_hash = paths.parse_run_id(self.run_id)
        self.assertEqual(stage, "develop")
        self.assertEqual(code_hash, "9f31ab02")
        self.assertEqual(stamp, datetime(2026, 9, 5, 3, 12, tzinfo=timezone.utc))

    def test_naive_timestamps_are_treated_as_utc(self) -> None:
        self.assertEqual(
            paths.make_run_id("build", "0" * 8, now=datetime(2026, 9, 5, 3, 12)),
            "20260905T031200Z-build-00000000",
        )

    def test_unknown_stage_is_rejected(self) -> None:
        with self.assertRaises(ContractError):
            paths.make_run_id("train", "9f31ab02")

    def test_stage_list_matches_protocol_12_2(self) -> None:
        self.assertEqual(
            paths.STAGES,
            (
                "build",
                "audit",
                "develop",
                "confirm-predict",
                "confirm-score",
                "deploy-predict",
            ),
        )

    def test_bad_code_hash_is_rejected(self) -> None:
        with self.assertRaises(ContractError):
            paths.make_run_id("build", "NOTHEX!!")

    def test_malformed_run_id_is_rejected(self) -> None:
        with self.assertRaises(ContractError):
            paths.parse_run_id("develop-2026")

    def test_artifact_names_match_core_structure_section_6(self) -> None:
        run = paths.run_paths(self.artifacts, self.run_id)
        self.assertEqual(run.sample("KBANK").name, "sample_KBANK.parquet")
        self.assertEqual(run.features("KBANK").name, "features_KBANK.parquet")
        self.assertEqual(
            run.predictions("KBANK", "C07", "A").name, "predictions_KBANK_C07_A.parquet"
        )
        self.assertEqual(
            run.row_scores("KBANK", "C07", "A").name, "row_scores_KBANK_C07_A.parquet"
        )
        self.assertEqual(run.metrics("KBANK", "C07", "A").name, "metrics_KBANK_C07_A.json")
        self.assertEqual(
            run.model("KBANK", "C07", "b01"), run.models_dir / "KBANK_C07_b01.joblib"
        )
        self.assertEqual(
            run.model("KBANK", "C07", "FB1.1"),
            run.models_dir / "KBANK_C07_FB1.1.joblib",
        )
        self.assertEqual(
            run.transform("KBANK", "C07", "b01"), run.transforms_dir / "KBANK_C07_b01.joblib"
        )
        self.assertEqual(run.manifest.name, "run_manifest.json")

    def test_sidecar_keeps_the_full_artifact_name(self) -> None:
        run = paths.run_paths(self.artifacts, self.run_id)
        self.assertEqual(
            run.sidecar(run.sample("KBANK")).name, "sample_KBANK.parquet.sha256"
        )

    def test_artifact_tokens_cannot_escape_the_run_directory(self) -> None:
        run = paths.run_paths(self.artifacts, self.run_id)
        with self.assertRaises(ContractError):
            run.sample("../../etc")
        with self.assertRaises(ContractError):
            run.predictions("KBANK", "C07/../..", "A")

    def test_blind_prediction_requires_an_iso_date(self) -> None:
        run = paths.run_paths(self.artifacts, self.run_id)
        self.assertEqual(
            run.blind_prediction("2026-09-28"),
            run.blind_dir / "2026-09-28" / "prediction.json",
        )
        with self.assertRaises(ContractError):
            run.blind_prediction("28/09/2026")

    def test_run_directory_is_created_exclusively(self) -> None:
        run = paths.create_run_dir(self.artifacts, self.run_id)
        self.assertTrue(run.root.is_dir())
        with self.assertRaises(ArtifactExistsError) as caught:
            paths.create_run_dir(self.artifacts, self.run_id)
        self.assertEqual(caught.exception.run_id, self.run_id)

    def test_guard_new_file_refuses_to_overwrite(self) -> None:
        run = paths.create_run_dir(self.artifacts, self.run_id)
        target = paths.guard_new_file(run.sample("KBANK"))
        target.write_bytes(b"sample")
        with self.assertRaises(ArtifactExistsError):
            paths.guard_new_file(target)

    def test_repo_root_finds_the_checkout(self) -> None:
        found = paths.repo_root()
        self.assertTrue((found / "AGENTS.md").is_file())
        self.assertTrue((found / paths.VERSION_SUBPATH / "docs").is_dir())


class SeedsTest(unittest.TestCase):
    ARGS = ("KBANK", "C07", "A", "b01", "develop")

    def test_seed_string_matches_protocol_12_1(self) -> None:
        self.assertEqual(
            seeds.seed_string(*self.ARGS), "task3-v3|KBANK|C07|A|b01|develop"
        )

    def test_derive_seed_is_deterministic(self) -> None:
        self.assertEqual(seeds.derive_seed(*self.ARGS), seeds.derive_seed(*self.ARGS))

    def test_derive_seed_matches_the_canonical_digest(self) -> None:
        digest = hashlib.sha256(seeds.seed_string(*self.ARGS).encode("utf-8")).digest()
        self.assertEqual(seeds.derive_seed(*self.ARGS), int.from_bytes(digest[:4], "big"))

    def test_derive_seed_is_uint32(self) -> None:
        value = seeds.derive_seed(*self.ARGS)
        self.assertGreaterEqual(value, 0)
        self.assertLess(value, 2**32)

    def test_every_field_changes_the_seed(self) -> None:
        base = seeds.derive_seed(*self.ARGS)
        variants = [
            ("ADVANC", "C07", "A", "b01", "develop"),
            ("KBANK", "C08", "A", "b01", "develop"),
            ("KBANK", "C07", "B", "b01", "develop"),
            ("KBANK", "C07", "A", "b02", "develop"),
            ("KBANK", "C07", "A", "b01", "confirm-predict"),
        ]
        for variant in variants:
            self.assertNotEqual(base, seeds.derive_seed(*variant), msg=str(variant))

    def test_separator_in_a_field_is_rejected(self) -> None:
        with self.assertRaises(ContractError) as caught:
            seeds.derive_seed("KBANK|X", "C07", "A", "b01", "develop")
        self.assertEqual(caught.exception.first_bad_key, "symbol")

    def test_empty_field_is_rejected(self) -> None:
        with self.assertRaises(ContractError):
            seeds.derive_seed("KBANK", "", "A", "b01", "develop")

    def test_seed_record_carries_base_and_derived_seed(self) -> None:
        record = seeds.seed_record(*self.ARGS)
        self.assertEqual(record["base_seed"], 3403)
        self.assertEqual(record["derived_seed"], seeds.derive_seed(*self.ARGS))
        self.assertEqual(record["seed_string"], seeds.seed_string(*self.ARGS))


class RuntimeTest(unittest.TestCase):
    def test_pinned_environment_matches_protocol_12_1(self) -> None:
        self.assertEqual(runtime.PINNED_ENV["LC_ALL"], "C")
        self.assertEqual(runtime.PINNED_ENV["PYTHONUTF8"], "1")
        self.assertEqual(runtime.PINNED_ENV["TZ"], "Asia/Bangkok")
        self.assertEqual(runtime.REQUIRED_PYTHON, (3, 11))
        self.assertEqual(runtime.N_JOBS, 1)
        self.assertEqual(runtime.DTYPE, "float64")

    def test_enforce_sets_every_pinned_variable(self) -> None:
        saved = {name: os.environ.get(name) for name in runtime.PINNED_ENV}
        for name in runtime.PINNED_ENV:
            os.environ.pop(name, None)
        try:
            fingerprint = runtime.enforce()
            for name, value in runtime.PINNED_ENV.items():
                self.assertEqual(os.environ[name], value)
            self.assertEqual(dict(fingerprint.env), dict(runtime.PINNED_ENV))
        finally:
            for name, value in saved.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value

    def test_interpreter_matches_the_pinned_version(self) -> None:
        self.assertEqual(sys.version_info[:2], runtime.REQUIRED_PYTHON)
        runtime.check_python_version()

    def test_fingerprint_records_tracked_packages_and_hashes_stably(self) -> None:
        fingerprint = runtime.enforce()
        recorded = fingerprint.as_dict()
        for package in ("numpy", "pandas", "pyarrow", "scikit-learn"):
            self.assertIn(package, recorded["packages"])
        self.assertEqual(fingerprint.env_sha256, runtime.enforce().env_sha256)
        self.assertEqual(len(fingerprint.env_sha256), 64)


def _sample_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "symbol": pd.Series(["KBANK", "KBANK"], dtype="string"),
            "trade_date": pd.to_datetime(["2021-01-04", "2021-01-05"]),
            "feature_edge_ts": pd.to_datetime(["2021-01-04 15:50", "2021-01-05 15:50"]),
            "L": pd.Series([Decimal("120.50"), Decimal("121.00")], dtype="object"),
            "y": pd.Series([Decimal("0.50"), Decimal("-0.25")], dtype="object"),
            "P": pd.Series([Decimal("121.00"), Decimal("120.75")], dtype="object"),
            "split_id": pd.Series(["S1_GOLD_DEV"] * 2, dtype="string"),
            "session_schedule_v": pd.Series(["A", "A"], dtype="string"),
            "calendar_authority": pd.Series(["CALENDAR_DERIVED"] * 2, dtype="string"),
            "label_source": pd.Series(["setsmart_eod"] * 2, dtype="string"),
            "feature_history_tier": pd.Series(["FULL", "FULL"], dtype="string"),
            "fallback_layer": pd.Series([1, 1], dtype="int64"),
            "tick_band": pd.Series(["100_200", "100_200"], dtype="string"),
            "SHORT_SESSION": pd.Series([False, False], dtype="bool"),
            "DATA_INCOMPLETE": pd.Series([False, True], dtype="bool"),
            "XD_OFFICIAL": pd.Series([False, False], dtype="bool"),
            "XD_UNVERIFIED": pd.Series([False, False], dtype="bool"),
            "XD_UNKNOWN": pd.Series([False, False], dtype="bool"),
            "f0_ret_open_L": pd.Series([0.01, -0.02], dtype="float64"),
            "f0c_dow_sin": pd.Series([0.5, 0.6], dtype="float64"),
        }
    )


class SchemasTest(unittest.TestCase):
    def test_valid_sample_frame_passes(self) -> None:
        schemas.SAMPLE_FRAME.validate(_sample_frame())

    def test_missing_column_is_a_schema_error(self) -> None:
        frame = _sample_frame().drop(columns=["tick_band"])
        with self.assertRaises(SchemaError) as caught:
            schemas.SAMPLE_FRAME.validate(frame)
        self.assertEqual(caught.exception.first_bad_key, "tick_band")

    def test_undeclared_column_is_a_schema_error(self) -> None:
        frame = _sample_frame()
        frame["mystery"] = 1.0
        with self.assertRaises(SchemaError) as caught:
            schemas.SAMPLE_FRAME.validate(frame)
        self.assertEqual(caught.exception.first_bad_key, "mystery")

    def test_feature_columns_are_accepted_by_prefix(self) -> None:
        frame = _sample_frame()
        frame["f1_rv_5d"] = 0.3
        schemas.SAMPLE_FRAME.validate(frame)
        self.assertEqual(
            schemas.feature_columns(frame.columns),
            ("f0_ret_open_L", "f0c_dow_sin", "f1_rv_5d"),
        )

    def test_wrong_dtype_is_reported_with_expected_and_actual(self) -> None:
        frame = _sample_frame()
        frame["SHORT_SESSION"] = frame["SHORT_SESSION"].astype("int64")
        with self.assertRaises(SchemaError) as caught:
            schemas.SAMPLE_FRAME.validate(frame)
        self.assertEqual(caught.exception.first_bad_key, "SHORT_SESSION")
        self.assertEqual(caught.exception.actual, "int64")

    def test_duplicate_primary_key_is_rejected(self) -> None:
        frame = pd.concat([_sample_frame().head(1)] * 2, ignore_index=True)
        with self.assertRaises(SchemaError) as caught:
            schemas.SAMPLE_FRAME.validate(frame)
        self.assertEqual(caught.exception.actual, 1)

    def test_null_key_is_rejected(self) -> None:
        frame = _sample_frame()
        frame.loc[0, "trade_date"] = pd.NaT
        with self.assertRaises(SchemaError):
            schemas.SAMPLE_FRAME.validate(frame)

    def test_the_answer_column_can_never_sit_in_the_sample_frame(self) -> None:
        frame = _sample_frame()
        frame["closing_label"] = 121.0
        with self.assertRaises(SchemaError) as caught:
            schemas.SAMPLE_FRAME.validate(frame)
        self.assertEqual(caught.exception.first_bad_key, "closing_label")

    def test_banned_columns_are_rejected_in_the_feature_matrix(self) -> None:
        with self.assertRaises(SchemaError) as caught:
            schemas.assert_no_banned_features(["f0_ret_30m", "session_close"])
        self.assertEqual(caught.exception.first_bad_key, "session_close")
        schemas.assert_no_banned_features(["f0_ret_30m", "f1_rv_5d"])

    def test_banned_list_covers_the_documented_names(self) -> None:
        for name in ("P", "session_close", "c_t", "label_source", "volume", "spread"):
            self.assertIn(name, schemas.BANNED_FEATURE_COLUMNS)

    def test_bar_frame_keeps_bar_end_in_the_primary_key(self) -> None:
        self.assertEqual(schemas.BAR_FRAME.key, ("symbol", "trade_date", "bar_end"))
        self.assertIn("bar_end", schemas.BAR_FRAME.required_names)

    def test_every_documented_frame_is_declared(self) -> None:
        self.assertEqual(
            sorted(schemas.FRAMES),
            [
                "BarFrame",
                "FoldFrame",
                "OriginInfo",
                "PredictionFrame",
                "SampleFrame",
                "ScoreFrame",
            ],
        )

    def test_score_frame_extends_prediction_frame(self) -> None:
        self.assertTrue(
            set(schemas.PREDICTION_FRAME.required_names)
            <= set(schemas.SCORE_FRAME.required_names)
        )

    def test_non_dataframe_input_is_rejected(self) -> None:
        with self.assertRaises(SchemaError):
            schemas.SAMPLE_FRAME.validate({"symbol": ["KBANK"]})


class ErrorsTest(unittest.TestCase):
    def test_exit_codes_match_core_structure_section_11(self) -> None:
        self.assertEqual(ContractError("x").exit_code, 2)
        self.assertEqual(GateFailure("x").exit_code, 3)
        self.assertEqual(BudgetError("x").exit_code, 4)
        self.assertEqual(LedgerError("x").exit_code, 5)
        self.assertEqual(ArtifactExistsError("x").exit_code, 6)
        self.assertEqual(SchemaError("x").exit_code, 2)

    def test_incident_record_carries_the_protocol_10_3_fields(self) -> None:
        error = GateFailure(
            "gate failed",
            gate_id="T10-G2",
            run_id="20260905T031200Z-audit-9f31ab02",
            first_bad_key={"symbol": "KBANK", "trade_date": "2021-04-01"},
            expected=0.0,
            actual=0.25,
            context={"path": Path("artifacts/sample_KBANK.parquet")},
        )
        record = error.to_record()
        self.assertEqual(record["error_type"], "GateFailure")
        self.assertEqual(record["exit_code"], 3)
        self.assertEqual(record["gate_id"], "T10-G2")
        self.assertEqual(record["first_bad_key"]["trade_date"], "2021-04-01")
        self.assertEqual(record["context"]["path"], "artifacts/sample_KBANK.parquet")
        json.dumps(record)

    def test_every_error_is_a_task3_error(self) -> None:
        for error in (ContractError("a"), GateFailure("b"), LedgerError("c")):
            self.assertIsInstance(error, Task3Error)

    def test_unexpected_exceptions_exit_with_one(self) -> None:
        self.assertEqual(exit_code_for(RuntimeError("boom")), 1)
        self.assertEqual(exit_code_for(ArtifactExistsError("x")), 6)

    def test_message_keeps_the_diagnostic_fields(self) -> None:
        text = str(ContractError("hash mismatch", first_bad_key="I1", expected="a", actual="b"))
        self.assertIn("I1", text)
        self.assertIn("hash mismatch", text)


if __name__ == "__main__":
    unittest.main()
