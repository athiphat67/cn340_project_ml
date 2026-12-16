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
    def test_task1_retirement_migration_is_draft_and_preserves_historical_records(self):
        migration = (ROOT / "supabase/migrations/012_retire_task1.sql").read_text().lower()
        self.assertIn("draft only", migration)
        self.assertIn("check (task in ('task2', 'task3')) not valid", migration)
        self.assertIn("before insert or update on public.prediction_audit", migration)
        self.assertIn("parent_task not in ('task2', 'task3')", migration)
        self.assertIn("check (task1_label is null) not valid", migration)
        self.assertNotIn("delete from", migration)
        self.assertNotIn("truncate", migration)
        self.assertNotIn("drop table", migration)
        self.assertNotIn("daily_market_history", migration)
        self.assertNotIn("observations", migration)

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
        storage.latest_prediction("ADVANC", "task2", "intraday", issued_before=issued)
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
        self.assertEqual(lookup.call_args_list[0].kwargs["received_before"], "2026-09-28T15:50:00+07:00")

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
                                      providers={("task2", "intraday"): wrong_symbol}, dry_run=True)
        rows = [row for row in result["predictions"] if row["task"] == "task2"]
        self.assertTrue(all(row["model_version"].startswith("fallback-") for row in rows))

    def test_missing_anchor_still_records_each_slot_without_inventing_a_price(self):
        storage = MemoryPredictionStorage()
        storage.observations.clear()
        result = run_prediction_batch(storage, now=datetime(2026, 9, 28, 15, 56, tzinfo=THAI), dry_run=True)
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["rows_created"], 8)
        self.assertEqual(result["errors"], [])
        blocked = [row for row in result["predictions"] if row["status"] == "BLOCKED"]
        self.assertEqual(len(blocked), 8)
        self.assertTrue(all(row["prediction_value"] is None for row in blocked))
        self.assertTrue(all(row["prediction_source"] == "fallback" for row in blocked))
        self.assertEqual(sum(audit["fallback_used"] for audit in result["audits"]), 0)

    def test_unverified_input_is_blocked_instead_of_becoming_a_late_prediction(self):
        before = datetime(2026, 9, 28, 15, 55, tzinfo=THAI)
        late = datetime(2026, 9, 28, 16, 0, tzinfo=THAI)
        with patch("src.live_fetcher.prediction.prediction_runner.datetime", wraps=datetime) as clock:
            clock.now.side_effect = [before, before] + [late] * 40
            result = run_prediction_batch(MemoryPredictionStorage(), dry_run=True, providers={
                ("task2", "intraday"): lambda ctx: {"symbol": ctx.symbol, "label": "Up", "probability_up": 0.7},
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
        with patch.dict("os.environ", {"TASK2_BUNDLE_PATH": "", "TASK3_SOURCE_ROOT": ""}):
            providers = build_default_providers(ROOT / "tests")
        self.assertNotIn(("task1", "intraday"), providers)

    def test_runtime_packaging_includes_calendar_and_task3(self):
        docker = (ROOT / "deploy/legacy/Dockerfile").read_text()
        self.assertIn("FROM python:3.11-slim", docker)
        self.assertIn("COPY configs/set_trading_calendar.json", docker)
        self.assertIn("COPY configs/prediction_rounds.json", docker)
        self.assertIn("COPY public /app/public", docker)
        self.assertIn("COPY src/task3/deployment", docker)
        self.assertNotIn("COPY src/task1", docker)
        config = json.loads((ROOT / "vercel.json").read_text())
        exclusions = config["functions"]["api/**/*.py"]["excludeFiles"]
        self.assertNotIn("src/task3/**", exclusions)
        self.assertIn("src/task1/**", exclusions)
        self.assertIn("src/live_fetcher/model_bundles/task1/**", exclusions)
        self.assertIn("src/live_fetcher/model_bundles/task2/next_session/**", config["functions"]["api/**/*.py"]["includeFiles"])
        self.assertIn("configs/prediction_rounds.json", config["functions"]["api/**/*.py"]["includeFiles"])

    def test_vercel_python_pin_is_local_to_api_dependency_project(self):
        self.assertEqual((ROOT / ".python-version").read_text().strip(), "3.11")
        self.assertEqual((ROOT / "api/.python-version").read_text().strip(), "3.12")
        def requirements(path):
            return [line.strip() for line in (ROOT / path).read_text().splitlines()
                    if line.strip() and not line.lstrip().startswith("#")]
        api_requirements = set(requirements("api/requirements.txt"))
        self.assertEqual(api_requirements, {
            "numpy==2.4.6", "scikit-learn==1.9.0", "joblib==1.5.3", "PyYAML==6.0.3",
            "openpyxl==3.1.5",
        })
        self.assertLessEqual(api_requirements, set(requirements("requirements.txt")))

    @unittest.skipUnless(shutil.which("git"), "Git is required to check ignore rules")
    def test_vercel_allowlist_exports_only_an_importable_runtime(self):
        required = {
            "vercel.json", "requirements.txt", "api/.python-version", "api/requirements.txt",
            "api/metrics.py", "api/us_market.py", "api/rounds.py", "public/index.html",
            "public/dashboard/app.js", "public/dashboard/api.js",
            "public/dashboard/dev_fixtures.js", "public/dashboard/round_view.js", "public/dashboard/styles.css",
            "public/dashboard/symbol_identity.js",
            *(f"public/dashboard/logos/{symbol}.svg" for symbol in
              ("ADVANC", "KBANK", "BBL", "KTB", "SCB", "TRUE", "TTB")),
            "configs/set_trading_calendar.json", "configs/prediction_rounds.json",
            "configs/live_market_data.json",
            "src/live_fetcher/dashboard/us_symbols.py",
            "src/live_fetcher/model_bundles/task2/next_session/ADVANC_logreg_all_history.joblib",
            "src/live_fetcher/model_bundles/task2/next_session/KBANK_logreg_all_history.joblib",
            "src/task3/deployment/predict.py", "src/task3/deployment/v5_same_day_model.json",
            "src/task3/deployment/v53_next_day_baseline.json",
        }
        forbidden = {
            ".env", ".env.production", ".live_fetcher_secret", ".git/config",
            ".vercel/project.json", ".github/workflows/set-daily-outcomes.yml",
            "scratch/probe.py", "data/raw/private.csv", "artifacts/model.joblib",
            "outputs/predictions.json", "tests/test_dashboard.py", "unexpected.py",
            "api/.env", "api/private.pem", "api/__pycache__/health.cpython-312.pyc",
            "public/private.html", "public/dashboard/.env", "public/dashboard/private.json",
            "src/live_fetcher/test_contracts.py", "src/live_fetcher/market_data/.env",
            "src/live_fetcher/market_data/private.json",
            "src/live_fetcher/model_bundles/task1/coursework-v1/task1_bundle.joblib",
            "src/live_fetcher/model_bundles/task1/coursework-v1/manifest.json",
            "src/live_fetcher/model_bundles/task1/coursework-v1/feature_schema.json",
            "src/task1/submission/predict.py", "src/task1/submission/snapshot.py",
            "src/task1/submission/train.py", "src/task1/submission/selection.json",
            "src/task2/models.py", "src/task3/versions3/records/private.jsonl",
            "src/task3/deployment/private.json", "configs/default.yaml",
        }
        with tempfile.TemporaryDirectory(prefix="cn340-vercel-") as directory:
            root = Path(directory)
            rules_root = root / "rules"
            rules_root.mkdir()
            shutil.copyfile(ROOT / ".vercelignore", rules_root / ".gitignore")
            subprocess.run(["git", "init", "-q", str(rules_root)], check=True, capture_output=True)

            def allowed(paths, *, directories=False):
                # Use Git's ignore parser rather than approximating negation with fnmatch.
                for path in paths:
                    (rules_root / path).parent.mkdir(parents=True, exist_ok=True)
                    if directories:
                        (rules_root / path).mkdir(exist_ok=True)
                checked = subprocess.run([
                    "git", "-C", str(rules_root), "-c", "core.excludesFile=/dev/null",
                    "check-ignore", "--no-index", "-z", "--stdin",
                ], input="\0".join(paths) + "\0", capture_output=True, text=True)
                self.assertIn(checked.returncode, (0, 1), checked.stderr)
                ignored = set(checked.stdout.rstrip("\0").split("\0"))
                return set(paths) - ignored

            self.assertEqual(allowed(sorted(required | forbidden)), required)
            exported = root / "export"
            exported.mkdir()
            files = set()
            for current, directories, filenames in os.walk(ROOT, followlinks=False):
                relative = Path(current).relative_to(ROOT)
                directory_paths = {(relative / name).as_posix(): name for name in directories}
                directories[:] = [
                    directory_paths[path] for path in sorted(allowed(list(directory_paths), directories=True))
                ] if directory_paths else []
                candidates = [(relative / name).as_posix() for name in filenames]
                for name in allowed(candidates) if candidates else ():
                    source = ROOT / name
                    self.assertFalse(source.is_symlink(), f"Runtime export contains a symlink: {name}")
                    target = exported / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
                    files.add(name)
            self.assertTrue(required <= files, f"Missing runtime files: {sorted(required - files)}")
            self.assertFalse(forbidden & files)
            environment = {
                key: value for key, value in os.environ.items()
                if key != "PYTHONPATH" and not key.startswith(("TASK1_", "TASK2_", "TASK3_", "SUPABASE_", "ALPACA_"))
            }
            environment["PYTHONDONTWRITEBYTECODE"] = "1"
            completed = subprocess.run([sys.executable, "-B", "-c", """
import importlib
import json
from datetime import date
from pathlib import Path
import sys

root = Path.cwd()
for path in sorted((root / 'api').glob('*.py')):
    module = importlib.import_module('api.' + path.stem)
    assert Path(module.__file__).is_relative_to(root)
from src.live_fetcher.operations.server import Application
from src.live_fetcher.prediction.model_adapters import build_default_providers
from src.live_fetcher.prediction.prediction_schedule import load_round_policy, round_slots_for_date
from src.live_fetcher.prediction.trading_calendar import load_calendar
assert load_calendar().is_trading_day(date(2026, 10, 15))
assert len(round_slots_for_date(date(2026, 11, 9), policy=load_round_policy())) == 8
assert set(build_default_providers(root)) == {('task2','next_day'), ('task3','intraday'), ('task3','next_day')}
app = Application(object(), lambda: {}, 'fixture-only')
for path in (root / 'public').rglob('*'):
    if path.is_file():
        route = '/review' if path.name == 'index.html' else '/' + path.relative_to(root / 'public').as_posix()
        status, _, body = app.handle('GET', route, {})
        assert status == 200 and body == path.read_bytes(), route
import joblib
for path in (root / 'src/live_fetcher/model_bundles/task2/next_session').glob('*.joblib'):
    assert joblib.load(path)['metadata']['symbol'] in {'ADVANC', 'KBANK'}
deployment = importlib.import_module('src.task3.deployment.predict')
for path in (deployment.BUNDLE, deployment.BASELINE):
    assert isinstance(json.loads(path.read_text()), dict)
"""], cwd=exported, env=environment, capture_output=True, text=True)
            self.assertEqual(completed.returncode, 0, completed.stderr)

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
            rules = [line.strip() for line in (ROOT / "deploy/legacy/Dockerfile.dockerignore").read_text().splitlines()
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

            copy_instructions = [line.split() for line in (ROOT / "deploy/legacy/Dockerfile").read_text().splitlines()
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
                "from src.live_fetcher.prediction.prediction_schedule import load_round_policy, round_slots_for_date; "
                "assert Application(object(), lambda: {}, 'secret').handle('GET', '/review', {})[2] == Path('public/index.html').read_bytes(); "
                "assert Application(object(), lambda: {}, 'secret').handle('GET', '/', {})[2] == Path('public/dashboard/v2/index.html').read_bytes(); "
                "assert Application(object(), lambda: {}, 'secret').handle('GET', '/dashboard/app.js', {})[2] == Path('public/dashboard/app.js').read_bytes(); "
                "assert len(round_slots_for_date(__import__('datetime').date(2026, 11, 9), policy=load_round_policy())) == 8; "
                "assert set(build_default_providers()) == {('task2','next_day'),('task3','intraday'),('task3','next_day')}",
            ], cwd=root, capture_output=True, text=True, check=False)
            self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_local_wrapper_ignores_hosted_env_and_uses_local_target(self):
        with tempfile.TemporaryDirectory(prefix="cn340-wrapper-") as directory:
            root = Path(directory)
            (root / "scripts").mkdir()
            (root / "bin").mkdir()
            script = root / "scripts/run_live_fetcher_local.sh"
            shutil.copyfile(ROOT / "scripts/run_live_fetcher_local.sh", script)
            (root / ".env").write_text("OANOR_SET_API_KEY=fixture-only\nSUPABASE_URL=https://example.invalid\nSUPABASE_SERVICE_ROLE_KEY=fixture-only\n")
            (root / ".live_fetcher_secret").write_text("fixture-only\n")
            interpreter = root / "bin/python3.11"
            interpreter.write_text('''#!/bin/sh
if [ "$1" = "-c" ]; then
    case "$2" in *sys.version_info*) exit 0 ;; esac
fi
[ "$CN340_LOCAL_WORKBENCH" = 1 ] &&
[ "$CN340_LOCAL_SUPABASE_URL" = http://127.0.0.1:55441 ] &&
[ "$SUPABASE_URL" = http://127.0.0.1:55441 ] &&
[ -z "${SUPABASE_SERVICE_ROLE_KEY:-}" ] &&
[ -z "${CN340_LOCAL_SUPABASE_SERVICE_ROLE_KEY:-}" ] &&
[ -z "${OANOR_SET_API_KEY:-}" ]
''')
            interpreter.chmod(0o700)
            lsof = root / "bin/lsof"
            lsof.write_text("#!/bin/sh\nexit 1\n")
            lsof.chmod(0o700)
            environment = {key: value for key, value in os.environ.items()
                           if key not in {"LIVE_FETCHER_ENV_FILE", "CN340_LOCAL_SUPABASE_URL",
                               "CN340_LOCAL_WORKBENCH", "CN340_LOCAL_SUPABASE_SERVICE_ROLE_KEY",
                               "CN340_PYTHON", "OANOR_SET_API_KEY", "SUPABASE_URL",
                               "SUPABASE_SERVICE_ROLE_KEY", "PORT"}}
            environment["PATH"] = f"{root / 'bin'}:{environment.get('PATH', '')}"
            environment["CN340_PYTHON"] = str(interpreter)
            environment["PORT"] = "17860"
            result = subprocess.run(["sh", str(script)], cwd=root, env=environment, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
