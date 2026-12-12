"""Database management commands.

    python manage.py init-db                 create tables (safe to rerun)
    python manage.py seed                    add fictional demo data (non-destructive)
    python manage.py reset-dev-db --yes      DELETE the database and rebuild it with demo data
"""

import argparse
import sys

from moveline import db
from moveline.config import load_settings
from moveline.seed import seed


def main() -> int:
    parser = argparse.ArgumentParser(description="MoveLine AI database commands")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db", help="Create tables and indexes if missing")
    sub.add_parser("seed", help="Insert fictional demo data without touching existing rows")
    reset = sub.add_parser("reset-dev-db", help="Delete and rebuild the development database")
    reset.add_argument("--yes", action="store_true", help="Confirm deleting all data in the database file")
    args = parser.parse_args()

    settings = load_settings()
    path = settings.database_path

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
