"""Shared fixtures.

DB tests use a separate database (telemetry_test by default) loaded with a small
4-device, 12-day dataset. Set TEST_DATABASE_URL to point somewhere else.
If PostgreSQL is not reachable, DB tests are skipped and unit tests still run.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime

import psycopg
import pytest

from telemetry_copilot.config import Settings
from telemetry_copilot.db import Database
from telemetry_copilot.load import load
from telemetry_copilot.simulator import (
    AnomalySpec,
    TelemetrySimulator,
    _at,
    default_fleet,
)
from telemetry_copilot.tools import TelemetryTools

TEST_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://copilot:copilot@localhost:5432/telemetry_test"
)
TEST_START = datetime(2026, 10, 1, tzinfo=UTC)
TEST_DAYS = 12
TEST_DEVICES = ("PUMP-01", "PUMP-03", "COMP-02", "CONV-02")


def small_anomalies() -> list[AnomalySpec]:
    return [
        AnomalySpec("T01", "PUMP-03", "overheat", _at(10, 14), 180, 24.0, "Cooling fan failure"),
        AnomalySpec("T02", "COMP-02", "pressure_drop", _at(9, 6), 240, -1.2, "Seal leak"),
        AnomalySpec("T03", "PUMP-01", "sensor_dropout", _at(8, 2), 90, 0.0,
                    "Gateway reboot", ticketed=False),
    ]


def small_simulator() -> TelemetrySimulator:
    devices = [d for d in default_fleet() if d.device_id in TEST_DEVICES]
    return TelemetrySimulator(devices=devices, anomalies=small_anomalies(),
                              start=TEST_START, days=TEST_DAYS, seed=123)


RO_USER, RO_PASSWORD = "copilot_ro", "copilot_ro"


def _ensure_database_and_role(url: str) -> str:
    """Create the test database and the SELECT-only role; return the read-only URL."""
    info = psycopg.conninfo.conninfo_to_dict(url)
    dbname = info.pop("dbname")
    admin = psycopg.conninfo.make_conninfo(**info, dbname="postgres")
    with psycopg.connect(admin, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,)).fetchone()
        if not exists:
            conn.execute(psycopg.sql.SQL("CREATE DATABASE {}").format(psycopg.sql.Identifier(dbname)))
        if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (RO_USER,)).fetchone():
            conn.execute(f"CREATE ROLE {RO_USER} LOGIN PASSWORD '{RO_PASSWORD}'")
    ro = {**info, "user": RO_USER, "password": RO_PASSWORD}
    return psycopg.conninfo.make_conninfo(**ro, dbname=dbname)


@pytest.fixture(scope="session")
def db() -> Database:
    try:
        ro_url = _ensure_database_and_role(TEST_URL)
    except psycopg.OperationalError as exc:
        # In CI a missing database must fail the build, not silently skip 23 tests.
        if os.environ.get("REQUIRE_DB"):
            raise
        pytest.skip(f"PostgreSQL not reachable for DB tests: {exc}")
    database = Database(Settings(database_url=TEST_URL, readonly_database_url=ro_url))
    load(small_simulator(), database, verbose=False)
    return database


@pytest.fixture(scope="session")
def tools(db: Database) -> TelemetryTools:
    return TelemetryTools(db)
