"""Frozen Task 1 coursework handoff, with explicit development-only evidence."""

from .snapshot import build_snapshot

__all__ = ["load_bundle", "predict_features", "build_snapshot"]


def load_bundle(directory):
    from .predict import load_bundle as load
    return load(directory)


def predict_features(bundle, frame):
    from .predict import predict_features as predict
    return predict(bundle, frame)
