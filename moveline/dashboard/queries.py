"""Read-only queries for the operations dashboard.

Eligibility and slot status come from moveline.reservations, so the dashboard
shows exactly what the integration API would enforce. Nothing here writes.
"""

import json
from datetime import date, datetime, timedelta

from moveline.config import Settings
from moveline.escalations import OPEN_STATUSES, PRIORITIES, REASONS
from moveline.reservations import CAPACITY_STATUSES, reschedule_eligibility, slot_state
from moveline.validation import local_datetime, utc_iso, window_label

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
PRIORITY_BY_RANK = {0: "urgent", 1: "high", 2: "normal", 3: "low"}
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


def status_counts(conn) -> dict:
    """Reservations per status, every status present (zero when none)."""
    counts = dict.fromkeys(RESERVATION_STATUSES, 0)
    for row in conn.execute("SELECT status, COUNT(*) AS n FROM reservations GROUP BY status"):
        counts[row["status"]] = row["n"]
    return counts


def eligibility_counts(conn, settings: Settings) -> dict:
    """How many reservations Alex could reschedule right now, using the API's own rule."""
    counts = {"eligible": 0, "inside_cutoff": 0, "not_confirmed": 0}
    for r in list_reservations(conn, settings):
        e = r["eligibility"]
        if e["eligible"]:
            counts["eligible"] += 1
        elif e["reason_code"] == "change_window_closed":
            counts["inside_cutoff"] += 1
        else:
            counts["not_confirmed"] += 1
    return counts


def capacity_summary(board: dict) -> dict:
    """Per-day and total spot counts derived from a schedule() board.

    Every number is a sum over published windows: booked spots, spots still
    bookable (window 'available'), and unbooked spots that can't be booked
    (inside the cutoff, past, or inactive).
    """
    days = []
    totals = {"capacity": 0, "booked": 0, "open": 0, "closed": 0,
              "windows": 0, "full_windows": 0, "open_windows": 0}
    for row in board["rows"]:
        day = {"date": row["date"], "weekday": row["weekday"], "day_label": row["day_label"],
               "is_today": row["is_today"], "capacity": 0, "booked": 0, "open": 0, "closed": 0}
        for cell in row["cells"]:
            if cell is None:
                continue
            day["capacity"] += cell["capacity"]
            day["booked"] += cell["booked"]
            if cell["state"] == "available":
                day["open"] += cell["remaining"]
                totals["open_windows"] += 1
            else:
                day["closed"] += cell["remaining"]
            totals["windows"] += 1
            totals["full_windows"] += cell["state"] == "full"
        day["pct_booked"] = _pct(day["booked"], day["capacity"])
        for key in ("capacity", "booked", "open", "closed"):
            totals[key] += day[key]
        days.append(day)
    totals["pct_booked"] = _pct(totals["booked"], totals["capacity"])
    return {"days": days, "totals": totals}


def escalation_counts(conn) -> dict:
    row = conn.execute(
        f"""SELECT COUNT(*) AS total,
                   COALESCE(SUM(status IN ({_OPEN})), 0) AS open,
                   COALESCE(SUM(status = 'in_review'), 0) AS in_review,
                   COALESCE(SUM(status IN ('resolved', 'closed')), 0) AS resolved,
                   COALESCE(SUM(status IN ({_OPEN}) AND priority = 'urgent'), 0) AS urgent,
                   MIN(CASE WHEN status IN ({_OPEN}) THEN created_at END) AS oldest_open
            FROM escalations"""
    ).fetchone()
    return dict(row)


def activity_source_counts(conn) -> dict:
    counts = dict.fromkeys(SOURCES, 0)
    for row in conn.execute("SELECT actor, COUNT(*) AS n FROM activity_log GROUP BY actor"):
        if row["actor"] in counts:
            counts[row["actor"]] = row["n"]
    return counts


def upcoming_pickups(conn, settings: Settings, limit: int = 6) -> list[dict]:
    rows = conn.execute(
        f"""SELECT r.booking_id, r.status, r.service_type, c.first_name, c.last_name,
                   s.slot_date, s.start_time, s.end_time,
                   (SELECT COUNT(*) FROM escalations e WHERE e.reservation_id = r.id
                      AND e.status IN ({_OPEN})) AS open_escalations,
                   (SELECT MIN({_PRIORITY_ORDER}) FROM escalations e WHERE e.reservation_id = r.id
                      AND e.status IN ({_OPEN})) AS top_priority_rank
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
        "top_priority": (PRIORITY_BY_RANK.get(row["top_priority_rank"])
                         if "top_priority_rank" in keys else None),
        "starts_in": _relative(local_datetime(row["slot_date"], row["start_time"], settings.tz)
                               - settings.now()),
        "rev": row["updated_at"] if "updated_at" in keys else "",
    }


def list_reservations(conn, settings: Settings, q="", status="", eligibility="", escalation="", sort="booking"):
    order = "s.slot_date, s.start_time, r.booking_id" if sort == "pickup" else "r.booking_id"
    rows = conn.execute(
        f"""SELECT r.id, r.booking_id, r.status, r.service_type, r.updated_at,
                   c.first_name, c.last_name, s.slot_date, s.start_time, s.end_time,
                   (SELECT COUNT(*) FROM escalations e WHERE e.reservation_id = r.id
                      AND e.status IN ({_OPEN})) AS open_escalations,
                   (SELECT MIN({_PRIORITY_ORDER}) FROM escalations e WHERE e.reservation_id = r.id
                      AND e.status IN ({_OPEN})) AS top_priority_rank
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
                      AND e.status IN ({_OPEN})) AS open_escalations,
                   (SELECT MIN({_PRIORITY_ORDER}) FROM escalations e WHERE e.reservation_id = r.id
                      AND e.status IN ({_OPEN})) AS top_priority_rank
            FROM reservations r
            JOIN customers c ON c.id = r.customer_id
            JOIN pickup_slots s ON s.id = r.pickup_slot_id
            WHERE r.booking_id = ?""",
        (booking_id,),
    ).fetchone()
    if row is None:
        return None
    detail = _reservation_summary(row, settings)
    # Display only: the latest moment the cutoff rule (enforced in
    # reservations.reschedule_eligibility) still allows an automatic change.
    cutoff = local_datetime(row["slot_date"], row["start_time"], settings.tz) - timedelta(
        hours=settings.reschedule_cutoff_hours)
    detail.update(
        cutoff_label=f"{cutoff.strftime('%a, %b')} {cutoff.day}, {_clock(cutoff.strftime('%H:%M'))}",
        cutoff_in=_relative(cutoff - settings.now()),
        cutoff_passed=cutoff <= settings.now(),
        pickup_weekday=date.fromisoformat(row["slot_date"]).strftime("%a"),
        pickup_long_date=f"{date.fromisoformat(row['slot_date']).strftime('%A, %B')} {date.fromisoformat(row['slot_date']).day}",
        cutoff_hours=settings.reschedule_cutoff_hours,
        pickup_month=date.fromisoformat(row["slot_date"]).strftime("%b"),
        pickup_day=date.fromisoformat(row["slot_date"]).day,
        window_start=_clock(row["start_time"]),
        window_end=_clock(row["end_time"]),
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
    sql = f"""SELECT e.*, r.booking_id, r.status AS reservation_status, c.first_name, c.last_name,
                     s.slot_date, s.start_time, s.end_time
              FROM escalations e
              JOIN reservations r ON r.id = e.reservation_id
              JOIN customers c ON c.id = r.customer_id
              JOIN pickup_slots s ON s.id = r.pickup_slot_id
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
        "is_open": r["status"] in OPEN_STATUSES,
        # The booking as it stands now, so staff can check the summary against it.
        "reservation_status": r["reservation_status"],
        "pickup_date_label": _date_label(r["slot_date"]),
        "pickup_window": f"{_clock(r['start_time'])} to {_clock(r['end_time'])}",
        "pickup_starts_in": _relative(local_datetime(r["slot_date"], r["start_time"], settings.tz)
                                      - settings.now()),
        # Same rule the API enforces, evaluated on the reservation as it is now.
        "eligibility": reschedule_eligibility(
            {"status": r["reservation_status"], "slot_date": r["slot_date"], "start_time": r["start_time"]},
            settings.now(), settings),
        "rev": f"{r['id']}:{r['status']}:{r['updated_at']}:{r['reservation_status']}:{r['slot_date']}{r['start_time']}",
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
            slots[s["id"]] = {
                "short": f"{_date_label(s['slot_date'])}, {_clock(s['start_time'])}",
                "date": _date_label(s["slot_date"]),
                "window": f"{_clock(s['start_time'])} to {_clock(s['end_time'])}",
            }

    today = settings.now().astimezone(settings.tz).date()
    items = []
    for r, d in parsed:
        item = _describe(r, d, slots)
        local = to_local(r["occurred_at"], settings)
        offset = (today - local.date()).days
        item["day"] = local.date().isoformat()
        item["day_label"] = {0: "Today", 1: "Yesterday"}.get(offset, _date_label(local.date().isoformat()))
        item["time_label"] = _clock(local.strftime("%H:%M"))
        items.append(item)
    return items


def group_by_day(items: list[dict]) -> list[dict]:
    """[{day, day_label, events}] in the order given (newest first)."""
    groups: list[dict] = []
    for item in items:
        if not groups or groups[-1]["day"] != item["day"]:
            groups.append({"day": item["day"], "day_label": item["day_label"], "events": []})
        groups[-1]["events"].append(item)
    return groups


def _describe(row, details: dict, slots: dict) -> dict:
    action = row["action"]
    booking = row["booking_id"] or details.get("booking_id") or ""
    before = after = None
    if action == "reservation.rescheduled":
        before = slots.get(details.get("from_slot_id"))
        after = slots.get(details.get("to_slot_id"))
        title = f"{booking} rescheduled"
        body = (f"Moved from {before['short'] if before else 'an earlier window'} "
                f"to {after['short'] if after else 'a new window'}")
        kind = "reschedule"
    elif action == "escalation.created":
        ref = esc_reference(row["escalation_id"]) if row["escalation_id"] else "Escalation"
        title = f"{ref} recorded for {booking}"
        # Historical wording: the escalation may have been resolved since.
        body = (f"{REASON_LABELS.get(details.get('reason'), 'Escalation')}, "
                f"{details.get('priority', 'normal')} priority. Recorded for staff review.")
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
        "before": before,
        "after": after,
        "reason_label": REASON_LABELS.get(details.get("reason"), "") if kind == "escalation" else "",
        "priority": details.get("priority", "") if kind == "escalation" else "",
    }


# ----------------------------------------------------------------- helpers

def _relative(delta: timedelta) -> str:
    """'in 5 hours', 'in 3 days', '2 hours ago'. Whole units, rounded down."""
    seconds = int(delta.total_seconds())
    future, seconds = seconds >= 0, abs(seconds)
    if seconds < 3600:
        n, unit = max(seconds // 60, 1), "min"
    elif seconds < 2 * 86400:
        n, unit = seconds // 3600, "hour"
    else:
        n, unit = seconds // 86400, "day"
    label = f"{n} {unit}{'s' if n != 1 and unit != 'min' else ''}"
    return f"in {label}" if future else f"{label} ago"


def latest_activity_at(conn, action: str) -> str | None:
    return conn.execute("SELECT MAX(occurred_at) FROM activity_log WHERE action = ?", (action,)).fetchone()[0]


def collapse_seed_runs(events: list[dict], min_run: int = 3) -> list[dict]:
    """Fold runs of consecutive seed events into one expandable item.

    Every original event is kept inside the group, so nothing is hidden for good.
    """
    out: list[dict] = []
    run: list[dict] = []

    def flush():
        if len(run) >= min_run:
            out.append({"kind": "seed_group", "id": f"seed-{run[-1]['id']}-{run[0]['id']}",
                        "events": list(run), "time_label": run[0]["time_label"],
                        "occurred_at": run[0]["occurred_at"]})
        else:
            out.extend(run)
        run.clear()

    for e in events:
        if e["kind"] == "seed":
            run.append(e)
        else:
            flush()
            out.append(e)
    flush()
    return out


def _pct(part: int, whole: int) -> int:
    """Whole-number percentage for CSS width classes (pct-0 to pct-100)."""
    return round(100 * part / whole) if whole else 0


def _clock(hhmm: str) -> str:
    h, m = (int(x) for x in hhmm.split(":"))
    return f"{h % 12 or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"


def _date_label(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.strftime('%a, %b')} {d.day}"


def to_local(iso_utc: str, settings: Settings) -> datetime:
    return datetime.fromisoformat(iso_utc).astimezone(settings.tz)
