"""Shared fixtures. Every test gets its own temporary database file, so the
demo database in instance/ is never touched."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from moveline import db
from moveline.api import create_api_app
from moveline.config import load_settings
from moveline.seed import seed

TEST_TOKEN = "test-token-" + "x" * 40
TZ = ZoneInfo("America/New_York")
# Frozen clock: today at 12:00 noon business time. With the 24-hour cutoff this
# makes tomorrow's 08:00 and 10:00 windows "too soon" and 13:00+ bookable.
FROZEN_NOW = datetime.combine(datetime.now(TZ).date(), time(12, 0), tzinfo=TZ)


def day(offset: int) -> str:
    return (FROZEN_NOW.date() + timedelta(days=offset)).isoformat()


@pytest.fixture
def settings(tmp_path):
    return load_settings(
        database_path=tmp_path / "test.db",
        api_token=TEST_TOKEN,
        timezone_name="America/New_York",
        reschedule_cutoff_hours=24,
        now=lambda: FROZEN_NOW,
    )


@pytest.fixture
def seeded_db(settings):
    db.init_db(settings.database_path)
    conn = db.connect(settings.database_path)
    seed(conn, settings)
    conn.close()
    return settings.database_path


@pytest.fixture
def app(settings, seeded_db):
    return create_api_app(settings)


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def auth():
    return {"X-Moveline-Token": TEST_TOKEN}


@pytest.fixture
def conn(seeded_db):
    c = db.connect(seeded_db)
    yield c
    c.close()


def slot_id(conn, offset: int, start: str) -> int:
    return conn.execute(
        "SELECT id FROM pickup_slots WHERE slot_date = ? AND start_time = ?", (day(offset), start)
    ).fetchone()[0]
