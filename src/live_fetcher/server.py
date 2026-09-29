"""Compatibility import for :mod:`src.live_fetcher.operations.server`."""

from importlib import import_module as _import_module
import sys as _sys

_implementation = _import_module(".operations.server", __package__)
if __name__ == "__main__":
    import argparse

    argparse.ArgumentParser(description="Run the live fetcher HTTP server").parse_args()
    raise SystemExit(_implementation.main())
_sys.modules[__name__] = _implementation
