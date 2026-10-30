"""Small independent arithmetic fixtures for observable acceptance edges."""
import numpy as np

from dual_metric_arch.decision import choose_threshold, margins, metric_values


def test_one_metric_wins_and_ties_do_not_pass():
    references = {"majority": {"balanced_accuracy": .5, "accuracy": .7},
                  "logreg": {"balanced_accuracy": .6, "accuracy": .65}}
    assert not margins({"balanced_accuracy": .61, "accuracy": .69}, references)["passes"]
    assert not margins({"balanced_accuracy": .59, "accuracy": .71}, references)["passes"]
    assert not margins({"balanced_accuracy": .6, "accuracy": .71}, references)["passes"]
    result = margins({"balanced_accuracy": .61, "accuracy": .71}, references)
    assert result["passes"]
    assert result["binding_balanced_accuracy"] == "logreg"
    assert result["binding_accuracy"] == "majority"


def test_threshold_search_reports_frontier_and_honest_infeasibility():
    y = np.array([0, 0, 0, 1])
    majority = metric_values(y, np.zeros(4), .5)
    result = choose_threshold(y, np.array([.4, .3, .2, .8]), {"majority": majority}, [.3, .5, .7])
    assert result["passes"] and result["threshold"] == .5
    assert len(result["frontier"]) == 3
    failed = choose_threshold(y, np.full(4, .4), {"majority": majority}, [.3, .5, .7])
    assert not failed["passes"] and failed["threshold"] == .5


def test_threshold_boundary_uses_greater_than_or_equal():
    result = metric_values([0, 1], [.2, .5], .5)
    assert result["accuracy"] == 1 and result["balanced_accuracy"] == 1
