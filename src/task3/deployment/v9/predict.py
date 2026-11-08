"""Score one v9 request with the fitted bundle. Needs only numpy, scikit-learn and joblib (versions: bundle/manifest.json).

    python predict.py request.json                # prints the prediction JSON
    python predict.py --selftest                  # replays examples.json, must print "ok"

Request (features are built by the live adapter with the formulas in README.md §6):
    {"round": "morning" | "afternoon", "symbol": "KBANK" | "ADVANC", "date": "YYYY-MM-DD",
     "C_prev": 158.5, "D": 0.0,          # morning: anchor = C_prev - D
     "P": 159.0,                         # afternoon: anchor = P (morning close, bar_end <= 12:30)
     "features": {"spx": 0.0012, ...}}   # every feature of the primary model; missing / null -> fallback
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import joblib
import numpy as np

HERE = Path(__file__).resolve().parent
PRIMARY = {"morning": "huber", "afternoon": "hgb"}
FALLBACK = {"morning": "ols_atc", "afternoon": "ols_small"}
KAPPA = {"morning": 0.7, "afternoon": 0.5}
_MODELS: dict | None = None


def models() -> dict:
    global _MODELS
    if _MODELS is None:
        _MODELS = joblib.load(HERE / "bundle" / "models.joblib")
    return _MODELS


def _yhat(m: dict, x: np.ndarray) -> float:
    z = (np.clip(x, m["lo"], m["hi"]) - m["mu"]) / m["sd"]
    if m["kind"] == "ols":
        return float(np.r_[1.0, z] @ m["beta"])
    return float(m["est"].predict(z[None, :])[0] * m["ys"])


def _row(m: dict, feats: dict, symbol: str) -> np.ndarray | None:
    f = {**feats, "is_kbank": 1.0 if symbol == "KBANK" else 0.0}
    v = [f.get(c) for c in m["cols"]]
    if any(x is None or not math.isfinite(float(x)) for x in v):
        return None
    return np.array(v, float)


def predict(req: dict) -> dict:
    rnd, sym = req["round"], req["symbol"]
    if rnd not in PRIMARY or sym not in ("KBANK", "ADVANC"):
        raise ValueError(f"bad round/symbol: {rnd} {sym}")
    anchor = float(req["C_prev"]) - float(req.get("D") or 0.0) if rnd == "morning" else float(req["P"])
    if not (math.isfinite(anchor) and anchor > 0):
        raise ValueError(f"bad anchor {anchor}")
    feats = req.get("features", {})
    out = {"round": rnd, "symbol": sym, "date": req.get("date"), "anchor": anchor}
    m = models()[f"{rnd}/{PRIMARY[rnd]}/{'pooled' if rnd == 'afternoon' else sym}"]
    x = _row(m, feats, sym)
    if x is not None:
        y, used = _yhat(m, x), PRIMARY[rnd]
    else:
        fb = models()[f"{rnd}/{FALLBACK[rnd]}/{sym}"]
        xf = _row(fb, feats, sym)
        if xf is None:
            missing = [c for c in fb["cols"] if feats.get(c) is None]
            raise ValueError(f"fallback {FALLBACK[rnd]} also lacks features: {missing}")
        y, used = KAPPA[rnd] * _yhat(fb, xf), FALLBACK[rnd]
        out["missing_for_primary"] = [c for c in m["cols"] if c != "is_kbank"
                                      and (feats.get(c) is None or not math.isfinite(float(feats[c])))]
    out.update(model=used, yhat=y, prediction=anchor * math.exp(y),
               target="P_d (morning close, bar_end <= 12:30)" if rnd == "morning" else "C_d (official close)")
    return out


def selftest() -> None:
    ex = json.loads((HERE / "examples.json").read_text())
    for e in ex:
        got = predict(e["request"])
        want = e["expected"]
        assert got["model"] == want["model"], (e["request"]["date"], got["model"], want["model"])
        assert abs(got["prediction"] - want["prediction"]) < 1e-9, (e["request"]["date"], got, want)
    print(f"ok: {len(ex)} examples match")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
    else:
        print(json.dumps(predict(json.loads(Path(sys.argv[1]).read_text())), indent=1))
