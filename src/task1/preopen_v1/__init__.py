"""Pre-market Task 1 workflow: use the latest completed session to predict the next."""

__all__ = ["load_bundle", "predict_preopen"]


def __getattr__(name):
    if name in __all__:
        from .predict import load_bundle, predict_preopen

        return {"load_bundle": load_bundle, "predict_preopen": predict_preopen}[name]
    raise AttributeError(name)
