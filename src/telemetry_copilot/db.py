"""Database connections.

Two kinds of connection:
- writable: used only by the loader to build the dataset.
- read-only: used by every LLM-facing tool. The session is forced read-only and
  has a statement timeout, as a second layer on top of the read-only DB role.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from .config import Settings, get_settings

SQL_DIR = Path(__file__).resolve().parents[2] / "db"


class Database:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    @contextmanager
    def writable(self) -> Iterator[psycopg.Connection]:
        with psycopg.connect(self.settings.database_url) as conn:
            yield conn

    @contextmanager
    def readonly(self) -> Iterator[psycopg.Connection]:
        """Connection for LLM-facing tools.

        Layers, weakest to strongest:
        - session default read-only + statement timeout (a client CAN override the
          read-only default with SET TRANSACTION READ WRITE, so this alone is not enough)
        - the transaction is always rolled back, never committed
        - READONLY_DATABASE_URL should use a role with only SELECT privileges
          (db/init/02_readonly_role.sql); that is the layer that actually blocks writes
        """
        timeout = int(self.settings.statement_timeout_ms)
        options = f"-c default_transaction_read_only=on -c statement_timeout={timeout}"
        conn = psycopg.connect(
            self.settings.readonly_database_url, options=options, row_factory=dict_row
        )
        try:
            conn.read_only = True
            yield conn
        finally:
            conn.rollback()
            conn.close()


def run_sql_file(conn: psycopg.Connection, name: str) -> None:
    conn.execute((SQL_DIR / name).read_text())
