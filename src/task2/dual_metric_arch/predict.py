"""Restore the exact ensemble and its final decision; never fit during restore."""
from __future__ import annotations

import joblib
import numpy as np

from .config import PROFILE
from .neural import ensemble_scores
from .training import linear_scores


def score_bundle(bundle: dict, raw):
    if bundle["profile"] != PROFILE or bundle["target"] != "next_session_morning_close_gt_open" or bundle["information_boundary"] != "completed_session":
        raise ValueError("incompatible target/profile/information boundary")
    if bundle["variant"].startswith("blend_"):
        cnn = score_bundle(bundle["cnn"], raw["cnn"])
        tabular = linear_scores(bundle["tabular"], raw["tabular"])
        return bundle["weight"] * cnn + (1 - bundle["weight"]) * tabular
    return ensemble_scores(bundle, bundle["preprocessor"].transform(raw))


def predict_bundle(path, raw):
    bundle = joblib.load(path)
    scores = score_bundle(bundle, raw)
    return scores, np.asarray(scores >= bundle["threshold"], dtype=int)
