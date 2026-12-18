"""One place that turns slot reason/warning codes into short plain-English text for the dashboard.

Unknown codes are returned raw so nothing is hidden.
"""

from __future__ import annotations

_PREFIX_TEXT = {
    "input_coverage_missing": "No {arg} data yet for the window this model needs",
    "target_final_expected_m1_unobserved": "The previous session's final price bar is not stored yet",
    "final_m1_missing": "Some minute bars are missing; they are filled automatically",
    "outside_training_gate": "Fewer real bars than the model was trained on ({arg}); prediction still runs",
    "training_gate_check_unavailable": "Training-data check unavailable; prediction still runs",
    "task3_mt5_derived_daily_missing_or_d1_mismatch": "Daily history built from minute bars is incomplete",
    "authorized_incomplete_inputs": "Inputs incomplete but allowed for prediction",
    "input_gap": "Input data has a gap",
    "input_read_failed": "Could not read inputs from the database",
    "adapter_failed": "The model failed to run",
    "persistence_failed": "Saving the result failed",
    "source_policy": "Data source does not match the agreed contract",
}
_GATE_TEXT = {"too_few_observed": "under 90% real bars", "endpoint": "first or last bar missing"}


def describe(code: str | None) -> str | None:
    """Return plain-English text for a reason code like ``prefix:detail``; unknown codes come back raw."""
    if not code:
        return None
    text = str(code).strip()
    prefix, _, arg = text.partition(":")
    template = _PREFIX_TEXT.get(prefix)
    if template is None:
        return text
    if prefix == "outside_training_gate":
        code = arg.split(":")[0]
        arg = _GATE_TEXT.get("endpoint" if code.endswith("endpoint") else code, arg.replace("_", " "))
    elif prefix == "input_coverage_missing":
        arg = arg.split(":")[0] or "a required symbol"
    return template.format(arg=arg)
