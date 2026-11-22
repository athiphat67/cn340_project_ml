"""Create Task 1 V2 predictions from bars available by the 15:45 cutoff."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Sequence

import joblib
import numpy as np
import pandas as pd

from .contracts import load_v2_settings
from .data import load_v2_prediction_inputs
from .features import build_v2_prediction_features
from .models import blend_with_poisson_baseline, probability_odd


def _baseline_probability(name: str, row: pd.Series) -> float:
    mapping = {
        "baseline_poisson_parity": "poisson_odd_probability",
        "baseline_transition_60": "transition_odd_probability_60",
        "baseline_cutoff_parity": "cutoff_tick_parity",
    }
    if name not in mapping:
        raise ValueError(
            f"Deployment baseline {name} has no point-in-time prediction contract"
        )
    return float(row[mapping[name]])


def run_prediction(
    *,
    daily_path: Path,
    intraday_path: Path,
    market_context_path: Path,
    experiment_path: Path,
    model_run_directory: Path,
    trade_date: pd.Timestamp,
    output_path: Path,
) -> pd.DataFrame:
    """Predict both symbols without loading or exporting the target-day close."""

    requested = pd.Timestamp(trade_date).normalize()
    settings = load_v2_settings(experiment_path)
    inputs = load_v2_prediction_inputs(
        daily_path=daily_path,
        intraday_path=intraday_path,
        market_context_path=market_context_path,
        settings=settings,
        trade_date=requested,
    )
    features = build_v2_prediction_features(
        daily=inputs.daily,
        intraday=inputs.intraday,
        market_context=inputs.market_context,
        settings=settings,
        trade_date=requested,
    )
    run_directory = model_run_directory.resolve()
    selection = json.loads(
        (run_directory / "selection.json").read_text(encoding="utf-8")
    )
    rows: list[dict[str, object]] = []
    generated = datetime.now(timezone.utc).isoformat()
    for feature_row in features.frame.itertuples(index=False):
        symbol = str(feature_row.symbol)
        row = pd.Series(feature_row._asdict())
        choice = selection[symbol]
        deployment = str(choice["deployment_choice"])
        if deployment.startswith("baseline_"):
            probability = _baseline_probability(deployment, row)
            threshold = 0.5
        else:
            bundle = joblib.load(
                run_directory / "models" / f"{symbol.lower()}_ml_champion.joblib"
            )
            contract = bundle["contract"]
            columns = tuple(contract["feature_columns"])
            matrix = pd.DataFrame([{column: float(row[column]) for column in columns}])
            model_probability = probability_odd(bundle["estimator"], matrix)
            probability = float(
                blend_with_poisson_baseline(
                    model_probability,
                    pd.DataFrame([row]),
                    blend_weight=float(contract.get("blend_weight", 1.0)),
                )[0]
            )
            threshold = float(contract["threshold"])
        prediction = int(probability >= threshold)
        audit = features.cutoff_audit[
            features.cutoff_audit["symbol"] == symbol
        ].iloc[0]
        rows.append(
            {
                "trade_date": requested.date().isoformat(),
                "symbol": symbol,
                "prediction": prediction,
                "prediction_label": "Odd" if prediction else "Even",
                "probability_odd": probability,
                "decision_threshold": threshold,
                "deployment_choice": deployment,
                "last_usable_bar_end": pd.Timestamp(
                    audit["last_usable_bar_end"]
                ).isoformat(),
                "prediction_cutoff": f"{settings.prediction_time} {settings.timezone}",
                "generated_at_utc": generated,
                "actual": pd.NA,
            }
        )
    output = pd.DataFrame(rows).sort_values("symbol", kind="stable").reset_index(
        drop=True
    )
    if output_path.exists():
        raise FileExistsError(f"Prediction output already exists: {output_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output.to_csv(output_path, index=False)
    return output


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily-data", required=True, type=Path)
    parser.add_argument("--intraday-data", required=True, type=Path)
    parser.add_argument("--market-context-data", required=True, type=Path)
    parser.add_argument(
        "--experiment-config",
        type=Path,
        default=Path("src/task1/v2/experiment.yaml"),
    )
    parser.add_argument("--model-run-directory", required=True, type=Path)
    parser.add_argument("--trade-date", required=True, type=pd.Timestamp)
    parser.add_argument("--output", required=True, type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    arguments = build_argument_parser().parse_args(argv)
    output = run_prediction(
        daily_path=arguments.daily_data,
        intraday_path=arguments.intraday_data,
        market_context_path=arguments.market_context_data,
        experiment_path=arguments.experiment_config,
        model_run_directory=arguments.model_run_directory,
        trade_date=arguments.trade_date,
        output_path=arguments.output,
    )
    print(output.drop(columns=["actual"]).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
