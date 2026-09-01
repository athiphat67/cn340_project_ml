"""Layer L5 — one module per stage of the protocol 12.2 contract.

A stage is the only place that reads inputs, calls the pure layers and writes
artifacts. ``build`` is M4; ``audit`` (M5), ``develop`` (M9) and the
confirm/deploy stages (M10) join later in the order of core_structure section 10.
"""

from __future__ import annotations

__all__ = ["build"]
