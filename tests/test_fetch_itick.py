import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from src.data_ingestion import fetch_itick


def payload(*timestamps):
    return json.dumps({"code": 0, "data": [
        {"t": timestamp, "o": 1, "h": 2, "l": 1, "c": 2, "v": 3, "tu": 6}
        for timestamp in timestamps
    ]}).encode()


class FetchItickTests(unittest.TestCase):
    def test_inspection_detects_required_fields_and_duplicates(self):
        result = fetch_itick.inspect_response(payload(300, 300, 200))
        self.assertEqual(result["rows"], 3)
        self.assertEqual(result["duplicate_timestamps"], 1)
        self.assertEqual(result["missing_required_fields"], [])

    def test_download_pages_backwards_and_writes_checkpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            responses = iter([payload(1000, 900), payload(300, 200)])
            with patch.object(fetch_itick, "load_token", return_value="test"), patch.object(
                fetch_itick, "fetch_with_retry", side_effect=lambda *args, **kwargs: next(responses)
            ):
                run_dir, manifest = fetch_itick.run_download(
                    root, symbols=("ADVANC",), interval="30m", lookback_days=1,
                    limit=2, delay_seconds=0, now=datetime.fromtimestamp(86400.301, UTC),
                )
            self.assertEqual(manifest["request_count"], 2)
            self.assertTrue((run_dir / "ADVANC" / "page_000001.json").exists())
            checkpoint = json.loads((run_dir / "ADVANC" / "checkpoint.json").read_text())
            self.assertTrue(checkpoint["complete"])


if __name__ == "__main__":
    unittest.main()
