"""Score one feature-ready Task 3 request without loading a training artifact."""

from __future__ import annotations

import argparse
import json
import math
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo


BUNDLE = Path(__file__).with_name("v5_same_day_model.json")
BASELINE = Path(__file__).with_name("v53_next_day_baseline.json")
V53_RIDGE = Path(__file__).with_name("v53_next_day_provisional_ridge.json")
ZONE = ZoneInfo("Asia/Bangkok")
CUTOFF = time(15, 59)
DEADLINE = time(16, 0)


def _finite_positive(value: object, name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite positive number")
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be a finite positive number") from error
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"{name} must be a finite positive number")
    return number


def _check_request(request: dict) -> tuple[str, date, float]:
    symbol = request.get("symbol")
    if symbol not in ("KBANK", "ADVANC"):
        raise ValueError("symbol must be KBANK or ADVANC")
    origin = date.fromisoformat(request["origin_trade_date"])
    asof = datetime.fromisoformat(request["asof"])
    bar_end = datetime.fromisoformat(request["last_bar_end"])
    if asof.tzinfo is None or bar_end.tzinfo is None:
        raise ValueError("asof and last_bar_end require timezones")
    asof, bar_end = asof.astimezone(ZONE), bar_end.astimezone(ZONE)
    if (asof.date() != origin or not CUTOFF <= asof.time() < DEADLINE
            or bar_end.date() != origin or bar_end.time() > CUTOFF
            or (asof - bar_end).total_seconds() > 15 * 60
            or bar_end > asof or request.get("last_bar_complete") is not True):
        raise ValueError("origin cutoff or complete-bar availability check failed")
    cutoff = _finite_positive(request.get("cutoff_price"), "cutoff_price")
    close = _finite_positive(request.get("last_bar_close"), "last_bar_close")
    if cutoff != close:
        raise ValueError("cutoff_price must equal the last eligible complete bar close")
    return symbol, origin, cutoff


def predict_v5(request: dict, bundle: dict | None = None) -> dict:
    """Predict same-session official close from exactly the frozen 11 features."""
    model = bundle if bundle is not None else json.loads(BUNDLE.read_text(encoding="utf-8"))
    symbol, origin, cutoff = _check_request(request)
    names = model["feature_names"]
    features = request.get("features")
    if not isinstance(features, dict) or set(features) != set(names):
        raise ValueError("features must contain exactly the frozen feature names")
    x = []
    for name in names:
        try:
            number = float(features[name])
        except (TypeError, ValueError) as error:
            raise ValueError(f"invalid feature: {name}") from error
        if not math.isfinite(number):
            raise ValueError(f"nonfinite feature: {name}")
        x.append(number)
    state = model["symbols"][symbol]
    scaled = [(value - mean) / scale for value, mean, scale in
              zip(x, state["x_mean"], state["x_scale"], strict=True)]
    standardized = state["intercept"] + sum(
        coefficient * value for coefficient, value in
        zip(state["coefficients"], scaled, strict=True))
    log_return = standardized * state["y_scale"] + state["y_mean"]
    predicted = cutoff + state["lambda"] * (cutoff * math.exp(log_return) - cutoff)
    if not math.isfinite(predicted):
        raise ValueError("nonfinite prediction")
    return {"version": "v5.2", "procedure": "M5_RIDGE", "symbol": symbol,
            "origin_trade_date": origin.isoformat(),
            "target_trade_date": origin.isoformat(),
            "predicted_close": predicted, "cutoff_price": cutoff}


def _next_session(origin: date, calendar_dates: list[str]) -> date:
    sessions = [date.fromisoformat(day) for day in calendar_dates]
    if sessions != sorted(set(sessions)) or origin not in sessions:
        raise ValueError("SET calendar must be ordered, unique and contain the origin")
    position = sessions.index(origin)
    if position + 1 >= len(sessions):
        raise ValueError("SET calendar has no next session after the origin")
    return sessions[position + 1]


def predict_v53(request: dict, calendar_dates: list[str]) -> dict:
    """Predict the next official SET session with the accepted B0 procedure."""
    symbol, origin, cutoff = _check_request(request)
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    if baseline["procedure"] != "B0_NO_CHANGE" or symbol not in baseline["symbols"]:
        raise ValueError("v5.3 baseline bundle changed")
    target = _next_session(origin, calendar_dates)
    return {"version": "v5.3", "procedure": "B0_NO_CHANGE", "symbol": symbol,
            "origin_trade_date": origin.isoformat(),
            "target_trade_date": target.isoformat(),
            "predicted_close": cutoff, "cutoff_price": cutoff,
            "ml_finalist_status": "NO_ELIGIBLE_FINALIST"}


def predict_v53_ridge(request: dict, calendar_dates: list[str], bundle: dict | None = None) -> dict:
    """Score the authorized provisional Ridge export; preserve its research warning."""
    model = bundle if bundle is not None else json.loads(V53_RIDGE.read_text(encoding="utf-8"))
    symbol, origin, cutoff = _check_request(request)
    if (model["procedure"] != "A01_RIDGE"
            or model["target_representation"] != "T1_GAP"
            or model["research_status"] != "DEPLOYMENT_OVERRIDE_NOT_M5_R_OR_FINALIST"):
        raise ValueError("v5.3 provisional Ridge bundle changed")
    target = _next_session(origin, calendar_dates)
    names = model["feature_names"]
    features = request.get("features")
    if not isinstance(features, dict) or set(features) != set(names):
        raise ValueError("features must contain exactly the frozen feature names")
    x = []
    for name in names:
        try:
            number = float(features[name])
        except (TypeError, ValueError) as error:
            raise ValueError(f"invalid feature: {name}") from error
        if not math.isfinite(number):
            raise ValueError(f"nonfinite feature: {name}")
        x.append(number)
    state = model["symbols"][symbol]
    standardized = state["intercept"] + sum(
        coefficient * (value - mean) / scale
        for coefficient, value, mean, scale in zip(
            state["coefficients"], x, state["x_mean"], state["x_scale"], strict=True))
    predicted = cutoff + standardized * state["y_scale"] + state["y_mean"]
    if not math.isfinite(predicted) or predicted <= 0:
        raise ValueError("nonfinite or nonpositive prediction")
    return {"version": "v5.3", "procedure": "A01_RIDGE", "symbol": symbol,
            "origin_trade_date": origin.isoformat(),
            "target_trade_date": target.isoformat(),
            "predicted_close": predicted, "cutoff_price": cutoff,
            "research_status": model["research_status"],
            "ml_finalist_status": model["ml_finalist_status"]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", choices=("v5", "v5.3", "v5.3-ridge"), required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--calendar", type=Path)
    args = parser.parse_args()
    request = json.loads(args.input.read_text(encoding="utf-8"))
    if args.version in ("v5.3", "v5.3-ridge"):
        if args.calendar is None:
            parser.error("--calendar is required for v5.3")
        calendar = json.loads(args.calendar.read_text(encoding="utf-8"))
        prediction = (predict_v53_ridge(request, calendar["dates"])
                      if args.version == "v5.3-ridge" else predict_v53(request, calendar["dates"]))
    else:
        prediction = predict_v5(request)
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.write_text(json.dumps(prediction, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
