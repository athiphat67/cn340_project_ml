"""Layer L1 — the only layer allowed to touch the filesystem for inputs.

``build/`` and ``evaluate/`` receive frames as arguments and never read or write
files themselves (core_structure section 2), so every load, hash assertion and
artifact write goes through this package.
"""

from __future__ import annotations

__all__ = ["calendar", "loaders", "registries", "snapshot", "writers"]
