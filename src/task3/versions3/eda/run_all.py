"""Run G0-G3 EDA (docs/04_eda_audit_plan_task3_v3.md, EDA-1 + EDA-2, pre-Phase-5).
Writes JSON per group to output/ and PNGs to figures/. Does not touch S2_SEALED.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import g0_contract
import g1_cutoff_mechanics
import g2_label_basis
import g3_target_distribution
import common as c


def main():
    print("== G0 contract ==")
    g0 = g0_contract.run()
    print("== G1 cutoff mechanics ==")
    g1 = g1_cutoff_mechanics.run()
    print("== G2 label & basis ==")
    g2 = g2_label_basis.run()
    print("== G3 target distribution (Zone A only) ==")
    g3 = g3_target_distribution.run()
    print("Done. JSON outputs in", c.OUT_DIR, "figures in", c.FIG_DIR)
    return g0, g1, g2, g3


if __name__ == "__main__":
    main()
