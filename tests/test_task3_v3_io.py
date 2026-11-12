"""T1 unit tests for Task 3 v3 module M1 — Contract & Load.

Covered by core_structure.md section 9 (row ``test_task3_v3_io.py``): the hash
assertion when I1-I5 are loaded, the trading-day/session calendar, the registry
readers and the atomic writer. Protocol references: 3.1, 3.2, 3.6, 3.10, 12.3.

Run with ``python -m pytest tests/test_task3_v3_io.py``.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date, datetime, time, timezone
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from src.task3.versions3.pipeline import contracts, paths, schemas
from src.task3.versions3.pipeline.config import load_frozen_config
from src.task3.versions3.pipeline.errors import ArtifactExistsError, ContractError, SchemaError
from src.task3.versions3.pipeline.evaluate import folds
from src.task3.versions3.pipeline import seal
from src.task3.versions3.pipeline.io import calendar as trading_calendar
from src.task3.versions3.pipeline.io import loaders, registries, writers

BANGKOK = "Asia/Bangkok"
REPO = paths.repo_root()
COMMITTED_CONFIG = REPO / "src/task3/versions3/configs/frozen_task3_v3.yaml"
COMMITTED_REGISTRY = REPO / "src/task3/versions3/registries/split_registry.json"

# Fixture days sit inside S1_GOLD_DEV (2021-01-04 .. 2025-08-25) so the builder
# has a real split to place them in.
NORMAL_DAYS = [date(2021, 1, 4), date(2021, 1, 5), date(2021, 1, 6), date(2021, 1, 7)]
NO_LABEL_DAY = date(2021, 1, 8)  # E1
LATE_ONLY_DAY = date(2021, 1, 11)  # E2 — every core bar ends after the cutoff
ALL_DAYS = [*NORMAL_DAYS, NO_LABEL_DAY, LATE_ONLY_DAY]

#: The published schedule the fixture universe trades under. Both regimes close
#: 16:30, so c_t is 15:59 everywhere — exactly the committed registry.
SCHEDULE = trading_calendar.regime_schedule(A="16:30:00", B="16:30:00")
#: Every fixture day is pre-seal, so this is the bound the loaders require.
PRE_SEAL = seal.SEAL_BOUNDARY


def _stamp(day: date, hour: int, minute: int) -> pd.Timestamp:
    return pd.Timestamp(
        year=day.year, month=day.month, day=day.day, hour=hour, minute=minute, tz=BANGKOK
    )


def _bar(day: date, symbol: str, open_h: int, open_m: int, session: str, price: float) -> dict:
    start = _stamp(day, open_h, open_m)
    return {
        "symbol": symbol,
        "trade_date": day,
        "timestamp": start,
        "bar_end": start + pd.Timedelta(minutes=10),
        "session": session,
        "open": price,
        "high": price + 0.25,
        "low": price - 0.25,
        "close": price,
        # provenance columns the loader must not hand to the pipeline (03a 5.13)
        "volume": 1000.0,
        "raw_sha256": "deadbeef",
    }


def _bar_frame(symbol: str) -> pd.DataFrame:
    rows: list[dict] = []
    for index, day in enumerate(ALL_DAYS):
        price = 100.0 + index
        if day == LATE_ONLY_DAY:
            rows.append(_bar(day, symbol, 16, 20, "afternoon", price))
        else:
            rows.append(_bar(day, symbol, 10, 0, "morning", price))
            rows.append(_bar(day, symbol, 13, 50, "intermission", price))
            rows.append(_bar(day, symbol, 15, 40, "afternoon", price))
            rows.append(_bar(day, symbol, 16, 20, "afternoon", price))
        rows.append(_bar(day, symbol, 16, 30, "closing_label", price + 0.5))
    return pd.DataFrame(rows)


def _label_frame(symbol: str) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "symbol": symbol,
                "trade_date": day,
                "source": "setsmart_eod",
                "close": 100.5 + index,
            }
            for index, day in enumerate(ALL_DAYS)
            if day != NO_LABEL_DAY
        ]
    )


class FixtureTestCase(unittest.TestCase):
    """A tiny but complete I1-I7 universe pinned by a real config file."""

    symbol = "KBANK"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

        data = self.root / "data"
        data.mkdir(parents=True)
        self.bars_path = data / "bars_kbank.parquet"
        pq.write_table(pa.Table.from_pandas(_bar_frame(self.symbol), preserve_index=False), self.bars_path)
        self.advanc_path = data / "bars_advanc.parquet"
        pq.write_table(
            pa.Table.from_pandas(_bar_frame("ADVANC"), preserve_index=False), self.advanc_path
        )
        self.bbl_path = data / "bars_bbl.parquet"
        self.ktb_path = data / "bars_ktb.parquet"
        pq.write_table(pa.Table.from_pandas(_bar_frame("BBL"), preserve_index=False), self.bbl_path)
        pq.write_table(pa.Table.from_pandas(_bar_frame("KTB"), preserve_index=False), self.ktb_path)
        self.labels_path = data / "labels.parquet"
        pq.write_table(
            pa.Table.from_pandas(_label_frame(self.symbol), preserve_index=False), self.labels_path
        )
        self.holidays_path = data / "holidays.csv"
        self.holidays_path.write_text("date\n2022-01-03\n", encoding="utf-8")
        self.ledger_path = data / "ca_ledger.json"
        self.ledger_path.write_text(json.dumps({"events": []}) + "\n", encoding="utf-8")

        self.config_path = self.write_config()
        self.config = load_frozen_config(self.config_path)

    def write_config(self, **overrides: str) -> Path:
        digests = {
            "I1": contracts.sha256_file(self.advanc_path),
            "I2": contracts.sha256_file(self.bars_path),
            "I3": contracts.sha256_file(self.labels_path),
            "I4": contracts.sha256_file(self.ledger_path),
            "I5": contracts.sha256_file(self.holidays_path),
            "I6": contracts.sha256_file(self.bbl_path),
            "I7": contracts.sha256_file(self.ktb_path),
        }
        digests.update(overrides)
        payload = {
            "protocol_version": "task3-v3",
            "python": "3.11",
            "registries": {
                "split": {"path": "registries/split_registry.json", "sha256": "NOT_CREATED"},
                "fold": {"path": "registries/split_registry.json", "sha256": "DEFINED_NOT_BUILT"},
                "feature": {
                    "path": "src/task3/versions3/docs/feature_registry.yaml",
                    "sha256": "DEFINED_NOT_BUILT",
                },
                "session_schedule": {
                    "path": "src/task3/versions3/registries/session_schedule_registry.json",
                    "sha256": "DEFINED_NOT_BUILT",
                },
            },
            "inputs": {
                "I1": {"path": "data/bars_advanc.parquet", "sha256": digests["I1"]},
                "I2": {"path": "data/bars_kbank.parquet", "sha256": digests["I2"]},
                "I3": {"path": "data/labels.parquet", "sha256": digests["I3"]},
                "I4": {"path": "data/ca_ledger.json", "sha256": digests["I4"]},
                "I5": {"path": "data/holidays.csv", "sha256": digests["I5"]},
                "I6": {"path": "data/bars_bbl.parquet", "sha256": digests["I6"]},
                "I7": {"path": "data/bars_ktb.parquet", "sha256": digests["I7"]},
            },
            "runtime": {"tz": "Asia/Bangkok", "n_jobs": 1, "dtype": "float64"},
            "seeds": {"base_seed": 3403},
            "symbols": ["KBANK"],
        }
        path = self.root / "frozen.yaml"
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return path


class LoadersTest(FixtureTestCase):
    def test_bars_load_as_a_validated_bar_frame(self) -> None:
        frame = loaders.load_bars(self.config, self.symbol, root=self.root, max_trade_date=PRE_SEAL)
        schemas.BAR_FRAME.validate(frame)
        self.assertEqual(frame["trade_date"].nunique(), len(ALL_DAYS))

    def test_loader_hands_over_only_the_allowed_columns(self) -> None:
        frame = loaders.load_bars(self.config, self.symbol, root=self.root, max_trade_date=PRE_SEAL)
        self.assertEqual(tuple(frame.columns), loaders.BAR_COLUMNS)
        for banned in ("volume", "raw_sha256"):
            self.assertNotIn(banned, frame.columns)

    def test_bars_are_sorted_by_bar_end_within_the_day(self) -> None:
        frame = loaders.load_bars(self.config, self.symbol, root=self.root, max_trade_date=PRE_SEAL)
        self.assertTrue(frame["bar_end"].is_monotonic_increasing)

    def test_changed_input_stops_the_load(self) -> None:
        self.bars_path.write_bytes(self.bars_path.read_bytes() + b"\x00")
        with self.assertRaises(ContractError) as caught:
            loaders.load_bars(self.config, self.symbol, root=self.root, max_trade_date=PRE_SEAL)
        self.assertEqual(caught.exception.first_bad_key, "input:I2")

    def test_missing_input_stops_the_load(self) -> None:
        self.labels_path.unlink()
        with self.assertRaises(ContractError) as caught:
            loaders.load_labels(self.config, root=self.root, max_trade_date=PRE_SEAL)
        self.assertEqual(caught.exception.actual, "MISSING")

    def test_seal_guard_truncates_at_the_requested_date(self) -> None:
        frame = loaders.load_bars(
            self.config, self.symbol, root=self.root, max_trade_date=NORMAL_DAYS[1]
        )
        self.assertEqual(frame["trade_date"].max(), NORMAL_DAYS[1])

    def test_trading_dates_reads_only_the_date_column(self) -> None:
        days = loaders.trading_dates(self.config, self.symbol, root=self.root)
        self.assertEqual(days, tuple(ALL_DAYS))

    def test_label_dates_report_coverage_per_symbol(self) -> None:
        coverage = loaders.label_dates(self.config, root=self.root)
        self.assertNotIn(NO_LABEL_DAY, coverage[self.symbol])
        self.assertEqual(len(coverage[self.symbol]), len(ALL_DAYS) - 1)

    def test_symbol_outside_the_input_register_is_rejected(self) -> None:
        with self.assertRaises(ContractError) as caught:
            loaders.load_bars(self.config, "SCB", root=self.root, max_trade_date=PRE_SEAL)
        self.assertEqual(caught.exception.first_bad_key, "SCB")

    def test_holidays_and_ledger_load(self) -> None:
        self.assertEqual(loaders.load_holidays(self.config, root=self.root), (date(2022, 1, 3),))
        ledger = loaders.load_ca_ledger(
            self.config, root=self.root, max_event_date=PRE_SEAL
        )
        self.assertEqual(ledger["events"], [])
        self.assertEqual(ledger["event_visibility"]["n_events_withheld"], 0)

    def test_every_row_level_loader_refuses_an_unbounded_read(self) -> None:
        for reader in (
            lambda: loaders.load_bars(self.config, self.symbol, root=self.root),
            lambda: loaders.load_labels(self.config, root=self.root),
            lambda: loaders.load_ca_ledger(self.config, root=self.root),
        ):
            with self.assertRaises(ContractError) as caught:
                reader()
            self.assertEqual(caught.exception.actual, "None")

    def test_a_bare_bound_may_not_cross_the_seal(self) -> None:
        with self.assertRaises(ContractError) as caught:
            loaders.load_bars(
                self.config,
                self.symbol,
                root=self.root,
                max_trade_date=date(2026, 1, 5),
            )
        self.assertEqual(caught.exception.gate_id, "T10-G0_SEAL")

    def test_opening_the_seal_needs_a_written_reason_and_approver(self) -> None:
        with self.assertRaises(ContractError):
            seal.sealed_read("", approved_by="owner")
        with self.assertRaises(ContractError):
            seal.sealed_read("confirm-predict", approved_by="   ")
        token = seal.sealed_read("confirm-predict", approved_by="owner")
        self.assertEqual(
            seal.resolve_bound(None, token, reader="load_bars"),
            (seal.SEAL_END, seal.ACCESS_SEALED),
        )

    def test_verify_inputs_covers_every_pinned_file(self) -> None:
        verified = loaders.verify_inputs(self.config, root=self.root)
        self.assertEqual(len(verified), 7)


class CalendarTest(unittest.TestCase):
    def day_bars(self, day: date = NORMAL_DAYS[0]) -> pd.DataFrame:
        frame = _bar_frame("KBANK")
        return frame.loc[frame["trade_date"] == day]

    def test_observed_close_ignores_the_answer_and_the_intermission_bar(self) -> None:
        close = trading_calendar.observed_session_close(self.day_bars())
        self.assertEqual(close, _stamp(NORMAL_DAYS[0], 16, 30))

    def test_observed_close_is_nat_without_a_core_session_bar(self) -> None:
        frame = self.day_bars()
        only_label = frame.loc[frame["session"] == "closing_label"]
        self.assertTrue(pd.isna(trading_calendar.observed_session_close(only_label)))

    def test_normal_day_cutoff_is_the_wall_clock(self) -> None:
        cutoff = trading_calendar.cutoff_for(NORMAL_DAYS[0], SCHEDULE)
        self.assertEqual(cutoff, _stamp(NORMAL_DAYS[0], 15, 59))
        self.assertFalse(SCHEDULE.is_scheduled_short(NORMAL_DAYS[0]))

    def test_cutoff_does_not_move_when_the_day_happens_to_end_early(self) -> None:
        """The leak counterexample: 2025-03-28 really ended at 14:10.

        The old rule read that from the bars and pulled ``c_t`` back to 14:00 —
        a value that could not be known at 14:00. The cutoff is now the same
        15:59 as every other day under this schedule, and the day is removed
        instead (E4).
        """
        early = date(2025, 3, 28)
        self.assertEqual(trading_calendar.cutoff_for(early, SCHEDULE), _stamp(early, 15, 59))
        self.assertFalse(SCHEDULE.is_scheduled_short(early))
        self.assertTrue(
            trading_calendar.unscheduled_early_close(early, _stamp(early, 14, 10), SCHEDULE)
        )

    def test_a_published_short_session_does_move_the_cutoff(self) -> None:
        early = date(2025, 3, 28)
        schedule = trading_calendar.SessionSchedule(
            regime_close={"A": time(16, 30), "B": time(16, 30)},
            specials={
                early: trading_calendar.SpecialSession(
                    trade_date=early,
                    scheduled_close=time(14, 10),
                    as_of=date(2025, 3, 21),
                    reason="published half-day",
                    source="test",
                )
            },
        )
        self.assertEqual(trading_calendar.cutoff_for(early, schedule), _stamp(early, 14, 0))
        self.assertTrue(schedule.is_scheduled_short(early))
        # Published in advance, so it is a normal SHORT_SESSION row, not E4.
        self.assertFalse(
            trading_calendar.unscheduled_early_close(early, _stamp(early, 14, 10), schedule)
        )

    def test_a_schedule_entry_published_too_late_is_refused(self) -> None:
        early = date(2025, 3, 28)
        with self.assertRaises(ContractError) as caught:
            trading_calendar.SpecialSession(
                trade_date=early,
                scheduled_close=time(14, 10),
                as_of=early,
                reason="published on the day itself",
                source="test",
            )
        self.assertEqual(caught.exception.gate_id, "T10-G1_CUTOFF")

    def test_a_normal_close_is_never_an_early_close_however_few_bars(self) -> None:
        sparse = date(2022, 4, 18)
        self.assertFalse(
            trading_calendar.unscheduled_early_close(sparse, _stamp(sparse, 16, 30), SCHEDULE)
        )

    def test_calendar_authority_switches_at_the_official_calendar_start(self) -> None:
        self.assertEqual(trading_calendar.calendar_authority(date(2021, 12, 30)), "CALENDAR_DERIVED")
        self.assertEqual(trading_calendar.calendar_authority(date(2022, 1, 3)), "CALENDAR_OFFICIAL")

    def test_session_schedule_regime_switches_at_the_structural_break(self) -> None:
        self.assertEqual(trading_calendar.session_schedule_v(date(2024, 3, 22)), "A")
        self.assertEqual(trading_calendar.session_schedule_v(date(2024, 3, 25)), "B")

    def test_effective_start_is_the_w_plus_one_th_trading_day(self) -> None:
        calendar = trading_calendar.build_calendar("KBANK", ALL_DAYS)
        self.assertEqual(calendar.effective_start(0), ALL_DAYS[0])
        self.assertEqual(calendar.effective_start(2), ALL_DAYS[2])
        self.assertEqual(calendar.universe_start, ALL_DAYS[0])
        self.assertEqual(calendar.universe_end, ALL_DAYS[-1])

    def test_warmup_longer_than_history_stops_the_run(self) -> None:
        calendar = trading_calendar.build_calendar("KBANK", ALL_DAYS)
        with self.assertRaises(ContractError):
            calendar.effective_start(len(ALL_DAYS))

    def test_holiday_conflicts_only_count_the_official_era(self) -> None:
        derived_era = trading_calendar.build_calendar("KBANK", [date(2021, 5, 3)], [date(2021, 5, 3)])
        self.assertEqual(derived_era.holiday_conflicts(), ())
        official_era = trading_calendar.build_calendar("KBANK", [date(2022, 5, 4)], [date(2022, 5, 4)])
        self.assertEqual(official_era.holiday_conflicts(), (date(2022, 5, 4),))

    def test_empty_calendar_is_rejected(self) -> None:
        with self.assertRaises(ContractError):
            trading_calendar.build_calendar("KBANK", [])


class WritersTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_json_write_produces_a_sidecar_that_matches(self) -> None:
        target = self.root / "run_manifest.json"
        result = writers.write_json(target, {"b": 1, "a": 2})
        self.assertEqual(target.read_text(encoding="utf-8"), '{"a":2,"b":1}\n')
        self.assertEqual(writers.read_sidecar(target), result.sha256)
        self.assertEqual(writers.verify_artifact(target), result.sha256)

    def test_existing_artifact_is_never_overwritten(self) -> None:
        target = self.root / "gate_report.json"
        writers.write_json(target, {"gate": "T10-G0"})
        with self.assertRaises(ArtifactExistsError):
            writers.write_json(target, {"gate": "T10-G0"})

    def test_tampering_is_caught_by_the_sidecar(self) -> None:
        target = self.root / "artifact.json"
        writers.write_json(target, {"value": 1})
        target.write_text('{"value":2}\n', encoding="utf-8")
        with self.assertRaises(ContractError):
            writers.verify_artifact(target)

    def test_missing_sidecar_is_a_contract_error(self) -> None:
        target = self.root / "artifact.json"
        writers.write_json(target, {"value": 1})
        writers.sidecar_path(target).unlink()
        with self.assertRaises(ContractError):
            writers.verify_artifact(target)

    def test_parquet_write_validates_the_schema_first(self) -> None:
        frame = pd.DataFrame({"symbol": ["KBANK"], "surprise": [1.0]})
        with self.assertRaises(SchemaError):
            writers.write_parquet(self.root / "sample.parquet", frame, schema=schemas.SAMPLE_FRAME)
        self.assertFalse((self.root / "sample.parquet").exists())

    def test_parquet_round_trip_is_hashed(self) -> None:
        frame = _bar_frame("KBANK")[list(loaders.BAR_COLUMNS)]
        result = writers.write_parquet(self.root / "bars.parquet", frame, schema=schemas.BAR_FRAME)
        self.assertEqual(writers.read_sidecar(result.path), result.sha256)
        self.assertEqual(len(pd.read_parquet(result.path)), len(frame))

    def test_writing_twice_to_the_same_run_is_refused(self) -> None:
        run = paths.create_run_dir(self.root / "artifacts", "20260905T031200Z-build-9f31ab02")
        writers.write_json(run.manifest, {"run_id": run.run_id})
        with self.assertRaises(ArtifactExistsError):
            writers.write_json(run.manifest, {"run_id": run.run_id})


class SplitRegistryBuilderTest(FixtureTestCase):
    def build(self, **kwargs) -> dict:
        options = {
            "root": self.root,
            "schedule": SCHEDULE,
            "warmup_days": 2,
            "seal_boundary": ALL_DAYS[-1],
            "created_at": "2026-09-01T00:00:00Z",
            "code_version": "test",
        }
        options.update(kwargs)
        return registries.build_split_registry(self.config, **options)

    def test_document_satisfies_the_protocol_3_10_schema(self) -> None:
        registries.validate_split_document(self.build())

    def test_universe_is_the_intersection_of_feature_and_label_coverage(self) -> None:
        entry = self.build()["symbols"][0]
        self.assertEqual(entry["universe_start"], ALL_DAYS[0].isoformat())
        self.assertEqual(entry["universe_end"], ALL_DAYS[-1].isoformat())
        self.assertEqual(entry["effective_start"], ALL_DAYS[2].isoformat())

    def test_each_exclusion_rule_fires_on_its_own_day(self) -> None:
        excluded = {
            (row["trade_date"], row["exclusion_id"]) for row in self.build()["excluded_dates"]
        }
        self.assertIn((NO_LABEL_DAY.isoformat(), "E1"), excluded)
        self.assertIn((LATE_ONLY_DAY.isoformat(), "E2"), excluded)
        self.assertIn((ALL_DAYS[0].isoformat(), "E3"), excluded)
        self.assertIn((ALL_DAYS[1].isoformat(), "E3"), excluded)

    def test_counts_report_eligible_and_label_covered_separately(self) -> None:
        counts = self.build()["counts"][self.symbol]["S1_GOLD_DEV"]
        self.assertEqual(counts["n_trading_days"], len(ALL_DAYS))
        self.assertEqual(counts["n_label_covered"], len(ALL_DAYS) - 1)
        self.assertEqual(counts["n"], 2)
        self.assertEqual(counts["exclusions"], {"E1": 1, "E2": 1, "E3": 2, "E4": 0})

    def test_days_past_the_seal_boundary_are_counted_date_level_only(self) -> None:
        document = self.build(seal_boundary=NORMAL_DAYS[-1])
        counts = document["counts"][self.symbol]["S1_GOLD_DEV"]
        self.assertEqual(counts["count_basis"], registries.COUNT_BASIS_DATE_LEVEL)
        # E2 needs bar-level data, so it is not evaluated past the boundary.
        sealed_exclusions = {
            row["exclusion_id"]
            for row in document["excluded_dates"]
            if date.fromisoformat(row["trade_date"]) > NORMAL_DAYS[-1]
        }
        self.assertNotIn("E2", sealed_exclusions)
        self.assertNotIn("E4", sealed_exclusions)

    def test_an_unscheduled_early_close_is_excluded_as_e4(self) -> None:
        """A day whose bars stop before the published close cannot be a row."""
        early_day = NORMAL_DAYS[2]
        frame = _bar_frame(self.symbol)
        cut = (frame["trade_date"] == early_day) & (
            frame["bar_end"] > _stamp(early_day, 15, 50)
        )
        pq.write_table(
            pa.Table.from_pandas(frame.loc[~cut], preserve_index=False), self.bars_path
        )
        config = load_frozen_config(self.write_config())
        document = registries.build_split_registry(
            config,
            schedule=SCHEDULE,
            root=self.root,
            warmup_days=2,
            seal_boundary=ALL_DAYS[-1],
            created_at="2026-09-01T00:00:00Z",
            code_version="test",
        )
        excluded = {
            (row["trade_date"], row["exclusion_id"]) for row in document["excluded_dates"]
        }
        self.assertIn((early_day.isoformat(), "E4"), excluded)
        self.assertIn(
            early_day.isoformat(),
            document["diagnostics"][self.symbol]["unscheduled_early_close_days"],
        )

    def test_the_schedule_the_counts_were_taken_under_is_recorded(self) -> None:
        block = self.build()["session_schedule"]
        self.assertEqual(block["regime_close"], {"A": "16:30:00", "B": "16:30:00"})
        self.assertEqual(block["special_sessions_status"], trading_calendar.SPECIALS_ABSENT)
        self.assertEqual(
            block["unscheduled_early_close_action"], trading_calendar.ACTION_FAIL_CLOSED
        )

    def test_fold_section_is_reserved_for_m6(self) -> None:
        document = self.build()
        self.assertEqual(document["fold_status"], registries.FOLD_STATUS_NOT_BUILT)
        self.assertIsNone(document["policy"])
        self.assertIsNone(document["folds"])
        self.assertIsNone(document["fit_blocks"])

    def test_registry_records_the_input_hashes_it_verified(self) -> None:
        recorded = {row["id"]: row["sha256"] for row in self.build()["inputs"]}
        self.assertEqual(recorded["I2"], contracts.sha256_file(self.bars_path))

    def test_build_is_deterministic(self) -> None:
        first = contracts.sha256_canonical(self.build())
        second = contracts.sha256_canonical(self.build())
        self.assertEqual(first, second)

    def test_changed_input_stops_the_build(self) -> None:
        self.labels_path.write_bytes(self.labels_path.read_bytes() + b"\x00")
        with self.assertRaises(ContractError):
            self.build()

    def test_written_registry_round_trips_through_the_reader(self) -> None:
        document = self.build()
        target = self.root / "registries" / "split_registry.json"
        result = writers.write_json(target, document)
        registry = registries.load_split_registry(target, expected_sha256=result.sha256)
        self.assertEqual(registry.warmup_days, 2)
        self.assertEqual(registry.symbols, (self.symbol,))
        self.assertEqual(registry.split_for(NORMAL_DAYS[0]), "S1_GOLD_DEV")
        self.assertIsNone(registry.split_for(date(2016, 1, 4)))
        self.assertTrue(registry.scoring_allowed("S1_GOLD_DEV"))
        self.assertFalse(registry.scoring_allowed("S0_SILVER_TRAIN"))
        self.assertEqual(len(registry.verify_inputs(self.root)), 7)
        with self.assertRaises(ContractError):
            registry.require_folds()

    def test_reader_rejects_a_registry_whose_hash_moved(self) -> None:
        target = self.root / "registries" / "split_registry.json"
        writers.write_json(target, self.build())
        with self.assertRaises(ContractError) as caught:
            registries.load_split_registry(target, expected_sha256="0" * 64)
        self.assertEqual(caught.exception.expected, "0" * 64)

    def test_reader_rejects_an_incomplete_document(self) -> None:
        document = self.build()
        del document["warmup_days"]
        target = self.root / "broken.json"
        writers.write_json(target, document)
        with self.assertRaises(ContractError) as caught:
            registries.load_split_registry(target)
        self.assertEqual(caught.exception.first_bad_key, "warmup_days")


class FeatureRegistryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.path = REPO / "src/task3/versions3/docs/feature_registry.yaml"

    def test_reader_exposes_families_caps_and_scope(self) -> None:
        registry = registries.load_feature_registry(self.path)
        self.assertEqual(registry.registry_version, "task3-v3")
        self.assertEqual(registry.cap("F0"), 5)
        self.assertEqual(registry.cap("F1"), 21)
        self.assertEqual(registry.symbol_scope("F2"), "KBANK")
        self.assertIsNone(registry.symbol_scope("F0"))
        self.assertEqual(len(registry.ids("F0")), 5)

    def test_unknown_family_is_rejected(self) -> None:
        registry = registries.load_feature_registry(self.path)
        with self.assertRaises(ContractError):
            registry.cap("F9")

    def test_hash_mismatch_stops_the_load(self) -> None:
        with self.assertRaises(ContractError):
            registries.load_feature_registry(self.path, expected_sha256="0" * 64)


class CommittedArtifactsTest(unittest.TestCase):
    """The registry and config that were built from the real I1-I5 snapshot."""

    def setUp(self) -> None:
        self.config = load_frozen_config(COMMITTED_CONFIG)

    def test_committed_registry_matches_its_sidecar(self) -> None:
        self.assertEqual(
            writers.verify_artifact(COMMITTED_REGISTRY), contracts.sha256_file(COMMITTED_REGISTRY)
        )

    def test_config_pins_the_committed_registry(self) -> None:
        self.assertEqual(
            self.config.registries["split"].sha256, contracts.sha256_file(COMMITTED_REGISTRY)
        )

    def test_split_and_fold_pin_the_same_built_registry(self) -> None:
        missing = [pin.name for pin in self.config.pins() if not pin.resolve(REPO).is_file()]
        if missing:
            self.skipTest("Task 3 v3 pinned input files are not present in this checkout")
        self.assertEqual(self.config.unbuilt, ())
        self.assertEqual(
            self.config.registries["fold"].sha256,
            self.config.registries["split"].sha256,
        )
        self.assertEqual(len(self.config.verify_pins(root=REPO, require_pinned=True)), 12)
        section = registries.load_split_registry(COMMITTED_REGISTRY).require_folds()
        self.assertEqual(len(section["folds"]), 3)
        self.assertEqual(len(section["fit_blocks"]), 24)

    def test_registry_reconciles_with_the_protocol_day_counts(self) -> None:
        registry = registries.load_split_registry(COMMITTED_REGISTRY)
        reconciliation = registry.document["protocol_reconciliation"]
        self.assertTrue(reconciliation["all_match"], msg=json.dumps(reconciliation, indent=2))

    def test_registry_records_the_e2_day_found_by_eda_1(self) -> None:
        registry = registries.load_split_registry(COMMITTED_REGISTRY)
        e2_days = {
            (row["symbol"], row["trade_date"])
            for row in registry.document["excluded_dates"]
            if row["exclusion_id"] == "E2"
        }
        self.assertEqual(e2_days, {("ADVANC", "2021-04-01"), ("KBANK", "2021-04-01")})
        for symbol in ("ADVANC", "KBANK"):
            self.assertEqual(registry.counts[symbol]["S1_GOLD_DEV"]["n"], 1121)

    def test_registry_excludes_the_two_unscheduled_early_closes_as_e4(self) -> None:
        """The fixed cutoff turns 2021-03-31 and 2025-03-28 into E4 days.

        Both sit in ``S1_GOLD_DEV``. ``n_label_covered`` is unchanged, so the
        protocol 3.5/3.8 reconciliation still matches: what moved is the eligible
        count, 1123 -> 1121 per symbol.
        """
        registry = registries.load_split_registry(COMMITTED_REGISTRY)
        e4_days = {
            (row["symbol"], row["trade_date"])
            for row in registry.document["excluded_dates"]
            if row["exclusion_id"] == "E4"
        }
        self.assertEqual(
            e4_days,
            {
                ("ADVANC", "2021-03-31"),
                ("ADVANC", "2025-03-28"),
                ("KBANK", "2021-03-31"),
                ("KBANK", "2025-03-28"),
            },
        )
        for symbol in ("ADVANC", "KBANK"):
            self.assertEqual(registry.counts[symbol]["S1_GOLD_DEV"]["n_label_covered"], 1124)

    def test_registry_records_how_the_seal_is_enforced_and_that_s2_stays_sealed(self) -> None:
        registry = registries.load_split_registry(COMMITTED_REGISTRY)
        seal_block = registry.document["seal"]
        self.assertEqual(seal_block["boundary"], seal.SEAL_BOUNDARY.isoformat())
        self.assertEqual(seal_block["s2_visibility"], "SEALED_NEVER_OPENED")
        self.assertIn("resolve_bound", seal_block["enforcement"])
        sealed_split = next(
            entry
            for entry in registry.splits
            if entry["split_id"] == "S2_SEALED"
        )
        self.assertEqual(sealed_split["visibility"], "SEALED_NEVER_OPENED")

    def test_committed_registry_pins_the_session_schedule_it_used(self) -> None:
        config = load_frozen_config(COMMITTED_CONFIG)
        pin = config.registries["session_schedule"]
        schedule, digest = registries.load_session_schedule(
            pin.resolve(REPO), expected_sha256=pin.sha256
        )
        registry = registries.load_split_registry(COMMITTED_REGISTRY)
        self.assertEqual(registry.document["session_schedule"]["sha256"], digest)
        self.assertEqual(schedule.specials_status, trading_calendar.SPECIALS_ABSENT)
        self.assertEqual(len(schedule.specials), 0)

    def test_sealed_window_is_counted_without_reading_row_values(self) -> None:
        registry = registries.load_split_registry(COMMITTED_REGISTRY)
        for symbol in ("ADVANC", "KBANK"):
            sealed = registry.counts[symbol]["S2_SEALED"]
            self.assertEqual(sealed["n"], 242)
            self.assertEqual(sealed["count_basis"], registries.COUNT_BASIS_DATE_LEVEL)

    def test_committed_registry_is_reproducible_from_the_pinned_inputs(self) -> None:
        """Rebuilding from I1-I7 must land on the byte-identical document."""
        missing = [
            str(pin.path)
            for pin in self.config.inputs.values()
            if not pin.resolve(REPO).is_file()
        ]
        if missing:
            self.skipTest(f"pinned inputs are not present in this checkout: {missing[0]}")
        document = registries.load_split_registry(COMMITTED_REGISTRY).document
        pin = self.config.registries["session_schedule"]
        schedule, digest = registries.load_session_schedule(
            pin.resolve(REPO), expected_sha256=pin.sha256
        )
        rebuilt = registries.build_split_registry(
            self.config,
            schedule=schedule,
            root=REPO,
            created_at=document["created_at"],
            code_version=document["generator"]["code_version"],
            schedule_sha256=digest,
        )
        feature_pin = self.config.registries["feature"]
        feature_registry = registries.load_feature_registry(
            feature_pin.resolve(REPO), expected_sha256=feature_pin.sha256
        )
        trading_dates_by_symbol = {
            symbol: loaders.trading_dates(self.config, symbol, root=REPO, verify=False)
            for symbol in sorted(self.config.symbols)
        }
        eligible = folds.eligible_dates_from_registry(rebuilt, trading_dates_by_symbol)
        rebuilt = folds.attach_fold_section(
            rebuilt,
            eligible,
            target_derived_lookbacks=folds.target_derived_lookbacks(feature_registry),
        )
        self.assertEqual(
            contracts.sha256_canonical(rebuilt), contracts.sha256_file(COMMITTED_REGISTRY)
        )

    def test_warmup_matches_the_feature_registry_section(self) -> None:
        registry = registries.load_split_registry(COMMITTED_REGISTRY)
        self.assertEqual(registry.warmup_days, 61)
        for entry in registry.document["symbols"]:
            self.assertEqual(entry["exclusions"]["E1"] + entry["exclusions"]["E3"], 61)


if __name__ == "__main__":
    unittest.main()
