"""T1 leakage counterexamples for Task 3 v3 (protocol 3.9, 4.2).

Unit tests check that each function does what it says. These check the property
the functions exist for: **what the pipeline cannot see must not change what it
produces.** Every test here perturbs or deletes information the run is not
allowed to use and asserts the output is unchanged.

Two boundaries are covered.

* *The seal.* Rows after ``2025-08-25`` belong to ``S2_SEALED``. Deleting them
  outright (TRUNCATED) or replacing them with nonsense must leave every pre-seal
  output byte-identical, and must not stop the run.
* *The cutoff.* Within a visible day, bars ending after ``c_t`` are the answer
  and its neighbours. Deleting them or corrupting them must leave the spine row
  byte-identical. Before the fix this failed by construction: ``c_t`` was
  ``min(15:59, max(bar_end) - 10m)``, so deleting the day's last bars moved the
  cutoff.

Run with ``python -m pytest tests/test_task3_v3_seal.py``.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from src.task3.versions3.pipeline import contracts, paths, seal
from src.task3.versions3.pipeline.build.completeness import CompletenessPolicy, build_spine_frame
from src.task3.versions3.pipeline.build import cutoff as build_cutoff
from src.task3.versions3.pipeline.config import load_frozen_config
from src.task3.versions3.pipeline.errors import ContractError
from src.task3.versions3.pipeline.io import calendar as trading_calendar
from src.task3.versions3.pipeline.io import loaders, registries, snapshot

BANGKOK = "Asia/Bangkok"
REPO = paths.repo_root()
SYMBOL = "KBANK"
SCHEDULE = trading_calendar.regime_schedule(A="16:30:00", B="16:30:00")

#: Six visible days ending on the boundary, then three sealed days.
VISIBLE_DAYS = [date(2025, 8, day) for day in (18, 19, 20, 21, 22, 25)]
SEALED_DAYS = [date(2025, 8, day) for day in (26, 27, 28)]
ALL_DAYS = [*VISIBLE_DAYS, *SEALED_DAYS]


def _stamp(day: date, hour: int, minute: int) -> pd.Timestamp:
    return pd.Timestamp(
        year=day.year, month=day.month, day=day.day, hour=hour, minute=minute, tz=BANGKOK
    )


def _bar(day: date, hour: int, minute: int, session: str, price: float) -> dict:
    start = _stamp(day, hour, minute)
    return {
        "symbol": SYMBOL,
        "trade_date": day,
        "timestamp": start,
        "bar_end": start + pd.Timedelta(minutes=10),
        "session": session,
        "open": price,
        "high": price + 0.25,
        "low": price - 0.25,
        "close": price,
        "volume": 1000.0,
        "raw_sha256": "deadbeef",
    }


def _day_rows(day: date, price: float) -> list[dict]:
    """One day shaped like the real contract: bars either side of the cutoff."""
    return [
        _bar(day, 10, 0, "morning", price),
        _bar(day, 13, 50, "intermission", price + 0.1),
        _bar(day, 15, 40, "afternoon", price + 0.2),  # bar_end 15:50 — the origin
        _bar(day, 15, 50, "afternoon", price + 0.3),  # bar_end 16:00 — after c_t
        _bar(day, 16, 20, "afternoon", price + 0.4),  # bar_end 16:30 — after c_t
        _bar(day, 16, 30, "closing_label", price + 9.0),  # the answer
    ]


def _bar_frame(symbol: str = SYMBOL, days: list[date] | None = None) -> pd.DataFrame:
    rows: list[dict] = []
    for index, day in enumerate(days or ALL_DAYS):
        rows.extend(_day_rows(day, 100.0 + index))
    frame = pd.DataFrame(rows)
    frame["symbol"] = symbol
    return frame


def _label_frame(symbol: str = SYMBOL) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "symbol": symbol,
                "trade_date": day,
                "source": "setsmart_eod",
                "close": 100.5 + index,
            }
            for index, day in enumerate(ALL_DAYS)
        ]
    )


def _segment(start: time, count: int) -> tuple[time, ...]:
    cursor = datetime.combine(date(2000, 1, 1), start)
    return tuple((cursor + timedelta(minutes=10 * index)).time() for index in range(count))


def _policy() -> CompletenessPolicy:
    grid = (*_segment(time(10, 0), 16), *_segment(time(14, 0), 12))
    return CompletenessPolicy(
        modal_expected_bars={"A": 25, "B": 28},
        expected_bar_ends={"A": grid, "B": grid},
        completeness_ratio="0.8",
        max_lag_bars=6,
    )


class SealUniverse(unittest.TestCase):
    """A pinned I1-I7 universe whose bars run past the seal boundary."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        (self.root / "data").mkdir(parents=True)
        self.policy = _policy()

    def write_universe(
        self,
        *,
        bars: pd.DataFrame | None = None,
        labels: pd.DataFrame | None = None,
    ) -> None:
        self.bars_path = self.root / "data/bars_kbank.parquet"
        self.advanc_path = self.root / "data/bars_advanc.parquet"
        self.labels_path = self.root / "data/labels.parquet"
        self.holidays_path = self.root / "data/holidays.csv"
        self.ledger_path = self.root / "data/ca_ledger.json"
        self.bbl_path = self.root / "data/bars_bbl.parquet"
        self.ktb_path = self.root / "data/bars_ktb.parquet"

        frame = _bar_frame() if bars is None else bars
        pq.write_table(pa.Table.from_pandas(frame, preserve_index=False), self.bars_path)
        pq.write_table(
            pa.Table.from_pandas(_bar_frame("ADVANC"), preserve_index=False), self.advanc_path
        )
        pq.write_table(pa.Table.from_pandas(_bar_frame("BBL"), preserve_index=False), self.bbl_path)
        pq.write_table(pa.Table.from_pandas(_bar_frame("KTB"), preserve_index=False), self.ktb_path)
        pq.write_table(
            pa.Table.from_pandas(
                _label_frame() if labels is None else labels, preserve_index=False
            ),
            self.labels_path,
        )
        self.holidays_path.write_text("date\n2022-01-03\n", encoding="utf-8")
        self.ledger_path.write_text(
            json.dumps(
                {
                    "events": [
                        {"symbol": SYMBOL, "event_date": "2025-08-20", "amount": "1.00"},
                        {"symbol": SYMBOL, "event_date": "2025-08-27", "amount": "2.00"},
                    ],
                    "adjusted_price_parity": {SYMBOL: {"status": "PASS"}},
                }
            )
            + "\n",
            encoding="utf-8",
        )
        self.config = load_frozen_config(self._write_config())

    def _write_config(self) -> Path:
        payload = {
            "protocol_version": "task3-v3",
            "python": "3.11",
            "registries": {
                name: {"path": f"registries/{name}.json", "sha256": "DEFINED_NOT_BUILT"}
                for name in ("split", "fold", "feature", "session_schedule")
            },
            "inputs": {
                "I1": {
                    "path": "data/bars_advanc.parquet",
                    "sha256": contracts.sha256_file(self.advanc_path),
                },
                "I2": {
                    "path": "data/bars_kbank.parquet",
                    "sha256": contracts.sha256_file(self.bars_path),
                },
                "I3": {
                    "path": "data/labels.parquet",
                    "sha256": contracts.sha256_file(self.labels_path),
                },
                "I4": {
                    "path": "data/ca_ledger.json",
                    "sha256": contracts.sha256_file(self.ledger_path),
                },
                "I5": {
                    "path": "data/holidays.csv",
                    "sha256": contracts.sha256_file(self.holidays_path),
                },
                "I6": {
                    "path": "data/bars_bbl.parquet",
                    "sha256": contracts.sha256_file(self.bbl_path),
                },
                "I7": {
                    "path": "data/bars_ktb.parquet",
                    "sha256": contracts.sha256_file(self.ktb_path),
                },
            },
            "runtime": {"tz": "Asia/Bangkok", "n_jobs": 1, "dtype": "float64"},
            "seeds": {"base_seed": 3403},
            "symbols": [SYMBOL],
        }
        path = self.root / "frozen.yaml"
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return path

    def registry(self) -> dict:
        return registries.build_split_registry(
            self.config,
            schedule=SCHEDULE,
            root=self.root,
            warmup_days=1,
            created_at="2026-09-02T00:00:00Z",
            code_version="test",
        )

    def spine_digest(self) -> str:
        bars = loaders.load_bars(
            self.config, SYMBOL, root=self.root, max_trade_date=seal.SEAL_BOUNDARY
        )
        spine = build_spine_frame(bars, self.policy, SCHEDULE)
        return contracts.sha256_canonical(
            json.loads(spine.to_json(orient="records", date_format="iso"))
        )

    def visible_registry_view(self, document: dict) -> dict:
        """Everything in the registry that a pre-seal reader is allowed to shape.

        The sealed splits are excluded on purpose: protocol 3.9 lets the builder
        *count* sealed trading days, so those counts legitimately differ between
        a FULL and a TRUNCATED input. Nothing else may.
        """
        return {
            "excluded_dates": [
                row
                for row in document["excluded_dates"]
                if date.fromisoformat(row["trade_date"]) <= seal.SEAL_BOUNDARY
            ],
            "diagnostics": document["diagnostics"],
            "session_schedule": document["session_schedule"],
            "counts": {
                symbol: {
                    split_id: entry
                    for split_id, entry in per_split.items()
                    if split_id in ("S0_SILVER_TRAIN", "S1_GOLD_DEV")
                }
                for symbol, per_split in document["counts"].items()
            },
            "effective_start": {
                entry["symbol"]: entry["effective_start"] for entry in document["symbols"]
            },
        }


class TruncatedInputTest(SealUniverse):
    """FULL vs TRUNCATED: physically deleting the sealed rows changes nothing."""

    def test_pre_seal_registry_view_is_identical(self) -> None:
        self.write_universe()
        full = self.visible_registry_view(self.registry())

        truncated = _bar_frame()
        truncated = truncated.loc[truncated["trade_date"] <= seal.SEAL_BOUNDARY]
        labels = _label_frame()
        labels = labels.loc[labels["trade_date"] <= seal.SEAL_BOUNDARY]
        self.write_universe(bars=truncated, labels=labels)

        self.assertEqual(
            contracts.sha256_canonical(full),
            contracts.sha256_canonical(self.visible_registry_view(self.registry())),
        )

    def test_spine_is_identical(self) -> None:
        self.write_universe()
        full = self.spine_digest()

        truncated = _bar_frame()
        truncated = truncated.loc[truncated["trade_date"] <= seal.SEAL_BOUNDARY]
        self.write_universe(bars=truncated)
        self.assertEqual(full, self.spine_digest())

    def test_a_truncated_input_still_reports_the_sealed_days_it_has(self) -> None:
        """The FULL run counts three sealed days; the TRUNCATED run counts none.

        This is the control: it shows the two runs really do differ where they
        are allowed to, so the equality above is not vacuous.
        """
        self.write_universe()
        self.assertEqual(self.registry()["counts"][SYMBOL]["S2_SEALED"]["n"], len(SEALED_DAYS))

        truncated = _bar_frame()
        truncated = truncated.loc[truncated["trade_date"] <= seal.SEAL_BOUNDARY]
        labels = _label_frame()
        labels = labels.loc[labels["trade_date"] <= seal.SEAL_BOUNDARY]
        self.write_universe(bars=truncated, labels=labels)
        self.assertEqual(self.registry()["counts"][SYMBOL]["S2_SEALED"]["n"], 0)


class SealedPerturbationTest(SealUniverse):
    """Replacing the sealed rows with nonsense changes nothing before the seal."""

    def _perturbed(self) -> pd.DataFrame:
        frame = _bar_frame()
        sealed = frame["trade_date"] > seal.SEAL_BOUNDARY
        for column, value in (
            ("open", -1.0),
            ("high", -1.0),
            ("low", -1.0),
            ("close", -1.0),
        ):
            frame.loc[sealed, column] = value
        frame.loc[sealed, "session"] = "not_a_session"
        frame.loc[sealed, "bar_end"] = frame.loc[sealed, "bar_end"] + pd.Timedelta(hours=5)
        return frame

    def test_pre_seal_registry_view_is_identical(self) -> None:
        self.write_universe()
        full = self.visible_registry_view(self.registry())
        self.write_universe(bars=self._perturbed())
        self.assertEqual(
            contracts.sha256_canonical(full),
            contracts.sha256_canonical(self.visible_registry_view(self.registry())),
        )

    def test_spine_is_identical(self) -> None:
        self.write_universe()
        full = self.spine_digest()
        self.write_universe(bars=self._perturbed())
        self.assertEqual(full, self.spine_digest())

    def test_broken_sealed_rows_do_not_stop_a_pre_seal_run(self) -> None:
        """Sealed OHLC that violates A3 must not fail a run that cannot see it."""
        frame = _bar_frame()
        sealed = frame["trade_date"] > seal.SEAL_BOUNDARY
        frame.loc[sealed, "high"] = 0.0  # high < low: A3 would raise on this row
        self.write_universe(bars=frame)
        self.assertIsInstance(self.spine_digest(), str)

    def test_a_sealed_corporate_action_never_reaches_the_reader(self) -> None:
        self.write_universe()
        ledger = loaders.load_ca_ledger(
            self.config, root=self.root, max_event_date=seal.SEAL_BOUNDARY
        )
        self.assertEqual([event["event_date"] for event in ledger["events"]], ["2025-08-20"])
        self.assertEqual(ledger["event_visibility"]["n_events_withheld"], 1)
        # A summary the ledger computed over the whole window is a statement
        # about sealed rows, so it is withheld with them.
        self.assertEqual(ledger["adjusted_price_parity"], loaders.WITHHELD)
        self.assertEqual(
            ledger["event_visibility"]["withheld_blocks"], ["adjusted_price_parity"]
        )


class PostCutoffPerturbationTest(unittest.TestCase):
    """The same property inside a visible day: post-cutoff bars must not matter.

    This is the regression test for the cutoff fix. ``c_t`` used to be
    ``min(15:59, max(bar_end) - 10m)``, so every case below changed the cutoff
    and, with it, the forecast origin.

    One column is deliberately exempt. ``session_flag`` carries the E4 verdict,
    which protocol 3.6 computes from the observed close on purpose: the observed
    close may **remove** a day. Its influence is one-way, and
    :meth:`test_hiding_post_cutoff_bars_can_only_remove_a_row` pins that down —
    hiding information can make the pipeline refuse a row, never accept one.
    """

    day = VISIBLE_DAYS[0]
    #: Everything the model and its metrics consume. None of it may move.
    MODEL_INPUTS = [
        "symbol",
        "trade_date",
        "c_t",
        "tau_star",
        "L",
        "L_bar_end",
        "L_lag_bars",
        "n_bars_before_cutoff",
        "expected_bars",
    ]

    def setUp(self) -> None:
        self.policy = _policy()
        self.baseline = pd.DataFrame(_day_rows(self.day, 100.0)).drop(
            columns=["volume", "raw_sha256"]
        )

    def spine(self, frame: pd.DataFrame) -> pd.DataFrame:
        return build_spine_frame(frame, self.policy, SCHEDULE)

    def assertModelInputsUnchanged(self, frame: pd.DataFrame) -> None:
        pd.testing.assert_frame_equal(
            self.spine(self.baseline)[self.MODEL_INPUTS], self.spine(frame)[self.MODEL_INPUTS]
        )

    def test_deleting_every_post_cutoff_bar_changes_nothing_the_model_sees(self) -> None:
        c_t = trading_calendar.cutoff_for(self.day, SCHEDULE)
        self.assertModelInputsUnchanged(self.baseline.loc[self.baseline["bar_end"] <= c_t])

    def test_corrupting_every_post_cutoff_bar_changes_nothing(self) -> None:
        c_t = trading_calendar.cutoff_for(self.day, SCHEDULE)
        corrupted = self.baseline.copy()
        after = corrupted["bar_end"] > c_t
        corrupted.loc[after, ["open", "high", "low", "close"]] = -1.0
        corrupted.loc[after, "bar_end"] = corrupted.loc[after, "bar_end"] + pd.Timedelta(hours=3)
        pd.testing.assert_frame_equal(self.spine(self.baseline), self.spine(corrupted))

    def test_an_unknown_session_after_the_cutoff_does_not_stop_the_run(self) -> None:
        """A4 runs after step 4, so it cannot fail on a bar the cutoff removed.

        Validating the taxonomy on the whole day frame made the run's success —
        and the text of its error message — depend on post-cutoff rows.
        """
        c_t = trading_calendar.cutoff_for(self.day, SCHEDULE)
        frame = self.baseline.copy()
        frame.loc[frame["bar_end"] > c_t, "session"] = "not_a_session"
        self.assertModelInputsUnchanged(frame)

    def test_hiding_post_cutoff_bars_can_only_remove_a_row(self) -> None:
        """The one-way property that makes the E4 exemption safe.

        ``unscheduled_early_close`` is ``observed_close < scheduled_close``, and
        hiding bars can only lower the observed close. So withholding
        information can turn a model row into an E4 row, never the reverse — the
        failure mode is refusing to predict, not predicting from the answer.
        """
        c_t = trading_calendar.cutoff_for(self.day, SCHEDULE)
        self.assertEqual(self.spine(self.baseline).iloc[0]["session_flag"], "")
        trimmed = self.baseline.loc[self.baseline["bar_end"] <= c_t]
        self.assertEqual(
            self.spine(trimmed).iloc[0]["session_flag"],
            build_cutoff.SHORT_SESSION_UNSCHEDULED,
        )

    def test_an_unknown_session_before_the_cutoff_still_stops_the_run(self) -> None:
        c_t = trading_calendar.cutoff_for(self.day, SCHEDULE)
        frame = self.baseline.copy()
        frame.loc[frame["bar_end"] <= c_t, "session"] = "not_a_session"
        with self.assertRaises(ContractError) as caught:
            self.spine(frame)
        self.assertEqual(caught.exception.gate_id, "A4")

    def test_the_closing_label_bar_never_reaches_the_origin(self) -> None:
        spine = self.spine(self.baseline)
        row = spine.iloc[0]
        self.assertEqual(row["L_bar_end"], _stamp(self.day, 15, 50))
        self.assertEqual(float(row["L"]), 100.2)
        self.assertEqual(row["session_flag"], "")


class CommittedSnapshotTest(unittest.TestCase):
    """The pinned inputs are laid out so a pre-seal read can prune the seal."""

    def setUp(self) -> None:
        manifest_path = REPO / snapshot.MANIFEST_SUBPATH
        if not manifest_path.is_file():
            self.skipTest("point-in-time snapshot manifest is not built in this checkout")
        self.manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    def test_snapshot_matches_its_sources_and_never_straddles_the_boundary(self) -> None:
        for entry in self.manifest["files"]:
            if not (REPO / entry["path"]).is_file():
                self.skipTest("snapshot data is not present in this checkout")
        report = snapshot.verify_snapshot(self.manifest, root=REPO)
        self.assertTrue(report["verified"])

    def test_the_snapshot_did_not_modify_its_sources(self) -> None:
        for entry in self.manifest["files"]:
            source = REPO / entry["source_path"]
            if not source.is_file():
                self.skipTest("snapshot sources are not present in this checkout")
            self.assertEqual(entry["source_sha256"], entry["source_sha256_after_build"])

    def test_every_pinned_bar_input_has_a_sealed_row_group_to_prune(self) -> None:
        for entry in self.manifest["files"]:
            zones = {group["zone"] for group in entry["row_groups"]}
            self.assertIn(snapshot.ZONE_PRE_SEAL, zones)
            self.assertIn(snapshot.ZONE_SEALED, zones)
            self.assertGreater(entry["n_rows_sealed"], 0)

    def test_the_frozen_config_pins_the_snapshot_not_the_source(self) -> None:
        config = load_frozen_config(REPO / "src/task3/versions3/configs/frozen_task3_v3.yaml")
        by_id = {entry["input_id"]: entry for entry in self.manifest["files"]}
        for input_id, entry in by_id.items():
            pin = config.inputs[input_id]
            self.assertEqual(str(pin.path), entry["path"])
            self.assertEqual(pin.sha256, entry["sha256"])


if __name__ == "__main__":
    unittest.main()
