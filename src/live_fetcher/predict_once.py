"""Compatibility import for :mod:`src.live_fetcher.operations.predict_once`."""

from importlib import import_module as _import_module
import sys as _sys

_implementation = _import_module(".operations.predict_once", __package__)
if __name__ == "__main__" and hasattr(_implementation, "main"):
    raise SystemExit(_implementation.main())
_sys.modules[__name__] = _implementation
