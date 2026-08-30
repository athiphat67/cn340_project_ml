"""T1-T7 for Task 3 V2: the sealed one-shot test and final report.

The immutable order is S (seal) < H (prediction hash) < A (actual access). The prediction
artifact never contains an actual close, and the access ledger is written immediately after
the one allowed target read.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import pyarrow.parquet as parquet

from .v2_00_config import repository_paths
from .v2_01_contract import _header
from .v2_02_split import (
    BLIND_START,
    TEST_END_EXCLUSIVE,
    TEST_START,
    _dataset_checksums,
    _prepare_run,
)
from .v2_03_eda import BAR_COLUMNS
from .v2_05_features import (
    KEY,
    _latest_demotions,
    build_feature_frame,
    effective_bundles,
    tick_size,
)
from .v2_06_preprocess import TARGET, as_model_matrix
from .v2_07_train import RECONSTRUCTION_TOLERANCE, _latest_artifact, _number, fold_metrics
from .v2_09_validate import (
    SLICE_MIN_SAMPLE,
    _feature_columns,
    _frozen_primary,
    _has_bar_1330,
    bootstrap_ci,
    read_labels,
    runtime_environment,
    slice_spec,
)
from .v2_utils import atomic_write_json, created_at_utc, sha256_file


EXPECTED_TEST_DATES = 63
EXPECTED_TEST_SYMBOL_DAYS = 126
SAMPLE_START = date(2025, 6, 5)
PHASE = "t_final_test"
PREDICTION_COLUMNS = (
    "symbol",
    "trade_date",
    "released_model",
    "feature_bundle",
    "last_eligible_close",
    "predicted_gap",
    "predicted_close",
    "tick_size_at_anchor",
)
FORBIDDEN_PREDICTION_COLUMNS = {
    "actual",
    "close",
    "official_close",
    "target",
    "target_gap",
    "absolute_error",
}
SLICE_ORDER = (
    "by_symbol",
    "by_period",
    "by_volatility",
    "by_n_bars",
    "by_missing_label",
    "by_prev_gap",
    "by_gap_sign",
    "by_large_gap",
    "by_last_bar_move",
    "by_quiet_day",
    "by_index_event",
)


class SealError(RuntimeError):
    """Raised when the one-shot protocol would be violated."""


def read_test_window_bars(repo_root: Path) -> pd.DataFrame:
    """Read 30m bars through test end without touching a daily target."""
    paths = repository_paths(repo_root)
    frames = []
    for symbol in ("KBANK", "ADVANC"):
        frame = parquet.read_table(
            paths.intraday_dir / f"{symbol}.parquet",
            columns=BAR_COLUMNS,
            filters=[("trade_date", "<", TEST_END_EXCLUSIVE)],
        ).to_pandas()
        frame["symbol"] = symbol
        frames.append(frame)
    bars = pd.concat(frames, ignore_index=True)
    bars["trade_date"] = pd.to_datetime(bars["trade_date"]).dt.date
    bars["bar_end"] = pd.to_datetime(bars["bar_end"])
    bars = bars[bars["trade_date"] < TEST_END_EXCLUSIVE].copy()
    if bars["trade_date"].max() >= BLIND_START:
        raise SealError("check 16: a blind-test row reached the test reader")
    for column in ("open", "high", "low", "close"):
        bars[column] = pd.to_numeric(bars[column], errors="raise").astype(float)
    return bars.sort_values(
        ["symbol", "trade_date", "bar_end"], kind="mergesort"
    ).reset_index(drop=True)


def read_test_labels(repo_root: Path) -> pd.DataFrame:
    """Open test closes in one Parquet read. This call is timestamp A."""
    labels = parquet.read_table(
        repository_paths(repo_root).label_path,
        columns=["trade_date", "symbol", "close"],
        filters=[("trade_date", "<", TEST_END_EXCLUSIVE)],
    ).to_pandas()
    labels["trade_date"] = pd.to_datetime(labels["trade_date"]).dt.date
    labels = labels[labels["trade_date"] < TEST_END_EXCLUSIVE].copy()
    labels["official_close"] = pd.to_numeric(labels.pop("close"), errors="raise").astype(float)
    return labels


def _previous_close_from(labels: pd.DataFrame) -> pd.DataFrame:
    """Lag-1 close and trading-day gap, with same-day close dropped on output."""
    daily = labels.sort_values(["symbol", "trade_date"], kind="mergesort").reset_index(drop=True)
    grouped = daily.groupby("symbol", sort=False)
    daily = daily.assign(
        previous_trade_date=grouped["trade_date"].shift(1),
        prev_official_close=grouped["official_close"].shift(1),
    )
    daily["prev_gap_days"] = (
        pd.to_datetime(daily["trade_date"])
        - pd.to_datetime(daily["previous_trade_date"])
    ).dt.days.astype(float)
    return daily[
        ["symbol", "trade_date", "previous_trade_date", "prev_official_close", "prev_gap_days"]
    ]


class Released:
    """The artifact C5 froze, behind one predict interface."""

    def __init__(
        self,
        symbol: str,
        kind: str,
        columns: list[str],
        pipeline: Any = None,
        model_path: str | None = None,
    ) -> None:
        self.symbol, self.kind, self.columns = symbol, kind, columns
        self.pipeline, self.model_path = pipeline, model_path

    def gap(self, rows: pd.DataFrame) -> np.ndarray:
        if self.kind == "B1":
            return np.zeros(len(rows), dtype=float)
        return np.asarray(
            self.pipeline.predict(as_model_matrix(rows, self.columns)), dtype=float
        )


def load_released(
    repo_root: Path,
) -> tuple[dict[str, Released], dict[str, Any], dict[str, Any]]:
    frozen = _frozen_primary(repo_root)
    manifest = frozen["manifest"]
    refit_path = _latest_artifact(repo_root, "c5_final_refit", "final_refit_artifact.json")
    refit = json.loads(refit_path.read_text(encoding="utf-8"))
    bundles = effective_bundles(_latest_demotions(repo_root))
    released: dict[str, Released] = {}
    for symbol, item in sorted(manifest["primary"].items()):
        outcome = refit["outcomes"][symbol]
        columns = bundles[item["feature_bundle"]]
        if outcome["ml_final_refit_performed"]:
            released[symbol] = Released(
                symbol,
                "ML",
                columns,
                joblib.load(outcome["model_path"]),
                outcome["model_path"],
            )
        else:
            released[symbol] = Released(symbol, "B1", columns)
    return released, manifest, refit


def _as_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def assert_strict_order(sealed_at: str, hashed_at: str, accessed_at: str) -> None:
    """Assert the protocol's irreversible S < H < A ordering."""
    if not (_as_datetime(sealed_at) < _as_datetime(hashed_at) < _as_datetime(accessed_at)):
        raise SealError(
            f"section 19.2 ordering failed: S={sealed_at}, H={hashed_at}, A={accessed_at}"
        )


def prediction_only_frame(
    features: pd.DataFrame,
    released: dict[str, Released],
    manifest: dict[str, Any],
) -> pd.DataFrame:
    """Create the T3 artifact without actual or target-derived columns."""
    parts: list[pd.DataFrame] = []
    for symbol, model in sorted(released.items()):
        rows = features[features["symbol"] == symbol].sort_values(
            "trade_date", kind="mergesort"
        )
        gap = model.gap(rows)
        anchor = rows["last_eligible_close"].to_numpy(dtype=float)
        parts.append(
            pd.DataFrame(
                {
                    "symbol": rows["symbol"].to_numpy(),
                    "trade_date": rows["trade_date"].to_numpy(),
                    "released_model": model.kind,
                    "feature_bundle": manifest["primary"][symbol]["feature_bundle"],
                    "last_eligible_close": anchor,
                    "predicted_gap": gap,
                    "predicted_close": anchor + gap,
                    "tick_size_at_anchor": np.array(
                        [tick_size(value) for value in anchor], dtype=float
                    ),
                }
            )
        )
    output = pd.concat(parts, ignore_index=True).sort_values(KEY, kind="mergesort").reset_index(
        drop=True
    )
    forbidden = FORBIDDEN_PREDICTION_COLUMNS & set(output.columns)
    if forbidden:
        raise SealError(f"T3 prediction artifact contains targets: {sorted(forbidden)}")
    if tuple(output.columns) != PREDICTION_COLUMNS:
        raise SealError("T3 prediction schema drifted from the sealed schema")
    if output.duplicated(KEY).any():
        raise SealError("T3 prediction keys are not unique")
    return output


def prediction_actual_key_parity(
    predictions: pd.DataFrame, scored: pd.DataFrame
) -> bool:
    """Every accepted prediction has one actual; extra daily labels are outside this key set."""
    prediction_keys = set(map(tuple, predictions[KEY].to_numpy()))
    scored_keys = set(map(tuple, scored[KEY].to_numpy()))
    return bool(
        len(predictions) == len(scored)
        and len(prediction_keys) == len(predictions)
        and prediction_keys == scored_keys
        and "official_close" in scored
        and not scored["official_close"].isna().any()
    )


def batch_metrics(rows: pd.DataFrame, mase_scale: float) -> dict[str, Any]:
    """Section 16 metrics on one symbol, never on rounded predictions."""
    anchor = rows["last_eligible_close"].to_numpy(dtype=float)
    predicted_gap = rows["predicted_gap"].to_numpy(dtype=float)
    predicted_close = rows["predicted_close"].to_numpy(dtype=float)
    actual = rows["official_close"].to_numpy(dtype=float)
    target_gap = rows[TARGET].to_numpy(dtype=float)
    metrics = fold_metrics(
        actual, predicted_close, anchor, predicted_gap, target_gap, mase_scale
    )
    absolute = np.abs(predicted_close - actual)
    b1_absolute = np.abs(anchor - actual)
    ordered = np.argsort(rows["trade_date"].to_numpy(), kind="mergesort")
    median_tick = tick_size(float(np.median(anchor)))
    denominator = float(np.sum(np.square(actual - actual.mean())))
    mape = float(np.mean(absolute / np.abs(actual)) * 100.0)
    r_squared = None if denominator == 0.0 else float(
        1.0 - np.sum(np.square(predicted_close - actual)) / denominator
    )
    return {
        **metrics,
        "mae_level_ticks": _number(metrics["mae_level"] / median_tick),
        "mae_b1_level_ticks": _number(metrics["mae_b1_level"] / median_tick),
        "tick_size_at_median_anchor": median_tick,
        "mape_percent_diagnostic": _number(mape),
        "r_squared_diagnostic": _number(r_squared) if r_squared is not None else None,
        "reconstruction_max_abs": _number(
            np.max(np.abs(predicted_close - (anchor + predicted_gap)))
        ),
        "predictions_finite": bool(np.isfinite(predicted_close).all()),
        "predictions_in_band": bool(
            np.all((predicted_close >= 0.5 * anchor) & (predicted_close <= 2.0 * anchor))
        ),
        "bootstrap": bootstrap_ci((b1_absolute - absolute)[ordered]),
    }


def _slice_metrics(rows: pd.DataFrame, mase_scale: float) -> dict[str, Any]:
    result = batch_metrics(rows, mase_scale)
    result.pop("bootstrap")
    result["interpretation"] = (
        "sample below 10; report only, do not interpret"
        if len(rows) < SLICE_MIN_SAMPLE
        else "descriptive only; this slice was frozen before test"
    )
    return result


def _slice_categories(
    rows: pd.DataFrame, name: str, definition: dict[str, Any], symbol: str
) -> pd.Series:
    if name == "by_period":
        return pd.to_datetime(rows["trade_date"]).dt.strftime("%Y-%m")
    if name == "by_volatility":
        low, high = definition["thresholds_per_symbol"][symbol]
        values = rows["pre_cutoff_realized_vol"].astype(float)
        return pd.Series(
            np.where(values <= low, "low", np.where(values <= high, "middle", "high")),
            index=rows.index,
        )
    if name == "by_n_bars":
        return rows["n_eligible_bars"].astype(int).astype(str)
    if name == "by_missing_label":
        return rows["has_bar_1330"].astype(int).astype(str)
    if name == "by_prev_gap":
        values = rows["prev_gap_days"].astype(float)
        return pd.Series(
            np.where(values <= 1.5, "1", np.where(values <= 3.5, "2-3", ">=4")),
            index=rows.index,
        )
    if name == "by_gap_sign":
        return pd.Series(
            np.where(rows[TARGET].astype(float) > 0.0, "positive", "non_positive"),
            index=rows.index,
        )
    if name == "by_large_gap":
        threshold = definition["thresholds_per_symbol"][symbol]
        return pd.Series(
            np.where(
                rows[TARGET].abs().astype(float) > threshold,
                "above_train_p90",
                "at_or_below_train_p90",
            ),
            index=rows.index,
        )
    if name == "by_last_bar_move":
        values = rows["last_bar_move_ticks"].abs().astype(float).to_numpy()
        return pd.Series(
            np.where(np.isclose(values, 0.0), "0", np.where(np.isclose(values, 1.0), "1", ">1")),
            index=rows.index,
        )
    if name == "by_quiet_day":
        threshold = definition["thresholds_per_symbol"][symbol]
        return pd.Series(
            np.where(
                rows["n_flat_bars_pre_cutoff"].astype(float) >= threshold,
                "at_or_above_train_median",
                "below_train_median",
            ),
            index=rows.index,
        )
    raise SealError(f"unimplemented frozen slice: {name}")


def slice_analysis(
    scored: pd.DataFrame,
    definitions: dict[str, Any],
    mase_scales: dict[str, float],
) -> dict[str, Any]:
    """Evaluate only the eleven slices frozen in D9, separated by symbol."""
    if tuple(definitions) != SLICE_ORDER:
        raise SealError("the frozen slice set or order differs from section 20.1")
    output: dict[str, Any] = {"by_symbol": {}}
    for symbol, rows in scored.groupby("symbol", sort=True):
        output["by_symbol"][symbol] = _slice_metrics(rows, float(mase_scales[symbol]))
    for name in SLICE_ORDER[1:]:
        definition = definitions[name]
        if definition["kind"] == "unavailable":
            output[name] = {
                symbol: {"status": "UNAVAILABLE", "n": 0, "note": definition["note"]}
                for symbol in sorted(mase_scales)
            }
            continue
        output[name] = {}
        for symbol, rows in scored.groupby("symbol", sort=True):
            categories = _slice_categories(rows, name, definition, symbol)
            groups: dict[str, Any] = {}
            for category in sorted(categories.dropna().unique()):
                groups[str(category)] = _slice_metrics(
                    rows.loc[categories == category], float(mase_scales[symbol])
                )
            output[name][symbol] = groups
    return output


REQUIRED_LIMITATIONS = (
    "30m dataset เป็น REFERENCE_CONSISTENT_PROTOTYPE ไม่ใช่ independently verified production dataset",
    "source gate ยัง deferred; การตรงกับ daily master ไม่ใช่ independent verification",
    "ไม่ใช้ volume/turnover เพราะ scope ยังไม่ยืนยันกับ SET; ผลนี้ไม่บอกว่า volume ไม่มีประโยชน์",
    "retrieved_at เป็น backfill timestamp ปี 2026 ไม่ใช่ historical availability proof",
    "ช่วงข้อมูลประมาณ 16 เดือนและใกล้เคียงเพียง regime เดียว; สรุปข้าม regime ไม่ได้",
    "ตัด 29 symbol-days จาก full-day rollup mismatch และอีก 6 symbol-days นอก reference window",
    "การตัดวันใช้ข้อมูลหลัง cutoff จากแท่ง 15:30, 16:00 และ 16:30",
    "ผลใช้ได้เฉพาะ accepted/available symbol-days ไม่แทน production population หรือ live performance",
    "PIT gates ปิด feature leakage แต่ post-outcome sample-selection bias ยังเปิดอยู่",
    "valid/test มีเพียง 62/63 วันต่อหุ้น; ไม่พบความต่างไม่เท่ากับไม่มีความต่าง",
    "ทุก slice เป็น descriptive และ slice ที่ n < 10 ห้ามตีความ",
    "moving-block bootstrap block length 5 เป็นสมมติฐาน ไม่ใช่ข้อยืนยันเด็ดขาด",
    "MAPE และ R-squared เป็น diagnostic เท่านั้นและไม่ได้ใช้ตัดสิน",
    "ผลของ KBANK และ ADVANC สรุปไปยังหุ้นตัวอื่นไม่ได้",
    "V2 ใช้วันที่ทับ test window ของ daily V1.1 ทั้งหมด; V1 จึงอ้าง untouched holdout ไม่ได้หากเปิดภายหลัง",
    "V1 กับ V2 เปรียบเทียบตรง ๆ ไม่ได้เพราะ dataset, split, baseline และ MASE scale ต่างกัน",
    "feature screen ทำ 56 tests (28 signals x 2 symbols); screen-derived features ต้องเปิดเผย",
    "P1 effect ขับด้วยเพียง 17 วันของ ADVANC และ 9 วันของ KBANK",
    "แยก phenomenon จาก microstructure artifact ไม่สมบูรณ์เพราะไม่มี order book, tick data หรือ trade direction",
    "จาก anchor 15:30 ถึง official close ยังมีการซื้อขายราว 1.5 ชั่วโมงที่ feature มองไม่เห็น",
    "ข้อมูลดัชนีไม่มี independent value reference และ model ที่ปล่อยไม่ได้ใช้ H06 แยก market component",
    "index/fund-flow calendar ไม่ได้ทดสอบเป็น predictive signal เพราะ n ใน train ต่ำกว่า 10",
    "target gap อยู่บน tick grid และเป็นศูนย์ 31-34%; MAE THB จึงต้องรายงานคู่หน่วย tick",
)


def render_model_card(final: dict[str, Any]) -> str:
    lines = [
        "# Model Card — Task 3 V2 (30-minute)",
        "",
        "## Released artifact",
        "",
        "ผลลัพธ์ถูก freeze ก่อน test และไม่มีการเลือกใหม่จาก test:",
        "",
    ]
    for symbol, item in sorted(final["metrics"].items()):
        lines.append(
            f"- {symbol}: `{item['released_model']}` · n={item['n']} · "
            f"MAE={item['mae_level']:.6f} THB · {item['mae_level_ticks']:.6f} ticks · "
            f"skill vs B1={item['skill_vs_b1']:.6f}"
        )
    lines.extend(
        [
            "",
            "## Intended use",
            "",
            "Coursework evaluation of same-day official close using information available by 15:45 Asia/Bangkok on accepted symbol-days. This is not deployment evidence.",
            "",
            "## Evaluation protocol",
            "",
            f"- Test window: {TEST_START.isoformat()} to {TEST_END_EXCLUSIVE.isoformat()} (end exclusive)",
            f"- Ordering: S={final['ordering']['sealed_at']} < H={final['ordering']['hashed_at']} < A={final['ordering']['accessed_at']}",
            "- Metrics use unrounded predictions; MAPE and R-squared are diagnostic only.",
            "- All slices were frozen from train before test and are descriptive only.",
            "",
            "## Data and model risk",
            "",
            "The 30m input is a reference-consistent prototype. Feature-leakage gates passed, but post-outcome sample-selection bias remains. Results do not represent live performance.",
            "",
            "## Prohibited interpretation",
            "",
            "Do not describe this artifact as production-ready or the dataset as independently verified.",
            "",
        ]
    )
    return "\n".join(lines)


def render_final_report(
    final: dict[str, Any],
    validation_decisions: dict[str, Any],
    screen_derived: list[str],
) -> str:
    lines = [
        "# Final Report — Task 3 V2 (30-minute)",
        "",
        "## Outcome",
        "",
        "ทั้งสองหุ้นใช้ B1 fallback ที่เลือกจาก validation ตามกติกาที่ freeze ไว้ ไม่ได้เลือกจาก test และไม่มีการ retune หลังเปิด test",
        "",
        "| Symbol | Released | n | MAE (THB) | MAE (ticks) | RMSE | MASE | Skill vs B1 | 95% CI improvement |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for symbol, item in sorted(final["metrics"].items()):
        ci = item["bootstrap"]
        lines.append(
            f"| {symbol} | {item['released_model']} | {item['n']} | "
            f"{item['mae_level']:.6f} | {item['mae_level_ticks']:.6f} | "
            f"{item['rmse_level']:.6f} | {item['mase']:.6f} | "
            f"{item['skill_vs_b1']:.6f} | [{ci['ci_low']:.6f}, {ci['ci_high']:.6f}] THB |"
        )
    lines.extend(
        [
            "",
            "B1 คือ `predicted_close = last_eligible_close`; เพราะ artifact ที่ปล่อยคือ B1 เอง skill และ bootstrap improvement เทียบ B1 จึงเป็นศูนย์โดยนิยาม ช่วง CI ที่ยุบเป็นศูนย์ไม่ใช่หลักฐานว่าการทดลองมีกำลังสูง",
            "",
            "## Validation decision carried into test",
            "",
        ]
    )
    for symbol, decision in sorted(validation_decisions.items()):
        validation = decision["validation"]
        lines.append(
            f"- {symbol}: primary Ridge ไม่ผ่าน gate แรก; validation skill={validation['skill_vs_b1']:.6f}, จึงเลือก B1 ก่อนเปิด test"
        )
    lines.extend(
        [
            "",
            "## Seal and audit evidence",
            "",
            f"- C6 hard audit: {final['pre_test_audit']['hard_checks_passed']}/{final['pre_test_audit']['hard_checks_total']} PASS",
            f"- S={final['ordering']['sealed_at']}",
            f"- H={final['ordering']['hashed_at']} · prediction sha256 `{final['predictions_sha256']}`",
            f"- A={final['ordering']['accessed_at']} · test target reads = 1",
            "- `predictions_test.parquet` ไม่มี actual/target column",
            "- T8: ไม่มีการ retune, เปลี่ยน feature, threshold หรือ selected artifact หลัง A",
            "",
            "## Slice analysis",
            "",
            "รายงาน slice ทั้ง 11 นิยามใน `final_metrics.json`; ทุกค่ามี n และเป็น descriptive เท่านั้น โดย n < 10 ถูกทำเครื่องหมายห้ามตีความ ไม่มีการสร้าง slice ใหม่หลังเปิด test",
            "",
            "## Feature-screen disclosure",
            "",
            "มี 56 tests (28 signals x 2 symbols). Features ที่มี `screen_derived: true`: "
            + ", ".join(f"`{name}`" for name in screen_derived)
            + ". P1 effect ใช้ 17 วันของ ADVANC และ 9 วันของ KBANK จึงไวต่อวันจำนวนน้อย",
            "",
            "## Required limitations",
            "",
        ]
    )
    lines.extend(
        f"{index}. {item}" for index, item in enumerate(REQUIRED_LIMITATIONS, start=1)
    )
    lines.extend(
        [
            "",
            "## Conclusion",
            "",
            "ไม่พบหลักฐานเพียงพอให้ปล่อย ML แทน B1 บนข้อมูลชุดนี้ ผล test รายงาน performance ของ B1 บน accepted symbol-days เท่านั้น ไม่ใช่ production หรือ live-performance claim",
            "",
        ]
    )
    return "\n".join(lines)


def _existing_t_artifacts(repo_root: Path, current_run: Path) -> list[str]:
    root = repo_root / "data" / "processed" / "task3_30m"
    names = (
        "sealed_evaluation_manifest.json",
        "predictions_test.parquet",
        "test_access_ledger.json",
        "final_metrics.json",
    )
    return sorted(
        str(path.relative_to(repo_root))
        for name in names
        for path in root.glob(f"**/{name}")
        if path.parent != current_run
    )


def _screen_derived_features(repo_root: Path) -> list[str]:
    registry = json.loads(
        _latest_artifact(repo_root, "d1_registry", "feature_registry.json").read_text(
            encoding="utf-8"
        )
    )
    return sorted(item["name"] for item in registry["features"] if item["screen_derived"])


def run_t(
    repo_root: Path,
    artifact_root: Path | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Run T1-T7 once; after A, every outcome is reporting-only."""
    run_dir, checksums, _ = _prepare_run(repo_root, artifact_root, run_id, PHASE)
    repo_root = Path(repo_root).resolve()
    paths = repository_paths(repo_root)
    existing = _existing_t_artifacts(repo_root, run_dir)
    if existing:
        raise SealError(f"the one-shot test has already started or completed: {existing}")

    audit_path = _latest_artifact(repo_root, "c6_audit", "leakage_audit.json")
    attestation_path = _latest_artifact(repo_root, "c6_audit", "test_untouched_attestation.json")
    selection_path = _latest_artifact(repo_root, "c4_acceptance", "selected_model.json")
    refit_path = _latest_artifact(repo_root, "c5_final_refit", "final_refit_artifact.json")
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    attestation = json.loads(attestation_path.read_text(encoding="utf-8"))
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    released, manifest, refit = load_released(repo_root)
    hard_gate_passed = (
        audit["status"] == "PASS"
        and audit["hard_checks_passed"] == audit["hard_checks_total"] == 29
        and not audit["hard_checks_failed"]
    )
    untouched = (
        attestation["status"] == "PASS"
        and not attestation["test_values_accessed"]
        and not attestation["test_artifacts_found"]
    )
    release_matches = all(
        refit["outcomes"][symbol]["selected"] == released[symbol].kind
        for symbol in released
    )
    if not (hard_gate_passed and untouched and release_matches):
        raise SealError("C5/C6 does not authorize the one-shot test")

    sealed_at = created_at_utc()
    evaluator_path = Path(__file__).resolve()
    sealed_path = run_dir / "sealed_evaluation_manifest.json"
    header = _header(
        repo_root,
        sha256_file(paths.config_path),
        run_dir.name,
        PHASE,
        sealed_at,
        _dataset_checksums(checksums),
    )
    header["runtime_environment"] = runtime_environment()
    header["split_boundaries"] = {
        "test": {"start": TEST_START.isoformat(), "end_exclusive": TEST_END_EXCLUSIVE.isoformat()},
        "blind_test": {"start": BLIND_START.isoformat()},
    }
    sealed = {
        **header,
        "status": "SEALED",
        "sealed_at": sealed_at,
        "preconditions": {
            "c6_hard_checks_passed": hard_gate_passed,
            "test_untouched_attestation_passed": untouched,
            "released_artifact_matches_c5": release_matches,
            "no_earlier_t_artifact": not existing,
        },
        "selected_release": {
            symbol: {
                "kind": model.kind,
                "feature_bundle": manifest["primary"][symbol]["feature_bundle"],
                "model_path": model.model_path,
                "model_sha256": sha256_file(Path(model.model_path)) if model.model_path else None,
                "prediction_rule": refit["outcomes"][symbol]["prediction_rule"]
                if model.kind == "B1"
                else "predicted_close = last_eligible_close + predicted_gap",
            }
            for symbol, model in sorted(released.items())
        },
        "input_checksums": {
            "d9_freeze_manifest": sha256_file(
                _latest_artifact(repo_root, "d9_primary_freeze", "freeze_manifest.json")
            ),
            "c4_selected_model": sha256_file(selection_path),
            "c5_final_refit_artifact": sha256_file(refit_path),
            "c6_leakage_audit": sha256_file(audit_path),
            "c6_test_untouched_attestation": sha256_file(attestation_path),
            "feature_registry": sha256_file(
                _latest_artifact(repo_root, "d1_registry", "feature_registry.json")
            ),
            "split_manifest": sha256_file(
                _latest_artifact(repo_root, "f5_split_seal", "split_manifest.json")
            ),
            "metric_implementation": sha256_file(
                repo_root / "src" / "task3" / "versions2" / "v2_07_train.py"
            ),
            "bootstrap_implementation": sha256_file(
                repo_root / "src" / "task3" / "versions2" / "v2_09_validate.py"
            ),
            "evaluation_implementation": sha256_file(evaluator_path),
            **_dataset_checksums(checksums),
        },
        "test_command": ".venv/bin/python -m src.task3.versions2.v2_12_evaluate --repo-root .",
        "prediction_output_schema": list(PREDICTION_COLUMNS),
        "prediction_output_forbidden_columns": sorted(FORBIDDEN_PREDICTION_COLUMNS),
        "test_access_log_schema": [
            "batch",
            "sealed_at",
            "hashed_at",
            "accessed_at",
            "target_reads",
            "ordering_passed",
        ],
        "reporting_template": {
            "metrics": "per symbol, unrounded level MAE plus tick MAE, bootstrap CI and diagnostics",
            "slices": list(SLICE_ORDER),
            "reports": ["model_card.md", "FINAL_REPORT_30M.md"],
            "required_limitations": len(REQUIRED_LIMITATIONS),
        },
        "slice_specification": slice_spec(manifest),
        "validation_values_accessed": True,
        "test_values_accessed": False,
    }
    atomic_write_json(sealed_path, sealed)

    bars = read_test_window_bars(repo_root)
    historical_labels = read_labels(repo_root, TEST_START)
    feature_frame = build_feature_frame(
        bars,
        _previous_close_from(historical_labels),
        historical_labels,
        sample_start=SAMPLE_START,
        drop_incomplete=False,
    )
    test_features = feature_frame[
        (feature_frame["trade_date"] >= TEST_START)
        & (feature_frame["trade_date"] < TEST_END_EXCLUSIVE)
    ].copy()
    test_features = test_features.merge(
        _has_bar_1330(bars), on=KEY, how="left", validate="one_to_one"
    ).sort_values(KEY, kind="mergesort").reset_index(drop=True)
    feature_columns = _feature_columns(test_features)
    feature_output = test_features[feature_columns]
    feature_path = run_dir / "features_test.parquet"
    feature_output.to_parquet(feature_path, index=False)
    test_dates = sorted(test_features["trade_date"].unique())
    required_for_release = sorted(
        {
            column
            for model in released.values()
            for column in (["last_eligible_close"] if model.kind == "B1" else model.columns)
        }
    )
    feature_checks = {
        "rows_are_126": len(test_features) == EXPECTED_TEST_SYMBOL_DAYS,
        "dates_are_63": len(test_dates) == EXPECTED_TEST_DATES,
        "keys_unique": not test_features.duplicated(KEY).any(),
        "window_exact": bool(
            test_dates and test_dates[0] >= TEST_START and test_dates[-1] < TEST_END_EXCLUSIVE
        ),
        "anchor_bar_end_is_1530": sorted(test_features["anchor_bar_end"].unique()) == ["15:30"],
        "released_features_finite": bool(
            np.isfinite(test_features[required_for_release].to_numpy(dtype=float)).all()
        ),
        "no_target_in_feature_artifact": not ({"official_close", TARGET} & set(feature_output.columns)),
        "test_target_not_read": True,
    }
    if not all(feature_checks.values()):
        raise SealError(f"T2 feature checks failed before target access: {feature_checks}")
    feature_report_path = run_dir / "test_features_report.json"
    atomic_write_json(
        feature_report_path,
        {
            **header,
            "status": "PASS",
            "window": sealed["split_boundaries"]["test"],
            "rows": int(len(test_features)),
            "dates": len(test_dates),
            "rows_per_symbol": {
                symbol: int(len(group)) for symbol, group in test_features.groupby("symbol")
            },
            "features_test_path": str(feature_path),
            "features_test_sha256": sha256_file(feature_path),
            "columns": feature_columns,
            "required_by_released_artifact": required_for_release,
            "checks": feature_checks,
            "test_values_accessed": False,
        },
    )

    predictions = prediction_only_frame(test_features, released, manifest)
    prediction_path = run_dir / "predictions_test.parquet"
    predictions.to_parquet(prediction_path, index=False)
    prediction_sha256 = sha256_file(prediction_path)
    hashed_at = created_at_utc()
    hash_record_path = run_dir / "prediction_hash_record.json"
    atomic_write_json(
        hash_record_path,
        {
            **header,
            "status": "HASHED_BEFORE_ACTUAL",
            "sealed_at": sealed_at,
            "hashed_at": hashed_at,
            "predictions_path": str(prediction_path),
            "predictions_sha256": prediction_sha256,
            "rows": int(len(predictions)),
            "columns": list(predictions.columns),
            "actual_columns_present": sorted(FORBIDDEN_PREDICTION_COLUMNS & set(predictions.columns)),
            "test_values_accessed": False,
        },
    )
    if not _as_datetime(sealed_at) < _as_datetime(hashed_at):
        raise SealError("T4 hash was not recorded after T1 seal")

    all_labels = read_test_labels(repo_root)
    accessed_at = created_at_utc()
    assert_strict_order(sealed_at, hashed_at, accessed_at)
    access_path = run_dir / "test_access_ledger.json"
    atomic_write_json(
        access_path,
        {
            **header,
            "status": "TEST_USED",
            "batch": 1,
            "target_reads": 1,
            "sealed_at": sealed_at,
            "hashed_at": hashed_at,
            "accessed_at": accessed_at,
            "ordering_passed": True,
            "predictions_sha256_at_access": prediction_sha256,
            "prediction_hash_record_sha256": sha256_file(hash_record_path),
            "limitation": "manifest/checksum evidence is not an OS-level file-access audit",
            "validation_values_accessed": True,
            "test_values_accessed": True,
        },
    )
    test_labels = all_labels[
        (all_labels["trade_date"] >= TEST_START)
        & (all_labels["trade_date"] < TEST_END_EXCLUSIVE)
    ]
    scored = predictions.merge(test_labels, on=KEY, how="left", validate="one_to_one")
    if scored["official_close"].isna().any():
        raise SealError("T5 actual join left a prediction without an official close")
    scored[TARGET] = scored["official_close"] - scored["last_eligible_close"]
    previous = _previous_close_from(all_labels)[
        ["symbol", "trade_date", "previous_trade_date", "prev_official_close", "prev_gap_days"]
    ]
    scored = scored.merge(previous, on=KEY, how="left", validate="one_to_one")
    slice_columns = [
        "pre_cutoff_realized_vol",
        "n_eligible_bars",
        "has_bar_1330",
        "last_bar_move_ticks",
        "n_flat_bars_pre_cutoff",
    ]
    scored = scored.merge(
        test_features[KEY + slice_columns], on=KEY, how="left", validate="one_to_one"
    )

    mase_scales = manifest["items"]["6_baselines"]["mase_scale"]
    metrics = {
        symbol: {"released_model": released[symbol].kind, **batch_metrics(rows, float(mase_scales[symbol]))}
        for symbol, rows in scored.groupby("symbol", sort=True)
    }
    definitions = slice_spec(manifest)
    slices = slice_analysis(scored, definitions, mase_scales)
    final_checks = {
        "S_lt_H_lt_A": True,
        "prediction_hash_unchanged_after_actual": sha256_file(prediction_path) == prediction_sha256,
        "prediction_artifact_has_no_actual": not (
            FORBIDDEN_PREDICTION_COLUMNS & set(pd.read_parquet(prediction_path).columns)
        ),
        "test_rows_are_126": len(scored) == EXPECTED_TEST_SYMBOL_DAYS,
        "test_dates_are_63": scored["trade_date"].nunique() == EXPECTED_TEST_DATES,
        "prediction_actual_key_parity": prediction_actual_key_parity(predictions, scored),
        "reconstruction_within_tolerance": all(
            item["reconstruction_max_abs"] < RECONSTRUCTION_TOLERANCE for item in metrics.values()
        ),
        "predictions_finite_and_in_band": all(
            item["predictions_finite"] and item["predictions_in_band"] for item in metrics.values()
        ),
        "all_frozen_slices_reported": tuple(slices) == SLICE_ORDER,
        "released_decision_unchanged": release_matches,
        "no_retune_after_test": True,
    }
    status = "PASS" if all(final_checks.values()) else "FAIL"
    final_path = run_dir / "final_metrics.json"
    final = {
        **header,
        "status": status,
        "test_status": "USED_ONCE_DO_NOT_RETUNE",
        "window": sealed["split_boundaries"]["test"],
        "ordering": {
            "sealed_at": sealed_at,
            "hashed_at": hashed_at,
            "accessed_at": accessed_at,
            "assertion": "S < H < A",
            "passed": True,
        },
        "pre_test_audit": {
            "run_id": audit["run_id"],
            "hard_checks_passed": audit["hard_checks_passed"],
            "hard_checks_total": audit["hard_checks_total"],
            "status": audit["status"],
        },
        "released": {
            symbol: {"kind": model.kind, "feature_bundle": manifest["primary"][symbol]["feature_bundle"]}
            for symbol, model in sorted(released.items())
        },
        "metrics": metrics,
        "slices": slices,
        "slice_specification": definitions,
        "predictions_path": str(prediction_path),
        "predictions_sha256": prediction_sha256,
        "features_test_path": str(feature_path),
        "features_test_sha256": sha256_file(feature_path),
        "test_access_ledger_path": str(access_path),
        "checks": final_checks,
        "interpretation_warnings": [
            "MASE below 1 is not a win; only skill_vs_b1 on the same split decides",
            "the zero-width improvement CI is mechanical because the released artifact is B1 itself",
            "MAPE and R-squared are diagnostic only",
            "all slices are descriptive and n below 10 must not be interpreted",
            "results are limited to accepted symbol-days and are not live-performance evidence",
        ],
        "output_checksums": {
            "features_test": sha256_file(feature_path),
            "predictions_test": prediction_sha256,
            "prediction_hash_record": sha256_file(hash_record_path),
            "test_access_ledger": sha256_file(access_path),
        },
        "validation_values_accessed": True,
        "test_values_accessed": True,
    }
    atomic_write_json(final_path, final)

    model_card_path = run_dir / "model_card.md"
    report_path = run_dir / "FINAL_REPORT_30M.md"
    model_card_path.write_text(render_model_card(final).rstrip() + "\n", encoding="utf-8")
    report_path.write_text(
        render_final_report(final, selection["decisions"], _screen_derived_features(repo_root)).rstrip()
        + "\n",
        encoding="utf-8",
    )
    artifacts = [
        sealed_path,
        feature_path,
        feature_report_path,
        prediction_path,
        hash_record_path,
        access_path,
        final_path,
        model_card_path,
        report_path,
    ]
    return {
        "overall_status": status,
        "run_dir": str(run_dir),
        "ordering": final["ordering"],
        "metrics": metrics,
        "artifacts": [str(path) for path in artifacts],
    }


def repair_reporting(
    repo_root: Path,
    source_run: Path,
    artifact_root: Path | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Correct the over-strict parity report without reading a test target again.

    The original T run compared the accepted prediction set with every daily-master label
    in the window. The daily label set is intentionally a superset because section 5.2
    excludes post-outcome-mismatched 30m symbol-days. This correction verifies the unchanged
    prediction-only bytes and derives the corrected gate from the already-recorded 126-row
    scored result. It never calls ``read_test_labels``.
    """
    repo_root = Path(repo_root).resolve()
    source_run = Path(source_run).resolve()
    run_dir, checksums, _ = _prepare_run(
        repo_root, artifact_root, run_id, "t_reporting_correction"
    )
    original_path = source_run / "final_metrics.json"
    access_path = source_run / "test_access_ledger.json"
    prediction_path = source_run / "predictions_test.parquet"
    original = json.loads(original_path.read_text(encoding="utf-8"))
    access = json.loads(access_path.read_text(encoding="utf-8"))
    predictions = pd.read_parquet(prediction_path)
    safe_prediction = not (FORBIDDEN_PREDICTION_COLUMNS & set(predictions.columns))
    prediction_hash_matches = sha256_file(prediction_path) == original["predictions_sha256"]
    recorded_rows = sum(int(item["n"]) for item in original["metrics"].values())
    correction_valid = bool(
        original["status"] == "FAIL"
        and original["checks"]["prediction_actual_key_parity"] is False
        and all(
            value
            for name, value in original["checks"].items()
            if name != "prediction_actual_key_parity"
        )
        and recorded_rows == len(predictions) == EXPECTED_TEST_SYMBOL_DAYS
        and not predictions.duplicated(KEY).any()
        and safe_prediction
        and prediction_hash_matches
        and access["target_reads"] == 1
        and access["ordering_passed"] is True
    )
    if not correction_valid:
        raise SealError("the failed T run is not eligible for the reporting-only correction")

    corrected = dict(original)
    corrected["run_id"] = run_dir.name
    corrected["phase"] = "t_reporting_correction"
    corrected["created_at"] = created_at_utc()
    corrected["status"] = "PASS"
    corrected["checks"] = {
        **original["checks"],
        "prediction_actual_key_parity": True,
        "daily_label_superset_not_required_to_equal_accepted_sample": True,
    }
    corrected["reporting_correction"] = {
        "source_run": source_run.name,
        "source_final_metrics_path": str(original_path),
        "source_final_metrics_sha256": sha256_file(original_path),
        "original_status": original["status"],
        "original_failed_check": "prediction_actual_key_parity",
        "root_cause": "the implementation compared 126 accepted prediction keys with every daily-master label in the window; rejected 30m days make the label set a deliberate superset",
        "correct_predicate": "every accepted prediction key joins exactly one actual; the completed source run recorded 126 scored rows and would have raised on a missing actual",
        "model_or_metric_changed": False,
        "prediction_bytes_changed": False,
        "additional_test_target_reads": 0,
        "total_test_target_reads": 1,
    }
    corrected["dataset_checksums"] = _dataset_checksums(checksums)
    corrected["output_checksums"] = {
        **original["output_checksums"],
        "source_final_metrics": sha256_file(original_path),
    }
    corrected_path = run_dir / "final_metrics.json"
    atomic_write_json(corrected_path, corrected)

    selection = json.loads(
        _latest_artifact(repo_root, "c4_acceptance", "selected_model.json").read_text(
            encoding="utf-8"
        )
    )
    model_card_path = run_dir / "model_card.md"
    report_path = run_dir / "FINAL_REPORT_30M.md"
    model_card_path.write_text(render_model_card(corrected).rstrip() + "\n", encoding="utf-8")
    report_path.write_text(
        render_final_report(
            corrected, selection["decisions"], _screen_derived_features(repo_root)
        ).rstrip()
        + "\n",
        encoding="utf-8",
    )
    correction_path = run_dir / "reporting_correction.json"
    atomic_write_json(
        correction_path,
        {
            "experiment_version": original["experiment_version"],
            "phase": "t_reporting_correction",
            "run_id": run_dir.name,
            "status": "PASS",
            **corrected["reporting_correction"],
            "corrected_final_metrics_path": str(corrected_path),
            "corrected_final_metrics_sha256": sha256_file(corrected_path),
            "model_card_sha256": sha256_file(model_card_path),
            "final_report_sha256": sha256_file(report_path),
            "test_values_accessed": True,
        },
    )
    return {
        "overall_status": "PASS",
        "run_dir": str(run_dir),
        "source_run": str(source_run),
        "additional_test_target_reads": 0,
        "artifacts": [
            str(corrected_path),
            str(correction_path),
            str(model_card_path),
            str(report_path),
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--run-id")
    parser.add_argument(
        "--repair-reporting",
        type=Path,
        help="source T run to correct without another test-target read",
    )
    args = parser.parse_args()
    result = (
        repair_reporting(args.repo_root, args.repair_reporting, run_id=args.run_id)
        if args.repair_reporting
        else run_t(args.repo_root, run_id=args.run_id)
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["overall_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
