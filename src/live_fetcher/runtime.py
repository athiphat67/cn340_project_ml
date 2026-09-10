"""Environment-backed runtime factories shared by web adapters."""

from __future__ import annotations

import os

from .fetch_once import fetch_once
from .oanor_client import OanorClient
from .supabase_storage import SupabaseStorage


REQUIRED_ENVIRONMENT = (
    "OANOR_SET_API_KEY",
    "SUPABASE_URL",
    "SUPABASE_SERVICE_ROLE_KEY",
    "FETCH_ENDPOINT_SECRET",
)


def missing_environment() -> list[str]:
    """Return required names that are absent or contain non-ASCII values."""
    invalid: list[str] = []
    for name in REQUIRED_ENVIRONMENT:
        value = os.environ.get(name, "")
        if not value:
            invalid.append(f"{name} is missing")
        elif not value.isascii():
            invalid.append(f"{name} must contain ASCII characters only")
    return invalid


def make_storage() -> SupabaseStorage:
    """Build the service-role Supabase client for one invocation."""
    return SupabaseStorage(
        os.environ.get("SUPABASE_URL", ""),
        os.environ.get("SUPABASE_SERVICE_ROLE_KEY", ""),
    )


def make_client() -> OanorClient:
    """Build the Oanor client for one invocation."""
    return OanorClient(os.environ.get("OANOR_SET_API_KEY", ""))


def run_fetch() -> dict:
    """Fetch one batch using fresh, invocation-scoped clients."""
    storage = make_storage()
    client = make_client()
    return fetch_once(client, storage)
