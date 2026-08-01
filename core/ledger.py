"""
Fenceline — the persistent evidence ledger.

Each completed evaluation becomes one SQLite row. The row contains only the
timestamp and the safe metadata already carried by `FirewallResult`: input
hash, finding types, verdict, latency, model, and mode.

Prompt text, finding descriptions, placeholders, secret values, and restoration
maps are never accepted by this module and therefore cannot be persisted here.
"""

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.schemas import FirewallResult

__all__ = ["initialize", "read_entries", "record"]

_DEFAULT_DATABASE_PATH = "fenceline.db"
_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    findings TEXT NOT NULL,
    verdict TEXT NOT NULL CHECK (verdict IN ('ALLOW', 'REDACT', 'BLOCK')),
    latency_ms REAL NOT NULL,
    model TEXT NOT NULL,
    mode TEXT NOT NULL
)
"""


def _database_path() -> Path:
    return Path(
        os.environ.get("FENCELINE_LEDGER_PATH", _DEFAULT_DATABASE_PATH)
    ).expanduser()


def _connect() -> sqlite3.Connection:
    connection = sqlite3.connect(_database_path(), timeout=10.0)
    connection.row_factory = sqlite3.Row
    return connection


@contextmanager
def _open() -> Iterator[sqlite3.Connection]:
    connection = _connect()
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize() -> None:
    """Create the ledger table if this is a new database."""
    try:
        with _open() as connection:
            connection.execute(_CREATE_TABLE)
    except sqlite3.OperationalError as exc:
        database_path = _database_path().absolute()
        raise RuntimeError(
            "Unable to open the Fenceline ledger database. "
            f"FENCELINE_LEDGER_PATH resolved to {str(database_path)!r}: {exc}"
        ) from None


def record(result: FirewallResult) -> None:
    """Persist the safe evidence from one completed evaluation."""
    finding_types = [finding.risk_type.value for finding in result.findings]
    timestamp = datetime.now(timezone.utc).isoformat()

    with _open() as connection:
        connection.execute(_CREATE_TABLE)
        connection.execute(
            """
            INSERT INTO evaluations (
                timestamp,
                input_hash,
                findings,
                verdict,
                latency_ms,
                model,
                mode
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                timestamp,
                result.input_hash,
                json.dumps(finding_types, separators=(",", ":")),
                result.verdict,
                result.latency_ms,
                result.model,
                result.mode,
            ),
        )


def read_entries(limit: int = 100) -> list[dict[str, Any]]:
    """Return the newest ledger rows for the dashboard."""
    if limit < 1:
        raise ValueError("limit must be at least 1")

    with _open() as connection:
        connection.execute(_CREATE_TABLE)
        rows = connection.execute(
            """
            SELECT
                timestamp,
                input_hash,
                findings,
                verdict,
                latency_ms,
                model,
                mode
            FROM evaluations
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    return [
        {
            "timestamp": row["timestamp"],
            "input_hash": row["input_hash"],
            "findings": json.loads(row["findings"]),
            "verdict": row["verdict"],
            "latency_ms": row["latency_ms"],
            "model": row["model"],
            "mode": row["mode"],
        }
        for row in rows
    ]
