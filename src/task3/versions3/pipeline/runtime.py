"""Deterministic execution environment (protocol 12.1).

``enforce()`` is the first statement of ``cli.main()`` and runs before any heavy
import (core_structure section 8): it pins locale, UTF-8 mode, timezone, thread
counts and asserts the Python version, then returns the fingerprint the run
manifest has to record (protocol 12.3).
"""

from __future__ import annotations

import os
import platform
import sys
import time
from dataclasses import dataclass
from importlib import metadata
from typing import Any

from .contracts import sha256_canonical
from .errors import RuntimeContractError

REQUIRED_PYTHON = (3, 11)
TIMEZONE = "Asia/Bangkok"
DTYPE = "float64"
N_JOBS = 1

#: Environment pinned by protocol 12.1. The thread caps implement ``n_jobs=1``:
#: BLAS-level parallelism reorders floating-point reductions and would break the
#: bit-for-bit replay that gates T10-G2/G3 rely on.
PINNED_ENV: dict[str, str] = {
    "LC_ALL": "C",
    "PYTHONUTF8": "1",
    "TZ": TIMEZONE,
    "PYTHONHASHSEED": "0",
    "OMP_NUM_THREADS": str(N_JOBS),
    "OPENBLAS_NUM_THREADS": str(N_JOBS),
    "MKL_NUM_THREADS": str(N_JOBS),
    "NUMEXPR_NUM_THREADS": str(N_JOBS),
    "VECLIB_MAXIMUM_THREADS": str(N_JOBS),
}

#: Packages whose version is recorded with every run (protocol 12.1).
TRACKED_PACKAGES: tuple[str, ...] = (
    "numpy",
    "pandas",
    "pyarrow",
    "scikit-learn",
    "scipy",
    "PyYAML",
    "joblib",
    "PyWavelets",
)

_THREAD_SENSITIVE_MODULES = ("numpy", "pandas", "sklearn", "scipy")


@dataclass(frozen=True)
class RuntimeFingerprint:
    """Environment identity recorded in the run manifest (protocol 12.3)."""

    python_version: str
    python_implementation: str
    os_name: str
    os_release: str
    machine: str
    timezone: str
    dtype: str
    n_jobs: int
    packages: tuple[tuple[str, str], ...]
    env: tuple[tuple[str, str], ...]
    threads_pinned_before_import: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "python_version": self.python_version,
            "python_implementation": self.python_implementation,
            "os_name": self.os_name,
            "os_release": self.os_release,
            "machine": self.machine,
            "timezone": self.timezone,
            "dtype": self.dtype,
            "n_jobs": self.n_jobs,
            "packages": {name: version for name, version in self.packages},
            "env": {name: value for name, value in self.env},
            "threads_pinned_before_import": self.threads_pinned_before_import,
        }

    @property
    def env_sha256(self) -> str:
        """Environment hash; a different value means a different run."""
        return sha256_canonical(self.as_dict())


def package_versions() -> tuple[tuple[str, str], ...]:
    """Return installed versions of the tracked packages, in name order."""
    versions: list[tuple[str, str]] = []
    for name in sorted(TRACKED_PACKAGES, key=str.lower):
        try:
            versions.append((name, metadata.version(name)))
        except metadata.PackageNotFoundError:
            versions.append((name, "NOT_INSTALLED"))
    return tuple(versions)


def check_python_version() -> None:
    """Stop the run when the interpreter is not the pinned one (protocol 12.1)."""
    actual = sys.version_info[:2]
    if actual != REQUIRED_PYTHON:
        raise RuntimeContractError(
            "python version does not match the pinned environment",
            first_bad_key="python",
            expected=".".join(str(part) for part in REQUIRED_PYTHON),
            actual=".".join(str(part) for part in actual),
        )


def fingerprint() -> RuntimeFingerprint:
    """Describe the current environment without changing it."""
    return RuntimeFingerprint(
        python_version=platform.python_version(),
        python_implementation=platform.python_implementation(),
        os_name=platform.system(),
        os_release=platform.release(),
        machine=platform.machine(),
        timezone=TIMEZONE,
        dtype=DTYPE,
        n_jobs=N_JOBS,
        packages=package_versions(),
        env=tuple((name, os.environ.get(name, "")) for name in sorted(PINNED_ENV)),
        threads_pinned_before_import=not any(
            module in sys.modules for module in _THREAD_SENSITIVE_MODULES
        ),
    )


def enforce(*, check_python: bool = True) -> RuntimeFingerprint:
    """Pin the environment and return its fingerprint.

    Call this before importing numpy/pandas: thread-count variables are only
    honoured by the BLAS backend at import time, so the returned
    ``threads_pinned_before_import`` flag records whether that ordering held.
    """
    threads_pinned = not any(module in sys.modules for module in _THREAD_SENSITIVE_MODULES)
    if check_python:
        check_python_version()
    for name, value in PINNED_ENV.items():
        os.environ[name] = value
    if hasattr(time, "tzset"):
        time.tzset()
    observed = fingerprint()
    return RuntimeFingerprint(
        python_version=observed.python_version,
        python_implementation=observed.python_implementation,
        os_name=observed.os_name,
        os_release=observed.os_release,
        machine=observed.machine,
        timezone=observed.timezone,
        dtype=observed.dtype,
        n_jobs=observed.n_jobs,
        packages=observed.packages,
        env=observed.env,
        threads_pinned_before_import=threads_pinned,
    )
