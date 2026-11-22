import unittest

from src.task1.evaluate import classification_metrics, model_selection_key


class EvaluationTests(unittest.TestCase):
    def test_reports_fixed_even_odd_confusion_matrix_and_metrics(self):
        result = classification_metrics([0, 0, 1, 1], [0, 1, 1, 1])

        self.assertEqual(result["rows"], 4)
        self.assertAlmostEqual(result["accuracy"], 0.75)
        self.assertAlmostEqual(result["balanced_accuracy"], 0.75)
        self.assertAlmostEqual(result["precision"], 2 / 3)
        self.assertAlmostEqual(result["recall"], 1.0)
        self.assertEqual(result["confusion_matrix"]["labels"], ["Even", "Odd"])
        self.assertEqual(result["confusion_matrix"]["values"], [[1, 1], [0, 2]])

    def test_selection_key_uses_requested_primary_metric_first(self):
        metrics = {"accuracy": 0.8, "balanced_accuracy": 0.7, "f1": 0.6}
        self.assertEqual(
            model_selection_key(metrics, "balanced_accuracy"), (0.7, 0.6, 0.8)
        )

    def test_rejects_invalid_classes_and_empty_input(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            classification_metrics([], [])
        with self.assertRaisesRegex(ValueError, "classes"):
            classification_metrics([0, 2], [0, 1])


if __name__ == "__main__":
    unittest.main()
