"""Training-only data quality audit for M1 (protocol §3, IMPLEMENTATION.md §3-§8).

The audit reads the bounded S1 snapshot, never the originals, and produces
ledgers plus proposals. It applies no threshold and writes no cleaned dataset:
`min_coverage`, the staleness rule and `label_lag` are outputs the owner has to
approve before anything downstream may use them.
"""

from .config import AuditConfig, load_config
from .reader import Blocker, ReadPlan, assert_snapshot_ready, open_unit, plan_read
from .report import CheckResult, new_run_dir, write_run

__all__ = ["AuditConfig", "load_config", "Blocker", "ReadPlan", "assert_snapshot_ready",
           "open_unit", "plan_read", "CheckResult", "new_run_dir", "write_run"]
