import numpy as np

from src.task3.versions8.checks.v80_bid_offer_check import tick_size


def test_tick_size_band_edges():
    # A price on a band's upper edge already takes the next band's tick (SET rule, as versions3 TICK_BANDS).
    prices = np.array([1.99, 2.0, 24.9, 25.0, 99.75, 100.0, 199.5, 200.0, 400.0])
    assert tick_size(prices).tolist() == [0.01, 0.02, 0.10, 0.25, 0.25, 0.50, 0.50, 1.00, 2.00]
