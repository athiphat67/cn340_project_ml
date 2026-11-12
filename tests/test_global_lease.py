import time

import pytest

from src.live_fetcher.operations.global_lease import DatabaseExecutionLease, current_lease


class LeaseStore:
    def __init__(self, *, acquired=True, renew=True):
        self.acquired = acquired
        self.renewed = renew
        self.releases = []
        self.renewals = []

    def acquire_prediction_execution_lease(self, owner, ttl):
        return {"acquired": self.acquired, "fence": 7 if self.acquired else 6}

    def renew_prediction_execution_lease(self, owner, fence, ttl):
        self.renewals.append((owner, fence, ttl))
        return {"renewed": self.renewed}

    def release_prediction_execution_lease(self, owner, fence):
        self.releases.append((owner, fence))
        return {"released": True}


def test_database_lease_binds_token_renews_and_releases():
    store = LeaseStore()
    with DatabaseExecutionLease(store, renew_every=0.01) as lease:
        token = current_lease()
        assert token.owner_id == lease.owner_id and token.fence == 7
        time.sleep(0.03)
        lease.assert_active()
    assert store.renewals
    assert store.releases == [(lease.owner_id, 7)]
    with pytest.raises(RuntimeError, match="required"):
        current_lease()


def test_database_lease_fails_if_another_global_owner_holds_it():
    with pytest.raises(RuntimeError, match="another global"):
        with DatabaseExecutionLease(LeaseStore(acquired=False)):
            pass


def test_database_lease_stops_work_after_renewal_is_lost():
    store = LeaseStore(renew=False)
    with DatabaseExecutionLease(store, renew_every=0.01) as lease:
        time.sleep(0.03)
        with pytest.raises(RuntimeError, match="renewal failed"):
            lease.assert_active()
