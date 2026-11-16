from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from src.task3.versions5.pipeline.peer_snapshot import read_development

BANGKOK = ZoneInfo('Asia/Bangkok')


def _write(path: Path, days: list[date], row_group_size: int = 100_000) -> Path:
    path.parent.mkdir(parents=True)
    frame = pd.DataFrame({'trade_date': days,
                          'bar_end': [datetime.combine(day, datetime.min.time(), BANGKOK)
                                      for day in days],
                          'close': [100.0]*len(days)})
    pq.write_table(pa.Table.from_pandas(frame, preserve_index=False), path,
                   row_group_size=row_group_size)
    return path


def test_bounded_reader_requires_physical_development_path(tmp_path):
    path = _write(tmp_path/'mixed'/'peer.parquet', [date(2025, 8, 25)])
    with pytest.raises(ValueError, match='physical development'):
        read_development(path, start=date(2025, 8, 25), end=date(2025, 8, 25),
                         boundary=date(2025, 8, 25))


def test_bounded_reader_rejects_a_row_group_crossing_the_seal(tmp_path):
    path = _write(tmp_path/'development'/'peer.parquet',
                  [date(2025, 8, 25), date(2025, 8, 26)])
    with pytest.raises(ValueError, match='Unsafe development row group'):
        read_development(path, start=date(2025, 8, 25), end=date(2025, 8, 25),
                         boundary=date(2025, 8, 25))


def test_bounded_reader_pushes_the_requested_range(tmp_path):
    path = _write(tmp_path/'development'/'peer.parquet',
                  [date(2025, 8, 23), date(2025, 8, 24), date(2025, 8, 25)], 1)
    table = read_development(path, start=date(2025, 8, 24), end=date(2025, 8, 25),
                             boundary=date(2025, 8, 25))
    assert table['trade_date'].to_pylist() == [date(2025, 8, 24), date(2025, 8, 25)]
