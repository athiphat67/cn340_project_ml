from __future__ import annotations

import pandas as pd
import pytest

from src.task3.versions7.analysis.reuse_secondary import check_split


def _frames(train_last_origin="2025-08-22", train_last_target="2025-08-25", segment="dev", test_first="2025-08-25"):
    train = pd.DataFrame({"origin": ["2021-01-04", train_last_origin], "target": ["2021-01-05", train_last_target],
                          "segment": ["pre2021", segment]})
    test = pd.DataFrame({"origin": [test_first, "2025-08-26"], "target": ["2025-08-26", "2025-08-27"]})
    return train, test


def test_the_real_boundary_passes() -> None:
    check_split(*_frames())


@pytest.mark.parametrize("kwargs", [{"segment": "reuse"}, {"train_last_target": "2025-08-26"},
                                    {"train_last_origin": "2025-08-25"}])
def test_any_overlap_with_the_scored_rows_is_refused(kwargs) -> None:
    with pytest.raises(ValueError):
        check_split(*_frames(**kwargs))
