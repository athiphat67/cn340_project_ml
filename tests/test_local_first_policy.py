from datetime import date

from src.live_fetcher.prediction.prediction_schedule import (
    THAI, load_local_first_policy, load_round_policy, round_slots_for_date,
)


def test_local_first_deadlines_are_classification_policy_separate_from_model_contract():
    local = load_local_first_policy()
    frozen = load_round_policy()
    morning = local.deadline_at(date(2026, 11, 10), "morning")
    afternoon = local.deadline_at(date(2026, 11, 10), "afternoon")

    assert local.policy_id == "cn340-local-first-v1"
    assert morning == morning.replace(hour=9, minute=30, second=0, microsecond=0)
    assert afternoon == afternoon.replace(hour=13, minute=0, second=0, microsecond=0)
    assert morning.tzinfo == THAI and afternoon.tzinfo == THAI
    assert frozen.contract_version == "cn340-two-round-v1"
    assert len(round_slots_for_date(date(2026, 11, 10), policy=frozen)) == 8
