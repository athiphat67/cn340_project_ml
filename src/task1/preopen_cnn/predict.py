"""CNN deployment contract with strict 08:30 enforcement and labelled replay."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import pandas as pd
import sklearn
import torch

from .data import clean_daily, date_value, read_daily, sha256
from .features import feature_frame, make_sequences
from .model import predict_members, seed_everything


def clock_now(timezone):
    return pd.Timestamp.now(tz=timezone)


def load_bundle(directory):
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    path = directory / "task1_preopen_cnn.joblib"
    if sha256(path) != manifest["bundle_sha256"]:
        raise ValueError("CNN bundle checksum mismatch")
    if manifest["environment"]["torch"] != str(torch.__version__) or manifest["environment"]["sklearn"] != sklearn.__version__:
        raise ValueError("Training framework versions differ; use the recorded environment")
    # Trusted local artifact only. A checksum is integrity, not authentication.
    bundle = joblib.load(path)
    if bundle["metadata"] != {key: value for key, value in manifest.items() if key != "bundle_sha256"}:
        raise ValueError("Manifest and bundle metadata differ")
    if bundle["metadata"]["target_definition"] != "floor(raw_official_close_in_baht) % 2":
        raise ValueError("CNN bundle has an incompatible target")
    return bundle


def predict_preopen(bundle, daily, target_date, *, expected_previous_session, replay_at=None, session_dates=None):
    config, metadata = bundle["config"], bundle["metadata"]
    target, previous = date_value(target_date), date_value(expected_previous_session)
    if previous >= target or target <= date_value(metadata["train_end"]):
        raise ValueError("Target must follow training and its previous exchange session")
    deadline = target.tz_localize(config["timezone"]) + pd.Timedelta(config["deadline_exclusive"])
    now = clock_now(config["timezone"]) if replay_at is None else pd.Timestamp(replay_at)
    if now.tzinfo is None:
        raise ValueError("Prediction timestamp must be timezone-aware")
    now = now.tz_convert(config["timezone"])
    if now.date() != target.date() or now >= deadline:
        raise ValueError("Prediction must be on target day strictly before 08:30")
    history = daily.loc[pd.to_datetime(daily.trade_date) < target].copy()
    known_dates = set(pd.to_datetime(history.trade_date))
    if session_dates is not None:
        supplied = {date_value(date) for date in session_dates if date_value(date) < target}
        if not known_dates.issubset(supplied):
            raise ValueError("Session grid omits an observed input date")
        known_dates |= supplied
    if replay_at is None:
        if "available_at" not in history:
            raise ValueError("Live inference requires real available_at timestamps")
        available = pd.to_datetime(history.available_at)
        if available.dt.tz is None:
            raise ValueError("available_at must be timezone-aware")
        history = history.loc[available < now].copy()
    history, _ = clean_daily(history, config, historical=replay_at is not None)
    for symbol in config["symbols"]:
        stock = history.loc[history.symbol == symbol]
        if stock.empty or stock.trade_date.max() != previous:
            raise ValueError(f"{symbol}: latest available complete row is not expected previous session")
    frame, catalog = feature_frame(history, config, sessions=sorted(known_dates | {target}))
    packs = make_sequences(history, frame, catalog, config, prediction_date=target)
    seed_everything(config["seed"], config["training"]["cpu_threads"])
    records = []
    for symbol, model in bundle["models"].items():
        pack = packs[symbol]
        if len(pack) != 1:
            raise ValueError(f"{symbol}: insufficient history or invalid prediction window")
        snapshot = pack.frame.iloc[pack.ends[0]]
        if snapshot.feature_date != previous or snapshot.max_used_at >= now:
            raise ValueError("Snapshot chronology/availability mismatch")
        probabilities = predict_members(model, pack, [0], config)[:, 0]
        odd = float(probabilities.mean())
        if not 0 <= odd <= 1:
            raise ValueError("Invalid CNN probability")
        records.append({"symbol": symbol, "trade_date": str(target.date()), "prediction_at": now.isoformat(),
                        "prediction_deadline_exclusive": deadline.isoformat(), "input_feature_date": str(previous.date()),
                        "max_used_at": snapshot.max_used_at.isoformat(), "predicted_class": int(odd >= config["threshold"]),
                        "predicted_label": "Odd" if odd >= config["threshold"] else "Even",
                        "probability_odd": odd, "probability_even": 1 - odd,
                        "member_probabilities_odd": probabilities.tolist(), "lookback": model.spec["lookback"],
                        "retained_channels": len(model.normalizer.retained_columns),
                        "target_definition": config["target_definition"], "model_version": metadata["release_id"],
                        "status": "HISTORICAL_REPLAY_NOT_LIVE" if replay_at is not None else metadata["status"]})
    if replay_at is None and clock_now(config["timezone"]) >= deadline:
        raise ValueError("Prediction computation finished after the deadline")
    return pd.DataFrame(records).sort_values("symbol").reset_index(drop=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--daily", required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--previous-session", required=True, help="Caller-verified previous exchange session")
    parser.add_argument("--replay-at", help="Explicit historical timestamp, never labelled live")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    if Path(args.output).exists():
        raise FileExistsError("Prediction output already exists")
    bundle = load_bundle(args.bundle)
    daily, audit = read_daily(args.daily, bundle["config"], historical=args.replay_at is not None,
                              end_exclusive=args.date,
                              as_of=args.replay_at or pd.Timestamp.now(tz=bundle["config"]["timezone"]))
    result = predict_preopen(bundle, daily, args.date, expected_previous_session=args.previous_session,
                             replay_at=args.replay_at, session_dates=audit["session_dates"])
    with Path(args.output).open("x", encoding="utf-8") as handle:
        json.dump(result.to_dict("records"), handle, indent=2, ensure_ascii=False, allow_nan=False)
    print(result.to_string(index=False))


if __name__ == "__main__":
    main()
