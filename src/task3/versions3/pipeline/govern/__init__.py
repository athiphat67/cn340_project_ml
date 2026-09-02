"""Layer L5 — governance records (core_structure section 2).

``manifest.py`` (M4) describes one run; ``ledger.py`` (M7) is the append-only
validation ledger. They stay separate modules on purpose: the manifest is
rewritten for every run, the ledger may never be rewritten at all
(core_structure section 10).
"""

from __future__ import annotations

__all__ = ["ledger", "manifest"]
