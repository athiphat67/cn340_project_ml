"""M2 — pipeline and baseline (MILESTONES.md M2, protocol §5/§7/§8/§9).

The reference path: bounded load -> quality gate -> as-of features and target ->
chronological validation -> baselines and simple models -> metrics. Nothing here
searches hyperparameters, and nothing reads a row the read plan did not prove
was inside S1 before decoding it.
"""
