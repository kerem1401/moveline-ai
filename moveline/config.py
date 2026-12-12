"""Configuration loaded from environment variables (and an optional .env file).

Both the integration API and the future dashboard read settings from here so
they agree on the database path, timezone and business rules.
"""

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MIN_TOKEN_LENGTH = 32


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class Settings:
    database_path: Path
    timezone_name: str
    reschedule_cutoff_hours: int
    api_token: str | None
    api_host: str
    api_port: int
    # Injectable clock so tests can freeze "now". Always returns an aware datetime.
    now: Callable[[], datetime] = utc_now

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone_name)


def load_settings(**overrides) -> Settings:
    """Build Settings from the environment, with explicit overrides winning."""
    load_dotenv(PROJECT_ROOT / ".env")

    db_path = Path(os.getenv("MOVELINE_DATABASE_PATH", "instance/moveline.db"))
    if not db_path.is_absolute():
        db_path = PROJECT_ROOT / db_path

    values = dict(
        database_path=db_path,
        timezone_name=os.getenv("MOVELINE_TIMEZONE", "America/New_York"),
        reschedule_cutoff_hours=int(os.getenv("MOVELINE_RESCHEDULE_CUTOFF_HOURS", "24")),
        api_token=os.getenv("MOVELINE_API_TOKEN") or None,
        api_host=os.getenv("MOVELINE_API_HOST", "127.0.0.1"),
        api_port=int(os.getenv("MOVELINE_API_PORT", "5050")),
    )
    values.update(overrides)
    settings = Settings(**values)
    ZoneInfo(settings.timezone_name)  # fail fast on an invalid timezone name
    return settings
