"""SQLite connection handling shared by the API and the dashboard."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def connect(database_path: Path, readonly: bool = False) -> sqlite3.Connection:
    """Open a connection with the settings every part of the app relies on.

    isolation_level=None puts the sqlite3 module in autocommit mode, so we
    control transactions explicitly with write_transaction() below instead of
    relying on the module's implicit BEGIN behavior.
    """
    conn = sqlite3.connect(database_path, timeout=5.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    if readonly:
        # The dashboard is read-only in this phase. query_only makes SQLite
        # itself reject any INSERT/UPDATE/DELETE on this connection.
        conn.execute("PRAGMA query_only = ON")
    return conn


@contextmanager
def write_transaction(conn: sqlite3.Connection):
    """Run a block as one atomic write.

    BEGIN IMMEDIATE takes SQLite's write lock up front. A second writer (for
    example a competing reschedule from another process) waits until this
    transaction commits, so checks made inside the block, like slot capacity,
    are still true when the UPDATE runs.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def init_db(database_path: Path) -> None:
    """Create tables and indexes if missing. Safe to run repeatedly."""
    database_path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(database_path)
    try:
        # WAL lets the dashboard read while the API writes. The setting is
        # stored in the database file, so it only needs to be set once.
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA_PATH.read_text())
    finally:
        conn.close()
