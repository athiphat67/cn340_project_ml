from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from src.live_fetcher.operations.collect_settrade import THAI, main, next_collection_window, run_continuous, run_session
from src.live_fetcher.prediction.trading_calendar import CalendarUnavailable, SetTradingCalendar


class CollectorWorkerTests(unittest.TestCase):
    def setUp(self):
        self.source = type("Source", (), {"source_id": "settrade_web"})()
        self.storage = object()
        self.calendar = SetTradingCalendar("SET", "Asia/Bangkok", "test", {2026: frozenset()})

    def test_worker_stops_session_after_block_without_fallback(self):
        calls = []

        def fetch(source, storage, *, clock):
            calls.append((source.source_id, storage))
            return {"status": "error", "batch_id": "batch", "symbols": {},
                    "recovery": {"error_category": "blocked"}}

        now = datetime(2026, 9, 29, 2, 30, tzinfo=UTC)
        result = run_session("morning", self.source, self.storage, calendar=self.calendar,
                             clock=lambda: now, sleep=lambda _seconds: None, fetch=fetch)
        self.assertEqual(result["status"], "stopped_on_source_error")
        self.assertEqual(result["error_category"], "blocked")
        self.assertEqual(calls, [("settrade_web", self.storage)])

    def test_worker_stops_after_partial_batch_latches_block(self):
        self.source.circuit_reason = "blocked"
        self.source.last_symbol_errors = {"KBANK": {"category": "blocked", "message": "HTTP 429"}}
        calls = []

        def fetch(source, _storage, *, clock):
            calls.append(source.source_id)
            return {"status": "partial", "symbols": {"ADVANC": {"status": "OK"}, "KBANK": {"status": "NO_DATA"}},
                    "recovery": {}}

        now = datetime(2026, 9, 29, 2, 30, tzinfo=UTC)
        result = run_session("morning", self.source, self.storage, calendar=self.calendar,
                             clock=lambda: now, sleep=lambda _seconds: None, fetch=fetch)
        self.assertEqual(result["status"], "stopped_on_source_error")
        self.assertEqual(result["error_category"], "blocked")
        self.assertEqual(calls, ["settrade_web"])

    def test_worker_skips_non_trading_day_without_fetching(self):
        calls = []
        holiday = SetTradingCalendar("SET", "Asia/Bangkok", "test", {2026: frozenset({date(2026, 9, 29)})})
        now = datetime(2026, 9, 29, 2, 30, tzinfo=UTC)
        result = run_session("morning", self.source, self.storage, calendar=holiday,
                             clock=lambda: now, fetch=lambda *_args, **_kwargs: calls.append(True))
        self.assertEqual(result["status"], "market_closed")
        self.assertEqual(calls, [])

    def test_worker_collects_each_minute_and_emits_persisted_cycle_counts(self):
        now = datetime(2026, 9, 29, 5, 28, tzinfo=UTC)  # two minutes before morning close
        calls, events, finalized = [], [], []

        def sleep(seconds):
            nonlocal now
            now += timedelta(seconds=seconds)

        def fetch(_source, _storage, *, clock):
            calls.append(clock())
            return {"status": "ok", "symbols": {"ADVANC": {"status": "OK"}}, "candles_upserted": 2}

        def finalize(storage, source_id, start, end):
            finalized.append((storage, source_id, start, end))
            return {"5m": 1, "10m": 1, "30m": 0}

        result = run_session("morning", self.source, self.storage, calendar=self.calendar,
                             clock=lambda: now, sleep=sleep, fetch=fetch, finalize=finalize,
                             on_event=events.append)
        self.assertEqual(result["cycles"], 2)
        self.assertEqual((calls[1] - calls[0]).total_seconds(), 60)
        self.assertEqual([event["symbols_ok"] for event in events], [1, 1])
        self.assertEqual(result["candles_finalized"], {"5m": 1, "10m": 1, "30m": 0})
        self.assertEqual(finalized, [(self.storage, "settrade_web",
                                      datetime(2026, 9, 29, 9, 30, tzinfo=THAI),
                                      datetime(2026, 9, 29, 12, 30, tzinfo=THAI))])

    def test_next_window_respects_session_edges_weekends_and_holidays(self):
        calendar = SetTradingCalendar("SET", "Asia/Bangkok", "test", {
            2026: frozenset({date(2026, 10, 19)}),
        })
        cases = (
            ("2026-10-16T08:00:00", "morning", "2026-10-16T09:30:00+07:00"),
            ("2026-10-16T10:00:00", "morning", "2026-10-16T09:30:00+07:00"),
            ("2026-10-16T12:30:00", "afternoon", "2026-10-16T13:30:00+07:00"),
            ("2026-10-16T16:40:00", "morning", "2026-10-20T09:30:00+07:00"),
            ("2026-10-17T10:00:00", "morning", "2026-10-20T09:30:00+07:00"),
        )
        for now, expected_session, expected_start in cases:
            with self.subTest(now=now):
                session, start, end = next_collection_window(datetime.fromisoformat(now).replace(tzinfo=THAI), calendar)
                self.assertEqual(session, expected_session)
                self.assertEqual(start.isoformat(), expected_start)
                self.assertGreater(end, start)

    def test_next_window_fails_closed_when_next_year_is_not_reviewed(self):
        with self.assertRaises(CalendarUnavailable):
            next_collection_window(datetime(2026, 12, 31, 17, tzinfo=THAI), self.calendar)

    def test_continuous_waits_with_browser_closed_and_stops_after_block(self):
        now = datetime(2026, 10, 16, 8, tzinfo=THAI)
        events = []

        def sleep(seconds):
            nonlocal now
            events.append(("sleep", seconds))
            now += timedelta(seconds=seconds)

        @contextmanager
        def source_factory():
            events.append(("open", now.isoformat()))
            try:
                yield self.source
            finally:
                events.append(("close", now.isoformat()))

        def run(session, source, storage, **kwargs):
            nonlocal now
            self.assertIs(storage, self.storage)
            self.assertIs(source, self.source)
            events.append(("run", session))
            if session == "morning":
                now = datetime(2026, 10, 16, 12, 30, tzinfo=THAI)
                return {"status": "completed_window", "session": session}
            return {"status": "stopped_on_source_error", "session": session, "error_category": "blocked"}

        result = run_continuous(self.storage, calendar=self.calendar, source_factory=source_factory,
                                clock=lambda: now, sleep=sleep, run=run)
        self.assertEqual(result["status"], "stopped_on_source_error")
        self.assertEqual([event[0] for event in events],
                         ["sleep", "open", "run", "close", "sleep", "open", "run", "close"])
        self.assertEqual([event[1] for event in events if event[0] == "sleep"], [5400, 3600])

    def test_continuous_rechecks_session_after_host_resumes_late(self):
        now = datetime(2026, 10, 16, 8, tzinfo=THAI)
        sessions = []

        def sleep(_seconds):
            nonlocal now
            now = datetime(2026, 10, 16, 14, tzinfo=THAI)

        @contextmanager
        def source_factory():
            yield self.source

        def run(session, *_args, **_kwargs):
            sessions.append(session)
            return {"status": "error", "session": session}

        result = run_continuous(self.storage, calendar=self.calendar, source_factory=source_factory,
                                clock=lambda: now, sleep=sleep, run=run)
        self.assertEqual(sessions, ["afternoon"])
        self.assertEqual(result["status"], "error")

    def test_cli_permanent_failures_use_non_restart_exit_code(self):
        for result in ({"status": "stopped_on_source_error", "error_category": "blocked"},
                       CalendarUnavailable("fixture")):
            with self.subTest(result=result), patch("sys.argv", ["collector", "--continuous"]), patch.dict(
                "os.environ", {"SUPABASE_URL": "https://example.invalid", "SUPABASE_SERVICE_ROLE_KEY": "fixture"},
                clear=True,
            ), patch("src.live_fetcher.operations.collect_settrade.run_continuous") as run:
                if isinstance(result, Exception):
                    run.side_effect = result
                else:
                    run.return_value = result
                with self.assertRaises(SystemExit) as error:
                    main()
                self.assertEqual(error.exception.code, 78)
        with patch("sys.argv", ["collector", "--continuous"]), patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(SystemExit) as error:
                main()
            self.assertEqual(error.exception.code, 78)

    def test_cli_runtime_failure_remains_retryable(self):
        with patch("sys.argv", ["collector", "--continuous"]), patch.dict(
            "os.environ", {"SUPABASE_URL": "https://example.invalid", "SUPABASE_SERVICE_ROLE_KEY": "fixture"},
            clear=True,
        ), patch("src.live_fetcher.operations.collect_settrade.run_continuous", return_value={"status": "error"}):
            with self.assertRaises(SystemExit) as error:
                main()
            self.assertEqual(error.exception.code, 1)

    def test_cli_single_session_entrypoint_stays_compatible(self):
        with patch("sys.argv", ["collector", "--session", "morning"]), patch.dict(
            "os.environ", {"SUPABASE_URL": "https://example.invalid", "SUPABASE_SERVICE_ROLE_KEY": "fixture"},
            clear=True,
        ), patch("src.live_fetcher.operations.collect_settrade.SettradeBrowserAdapter"), patch(
            "src.live_fetcher.operations.collect_settrade.run_session", return_value={"status": "completed_window"},
        ) as run:
            main()
            self.assertEqual(run.call_args.args[0], "morning")

    def test_collector_packaging_imports_without_models_or_shared_dependencies(self):
        root = Path(__file__).resolve().parents[2]
        dockerfile = (root / "deploy/legacy/Dockerfile.collector").read_text()
        self.assertNotIn("src/task", dockerfile)
        self.assertIn("USER collector", dockerfile)
        self.assertIn('"hybrid", "--apply"', dockerfile)
        self.assertTrue((root / "deploy/legacy/Dockerfile.collector.dockerignore").is_file())
        service = (root / "deploy/systemd/cn340-settrade.service").read_text()
        self.assertIn("RestartPreventExitStatus=78", service)
        self.assertNotIn("--restart", service)
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            # Exercise the actual Docker COPY list in an isolated stdlib-only interpreter.
            for line in dockerfile.splitlines():
                if not line.startswith("COPY "):
                    continue
                *sources, destination = line.split()[1:]
                dest = target / destination.removeprefix("/app/")
                for source in sources:
                    origin = root / source
                    if origin.is_dir():
                        shutil.copytree(origin, dest, ignore=shutil.ignore_patterns("__pycache__"))
                    else:
                        output = dest / origin.name if destination.endswith("/") else dest
                        output.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(origin, output)
            result = subprocess.run([sys.executable, "-S", "-m", "src.live_fetcher.operations.collect_settrade", "--help"],
                                    cwd=target, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("--continuous", result.stdout)
            host_result = subprocess.run([sys.executable, "-S", "-m", "src.live_fetcher.operations.collector_host", "--help"],
                                         cwd=target, capture_output=True, text=True)
            self.assertEqual(host_result.returncode, 0, host_result.stderr)
            self.assertIn("--check", host_result.stdout)
            hybrid_result = subprocess.run([sys.executable, "-S", "-m", "src.live_fetcher.operations.collect_market", "--help"],
                                           cwd=target, capture_output=True, text=True)
            self.assertEqual(hybrid_result.returncode, 0, hybrid_result.stderr)
            self.assertIn("--once", hybrid_result.stdout)


if __name__ == "__main__":
    unittest.main()
