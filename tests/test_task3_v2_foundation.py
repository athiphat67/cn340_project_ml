import json
import tempfile
import unittest
from pathlib import Path


def setUpModule() -> None:
    """Skip when the pinned v2 datasets are absent.

    `data/final_data/` is gitignored, so a fresh checkout — CI included — has no
    pinned 30m artifacts to verify checksums against. These cases assert on the
    real released data and cannot run without it; the same convention is already
    used by `test_task3_p05_features.FeatureArtifactTests`.
    """
    if not (Path(__file__).resolve().parents[1] / "data" / "final_data").is_dir():
        raise unittest.SkipTest("pinned v2 datasets (data/final_data) are not present")


class TestTask3V2FoundationFreeze(unittest.TestCase):
    def test_foundation_runner_freezes_f0_through_f8_with_checksums(self):
        from src.task3.versions2.v2_foundation import run_foundation

        repo_root = Path(__file__).resolve().parents[1]
        test_already_used = bool(
            list(
                (repo_root / "data" / "processed" / "task3_30m").glob(
                    "**/features_test*"
                )
            )
        )
        with tempfile.TemporaryDirectory() as tmp:
            if test_already_used:
                with self.assertRaisesRegex(RuntimeError, "Foundation stopped at F5"):
                    run_foundation(
                        repo_root,
                        artifact_base=Path(tmp),
                        run_id="20260830T000000000020Z",
                    )
                return
            result = run_foundation(
                repo_root,
                artifact_base=Path(tmp),
                run_id="20260830T000000000020Z",
            )

            self.assertEqual(result["overall_status"], "FROZEN")
            manifest_path = Path(result["manifest"])
            manifest = json.loads(manifest_path.read_text())
            self.assertEqual(manifest["status"], "FROZEN")
            self.assertEqual(set(manifest["phases"]), {f"F{index}" for index in range(9)})
            self.assertEqual(manifest["phases"]["F3"]["status"], "PASS_WITH_WARNINGS")
            self.assertEqual(manifest["metric_freeze_status"], "FROZEN")
            self.assertTrue(manifest["all_artifacts_sha256_pinned"])
            self.assertTrue(manifest["code_sha256"])
            self.assertFalse(manifest["validation_values_accessed"])
            self.assertFalse(manifest["test_values_accessed"])
            self.assertEqual(manifest["next_allowed_phase"], "D1")


if __name__ == "__main__":
    unittest.main()
