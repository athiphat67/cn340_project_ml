"""Registered point-in-time features for Task 3 v3 module M3.

The public feature functions live in the family modules and have exactly the
same names as the IDs in ``docs/feature_registry.yaml``.  Shared input and
output contracts live in :mod:`.registry`; no function reads files or global
state.
"""

from __future__ import annotations

from .registry import FeatureContext, FeatureValue

__all__ = ["FeatureContext", "FeatureValue"]
