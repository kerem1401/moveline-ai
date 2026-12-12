import sqlite3

import pytest

from moveline import db
from moveline.seed import seed


def test_seed_creates_ten_fictional_reservations(conn):
    ids = [r[0] for r in conn.execute("SELECT booking_id FROM reservations ORDER BY booking_id")]
    assert ids == [f"ML-{n}" for n in range(1001, 1011)]
    emails = [r[0] for r in conn.execute("SELECT email FROM customers")]
    assert all(e.endswith("@example.com") for e in emails)


def test_seed_and_init_are_non_destructive(settings, seeded_db, conn):
    conn.execute("UPDATE reservations SET status = 'cancelled' WHERE booking_id = 'ML-1001'")
    before = conn.execute("SELECT COUNT(*) FROM pickup_slots").fetchone()[0]
    db.init_db(seeded_db)
    assert seed(conn, settings) == {"slots": 0, "customers": 0, "reservations": 0, "escalations": 0}
    assert conn.execute("SELECT status FROM reservations WHERE booking_id = 'ML-1001'").fetchone()[0] == "cancelled"
    assert conn.execute("SELECT COUNT(*) FROM pickup_slots").fetchone()[0] == before


def test_seed_does_not_recreate_resolved_seed_escalation(settings, conn):
    conn.execute("UPDATE escalations SET status = 'resolved'")
    assert seed(conn, settings)["escalations"] == 0


def test_constraints_enforced(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE reservations SET status = 'lost' WHERE booking_id = 'ML-1001'")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE reservations SET pickup_slot_id = 999999 WHERE booking_id = 'ML-1001'")  # foreign key
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("""INSERT INTO escalations (reservation_id, reason, priority, summary, created_at, updated_at)
                        SELECT reservation_id, reason, 'low', 'second open copy', 'x', 'x' FROM escalations""")


def test_failed_write_transaction_rolls_back(conn):
    with pytest.raises(RuntimeError):
        with db.write_transaction(conn):
            conn.execute("UPDATE reservations SET item_count = 99 WHERE booking_id = 'ML-1001'")
            raise RuntimeError("boom")
    assert conn.execute("SELECT item_count FROM reservations WHERE booking_id='ML-1001'").fetchone()[0] != 99
