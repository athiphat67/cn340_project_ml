"""Regression checks for production trust boundaries; no live writes."""

from datetime import UTC, datetime, timedelta
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from src.live_fetcher.market_data.fetch_once import fetch_once
from src.live_fetcher.prediction.model_adapters import ModelAdapterError, Task2BundleAdapter, Task3JsonAdapter, build_default_providers
from src.live_fetcher.market_data.oanor_client import OanorClient, OanorError, normalize_response
from src.live_fetcher.prediction.prediction_adapter import PredictionAdapterError, prediction_and_audit
from src.live_fetcher.prediction.prediction_runner import _numeric, run_prediction_batch
from src.live_fetcher.operations.runtime import missing_environment
from src.live_fetcher.operations.server import build_health
from src.live_fetcher.market_data.supabase_storage import SupabaseStorage
from test_live_fetcher import FakeResponse, MemoryStorage, ScriptedClient, result_at
from test_prediction_adapter import TIMING
from test_prediction_runner import MemoryPredictionStorage, THAI


ROOT = Path(__file__).resolve().parents[1]


class ProductionReadinessTests(unittest.TestCase):
    def test_daily_market_history_is_private_and_source_isolated(self):
        migration = (ROOT / "supabase/migrations/009_daily_market_history.sql").read_text()
        importer = (ROOT / "src/live_fetcher/market_data/set_daily_history.py").read_text()
        self.assertIn("primary key (source, symbol, trade_date)", migration)
        self.assertIn("alter table public.daily_market_history enable row level security", migration)
        self.assertIn("revoke all on table public.daily_market_history from public, anon, authenticated", migration)
        self.assertIn('SOURCE = "set_web_daily"', importer)
        self.assertNotIn("settrade_web", importer)
        self.assertIn('"price_basis": "as_published"', importer)
        self.assertIn("https://www.set.or.th/en/market/product/stock/quote/", importer)
        self.assertNotIn("SETSMART_API_KEY", importer)

    def test_rejects_nonfinite_and_boolean_quotes(self):
        for price, volume in ((float("nan"), 0), (float("inf"), 0), (10, float("nan")), (True, 1)):
            with self.subTest(price=price, volume=volume), self.assertRaises(OanorError):
                normalize_response({"meta": {"timestamp": "2026-09-28T10:00:00+07:00"},
                                    "data": [{"ticker": "ADVANC", "price": price, "volume": volume}]})
        self.assertIsNone(_numeric(float("inf")))

    def test_provider_cannot_supply_future_source_time(self):
        client = OanorClient("test", clock=lambda: datetime(2026, 9, 28, 3, 0, tzinfo=UTC),
                             opener=lambda *_a, **_kw: FakeResponse({
                                 "meta": {"timestamp": "2026-09-28T10:01:00+07:00"},
                                 "data": [{"ticker": "ADVANC", "price": 100, "volume": 0}]}))
        with self.assertRaises(OanorError):
            client.fetch_quotes(("ADVANC",))

    def test_runtime_accepts_service_credentials_without_retired_provider_key(self):
        with patch.dict("os.environ", {
            "SUPABASE_URL": "https://example.invalid",
            "SUPABASE_SERVICE_ROLE_KEY": "fixture-only",
            "FETCH_ENDPOINT_SECRET": "fixture-only",
        }, clear=True):
            self.assertEqual(missing_environment(), [])

    def test_all_current_bucket_minutes_are_rebuilt_without_thirty_minute_delay(self):
        storage = MemoryStorage()
        for minute in range(16):
            fetch_once(ScriptedClient([result_at(minute)]), storage)
        ends = {row["bar_end"] for row in storage.candles_5m if row["symbol"] == "ADVANC"}
        self.assertIn("2026-09-02T09:45:00+07:00", ends)

    def test_point_in_time_filters_are_sent_to_supabase(self):
        requests = []
        storage = SupabaseStorage("https://example.invalid", "test", opener=lambda request, **_kw: (
            requests.append(request) or FakeResponse(b"[]")))
        cutoff, issued = "2026-09-28T15:45:00+07:00", "2026-09-28T15:55:00+07:00"
        storage.latest_observation("ADVANC", cutoff_at=cutoff, received_before=issued)
        storage.latest_prediction("ADVANC", "task1", "intraday", issued_before=issued)
        storage.outcome_rows("ADVANC", before_date="2026-09-28", retrieved_before=issued)
        storage.candle_rows("ADVANC", "1m", trade_date="2026-09-28", received_before=issued)
        queries = [parse_qs(urlparse(request.full_url).query) for request in requests]
        self.assertEqual(queries[0]["observation_time"], ["lte.2026-09-28T15:44:00+07:00"])
        self.assertEqual(queries[0]["source_data_time"], [f"lte.{cutoff}"])
        self.assertEqual(queries[0]["received_time"], [f"lte.{issued}"])
        self.assertEqual(queries[1]["issued_at"], [f"lt.{issued}"])
        self.assertEqual(queries[2]["trade_date"], ["lt.2026-09-28"])
        self.assertEqual(queries[3]["received_time"], [f"lte.{issued}"])
        self.assertTrue(all(query["source"] == ["eq.oanor_set"] for query in queries))

    def test_future_cutoff_is_not_claimed_as_current_prediction(self):
        with self.assertRaises(PredictionAdapterError):
            prediction_and_audit("task3", "intraday", {"symbol": "ADVANC", "predicted_close": 100},
                                 **dict(TIMING, feature_cutoff_at="2026-09-28T15:59:00+07:00"))

    def test_runner_freezes_receipt_availability_at_feature_cutoff(self):
        storage = MemoryPredictionStorage()
        with patch.object(storage, "latest_observation", wraps=storage.latest_observation) as lookup:
            run_prediction_batch(storage, now=datetime(2026, 9, 28, 15, 56, tzinfo=THAI), dry_run=True)
        self.assertEqual(lookup.call_args_list[0].kwargs["received_before"], "2026-09-28T15:45:00+07:00")

    def test_task3_does_not_spoof_asof_or_require_unused_next_day_features(self):
        context = SimpleNamespace(symbol="ADVANC", horizon="next_day", features={},
                                  origin_trade_date="2026-09-28", issued_at="2026-09-28T15:55:00+07:00",
                                  feature_cutoff_at="2026-09-28T15:59:00+07:00", latest_price=100,
                                  last_bar_end="2026-09-28T15:40:00+07:00",
                                  calendar_dates=("2026-09-28", "2026-09-29"))
        with self.assertRaisesRegex(ModelAdapterError, "do not establish a complete"):
            Task3JsonAdapter(ROOT).predict(context)
        context.last_bar_complete = True
        with self.assertRaisesRegex(ModelAdapterError, "availability check failed"):
            Task3JsonAdapter(ROOT).predict(context)
        context.issued_at = "2026-09-28T15:59:10+07:00"
        context.last_bar_end = "2026-09-28T15:59:00+07:00"
        self.assertEqual(Task3JsonAdapter(ROOT).predict(context)["predicted_close"], 100)

    def test_output_cannot_swap_symbols(self):
        def wrong_symbol(context):
            return {"symbol": "KBANK" if context.symbol == "ADVANC" else "ADVANC",
                    "predicted_label": "Odd", "probability_odd": 0.9}
        result = run_prediction_batch(MemoryPredictionStorage(), now=datetime(2026, 9, 28, 15, 56, tzinfo=THAI),
                                      providers={("task1", "intraday"): wrong_symbol}, dry_run=True)
        rows = [row for row in result["predictions"] if row["task"] == "task1"]
        self.assertTrue(all(row["model_version"].startswith("fallback-") for row in rows))

    def test_missing_anchor_still_records_each_slot_without_inventing_a_price(self):
        storage = MemoryPredictionStorage()
        storage.observations.clear()
        result = run_prediction_batch(storage, now=datetime(2026, 9, 28, 15, 56, tzinfo=THAI), dry_run=True)
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["rows_created"], 12)
        self.assertEqual(result["errors"], [])
        blocked = [row for row in result["predictions"] if row["status"] == "BLOCKED"]
        self.assertEqual(len(blocked), 12)
        self.assertTrue(all(row["prediction_value"] is None for row in blocked))
        self.assertTrue(all(row["prediction_source"] == "fallback" for row in blocked))
        self.assertEqual(sum(audit["fallback_used"] for audit in result["audits"]), 0)

    def test_unverified_input_is_blocked_instead_of_becoming_a_late_prediction(self):
        before = datetime(2026, 9, 28, 15, 55, tzinfo=THAI)
        late = datetime(2026, 9, 28, 16, 0, tzinfo=THAI)
        with patch("src.live_fetcher.prediction.prediction_runner.datetime", wraps=datetime) as clock:
            clock.now.side_effect = [before, before] + [late] * 40
            result = run_prediction_batch(MemoryPredictionStorage(), dry_run=True, providers={
                ("task1", "intraday"): lambda ctx: {"symbol": ctx.symbol, "predicted_label": "Odd", "probability_odd": 0.7},
            })
        self.assertEqual(result["predictions"][0]["status"], "BLOCKED")
        self.assertFalse(result["audits"][0]["deadline_met"])

    def test_fresh_poll_does_not_hide_stale_source(self):
        storage = MemoryStorage()
        now = datetime(2026, 9, 28, 10, 30, tzinfo=THAI)
        storage.observations.append({"symbol": "ADVANC", "status": "OK", "request_time": now.isoformat(),
                                     "received_time": now.isoformat(), "source_data_time": (now-timedelta(hours=1)).isoformat()})
        self.assertEqual(build_health(storage, now=now)["symbols"]["ADVANC"]["status"], "STALE")

    def test_empty_path_variables_do_not_turn_directories_into_bundles(self):
        with patch.dict("os.environ", {"TASK1_BUNDLE_PATH": "", "TASK1_SOURCE_ROOT": "", "TASK3_SOURCE_ROOT": ""}):
            providers = build_default_providers(ROOT / "tests")
        self.assertNotIn(("task1", "intraday"), providers)

    def test_runtime_packaging_includes_calendar_and_task3(self):
        docker = (ROOT / "Dockerfile").read_text()
        self.assertIn("FROM python:3.11-slim", docker)
        self.assertIn("COPY configs/set_trading_calendar.json", docker)
        self.assertIn("COPY public /app/public", docker)
        self.assertIn("COPY src/task3/deployment", docker)
        config = json.loads((ROOT / "vercel.json").read_text())
        exclusions = config["functions"]["api/**/*.py"]["excludeFiles"]
        self.assertNotIn("src/task3/**", exclusions)

    def test_vercel_python_pin_is_local_to_api_dependency_project(self):
        self.assertEqual((ROOT / ".python-version").read_text().strip(), "3.11")
        self.assertEqual((ROOT / "api/.python-version").read_text().strip(), "3.12")
        def requirements(path):
            return [line.strip() for line in (ROOT / path).read_text().splitlines()
                    if line.strip() and not line.lstrip().startswith("#")]
        self.assertEqual(requirements("api/requirements.txt"), requirements("requirements.txt"))

    def test_task2_checks_bundle_symbol_and_horizon_before_scoring(self):
        context = SimpleNamespace(symbol="ADVANC", horizon="intraday", features={"r1": 0.1})
        for metadata in ({"symbol": "KBANK"}, {"symbol": "ADVANC", "target": "next_session_close_gt_current_session_close"}):
            with patch.dict("sys.modules", {
                "joblib": SimpleNamespace(load=lambda _path: {"metadata": metadata}),
                "numpy": SimpleNamespace(),
            }), self.assertRaisesRegex(ModelAdapterError, "differs from requested slot"):
                Task2BundleAdapter(Path("test.joblib")).predict(context)

    def test_dockerignore_copy_sources_form_an_importable_runtime(self):
        with tempfile.TemporaryDirectory(prefix="cn340-package-") as directory:
            root = Path(directory)
            rules = [line.strip() for line in (ROOT / ".dockerignore").read_text().splitlines()
                     if line.strip() and not line.lstrip().startswith("#")]

            def ignored(path: Path) -> bool:
                value = path.as_posix().lstrip("./")
                result = False
                for rule in rules:
                    include = rule.startswith("!")
                    pattern = (rule[1:] if include else rule).strip().rstrip("/")
                    if fnmatchcase(value, pattern):
                        result = not include
                return result

            def included(path: Path) -> bool:
                return not any(ignored(parent) for parent in (*reversed(path.parents), path)
                               if parent != Path("."))

            copy_instructions = [line.split() for line in (ROOT / "Dockerfile").read_text().splitlines()
                                 if line.lstrip().startswith("COPY ")]
            self.assertTrue(copy_instructions)
            for instruction in copy_instructions:
                sources, destination = instruction[1:-1], instruction[-1]
                for source_name in sources:
                    source = ROOT / source_name
                    relative_source = Path(source_name)
                    self.assertTrue(source.exists(), source_name)
                    self.assertTrue(included(relative_source), f"Docker COPY source is ignored: {source_name}")
                    target = root / destination.removeprefix("/app/")
                    if source.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                        copied_files = 0
                        for file in source.rglob("*"):
                            relative_file = file.relative_to(ROOT)
                            if file.is_file() and included(relative_file):
                                packaged = root / destination.removeprefix("/app/") / file.relative_to(source)
                                packaged.parent.mkdir(parents=True, exist_ok=True)
                                shutil.copyfile(file, packaged)
                                copied_files += 1
                        self.assertGreater(copied_files, 0, f"Docker COPY source has no included files: {source_name}")
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(source, target)

            self.assertTrue((root / "requirements.txt").is_file())
            self.assertTrue((root / "public/index.html").is_file())
            self.assertTrue((root / "public/dashboard/styles.css").is_file())
            self.assertTrue((root / "public/dashboard/app.js").is_file())
            completed = subprocess.run([
                sys.executable, "-S", "-c",
                "from pathlib import Path; from src.live_fetcher.operations.server import Application; "
                "from src.live_fetcher.prediction.model_adapters import build_default_providers; "
                "assert Application(object(), lambda: {}, 'secret').handle('GET', '/', {})[2] == Path('public/index.html').read_bytes(); "
                "assert Application(object(), lambda: {}, 'secret').handle('GET', '/dashboard/app.js', {})[2] == Path('public/dashboard/app.js').read_bytes(); "
                "assert set(build_default_providers()) == {('task1','intraday'),('task2','next_day'),('task3','intraday'),('task3','next_day')}",
            ], cwd=root, capture_output=True, text=True, check=False)
            self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_local_wrapper_loads_existing_env_when_env_local_is_absent(self):
        with tempfile.TemporaryDirectory(prefix="cn340-wrapper-") as directory:
            root = Path(directory)
            (root / "scripts").mkdir()
            (root / "bin").mkdir()
            script = root / "scripts/run_live_fetcher_local.sh"
            shutil.copyfile(ROOT / "scripts/run_live_fetcher_local.sh", script)
            (root / ".env").write_text("OANOR_SET_API_KEY=fixture-only\nSUPABASE_URL=https://example.invalid\nSUPABASE_SERVICE_ROLE_KEY=fixture-only\n")
            (root / ".live_fetcher_secret").write_text("fixture-only\n")
            interpreter = root / "bin/python3.11"
            interpreter.write_text('#!/bin/sh\n[ "$OANOR_SET_API_KEY" = fixture-only ] && [ "$SUPABASE_URL" = https://example.invalid ] && [ "$SUPABASE_SERVICE_ROLE_KEY" = fixture-only ]\n')
            interpreter.chmod(0o700)
            environment = {key: value for key, value in os.environ.items()
                           if key not in {"LIVE_FETCHER_ENV_FILE", "OANOR_SET_API_KEY", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"}}
            environment["PATH"] = f"{root / 'bin'}:{environment.get('PATH', '')}"
            result = subprocess.run(["sh", str(script)], cwd=root, env=environment, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
