# MoveLine AI

A fictional moving and storage company's AI support system. A Bland AI V2 agent ("Alex") calls a Flask **integration API** to look up reservations, check pickup availability, reschedule pickups and record escalations. A separate **operations dashboard** shows staff the resulting records as they change.

> **Demo prototype with fictional data only.** No real customers, company records or deployments. Booking IDs alone are not sufficient identity verification. A production system would need a second verification factor. See [docs/DECISIONS.md](docs/DECISIONS.md).

| Service | Command | Address | Reachable from |
|---|---|---|---|
| Integration API | `python run_api.py` | http://127.0.0.1:5050/api/... | This Mac, plus ngrok while the tunnel runs |
| Operations dashboard | `python run_dashboard.py` | http://127.0.0.1:5051 | This Mac only, never tunneled |

Both services share the SQLite file `instance/moveline.db`.

- **API contract:** [docs/API.md](docs/API.md)
- **Diagrams:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **Decisions and limitations:** [docs/DECISIONS.md](docs/DECISIONS.md)
- **Bland tool setup:** [docs/BLAND_TOOLS.md](docs/BLAND_TOOLS.md)
- **Study guide (terms, troubleshooting, test log, restart steps):** [docs/STUDY_GUIDE.md](docs/STUDY_GUIDE.md)
- **Roadmap:** [PROJECT_PLAN.md](PROJECT_PLAN.md)

## Setup (once)

```bash
cd ~/Developer/moveline-ai
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                  # skip if .env already exists
python -c "import secrets; print(secrets.token_urlsafe(32))"   # paste into MOVELINE_API_TOKEN in .env
python manage.py init-db
python manage.py seed
```

| Command | What it does |
|---|---|
| `python manage.py init-db` | Creates tables if missing. Safe to rerun. |
| `python manage.py seed` | Adds fictional demo data. Never changes existing rows. |
| `python manage.py reset-dev-db --yes` | **Deletes** the database and rebuilds it with fresh, date-relative demo data. Stop both servers first. |

## Run both services

Use two Terminal tabs (`Cmd+T`). In each one, run:

```bash
cd ~/Developer/moveline-ai && source .venv/bin/activate
```

| Tab | Command | Expected output |
|---|---|---|
| 1 | `python run_api.py` | `waitress: Serving on http://127.0.0.1:5050` |
| 2 | `python run_dashboard.py` | `waitress: Serving on http://127.0.0.1:5051` |

Open http://127.0.0.1:5051 in your browser. Stop either service with `Ctrl+C`.

**If you see "address already in use",** a copy is still running. `lsof -i :5050` (or `:5051`) shows its process ID. Stop it with `kill <PID>`.

**After editing templates,** restart the dashboard. Templates are cached because debug mode is never enabled.

## Dashboard

| Page | Route | What it shows |
|---|---|---|
| Overview | `/` | Key figures, a 7-day load board, open escalations (urgent first), next confirmed pickups, recent non-seed changes |
| Reservations | `/reservations` | Search (booking ID or name) and filters (status, rescheduling, open escalation, sort). Selecting a row opens a detail panel with escalations and history. Filters and the selection live in the URL, e.g. `/reservations?q=ml-1001&selected=ML-1001`. |
| Reservation page | `/reservations/ML-1001` | The same detail as a standalone page |
| Pickup schedule | `/schedule?start=YYYY-MM-DD` | A 14-day load board. Each bay is one spot: filled means booked. Hatched means full; dashed means inside the 24h cutoff or past. |
| Escalations | `/escalations?status=open\|resolved\|all&priority=urgent` | Escalation records, urgent first, with source |
| Activity log | `/activity?source=integration_api\|seed\|dashboard` | Every `activity_log` row with a readable summary |

### Metric definitions (Overview)

| Metric | Definition |
|---|---|
| Reservations | Every reservation row, any status |
| Upcoming pickups | `status = confirmed` and the pickup window starts after now (business time) |
| Open escalations | Escalations with status `open` or `in_review` |
| Urgent | Open escalations with priority `urgent` |
| Reschedules | `reservation.rescheduled` activity in the last 7 days, from any source |

### How refresh works

- Every 15 seconds, while the tab is visible and **Auto-refresh** is checked, the page refetches its own URL.
- It then swaps only the content regions. The search box, filters, scroll position and selected reservation stay as they are.
- Changed or new rows get a brief teal highlight.
- **Refresh** does the same thing immediately.
- If a refresh fails, the header says so and shows when the data was last loaded.
- Everything shown comes from the server. Nothing is simulated in the browser.

## Demo: watch an API change land in the dashboard

With both services running and the dashboard open on `/reservations?q=ML-1001&selected=ML-1001`, run this in a third tab:

```bash
cd ~/Developer/moveline-ai
set -a; source .env; set +a                  # loads the token without printing it
H="X-Moveline-Token: $MOVELINE_API_TOKEN"
D=$(date -v+6d +%Y-%m-%d)                     # a date 6 days out (macOS date syntax)

curl -s -H "$H" -H "Content-Type: application/json" \
  -d "{\"date\":\"$D\",\"start_time\":\"15:00\"}" \
  http://127.0.0.1:5050/api/reservations/ML-1001/reschedule | python -m json.tool

curl -s -H "$H" -H "Content-Type: application/json" \
  -d '{"booking_id":"ML-1003","reason":"urgent_departure","priority":"urgent","summary":"Flight leaves in two days; needs an earlier pickup than any open window."}' \
  http://127.0.0.1:5050/api/escalations | python -m json.tool
```

Within 15 seconds:
- ML-1001 shows its new pickup window, with a "rescheduled" entry from **Integration API** in its history.
- The Overview shows 1 urgent escalation.
- ESC-00002 tops the Escalations page.

Afterwards, stop both servers and run `python manage.py reset-dev-db --yes` to restore the clean demo state.

## Tests

```bash
python -m pytest            # expected: 87 passed
python -m pytest -v         # list each test
```

Tests use temporary databases and a frozen clock. They never touch `instance/moveline.db`.

## Configuration (`.env`)

| Variable | Default | Purpose |
|---|---|---|
| `MOVELINE_API_TOKEN` | none (required, at least 32 characters) | Shared secret for the `X-Moveline-Token` header. Used only by the API process. |
| `MOVELINE_DATABASE_PATH` | `instance/moveline.db` | SQLite file shared by both services |
| `MOVELINE_TIMEZONE` | `America/New_York` | Business timezone for slot dates and times |
| `MOVELINE_RESCHEDULE_CUTOFF_HOURS` | `24` | Minimum notice for changes |
| `MOVELINE_API_HOST` / `_PORT` | `127.0.0.1` / `5050` | API bind address |
| `MOVELINE_DASHBOARD_HOST` / `_PORT` | `127.0.0.1` / `5051` | Dashboard bind address. The launcher refuses non-loopback hosts. |
