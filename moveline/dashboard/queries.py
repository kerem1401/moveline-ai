"""Read-only queries for the operations dashboard.

Eligibility and slot status come from moveline.reservations, so the dashboard
shows exactly what the integration API would enforce. Nothing here writes.
"""

import json
from datetime import date, datetime, timedelta

from moveline.config import Settings
from moveline.escalations import OPEN_STATUSES, PRIORITIES, REASONS
from moveline.reservations import CAPACITY_STATUSES, reschedule_eligibility, slot_state
from moveline.validation import utc_iso, window_label

RESERVATION_STATUSES = ("confirmed", "on_hold", "completed", "cancelled")
SOURCES = {"integration_api": "Integration API", "seed": "Demo seed", "dashboard": "Dashboard"}
REASON_LABELS = {
    "urgent_departure": "Urgent departure",
    "schedule_conflict": "Schedule conflict",
    "damaged_or_missing_items": "Damaged or missing items",
    "billing_question": "Billing question",
    "customer_requested_human": "Asked for a person",
    "other": "Other",
}
SERVICE_LABELS = {"storage_pickup": "Storage pickup", "storage_delivery": "Storage delivery", "local_move": "Local move"}
_PRIORITY_ORDER = "CASE e.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END"
_CAP = ",".join(f"'{s}'" for s in CAPACITY_STATUSES)  # constants, not user input
_OPEN = ",".join(f"'{s}'" for s in OPEN_STATUSES)

assert set(REASON_LABELS) == set(REASONS) and len(PRIORITIES) == 4


def _local_key(now: datetime, settings: Settings) -> str:
    """'YYYY-MM-DD HH:MM' in business time, comparable to slot_date || ' ' || start_time."""
    return now.astimezone(settings.tz).strftime("%Y-%m-%d %H:%M")


def esc_reference(escalation_id: int) -> str:
    return f"ESC-{escalation_id:05d}"


# ---------------------------------------------------------------- overview

def overview_metrics(conn, settings: Settings) -> dict:
    now = settings.now()
    one = lambda sql, *args: conn.execute(sql, args).fetchone()[0]  # noqa: E731
    week_ago = utc_iso(now - timedelta(days=7))
    return {
        "total_reservations": one("SELECT COUNT(*) FROM reservations"),
        "upcoming_confirmed": one(
            """SELECT COUNT(*) FROM reservations r JOIN pickup_slots s ON s.id = r.pickup_slot_id
               WHERE r.status = 'confirmed' AND s.slot_date || ' ' || s.start_time > ?""",
            _local_key(now, settings),
        ),
        "open_escalations": one(f"SELECT COUNT(*) FROM escalations WHERE status IN ({_OPEN})"),
        "urgent_open_escalations": one(
            f"SELECT COUNT(*) FROM escalations WHERE status IN ({_OPEN}) AND priority = 'urgent'"
        ),
        "reschedules_7d": one(
            "SELECT COUNT(*) FROM activity_log WHERE action = 'reservation.rescheduled' AND occurred_at >= ?",
            week_ago,
        ),
    }


def open_escalation_count(conn) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM escalations WHERE status IN ({_OPEN})").fetchone()[0]


def upcoming_pickups(conn, settings: Settings, limit: int = 6) -> list[dict]:
    rows = conn.execute(
        f"""SELECT r.booking_id, r.status, r.service_type, c.first_name, c.last_name,
                   s.slot_date, s.start_time, s.end_time,
                   (SELECT COUNT(*) FROM escalations e WHERE e.reservation_id = r.id
                      AND e.status IN ({_OPEN})) AS open_escalations
            FROM reservations r
            JOIN customers c ON c.id = r.customer_id
            JOIN pickup_slots s ON s.id = r.pickup_slot_id
            WHERE r.status = 'confirmed' AND s.slot_date || ' ' || s.start_time > ?
            ORDER BY s.slot_date, s.start_time, r.booking_id LIMIT ?""",
        (_local_key(settings.now(), settings), limit),
    ).fetchall()
    return [_reservation_summary(r, settings) for r in rows]


# ------------------------------------------------------------ reservations

def _reservation_summary(row, settings: Settings) -> dict:
    keys = row.keys()
    elig = reschedule_eligibility(row, settings.now(), settings) if "status" in keys else None
    return {
        "booking_id": row["booking_id"],
        "customer_name": f"{row['first_name']} {row['last_name']}",
        "status": row["status"],
        "service_label": SERVICE_LABELS.get(row["service_type"], row["service_type"]),
        "date": row["slot_date"],
        "date_label": _date_label(row["slot_date"]),
        "window": f"{_clock(row['start_time'])} to {_clock(row['end_time'])}",
        "eligibility": elig,
        "open_escalations": row["open_escalations"] if "open_escalations" in keys else 0,
        "rev": row["updated_at"] if "updated_at" in keys else "",
    }


def list_reservations(conn, settings: Settings, q="", status="", eligibility="", escalation="", sort="booking"):
    order = "s.slot_date, s.start_time, r.booking_id" if sort == "pickup" else "r.booking_id"
    rows = conn.execute(
        f"""SELECT r.id, r.booking_id, r.status, r.service_type, r.updated_at,
                   c.first_name, c.last_name, s.slot_date, s.start_time, s.end_time,
                   (SELECT COUNT(*) FROM escalations e WHERE e.reservation_id = r.id
                      AND e.status IN ({_OPEN})) AS open_escalations
            FROM reservations r
            JOIN customers c ON c.id = r.customer_id
            JOIN pickup_slots s ON s.id = r.pickup_slot_id
            ORDER BY {order}"""
    ).fetchall()

    needle = q.strip().lower()
    compact = needle.replace(" ", "").replace("-", "")
    results = []
    for row in rows:
        if needle:
            name = f"{row['first_name']} {row['last_name']}".lower()
            bid = row["booking_id"].lower()
            if needle not in name and needle not in bid and compact not in bid.replace("-", ""):
                continue
        if status in RESERVATION_STATUSES and row["status"] != status:
            continue
        item = _reservation_summary(row, settings)
        if eligibility == "eligible" and not item["eligibility"]["eligible"]:
            continue
        if eligibility == "not_eligible" and item["eligibility"]["eligible"]:
            continue
        if escalation == "open" and not item["open_escalations"]:
            continue
        results.append(item)
    return results


def reservation_detail(conn, booking_id: str, settings: Settings) -> dict | None:
    row = conn.execute(
        f"""SELECT r.*, c.first_name, c.last_name, c.email, c.phone,
                   s.slot_date, s.start_time, s.end_time,
                   (SELECT COUNT(*) FROM escalations e WHERE e.reservation_id = r.id
                      AND e.status IN ({_OPEN})) AS open_escalations
            FROM reservations r
            JOIN customers c ON c.id = r.customer_id
            JOIN pickup_slots s ON s.id = r.pickup_slot_id
            WHERE r.booking_id = ?""",
        (booking_id,),
    ).fetchone()
    if row is None:
        return None
    detail = _reservation_summary(row, settings)
    detail.update(
        email=row["email"],
        phone=row["phone"],
        address=row["pickup_address"],
        item_count=row["item_count"],
        notes=row["internal_notes"],
        pickup_label=window_label(row["slot_date"], row["start_time"], row["end_time"]),
        updated_at=row["updated_at"],
        escalations=list_escalations(conn, settings, status="all", reservation_id=row["id"]),
        activity=list_activity(conn, settings, reservation_id=row["id"]),
    )
    return detail


# ---------------------------------------------------------------- schedule

def schedule(conn, settings: Settings, start: date, days: int = 14) -> dict:
    now = settings.now()
    end = start + timedelta(days=days - 1)
    slots = conn.execute(
        f"""SELECT s.*,
                   (SELECT COUNT(*) FROM reservations r WHERE r.pickup_slot_id = s.id
                      AND r.status IN ({_CAP})) AS booked,
                   (SELECT group_concat(booking_id, ' ') FROM
                      (SELECT booking_id FROM reservations r WHERE r.pickup_slot_id = s.id
                         AND r.status IN ({_CAP}) ORDER BY booking_id)) AS bookings
            FROM pickup_slots s WHERE s.slot_date BETWEEN ? AND ?
            ORDER BY s.slot_date, s.start_time""",
        (start.isoformat(), end.isoformat()),
    ).fetchall()

    windows = sorted({(s["start_time"], s["end_time"]) for s in slots})
    by_day: dict[str, dict] = {}
    for s in slots:
        state = slot_state(s, s["booked"], now, settings) if s["is_active"] else "unavailable"
        by_day.setdefault(s["slot_date"], {})[s["start_time"]] = {
            "slot_id": s["id"],
            "capacity": s["capacity"],
            "booked": s["booked"],
            "remaining": max(s["capacity"] - s["booked"], 0),
            "state": state,
            "bookings": (s["bookings"] or "").split(),
            "label": window_label(s["slot_date"], s["start_time"], s["end_time"]),
        }

    today = now.astimezone(settings.tz).date()
    rows = []
    for i in range(days):
        d = start + timedelta(days=i)
        rows.append({
            "date": d.isoformat(),
            "weekday": d.strftime("%a"),
            "day_label": f"{d.strftime('%b')} {d.day}",
            "is_today": d == today,
            "cells": [by_day.get(d.isoformat(), {}).get(w[0]) for w in windows],
        })
    return {
        "start": start, "end": end, "today": today,
        "windows": [{"start": w[0], "label": f"{_clock(w[0])} to {_clock(w[1])}"} for w in windows],
        "rows": rows,
    }


# ------------------------------------------------------------- escalations

def list_escalations(conn, settings: Settings, status="open", priority="", reservation_id=None, limit=200):
    where, args = [], []
    if status == "open":
        where.append(f"e.status IN ({_OPEN})")
    elif status == "resolved":
        where.append("e.status IN ('resolved', 'closed')")
    if priority in PRIORITIES:
        where.append("e.priority = ?")
        args.append(priority)
    if reservation_id is not None:
        where.append("e.reservation_id = ?")
        args.append(reservation_id)
    sql = f"""SELECT e.*, r.booking_id, c.first_name, c.last_name
              FROM escalations e
              JOIN reservations r ON r.id = e.reservation_id
              JOIN customers c ON c.id = r.customer_id
              {"WHERE " + " AND ".join(where) if where else ""}
              ORDER BY CASE WHEN e.status IN ({_OPEN}) THEN 0 ELSE 1 END, {_PRIORITY_ORDER}, e.created_at DESC
              LIMIT ?"""
    rows = conn.execute(sql, (*args, limit)).fetchall()
    return [{
        "reference": esc_reference(r["id"]),
        "booking_id": r["booking_id"],
        "customer_name": f"{r['first_name']} {r['last_name']}",
        "reason": r["reason"],
        "reason_label": REASON_LABELS.get(r["reason"], r["reason"]),
        "priority": r["priority"],
        "status": r["status"],
        "summary": r["summary"],
        "source": r["source"],
        "source_label": SOURCES.get(r["source"], r["source"]),
        "created_at": r["created_at"],
        "rev": f"{r['id']}:{r['status']}:{r['updated_at']}",
    } for r in rows]


# ---------------------------------------------------------------- activity

def list_activity(conn, settings: Settings, source="", reservation_id=None, exclude_seed=False, limit=200):
    where, args = [], []
    if source in SOURCES:
        where.append("a.actor = ?")
        args.append(source)
    if exclude_seed:
        where.append("a.actor != 'seed'")
    if reservation_id is not None:
        where.append("a.reservation_id = ?")
        args.append(reservation_id)
    rows = conn.execute(
        f"""SELECT a.*, r.booking_id FROM activity_log a
            LEFT JOIN reservations r ON r.id = a.reservation_id
            {"WHERE " + " AND ".join(where) if where else ""}
            ORDER BY a.occurred_at DESC, a.id DESC LIMIT ?""",
        (*args, limit),
    ).fetchall()

    slot_ids = set()
    parsed = []
    for r in rows:
        details = json.loads(r["details"] or "{}")
        slot_ids.update(v for k, v in details.items() if k.endswith("_slot_id"))
        parsed.append((r, details))
    slots = {}
    if slot_ids:
        marks = ",".join("?" * len(slot_ids))
        for s in conn.execute(f"SELECT * FROM pickup_slots WHERE id IN ({marks})", tuple(slot_ids)):
            slots[s["id"]] = f"{_date_label(s['slot_date'])}, {_clock(s['start_time'])}"

    return [_describe(r, d, slots) for r, d in parsed]


def _describe(row, details: dict, slots: dict) -> dict:
    action = row["action"]
    booking = row["booking_id"] or details.get("booking_id") or ""
    if action == "reservation.rescheduled":
        title = f"{booking} rescheduled"
        body = (f"Moved from {slots.get(details.get('from_slot_id'), 'an earlier window')} "
                f"to {slots.get(details.get('to_slot_id'), 'a new window')}")
        kind = "reschedule"
    elif action == "escalation.created":
        ref = esc_reference(row["escalation_id"]) if row["escalation_id"] else "Escalation"
        title = f"{ref} recorded for {booking}"
        body = (f"{REASON_LABELS.get(details.get('reason'), 'Escalation')}, "
                f"{details.get('priority', 'normal')} priority. Awaiting staff review.")
        kind = "escalation"
    elif action == "reservation.seeded":
        title, body, kind = f"{booking} added", "Created by the demo data seed", "seed"
    else:
        title, body, kind = action, "", "other"
    return {
        "id": row["id"],
        "occurred_at": row["occurred_at"],
        "actor": row["actor"],
        "source_label": SOURCES.get(row["actor"], row["actor"]),
        "booking_id": booking,
        "title": title,
        "body": body,
        "kind": kind,
    }


# ----------------------------------------------------------------- helpers

def _clock(hhmm: str) -> str:
    h, m = (int(x) for x in hhmm.split(":"))
    return f"{h % 12 or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"


def _date_label(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.strftime('%a, %b')} {d.day}"


def to_local(iso_utc: str, settings: Settings) -> datetime:
    return datetime.fromisoformat(iso_utc).astimezone(settings.tz)
