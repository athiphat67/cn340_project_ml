"""Minimal heartbeat for the fenced Supabase prediction-writer lease."""
from __future__ import annotations

from contextvars import ContextVar
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Event, Thread
from time import sleep
from uuid import uuid4


@dataclass(frozen=True)
class LeaseToken:
    owner_id: str
    fence: int


_ACTIVE: ContextVar[LeaseToken | None] = ContextVar("cn340_prediction_lease", default=None)


def current_lease() -> LeaseToken:
    token = _ACTIVE.get()
    if token is None:
        raise RuntimeError("global prediction execution lease is required for canonical writes")
    return token


@contextmanager
def bind_lease(token: LeaseToken):
    """Bind an already acquired token to the current synchronous call scope."""
    reset = _ACTIVE.set(token)
    try:
        yield
    finally:
        _ACTIVE.reset(reset)


class DatabaseExecutionLease:
    """Acquire once, renew while running, and release without deleting the fence."""

    def __init__(self, storage, *, ttl_seconds: int = 90, renew_every: int = 25):
        self.storage = storage
        self.ttl_seconds = ttl_seconds
        self.renew_every = renew_every
        self.owner_id = str(uuid4())
        self.token: LeaseToken | None = None
        self._stop = Event()
        self._lost = Event()
        self._thread: Thread | None = None
        self._context_token = None

    def __enter__(self):
        result = self.storage.acquire_prediction_execution_lease(self.owner_id, self.ttl_seconds)
        if not result.get("acquired"):
            raise RuntimeError("another global prediction execution owner is active")
        self.token = LeaseToken(self.owner_id, int(result["fence"]))
        self._context_token = _ACTIVE.set(self.token)
        self._thread = Thread(target=self._heartbeat, name="cn340-global-lease", daemon=True)
        self._thread.start()
        return self

    def _heartbeat(self):
        while not self._stop.wait(self.renew_every):
            try:
                if not self.storage.renew_prediction_execution_lease(
                        self.token.owner_id, self.token.fence, self.ttl_seconds).get("renewed"):
                    self._lost.set()
                    return
            except Exception:
                self._lost.set()
                return

    def assert_active(self):
        if self._lost.is_set():
            raise RuntimeError("global prediction execution lease renewal failed")
        current_lease()

    def __exit__(self, exc_type, exc, traceback):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
        if self.token is not None:
            try:
                self.storage.release_prediction_execution_lease(self.token.owner_id, self.token.fence)
            finally:
                if self._context_token is not None:
                    _ACTIVE.reset(self._context_token)
        return False
