"""Reservation and availability business rules.

This module, not the AI agent, is the source of truth for what can be booked.
Functions take an open connection plus Settings and either return plain dicts
(ready to serialize) or raise ServiceError.
"""

import json
import sqlite3
from datetime import datetime, timedelta

from moveline.config import Settings
from moveline.db import write_transaction
from moveline.errors import ServiceError
from moveline.validation import (
    local_datetime,
    normalize_booking_id,
    parse_date,
    parse_time,
    utc_iso,
    window_label,
)

# Reservations in these statuses occupy a slot. Cancelled ones free it.
CAPACITY_STATUSES = ("confirmed", "on_hold", "completed")
MAX_DAYS_AHEAD = 60

_RESERVATION_SQL = """
    SELECT r.id, r.booking_id, r.status, r.service_type, r.pickup_slot_id,
           c.first_name,
           s.slot_date, s.start_time, s.end_time
    FROM reservations r
    JOIN customers c ON c.id = r.customer_id
    JOIN pickup_slots s ON s.id = r.pickup_slot_id
    WHERE r.booking_id = ?
"""


def log_activity(conn, *, actor, action, now, reservation_id=None, escalation_id=None, details=None):
    conn.execute(
        """INSERT INTO activity_log (occurred_at, actor, action, reservation_id, escalation_id, details)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (utc_iso(now), actor, action, reservation_id, escalation_id,
         json.dumps(details or {}, sort_keys=True)),
    )


def _get_reservation_row(conn, booking_id: str) -> sqlite3.Row:
    row = conn.execute(_RESERVATION_SQL, (booking_id,)).fetchone()
    if row is None:
        raise ServiceError("reservation_not_found", f"No reservation was found for booking ID {booking_id}.", 404)
    return row


def _pickup_dict(row, settings: Settings) -> dict:
    return {
        "slot_id": row["pickup_slot_id"] if "pickup_slot_id" in row.keys() else row["id"],
        "date": row["slot_date"],
        "start_time": row["start_time"],
        "end_time": row["end_time"],
        "timezone": settings.timezone_name,
        "label": window_label(row["slot_date"], row["start_time"], row["end_time"]),
    }


def reschedule_eligibility(row, now: datetime, settings: Settings) -> dict:
    """Can this reservation be rescheduled right now? Returns a dict for the agent."""
    if row["status"] != "confirmed":
        return {
            "eligible": False,
            "reason_code": "reservation_not_eligible",
            "reason": f"Reservations with status '{row['status']}' cannot be rescheduled automatically.",
        }
    pickup_start = local_datetime(row["slot_date"], row["start_time"], settings.tz)
    if pickup_start - now < timedelta(hours=settings.reschedule_cutoff_hours):
        return {
            "eligible": False,
            "reason_code": "change_window_closed",
            "reason": (
                f"Pickups can only be changed at least {settings.reschedule_cutoff_hours} hours "
                "in advance. This one needs operations staff."
            ),
        }
    return {"eligible": True, "reason_code": None, "reason": None}


def _reservation_dict(conn, row, now, settings) -> dict:
    open_escalations = conn.execute(
        "SELECT COUNT(*) FROM escalations WHERE reservation_id = ? AND status IN ('open', 'in_review')",
        (row["id"],),
    ).fetchone()[0]
    return {
        "booking_id": row["booking_id"],
        "customer_first_name": row["first_name"],
        "status": row["status"],
        "service_type": row["service_type"],
        "pickup": _pickup_dict(row, settings),
        "reschedule": reschedule_eligibility(row, now, settings),
        "has_open_escalation": open_escalations > 0,
    }


def lookup_reservation(conn, raw_booking_id, settings: Settings) -> dict:
    booking_id = normalize_booking_id(raw_booking_id)
    row = _get_reservation_row(conn, booking_id)
    return _reservation_dict(conn, row, settings.now(), settings)


def booked_count(conn, slot_id: int) -> int:
    placeholders = ",".join("?" * len(CAPACITY_STATUSES))
    return conn.execute(
        f"SELECT COUNT(*) FROM reservations WHERE pickup_slot_id = ? AND status IN ({placeholders})",
        (slot_id, *CAPACITY_STATUSES),
    ).fetchone()[0]


def slot_state(slot, booked: int, now: datetime, settings: Settings) -> str:
    start = local_datetime(slot["slot_date"], slot["start_time"], settings.tz)
    if start <= now:
        return "past"
    if start - now < timedelta(hours=settings.reschedule_cutoff_hours):
        return "too_soon"
    if booked >= slot["capacity"]:
        return "full"
    return "available"


def check_availability(conn, raw_date, settings: Settings) -> dict:
    requested = parse_date(raw_date)
    now = settings.now()
    today = now.astimezone(settings.tz).date()
    if requested < today:
        raise ServiceError("date_in_past", "That date has already passed.", 422)
    if requested > today + timedelta(days=MAX_DAYS_AHEAD):
        raise ServiceError(
            "date_out_of_range", f"Availability is only published {MAX_DAYS_AHEAD} days ahead.", 422
        )

    slots = conn.execute(
        """SELECT id, slot_date, start_time, end_time, capacity FROM pickup_slots
           WHERE slot_date = ? AND is_active = 1 ORDER BY start_time""",
        (requested.isoformat(),),
    ).fetchall()

    result = []
    for slot in slots:
        booked = booked_count(conn, slot["id"])
        state = slot_state(slot, booked, now, settings)
        result.append({
            **_pickup_dict(slot, settings),
            "status": state,
            "available": state == "available",
            "spots_remaining": max(slot["capacity"] - booked, 0),
        })

    return {
        "date": requested.isoformat(),
        "timezone": settings.timezone_name,
        "reschedule_cutoff_hours": settings.reschedule_cutoff_hours,
        "any_available": any(s["available"] for s in result),
        "slots": result,
    }


def _resolve_target_slot(conn, body: dict):
    """Find the requested slot from either slot_id or date + start_time."""
    slot_id = body.get("slot_id")
    has_date_time = body.get("date") is not None or body.get("start_time") is not None

    if slot_id is None and not has_date_time:
        raise ServiceError(
            "invalid_request", "Provide either 'slot_id' or both 'date' and 'start_time'.", 400
        )

    by_id = by_time = None
    if slot_id is not None:
        if isinstance(slot_id, bool) or not isinstance(slot_id, int) or slot_id < 1:
            raise ServiceError("invalid_slot_id", "'slot_id' must be a positive integer.", 400)
        by_id = conn.execute("SELECT * FROM pickup_slots WHERE id = ? AND is_active = 1", (slot_id,)).fetchone()
        if by_id is None:
            raise ServiceError("slot_not_found", "That pickup slot does not exist.", 404)

    if has_date_time:
        slot_date = parse_date(body.get("date"))
        start_time = parse_time(body.get("start_time"))
        by_time = conn.execute(
            "SELECT * FROM pickup_slots WHERE slot_date = ? AND start_time = ? AND is_active = 1",
            (slot_date.isoformat(), start_time),
        ).fetchone()
        if by_time is None:
            raise ServiceError(
                "slot_not_found", "There is no pickup window starting at that date and time.", 404
            )

    if by_id is not None and by_time is not None and by_id["id"] != by_time["id"]:
        raise ServiceError(
            "slot_mismatch", "'slot_id' and 'date'/'start_time' refer to different pickup windows.", 400
        )
    return by_id or by_time


def reschedule_reservation(conn, raw_booking_id, body, settings: Settings, actor="integration_api") -> dict:
    booking_id = normalize_booking_id(raw_booking_id)
    if not isinstance(body, dict):
        raise ServiceError("invalid_json", "Request body must be a JSON object.", 400)

    now = settings.now()
    # Everything below, from the re-check of capacity to the UPDATE and the
    # audit log entry, happens under one write lock and commits together.
    with write_transaction(conn):
        reservation = _get_reservation_row(conn, booking_id)
        target = _resolve_target_slot(conn, body)

        # Repeated request (e.g. the agent retried after a timeout): the
        # reservation is already where the caller wants it. Report success
        # without changing anything or logging a second change.
        if reservation["pickup_slot_id"] == target["id"]:
            return {
                "changed": False,
                "message": f"Reservation {booking_id} is already scheduled for that pickup window.",
                "reservation": _reservation_dict(conn, reservation, now, settings),
            }

        eligibility = reschedule_eligibility(reservation, now, settings)
        if not eligibility["eligible"]:
            raise ServiceError(eligibility["reason_code"], eligibility["reason"], 409)

        state = slot_state(target, booked_count(conn, target["id"]), now, settings)
        if state == "past":
            raise ServiceError("slot_in_past", "That pickup window has already started or passed.", 422)
        if state == "too_soon":
            raise ServiceError(
                "slot_too_soon",
                f"New pickup windows must start at least {settings.reschedule_cutoff_hours} hours from now.",
                422,
            )
        if state == "full":
            raise ServiceError("slot_full", "That pickup window is fully booked.", 409)

        cur = conn.execute(
            "UPDATE reservations SET pickup_slot_id = ?, updated_at = ? WHERE id = ? AND pickup_slot_id = ?",
            (target["id"], utc_iso(now), reservation["id"], reservation["pickup_slot_id"]),
        )
        if cur.rowcount != 1:  # defensive: should be impossible under the write lock
            raise ServiceError("conflict", "The reservation changed during the update. Please retry.", 409)

        log_activity(
            conn, actor=actor, action="reservation.rescheduled", now=now,
            reservation_id=reservation["id"],
            details={
                "booking_id": booking_id,
                "from_slot_id": reservation["pickup_slot_id"],
                "to_slot_id": target["id"],
            },
        )
        previous = _pickup_dict(reservation, settings)
        updated = _get_reservation_row(conn, booking_id)
        result = _reservation_dict(conn, updated, now, settings)

    return {
        "changed": True,
        "message": f"Reservation {booking_id} was moved to {result['pickup']['label']}.",
        "previous_pickup": previous,
        "reservation": result,
    }
