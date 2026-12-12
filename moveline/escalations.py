"""Escalation rules.

An escalation is a request recorded for operations staff review. Creating one
does NOT mean a human has received, read or acted on it; responses say so.
"""

import sqlite3

from moveline.config import Settings
from moveline.db import write_transaction
from moveline.errors import ServiceError
from moveline.reservations import log_activity
from moveline.validation import normalize_booking_id, utc_iso

REASONS = (
    "urgent_departure",
    "schedule_conflict",
    "damaged_or_missing_items",
    "billing_question",
    "customer_requested_human",
    "other",
)
PRIORITIES = ("low", "normal", "high", "urgent")
OPEN_STATUSES = ("open", "in_review")
SUMMARY_MIN, SUMMARY_MAX = 10, 1000

STAFF_NOTE = (
    "This request has been recorded for operations staff review. "
    "No staff member has reviewed it yet, and no outcome is guaranteed."
)


def _reference(escalation_id: int) -> str:
    return f"ESC-{escalation_id:05d}"


def _escalation_dict(row, booking_id: str) -> dict:
    return {
        "reference": _reference(row["id"]),
        "booking_id": booking_id,
        "reason": row["reason"],
        "priority": row["priority"],
        "status": row["status"],
        "created_at": row["created_at"],
    }


def _validate(body) -> tuple[str, str, str, str]:
    if not isinstance(body, dict):
        raise ServiceError("invalid_json", "Request body must be a JSON object.", 400)
    booking_id = normalize_booking_id(body.get("booking_id"))

    reason = body.get("reason")
    if reason not in REASONS:
        raise ServiceError("invalid_reason", f"'reason' must be one of: {', '.join(REASONS)}.", 400)

    priority = body.get("priority", "normal")
    if priority not in PRIORITIES:
        raise ServiceError("invalid_priority", f"'priority' must be one of: {', '.join(PRIORITIES)}.", 400)

    summary = body.get("summary")
    if not isinstance(summary, str) or not (SUMMARY_MIN <= len(summary.strip()) <= SUMMARY_MAX):
        raise ServiceError(
            "invalid_summary",
            f"'summary' must be text between {SUMMARY_MIN} and {SUMMARY_MAX} characters.",
            400,
        )
    return booking_id, reason, priority, summary.strip()


def create_escalation(conn, body, settings: Settings, actor="integration_api") -> tuple[dict, bool]:
    """Return (payload, created). created is False for a duplicate open escalation."""
    booking_id, reason, priority, summary = _validate(body)
    now = settings.now()

    with write_transaction(conn):
        reservation = conn.execute(
            "SELECT id FROM reservations WHERE booking_id = ?", (booking_id,)
        ).fetchone()
        if reservation is None:
            raise ServiceError(
                "reservation_not_found", f"No reservation was found for booking ID {booking_id}.", 404
            )

        existing = conn.execute(
            """SELECT * FROM escalations
               WHERE reservation_id = ? AND reason = ? AND status IN ('open', 'in_review')""",
            (reservation["id"], reason),
        ).fetchone()
        if existing is not None:
            return {
                "duplicate": True,
                "message": (
                    f"An escalation for this reason is already open for {booking_id} "
                    f"(reference {_reference(existing['id'])}). No new request was created."
                ),
                "note": STAFF_NOTE,
                "escalation": _escalation_dict(existing, booking_id),
            }, False

        try:
            cur = conn.execute(
                """INSERT INTO escalations
                       (reservation_id, reason, priority, status, summary, source, created_at, updated_at)
                   VALUES (?, ?, ?, 'open', ?, ?, ?, ?)""",
                (reservation["id"], reason, priority, summary, actor, utc_iso(now), utc_iso(now)),
            )
        except sqlite3.IntegrityError:
            # The partial unique index caught a duplicate the SELECT missed.
            raise ServiceError("duplicate_escalation", "An open escalation already exists.", 409) from None

        escalation_id = cur.lastrowid
        log_activity(
            conn, actor=actor, action="escalation.created", now=now,
            reservation_id=reservation["id"], escalation_id=escalation_id,
            details={"booking_id": booking_id, "reason": reason, "priority": priority},
        )
        row = conn.execute("SELECT * FROM escalations WHERE id = ?", (escalation_id,)).fetchone()

    return {
        "duplicate": False,
        "message": f"Escalation {_reference(escalation_id)} was recorded for {booking_id}.",
        "note": STAFF_NOTE,
        "escalation": _escalation_dict(row, booking_id),
    }, True
