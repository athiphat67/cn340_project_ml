"""Blocking leakage gates ``T10-G0`` .. ``T10-G6`` (protocol 10.1).

Every function here answers one question and returns a
:class:`~.report.GateResult`; none of them raises on a finding, because the
report is the evidence protocol 10.3 asks for and a raised exception destroys
it. The stage writes the report first and stops afterwards.

Coverage advances as its subject becomes available:

``T10-G0`` / ``T10-G1``
    Full. They read the artifacts of the parent ``build`` run and the pinned
    registries, which both exist.
``T10-G2`` / ``T10-G6``
    Full, and they are the reason this module also owns the three input
    perturbations: the metamorphic claim is about *the build*, so the stage
    rebuilds the sample from perturbed inputs and hands the frames back here to
    be compared. Comparison policy lives in :data:`VARIANT_POLICY`; the
    perturbations themselves are pure frame transforms below.
``T10-G3``
    ``M6_SCOPE`` with a built fold registry: the fit-scope guard runs over all
    24 real blocks. :func:`gate_m7_fit_scope` adds fitted-baseline and model-hash
    checks under ``M7_SCOPE``; :func:`gate_m9_fit_scope` adds candidate model and
    transform artifacts under ``M9_SCOPE``. The audit path retains the synthetic
    ``M5_SCOPE`` path for pre-M6 fixtures.
``T10-G4``
    ``M6_SCOPE`` for registry-level V1-V8 and the OOF union;
    M7/M9 checks exact baseline/candidate prediction rows.
``T10-G5``
    ``M5_SCOPE``. Target arithmetic, rounding, tick band and the fallback ladder
    are all in the sample table; M7/M9 checks row-level prediction overrides.

The one soft stop of protocol 10.1 is :func:`correlation_audit` (``PS-G3`` of
Prediction Spec 7.1): a feature that *is* the answer stops the audit for a
lineage investigation instead of invalidating the run.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Mapping, Sequence

import pandas as pd

from ..build import target as target_module
from ..build.transforms import FitScope, fit_pca, fit_standardizer
from ..contracts import sha256_bytes, sha256_canonical, sha256_file
from ..errors import ContractError, Task3Error
from ..evaluate import baselines as baseline_module
from ..evaluate import folds as fold_module
from ..evaluate import models as candidate_module
from ..io.calendar import SessionSchedule, cutoff_for
from ..paths import parse_run_id
from ..schemas import (
    BANNED_FEATURE_COLUMNS,
    SAMPLE_FRAME,
    assert_no_banned_features,
    feature_columns,
)
from ..seal import ACCESS_PRE_SEAL, SEAL_BOUNDARY
from .report import (
    COVERAGE_FULL,
    COVERAGE_M5,
    COVERAGE_M6,
    COVERAGE_M7,
    COVERAGE_M9,
    GateCheck,
    GateResult,
    check,
    failed,
    not_applicable,
    passed,
    result,
)

GATE_CONTRACT = "T10-G0_CONTRACT"
GATE_CUTOFF = "T10-G1_CUTOFF"
GATE_INVARIANCE = "T10-G2_INVARIANCE"
GATE_FIT_SCOPE = "T10-G3_FIT_SCOPE"
GATE_TIME_SPLIT = "T10-G4_TIME_SPLIT"
GATE_TARGET = "T10-G5_TARGET_AND_FALLBACK"
GATE_REPRODUCIBILITY = "T10-G6_REPRODUCIBILITY"
GATE_LABEL_IDENTITY = "PS-G3_LABEL_IDENTITY"

#: Metamorphic variants of ``T10-G2``.
VARIANT_SEALED_APPENDED = "SEALED_ROWS_APPENDED"
VARIANT_PERTURBED = "PERTURBED_POST_CUTOFF"
VARIANT_DELETED = "DELETED_POST_CUTOFF"

#: Everything a prediction is a function of (protocol 4.6, 7.1): the key, the
#: information edge, the forecast origin and the feature matrix.
MODEL_INPUT_COLUMNS: tuple[str, ...] = ("symbol", "trade_date", "feature_edge_ts", "L")

#: Columns whose value may only move in one direction when information is
#: *removed*: hiding bars can make the pipeline refuse to model a day, never the
#: reverse (protocol 4.5, and the one-way property of ``day_states``).
ONE_WAY_COLUMNS: tuple[str, ...] = ("DATA_INCOMPLETE", "fallback_layer")

#: ``STRICT`` compares every column of the sample frame; ``ONE_WAY`` compares
#: what a prediction consumes and checks the direction of the rest.
VARIANT_POLICY: dict[str, str] = {
    VARIANT_SEALED_APPENDED: "STRICT",
    VARIANT_PERTURBED: "STRICT",
    VARIANT_DELETED: "ONE_WAY",
}

#: Thresholds of Prediction Spec 7.1 ``G3``.
LABEL_IDENTITY_TOLERANCE = 1e-9
LABEL_IDENTITY_MAX_RATE = 0.05
LABEL_CORRELATION_MAX = 0.60

#: Fixture prices used to prove the ``T10-G3`` perturbation is not vacuous.
_PERTURBATION_OFFSET = 97.0


# --------------------------------------------------------------------------
# Frame comparison
# --------------------------------------------------------------------------


def cell_text(value: Any) -> str:
    """Render one cell as text so two frames can be compared exactly.

    A sample frame that has been through Parquet comes back with the same values
    in different containers (``Decimal`` either way, but ``datetime64[us]``
    rather than ``[ns]``, ``string`` rather than ``object``). Comparing dtypes
    would report a difference where there is none, and comparing floats with a
    tolerance would hide the differences this module exists to find — so every
    value is rendered to its exact text and compared as text. ``repr`` is used
    for floats because it round-trips the binary value.

    A ``Decimal`` is normalised before it is rendered. Its *scale* is a property
    of the column it was stored in — ``179.95`` read back from a
    ``decimal128(38, 15)`` column is ``179.950000000000000`` — and a gate that
    called those two different would be reporting the Parquet schema, not the
    build.
    """
    if value is None:
        return "None"
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, Decimal):
        return "NaN" if value.is_nan() else format(value.normalize(), "f")
    if value is pd.NaT:
        return "NaT"
    return str(value)


def _keyed(frame: pd.DataFrame, columns: Sequence[str]) -> dict[tuple[str, str], dict[str, str]]:
    """Index the compared columns by ``(symbol, trade_date)``, as exact text."""
    wanted = [str(column) for column in columns]
    needed = list(dict.fromkeys(["symbol", "trade_date", *wanted]))
    rows: dict[tuple[str, str], dict[str, str]] = {}
    for record in frame.loc[:, needed].to_dict("records"):
        key = (str(record["symbol"]), str(record["trade_date"]))
        rows[key] = {name: cell_text(record[name]) for name in wanted}
    return rows


def first_difference(
    baseline: pd.DataFrame, candidate: pd.DataFrame, columns: Sequence[str]
) -> dict[str, Any] | None:
    """Return the first ``(key, column)`` where two frames disagree, or ``None``.

    The gate reports one key, not a diff: protocol 10.3 asks for the *first bad
    key*, and a run that produced a thousand of them is one finding.
    """
    left, right = _keyed(baseline, columns), _keyed(candidate, columns)
    missing = sorted(set(left) - set(right))
    if missing:
        return {"key": list(missing[0]), "column": "__row__", "expected": "present", "actual": "missing"}
    extra = sorted(set(right) - set(left))
    if extra:
        return {"key": list(extra[0]), "column": "__row__", "expected": "absent", "actual": "present"}
    for key in sorted(left):
        for column in columns:
            name = str(column)
            if left[key].get(name) != right[key].get(name):
                return {
                    "key": list(key),
                    "column": name,
                    "expected": left[key].get(name),
                    "actual": right[key].get(name),
                }
    return None


# --------------------------------------------------------------------------
# Input perturbations of T10-G2 (pure frame transforms)
# --------------------------------------------------------------------------


def append_sealed_rows(
    bars: pd.DataFrame,
    *,
    boundary: date = SEAL_BOUNDARY,
    n_days: int = 5,
    price: str = "9999.00",
) -> pd.DataFrame:
    """Return the bar frame with synthetic post-boundary days appended.

    This is the ``FULL`` side of the FULL-versus-TRUNCATED pair, built the only
    way it can honestly be built. The loaders push ``max_trade_date`` into the
    Parquet scan, so what the build receives is *already* the TRUNCATED input —
    comparing it with itself would prove nothing, and reading the real sealed
    rows to make a FULL one would open the seal to make a point about not
    opening it (protocol 3.9).

    So the sealed days are synthetic: the shape of the last real day, moved
    forward past the boundary, with every price replaced. They are structurally
    valid bars, because a day that reaches the availability gate must be; what
    differs is every value. A build that reaches forward for any reason —
    a lookback that indexes by position, a daily series assembled after the
    cutoff — moves, and the gate sees it.
    """
    frame = bars.copy().reset_index(drop=True)
    if frame.empty:
        return frame
    last_day = max(frame["trade_date"])
    template = frame.loc[frame["trade_date"] == last_day]
    appended: list[pd.DataFrame] = [frame]
    day = max(last_day, boundary)
    for _ in range(int(n_days)):
        day = day + timedelta(days=1)
        while day.weekday() >= 5:
            day = day + timedelta(days=1)
        block = template.copy()
        offset = pd.Timedelta(days=(day - last_day).days)
        block["trade_date"] = day
        for column in ("timestamp", "bar_end"):
            if column in block.columns:
                block[column] = block[column] + offset
        for column, delta in (("open", "0"), ("high", "1"), ("low", "-1"), ("close", "0")):
            if column not in block.columns:
                continue
            value = Decimal(price) + Decimal(delta)
            block[column] = value if block[column].dtype == object else float(value)
        appended.append(block)
    return pd.concat(appended, ignore_index=True)


def _post_cutoff_mask(bars: pd.DataFrame, schedule: SessionSchedule) -> pd.Series:
    cutoffs = pd.Series(
        [cutoff_for(day, schedule) for day in bars["trade_date"]], index=bars.index
    )
    return bars["bar_end"] > cutoffs


def perturb_post_cutoff(bars: pd.DataFrame, schedule: SessionSchedule) -> pd.DataFrame:
    """Replace the *prices* of every post-cutoff bar, keeping everything else.

    Three columns are deliberately not touched, and each for the same reason:
    ``bar_end``, ``timestamp`` and ``session`` are what
    :func:`~..io.calendar.observed_session_close` reads, and the observed close
    is the one piece of post-cutoff information protocol 3.6 uses on purpose —
    to *remove* a day through ``E4``. Rewriting them would not test a leak, it
    would build a different population, and the direction of that influence is
    already pinned by the one-way variant :func:`delete_post_cutoff`.

    What is left is the claim this variant exists to make: the answer itself.
    Every price after ``c_t`` — the closing-label bar included — becomes a
    number the build has never seen, and nothing in the sample may move.
    """
    frame = bars.copy().reset_index(drop=True)
    after = _post_cutoff_mask(frame, schedule)
    for column in ("open", "high", "low", "close"):
        if column not in frame.columns:
            continue
        replacement = (
            Decimal("-1.00") if frame[column].dtype == object else -1.0
        )
        frame.loc[after, column] = replacement
    return frame


def delete_post_cutoff(bars: pd.DataFrame, schedule: SessionSchedule) -> pd.DataFrame:
    """Delete every post-cutoff bar of a day that has at least one before it.

    A day whose bars *all* end after ``c_t`` keeps them. Removing them would
    delete the day from the trading-day calendar (protocol 3.2 derives the
    calendar from the presence of bars), and every lookback window after it
    would then be one day out of step — a different universe rather than the
    same one seen with less information. ``2021-04-01`` is exactly such a day:
    it has ``n_bars_before_cutoff = 0`` and it is why this rule is here.
    """
    frame = bars.copy().reset_index(drop=True)
    after = _post_cutoff_mask(frame, schedule)
    has_visible = frame.loc[~after, "trade_date"].unique()
    removable = after & frame["trade_date"].isin(set(has_visible))
    return frame.loc[~removable].copy().reset_index(drop=True)


# --------------------------------------------------------------------------
# T10-G0 — identity, schema and population
# --------------------------------------------------------------------------


def gate_contract(
    *,
    manifest: Mapping[str, Any],
    parent_run_id: str,
    run_dir: Any,
    sidecars: Mapping[str, str],
    verified_inputs: Mapping[str, str],
    registry_hashes: Mapping[str, str],
    samples: Mapping[str, pd.DataFrame],
    split_registry: Any,
    max_trade_date: date,
) -> GateResult:
    """Identity and schema of the artifacts this audit consumes (protocol 10.1).

    The recorded code hash is checked against the ``RUN_ID`` it is embedded in
    rather than against the code running now: this stage *is* new code, so
    demanding equality would fail every audit of a build made before it. What
    must hold is that the build's own identity is internally consistent and that
    every artifact still hashes to what the manifest recorded.
    """
    checks: list[GateCheck] = []

    checks.append(
        check(
            str(manifest.get("run_id")) == parent_run_id,
            "manifest_is_the_parent_run",
            expected=parent_run_id,
            actual=manifest.get("run_id"),
            first_bad_key="run_id",
        )
    )
    _, _, code_token = parse_run_id(parent_run_id)
    code_hash = str(manifest.get("hashes", {}).get("code", ""))
    checks.append(
        check(
            code_hash.startswith(code_token),
            "code_hash_matches_the_run_id",
            expected=f"{code_token}...",
            actual=code_hash[:16],
            first_bad_key="hashes.code",
        )
    )

    for name, digest in sorted(dict(manifest.get("artifacts") or {}).items()):
        path = run_dir / name
        actual = sha256_file(path) if path.is_file() else "MISSING"
        checks.append(
            check(
                actual == digest,
                f"artifact_hash::{name}",
                expected=digest,
                actual=actual,
                first_bad_key=name,
            )
        )
        # The sidecar is what the *next* stage verifies before it reads a file
        # (protocol 12.3), so a manifest and a sidecar that disagree is a
        # finding even when the bytes on disk match one of them.
        checks.append(
            check(
                dict(sidecars).get(name) == digest,
                f"artifact_sidecar::{name}",
                expected=digest,
                actual=dict(sidecars).get(name),
                first_bad_key=name,
            )
        )

    recorded_inputs = dict(manifest.get("hashes", {}).get("inputs") or {})
    for name, digest in sorted(dict(verified_inputs).items()):
        checks.append(
            check(
                recorded_inputs.get(name) == digest,
                f"input_pin::{name}",
                expected=digest,
                actual=recorded_inputs.get(name),
                first_bad_key=name,
            )
        )
    recorded_registries = dict(manifest.get("hashes", {}).get("registries") or {})
    for name, digest in sorted(dict(registry_hashes).items()):
        checks.append(
            check(
                recorded_registries.get(name) == digest,
                f"registry_pin::{name}",
                expected=digest,
                actual=recorded_registries.get(name),
                first_bad_key=name,
            )
        )

    cutoff_block = dict(manifest.get("cutoff") or {})
    checks.append(
        check(
            cutoff_block.get("access") == ACCESS_PRE_SEAL,
            "build_stayed_outside_the_seal",
            expected=ACCESS_PRE_SEAL,
            actual=cutoff_block.get("access"),
            first_bad_key="cutoff.access",
        )
    )

    for symbol in sorted(samples):
        frame = samples[symbol]
        try:
            SAMPLE_FRAME.validate(frame)
            checks.append(passed(f"schema::{symbol}", expected=SAMPLE_FRAME.name))
        except Task3Error as error:
            record = error.to_record()
            checks.append(
                failed(
                    f"schema::{symbol}",
                    expected=record["expected"],
                    actual=record["actual"],
                    first_bad_key=record["first_bad_key"],
                    note=record["message"],
                )
            )

        latest = max(frame["trade_date"])
        checks.append(
            check(
                latest <= max_trade_date,
                f"seal_bound::{symbol}",
                expected=f"max(trade_date) <= {max_trade_date.isoformat()}",
                actual=str(latest),
                first_bad_key=symbol,
            )
        )

        counts = dict(split_registry.counts.get(symbol, {}))
        built = frame["split_id"].astype(str).value_counts().to_dict()
        for split_id, entry in sorted(counts.items()):
            if str(entry.get("count_basis")) != "FULL_ELIGIBILITY":
                continue
            checks.append(
                check(
                    int(built.get(split_id, 0)) == int(entry["n"]),
                    f"row_count::{symbol}::{split_id}",
                    expected=int(entry["n"]),
                    actual=int(built.get(split_id, 0)),
                    first_bad_key=[symbol, split_id],
                )
            )

        misplaced = [
            [str(row.symbol), str(row.trade_date), str(row.split_id)]
            for row in frame.itertuples(index=False)
            if split_registry.split_for(row.trade_date) != str(row.split_id)
        ]
        checks.append(
            check(
                not misplaced,
                f"split_id_from_registry::{symbol}",
                expected="split_id == split_registry.split_for(trade_date)",
                actual=len(misplaced),
                first_bad_key=None if not misplaced else misplaced[0],
            )
        )

    return result(
        GATE_CONTRACT,
        checks,
        coverage=COVERAGE_FULL,
        evidence={
            "parent_run_id": parent_run_id,
            "n_artifacts": len(dict(manifest.get("artifacts") or {})),
            "symbols": sorted(samples),
            "n_rows": {symbol: int(len(frame)) for symbol, frame in sorted(samples.items())},
        },
    )


# --------------------------------------------------------------------------
# T10-G1 — point in time
# --------------------------------------------------------------------------


def gate_cutoff(
    *,
    samples: Mapping[str, pd.DataFrame],
    features: Mapping[str, pd.DataFrame],
    schedule: SessionSchedule,
    feature_registry: Any = None,
) -> GateResult:
    """Every value in the sample was knowable at ``c_t`` (protocol 10.1).

    This gate is also the one ``NC1`` fires its canaries at, which is why it
    takes frames rather than paths and never raises: a canary is only proof if
    the gate can be *observed* rejecting it.
    """
    checks: list[GateCheck] = []
    registered = None if feature_registry is None else set(feature_registry.ids())

    for symbol in sorted(samples):
        frame = samples[symbol]
        columns = set(str(column) for column in frame.columns)

        if not {"feature_edge_ts", "c_t"} <= columns:
            checks.append(
                failed(
                    f"row_edge::{symbol}",
                    expected=["feature_edge_ts", "c_t"],
                    actual=sorted(columns),
                    first_bad_key=symbol,
                    note="the audit column c_t is what makes this gate checkable",
                )
            )
            continue

        late = frame.loc[frame["feature_edge_ts"] > frame["c_t"]]
        checks.append(
            check(
                late.empty,
                f"row_edge::{symbol}",
                expected="feature_edge_ts <= c_t",
                actual=int(len(late)),
                first_bad_key=None
                if late.empty
                else [symbol, str(late.iloc[0]["trade_date"]), str(late.iloc[0]["feature_edge_ts"])],
            )
        )

        scheduled = pd.Series(
            [cutoff_for(day, schedule) for day in frame["trade_date"]], index=frame.index
        )
        drift = frame.loc[pd.Series(
            [cell_text(a) != cell_text(b) for a, b in zip(frame["c_t"], scheduled)],
            index=frame.index,
        )]
        checks.append(
            check(
                drift.empty,
                f"cutoff_from_schedule::{symbol}",
                expected="c_t == min(15:59, scheduled_close - 10m) from the registry",
                actual=int(len(drift)),
                first_bad_key=None if drift.empty else [symbol, str(drift.iloc[0]["trade_date"])],
                note="a cutoff derived from the bars would move when bars move",
            )
        )

        matrix = feature_columns(frame.columns)
        try:
            assert_no_banned_features(matrix)
            checks.append(passed(f"banned_columns::{symbol}", expected="none present"))
        except Task3Error as error:
            record = error.to_record()
            checks.append(
                failed(
                    f"banned_columns::{symbol}",
                    expected="no banned column in the feature matrix",
                    actual=record["actual"],
                    first_bad_key=record["first_bad_key"],
                    note=record["message"],
                )
            )
        leaked = sorted(columns & (BANNED_FEATURE_COLUMNS - set(SAMPLE_FRAME.declared)))
        checks.append(
            check(
                not leaked and "closing_label" not in columns,
                f"undeclared_banned_column::{symbol}",
                expected="only declared audit and flag columns",
                actual=leaked or ("closing_label" if "closing_label" in columns else []),
                first_bad_key=None if not leaked else leaked[0],
            )
        )
        if registered is not None:
            unregistered = sorted(set(matrix) - registered)
            checks.append(
                check(
                    not unregistered,
                    f"features_are_registered::{symbol}",
                    expected="every feature column is in the feature registry",
                    actual=unregistered,
                    first_bad_key=None if not unregistered else unregistered[0],
                )
            )

        raw = features.get(symbol)
        if raw is None:
            checks.append(
                failed(
                    f"feature_edge::{symbol}",
                    expected="features_<symbol>.parquet",
                    actual="missing",
                    first_bad_key=symbol,
                )
            )
            continue
        lookup = dict(
            zip(frame["trade_date"].astype(str), frame["c_t"])
        )
        limits = pd.to_datetime(
            pd.Series(
                [lookup.get(day) for day in raw["trade_date"].astype(str)],
                index=raw.index,
            )
        )
        worst: list[Any] | None = None
        n_late = 0
        for column in [str(name) for name in raw.columns if str(name).endswith("__edge_ts")]:
            edges = pd.to_datetime(raw[column])
            late_mask = edges.notna() & limits.notna() & (edges > limits)
            n_late += int(late_mask.sum())
            if worst is None and bool(late_mask.any()):
                index = raw.index[late_mask][0]
                worst = [
                    symbol,
                    str(raw.at[index, "trade_date"]),
                    column,
                    str(edges[index]),
                    str(limits[index]),
                ]
        checks.append(
            check(
                n_late == 0,
                f"feature_edge::{symbol}",
                expected="every per-feature edge_ts <= c_t",
                actual=n_late,
                first_bad_key=worst,
            )
        )

    return result(
        GATE_CUTOFF,
        checks,
        coverage=COVERAGE_FULL,
        evidence={"symbols": sorted(samples)},
    )


# --------------------------------------------------------------------------
# PS-G3 — label identity (soft stop)
# --------------------------------------------------------------------------


def correlation_audit(samples: Mapping[str, pd.DataFrame]) -> GateResult:
    """Prediction Spec 7.1 ``G3``: is a feature the answer? (soft stop)

    Two statistics per feature: how often it *is* the official close, and how
    much of the target gap it explains. Both stop the audit for a lineage
    investigation; neither invalidates the run on its own (protocol 10.1).
    """
    checks: list[GateCheck] = []
    findings: dict[str, Any] = {}
    for symbol in sorted(samples):
        frame = samples[symbol]
        matrix = feature_columns(frame.columns)
        if not matrix or "P" not in frame.columns or "y" not in frame.columns:
            checks.append(
                failed(
                    f"inputs::{symbol}",
                    expected=["feature columns", "P", "y"],
                    actual=sorted(str(name) for name in frame.columns)[:8],
                    first_bad_key=symbol,
                )
            )
            continue
        close = frame["P"].map(float)
        gap = frame["y"].map(float)
        identity: dict[str, float] = {}
        correlation: dict[str, float] = {}
        for name in matrix:
            values = frame[name].astype("float64")
            identity[name] = float((values - close).abs().lt(LABEL_IDENTITY_TOLERANCE).mean())
            # A constant feature has no correlation to compute; asking for one
            # divides by a zero standard deviation. It carries no information
            # about the target either, so it is reported as 0.0 — and the build
            # report already lists it under ``zero_variance_features``.
            corr = float("nan") if values.nunique(dropna=False) <= 1 else values.corr(gap)
            correlation[name] = 0.0 if pd.isna(corr) else float(corr)
        loud = sorted(name for name, rate in identity.items() if rate > LABEL_IDENTITY_MAX_RATE)
        explained = sorted(
            name for name, value in correlation.items() if abs(value) > LABEL_CORRELATION_MAX
        )
        checks.append(
            check(
                not loud,
                f"label_identity::{symbol}",
                expected=f"Pr[|f - P| < 1e-9] <= {LABEL_IDENTITY_MAX_RATE}",
                actual={name: identity[name] for name in loud},
                first_bad_key=None if not loud else [symbol, loud[0]],
            )
        )
        checks.append(
            check(
                not explained,
                f"target_correlation::{symbol}",
                expected=f"|corr(f, y)| <= {LABEL_CORRELATION_MAX}",
                actual={name: correlation[name] for name in explained},
                first_bad_key=None if not explained else [symbol, explained[0]],
            )
        )
        findings[symbol] = {
            "max_identity_rate": max(identity.values()),
            "max_abs_correlation": max(abs(value) for value in correlation.values()),
            "argmax_correlation": max(correlation, key=lambda name: abs(correlation[name])),
        }
    return result(
        GATE_LABEL_IDENTITY,
        checks,
        soft=True,
        coverage=COVERAGE_FULL,
        evidence={
            "rule": "Prediction Spec 7.1 G3; soft stop per protocol 10.1",
            "disposition_required_from": "owner, with a documented economic reason",
            "summary": findings,
        },
    )


# --------------------------------------------------------------------------
# T10-G2 / T10-G6 — metamorphic invariance and deterministic replay
# --------------------------------------------------------------------------


def gate_invariance(
    *,
    baseline: Mapping[str, pd.DataFrame],
    variants: Mapping[str, Mapping[str, Any]],
    n_days: Mapping[str, int] | None = None,
) -> GateResult:
    """FULL vs perturbed input: the build must not move (protocol 10.1).

    ``variants[name][symbol]`` is the rebuilt sample frame, or a dict describing
    the error that stopped the rebuild — a build that *fails* on a perturbation
    it should not have noticed is itself a finding, so it is reported as one
    instead of propagating.
    """
    checks: list[GateCheck] = []
    for name in sorted(variants):
        policy = VARIANT_POLICY.get(name, "STRICT")
        for symbol in sorted(baseline):
            reference = baseline[symbol]
            candidate = variants[name].get(symbol)
            if not isinstance(candidate, pd.DataFrame):
                checks.append(
                    failed(
                        f"{name}::{symbol}",
                        expected="a rebuilt sample",
                        actual=candidate,
                        first_bad_key=[name, symbol],
                        note="the build stopped on data it is not allowed to see",
                    )
                )
                continue
            if policy == "STRICT":
                columns = [str(column) for column in reference.columns]
                difference = first_difference(reference, candidate, columns)
                checks.append(
                    check(
                        difference is None,
                        f"{name}::{symbol}",
                        expected="every column identical",
                        actual=difference,
                        first_bad_key=None if difference is None else difference["key"],
                    )
                )
                continue

            columns = [
                *MODEL_INPUT_COLUMNS,
                *feature_columns(reference.columns),
            ]
            difference = first_difference(reference, candidate, columns)
            checks.append(
                check(
                    difference is None,
                    f"{name}::{symbol}::model_inputs",
                    expected="key, information edge, L and every feature identical",
                    actual=difference,
                    first_bad_key=None if difference is None else difference["key"],
                )
            )
            checks.append(_one_way_check(name, symbol, reference, candidate))
    return result(
        GATE_INVARIANCE,
        checks,
        coverage=COVERAGE_FULL,
        evidence={
            "variants": {name: VARIANT_POLICY.get(name, "STRICT") for name in sorted(variants)},
            "n_days": dict(n_days or {}),
            "one_way_columns": list(ONE_WAY_COLUMNS),
        },
    )


def _one_way_check(
    name: str, symbol: str, reference: pd.DataFrame, candidate: pd.DataFrame
) -> GateCheck:
    """Removing information may only refuse a row, never improve one (4.5)."""
    left = reference.set_index([reference["symbol"].astype(str), reference["trade_date"].astype(str)])
    right = candidate.set_index([candidate["symbol"].astype(str), candidate["trade_date"].astype(str)])
    shared = [key for key in left.index if key in set(right.index)]
    for column in ONE_WAY_COLUMNS:
        if column not in left.columns or column not in right.columns:
            continue
        before = left.loc[shared, column].astype("int64")
        after = right.loc[shared, column].astype("int64")
        backwards = [key for key, value in (after - before).items() if value < 0]
        if backwards:
            return failed(
                f"{name}::{symbol}::one_way",
                expected=f"{column} never decreases when information is removed",
                actual=len(backwards),
                first_bad_key=list(backwards[0]),
            )
    return passed(
        f"{name}::{symbol}::one_way",
        expected=f"{', '.join(ONE_WAY_COLUMNS)} never decrease",
        actual=len(shared),
    )


def gate_reproducibility(
    *,
    replays: Mapping[str, Mapping[str, Any]],
    recorded: Mapping[str, str],
) -> GateResult:
    """Same inputs, same code, same bytes (protocol 10.1, 12.1).

    ``replays[artifact] = {"sha256": ..., "frame_equal": bool, ...}`` is produced
    by the stage, which rebuilds the sample and writes it with the same writer
    the build used. Comparing the *file* digest is what makes this a replay and
    not just an equality of frames.
    """
    checks: list[GateCheck] = []
    for name in sorted(replays):
        entry = dict(replays[name])
        expected = recorded.get(name)
        checks.append(
            check(
                expected is not None and entry.get("sha256") == expected,
                f"replay_hash::{name}",
                expected=expected,
                actual=entry.get("sha256"),
                first_bad_key=name,
                note=str(entry.get("note", "")),
            )
        )
    return result(
        GATE_REPRODUCIBILITY,
        checks,
        coverage=COVERAGE_FULL,
        evidence={"artifacts": sorted(replays), "rule": "protocol 4.10, 12.1"},
    )


# --------------------------------------------------------------------------
# T10-G3 — fit scope
# --------------------------------------------------------------------------


def gate_fit_scope(
    *,
    samples: Mapping[str, pd.DataFrame],
    block_size: int = 60,
    fold_section: Mapping[str, Any] | None = None,
) -> GateResult:
    """A learned parameter may only come from its own training partition (4.8).

    The fit blocks of 03b arrive with M6, so this gate cuts two synthetic blocks
    out of the sample and asks the three questions that do not need a fold table:
    a fit refuses rows outside its scope, a perturbation of everything outside
    the training partition leaves the parameters bit-identical, and fitting one
    block cannot change what another block fits. ``coverage`` says ``M5_SCOPE``
    so that nobody reads this as the full audit of protocol 10.1.
    """
    if fold_section is not None:
        return _gate_fit_scope_m6(samples=samples, fold_section=fold_section)

    checks: list[GateCheck] = []
    evidence: dict[str, Any] = {}
    for symbol in sorted(samples):
        frame = samples[symbol].reset_index(drop=True)
        matrix = list(feature_columns(frame.columns))
        if len(frame) < 3 * block_size or not matrix:
            checks.append(
                failed(
                    f"sample_is_large_enough::{symbol}",
                    expected=f">= {3 * block_size} rows and at least one feature",
                    actual=[int(len(frame)), len(matrix)],
                    first_bad_key=symbol,
                )
            )
            continue

        first = _scope(frame, symbol, "B01", 0, block_size)
        second = _scope(frame, symbol, "B02", block_size, block_size)
        outside = frame.iloc[2 * block_size :]

        baseline = fit_standardizer(frame, matrix, first)
        digest = sha256_canonical(baseline.params)

        perturbed = frame.copy()
        tail = perturbed.index[block_size:]
        for column in matrix:
            perturbed.loc[tail, column] = perturbed.loc[tail, column] + _PERTURBATION_OFFSET
        for column in ("y", "P"):
            if column in perturbed.columns:
                perturbed.loc[tail, column] = target_module.round2(
                    Decimal(str(_PERTURBATION_OFFSET))
                )
        after = fit_standardizer(perturbed, matrix, first)
        checks.append(
            check(
                sha256_canonical(after.params) == digest,
                f"perturbation_outside_train::{symbol}",
                expected=digest,
                actual=sha256_canonical(after.params),
                first_bad_key=symbol,
                note=f"{len(tail)} rows outside the training partition were perturbed",
            )
        )

        # The control: the same perturbation *inside* the training partition
        # must move the parameters, or the check above proves nothing.
        inside = frame.copy()
        head = inside.index[:block_size]
        for column in matrix:
            inside.loc[head, column] = inside.loc[head, column] + _PERTURBATION_OFFSET
        moved = fit_standardizer(inside, matrix, first)
        checks.append(
            check(
                sha256_canonical(moved.params) != digest,
                f"perturbation_inside_train_is_visible::{symbol}",
                expected="parameters change",
                actual="unchanged",
                first_bad_key=symbol,
                note="control: proves the invariance above is not vacuous",
            )
        )

        second_alone = sha256_canonical(fit_standardizer(frame, matrix, second).params)
        _ = fit_standardizer(frame, matrix, first)
        second_after = sha256_canonical(fit_standardizer(frame, matrix, second).params)
        checks.append(
            check(
                second_alone == second_after,
                f"no_state_across_blocks::{symbol}",
                expected=second_alone,
                actual=second_after,
                first_bad_key=symbol,
            )
        )

        try:
            first.assert_within(outside)
            caught = False
        except ContractError:
            caught = True
        checks.append(
            check(
                caught,
                f"fit_rows_within_scope::{symbol}",
                expected="a row outside the fit block is refused",
                actual="accepted" if not caught else "refused",
                first_bad_key=symbol,
            )
        )

        try:
            fit_pca(frame, matrix, first, config_id="H-M1", n_components=2, random_state=0)
            restricted = False
        except ContractError:
            restricted = True
        checks.append(
            check(
                restricted,
                f"pca_is_restricted_to_one_config::{symbol}",
                expected="PCA refused outside H-M2",
                actual="allowed" if not restricted else "refused",
                first_bad_key=symbol,
            )
        )
        evidence[symbol] = {
            "block_size": block_size,
            "fit_scope_sha256": first.sha256,
            "n_features": len(matrix),
        }

    return result(
        GATE_FIT_SCOPE,
        checks,
        coverage=COVERAGE_M5,
        deferred=(
            "scaler/PCA/threshold audit over the real 24 fit blocks (M6)",
            "prediction-window label perturbation against a fitted model (M7)",
        ),
        evidence=evidence,
    )


def _gate_fit_scope_m6(
    *, samples: Mapping[str, pd.DataFrame], fold_section: Mapping[str, Any]
) -> GateResult:
    """Exercise the transform guard over all 24 real M6 fit blocks."""
    checks: list[GateCheck] = []
    evidence: dict[str, Any] = {}
    blocks = tuple(fold_section.get("fit_blocks") or ())
    checks.append(
        check(
            len(blocks) == 24,
            "registered_fit_block_count",
            expected=24,
            actual=len(blocks),
            first_bad_key="fit_blocks",
        )
    )
    if not blocks:
        return result(
            GATE_FIT_SCOPE,
            checks,
            coverage=COVERAGE_M6,
            deferred=("fitted model checks (M7)",),
            evidence={"n_fit_blocks": 0},
        )
    for symbol in sorted(samples):
        frame = samples[symbol].reset_index(drop=True)
        matrix = list(feature_columns(frame.columns))
        if not matrix:
            checks.append(
                failed(
                    f"feature_matrix::{symbol}",
                    expected="at least one registered feature",
                    actual=0,
                    first_bad_key=symbol,
                )
            )
            continue
        scope_hashes: dict[str, str] = {}
        for block in blocks:
            prediction = fold_module.prediction_partition(frame, block)
            checks.append(
                check(
                    len(prediction) == int(block["n_predict"]),
                    f"prediction_population::{symbol}::{block['block_id']}",
                    expected=int(block["n_predict"]),
                    actual=int(len(prediction)),
                    first_bad_key=[symbol, block["block_id"]],
                )
            )
            for variant in ("A", "B"):
                allowed_splits = {fold_module.S1} if variant == "B" else {
                    fold_module.S0,
                    fold_module.S1,
                }
                train_end = date.fromisoformat(str(block["train_end"]))
                population = frame.loc[
                    frame["split_id"].astype(str).isin(allowed_splits)
                    & frame["trade_date"].le(train_end)
                ]
                expected_population = (
                    int(block["n_train_model_b"])
                    if variant == "B"
                    else int(block["n_train_model_a"][symbol])
                )
                checks.append(
                    check(
                        len(population) == expected_population,
                        f"training_population::{symbol}::{block['block_id']}::{variant}",
                        expected=expected_population,
                        actual=int(len(population)),
                        first_bad_key=[symbol, block["block_id"], variant],
                    )
                )
                scope = fold_module.fit_scope(frame, block, model_variant=variant)
                training = fold_module.training_partition(
                    frame, block, model_variant=variant
                )
                baseline = fit_standardizer(frame, matrix, scope)
                digest = sha256_canonical(baseline.params)

                perturbed = frame.copy()
                outside = pd.Series(
                    [
                        (str(row.symbol), row.trade_date) not in scope.keys
                        for row in perturbed.itertuples(index=False)
                    ],
                    index=perturbed.index,
                )
                for column in matrix:
                    perturbed.loc[outside, column] = (
                        perturbed.loc[outside, column].astype("float64")
                        + _PERTURBATION_OFFSET
                    )
                for column in ("y", "P"):
                    if column in perturbed.columns:
                        perturbed.loc[outside, column] = Decimal(
                            str(_PERTURBATION_OFFSET)
                        )
                after = fit_standardizer(perturbed, matrix, scope)
                checks.append(
                    check(
                        sha256_canonical(after.params) == digest,
                        f"outside_scope_invariance::{symbol}::{block['block_id']}::{variant}",
                        expected=digest,
                        actual=sha256_canonical(after.params),
                        first_bad_key=[symbol, block["block_id"], variant],
                    )
                )
                try:
                    scope.assert_within(training)
                    contained = True
                except ContractError:
                    contained = False
                checks.append(
                    check(
                        contained,
                        f"fit_rows_within_scope::{symbol}::{block['block_id']}::{variant}",
                        expected="all fit-row keys are in the block training partition",
                        actual="contained" if contained else "outside row accepted",
                        first_bad_key=[symbol, block["block_id"], variant],
                    )
                )
                required_fit_rows = (
                    int(fold_section["policy"]["sample_size"]["minimum_required_rows"])
                )
                checks.append(
                    check(
                        len(training) >= required_fit_rows,
                        f"sample_size::{symbol}::{block['block_id']}::{variant}",
                        expected=f">= {required_fit_rows}",
                        actual=int(len(training)),
                        first_bad_key=[symbol, block["block_id"], variant],
                    )
                )
                scope_hashes[f"{block['block_id']}::{variant}"] = scope.sha256

        # PCA is the other learned transform available before M7. One real
        # block is sufficient: the same FitScope implementation guards all 24.
        first = blocks[0]
        pca_scope = fold_module.fit_scope(frame, first, model_variant="B")
        n_components = min(2, len(matrix))
        pca = fit_pca(
            frame,
            matrix,
            pca_scope,
            config_id="H-M2",
            n_components=n_components,
            random_state=0,
        )
        checks.append(
            check(
                pca.scope_sha256 == pca_scope.sha256,
                f"pca_scope::{symbol}",
                expected=pca_scope.sha256,
                actual=pca.scope_sha256,
                first_bad_key=symbol,
            )
        )
        evidence[symbol] = {
            "n_fit_blocks": len(blocks),
            "n_scopes": len(scope_hashes),
            "scope_sha256": scope_hashes,
            "n_features": len(matrix),
            "fallback_rows_excluded_from_fit": int(
                frame.loc[
                    frame["split_id"].astype(str).isin({fold_module.S0, fold_module.S1}),
                    "fallback_layer",
                ].astype("int64").gt(1).sum()
            ),
        }

    return result(
        GATE_FIT_SCOPE,
        checks,
        coverage=COVERAGE_M6,
        deferred=(
            "threshold and coefficient hashes when M7 creates fitted models",
            "prediction-window label perturbation against a fitted model (M7)",
        ),
        evidence=evidence,
    )


def _scope(frame: pd.DataFrame, symbol: str, block_id: str, start: int, size: int) -> FitScope:
    rows = frame.iloc[start : start + size]
    return FitScope(
        block_id=block_id,
        symbol=symbol,
        keys=frozenset(
            (str(row.symbol), row.trade_date) for row in rows.itertuples(index=False)
        ),
    )


# --------------------------------------------------------------------------
# T10-G4 / T10-G5
# --------------------------------------------------------------------------


def gate_time_split(
    *,
    fold_state: str | None = None,
    fold_section: Mapping[str, Any] | None = None,
    samples: Mapping[str, pd.DataFrame] | None = None,
) -> GateResult:
    """Validate the M6 fold structure, chronology and exact OOF population."""
    if fold_section is None or samples is None:
        return not_applicable(
            GATE_TIME_SPLIT,
            reason="V1-V8 and the 510-row OOF union need the fold registry",
            owner="M6",
            evidence={"fold_registry_state": fold_state},
        )
    eligible = {
        symbol: tuple(
            sorted(
                frame.loc[
                    frame["split_id"].astype(str).eq(fold_module.S1), "trade_date"
                ].tolist()
            )
        )
        for symbol, frame in sorted(samples.items())
    }
    assertions = fold_module.evaluate_assertions(fold_section, eligible)
    checks = [
        check(
            assertion.passed,
            assertion_id,
            expected=assertion.expected,
            actual=assertion.actual,
            first_bad_key=assertion.first_bad_key,
            note=assertion.note,
        )
        for assertion_id, assertion in sorted(assertions.items())
    ]
    return result(
        GATE_TIME_SPLIT,
        checks,
        coverage=COVERAGE_M6,
        deferred=(
            "V2 learned-artifact edge timestamps (M7)",
            "A/B/baseline/candidate prediction-row parity (M7)",
        ),
        evidence={
            "fold_registry_state": fold_module.FOLD_STATUS_BUILT,
            "symbols": sorted(samples),
            "n_fit_blocks": len(tuple(fold_section.get("fit_blocks") or ())),
            "n_oof_rows": 510,
        },
    )


def gate_target_and_fallback(*, samples: Mapping[str, pd.DataFrame]) -> GateResult:
    """Target arithmetic, rounding, tick band and the fallback ladder (4.5-4.6)."""
    checks: list[GateCheck] = []
    for symbol in sorted(samples):
        frame = samples[symbol]
        wrong: list[Any] | None = None
        n_wrong = 0
        for row in frame.loc[:, ["trade_date", "L", "P", "y"]].itertuples(index=False):
            if target_module.target_gap(row[2], row[1]) != row[3]:
                n_wrong += 1
                if wrong is None:
                    wrong = [symbol, str(row[0]), str(row[3])]
        checks.append(
            check(
                n_wrong == 0,
                f"target_is_the_arithmetic_gap::{symbol}",
                expected="y == P - L, to the satang (protocol 4.6)",
                actual=n_wrong,
                first_bad_key=wrong,
            )
        )

        # The *value*, not its representation: the sample carries y in the
        # decimal128(38, 15) of the price columns (schemas.py), so a correctly
        # rounded 0.75 comes back as 0.750000000000000.
        rounded = [
            [symbol, str(row[0]), str(row[1])]
            for row in frame.loc[:, ["trade_date", "y"]].itertuples(index=False)
            if target_module.round2(row[1]) != row[1]
        ]
        checks.append(
            check(
                not rounded,
                f"target_precision::{symbol}",
                expected="y == round_2(y) (protocol 4.6)",
                actual=len(rounded),
                first_bad_key=None if not rounded else rounded[0],
            )
        )

        bands = [
            [symbol, str(row[0])]
            for row in frame.loc[:, ["trade_date", "L", "tick_band"]].itertuples(index=False)
            if target_module.tick_band(row[1]) != str(row[2])
        ]
        checks.append(
            check(
                not bands,
                f"tick_band_from_L::{symbol}",
                expected="tick_band == tick_band(L) (Prediction Spec 5)",
                actual=len(bands),
                first_bad_key=None if not bands else bands[0],
            )
        )

        layers = sorted(int(value) for value in set(frame["fallback_layer"]))
        checks.append(
            check(
                set(layers) <= {1, 2, 3},
                f"fallback_ladder::{symbol}",
                expected="layers 1-3 (protocol 4.5)",
                actual=layers,
                first_bad_key=symbol,
            )
        )
        inconsistent = frame.loc[
            (frame["fallback_layer"].astype("int64") > 1) != frame["DATA_INCOMPLETE"].astype(bool)
        ]
        checks.append(
            check(
                inconsistent.empty,
                f"fallback_flag_agrees_with_layer::{symbol}",
                expected="DATA_INCOMPLETE <=> fallback_layer > 1",
                actual=int(len(inconsistent)),
                first_bad_key=None
                if inconsistent.empty
                else [symbol, str(inconsistent.iloc[0]["trade_date"])],
            )
        )
    return result(
        GATE_TARGET,
        checks,
        coverage=COVERAGE_M5,
        deferred=(
            "two models must return the same prediction on a common fallback row (M7)",
            "operational prediction parity against protocol 7 (M7)",
        ),
        evidence={"symbols": sorted(samples)},
    )


# --------------------------------------------------------------------------
# M7 fitted-baseline coverage for T10-G3/G4/G5
# --------------------------------------------------------------------------


def gate_m7_fit_scope(
    *,
    sample: pd.DataFrame,
    fold_section: Mapping[str, Any],
    runs: Mapping[str, Any],
) -> GateResult:
    """Verify each fitted baseline records the scope and as-of edge of its block."""
    checks: list[GateCheck] = [
        check(
            bool(runs),
            "baseline_runs",
            expected="at least one registered baseline run",
            actual=len(runs),
            first_bad_key="runs",
        )
    ]
    blocks = tuple(fold_section.get("fit_blocks") or ())
    for config_id, run in sorted(runs.items()):
        registered = baseline_module.CONFIG_VARIANTS.get(config_id)
        fits = tuple(run.fits)
        checks.append(
            check(
                len(fits) == len(blocks) == 24,
                f"fit_count::{config_id}",
                expected=24,
                actual=len(fits),
                first_bad_key=config_id,
            )
        )
        for block, fitted in zip(blocks, fits):
            block_id = str(block["block_id"])
            expected_block_id = "NO_FIT" if config_id == "C00" else block_id
            expected_algorithm = registered[0] if registered else "REGISTERED_CONFIG"
            expected_variant = registered[1] if registered else "REGISTERED_CONFIG"
            checks.append(
                check(
                    (
                        str(fitted.get("config_id")) == config_id
                        and str(fitted.get("algorithm")) == expected_algorithm
                        and str(fitted.get("model_variant")) == expected_variant
                    ),
                    f"fit_identity::{config_id}::{block_id}",
                    expected=[config_id, expected_algorithm, expected_variant],
                    actual=[
                        fitted.get("config_id"),
                        fitted.get("algorithm"),
                        fitted.get("model_variant"),
                    ],
                    first_bad_key=[config_id, block_id],
                )
            )
            checks.append(
                check(
                    str(fitted.get("block_id")) == expected_block_id,
                    f"fit_block::{config_id}::{block_id}",
                    expected=expected_block_id,
                    actual=fitted.get("block_id"),
                    first_bad_key=[config_id, block_id],
                )
            )
            checks.append(
                check(
                    str(fitted.get("asof_ts")) == str(block["asof_ts"]),
                    f"artifact_edge::{config_id}::{block_id}",
                    expected=str(block["asof_ts"]),
                    actual=fitted.get("asof_ts"),
                    first_bad_key=[config_id, block_id],
                )
            )
            if config_id == "C00":
                expected_scope = "NOT_APPLICABLE"
                expected_n_fit = 0
            else:
                expected_scope = fold_module.fit_scope(
                    sample,
                    block,
                    model_variant=str(fitted["model_variant"]),
                ).sha256
                expected_n_fit = len(
                    fold_module.training_partition(
                        sample,
                        block,
                        model_variant=str(fitted["model_variant"]),
                    )
                )
            checks.append(
                check(
                    str(fitted.get("fit_scope_sha256")) == expected_scope,
                    f"fit_scope::{config_id}::{block_id}",
                    expected=expected_scope,
                    actual=fitted.get("fit_scope_sha256"),
                    first_bad_key=[config_id, block_id],
                )
            )
            checks.append(
                check(
                    int((fitted.get("params") or {}).get("n_fit_rows", -1))
                    == expected_n_fit,
                    f"fit_population::{config_id}::{block_id}",
                    expected=expected_n_fit,
                    actual=(fitted.get("params") or {}).get("n_fit_rows"),
                    first_bad_key=[config_id, block_id],
                )
            )
            params_hash = sha256_canonical(fitted.get("params") or {})
            checks.append(
                check(
                    str(fitted.get("params_sha256")) == params_hash,
                    f"params_hash::{config_id}::{block_id}",
                    expected=params_hash,
                    actual=fitted.get("params_sha256"),
                    first_bad_key=[config_id, block_id],
                )
            )
            reconstructed = baseline_module.FittedBaseline(
                config_id=str(fitted["config_id"]),
                algorithm=str(fitted["algorithm"]),
                model_variant=str(fitted["model_variant"]),
                block_id=str(fitted["block_id"]),
                fit_scope_sha256=str(fitted["fit_scope_sha256"]),
                params=dict(fitted.get("params") or {}),
            )
            expected_model_hash = sha256_bytes(
                baseline_module.serialize_fitted(reconstructed)
            )
            checks.append(
                check(
                    str(fitted.get("model_sha256")) == expected_model_hash,
                    f"model_hash::{config_id}::{block_id}",
                    expected=expected_model_hash,
                    actual=fitted.get("model_sha256"),
                    first_bad_key=[config_id, block_id],
                )
            )
    return result(
        GATE_FIT_SCOPE,
        checks,
        coverage=COVERAGE_M7,
        deferred=("candidate model coefficients and transforms (M9)",),
        evidence={"configs": sorted(runs), "n_fit_blocks": len(blocks)},
    )


def gate_m7_time_split(
    *,
    sample: pd.DataFrame,
    fold_section: Mapping[str, Any],
    runs: Mapping[str, Any],
) -> GateResult:
    """Verify every baseline prediction covers the exact registered OOF keys."""
    expected = pd.concat(
        [
            fold_module.prediction_partition(sample, block)
            for block in fold_section.get("fit_blocks") or ()
        ],
        ignore_index=True,
    )
    expected_keys = {
        (str(row.symbol), row.trade_date) for row in expected.itertuples(index=False)
    }
    checks: list[GateCheck] = [
        check(
            bool(runs),
            "baseline_runs",
            expected="at least one registered baseline run",
            actual=len(runs),
            first_bad_key="runs",
        )
    ]
    for config_id, run in sorted(runs.items()):
        predictions = run.predictions
        keys = [(str(row.symbol), row.trade_date) for row in predictions.itertuples(index=False)]
        checks.append(
            check(
                len(keys) == 510 and len(set(keys)) == 510 and set(keys) == expected_keys,
                f"oof_population::{config_id}",
                expected="510 unique registered OOF keys",
                actual=[len(keys), len(set(keys))],
                first_bad_key=config_id,
            )
        )
        counts = predictions.groupby(predictions["block_id"].astype(str)).size().to_dict()
        for block in fold_section.get("fit_blocks") or ():
            block_id = str(block["block_id"])
            checks.append(
                check(
                    int(counts.get(block_id, 0)) == int(block["n_predict"]),
                    f"prediction_block::{config_id}::{block_id}",
                    expected=int(block["n_predict"]),
                    actual=int(counts.get(block_id, 0)),
                    first_bad_key=[config_id, block_id],
                )
            )
    return result(
        GATE_TIME_SPLIT,
        checks,
        coverage=COVERAGE_M7,
        deferred=("candidate prediction-key parity (M9)",),
        evidence={"configs": sorted(runs), "n_oof_rows": len(expected_keys)},
    )


def gate_m7_target_and_fallback(
    *, sample: pd.DataFrame, runs: Mapping[str, Any]
) -> GateResult:
    """Check each baseline's row-level fallback against the sample contract."""
    ordered = sample.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
    sample_by_key = {
        (str(row.symbol), row.trade_date): row for row in ordered.itertuples(index=False)
    }
    previous_close = {
        (str(row.symbol), row.trade_date): previous
        for row, previous in zip(ordered.itertuples(index=False), ordered["P"].shift(1))
    }
    checks: list[GateCheck] = [
        check(
            bool(runs),
            "baseline_runs",
            expected="at least one registered baseline run",
            actual=len(runs),
            first_bad_key="runs",
        )
    ]
    for config_id, run in sorted(runs.items()):
        wrong: list[Any] | None = None
        n_wrong = 0
        for prediction in run.predictions.itertuples(index=False):
            key = (str(prediction.symbol), prediction.trade_date)
            source = sample_by_key.get(key)
            if source is None:
                n_wrong += 1
                wrong = wrong or [*key, "missing sample row"]
                continue
            layer = int(source.fallback_layer)
            if layer == 1:
                valid = str(prediction.fallback_flag) == ""
                if config_id == "C00":
                    valid = valid and float(prediction.P_hat_raw) == float(
                        target_module.predicted_close(source.L, 0.0)
                    )
            elif layer == 2:
                valid = (
                    str(prediction.fallback_flag) == "FALLBACK_RW"
                    and float(prediction.P_hat_raw)
                    == float(target_module.predicted_close(source.L, 0.0))
                )
            elif layer == 3:
                previous = previous_close.get(key)
                valid = (
                    previous is not None
                    and not pd.isna(previous)
                    and str(prediction.fallback_flag) == "FALLBACK_PREVCLOSE"
                    and float(prediction.P_hat_raw)
                    == float(target_module.round2(previous, field="previous_close"))
                )
            else:
                valid = False
            if not valid:
                n_wrong += 1
                wrong = wrong or [*key, layer]
        checks.append(
            check(
                n_wrong == 0,
                f"fallback_rule::{config_id}",
                expected="every prediction follows its row fallback layer",
                actual=n_wrong,
                first_bad_key=wrong,
            )
        )
    return result(
        GATE_TARGET,
        checks,
        coverage=COVERAGE_M7,
        deferred=("candidate fallback coverage (M9)",),
        evidence={"configs": sorted(runs)},
    )


def gate_m9_fit_scope(
    *,
    sample: pd.DataFrame,
    fold_section: Mapping[str, Any],
    runs: Mapping[str, Any],
) -> GateResult:
    """Verify candidate models and transforms against every exact M6 scope."""
    blocks = tuple(fold_section.get("fit_blocks") or ())
    checks: list[GateCheck] = [
        check(
            bool(runs),
            "candidate_runs",
            expected="at least one registered candidate run",
            actual=len(runs),
            first_bad_key="runs",
        )
    ]
    for config_id, run in sorted(runs.items()):
        fits = tuple(run.fits)
        registered = candidate_module.CANDIDATE_REGISTRY.get(config_id)
        checks.append(
            check(
                len(fits) == len(blocks) == 24,
                f"fit_count::{config_id}",
                expected=24,
                actual=len(fits),
                first_bad_key=config_id,
            )
        )
        for block, fitted in zip(blocks, fits):
            block_id = str(block["block_id"])
            variant = str(fitted.get("model_variant"))
            expected_scope = fold_module.fit_scope(
                sample, block, model_variant=variant
            ).sha256
            expected_n_fit = len(
                fold_module.training_partition(sample, block, model_variant=variant)
            )
            transforms = tuple(fitted.get("transforms") or ())
            needs_transform = config_id in candidate_module.STANDARDIZED_CONFIGS
            transforms_in_scope = (
                (not needs_transform and not transforms)
                or (
                    bool(transforms)
                    and all(
                        str(transform.get("block_id")) == block_id
                        and str(transform.get("fit_scope_sha256")) == expected_scope
                        for transform in transforms
                    )
                )
            )
            identity_ok = bool(registered) and (
                str(fitted.get("config_id")) == config_id
                and str(fitted.get("algorithm")) == str(registered[0])
                and str(fitted.get("feature_set")) == str(registered[1])
                and (
                    str(registered[2]) == "H*"
                    or variant == str(registered[2])
                )
            )
            checks.extend(
                (
                    check(
                        identity_ok,
                        f"fit_identity::{config_id}::{block_id}",
                        expected=None if registered is None else list(registered),
                        actual=[
                            fitted.get("algorithm"),
                            fitted.get("feature_set"),
                            fitted.get("model_variant"),
                        ],
                        first_bad_key=[config_id, block_id],
                    ),
                    check(
                        str(fitted.get("block_id")) == block_id,
                        f"fit_block::{config_id}::{block_id}",
                        expected=block_id,
                        actual=fitted.get("block_id"),
                        first_bad_key=[config_id, block_id],
                    ),
                    check(
                        str(fitted.get("asof_ts")) == str(block["asof_ts"]),
                        f"artifact_edge::{config_id}::{block_id}",
                        expected=str(block["asof_ts"]),
                        actual=fitted.get("asof_ts"),
                        first_bad_key=[config_id, block_id],
                    ),
                    check(
                        str(fitted.get("fit_scope_sha256")) == expected_scope,
                        f"fit_scope::{config_id}::{block_id}",
                        expected=expected_scope,
                        actual=fitted.get("fit_scope_sha256"),
                        first_bad_key=[config_id, block_id],
                    ),
                    check(
                        int((fitted.get("params") or {}).get("n_fit_rows", -1))
                        == expected_n_fit,
                        f"fit_population::{config_id}::{block_id}",
                        expected=expected_n_fit,
                        actual=(fitted.get("params") or {}).get("n_fit_rows"),
                        first_bad_key=[config_id, block_id],
                    ),
                    check(
                        transforms_in_scope,
                        f"transform_scope::{config_id}::{block_id}",
                        expected={"block_id": block_id, "fit_scope_sha256": expected_scope},
                        actual=[
                            {
                                "block_id": transform.get("block_id"),
                                "fit_scope_sha256": transform.get("fit_scope_sha256"),
                            }
                            for transform in transforms
                        ],
                        first_bad_key=[config_id, block_id],
                    ),
                    check(
                        str(fitted.get("params_sha256"))
                        == sha256_canonical(fitted.get("params") or {}),
                        f"params_hash::{config_id}::{block_id}",
                        expected=sha256_canonical(fitted.get("params") or {}),
                        actual=fitted.get("params_sha256"),
                        first_bad_key=[config_id, block_id],
                    ),
                    check(
                        str(fitted.get("model_sha256"))
                        == sha256_bytes(run.model_artifacts.get(block_id, b"")),
                        f"model_hash::{config_id}::{block_id}",
                        expected=sha256_bytes(run.model_artifacts.get(block_id, b"")),
                        actual=fitted.get("model_sha256"),
                        first_bad_key=[config_id, block_id],
                    ),
                    check(
                        str(fitted.get("transform_sha256"))
                        == sha256_bytes(run.transform_artifacts.get(block_id, b"")),
                        f"transform_hash::{config_id}::{block_id}",
                        expected=sha256_bytes(run.transform_artifacts.get(block_id, b"")),
                        actual=fitted.get("transform_sha256"),
                        first_bad_key=[config_id, block_id],
                    ),
                )
            )
    return result(
        GATE_FIT_SCOPE,
        checks,
        coverage=COVERAGE_M9,
        evidence={"configs": sorted(runs), "n_fit_blocks": len(blocks)},
    )


def gate_m9_time_split(
    *, sample: pd.DataFrame, fold_section: Mapping[str, Any], runs: Mapping[str, Any]
) -> GateResult:
    """Candidate form of the exact OOF population gate."""
    observed = gate_m7_time_split(sample=sample, fold_section=fold_section, runs=runs)
    return GateResult(
        gate_id=observed.gate_id,
        status=observed.status,
        checks=observed.checks,
        blocking=observed.blocking,
        coverage=COVERAGE_M9,
        evidence={**observed.evidence, "subject": "candidate"},
    )


def gate_m9_target_and_fallback(
    *, sample: pd.DataFrame, runs: Mapping[str, Any]
) -> GateResult:
    """Candidate form of the row-level target and common-fallback gate."""
    observed = gate_m7_target_and_fallback(sample=sample, runs=runs)
    return GateResult(
        gate_id=observed.gate_id,
        status=observed.status,
        checks=observed.checks,
        blocking=observed.blocking,
        coverage=COVERAGE_M9,
        evidence={**observed.evidence, "subject": "candidate"},
    )
