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

### Phase 2: operations dashboard (done)

- [x] A separate `create_dashboard_app()` and `run_dashboard.py` on 127.0.0.1:5051 (refuses non-loopback hosts)
- [x] Read-only database connections; token removed from dashboard settings; strict CSP; no CDNs
- [x] Pages: Overview (metrics, 7-day load board, attention queue, recent changes), Reservations (search, filters, detail panel with history), Pickup schedule (14-day load board), Escalations, Activity log
- [x] Auto-refresh every 15 seconds that keeps filters and selection; manual refresh; highlights changed rows; visible error state
- [x] 39 dashboard tests (87 total); real two-service smoke test; headless Chrome screenshots at 1440px and 1024px

### Phase 3: Bland integration

- Verify the Bland V2 webhook tool format in their docs: path parameters, headers, and how non-2xx responses reach the agent.
- Start ngrok against port 5050 only.
- Configure the four tools in Bland with the token header.
- Update Alex's prompt: when to call each tool, how to read `reason_code`, and the escalation wording.
- Scripted conversation tests: happy-path reschedule, full slot, change window closed, urgent departure escalation, duplicate escalation.

### Phase 4: polish and interview prep

- Walk through the code and data flow. Rehearse the decisions and limitations in `docs/DECISIONS.md`.
- Optional: accept times like "1 PM", add rate limiting, add a demo reset script.
- **Dashboard visual refinement** (after the Bland integration works end to end). Kerem's design references are **Linear, Stripe and Vercel**. The goal is a distinctive, premium, modern SaaS aesthetic with MoveLine's own identity, not a copy of those products. Keep all existing functionality, routes, the `data-live`/`data-key` refresh contract, accessibility and test coverage. Not started.
