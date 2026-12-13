# MoveLine AI: project instructions for Claude Code

Fictional moving and storage support system: a Bland AI V2 agent ("Alex") calls a Flask integration API backed by SQLite. A separate operations dashboard reads the same database. All data is fictional. This is a demo prototype, not a production deployment.

## Stack and constraints
- Python 3.11, Flask, sqlite3 (stdlib), waitress, python-dotenv, pytest. Dashboard: Jinja2, plain CSS, vanilla JS, inline SVG icons.
- No Node.js, React, build tools, CDNs, Docker, ORMs or paid services. Ask before adding a dependency.
- Use only the virtual environment at `.venv/`. Never install globally or use sudo.

## Layout
- `moveline/`: shared package (config, db, schema.sql, validation, reservations, escalations, seed)
- `moveline/api/`: integration API factory. Registers `/api/*` only. Run by `run_api.py` on 127.0.0.1:5050.
- `moveline/dashboard/`: dashboard factory, `queries.py` (read-only), `routes.py`, `templates/`, `static/`. Run by `run_dashboard.py` on 127.0.0.1:5051.
- `manage.py`: init-db / seed / reset-dev-db.
- `docs/`: API.md, ARCHITECTURE.md, DECISIONS.md, BLAND_TOOLS.md (tool config + live results), STUDY_GUIDE.md (terms, troubleshooting, test log, restart steps)

## Rules
- Business rules live in `moveline/reservations.py` and `moveline/escalations.py`. The dashboard reuses `reschedule_eligibility()` and `slot_state()` and never re-implements them.
- Every write goes through `db.write_transaction()` (BEGIN IMMEDIATE), re-checks state inside the transaction and writes an `activity_log` row in the same transaction.
- The dashboard is read-only (`db.connect(readonly=True)`). Its factory sets `api_token=None`, and the API token must never reach templates, JS or browser storage.
- Never register dashboard routes on the API app, or API routes on the dashboard app. Tests enforce both.
- Dashboard JS loads from `static/` only (CSP blocks inline scripts and styles). Keep the `data-live` / `data-key` / `data-rev` contract when editing templates.
- Use parameterized SQL only. Error codes are a contract with Bland, so do not rename them casually.
- Never print, log or commit secrets. Don't start ngrok, modify the Bland agent, commit or push without explicit approval.
- Stop both servers before `reset-dev-db`.

## Commands (from project root)
```
source .venv/bin/activate
python -m pytest                 # 87 tests, temporary databases only
python run_api.py                # 127.0.0.1:5050
python run_dashboard.py          # 127.0.0.1:5051 (restart after template edits)
python manage.py reset-dev-db --yes
```
