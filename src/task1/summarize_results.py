"""Build a readable, regenerable index of Task 1 result artifacts."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

import pandas as pd


DEFAULT_RESULTS_ROOT = Path(__file__).resolve().parents[2] / "result" / "task1"
DEFAULT_OUTPUT_DIR = DEFAULT_RESULTS_ROOT / "model_results"
SUMMARY_COLUMNS = (
    "run_id",
    "run_type",
    "dataset",
    "symbol",
    "model",
    "selected",
    "feature_count",
    "lookback_rows",
    "cv_balanced_accuracy",
    "cv_balanced_accuracy_std",
    "validation_accuracy",
    "validation_balanced_accuracy",
    "validation_f1",
    "selection_reasons",
    "test_evaluated",
    "result_file",
    "run_path",
)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Cannot read JSON manifest: {path}") from error
    if not isinstance(value, dict):
        raise ValueError(f"JSON manifest must contain an object: {path}")
    return value


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes"}


def _as_number(value: Any) -> float | int | None:
    if value is None or value == "" or pd.isna(value):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if number.is_integer() else number


def _format_number(value: Any, digits: int = 4) -> str:
    number = _as_number(value)
    return "-" if number is None else f"{float(number):.{digits}f}"


def _dataset_label(run_id: str, manifest: dict[str, Any]) -> str:
    text = " ".join(
        [
            run_id,
            str(manifest.get("task", "")),
            str(manifest.get("input", {}).get("experiment_config_path", "")),
        ]
    ).lower()
    if "set-export" in text:
        return "SET_DATA_EXPORT direct 30m"
    if "overnight-gap" in text:
        return "Derived 10m→30m + Overnight Gap"
    if "walk-forward-baseline" in text:
        return "Parity baseline"
    if "derived-10m-to-30m" in text:
        return "Derived 10m→30m"
    if "walk-forward" in text:
        return "Walk-forward search"
    return "Existing Task 1 run"


def _manifest_context(run_id: str, run_dir: Path) -> dict[str, Any]:
    manifest_path = run_dir / "run_manifest.json"
    manifest = _read_json(manifest_path) if manifest_path.is_file() else {}
    protocol = manifest.get("protocol", {})
    features = manifest.get("features", {})
    input_data = manifest.get("input", {})
    selected_columns = features.get("selected_columns")
    feature_count = features.get("count")
    if feature_count is None and isinstance(selected_columns, list):
        feature_count = len(selected_columns)
    if isinstance(feature_count, dict):
        feature_count = None
    lookback = protocol.get("train_lookback_rows")
    if lookback is None:
        lookback = protocol.get("train_lookback_rows_by_symbol")
    return {
        "manifest": manifest,
        "dataset": _dataset_label(run_id, manifest),
        "feature_count": feature_count,
        "lookback": lookback,
        "test_evaluated": _as_bool(protocol.get("test_evaluated", False)),
        "input_config": input_data.get("experiment_config_path", ""),
    }


def _context_value(value: Any, symbol: str) -> Any:
    if isinstance(value, dict):
        return value.get(symbol)
    return value


def _base_row(
    *,
    run_id: str,
    run_type: str,
    dataset: str,
    symbol: str,
    model: str,
    context: dict[str, Any],
    result_file: str,
    results_root: Path,
    selected: Any,
    feature_count: Any,
    lookback_rows: Any,
    cv_mean: Any,
    cv_std: Any,
    validation_accuracy: Any,
    validation_balanced_accuracy: Any,
    validation_f1: Any,
    selection_reasons: Any,
) -> dict[str, Any]:
    relative_run = Path("..") / run_id
    return {
        "run_id": run_id,
        "run_type": run_type,
        "dataset": dataset,
        "symbol": symbol,
        "model": model,
        "selected": _as_bool(selected),
        "feature_count": _as_number(feature_count),
        "lookback_rows": _as_number(lookback_rows),
        "cv_balanced_accuracy": _as_number(cv_mean),
        "cv_balanced_accuracy_std": _as_number(cv_std),
        "validation_accuracy": _as_number(validation_accuracy),
        "validation_balanced_accuracy": _as_number(validation_balanced_accuracy),
        "validation_f1": _as_number(validation_f1),
        "selection_reasons": str(selection_reasons or ""),
        "test_evaluated": context["test_evaluated"],
        "result_file": result_file,
        "run_path": f"{relative_run.as_posix()}/",
    }


def _rows_from_training_run(
    run_id: str, run_dir: Path, results_root: Path
) -> list[dict[str, Any]]:
    metrics_path = run_dir / "validation_metrics.csv"
    if not metrics_path.is_file():
        return []
    context = _manifest_context(run_id, run_dir)
    metrics = pd.read_csv(metrics_path)
    required = {"symbol", "model", "validation_accuracy"}
    missing = sorted(required - set(metrics.columns))
    if missing:
        raise ValueError(f"{metrics_path} is missing columns: {missing}")
    rows: list[dict[str, Any]] = []
    for record in metrics.to_dict(orient="records"):
        symbol = str(record["symbol"])
        rows.append(
            _base_row(
                run_id=run_id,
                run_type="training",
                dataset=context["dataset"],
                symbol=symbol,
                model=str(record["model"]),
                context=context,
                result_file="validation_metrics.csv",
                results_root=results_root,
                selected=record.get("selected", False),
                feature_count=_context_value(context["feature_count"], symbol),
                lookback_rows=_context_value(context["lookback"], symbol),
                cv_mean=record.get("best_cv_score"),
                cv_std=None,
                validation_accuracy=record.get("validation_accuracy"),
                validation_balanced_accuracy=record.get(
                    "validation_balanced_accuracy"
                ),
                validation_f1=record.get("validation_f1"),
                selection_reasons=record.get("selection_reasons", ""),
            )
        )
    return rows


def _rows_from_optimizer_run(
    run_id: str, run_dir: Path, results_root: Path
) -> list[dict[str, Any]]:
    summary_path = run_dir / "validation_summary.csv"
    if not summary_path.is_file():
        return []
    context = _manifest_context(run_id, run_dir)
    summary = pd.read_csv(summary_path)
    required = {"symbol", "model", "validation_accuracy"}
    missing = sorted(required - set(summary.columns))
    if missing:
        raise ValueError(f"{summary_path} is missing columns: {missing}")
    rows: list[dict[str, Any]] = []
    for record in summary.to_dict(orient="records"):
        lookback = record.get("lookback_rows")
        if lookback is None:
            label = str(record.get("lookback_label", "full"))
            lookback = None if label == "full" else label
        rows.append(
            _base_row(
                run_id=run_id,
                run_type="walk_forward_optimization",
                dataset=context["dataset"],
                symbol=str(record["symbol"]),
                model=str(record["model"]),
                context=context,
                result_file="validation_summary.csv",
                results_root=results_root,
                selected=True,
                feature_count=record.get("feature_count"),
                lookback_rows=lookback,
                cv_mean=record.get("cv_balanced_accuracy"),
                cv_std=record.get("cv_balanced_accuracy_std"),
                validation_accuracy=record.get("validation_accuracy"),
                validation_balanced_accuracy=record.get(
                    "validation_balanced_accuracy"
                ),
                validation_f1=record.get("validation_f1"),
                selection_reasons="optimizer_selected_candidate",
            )
        )
    return rows


def collect_rows(results_root: Path, output_dir: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for run_dir in sorted(results_root.iterdir()):
        if not run_dir.is_dir() or run_dir.resolve() == output_dir.resolve():
            continue
        run_id = run_dir.name
        rows.extend(_rows_from_training_run(run_id, run_dir, results_root))
        if not (run_dir / "validation_metrics.csv").is_file():
            rows.extend(_rows_from_optimizer_run(run_id, run_dir, results_root))
    rows.sort(
        key=lambda row: (
            row["symbol"],
            row["model"],
            -float(row["validation_balanced_accuracy"] or -1),
            row["run_id"],
        )
    )
    return rows


def _markdown_table(rows: Iterable[dict[str, Any]]) -> str:
    headers = (
        "Run",
        "Dataset",
        "Symbol",
        "Model",
        "Selected",
        "Features",
        "Lookback",
        "Val Accuracy",
        "Val Balanced",
        "CV Balanced",
        "Details",
    )
    lines = [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join("---" for _ in headers) + "|",
    ]
    for row in rows:
        lines.append(
            "| "
            + " | ".join(
                [
                    f"[`{row['run_id']}`]({row['run_path']})",
                    str(row["dataset"]),
                    str(row["symbol"]),
                    str(row["model"]),
                    "Yes" if row["selected"] else "No",
                    str(row["feature_count"] or "-"),
                    str(row["lookback_rows"] or "Full"),
                    _format_number(row["validation_accuracy"]),
                    _format_number(row["validation_balanced_accuracy"]),
                    _format_number(row["cv_balanced_accuracy"]),
                    f"[`{row['result_file']}`]({row['run_path']}{row['result_file']})",
                ]
            )
            + " |"
        )
    return "\n".join(lines)


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SUMMARY_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def build_summary(results_root: Path, output_dir: Path) -> Path:
    results_root = results_root.resolve()
    output_dir = output_dir.resolve()
    if not results_root.is_dir():
        raise FileNotFoundError(results_root)
    rows = collect_rows(results_root, output_dir)
    if not rows:
        raise ValueError(f"No validation result artifacts found under {results_root}")
    output_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(output_dir / "model_results.csv", rows)

    overview_rows = [row for row in rows if row["selected"]]
    markdown = [
        "# Task 1 Model Results Summary",
        "",
        "สร้างจาก validation artifacts ใน `result/task1/*` เพื่อให้อ่านและเปรียบเทียบ",
        "ผลของแต่ละ model ได้ง่ายขึ้น ตารางนี้ไม่ใช้ Test/Holdout ในการจัดอันดับ",
        "",
        "## Selected model overview",
        "",
        _markdown_table(overview_rows),
        "",
        "## All evaluated candidates",
        "",
        "รวมทุก candidate ที่มี validation result ในแต่ละ run; `Selected=Yes` คือ",
        "โมเดลที่ run นั้นเลือกไว้ ไม่ได้แปลว่าเป็นโมเดลที่ดีที่สุดข้ามทุก dataset",
        "",
        _markdown_table(rows),
        "",
        "## How to read this table",
        "",
        "- `Val Accuracy` คือสัดส่วนทายถูกบน Validation",
        "- `Val Balanced` เหมาะสำหรับดูกรณี Even/Odd ไม่สมดุล",
        "- `CV Balanced` มาจาก chronological Train CV",
        "- `Features` และ `Lookback` คือค่าที่บันทึกใน run manifest ถ้ามี",
        "- กดชื่อ run หรือ result file เพื่อเปิดหลักฐานต้นฉบับ",
        "- ทุกแถวใน summary นี้เป็น validation-only; ตรวจ `test_evaluated` ใน CSV",
        "  ก่อนนำผลไปอ้างอิง",
        "",
        f"Generated at UTC: `{datetime.now(timezone.utc).isoformat()}`",
        "",
    ]
    (output_dir / "README.md").write_text("\n".join(markdown), encoding="utf-8")

    by_symbol = output_dir / "by_symbol"
    by_model = output_dir / "by_model"
    by_symbol.mkdir(exist_ok=True)
    by_model.mkdir(exist_ok=True)
    for symbol in sorted({str(row["symbol"]) for row in rows}):
        symbol_rows = [row for row in rows if row["symbol"] == symbol]
        (by_symbol / f"{symbol}.md").write_text(
            f"# Task 1 Results — {symbol}\n\n" + _markdown_table(symbol_rows) + "\n",
            encoding="utf-8",
        )
    for model in sorted({str(row["model"]) for row in rows}):
        model_rows = [row for row in rows if row["model"] == model]
        safe_name = model.replace(" ", "_").replace("/", "_")
        (by_model / f"{safe_name}.md").write_text(
            f"# Task 1 Results — {model}\n\n" + _markdown_table(model_rows) + "\n",
            encoding="utf-8",
        )

    manifest = {
        "schema_version": "1.0",
        "results_root": str(results_root),
        "output_dir": str(output_dir),
        "run_count": len({row["run_id"] for row in rows}),
        "row_count": len(rows),
        "test_results_included": False,
        "artifacts": [
            "README.md",
            "model_results.csv",
            "by_symbol/",
            "by_model/",
        ],
    }
    (output_dir / "summary_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return output_dir


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-root", type=Path, default=DEFAULT_RESULTS_ROOT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_argument_parser().parse_args(argv)
    output = build_summary(args.results_root, args.output_dir)
    print(f"[Task 1 results] Summary written to: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
