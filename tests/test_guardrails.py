"""The read-only path must hold even if a tool were tricked into running bad SQL.

These tests caught a real bug: with only a session-level read-only default,
"SET TRANSACTION READ WRITE; DELETE FROM readings" succeeded and was committed.
Writes are now blocked by the SELECT-only role, and the connection never commits.
"""

import psycopg
import pytest

from telemetry_copilot.config import Settings
from telemetry_copilot.db import Database

pytestmark = pytest.mark.db

BLOCKED = (psycopg.errors.ReadOnlySqlTransaction, psycopg.errors.InsufficientPrivilege)


def row_counts(db):
    with db.writable() as conn:
        return {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]  # noqa: S608
                for t in ("devices", "readings", "incidents", "device_events")}


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO devices VALUES ('EVIL-01', 'x', 'x', 'x', '2020-01-01')",
        "DELETE FROM readings",
        "DROP TABLE incidents",
        "UPDATE incidents SET root_cause = 'x'",
        "CREATE TABLE pwned (id int)",
    ],
)
def test_readonly_path_blocks_writes(db, sql):
    with db.readonly() as conn, pytest.raises(BLOCKED):
        conn.execute(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SET TRANSACTION READ WRITE; DELETE FROM readings",
        "ROLLBACK; SET SESSION CHARACTERISTICS AS TRANSACTION READ WRITE; "
        "BEGIN; DELETE FROM incidents; COMMIT",
    ],
)
def test_readonly_cannot_be_bypassed(db, sql):
    before = row_counts(db)
    with db.readonly() as conn:
        with pytest.raises(BLOCKED):
            conn.execute(sql)
    assert row_counts(db) == before


def test_readonly_role_has_no_write_privileges(db):
    with db.readonly() as conn:
        row = conn.execute(
            "SELECT has_table_privilege(current_user, 'readings', 'SELECT') AS can_read, "
            "has_table_privilege(current_user, 'readings', 'DELETE') AS can_delete"
        ).fetchone()
    assert row == {"can_read": True, "can_delete": False}


def test_statement_timeout_stops_runaway_queries(db):
    s = db.settings
    fast_fail = Database(Settings(s.database_url, s.readonly_database_url, statement_timeout_ms=200))
    with fast_fail.readonly() as conn, pytest.raises(psycopg.errors.QueryCanceled):
        conn.execute("SELECT pg_sleep(2)")
