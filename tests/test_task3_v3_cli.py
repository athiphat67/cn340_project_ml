"""T5 acceptance tests for Task 3 v3 module M4 — stage ``build`` end to end.

core_structure section 9 asks this layer to run the stage on a small fixture and
check the three things that make a build usable later: the artifacts and their
sidecars exist, ``run_manifest.json`` carries every field protocol 12.3 requires,
and a rebuild on the same inputs is byte-identical (protocol 4.10). The
no-overwrite rule of protocol 12.3 is checked on the same fixture.

The fixture is synthetic and built from scratch here: 150 trading days of 10m
bars on the real grid, the real feature registry, and the two registries the
one-shot builders produce. Nothing in ``tests/fixtures`` may come from row-level
``S2_SEALED`` data (core_structure section 9), and nothing here does.

Run with ``python -m pytest tests/test_task3_v3_cli.py``.
"""

from __future__ import annotations

import json
import unittest
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from src.task3.versions3.pipeline import cli, paths as pipeline_paths
from src.task3.versions3.pipeline.build import sample, target, transforms
from src.task3.versions3.pipeline.config import load_frozen_config
from src.task3.versions3.pipeline.errors import ArtifactExistsError, ContractError
from src.task3.versions3.pipeline.govern import manifest as manifest_module
from src.task3.versions3.pipeline.io import registries, writers
from src.task3.versions3.pipeline.schemas import assert_no_banned_features, feature_columns

BANGKOK = "Asia/Bangkok"
SYMBOLS = ("ADVANC", "KBANK")
FIRST_DAY = date(2021, 1, 4)
N_DAYS = 150
PRICE_TYPE = pa.decimal128(18, 4)

#: Bar endpoints of one full regime-A day: 10:00-12:30 and 14:30-16:30. Twenty
#: five of them end at or before ``c_t = 15:59``; the rest are what step 4 has
#: to drop, and the session must still be observed to close at 16:30 or every
#: day would look like an unpublished early close (E4, protocol 3.6).
BAR_ENDS: tuple[time, ...] = tuple(
    [(datetime(2021, 1, 4, 10, 0) + timedelta(minutes=10 * step)).time() for step in range(16)]
    + [(datetime(2021, 1, 4, 14, 30) + timedelta(minutes=10 * step)).time() for step in range(13)]
)


def _trading_days(first: date, count: int) -> list[date]:
    days: list[date] = []
    day = first
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def _stamp(day: date, moment: time) -> pd.Timestamp:
    return pd.Timestamp(
        year=day.year, month=day.month, day=day.day,
        hour=moment.hour, minute=moment.minute, tz=BANGKOK,
    )


def _bars(symbol: str, days: list[date], base: Decimal) -> pa.Table:
    rows: list[dict[str, object]] = []
    price = base
    for index, day in enumerate(days):
        for step, end in enumerate(BAR_ENDS):
            price = price + Decimal("0.01") * Decimal((index + step) % 7 - 3)
            rows.append(
                {
                    "symbol": symbol,
                    "trade_date": day,
                    "timestamp": _stamp(day, end) - pd.Timedelta(minutes=10),
                    "bar_end": _stamp(day, end),
                    "session": "morning" if end < time(13, 0) else "afternoon",
                    "open": price,
                    "high": price + Decimal("0.05"),
                    "low": price - Decimal("0.05"),
                    "close": price,
                }
            )
        # The answer bar: after the cutoff, dropped by step 4 and gate A4.
        rows.append(
            {
                "symbol": symbol,
                "trade_date": day,
                "timestamp": _stamp(day, time(16, 30)),
                "bar_end": _stamp(day, time(16, 40)),
                "session": "closing_label",
                "open": price,
                "high": price + Decimal("0.05"),
                "low": price - Decimal("0.05"),
                "close": price + Decimal("0.02"),
            }
        )
    frame = pd.DataFrame.from_records(rows)
    schema = pa.schema(
        [
            ("symbol", pa.large_string()),
            ("trade_date", pa.date32()),
            ("timestamp", pa.timestamp("us", tz=BANGKOK)),
            ("bar_end", pa.timestamp("us", tz=BANGKOK)),
            ("session", pa.large_string()),
            ("open", PRICE_TYPE),
            ("high", PRICE_TYPE),
            ("low", PRICE_TYPE),
            ("close", PRICE_TYPE),
        ]
    )
    return pa.Table.from_pandas(frame, schema=schema, preserve_index=False)


def _labels(days: list[date], bases: dict[str, Decimal]) -> pa.Table:
    rows: list[dict[str, object]] = []
    for symbol, base in bases.items():
        for index, day in enumerate(days):
            rows.append(
                {
                    "symbol": symbol,
                    "trade_date": day,
                    "source": "setsmart_eod",
                    "close": base + Decimal("0.01") * Decimal(index % 11),
                }
            )
    schema = pa.schema(
        [
            ("symbol", pa.large_string()),
            ("trade_date", pa.date32()),
            ("source", pa.large_string()),
            ("close", PRICE_TYPE),
        ]
    )
    return pa.Table.from_pandas(
        pd.DataFrame.from_records(rows), schema=schema, preserve_index=False
    )


def _write_config(root: Path, digests: dict[str, str]) -> Path:
    path = root / "src/task3/versions3/configs/frozen_task3_v3.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    body = [
        "protocol_version: task3-v3",
        'python: "3.11"',
        "registries:",
        f"  split:            {{path: registries/split_registry.json, sha256: {digests['split']}}}",
        f"  fold:             {{path: registries/split_registry.json, sha256: {digests['split_fold']}}}",
        f"  feature:          {{path: registries/feature_registry.yaml, sha256: {digests['feature']}}}",
        f"  session_schedule: {{path: registries/session_schedule_registry.json, sha256: {digests['schedule']}}}",
        f"  completeness:     {{path: registries/completeness_policy.json, sha256: {digests['completeness']}}}",
        "inputs:",
        f"  I1: {{path: inputs/ADVANC.parquet, sha256: {digests['I1']}}}",
        f"  I2: {{path: inputs/KBANK.parquet, sha256: {digests['I2']}}}",
        f"  I3: {{path: inputs/labels.parquet, sha256: {digests['I3']}}}",
        f"  I4: {{path: inputs/ca_ledger.json, sha256: {digests['I4']}}}",
        f"  I5: {{path: inputs/holidays.csv, sha256: {digests['I5']}}}",
        "runtime: {tz: Asia/Bangkok, n_jobs: 1, dtype: float64}",
        "seeds:   {base_seed: 3403}",
        "symbols: [ADVANC, KBANK]",
        "",
    ]
    path.write_text("\n".join(body), encoding="utf-8")
    return path


def _sha(path: Path) -> str:
    from src.task3.versions3.pipeline.contracts import sha256_file

    return sha256_file(path)


class BuildStageFixture(unittest.TestCase):
    """A synthetic repository the ``build`` stage can run against."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._temporary = TemporaryDirectory()
        root = Path(cls._temporary.name)
        cls.root = root
        (root / ".git").mkdir()
        (root / "inputs").mkdir()
        (root / "registries").mkdir()

        days = _trading_days(FIRST_DAY, N_DAYS)
        cls.days = days
        bases = {"ADVANC": Decimal("180.00"), "KBANK": Decimal("130.00")}
        pq.write_table(_bars("ADVANC", days, bases["ADVANC"]), root / "inputs/ADVANC.parquet")
        pq.write_table(_bars("KBANK", days, bases["KBANK"]), root / "inputs/KBANK.parquet")
        pq.write_table(_labels(days, bases), root / "inputs/labels.parquet")
        (root / "inputs/ca_ledger.json").write_text(
            json.dumps({"status": "FIXTURE", "events": []}), encoding="utf-8"
        )
        (root / "inputs/holidays.csv").write_text(
            "date\n2022-01-03\n", encoding="utf-8"
        )

        repo = pipeline_paths.repo_root(Path(__file__))
        schedule_source = repo / "src/task3/versions3/registries/session_schedule_registry.json"
        (root / "registries/session_schedule_registry.json").write_text(
            schedule_source.read_text(encoding="utf-8"), encoding="utf-8"
        )
        feature_source = repo / "src/task3/versions3/docs/feature_registry.yaml"
        (root / "registries/feature_registry.yaml").write_text(
            feature_source.read_text(encoding="utf-8"), encoding="utf-8"
        )

        digests = {
            "I1": _sha(root / "inputs/ADVANC.parquet"),
            "I2": _sha(root / "inputs/KBANK.parquet"),
            "I3": _sha(root / "inputs/labels.parquet"),
            "I4": _sha(root / "inputs/ca_ledger.json"),
            "I5": _sha(root / "inputs/holidays.csv"),
            "feature": _sha(root / "registries/feature_registry.yaml"),
            "schedule": _sha(root / "registries/session_schedule_registry.json"),
            "split": "DEFINED_NOT_BUILT",
            "split_fold": "DEFINED_NOT_BUILT",
            "completeness": "DEFINED_NOT_BUILT",
        }
        config_path = _write_config(root, digests)
        config = load_frozen_config(config_path)
        schedule, _ = registries.load_session_schedule(
            root / "registries/session_schedule_registry.json"
        )

        split_document = registries.build_split_registry(
            config, schedule=schedule, root=root, created_at="2026-09-02T00:00:00Z"
        )
        split_result = writers.write_json(root / "registries/split_registry.json", split_document)
        completeness_document = registries.build_completeness_policy(
            config, schedule=schedule, root=root, created_at="2026-09-02T00:00:00Z"
        )
        completeness_result = writers.write_json(
            root / "registries/completeness_policy.json", completeness_document
        )
        digests["split"] = split_result.sha256
        digests["split_fold"] = "DEFINED_NOT_BUILT"
        digests["completeness"] = completeness_result.sha256
        cls.config_path = _write_config(root, digests)
        cls.split_registry = registries.load_split_registry(
            root / "registries/split_registry.json"
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._temporary.cleanup()

    def _run(self, run_id: str | None = None, artifacts: str = "artifacts") -> Path:
        argv = [
            "build",
            "--config",
            str(self.config_path),
            "--root",
            str(self.root),
            "--artifacts-root",
            str(self.root / artifacts),
        ]
        if run_id is not None:
            argv += ["--run-id", run_id]
        self.assertEqual(cli.main(argv), 0)
        directories = sorted((self.root / artifacts).iterdir())
        return directories[-1]


class TestBuildStage(BuildStageFixture):
    def test_build_writes_every_artifact_with_a_sidecar(self) -> None:
        run_dir = self._run(artifacts="artifacts_main")
        for name in (
            "sample_ADVANC.parquet",
            "sample_KBANK.parquet",
            "features_ADVANC.parquet",
            "features_KBANK.parquet",
            "build_report.json",
            "run_manifest.json",
        ):
            with self.subTest(artifact=name):
                self.assertTrue((run_dir / name).exists())
                self.assertEqual(writers.verify_artifact(run_dir / name), writers.read_sidecar(run_dir / name))

    def test_sample_matches_the_registry_and_carries_no_banned_column(self) -> None:
        run_dir = self._run(artifacts="artifacts_rows")
        for symbol in SYMBOLS:
            frame = pd.read_parquet(run_dir / f"sample_{symbol}.parquet")
            counts = self.split_registry.counts[symbol]
            expected = sum(
                int(entry["n"]) for entry in counts.values() if entry["count_basis"] == "FULL_ELIGIBILITY"
            )
            self.assertEqual(len(frame), expected)
            # A banned name may exist as a *flag* column (schemas.py); what is
            # forbidden is its presence in the feature matrix (03a 5.13).
            assert_no_banned_features(feature_columns(frame.columns))
            self.assertTrue(feature_columns(frame.columns))
            self.assertNotIn("closing_label", frame.columns)
            # The information edge of every row is at or before its cutoff.
            self.assertTrue(bool((frame["feature_edge_ts"] <= frame["c_t"]).all()))
            # y is the arithmetic gap, in decimal, to the satang (protocol 4.6).
            for row in frame.head(20).itertuples(index=False):
                self.assertEqual(row.y, target.target_gap(row.P, row.L))

    def test_rebuild_is_byte_identical(self) -> None:
        first = self._run(artifacts="artifacts_a")
        second = self._run(artifacts="artifacts_b")
        for name in ("sample_ADVANC.parquet", "features_KBANK.parquet", "build_report.json"):
            with self.subTest(artifact=name):
                self.assertEqual(
                    writers.read_sidecar(first / name), writers.read_sidecar(second / name)
                )

    def test_manifest_has_every_required_field(self) -> None:
        run_dir = self._run(artifacts="artifacts_manifest")
        document = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
        manifest_module.validate_manifest(document)
        self.assertEqual(document["stage"], "build")
        self.assertEqual(document["cutoff"]["max_trade_date"], document["cutoff"]["seal_boundary"])
        self.assertIn("I1", document["hashes"]["inputs"])
        self.assertIn("completeness", document["hashes"]["registries"])
        self.assertNotIn("run_manifest.json", document["artifacts"])
        self.assertEqual(document["seeds"]["base_seed"], 3403)

    def test_run_id_cannot_be_reused(self) -> None:
        run_dir = self._run(artifacts="artifacts_once")
        with self.assertRaises(ArtifactExistsError):
            cli._dispatch(
                cli.build_parser().parse_args(
                    [
                        "build",
                        "--config",
                        str(self.config_path),
                        "--root",
                        str(self.root),
                        "--artifacts-root",
                        str(self.root / "artifacts_once"),
                        "--run-id",
                        run_dir.name,
                    ]
                ),
                None,
            )


class TestCliContract(unittest.TestCase):
    def test_unimplemented_stage_fails_closed(self) -> None:
        code = cli.main(["audit", "--config", "missing.yaml"])
        self.assertEqual(code, ContractError.exit_code)

    def test_build_refuses_a_parent_run(self) -> None:
        code = cli.main(
            ["build", "--config", "missing.yaml", "--parent-run-id", "20260901T000000Z-build-00000000"]
        )
        self.assertEqual(code, ContractError.exit_code)


class TestCorporateActionReconciliation(unittest.TestCase):
    """Protocol 3.3 rule 7 — a two-day benefit sign is one dividend event.

    SETSMART posts the XD sign on two consecutive business days while the amount
    source records one event on the first of them. Before the rule, the second
    day became an amount-less XD day, ``XD_UNKNOWN`` closed every daily feature
    whose window covered it (03a 5.4) and half of ``S1`` was imputed. The rule
    collapses the pair — and refuses to collapse anything it has not seen.
    """

    SEAM = date(2021, 2, 19)  # Friday; the Monday after is 2021-02-22

    @staticmethod
    def _sign(day: date) -> dict[str, object]:
        return {
            "symbol": "ADVANC",
            "event_type": "XD",
            "event_date": day.isoformat(),
            "amount": None,
            "verification_status": "OFFICIAL_SET_BENEFIT_SIGN",
        }

    @staticmethod
    def _dividend(day: date, amount: str) -> dict[str, object]:
        return {
            "symbol": "ADVANC",
            "event_type": "dividends",
            "event_date": day.isoformat(),
            "amount": amount,
            "verification_status": "UNVERIFIED_AGAINST_SET_LEDGER",
        }

    def test_two_day_sign_collapses_to_its_ex_date(self) -> None:
        echo = date(2021, 2, 22)
        actions = sample.corporate_actions(
            "ADVANC",
            [self._sign(self.SEAM), self._sign(echo), self._dividend(self.SEAM, "3.68")],
        )
        self.assertEqual(actions.official_dates, frozenset({self.SEAM}))
        self.assertEqual(actions.echo_dates, frozenset({echo}))

        first = actions.state(self.SEAM)
        self.assertTrue(first["is_xd"] and first["XD_OFFICIAL"])
        self.assertFalse(first["XD_UNKNOWN"])
        self.assertEqual(first["dividend"], 3.68)

        second = actions.state(echo)
        self.assertFalse(second["is_xd"])
        self.assertFalse(second["XD_UNKNOWN"])

    def test_a_pair_without_an_amount_still_fails_closed(self) -> None:
        echo = date(2021, 2, 22)
        actions = sample.corporate_actions(
            "ADVANC", [self._sign(self.SEAM), self._sign(echo)]
        )
        self.assertEqual(actions.official_dates, frozenset({self.SEAM, echo}))
        self.assertEqual(actions.echo_dates, frozenset())
        for day in (self.SEAM, echo):
            with self.subTest(day=day):
                self.assertTrue(actions.state(day)["XD_UNKNOWN"])

    def test_an_unfamiliar_cluster_shape_is_not_collapsed(self) -> None:
        days = [self.SEAM, date(2021, 2, 22), date(2021, 2, 23)]
        actions = sample.corporate_actions(
            "ADVANC", [self._sign(day) for day in days] + [self._dividend(self.SEAM, "3.68")]
        )
        self.assertEqual(actions.official_dates, frozenset(days))
        self.assertTrue(actions.state(days[2])["XD_UNKNOWN"])

    def test_signs_that_are_not_consecutive_are_separate_events(self) -> None:
        # 2021-04-12 and 2021-04-14 have a business day between them.
        first, later = date(2021, 4, 12), date(2021, 4, 14)
        actions = sample.corporate_actions(
            "ADVANC",
            [self._sign(first), self._sign(later), self._dividend(first, "1.00")],
        )
        self.assertEqual(actions.official_dates, frozenset({first, later}))
        self.assertTrue(actions.state(later)["XD_UNKNOWN"])

    def test_before_the_seam_a_dividend_event_is_the_proxy(self) -> None:
        early = date(2019, 8, 16)
        actions = sample.corporate_actions(
            "ADVANC",
            [
                self._sign(self.SEAM),
                self._sign(date(2021, 2, 22)),
                self._dividend(self.SEAM, "3.68"),
                self._dividend(early, "3.45"),
            ],
        )
        self.assertEqual(actions.official_from, self.SEAM)
        state = actions.state(early)
        self.assertTrue(state["is_xd"] and state["XD_UNVERIFIED"])
        self.assertFalse(state["XD_OFFICIAL"] or state["XD_UNKNOWN"])
        self.assertEqual(state["dividend"], 3.45)


class TestTargetAndTransforms(unittest.TestCase):
    def test_target_is_the_arithmetic_gap(self) -> None:
        self.assertEqual(target.target_gap(Decimal("253.00"), Decimal("252.25")), Decimal("0.75"))
        self.assertEqual(target.predicted_close(Decimal("252.25"), 0.754), Decimal("253.00"))

    def test_target_refuses_a_binary_float_price(self) -> None:
        with self.assertRaises(ContractError):
            target.target_gap(253.0, Decimal("252.25"))

    def test_tick_band_comes_from_the_price(self) -> None:
        self.assertEqual(target.tick_band(Decimal("199.50")), "TICK_0.50")
        self.assertEqual(target.tick_band(Decimal("200.00")), "TICK_1.00")

    def test_label_cannot_be_joined_twice(self) -> None:
        frame = pd.DataFrame({"symbol": ["KBANK"], "trade_date": [FIRST_DAY], "L": [Decimal("1.00")], "P": [Decimal("1.00")]})
        with self.assertRaises(ContractError):
            target.join_label(frame, frame, symbol="KBANK")

    def test_every_registered_feature_has_an_imputation_constant(self) -> None:
        repo = pipeline_paths.repo_root(Path(__file__))
        registry = registries.load_feature_registry(
            repo / "src/task3/versions3/docs/feature_registry.yaml"
        )
        transforms.assert_constants_cover(registry.ids())

    def test_a_transform_cannot_be_fitted_outside_its_fit_block(self) -> None:
        frame = pd.DataFrame(
            {
                "symbol": ["KBANK", "KBANK"],
                "trade_date": [FIRST_DAY, FIRST_DAY + timedelta(days=1)],
                "f1_loc_day": [0.4, 0.6],
            }
        )
        scope = transforms.FitScope(
            block_id="B01", symbol="KBANK", keys=frozenset({("KBANK", FIRST_DAY)})
        )
        fitted = transforms.fit_standardizer(frame, ["f1_loc_day"], scope)
        self.assertEqual(fitted.params["n_fit_rows"], 1)
        with self.assertRaises(ContractError):
            scope.assert_within(frame)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
