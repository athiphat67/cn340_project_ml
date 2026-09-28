"""Score a feature-ready Task 3 request with the frozen peer bundles."""

from __future__ import annotations

import json
import math
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo


BUNDLE = Path(__file__).with_name("v5_same_day_model.json")
BASELINE = Path(__file__).with_name("v53_next_day_baseline.json")
ZONE = ZoneInfo("Asia/Bangkok")
CUTOFF = time(15, 59)
DEADLINE = time(16, 0)


def _positive(value: object, name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be finite and positive")
    try:
        result = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be finite and positive") from error
    if not math.isfinite(result) or result <= 0:
        raise ValueError(f"{name} must be finite and positive")
    return result


def _check(request: dict) -> tuple[str, date, float]:
    symbol = request.get("symbol")
    if symbol not in ("KBANK", "ADVANC"):
        raise ValueError("symbol must be KBANK or ADVANC")
    origin = date.fromisoformat(request["origin_trade_date"])
    asof = datetime.fromisoformat(request["asof"])
    bar_end = datetime.fromisoformat(request["last_bar_end"])
    if asof.tzinfo is None or bar_end.tzinfo is None:
        raise ValueError("asof and last_bar_end require timezones")
    asof, bar_end = asof.astimezone(ZONE), bar_end.astimezone(ZONE)
    if (
        asof.date() != origin
        or not CUTOFF <= asof.time() < DEADLINE
        or bar_end.date() != origin
        or bar_end.time() > CUTOFF
        or (asof - bar_end).total_seconds() > 15 * 60
        or bar_end > asof
        or request.get("last_bar_complete") is not True
    ):
        raise ValueError("origin cutoff or complete-bar availability check failed")
    cutoff = _positive(request.get("cutoff_price"), "cutoff_price")
    close = _positive(request.get("last_bar_close"), "last_bar_close")
    if cutoff != close:
        raise ValueError("cutoff_price must equal last_bar_close")
    return symbol, origin, cutoff


def predict_v5(request: dict, bundle: dict | None = None) -> dict:
    model = bundle if bundle is not None else json.loads(BUNDLE.read_text(encoding="utf-8"))
    symbol, origin, cutoff = _check(request)
    names = model["feature_names"]
    features = request.get("features")
    if not isinstance(features, dict) or set(features) != set(names):
        raise ValueError("features must contain exactly the frozen feature names")
    values = []
    for name in names:
        try:
            value = float(features[name])
        except (TypeError, ValueError) as error:
            raise ValueError(f"invalid feature: {name}") from error
        if not math.isfinite(value):
            raise ValueError(f"nonfinite feature: {name}")
        values.append(value)
    state = model["symbols"][symbol]
    scaled = [(value - mean) / scale for value, mean, scale in zip(values, state["x_mean"], state["x_scale"], strict=True)]
    standardized = state["intercept"] + sum(coefficient * value for coefficient, value in zip(state["coefficients"], scaled, strict=True))
    log_return = standardized * state["y_scale"] + state["y_mean"]
    predicted = cutoff + state["lambda"] * (cutoff * math.exp(log_return) - cutoff)
    if not math.isfinite(predicted):
        raise ValueError("nonfinite prediction")
    return {
        "version": "v5.2",
        "procedure": "M5_RIDGE",
        "symbol": symbol,
        "origin_trade_date": origin.isoformat(),
        "target_trade_date": origin.isoformat(),
        "predicted_close": predicted,
        "cutoff_price": cutoff,
    }


def predict_v53(request: dict, calendar_dates: list[str]) -> dict:
    symbol, origin, cutoff = _check(request)
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    if baseline["procedure"] != "B0_NO_CHANGE" or symbol not in baseline["symbols"]:
        raise ValueError("v5.3 baseline bundle changed")
    sessions = [date.fromisoformat(day) for day in calendar_dates]
    if sessions != sorted(set(sessions)) or origin not in sessions:
        raise ValueError("SET calendar must be ordered, unique and contain origin")
    position = sessions.index(origin)
    if position + 1 >= len(sessions):
        raise ValueError("SET calendar has no next session after origin")
    return {
        "version": "v5.3",
        "procedure": "B0_NO_CHANGE",
        "symbol": symbol,
        "origin_trade_date": origin.isoformat(),
        "target_trade_date": sessions[position + 1].isoformat(),
        "predicted_close": cutoff,
        "cutoff_price": cutoff,
        "ml_finalist_status": "NO_ELIGIBLE_FINALIST",
    }
