"""Layer L5 — one module per stage of the protocol 12.2 contract.

A stage is the only place that reads inputs, calls the pure layers and writes
artifacts. ``build`` is M4, ``audit`` is M5, and ``develop`` is M9; the
confirm/deploy stages join at M10 in the order of core_structure section 10.
"""

from __future__ import annotations

__all__ = ["audit", "build", "develop"]
