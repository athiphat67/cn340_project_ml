import json
import tempfile
import unittest
from pathlib import Path

from src.task1.summarize_results import build_summary


class ResultSummaryTests(unittest.TestCase):
    def test_builds_training_and_optimizer_index(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "task1"
            training = root / "training-v1"
            optimizer = root / "walk-forward-v1"
            training.mkdir(parents=True)
            optimizer.mkdir(parents=True)
            (training / "run_manifest.json").write_text(
                json.dumps(
                    {
                        "protocol": {
                            "test_evaluated": False,
                            "train_lookback_rows": 120,
                        },
                        "features": {"count": 16},
                        "input": {
                            "experiment_config_path": "experiment_overnight_gap.yaml"
                        },
                    }
                ),
                encoding="utf-8",
            )
            (training / "validation_metrics.csv").write_text(
                "symbol,model,selected,best_cv_score,validation_accuracy,"
                "validation_balanced_accuracy,validation_f1,selection_reasons\n"
                "KBANK,logistic_regression,True,0.61,0.67,0.70,0.63,passed\n",
                encoding="utf-8",
            )
            (optimizer / "run_manifest.json").write_text(
                json.dumps({"protocol": {"test_evaluated": False}}),
                encoding="utf-8",
            )
            (optimizer / "validation_summary.csv").write_text(
                "symbol,model,lookback_label,feature_count,"
                "cv_balanced_accuracy,cv_balanced_accuracy_std,"
                "validation_accuracy,validation_balanced_accuracy,validation_f1\n"
                "ADVANC,gradient_boosting,500,13,0.58,0.03,0.45,0.46,0.27\n",
                encoding="utf-8",
            )

            output = build_summary(root, root / "model_results")

            csv_text = (output / "model_results.csv").read_text(encoding="utf-8")
            readme_text = (output / "README.md").read_text(encoding="utf-8")
            self.assertIn("training-v1", csv_text)
            self.assertIn("walk-forward-v1", csv_text)
            self.assertIn(",500,", csv_text)
            self.assertIn("All evaluated candidates", readme_text)
            self.assertTrue((output / "by_symbol" / "KBANK.md").is_file())
            self.assertTrue((output / "by_model" / "logistic_regression.md").is_file())


if __name__ == "__main__":
    unittest.main()
