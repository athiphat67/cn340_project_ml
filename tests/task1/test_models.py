import unittest

from src.task1.models import (
    SUPPORTED_MODELS,
    build_estimator,
    prefixed_parameter_grid,
    unprefix_parameters,
)


class ModelFactoryTests(unittest.TestCase):
    def test_builds_every_approved_candidate_as_a_pipeline(self):
        for name in SUPPORTED_MODELS:
            with self.subTest(model=name):
                estimator = build_estimator(name, random_seed=42)
                self.assertIn("model", estimator.named_steps)

        self.assertIn(
            "scale",
            build_estimator("logistic_regression", random_seed=42).named_steps,
        )
        self.assertIn("scale", build_estimator("mlp", random_seed=42).named_steps)

    def test_mlp_disables_random_internal_validation_split(self):
        estimator = build_estimator("mlp", random_seed=42)
        self.assertFalse(estimator.named_steps["model"].early_stopping)
        self.assertEqual(estimator.named_steps["model"].random_state, 42)

    def test_parameter_grid_prefix_round_trip(self):
        source = {"C": [0.1, 1.0], "class_weight": [None, "balanced"]}
        prefixed = prefixed_parameter_grid(source)
        self.assertEqual(set(prefixed), {"model__C", "model__class_weight"})
        self.assertEqual(
            unprefix_parameters({"model__C": 1.0, "model__class_weight": None}),
            {"C": 1.0, "class_weight": None},
        )

    def test_rejects_unapproved_model_name(self):
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            build_estimator("future_model", random_seed=42)


if __name__ == "__main__":
    unittest.main()
