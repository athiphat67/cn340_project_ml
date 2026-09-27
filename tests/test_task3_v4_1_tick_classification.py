"""Focused correctness checks for the v4.1 tick-classification PoC."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from src.task3.versions4_1.evaluate import ranked_probability_score
from src.task3.versions4_1.ladder import TickLadder, TickLadderError, support_from_training
from src.task3.versions4_1.models import (assert_probabilities, fit_multinomial,
                                         fit_ordinal)


@pytest.fixture
def ladder() -> TickLadder:
    return TickLadder.from_config([{
        "id": "fixture", "effective_from": "2021-01-04", "effective_to": "2025-08-25",
        "bands": [
            {"lower": 0, "upper": 2, "tick": 0.01},
            {"lower": 2, "upper": 5, "tick": 0.02},
            {"lower": 5, "upper": 10, "tick": 0.05},
            {"lower": 10, "upper": 25, "tick": 0.10},
            {"lower": 25, "upper": 100, "tick": 0.25},
            {"lower": 100, "upper": 200, "tick": 0.50},
            {"lower": 200, "upper": 400, "tick": 1.00},
            {"lower": 400, "upper": None, "tick": 2.00},
        ],
    }])


def test_cross_band_tick_count_and_inverse(ladder: TickLadder):
    day = date(2023, 1, 3)
    assert ladder.ticks_between(24.90, 25.50, day) == 3
    assert ladder.ticks_between(25.50, 24.90, day) == -3
    assert ladder.step_price(24.90, 3, day) == 25.50
    assert ladder.step_price(200.0, -2, day) == 199.0
    assert ladder.step_price(199.0, 2, day) == 200.0


def test_off_grid_price_and_uncovered_date_fail_closed(ladder: TickLadder):
    with pytest.raises(TickLadderError, match="off the official tick grid"):
        ladder.ticks_between(15.59, 16.00, date(2023, 1, 3))
    with pytest.raises(TickLadderError, match="expected one tick schedule"):
        ladder.ticks_between(100.0, 100.5, date(2026, 1, 3))


def test_support_and_tails_are_derived_from_training_only():
    support = support_from_training([-8, -2, -1, 0, 0, 1, 2, 9], 0.75)
    assert support.k == 2
    assert support.lower_tail_ticks == (-8,)
    assert support.upper_tail_ticks == (9,)
    assert support.bucket(-8) == -3
    assert support.bucket(9) == 3
    assert support.representative_ticks(-3) == -8.0
    assert support.representative_ticks(3) == 9.0


def test_classifiers_return_complete_probability_distributions():
    rng = np.random.default_rng(7)
    x = rng.normal(size=(90, 4))
    labels = np.tile(np.array([-2, -1, 0, 1, 2]), 18)
    codes = tuple(range(-3, 4))
    for fitted in (fit_multinomial(x, labels, codes, c=1.0, max_iter=500),
                   fit_ordinal(x, labels, codes, c=1.0, max_iter=500)):
        probabilities = fitted.predict_proba(x[:11])
        assert probabilities.shape == (11, len(codes))
        assert_probabilities(probabilities)
        assert np.allclose(probabilities[:, 0], 0.0)  # unseen lower tail
        assert np.allclose(probabilities[:, -1], 0.0)  # unseen upper tail


def test_probability_weighted_decoding_is_not_argmax(ladder: TickLadder):
    support = support_from_training([-1, 0, 1], 0.99)
    probabilities = np.array([0.0, 0.0, 0.40, 0.35, 0.25])
    prices = np.asarray([
        support.representative_price(ladder, 24.90, date(2023, 1, 3), code)
        for code in support.codes
    ])
    expected = float(probabilities @ prices)
    argmax_price = prices[int(np.argmax(probabilities))]
    assert expected != argmax_price
    assert expected == pytest.approx(25.0225)


def test_ranked_probability_score_is_zero_for_a_perfect_distribution():
    codes = (-2, -1, 0, 1, 2)
    probabilities = np.array([0.0, 0.0, 1.0, 0.0, 0.0])
    assert ranked_probability_score(probabilities, codes, 0) == 0.0
