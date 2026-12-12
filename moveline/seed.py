"""Fictional demo data, generated relative to "today" in the business timezone.

Non-destructive: every insert is INSERT OR IGNORE on a natural unique key
(slot date + start time, customer email, booking ID, open escalation per
reason). Rerunning only adds missing rows, for example new future slots on a
later day. It never moves, edits or deletes existing records. Use
`python manage.py reset-dev-db` for a clean slate.

All names, emails (example.com), phones (555-01xx) and addresses are fictional.
"""

from datetime import timedelta

from moveline.config import Settings
from moveline.db import write_transaction
from moveline.reservations import log_activity
from moveline.validation import utc_iso

WINDOWS = [("08:00", "10:00"), ("10:00", "12:00"), ("13:00", "15:00"), ("15:00", "17:00")]
DEFAULT_CAPACITY = 3
FIRST_DAY, LAST_DAY = -3, 21  # day offsets from today

# (day offset, start time) -> capacity, to create fully booked windows.
CAPACITY_OVERRIDES = {(3, "08:00"): 2, (8, "10:00"): 1}

CUSTOMERS = [
    ("Maya", "Chen", "maya.chen@example.com", "555-0101"),
    ("Jordan", "Patel", "jordan.patel@example.com", "555-0102"),
    ("Sofia", "Ramirez", "sofia.ramirez@example.com", "555-0103"),
    ("Ethan", "Brooks", "ethan.brooks@example.com", "555-0104"),
    ("Amara", "Okafor", "amara.okafor@example.com", "555-0105"),
    ("Liam", "Novak", "liam.novak@example.com", "555-0106"),
    ("Hana", "Suzuki", "hana.suzuki@example.com", "555-0107"),
    ("Noah", "Fischer", "noah.fischer@example.com", "555-0108"),
    ("Priya", "Raman", "priya.raman@example.com", "555-0109"),
    ("Lucas", "Moreau", "lucas.moreau@example.com", "555-0110"),
]

# booking_id, customer email, day offset, start, service, status, items, address, internal note
RESERVATIONS = [
    ("ML-1001", "maya.chen@example.com", 5, "10:00", "storage_pickup", "confirmed", 6,
     "12 Elm Hall, Room 304", "Standard end-of-term storage pickup. Happy-path reschedule demo."),
    ("ML-1002", "jordan.patel@example.com", 0, "15:00", "storage_pickup", "confirmed", 4,
     "88 Birch Hall, Room 112", "Pickup is today, inside the 24-hour change window."),
    ("ML-1003", "sofia.ramirez@example.com", 2, "13:00", "storage_pickup", "confirmed", 9,
     "41 Cedar Apartments, Unit 2B", "International flight departs soon. May ask for an earlier pickup."),
    ("ML-1004", "ethan.brooks@example.com", -3, "10:00", "storage_pickup", "completed", 5,
     "7 Maple Hall, Room 210", "Picked up; items in storage."),
    ("ML-1005", "amara.okafor@example.com", 6, "13:00", "storage_pickup", "cancelled", 3,
     "19 Oak Hall, Room 405", "Customer cancelled by email."),
    ("ML-1006", "liam.novak@example.com", 4, "08:00", "storage_pickup", "on_hold", 7,
     "55 Pine Hall, Room 118", "On hold: storage agreement not signed."),
    ("ML-1007", "hana.suzuki@example.com", 7, "15:00", "storage_pickup", "confirmed", 5,
     "23 Willow Court, Unit 5", "Has an open escalation (duplicate-escalation demo)."),
    ("ML-1008", "noah.fischer@example.com", 3, "08:00", "storage_pickup", "confirmed", 8,
     "64 Aspen Hall, Room 220", "Shares a now fully booked 8 AM window."),
    ("ML-1009", "priya.raman@example.com", 3, "08:00", "local_move", "confirmed", 12,
     "30 Spruce Apartments, Unit 7A", "Local move. Shares a fully booked 8 AM window."),
    ("ML-1010", "lucas.moreau@example.com", 8, "10:00", "storage_delivery", "confirmed", 6,
     "102 Harbor Street, Apt 3", "Return delivery from storage. Only booking in a capacity-1 window."),
]

ESCALATIONS = [
    ("ML-1007", "customer_requested_human", "normal",
     "Customer asked to speak with a person about combining pickup with a roommate's booking."),
]


def seed(conn, settings: Settings) -> dict:
    now = settings.now()
    today = now.astimezone(settings.tz).date()
    stamp = utc_iso(now)
    counts = {"slots": 0, "customers": 0, "reservations": 0, "escalations": 0}

    with write_transaction(conn):
        for offset in range(FIRST_DAY, LAST_DAY + 1):
            day = (today + timedelta(days=offset)).isoformat()
            for start, end in WINDOWS:
                capacity = CAPACITY_OVERRIDES.get((offset, start), DEFAULT_CAPACITY)
                cur = conn.execute(
                    """INSERT OR IGNORE INTO pickup_slots (slot_date, start_time, end_time, capacity)
                       VALUES (?, ?, ?, ?)""",
                    (day, start, end, capacity),
                )
                counts["slots"] += cur.rowcount

        for first, last, email, phone in CUSTOMERS:
            cur = conn.execute(
                """INSERT OR IGNORE INTO customers (first_name, last_name, email, phone, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (first, last, email, phone, stamp),
            )
            counts["customers"] += cur.rowcount

        for booking_id, email, offset, start, service, status, items, address, note in RESERVATIONS:
            if conn.execute("SELECT 1 FROM reservations WHERE booking_id = ?", (booking_id,)).fetchone():
                continue
            day = (today + timedelta(days=offset)).isoformat()
            cur = conn.execute(
                """INSERT INTO reservations
                       (booking_id, customer_id, pickup_slot_id, service_type, status,
                        item_count, pickup_address, internal_notes, created_at, updated_at)
                   VALUES (?, (SELECT id FROM customers WHERE email = ?),
                           (SELECT id FROM pickup_slots WHERE slot_date = ? AND start_time = ?),
                           ?, ?, ?, ?, ?, ?, ?)""",
                (booking_id, email, day, start, service, status, items, address, note, stamp, stamp),
            )
            counts["reservations"] += 1
            log_activity(conn, actor="seed", action="reservation.seeded", now=now,
                         reservation_id=cur.lastrowid, details={"booking_id": booking_id})

        for booking_id, reason, priority, summary in ESCALATIONS:
            already_seeded = conn.execute(
                """SELECT 1 FROM escalations e JOIN reservations r ON r.id = e.reservation_id
                   WHERE r.booking_id = ? AND e.reason = ? AND e.source = 'seed'""",
                (booking_id, reason),
            ).fetchone()
            if already_seeded:  # even if staff resolved it, do not recreate it
                continue
            cur = conn.execute(
                """INSERT OR IGNORE INTO escalations
                       (reservation_id, reason, priority, status, summary, source, created_at, updated_at)
                   VALUES ((SELECT id FROM reservations WHERE booking_id = ?), ?, ?, 'open', ?, 'seed', ?, ?)""",
                (booking_id, reason, priority, summary, stamp, stamp),
            )
            counts["escalations"] += cur.rowcount

    return counts
