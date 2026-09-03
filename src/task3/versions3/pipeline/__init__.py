"""Task 3 v3 pipeline package — Phase 5-6 implementation.

Layer map, module ownership and build order: ``docs/core_structure.md``.
Scientific rules (target, cutoff, split, feature, metric) belong to
``docs/03_protocol_task3_v3.md`` and companions; nothing in this package may
restate or override them — on conflict the protocol wins and the affected work
stops (core_structure section 0).

This module must stay import-cheap: ``cli.main()`` calls ``runtime.enforce()``
before any heavy import (core_structure section 8), so the package root pulls in
nothing beyond the standard library.
"""

from __future__ import annotations

PROTOCOL_VERSION = "task3-v3"
TASK_ID = "task3"

__all__ = ["PROTOCOL_VERSION", "TASK_ID"]
