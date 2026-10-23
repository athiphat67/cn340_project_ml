"""Deployment API with a hard 08:30 deadline and explicitly marked historical replay."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn

from .data import clean_daily, date_value, read_daily, read_minutes, sha256
from .features import build_features
from .models import predict_probability


def clock_now(timezone):
    return pd.Timestamp.now(tz=timezone)


def load_bundle(directory: str | Path) -> dict:
    """Load trusted local joblib only; a checksum is integrity, not authentication."""
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    path = directory / "task1_preopen_bundle.joblib"
    if sha256(path) != manifest["bundle_sha256"]:
        raise ValueError("Bundle checksum mismatch")
    if manifest["environment"]["sklearn"] != sklearn.__version__:
        raise ValueError("scikit-learn version mismatch; refit or use the training version")
    bundle = joblib.load(path)
    if bundle["metadata"] != {k: v for k, v in manifest.items() if k != "bundle_sha256"}:
        raise ValueError("Manifest metadata differs from serialized model")
    if bundle["metadata"]["target_definition"] != "floor(raw_official_close_in_baht) % 2":
        raise ValueError("This predictor requires the integer-baht v3 target")
    return bundle


def predict_preopen(bundle: dict, daily: pd.DataFrame, target_date, *,
                    expected_previous_session, minutes=None, replay_at=None,
                    session_dates=None) -> pd.DataFrame:
    """Predict both symbols from raw prior history using the training feature builder.

    Live mode uses the actual clock. replay_at deliberately produces historical
    output and cannot masquerade as a prediction recorded before the deadline.
    The caller must verify the previous session against the exchange calendar.
    """
    config, meta = bundle["config"], bundle["metadata"]
    target, previous = date_value(target_date), date_value(expected_previous_session)
    if target <= date_value(meta["train_end"]):
        raise ValueError("Prediction target must follow the final training target")
    if previous >= target or (target - previous).days > config["max_calendar_gap_days"]:
        raise ValueError("Invalid or stale expected previous session")
    deadline = target.tz_localize(config["timezone"]) + pd.Timedelta(config["deadline_exclusive"])
    now = clock_now(config["timezone"]) if replay_at is None else pd.Timestamp(replay_at)
    if now.tzinfo is None:
        raise ValueError("Prediction/replay timestamp must be timezone-aware")
    now = now.tz_convert(config["timezone"])
    if now.date() != target.date() or now >= deadline:
        raise ValueError("Prediction must be on target day strictly before 08:30 Asia/Bangkok")
    history = daily.loc[pd.to_datetime(daily.trade_date) < target].copy()
    # Keep dates before cleaning/availability filtering to avoid skipping sessions.
    known_dates = set(pd.to_datetime(history.trade_date))
    if session_dates is not None:
        supplied_dates = {date_value(day) for day in session_dates if date_value(day) < target}
        if not known_dates.issubset(supplied_dates):
            raise ValueError("Supplied session grid omits an input session")
        known_dates |= supplied_dates
    if replay_at is None:
        if "available_at" not in history:
            raise ValueError("Live input requires real available_at timestamps")
        available = pd.to_datetime(history.available_at)
        if available.dt.tz is None:
            raise ValueError("available_at must be timezone-aware")
        history = history.loc[available < now].copy()
    history, audit = clean_daily(history, config, historical=replay_at is not None)
    for symbol in config["symbols"]:
        stock = history.loc[history.symbol == symbol]
        if stock.empty or stock.trade_date.max() != previous:
            raise ValueError(f"{symbol}: latest complete available daily row is not the expected previous session")
        if len(stock) < config["minimum_history"]:
            raise ValueError(f"{symbol}: insufficient history")
    needs_minutes = any(m["selected_candidate"]["profile"] == "intraday" for m in bundle["models"].values())
    if needs_minutes and minutes is None:
        raise ValueError("Selected model requires previous-session minute history")
    if minutes is not None:
        minutes = minutes.loc[pd.to_datetime(minutes.trade_date) < target].copy()
        if replay_at is None:
            if "available_at" not in minutes:
                raise ValueError("Live minute input requires real available_at timestamps")
            available = pd.to_datetime(minutes.available_at)
            if available.dt.tz is None:
                raise ValueError("Minute availability must be timezone-aware")
            minutes = minutes.loc[available < now].copy()
    sessions = sorted(known_dates | {target})
    frame, _ = build_features(history, config, sessions=sessions, minutes=minutes)
    snapshot = frame.loc[frame.target_date == target]
    records = []
    for symbol, model in bundle["models"].items():
        stock = snapshot.loc[snapshot.symbol == symbol]
        if len(stock) != 1 or stock.feature_date.iloc[0] != previous or pd.isna(stock.max_used_at.iloc[0]) or stock.max_used_at.iloc[0] >= now:
            raise ValueError("Snapshot date or publication cutoff mismatch")
        # Match validation: per-session missing minutes use the trained imputer.
        minute_available = bool(pd.notna(stock.intraday_observed_bars.iloc[0])) if "intraday_observed_bars" in stock else False
        p = float(predict_probability(model["model"], stock, model["features"])[0])
        if not np.isfinite(p) or not 0 <= p <= 1:
            raise ValueError("Invalid model probability")
        predicted = int(p >= config["threshold"])
        records.append({
            "symbol": symbol, "trade_date": str(target.date()), "prediction_at": now.isoformat(),
            "prediction_deadline_exclusive": deadline.isoformat(), "input_feature_date": str(previous.date()),
            "max_used_at": stock.max_used_at.iloc[0].isoformat(), "predicted_class": predicted,
            "predicted_label": "Odd" if predicted else "Even", "probability_odd": p, "probability_even": 1 - p,
            "target_definition": config["target_definition"], "model_version": meta["release_id"],
            "minute_summary_available": minute_available,
            "status": "HISTORICAL_REPLAY_NOT_LIVE" if replay_at is not None else meta["status"],
        })
    if replay_at is None and clock_now(config["timezone"]) >= deadline:
        raise ValueError("Prediction computation finished after the deadline")
    return pd.DataFrame(records).sort_values("symbol").reset_index(drop=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--daily", required=True)
    parser.add_argument("--minutes", help="Required only when selected model uses intraday profile")
    parser.add_argument("--date", required=True)
    parser.add_argument("--previous-session", required=True, help="Caller-verified exchange session date")
    parser.add_argument("--output", required=True)
    parser.add_argument("--replay-at", help="Explicit historical replay timestamp; output is never labelled live")
    args = parser.parse_args()
    if Path(args.output).exists():
        raise FileExistsError("Prediction output already exists")
    bundle = load_bundle(args.bundle)
    config = bundle["config"]
    daily, audit = read_daily(args.daily, config, historical=args.replay_at is not None,
                         end_exclusive=args.date, as_of=args.replay_at or pd.Timestamp.now(tz=config["timezone"]))
    minute_frame = None
    if args.minutes:
        minute_config = {**config, "minute_path": args.minutes}
        minute_frame = read_minutes(minute_config, end_exclusive=args.date,
                                    historical=args.replay_at is not None,
                                    as_of=args.replay_at or pd.Timestamp.now(tz=config["timezone"]))
    result = predict_preopen(bundle, daily, args.date, expected_previous_session=args.previous_session,
                             minutes=minute_frame, replay_at=args.replay_at,
                             session_dates=audit["session_dates"])
    with Path(args.output).open("x", encoding="utf-8") as handle:
        json.dump(result.to_dict("records"), handle, indent=2, ensure_ascii=False, allow_nan=False)
    print(result.to_string(index=False))


if __name__ == "__main__":
    main()
