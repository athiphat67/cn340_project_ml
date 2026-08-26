import contextlib
import io
import json
import logging
import re
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

from src.task3 import config as task3_config
from src.task3.config import (
    DEFAULT_CONFIG_PATH,
    DEFAULT_SYMBOLS_PATH,
    LOGGER_NAME,
    Paths,
    build_arg_parser,
    configure_logging,
    load_task3_config,
    new_run_id,
    parse_evaluation_splits,
    resolve_log_level,
    resolve_seed,
)
from src.task3.utils import build_run_manifest, file_sha256, json_bytes, write_new


MISSING_ENV = Path("does-not-exist.env")
REQUIRED_MANIFEST_FIELDS = (
    "run_id",
    "phase",
    "code_version",
    "python_version",
    "config_sha256",
    "inputs",
    "outputs",
    "seed",
    "status",
    "warnings",
)


def write_contract(root: Path, *, symbols: list[str], declared: list[str]) -> tuple[Path, Path]:
    config_path = root / "default.yaml"
    config_path.write_text(
        "data:\n"
        "  symbols:\n" + "".join(f"    - \"{symbol}\"\n" for symbol in symbols) + "  intervals:\n"
        "    - \"1d\"\n"
        "  evaluation_splits:\n"
        "    train:\n      start_date: '2016-08-25'\n      end_date_exclusive: '2023-08-26'\n"
        "    valid:\n      start_date: '2023-08-26'\n      end_date_exclusive: '2025-02-26'\n"
        "    test:\n      start_date: '2025-02-26'\n      end_date_exclusive: '2026-09-26'\n"
        "targets:\n"
        "  task3:\n    type: \"regression\"\n    name: \"same_day_raw_close\"\n",
        encoding="utf-8",
    )
    symbols_path = root / "symbols.yaml"
    symbols_path.write_text(
        "symbols:\n" + "".join(f"  {symbol}:\n    market: \"SET\"\n" for symbol in declared),
        encoding="utf-8",
    )
    return config_path, symbols_path


class RunIdTests(unittest.TestCase):
    def test_run_id_uses_utc_microsecond_format(self):
        run_id = new_run_id(datetime(2026, 8, 26, 9, 30, 0, 123456, tzinfo=UTC))

        self.assertEqual(run_id, "20260826T093000123456Z")
        self.assertRegex(new_run_id(), r"^\d{8}T\d{12}Z$")

    def test_generated_run_ids_are_unique_and_sortable(self):
        first, second = new_run_id(), new_run_id()

        self.assertLessEqual(first, second)
        self.assertTrue(re.fullmatch(r"\d{8}T\d{12}Z", first))


class SeedAndLogLevelTests(unittest.TestCase):
    def test_cli_override_wins_over_environment(self):
        with mock.patch.dict("os.environ", {"TASK3_SEED": "7"}, clear=False):
            self.assertEqual(resolve_seed(99), 99)
            self.assertEqual(resolve_seed(), 7)

    def test_falls_back_to_documented_default(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(resolve_seed(), 42)
            self.assertEqual(resolve_log_level(), "INFO")

    def test_rejects_non_integer_seed(self):
        with mock.patch.dict("os.environ", {"TASK3_SEED": "not-a-number"}, clear=False):
            with self.assertRaises(ValueError):
                resolve_seed()

    def test_rejects_unknown_log_level(self):
        with self.assertRaises(ValueError):
            resolve_log_level("chatty")


class LoadConfigTests(unittest.TestCase):
    def test_reads_the_approved_repository_contract(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            config = load_task3_config(env_path=MISSING_ENV, code_version="test-version")

        self.assertEqual(set(config.symbols), {"KBANK", "ADVANC"})
        self.assertEqual(config.target["name"], "same_day_raw_close")
        self.assertEqual(config.target["type"], "regression")
        self.assertEqual(config.seed, 42)
        self.assertEqual(config.code_version, "test-version")
        self.assertEqual(config.config_sha256, file_sha256(DEFAULT_CONFIG_PATH))
        self.assertEqual(config.symbols_sha256, file_sha256(DEFAULT_SYMBOLS_PATH))
        self.assertIn("1d", config.intervals)

    def test_split_windows_are_chronological_and_contiguous(self):
        windows = parse_evaluation_splits(task3_config.load_yaml(DEFAULT_CONFIG_PATH))

        self.assertEqual(windows["train"]["end_date_exclusive"], windows["valid"]["start_date"])
        self.assertEqual(windows["valid"]["end_date_exclusive"], windows["test"]["start_date"])
        self.assertLess(windows["train"]["start_date"], windows["test"]["start_date"])

    def test_rejects_symbols_yaml_that_disagrees_with_the_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config_path, symbols_path = write_contract(
                root, symbols=["KBANK", "ADVANC"], declared=["KBANK"]
            )

            with self.assertRaises(ValueError):
                load_task3_config(
                    config_path=config_path, symbols_path=symbols_path, env_path=MISSING_ENV
                )

    def test_no_hard_coded_paths_or_seed_leak_into_a_run(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config_path, symbols_path = write_contract(
                root, symbols=["KBANK", "ADVANC"], declared=["KBANK", "ADVANC"]
            )
            config = load_task3_config(
                config_path=config_path,
                symbols_path=symbols_path,
                split_dir=root / "splits",
                output_root=root / "out",
                run_id="20260826T000000000000Z",
                seed=1234,
                env_path=MISSING_ENV,
            )

        self.assertEqual(config.seed, 1234)
        self.assertEqual(
            config.output_dir("scaffold"), root / "out" / "scaffold" / "20260826T000000000000Z"
        )
        self.assertEqual(config.paths.split_file("train"), root / "splits" / "train.parquet")


class PathsTests(unittest.TestCase):
    def test_rejects_an_unknown_split_name(self):
        paths = Paths(
            repo_root=Path("."),
            config_path=Path("configs/default.yaml"),
            symbols_path=Path("configs/symbols.yaml"),
            split_dir=Path("splits"),
            output_root=Path("out"),
        )

        with self.assertRaises(ValueError):
            paths.split_file("blind_test")


class ArgParserTests(unittest.TestCase):
    def test_exposes_every_shared_argument_with_defaults(self):
        parser = build_arg_parser("test")

        args = parser.parse_args([])
        self.assertEqual(args.config, task3_config.DEFAULT_CONFIG_PATH)
        self.assertEqual(args.symbols_config, task3_config.DEFAULT_SYMBOLS_PATH)
        self.assertEqual(args.split_dir, task3_config.DEFAULT_SPLIT_DIR)
        self.assertEqual(args.output_root, task3_config.DEFAULT_OUTPUT_ROOT)
        self.assertIsNone(args.run_id)
        self.assertIsNone(args.seed)
        self.assertIsNone(args.code_version)
        self.assertIsNone(args.log_level)


class LoggingTests(unittest.TestCase):
    def tearDown(self):
        logger = logging.getLogger(LOGGER_NAME)
        for handler in list(logger.handlers):
            logger.removeHandler(handler)

    def test_every_record_carries_the_run_id(self):
        buffer = io.StringIO()

        with contextlib.redirect_stdout(buffer):
            logger = configure_logging(run_id="20260826T093000123456Z", level="INFO")
            logger.info("workload=scaffold rows_in=%s rows_out=%s", 10, 10)

        self.assertIn("run_id=20260826T093000123456Z", buffer.getvalue())
        self.assertIn("workload=scaffold", buffer.getvalue())


class UtilsTests(unittest.TestCase):
    def test_write_new_refuses_to_overwrite_an_existing_artifact(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nested" / "run_manifest.json"
            write_new(path, json_bytes({"status": "PASS"}))

            with self.assertRaises(FileExistsError):
                write_new(path, json_bytes({"status": "FAIL"}))

            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["status"], "PASS")

    def test_manifest_carries_every_reproducibility_field(self):
        manifest = build_run_manifest(
            run_id="20260826T093000123456Z",
            phase="phase-0-scaffold",
            code_version="abc123",
            config_sha256="0" * 64,
            inputs={"configs/default.yaml": "0" * 64},
            outputs={},
            seed=42,
        )

        for field in REQUIRED_MANIFEST_FIELDS:
            self.assertIn(field, manifest)
        self.assertEqual(manifest["status"], "PASS")
        self.assertEqual(manifest["warnings"], [])

    def test_manifest_cannot_claim_pass_while_holding_warnings(self):
        with self.assertRaises(ValueError):
            build_run_manifest(
                run_id="20260826T093000123456Z",
                phase="phase-0-scaffold",
                code_version="abc123",
                config_sha256="0" * 64,
                inputs={},
                outputs={},
                seed=42,
                warnings=["split dataset missing"],
            )

    def test_manifest_rejects_an_unknown_status(self):
        with self.assertRaises(ValueError):
            build_run_manifest(
                run_id="20260826T093000123456Z",
                phase="phase-0-scaffold",
                code_version="abc123",
                config_sha256="0" * 64,
                inputs={},
                outputs={},
                seed=42,
                status="OK",
            )


class ScaffoldEntryPointTests(unittest.TestCase):
    def tearDown(self):
        logger = logging.getLogger(LOGGER_NAME)
        for handler in list(logger.handlers):
            logger.removeHandler(handler)

    def run_scaffold(self, output_root: Path, run_id: str) -> int:
        argv = [
            "src.task3.config",
            "--output-root",
            str(output_root),
            "--run-id",
            run_id,
            "--code-version",
            "test-version",
        ]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
            return task3_config.main()

    def test_writes_a_complete_run_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            output_root = Path(directory)
            run_id = "20260826T093000123456Z"

            exit_code = self.run_scaffold(output_root, run_id)

            manifest_path = output_root / "scaffold" / run_id / "run_manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(exit_code, 0)
            for field in REQUIRED_MANIFEST_FIELDS:
                self.assertIn(field, manifest)
            self.assertEqual(manifest["run_id"], run_id)
            self.assertEqual(manifest["phase"], "phase-0-scaffold")
            self.assertEqual(manifest["seed"], 42)
            self.assertIn(manifest["status"], ("PASS", "PASS_WITH_WARNINGS"))
            self.assertTrue(manifest["checks"]["shared_requirements_included"])
            self.assertTrue(manifest["checks"]["no_task3_only_dependency"])

    def test_a_replayed_run_id_cannot_overwrite_existing_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            output_root = Path(directory)
            run_id = "20260826T093000123456Z"
            self.run_scaffold(output_root, run_id)

            with self.assertRaises(FileExistsError):
                self.run_scaffold(output_root, run_id)


if __name__ == "__main__":
    unittest.main()
