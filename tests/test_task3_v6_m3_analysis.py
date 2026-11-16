from __future__ import annotations

import numpy as np

from src.task3.versions6.pipeline.m3_analysis import block_indices, dm, effective_tests


def test_dm_is_calibrated_on_noise_and_detects_a_real_gain() -> None:
    rng = np.random.default_rng(0)
    p_null = [dm(rng.normal(size=740), 10)[1] for _ in range(400)]
    assert 0.02 < np.mean(np.array(p_null) < 0.05) < 0.09          # ~5% false positives
    assert dm(rng.normal(size=740) - 0.3, 10)[1] < 0.001           # a clear gain is found


def test_dm_variance_accounts_for_autocorrelation() -> None:
    rng = np.random.default_rng(1)
    e = rng.normal(size=760)
    smooth = np.convolve(e, np.ones(20) / 20, mode="valid")[:740] + 0.02   # strongly autocorrelated
    naive = smooth.mean() / (smooth.std() / np.sqrt(len(smooth)))
    assert abs(dm(smooth, 10)[0]) < abs(naive)


def test_effective_tests_counts_copies_once_and_independent_series_fully() -> None:
    assert effective_tests(np.ones((5, 5))) == 1.0
    assert effective_tests(np.eye(5)) == 5.0


def test_block_indices_keep_runs_of_consecutive_days() -> None:
    idx = block_indices(740, 10, 3, 0)
    assert idx.shape == (3, 740) and idx.max() < 740
    assert (np.diff(idx[0, :10]) == 1).all()


def test_peer_analysis_finds_a_planted_ranking_signal_and_not_a_fake_one(tmp_path) -> None:
    import pandas as pd

    from src.task3.versions6.pipeline.m3_analysis import peer_analysis

    rng = np.random.default_rng(0)
    days = pd.bdate_range("2023-01-02", periods=300).date
    rows = []
    for peer in ("AAA", "BBB", "CCC"):
        market = rng.normal(0, 0.01, len(days))
        y = market + rng.normal(0, 0.01, len(days))
        for mode, y_hat in (("hybrid", rng.normal(0, 0.001, len(days))),          # pure noise
                            ("numbers", 0.1 * y + rng.normal(0, 0.001, len(days))),  # real signal
                            ("image", np.zeros(len(days)))):
            rows.append(pd.DataFrame({"symbol": peer, "origin": days, "y": y, "y_hat": y_hat,
                                      "fold": np.repeat([1, 2, 3], 100), "mode": mode, "seed": 340}))
    path = tmp_path / "peer.parquet"
    pd.concat(rows).to_parquet(path)
    result = peer_analysis(str(path), 10, 10, 500, 0)
    assert result["P3_numbers_ranking"]["p"] < 0.01 and result["report"]["hybrid_ranking"]["p"] > 0.05
    assert result["P1_hybrid_vs_b0"]["dm_p"] > 0.05 and abs(result["report"]["image_vs_b0"]["skill"]) < 1e-12
    assert result["rows"] == 900 and result["days"] == 300
