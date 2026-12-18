"""Crash-safe SQLite outbox for live prediction attempts.

LIVE requires an explicitly configured directory on a verified persistent disk.
Container layers, temporary filesystems and the operating system root mount are
rejected so a restart cannot silently fall back to ephemeral storage.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import platform
import sqlite3
import subprocess
import tempfile
from typing import Any
from uuid import uuid4


class OutboxError(RuntimeError):
    """The durable outbox cannot safely retain a live attempt."""


_EPHEMERAL_FILESYSTEMS = {"overlay", "overlayfs", "tmpfs", "ramfs", "devtmpfs", "squashfs"}
_PERSISTENT_FILESYSTEMS = {"apfs", "hfs", "hfsplus", "ext2", "ext3", "ext4", "xfs", "btrfs", "zfs", "ntfs"}


def _linux_mount(path: Path) -> tuple[Path, str]:
    try:
        lines = Path("/proc/self/mountinfo").read_text().splitlines()
    except OSError as error:
        raise OutboxError("cannot verify prediction outbox filesystem mount") from error
    candidates: list[tuple[int, Path, str]] = []
    for line in lines:
        left, separator, right = line.partition(" - ")
        if not separator:
            continue
        columns = left.split()
        right_columns = right.split()
        if len(columns) < 5 or not right_columns:
            continue
        mountpoint = Path(re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), columns[4])).resolve()
        try:
            path.relative_to(mountpoint)
        except ValueError:
            continue
        candidates.append((len(str(mountpoint)), mountpoint, right_columns[0].lower()))
    if not candidates:
        raise OutboxError("cannot identify prediction outbox filesystem mount")
    _, mountpoint, filesystem = max(candidates)
    return mountpoint, filesystem


def _mac_mount(path: Path) -> tuple[Path, str]:
    try:
        output = subprocess.run(["mount"], check=True, capture_output=True, text=True, timeout=3).stdout
        disk = subprocess.run(["df", "-P", str(path)], check=True, capture_output=True, text=True,
                              timeout=3).stdout
    except (OSError, subprocess.SubprocessError) as error:
        raise OutboxError("cannot verify prediction outbox filesystem mount") from error
    lines = disk.splitlines()
    if len(lines) < 2 or not lines[-1].split():
        raise OutboxError("cannot identify prediction outbox filesystem mount")
    actual_mount = Path(lines[-1].split()[-1]).resolve()
    candidates: list[tuple[int, Path, str]] = []
    for line in output.splitlines():
        match = re.search(r" on (.+?) \(([^,]+),", line)
        if not match:
            continue
        mountpoint = Path(match.group(1)).resolve()
        if mountpoint != actual_mount:
            continue
        candidates.append((len(str(mountpoint)), mountpoint, match.group(2).lower()))
    if not candidates:
        raise OutboxError("cannot identify prediction outbox filesystem mount")
    _, mountpoint, filesystem = max(candidates)
    return mountpoint, filesystem


def verify_persistent_directory(directory: str | os.PathLike[str]) -> Path:
    """Require a configured, writable directory on a known persistent mount."""
    raw = Path(directory)
    if not raw.is_absolute():
        raise OutboxError("CN340_PREDICTION_OUTBOX_PATH must be an absolute persistent path")
    if not raw.exists() or not raw.is_dir():
        raise OutboxError("prediction outbox directory must already exist")
    path = raw.resolve(strict=True)
    temp_roots = {Path(tempfile.gettempdir()).resolve()}
    temp_roots.update(Path(value).resolve() for value in
                      ("/tmp", "/private/tmp", "/var/tmp", "/private/var/tmp", "/private/var/folders")
                      if Path(value).exists())
    for name in ("TMPDIR", "TEMP", "TMP"):
        value = os.environ.get(name)
        if value:
            try:
                temp_roots.add(Path(value).resolve())
            except OSError:
                continue
    if any(path == root or root in path.parents for root in temp_roots):
        raise OutboxError("prediction outbox cannot use temporary storage")
    if os.name == "posix" and Path("/proc/self/mountinfo").exists():
        mountpoint, filesystem = _linux_mount(path)
    elif platform.system() == "Darwin":
        mountpoint, filesystem = _mac_mount(path)
    else:
        raise OutboxError("unsupported host; persistent prediction storage cannot be verified")
    if filesystem in _EPHEMERAL_FILESYSTEMS or filesystem not in _PERSISTENT_FILESYSTEMS:
        raise OutboxError(f"prediction outbox filesystem is not verified persistent: {filesystem}")
    if mountpoint == Path(mountpoint.anchor):
        raise OutboxError("prediction outbox must be placed on a dedicated persistent mount")
    return path


def configured_outbox_path() -> Path:
    value = os.environ.get("CN340_PREDICTION_OUTBOX_PATH", "")
    if not value and platform.system() == "Darwin":
        directory = Path.home() / "Library/Application Support/CN340/prediction-outbox"
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        value = str(directory)
    if not value:
        raise OutboxError("CN340_PREDICTION_OUTBOX_PATH must point to a verified persistent mount")
    return verify_persistent_directory(value)


def _identity_key(identity: tuple[Any, ...]) -> str:
    if len(identity) != 5 or any(value is None for value in identity):
        raise OutboxError("invalid prediction slot identity")
    return "|".join(str(value) for value in identity)


class DurablePredictionOutbox:
    """SQLite-backed, idempotent outbox using FULL synchronous commits."""

    def __init__(self, directory: str | os.PathLike[str], *, verify: bool = True) -> None:
        self.directory = verify_persistent_directory(directory) if verify else Path(directory).resolve()
        self.verified = verify
        self.path = self.directory / "prediction-outbox.sqlite3"
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        connection.execute("PRAGMA synchronous=FULL")
        connection.execute("PRAGMA fullfsync=ON")
        return connection

    def _initialize(self) -> None:
        try:
            with self._connect() as connection:
                connection.execute("PRAGMA journal_mode=DELETE")
                connection.execute("""CREATE TABLE IF NOT EXISTS prediction_outbox (
                    slot_identity TEXT NOT NULL,
                    request_key TEXT PRIMARY KEY,
                    attempt_id TEXT NOT NULL,
                    request_json TEXT,
                    generated_at TEXT,
                    queued_at TEXT NOT NULL,
                    acknowledged_at TEXT,
                    rpc_result_json TEXT
                )""")
                connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS prediction_outbox_one_pending_slot "
                                   "ON prediction_outbox(slot_identity) WHERE acknowledged_at IS NULL")
                columns = {row[1] for row in connection.execute("PRAGMA table_info(prediction_outbox)")}
                if "rpc_result_json" not in columns:
                    connection.execute("ALTER TABLE prediction_outbox ADD COLUMN rpc_result_json TEXT")
            os.chmod(self.path, 0o600)
            descriptor = os.open(self.directory, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        except (OSError, sqlite3.Error) as error:
            raise OutboxError("cannot initialize durable prediction outbox") from error

    def enqueue(self, identity: tuple[Any, ...], request: dict[str, Any], *, queued_at: str) -> None:
        key = _identity_key(identity)
        if not isinstance(request, dict) or not isinstance(request.get("request_key"), str):
            raise OutboxError("invalid prediction recovery request")
        generated_at = request.get("attempt", {}).get("issued_at")
        if not isinstance(generated_at, str) or not generated_at:
            raise OutboxError("prediction recovery request is missing its generation timestamp")
        encoded = json.dumps(request, separators=(",", ":"), sort_keys=True, allow_nan=False)
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute(
                    "SELECT request_key,attempt_id,request_json FROM prediction_outbox "
                    "WHERE slot_identity=? AND acknowledged_at IS NULL",
                    (key,),
                ).fetchone()
                if row is not None:
                    if row[0] != request["request_key"] or row[1] != request["attempt_id"]:
                        raise OutboxError("unresolved slot already has a different durable attempt")
                    if row[2] is not None and row[2] != encoded:
                        raise OutboxError("request key reused for another durable result")
                    connection.execute("UPDATE prediction_outbox SET request_json=?,generated_at=? "
                                       "WHERE request_key=? AND request_json IS NULL",
                                       (encoded, generated_at, request["request_key"]))
                else:
                    connection.execute(
                        "INSERT INTO prediction_outbox(slot_identity,request_key,attempt_id,request_json,generated_at,queued_at) "
                        "VALUES(?,?,?,?,?,?)",
                        (key, request["request_key"], request["attempt_id"], encoded, generated_at, queued_at),
                    )
                connection.execute("COMMIT")
        except sqlite3.Error as error:
            raise OutboxError("cannot durably queue prediction attempt") from error

    def reserve(self, identity: tuple[Any, ...], *, claimed_at: str) -> dict[str, str] | None:
        """Durably reserve a slot before inference; an interrupted claim fails closed."""
        key = _identity_key(identity)
        request_key, attempt_id = str(uuid4()), str(uuid4())
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                existing = connection.execute(
                    "SELECT request_key,attempt_id FROM prediction_outbox "
                    "WHERE slot_identity=? AND acknowledged_at IS NULL", (key,)
                ).fetchone()
                if existing is not None:
                    connection.execute("ROLLBACK")
                    return None
                connection.execute(
                    "INSERT INTO prediction_outbox(slot_identity,request_key,attempt_id,request_json,generated_at,queued_at) "
                    "VALUES(?,?,?,NULL,NULL,?)", (key, request_key, attempt_id, claimed_at),
                )
                connection.execute("COMMIT")
        except sqlite3.Error as error:
            raise OutboxError("cannot reserve prediction slot in durable outbox") from error
        return {"request_key": request_key, "attempt_id": attempt_id}

    def get_pending(self, identity: tuple[Any, ...]) -> dict[str, Any] | None:
        key = _identity_key(identity)
        try:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT request_json FROM prediction_outbox WHERE slot_identity=? AND acknowledged_at IS NULL "
                    "AND request_json IS NOT NULL", (key,)
                ).fetchone()
        except sqlite3.Error as error:
            raise OutboxError("cannot read durable prediction outbox") from error
        return json.loads(row[0]) if row else None

    def acknowledge(self, request_key: str, *, acknowledged_at: str,
                    persisted_row: dict[str, Any] | None = None) -> None:
        result = ({key: persisted_row.get(key) for key in
                   ("created_at", "revision_no", "supersedes_attempt_id")} if persisted_row is not None else None)
        result_json = json.dumps(result, separators=(",", ":"), sort_keys=True, allow_nan=False) \
            if result is not None else None
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                cursor = connection.execute(
                    "UPDATE prediction_outbox SET acknowledged_at=?,rpc_result_json=? "
                    "WHERE request_key=? AND acknowledged_at IS NULL",
                    (acknowledged_at, result_json, request_key),
                )
                if cursor.rowcount != 1:
                    row = connection.execute(
                        "SELECT acknowledged_at FROM prediction_outbox WHERE request_key=?", (request_key,)
                    ).fetchone()
                    if row is None:
                        raise OutboxError("acknowledged request is missing from durable outbox")
                connection.execute("COMMIT")
        except sqlite3.Error as error:
            raise OutboxError("cannot record durable prediction acknowledgement") from error

    def pending(self) -> list[dict[str, Any]]:
        try:
            with self._connect() as connection:
                rows = connection.execute(
                    "SELECT request_json FROM prediction_outbox WHERE acknowledged_at IS NULL "
                    "AND request_json IS NOT NULL ORDER BY queued_at,slot_identity"
                ).fetchall()
        except sqlite3.Error as error:
            raise OutboxError("cannot read durable prediction outbox") from error
        return [json.loads(row[0]) for row in rows]

    def incomplete_claims(self) -> list[dict[str, str]]:
        try:
            with self._connect() as connection:
                rows = connection.execute(
                    "SELECT slot_identity,request_key,attempt_id,queued_at FROM prediction_outbox "
                    "WHERE acknowledged_at IS NULL AND request_json IS NULL ORDER BY queued_at,slot_identity"
                ).fetchall()
        except sqlite3.Error as error:
            raise OutboxError("cannot inspect incomplete prediction claims") from error
        return [{"slot_identity": row[0], "request_key": row[1], "attempt_id": row[2],
                 "claimed_at": row[3]} for row in rows]

    def latest_confirmed(self, identity: tuple[Any, ...]) -> tuple[dict[str, Any], dict[str, Any]] | None:
        key = _identity_key(identity)
        try:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT request_json,rpc_result_json FROM prediction_outbox "
                    "WHERE slot_identity=? AND acknowledged_at IS NOT NULL "
                    "AND rpc_result_json IS NOT NULL ORDER BY queued_at DESC,rowid DESC LIMIT 1", (key,)
                ).fetchone()
        except sqlite3.Error as error:
            raise OutboxError("cannot read confirmed prediction from outbox") from error
        return (json.loads(row[0]), json.loads(row[1])) if row else None
