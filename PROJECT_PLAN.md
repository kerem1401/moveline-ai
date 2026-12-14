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

### Phase 3: Bland integration (done; external testing in progress)

Evidence labels: **[Verified]** checked by Claude in tests, the database or public HTTP checks. **[Reported]** a manual test you ran in Bland or by phone; the repository holds no transcript or recording of it.

Done on 2026-12-12:
- [x] Read the Bland V2 webhook tool docs and wrote the four tool configurations in [docs/BLAND_TOOLS.md](docs/BLAND_TOOLS.md).
- [x] [Verified] ngrok 3.39.14 with the static domain `YOUR-STATIC-DOMAIN.ngrok-free.dev`, forwarding to port 5050 only. Five public checks passed (health, unauthenticated rejection, authenticated lookup, dashboard isolation, no token in responses).
- [x] Created the Bland static secret `moveline_api_token`.
- [x] [Reported] `lookup_reservation` builder test with `ML-1001`: HTTP 200 in 450 ms, data under `$.data.rest_api_get_data`.

Done on 2026-12-13:
- [x] [Reported] Agent "Alex" configured for MoveLine customer support, with an indexed company knowledge base and a working Search sources tool.
- [x] [Reported] All four webhook tools configured and attached: `lookup_reservation`, `check_availability`, `reschedule_reservation`, `create_escalation`.
- [x] [Reported] Live lookups, invalid booking handling, availability with full windows left out, a reschedule after explicit customer confirmation, 24-hour cutoff handling, urgent escalations and duplicate escalation prevention, in Bland development chat tests with live tools.
- [x] [Verified in the database] Writes arrived through the integration API: two reschedules of ML-1001 and three urgent `urgent_departure` escalations (ESC-00002 for ML-1003, ESC-00003 for ML-1001, ESC-00004 for ML-1008). All appear in the dashboard and the activity log. (The API records "Integration API" as the source. It can't tell Bland apart from another authenticated client.)
- [x] [Reported] A free inbound Bland phone number provisioned. A callback test and a direct inbound phone call both succeeded.
- [x] [Reported] An external tester called the agent. Testing concluded on 2026-12-13.

Still to do:
- [ ] Validate escalation wording over more calls. Alex has sometimes implied staff were notified or aware. Prompt changes improved this, but it isn't proven reliable (see [DECISIONS.md](docs/DECISIONS.md#limitations-and-known-gaps)).
- [ ] Review agent-written escalation summaries. ESC-00003 misstates ML-1001's current pickup window.
- [ ] Rotate `MOVELINE_API_TOKEN` in `.env` and in the Bland secret after testing ends.
- [ ] Before a demo: stop both servers and run `reset-dev-db --yes` (this deletes the test records above).

### Phase 4: polish and interview prep

- Walk through the code and data flow. Rehearse the decisions and limitations in `docs/DECISIONS.md`.
- Optional: accept times like "1 PM", add rate limiting, add a demo reset script.
- **Dashboard redesign** (implemented 2026-12-13, uncommitted, not yet activated). Kerem's design references are **Linear, Stripe and Vercel**. The goal is a distinctive, premium, modern SaaS look with MoveLine's own identity, not a copy of those products.
  - [x] A new visual system in `static/moveline.css` and `static/moveline.js`. The old `dashboard.css` and `dashboard.js` stay until activation, so the running dashboard is unaffected.
  - [x] Overview: four stat tiles, a 14-day capacity chart (server-rendered SVG) with a table view, a status mix, rescheduling counts, a review queue, recent changes with before and after windows, and next pickups.
  - [x] Reservations: a status segmented control with counts, a `/` search shortcut, and a detail panel with the cutoff deadline and a history timeline.
  - [x] Schedule: range totals, per-day load meters and the bay board. Escalations: a review queue with counts and age, with the booking on file shown beside each summary. Activity: grouped by day, with icons and before and after changes.
  - [x] 19 new tests (106 total), including a check that no page relies on inline styles or scripts. Headless Chrome screenshots at 1440, 1024 and 500px against a snapshot copy.
  - [x] Activated by Kerem on 2026-12-13 (reported). External testing concluded. Not yet committed.
- **Dashboard refinement, v3** (implemented and activated 2026-12-13, approved as the final design, uncommitted). Same direction, polished page by page.
  - [x] Assets in `static/v3/` behind `ASSET_VERSION`, so the running v2 dashboard is unaffected.
  - [x] Navy sidebar with a bay logo, and one design system for badges, chips, cards, tables and focus states.
  - [x] AI-generated summaries shown as labeled claims, separate from the live booking on file (date, window, status, rescheduling eligibility).
  - [x] Overview reordered with the queue first, a shorter chart with a booked-value row and keyboard navigation, and escalation chips in the pickups table.
  - [x] Reservations: priority chips, a stacked status cell, and a detail panel that scrolls on its own under a pinned header.
  - [x] Schedule: sticky window header and date column, four distinct slot states, booking ID chips, "Back to today".
  - [x] Activity: time column, colored rules for real changes, seed rows grouped with every ID kept.
  - [x] 13 new tests (119 total). Screenshots at 1440, 1100 and 500px.
  - [x] Reviewed and activated by Kerem.
  - [x] Unused v1 and v2 assets retired from the repository.
- **Project completion** (2026-12-13)
  - [x] README rewritten as a project overview with screenshots (`docs/screenshots/`), setup, tests and production limitations.
  - [x] [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) for the current database and Monday's cutoff times, plus a read-only `python manage.py demo-status`.
  - [x] [docs/CREDENTIAL_ROTATION.md](docs/CREDENTIAL_ROTATION.md) prepared. Not yet executed.
  - [x] Secret scan of tree, staging and history: clean. `.gitignore` extended to logs and backups.
  - [ ] Commit (with approval).
  - [ ] Rotate the API token together (procedure above).
  - [ ] After the interview: stop servers, `reset-dev-db --yes` if a clean state is wanted.
  - Not planned: a dark theme, a login, or write actions in the dashboard.
