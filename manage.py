"""Database management commands.

    python manage.py init-db                 create tables (safe to rerun)
    python manage.py seed                    add fictional demo data (non-destructive)
    python manage.py reset-dev-db --yes      DELETE the database and rebuild it with demo data
    python manage.py demo-status             read-only: what each booking can demo right now
"""

import argparse
import sys
from datetime import timedelta

from moveline import db
from moveline.config import load_settings
from moveline.seed import seed


def demo_status(settings, out=print) -> int:
    """Read-only snapshot for planning a live demo: eligibility, cutoffs and open escalations.

    Uses the dashboard's read-only queries, which apply the API's own
    reschedule_eligibility() rule, so this agrees with what Alex will be told.
    """
    from moveline.dashboard import queries
    from moveline.validation import local_datetime

    path = settings.database_path
    if not path.exists():
        out(f"Database not found at {path}.")
        return 1
    conn = db.connect(path, readonly=True)
    try:
        now = settings.now().astimezone(settings.tz)
        out(f"Now: {now.strftime('%a %b %d, %I:%M %p')} ({settings.timezone_name}), cutoff {settings.reschedule_cutoff_hours}h")
        out(f"{'Booking':8} {'Status':10} {'Pickup':24} {'Reschedule':31} Open escalation")
        open_refs = {}
        for e in queries.list_escalations(conn, settings, status="open"):
            open_refs.setdefault(e["booking_id"], []).append(f"{e['reference']} ({e['priority']})")
        for r in queries.list_reservations(conn, settings):
            row = conn.execute(
                "SELECT s.slot_date, s.start_time FROM reservations r JOIN pickup_slots s ON s.id = r.pickup_slot_id "
                "WHERE r.booking_id = ?", (r["booking_id"],)).fetchone()
            cutoff = local_datetime(row["slot_date"], row["start_time"], settings.tz) - timedelta(hours=settings.reschedule_cutoff_hours)
            if r["eligibility"]["eligible"]:
                elig = f"yes, until {cutoff.strftime('%a %I:%M %p')}"
            else:
                elig = f"no ({r['eligibility']['reason_code']})"
            out(f"{r['booking_id']:8} {r['status']:10} {r['date_label'] + ' ' + r['window'].split(' to ')[0]:24} {elig:31} "
                f"{', '.join(open_refs.get(r['booking_id'], [])) or '-'}")
    finally:
        conn.close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="MoveLine AI database commands")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db", help="Create tables and indexes if missing")
    sub.add_parser("seed", help="Insert fictional demo data without touching existing rows")
    reset = sub.add_parser("reset-dev-db", help="Delete and rebuild the development database")
    reset.add_argument("--yes", action="store_true", help="Confirm deleting all data in the database file")
    sub.add_parser("demo-status", help="Read-only: rescheduling eligibility and open escalations per booking")
    args = parser.parse_args()

    settings = load_settings()
    path = settings.database_path

    if args.command == "demo-status":
        return demo_status(settings)

    if args.command == "reset-dev-db":
        if not args.yes:
            print(f"This deletes every record in {path}. Rerun with --yes to confirm.")
            return 1
        for suffix in ("", "-wal", "-shm"):
            path.with_name(path.name + suffix).unlink(missing_ok=True)
        print(f"Deleted {path}")

    if args.command in ("init-db", "reset-dev-db"):
        db.init_db(path)
        print(f"Schema ready at {path}")

    if args.command in ("seed", "reset-dev-db"):
        if not path.exists():
            print("Database not found. Run: python manage.py init-db")
            return 1
        db.init_db(path)  # make sure the schema is current before inserting
        conn = db.connect(path)
        try:
            counts = seed(conn, settings)
        finally:
            conn.close()
        added = ", ".join(f"{n} {name}" for name, n in counts.items())
        print(f"Seed complete ({settings.timezone_name}). Added: {added}.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
