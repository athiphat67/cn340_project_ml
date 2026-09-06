"""Leakage gates and negative controls, layer L4 (core_structure section 2).

A gate is a **pure verdict**: it is handed frames, registries and hashes, and it
returns a :class:`~.report.GateResult`. It never reads a file it was not given a
path to, never writes one, and never raises on a finding — ``stages/audit.py``
writes ``gate_report.json`` and only then stops the run, because protocol 10.3
wants the evidence to outlive the failure.
"""
