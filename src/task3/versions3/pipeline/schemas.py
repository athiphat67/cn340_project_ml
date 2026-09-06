"""In-flight frame contracts (core_structure section 5).

Every frame that crosses a module boundary is declared here and validated at the
edge of each layer: a missing column, an undeclared column or a wrong dtype is a
``SchemaError``, not a warning. Column meaning belongs to the protocol sections
referenced next to each frame; this module only fixes shape and dtype.

Two facts drive the dtype choices:

* prices in I1-I3 are ``decimal128(38, 15)``. Protocol 4.6 keeps ``L``, ``P``
  and ``y`` in ``Decimal`` (pandas ``object``) until the model or the metric is
  fed, so price columns accept ``object`` or ``float64``.
* ``bar_end`` is a real column of the 10m contract and the only legal cutoff
  filter (protocol 4.2); it is never recomputed from ``timestamp``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

from .errors import SchemaError

TEXT: tuple[str, ...] = ("string", "str", "object")
BOOL: tuple[str, ...] = ("bool", "boolean")
INT: tuple[str, ...] = ("int64", "Int64", "int32", "Int32")
FLOAT: tuple[str, ...] = ("float64", "Float64")
#: Decimal-carrying price column (protocol 4.6).
PRICE: tuple[str, ...] = ("object", "float64")
#: ``date32`` reaches pandas as ``object`` (datetime.date) or a datetime dtype.
DATE: tuple[str, ...] = ("object", "datetime64[ns]", "datetime64[us]", "datetime64[ms]")
#: Bangkok-local timestamps of the 10m contract.
TS: tuple[str, ...] = (
    "datetime64[ns, Asia/Bangkok]",
    "datetime64[us, Asia/Bangkok]",
    "datetime64[ns]",
    "datetime64[us]",
)

#: Feature-column prefixes of the registry families (03a sections 5.6-5.10).
FEATURE_PREFIXES: tuple[str, ...] = ("f0_", "f0c_", "f1_", "f2_", "f3_")

#: On-disk (Arrow) type of each declared dtype family. Parquet types are derived
#: here rather than inferred at write time: inference reads the *values*, so a
#: decimal column becomes ``decimal128(18, 15)`` in one run and something else in
#: the next as soon as a price needs another digit, and two artifacts of the same
#: frame stop being comparable. The strings are resolved by ``io/writers.py`` so
#: that this layer keeps importing nothing (core_structure section 2).
#: A price column is ``Decimal`` while it still carries the target (protocol
#: 4.6) and ``float64`` once a frame has crossed into metric space, and both are
#: declared in :data:`PRICE`. Its on-disk type therefore follows the column's
#: **pandas dtype** — still a declaration, never a look at the values.
ARROW_BY_PANDAS_DTYPE: dict[str, str] = {
    "object": "decimal128(38, 15)",
    "float64": "float64",
    "Float64": "float64",
}

ARROW_BY_FAMILY: dict[tuple[str, ...], str] = {
    TEXT: "large_string",
    BOOL: "bool",
    INT: "int64",
    FLOAT: "float64",
    PRICE: "decimal128(38, 15)",
    DATE: "date32",
    TS: "timestamp[us, Asia/Bangkok]",
}

#: Mirror of the banned-feature list (03a section 5.13). The normative list is
#: the document; this constant only lets the code enforce it. Some of these
#: names are legitimate *flag* columns of ``SampleFrame`` (they are reported as
#: slices in protocol 8.4) — what is banned is their presence in the feature
#: matrix, which is what :func:`assert_no_banned_features` checks.
BANNED_FEATURE_COLUMNS: frozenset[str] = frozenset(
    {
        "P",
        "closing_label",
        "session_close",
        "c_t",
        "cutoff",
        "blind_minutes",
        "SHORT_SESSION",
        "label_source",
        "session_schedule_v",
        "calendar_authority",
        "retrieved_at",
        "raw_file",
        "raw_sha256",
        "raw_record_id",
        "is_complete",
        "is_set_trading_window",
        "timezone_verified",
        "session_verified",
        "volume",
        "tick_volume",
        "spread",
    }
)


@dataclass(frozen=True)
class ColumnSpec:
    name: str
    dtypes: tuple[str, ...]
    note: str = ""
    #: Arrow type written to Parquet; empty when the family has no fixed one.
    arrow: str = ""


def _spec(name: str, dtypes: tuple[str, ...], note: str = "") -> ColumnSpec:
    return ColumnSpec(
        name=name, dtypes=dtypes, note=note, arrow=ARROW_BY_FAMILY.get(dtypes, "")
    )


@dataclass(frozen=True)
class FrameSchema:
    """Declared shape of one in-flight frame."""

    name: str
    key: tuple[str, ...]
    columns: tuple[ColumnSpec, ...]
    optional: tuple[ColumnSpec, ...] = ()
    dynamic_prefixes: tuple[str, ...] = ()
    forbidden: frozenset[str] = field(default_factory=frozenset)
    #: Arrow type of the dynamic (feature) columns.
    dynamic_arrow: str = ""

    @property
    def required_names(self) -> tuple[str, ...]:
        return tuple(spec.name for spec in self.columns)

    @property
    def declared(self) -> dict[str, ColumnSpec]:
        return {spec.name: spec for spec in (*self.columns, *self.optional)}

    def is_dynamic(self, column: str) -> bool:
        return any(column.startswith(prefix) for prefix in self.dynamic_prefixes)

    def arrow_type(self, column: str, pandas_dtype: str | None = None) -> str:
        """Declared Arrow type of one column, or stop the run.

        An undeclared column has no on-disk type by construction, and guessing
        one is exactly the inference this table exists to remove.
        """
        spec = self.declared.get(column)
        if spec is not None and spec.dtypes == PRICE:
            declared = ARROW_BY_PANDAS_DTYPE.get(str(pandas_dtype), "")
            if not declared:
                raise SchemaError(
                    "price column has no Arrow type for its pandas dtype",
                    first_bad_key=column,
                    expected=sorted(ARROW_BY_PANDAS_DTYPE),
                    actual=str(pandas_dtype),
                    context={"frame": self.name},
                )
            return declared
        if spec is not None and spec.arrow:
            return spec.arrow
        if self.is_dynamic(column) and self.dynamic_arrow:
            return self.dynamic_arrow
        raise SchemaError(
            "column has no declared Arrow type",
            first_bad_key=column,
            expected="an entry in ARROW_BY_FAMILY or dynamic_arrow",
            actual="missing",
            context={"frame": self.name},
        )

    def arrow_fields(
        self, columns: Iterable[str], dtypes: Mapping[str, Any] | None = None
    ) -> tuple[tuple[str, str], ...]:
        """Return ``(column, arrow type)`` for ``columns``, in their own order.

        ``dtypes`` maps a column to its pandas dtype and is required for the
        price columns, whose representation the schema declares twice.
        """
        lookup = dict(dtypes or {})
        return tuple(
            (str(column), self.arrow_type(str(column), lookup.get(str(column))))
            for column in columns
        )

    def validate(
        self,
        frame: Any,
        *,
        require_unique_key: bool = True,
        allow_missing: Sequence[str] = (),
    ) -> None:
        """Validate ``frame`` against this schema; the first violation raises."""
        if not hasattr(frame, "columns") or not hasattr(frame, "dtypes"):
            raise SchemaError(
                "object is not a DataFrame",
                first_bad_key=self.name,
                expected="pandas.DataFrame",
                actual=type(frame).__name__,
            )

        columns = [str(column) for column in frame.columns]
        if len(set(columns)) != len(columns):
            duplicated = sorted({name for name in columns if columns.count(name) > 1})
            raise SchemaError(
                "frame has duplicate columns",
                first_bad_key=duplicated[0],
                expected="unique column names",
                actual=duplicated,
            )
        present = set(columns)

        for banned in sorted(self.forbidden & present):
            raise SchemaError(
                "frame carries a forbidden column",
                first_bad_key=banned,
                expected="column absent",
                actual="present",
                context={"frame": self.name},
            )

        skip = set(allow_missing)
        missing = [
            name for name in self.required_names if name not in present and name not in skip
        ]
        if missing:
            raise SchemaError(
                "frame is missing declared columns",
                first_bad_key=missing[0],
                expected=list(self.required_names),
                actual=sorted(present),
                context={"frame": self.name},
            )

        declared = self.declared
        extra = [
            name
            for name in columns
            if name not in declared and not self.is_dynamic(name)
        ]
        if extra:
            raise SchemaError(
                "frame carries an undeclared column",
                first_bad_key=extra[0],
                expected=sorted(declared) + [f"{prefix}*" for prefix in self.dynamic_prefixes],
                actual=extra,
                context={"frame": self.name},
            )

        for name in columns:
            spec = declared.get(name)
            if spec is None:
                continue
            actual = str(frame[name].dtype)
            if actual not in spec.dtypes:
                raise SchemaError(
                    "column dtype does not match the schema",
                    first_bad_key=name,
                    expected=list(spec.dtypes),
                    actual=actual,
                    context={"frame": self.name},
                )

        key = [name for name in self.key if name in present]
        if key and len(key) == len(self.key):
            if frame[key].isna().any().any():
                raise SchemaError(
                    "key columns must not contain nulls",
                    first_bad_key=self.key[0],
                    expected="non-null key",
                    actual="null present",
                    context={"frame": self.name},
                )
            if require_unique_key and frame.duplicated(subset=key).any():
                duplicates = frame.loc[frame.duplicated(subset=key, keep=False), key]
                first = duplicates.iloc[0].to_dict() if len(duplicates) else None
                raise SchemaError(
                    "primary key is not unique",
                    first_bad_key=first,
                    expected="unique (%s)" % ", ".join(self.key),
                    actual=int(frame.duplicated(subset=key).sum()),
                    context={"frame": self.name},
                )


def feature_columns(columns: Iterable[str]) -> tuple[str, ...]:
    """Return the feature-matrix columns of a frame, in the given order."""
    return tuple(
        str(column)
        for column in columns
        if any(str(column).startswith(prefix) for prefix in FEATURE_PREFIXES)
    )


def assert_no_banned_features(columns: Iterable[str]) -> None:
    """Stop the run if a banned column reaches the feature matrix (03a 5.13)."""
    for column in columns:
        name = str(column)
        if name in BANNED_FEATURE_COLUMNS:
            raise SchemaError(
                "banned column reached the feature matrix",
                first_bad_key=name,
                expected="feature registry column",
                actual=name,
            )


# --------------------------------------------------------------------------
# Frames of core_structure section 5
# --------------------------------------------------------------------------

BAR_FRAME = FrameSchema(
    name="BarFrame",
    key=("symbol", "trade_date", "bar_end"),
    columns=(
        _spec("symbol", TEXT),
        _spec("trade_date", DATE),
        _spec("timestamp", TS, "bar open; never use it for the cutoff filter"),
        _spec("bar_end", TS, "the only legal cutoff filter (protocol 4.2)"),
        _spec("session", TEXT, "morning/afternoon/intermission/closing_label"),
        _spec("open", PRICE),
        _spec("high", PRICE),
        _spec("low", PRICE),
        _spec("close", PRICE),
    ),
    optional=(
        _spec("source", TEXT, "provenance only (protocol 4.3)"),
        _spec("is_complete", BOOL, "provenance only; never a gate (protocol 4.3)"),
        _spec("is_set_trading_window", BOOL, "provenance only"),
        _spec("volume", PRICE, "diagnostic only; banned as a feature (03a 5.13)"),
    ),
)

ORIGIN_INFO = FrameSchema(
    name="OriginInfo",
    key=("symbol", "trade_date"),
    columns=(
        _spec("symbol", TEXT),
        _spec("trade_date", DATE),
        _spec("c_t", TS, "cutoff of protocol 4.2 step 3"),
        _spec("tau_star", TS, "timestamp of the forecast-origin bar (protocol 4.4)"),
        _spec("L", PRICE, "close of the forecast-origin bar"),
        _spec("L_bar_end", TS, "recorded with every row (protocol 4.4)"),
        _spec("L_lag_bars", INT, "0 = normal bar; cap 6 (protocol 4.4)"),
        _spec("n_bars_before_cutoff", INT, "bars surviving A1-A4"),
        _spec("expected_bars", INT, "expected(t) of protocol 4.5"),
        _spec(
            "session_flag",
            TEXT,
            "'' / SHORT_SESSION / SHORT_SESSION_UNSCHEDULED (protocol 3.6 E4, 4.5)",
        ),
    ),
)

SAMPLE_FRAME = FrameSchema(
    name="SampleFrame",
    key=("symbol", "trade_date"),
    columns=(
        _spec("symbol", TEXT),
        _spec("trade_date", DATE),
        _spec("feature_edge_ts", TS, "must satisfy feature_edge_ts <= c_t"),
        _spec("L", PRICE),
        _spec("y", PRICE, "y = P - L (protocol 4.6)"),
        _spec("P", PRICE, "joined last, at step 8 only (protocol 4.2)"),
        _spec("split_id", TEXT, "read from the split registry (protocol 3.10)"),
        _spec("session_schedule_v", TEXT, "A / B (protocol 3.6)"),
        _spec("calendar_authority", TEXT, "CALENDAR_OFFICIAL / CALENDAR_DERIVED (3.2)"),
        _spec("label_source", TEXT, "setsmart_eod / yahoo_chart; metadata only (3.6)"),
        _spec("feature_history_tier", TEXT, "protocol 6.9"),
        _spec("fallback_layer", INT, "1-3 of the fallback ladder (protocol 4.5)"),
        _spec("tick_band", TEXT, "tick regime of the row (Pred Spec 5)"),
        _spec("SHORT_SESSION", BOOL),
        _spec("DATA_INCOMPLETE", BOOL),
        _spec("XD_OFFICIAL", BOOL),
        _spec("XD_UNVERIFIED", BOOL),
        _spec("XD_UNKNOWN", BOOL, "overnight features are NaN on these rows (3.3)"),
    ),
    optional=(
        _spec("L_lag_bars", INT),
        _spec("n_bars_before_cutoff", INT),
        _spec("expected_bars", INT),
        _spec("zero_volume_bars", INT, "diagnostic of protocol 4.3"),
        _spec("c_t", TS, "audit column for T10-G0; banned from the feature matrix"),
        _spec("session_close", TS, "audit column; banned from the feature matrix"),
    ),
    dynamic_prefixes=FEATURE_PREFIXES,
    forbidden=frozenset({"closing_label"}),
    dynamic_arrow="float64",
)

FOLD_FRAME = FrameSchema(
    name="FoldFrame",
    key=("symbol", "fold_id", "block_id"),
    columns=(
        _spec("symbol", TEXT),
        _spec("fold_id", TEXT),
        _spec("block_id", TEXT),
        _spec("train_start", DATE),
        _spec("train_end", DATE),
        _spec("embargo_end", DATE, "embargo eats into train only (protocol 3.8)"),
        _spec("valid_start", DATE),
        _spec("valid_end", DATE),
        _spec("n_train", INT),
        _spec("n_valid", INT),
    ),
)

PREDICTION_FRAME = FrameSchema(
    name="PredictionFrame",
    key=("symbol", "trade_date", "config_id", "model_variant"),
    columns=(
        _spec("symbol", TEXT),
        _spec("trade_date", DATE),
        _spec("config_id", TEXT),
        _spec("model_variant", TEXT),
        _spec("y_hat", FLOAT),
        _spec("P_hat_raw", FLOAT, "L + y_hat, rounded to 2 decimals (protocol 4.6)"),
        _spec("P_hat_snap", FLOAT, "tick-grid diagnostic only; never submitted"),
        _spec("fallback_flag", TEXT, "'' / FALLBACK_RW / FALLBACK_PREVCLOSE"),
        _spec("block_id", TEXT),
        _spec("run_id", TEXT),
    ),
)

SCORE_FRAME = FrameSchema(
    name="ScoreFrame",
    key=("symbol", "trade_date", "config_id", "model_variant"),
    columns=(
        *PREDICTION_FRAME.columns,
        _spec("y", FLOAT),
        _spec("P", FLOAT),
        _spec("L", FLOAT),
        _spec("P_hat_B0", FLOAT, "B0_RW reference on the same row (protocol 7.1)"),
        _spec("fold_id", TEXT),
        _spec("split_id", TEXT),
        _spec("staleness_days", INT, "trading days since train_end (03b 6.7)"),
        _spec("error", FLOAT, "P - P_hat_raw; positive means underprediction"),
        _spec("squared_error", FLOAT, "squared raw-price loss"),
        _spec("absolute_error", FLOAT, "absolute raw-price loss"),
        _spec("b0_squared_error", FLOAT, "paired B0 squared loss"),
        _spec("loss_diff_B0", FLOAT, "squared_error - b0_squared_error"),
        _spec("tick", FLOAT, "tick size of the row"),
        _spec("session_schedule_v", TEXT),
        _spec("calendar_authority", TEXT),
        _spec("label_source", TEXT),
        _spec("feature_history_tier", TEXT),
        _spec("fallback_layer", INT),
        _spec("tick_band", TEXT),
        _spec("SHORT_SESSION", BOOL),
        _spec("DATA_INCOMPLETE", BOOL),
        _spec("XD_OFFICIAL", BOOL),
        _spec("XD_UNVERIFIED", BOOL),
        _spec("XD_UNKNOWN", BOOL),
        _spec("L_lag_bars", INT),
        _spec("f0c_ca_window_open", FLOAT),
    ),
)

FRAMES: dict[str, FrameSchema] = {
    schema.name: schema
    for schema in (
        BAR_FRAME,
        ORIGIN_INFO,
        SAMPLE_FRAME,
        FOLD_FRAME,
        PREDICTION_FRAME,
        SCORE_FRAME,
    )
}
