"""T5 acceptance tests for Task 3 v3 module M4 — stage ``build`` end to end.

core_structure section 9 asks this layer to run the stage on a small fixture and
check the three things that make a build usable later: the artifacts and their
sidecars exist, ``run_manifest.json`` carries every field protocol 12.3 requires,
and a rebuild on the same inputs is byte-identical (protocol 4.10). The
no-overwrite rule of protocol 12.3 is checked on the same fixture.

The fixture itself lives in ``tests/fixtures/task3_v3/universe.py`` — stage
``audit`` (M5) runs against the same universe, and two generators that drifted
apart would make the two suites disagree about what a clean build looks like.

Run with ``python -m pytest tests/test_task3_v3_cli.py``.
"""

from __future__ import annotations

import json
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from fixtures.task3_v3 import universe
from src.task3.versions3.pipeline import cli, paths as pipeline_paths
from src.task3.versions3.pipeline.build import sample, target, transforms
from src.task3.versions3.pipeline.errors import ArtifactExistsError, ContractError
from src.task3.versions3.pipeline.govern import manifest as manifest_module
from src.task3.versions3.pipeline.io import registries, writers
from src.task3.versions3.pipeline.schemas import assert_no_banned_features, feature_columns

SYMBOLS = universe.SYMBOLS
FIRST_DAY = universe.FIRST_DAY


class BuildStageFixture(unittest.TestCase):
    """A synthetic repository the ``build`` stage can run against."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._temporary = TemporaryDirectory()
        repo = universe.build_repo(Path(cls._temporary.name))
        cls.repo = repo
        cls.root = repo.root
        cls.days = list(repo.days)
        cls.config_path = repo.config_path
        cls.split_registry = repo.split_registry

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
