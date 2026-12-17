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


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv(paths: tuple[Path, ...] | None = None) -> None:
    """Minimal .env support: KEY=VALUE lines; real environment variables win.

    Looks in the current folder, then the project folder. The second matters for the MCP
    server: Claude Desktop starts it from its own folder, and without the project's .env it
    would connect with the default (writable) login instead of the read-only role.
    """
    for path in paths or (Path.cwd() / ".env", PROJECT_ROOT / ".env"):
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = (part.strip() for part in line.split("=", 1))
                # An empty "KEY=" placeholder must not block a real value set later.
                if value and not os.environ.get(key):
                    os.environ[key] = value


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
