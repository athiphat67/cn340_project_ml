from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from test_features import fixture
from src.task1.preopen_cnn.data import read_daily
from src.task1.preopen_cnn_v2.audit import context_readiness, pack_quality
from src.task1.preopen_v3.target import close_parity


class AuditTests(unittest.TestCase):
    def test_new_label_not_tick_or_rounding(self):
        self.assertEqual([close_parity(x) for x in [150.25, 150.5, 151, 151.5, 506]], [0, 0, 1, 1, 0])

    def test_context_is_metadata_only_and_never_auto_admitted(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.json"
            manifest.write_text(json.dumps({"status": "PROVISIONAL_ONLY", "output": {"timestamp_semantics": "start_assumed"}}), encoding="utf-8")
            result = context_readiness({"context_evidence": [{"name": "test", "manifest": str(manifest), "publication_time_verified": True}]})
            self.assertFalse(result["external_prices_read"])
            self.assertFalse(result["records"][0]["admitted_to_stage1"])
            self.assertEqual(result["records"][0]["timestamp_semantics"], "start_assumed")

    def test_arrow_excludes_sealed_invalid_row_before_cleaning(self):
        config, raw, *_ = fixture()
        bad = raw.iloc[:1].copy()
        bad["trade_date"] = pd.Timestamp(config["sealed_start"])
        bad["close"] = -999
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.parquet"
            pd.concat([raw, bad], ignore_index=True).to_parquet(path, index=False)
            daily, audit = read_daily(path, config, historical=True)
            self.assertEqual(len(daily), len(raw))
            self.assertEqual(audit["quarantined_rows"], 0)

    def test_signal_diagnostics_stop_at_earliest_training_end(self):
        config, _, _, _, _, _, packs = fixture()
        pack = next(iter(packs.values()))
        quality, diagnostic = pack_quality(pack, config)
        self.assertEqual(quality["eligible_labels"], len(pack))
        self.assertLess(diagnostic["last_target_date"], str(pack.target_dates[-16].date()))
