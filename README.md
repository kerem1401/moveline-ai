# MoveLine AI

A fictional moving and storage company's AI support backend. A Bland AI V2 agent ("Alex") calls this Flask integration API to look up reservations, check pickup availability, reschedule pickups and record escalations for operations staff.

> **Demo prototype with fictional data only.** No real customers, company records or deployments. Booking IDs alone are not sufficient identity verification. A production system would need a second verification factor. See [docs/DECISIONS.md](docs/DECISIONS.md).

- **API contract:** [docs/API.md](docs/API.md)
- **Diagrams:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **Roadmap:** [PROJECT_PLAN.md](PROJECT_PLAN.md)

## Setup (macOS, from the project folder)

```bash
cd ~/Developer/moveline-ai
python3 -m venv .venv                 # only once
source .venv/bin/activate             # every new terminal; prompt shows (.venv)
pip install -r requirements.txt
cp .env.example .env                  # only if .env does not exist yet
python -c "import secrets; print(secrets.token_urlsafe(32))"   # paste into MOVELINE_API_TOKEN in .env
python manage.py init-db
python manage.py seed
```

| Command | What it does |
|---|---|
| `python manage.py init-db` | Creates tables if missing. Safe to rerun. |
| `python manage.py seed` | Adds fictional demo data. Never changes existing rows. |
| `python manage.py reset-dev-db --yes` | **Deletes** `instance/moveline.db` and rebuilds it with fresh, date-relative demo data. Use before a demo. |

## Run the integration API

```bash
source .venv/bin/activate
python run_api.py
# INFO waitress: Serving on http://127.0.0.1:5050
```

Stop it with `Ctrl+C`. If you see "address already in use", another copy is running. Find it with `lsof -i :5050`.

## Run the tests

```bash
python -m pytest            # expected: 48 passed
python -m pytest -v         # list each test
```

Tests use temporary databases and a frozen clock. They never touch `instance/moveline.db`.

## Manual testing with curl

In a second terminal tab:

```bash
cd ~/Developer/moveline-ai
set -a; source .env; set +a          # loads MOVELINE_API_TOKEN into this shell without printing it
H="X-Moveline-Token: $MOVELINE_API_TOKEN"

curl -s http://127.0.0.1:5050/api/health
curl -s -H "$H" http://127.0.0.1:5050/api/reservations/ML-1001
curl -s -H "$H" "http://127.0.0.1:5050/api/availability?date=YYYY-MM-DD"
curl -s -H "$H" -H "Content-Type: application/json" \
     -d '{"date":"YYYY-MM-DD","start_time":"15:00"}' \
     http://127.0.0.1:5050/api/reservations/ML-1001/reschedule
curl -s -H "$H" -H "Content-Type: application/json" \
     -d '{"booking_id":"ML-1003","reason":"urgent_departure","priority":"urgent","summary":"Flight leaves soon; needs earlier pickup."}' \
     http://127.0.0.1:5050/api/escalations
```

Replace `YYYY-MM-DD` with a date a few days ahead. Add `| python -m json.tool` to any command to pretty-print the response.

## Configuration (`.env`)

| Variable | Default | Purpose |
|---|---|---|
| `MOVELINE_API_TOKEN` | none (required, at least 32 characters) | Shared secret for the `X-Moveline-Token` header |
| `MOVELINE_DATABASE_PATH` | `instance/moveline.db` | SQLite file shared by the API and the dashboard |
| `MOVELINE_TIMEZONE` | `America/New_York` | Business timezone for slot dates and times |
| `MOVELINE_RESCHEDULE_CUTOFF_HOURS` | `24` | Minimum notice for changes |
| `MOVELINE_API_HOST` / `MOVELINE_API_PORT` | `127.0.0.1` / `5050` | Local bind address. Port 5000 is avoided because macOS AirPlay uses it. |
