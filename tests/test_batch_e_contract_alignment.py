import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_morning_contract_matches_task2_handoff_entry_bar():
    contract = json.loads((ROOT / "configs/prediction_rounds.json").read_text())
    definition = contract["targets"]["task2/morning"]["definition"]
    handoff_root = ROOT / "src/live_fetcher/model_bundles/batch_e/task2_cnn_morning/peer_src/task2/session_cnn/live_candidates"
    manifest = json.loads((handoff_root / "ADVANC/manifest.json").read_text())

    assert "bar starting at 10:00" in definition
    assert manifest["label_and_execution_sessions"]["morning"]["entry"] == "10:00"


def test_runtime_and_outcome_rpc_enforce_exact_1000_reference():
    evaluator = (ROOT / "src/live_fetcher/dashboard/round_evaluation.py").read_text()
    migration = (ROOT / "supabase/migrations/019_task2_morning_reference_1000.sql").read_text()

    assert "start_local.time() == time(10, 0)" in evaluator
    assert "::time <> time '10:00'" in migration
    assert "not between time '09:55' and time '10:00'" not in migration.split("create or replace function", 1)[1]
