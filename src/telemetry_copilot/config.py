"""Runtime configuration, read from environment variables (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    # Writable connection: used only by the data loader.
    database_url: str
    # Read-only connection: used by every tool the LLM can call.
    readonly_database_url: str
    statement_timeout_ms: int = 5000


def _load_dotenv(path: Path = Path(".env")) -> None:
    """Minimal .env support: KEY=VALUE lines; real environment variables win."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def get_settings() -> Settings:
    _load_dotenv()
    db_url = os.environ.get(
        "DATABASE_URL", "postgresql://copilot:copilot@localhost:5432/telemetry"
    )
    return Settings(
        database_url=db_url,
        readonly_database_url=os.environ.get("READONLY_DATABASE_URL", db_url),
        statement_timeout_ms=int(os.environ.get("STATEMENT_TIMEOUT_MS", "5000")),
    )
