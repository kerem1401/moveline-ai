# Project plan

## Goal

An end-to-end demo:
1. A customer talks to Alex (Bland AI V2).
2. Alex calls authenticated tools on our backend.
3. The backend reads and changes persistent records.
4. Operations staff see those changes in a dashboard.

## Scope (initial release)

**In scope:** `lookup_reservation`, `check_availability`, `reschedule_reservation`, `create_escalation`, and an operations dashboard.

**Out of scope:** new bookings, cancellations, payments, real dispatch, notifications and customer accounts.

## Phases

### Phase 1: backend and database (done)

- [x] Project foundation, virtual environment, configuration, `.gitignore`
- [x] SQLite schema, constraints and indexes; date-relative, non-destructive seed (ML-1001 to ML-1010)
- [x] Integration API with five endpoints, token auth and JSON errors
- [x] Atomic reschedule with capacity recheck; idempotent repeats; duplicate escalation handling; activity log
- [x] 48 pytest tests, including a concurrency test for the last spot
- [x] API, architecture and decision docs

### Phase 2: operations dashboard (next)

- `moveline/dashboard/`: a separate `create_dashboard_app()` with Jinja2 templates, CSS and vanilla JS
- `run_dashboard.py`: binds to 127.0.0.1:5051 only. It never goes through ngrok.
- Views:
  - Escalation queue (sorted by priority and age, with a status update)
  - Reservations by date
  - Slot capacity
  - Activity feed
- Dashboard writes reuse the service layer and write to `activity_log` with `actor = "dashboard"`.
- Tests: rendering, status transitions, and a check that the dashboard and API stay separate.

### Phase 3: Bland integration

- Verify the Bland V2 webhook tool format in their docs: path parameters, headers, and how non-2xx responses reach the agent.
- Start ngrok against port 5050 only.
- Configure the four tools in Bland with the token header.
- Update Alex's prompt: when to call each tool, how to read `reason_code`, and the escalation wording.
- Scripted conversation tests: happy-path reschedule, full slot, change window closed, urgent departure escalation, duplicate escalation.

### Phase 4: polish and interview prep

- Walk through the code and data flow. Rehearse the decisions and limitations in `docs/DECISIONS.md`.
- Optional: accept times like "1 PM", add rate limiting, add a demo reset script.
