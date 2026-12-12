# MoveLine AI: project instructions for Claude Code

Fictional moving and storage support system: a Bland AI V2 agent ("Alex") calls a Flask integration API backed by SQLite. An operations dashboard (Phase 2) reads the same database. All data is fictional. This is a demo prototype, not a production deployment.

## Stack and constraints
- Python 3.11, Flask, sqlite3 (stdlib), waitress, python-dotenv, pytest. Dashboard: Jinja2, HTML, CSS, vanilla JS.
- No Node.js, React, Docker, ORMs or paid services. Ask before adding a dependency.
- Use only the virtual environment at `.venv/`. Never install globally or use sudo.

## Layout
- `moveline/`: shared package (config, db, schema.sql, validation, reservations, escalations, seed)
- `moveline/api/`: integration API app factory. Registers `/api/*` routes only.
- `moveline/dashboard/`: Phase 2. A separate app factory, run by its own `run_dashboard.py` on 127.0.0.1. It must never be registered on the API app.
- `manage.py`: init-db / seed / reset-dev-db. `run_api.py`: starts the API under waitress.
- `docs/`: API.md (contract), ARCHITECTURE.md (diagrams), DECISIONS.md (decisions and limitations)

## Rules
- Business rules live in `moveline/reservations.py` and `moveline/escalations.py`, never in route handlers or the agent prompt.
- Every write goes through `db.write_transaction()` (BEGIN IMMEDIATE), re-checks state inside the transaction and writes an `activity_log` row in the same transaction.
- Use parameterized SQL only. Expected failures raise `ServiceError(code, message, status)`. Error codes are a contract with Bland, so do not rename them casually.
- Never print, log or commit secrets. `.env` is gitignored. Log method, path and status only (no headers or bodies).
- Don't start ngrok, modify the Bland agent, commit or push without explicit approval.

## Commands (from project root)
```
source .venv/bin/activate
python manage.py init-db && python manage.py seed
python run_api.py            # http://127.0.0.1:5050
python -m pytest             # uses temporary databases, never instance/
```
