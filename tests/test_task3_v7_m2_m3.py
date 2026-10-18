from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from src.task3.versions7.pipeline.m1 import fit_predict, predict_state
from src.task3.versions7.pipeline.m2 import final_rows, model_specs, reuse_population
from datetime import datetime
from zoneinfo import ZoneInfo

from src.task3.versions7.pipeline.m3 import OPEN_AFTER, holm, run, verdict


def test_holm_step_down() -> None:
    assert holm({"H2": 0.01, "H3": 0.04}, 0.05) == {"H2": True, "H3": True}
    assert holm({"H2": 0.03, "H3": 0.04}, 0.05) == {"H2": False, "H3": False}  # 0.03 > 0.05 / 2
    assert holm({"H2": 0.20, "H3": 0.02}, 0.05) == {"H2": False, "H3": True}
    assert holm({"H2": None, "H3": 0.001}, 0.05) == {"H2": False, "H3": True}  # identical losses never reject


def test_verdict_follows_e12() -> None:
    assert verdict(0.0, [1.0, 2.0], [1.0, 2.0], False)["verdict"] == "ไม่มีข้อมูล"
    assert verdict(0.2, [0.99, 2.0], [1.0, 2.0], False)["verdict"] == "ไม่ทำร้าย"
    assert verdict(0.2, [0.99, 2.01], [1.0, 2.0], True) == {"verdict": "ทำร้าย", "discovery": True}


def _bars(days: list[str], atc: dict[str, float]) -> pd.DataFrame:
    rows = []
    for d in days:
        for session, price in (("morning", 100.0), ("afternoon", 100.0), ("closing_label", atc[d])):
            rows.append({"trade_date": date.fromisoformat(d), "session": session, "close": price})
    return pd.DataFrame(rows)


def test_reuse_population_keeps_the_window_and_drops_disagreeing_days() -> None:
    days = ["2026-08-31", "2026-09-01", "2026-09-02", "2026-09-03", "2026-09-04"]
    close = pd.Series({date.fromisoformat(d): 100.0 for d in days})
    atc = {d: 100.0 for d in days} | {"2026-09-02": 101.0}  # ATC disagrees on 09-02
    pop, dropped = reuse_population(_bars(days, atc), close, date(2026, 9, 1), date(2026, 9, 3))
    assert [str(d) for d in pop["origin"]] == ["2026-09-03"]  # 09-01 (target 09-02) and 09-02 fail
    assert set(dropped) == {"2026-09-01", "2026-09-02"}
    assert pop["target"].iloc[0] == date(2026, 9, 4)


def test_final_rows_train_everything_and_hold_out_nothing() -> None:
    frame = pd.DataFrame({"origin": [f"2026-01-{d:02d}" for d in range(1, 31)] * 2})
    rows = final_rows(frame, {"val_share": 0.2, "gap_sessions": 1})
    assert len(rows["train"]) == 60 and len(rows["val"]) == 0
    assert len(rows["inner_val"]) == 12 and len(rows["gap"]) == 2 and len(rows["inner_train"]) == 46
    assert frame["origin"].iloc[rows["inner_val"]].min() > frame["origin"].iloc[rows["inner_train"]].max()


def test_model_specs_cover_the_m2_list() -> None:
    specs = model_specs({"variant": "C", "variants": ["A", "C"], "sensitivity_image": "raw"})
    assert specs == {"image_C": ("image", "C", "y_adj"), "hybrid_C": ("hybrid", "C", "y_adj"),
                     "hybrid_raw": ("hybrid", "raw", "y_adj"), "hybrid_C_nodiv": ("hybrid", "C", "y"),
                     "hybrid_A": ("hybrid", "A", "y_adj")}


def test_saved_state_predicts_exactly_what_training_predicted() -> None:
    rng = np.random.default_rng(0)
    n = 80
    data = {"frame": pd.DataFrame({"y_adj": rng.normal(0, 0.01, n), "y": rng.normal(0, 0.01, n)}),
            "numbers": rng.normal(size=(n, 9)), "image": {"C": rng.normal(size=(n, 5, 21)).astype(np.float32)}}
    rows = {"train": np.arange(60), "inner_train": np.arange(45), "gap": np.array([45]),
            "inner_val": np.arange(46, 60), "val": np.arange(60, 80)}
    cfg = {"lr": 1e-3, "weight_decay": 1e-4, "batch_size": 16, "max_epochs": 3, "patience": 2}
    result = fit_predict(data, rows, "hybrid", "C", "y_adj", 340, cfg)
    again = predict_state(result["state"], data["image"]["C"][result["idx"]], data["numbers"][result["idx"]])
    np.testing.assert_array_equal(result["y_hat"], again)


@pytest.mark.skipif(datetime.now(ZoneInfo("Asia/Bangkok")) >= OPEN_AFTER, reason="the window is open")
def test_m3_refuses_to_open_early_and_smoke_refuses_the_window(tmp_path: Path) -> None:
    config = yaml.safe_load(Path("src/task3/versions7/configs/m3.yaml").read_text())
    path = tmp_path / "m3.yaml"
    path.write_text(yaml.safe_dump(config))
    with pytest.raises(RuntimeError, match="2026-11-20"):
        run(path, "early")
    with pytest.raises(ValueError, match="2026-09-04"):
        run(path, "smoke", tmp_path / "out")  # the real window can never run as a smoke test
