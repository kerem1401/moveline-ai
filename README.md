# MoveLine AI

An AI voice and chat agent for a fictional moving and storage company, connected to a real backend and an operations dashboard.

A Bland AI V2 agent named Alex answers customers. It looks up reservations, checks pickup availability, reschedules pickups within the company's rules, and records escalations when a request needs a person. Every change goes through a Flask integration API that owns the business rules. A separate, read-only operations dashboard shows staff what changed, what needs review, and how full the schedule is.

> **Proof of concept with fictional data.** MoveLine is not a real company, and every name, phone number and email is made up (555 numbers, `example.com`). It runs on one laptop and has not been deployed or used by real customers. See [Production limitations](#production-limitations).

![Overview: review queue, recent changes, capacity and next pickups](docs/screenshots/overview.png)

## The problem

Moving and storage companies get the same handful of calls at peak season: "When is my pickup?", "Can I move it?", "My flight changed and I need it earlier." Most of those are routine. The rest are urgent and need a person. Two things go wrong when an AI agent handles them:

1. **The agent invents answers.** It promises a window that is full, or a change the company's 24-hour rule doesn't allow.
2. **Staff can't see what the agent did.** Changes and handoffs live inside call transcripts instead of in the system staff already use.

MoveLine keeps the agent conversational but takes the decisions away from it. Alex calls tools, and the backend decides. Staff see every write, every escalation, and the agent's summary next to the booking it describes.

## What it does

**Agent (Bland AI V2, configured in Bland's builder)**
- Answers policy questions from a Bland knowledge base through the Search sources tool.
- Calls four webhook tools for anything about a booking: `lookup_reservation`, `check_availability`, `reschedule_reservation` and `create_escalation`.
- Works over chat and over a phone number (inbound and callback calls were tested by hand).

**Integration API (Flask, port 5050)**
- Enforces the rules: only confirmed reservations can move, at least 24 hours before pickup, into a window with space.
- Returns stable error codes (`slot_full`, `change_window_closed`, `reservation_not_found`, and others) so the agent can branch on them instead of guessing.
- Makes every write safe under concurrency: one transaction that takes the write lock, re-checks state, and records an audit row.
- Prevents duplicate open escalations at the database level.

**Operations dashboard (Flask, port 5051, read-only, local only)**

| Page | What staff use it for |
|---|---|
| Overview | What needs review first, recent API changes with before and after windows, 14-day capacity, reservations by status, and the next confirmed pickups |
| Reservations | Search and filter every booking. A detail panel shows the pickup, the rescheduling deadline, escalations and history. |
| Pickup schedule | A board of every pickup window drawn as truck bays: open, full, inside the cutoff, or past. Booking IDs link to their reservation. |
| Escalations | The review queue. Each item puts the **AI-generated summary** next to the **booking on file**, so staff can catch a summary that's wrong. |
| Activity log | Every recorded change by day, with its source (Integration API or demo seed) |

The dashboard refreshes itself every 15 seconds, so a change Alex makes on a call shows up while you watch.

## Screenshots

| | |
|---|---|
| ![Reservations with the detail panel open](docs/screenshots/reservations.png) | ![Pickup schedule board](docs/screenshots/schedule.png) |
| **Reservations.** Detail panel with the pickup, cutoff deadline, escalations and history | **Pickup schedule.** Each bay is one booking spot. |
| ![Escalations review queue](docs/screenshots/escalations.png) | ![Activity log](docs/screenshots/activity.png) |
| **Escalations.** The agent's summary is labeled and shown beside the live booking. | **Activity log.** API writes and seed data are labeled separately. |

The narrow layout is in [docs/screenshots/mobile-escalations.png](docs/screenshots/mobile-escalations.png).

## Architecture

```mermaid
flowchart LR
    C[Customer] -->|phone or chat| A[Bland AI agent: Alex]
    A -->|Search sources| KB[(Knowledge base<br/>policies)]
    A -->|HTTPS + X-Moveline-Token| N[ngrok tunnel]
    N --> API[Integration API<br/>127.0.0.1:5050<br/>/api/* only]
    API --> S[Business rules<br/>reservations.py, escalations.py]
    S --> DB[(SQLite, WAL)]
    O[Operations staff] -->|localhost only| D[Dashboard<br/>127.0.0.1:5051<br/>read-only]
    D --> S
```

- **Two apps, one rule set.** The API and the dashboard are separate Flask apps with separate ports. They share the database and the service layer, so the dashboard's "can reschedule" label uses the same function the API uses to allow or refuse a change.
- **Only the API is exposed.** ngrok forwards to port 5050 only. The dashboard binds to 127.0.0.1, opens SQLite read-only, and never receives the API token.
- **The backend is the authority.** The knowledge base can describe the 24-hour rule, but only the API enforces it.

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (diagrams and request flows), [docs/API.md](docs/API.md) (contract), [docs/BLAND_TOOLS.md](docs/BLAND_TOOLS.md) (tool configuration), [docs/DECISIONS.md](docs/DECISIONS.md) (decisions and limitations).

## Technology

| Layer | Choice | Why |
|---|---|---|
| Agent | Bland AI V2: webhook tools, knowledge base, Search sources, phone number | The platform being evaluated |
| Backend | Python 3.11, Flask 3, waitress | Small, explicit, and a production WSGI server instead of the dev server |
| Database | SQLite (stdlib `sqlite3`), WAL mode, parameterized SQL | No server to run. WAL lets the dashboard read while the API writes. |
| Dashboard | Jinja templates, plain CSS, vanilla JavaScript, server-rendered SVG charts | No build step, no CDN, and a strict Content Security Policy |
| Tunnel | ngrok static domain | A stable public HTTPS URL to a laptop |
| Tests | pytest | Temporary databases and a frozen clock |

Runtime dependencies: Flask, python-dotenv and waitress ([requirements.txt](requirements.txt)).

## Setup

Requires Python 3.11 on macOS or Linux.

```bash
cd ~/Developer/moveline-ai
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"   # paste into MOVELINE_API_TOKEN in .env
python manage.py init-db
python manage.py seed
```

Run each service in its own Terminal tab, after `source .venv/bin/activate`:

| Tab | Command | Expected output |
|---|---|---|
| 1 | `python run_api.py` | `Serving on http://127.0.0.1:5050` |
| 2 | `python run_dashboard.py` | `Serving on http://127.0.0.1:5051` |

Open http://127.0.0.1:5051. Stop a service with `Ctrl+C`. If you see "address already in use", `lsof -i :5050` shows the process ID of the copy that's still running.

Connecting Bland (the tunnel, the secret and the four tools) is covered step by step in [docs/BLAND_TOOLS.md](docs/BLAND_TOOLS.md).

| Command | What it does |
|---|---|
| `python manage.py init-db` | Creates tables if missing. Safe to rerun. |
| `python manage.py seed` | Adds fictional demo data. Never changes existing rows. |
| `python manage.py demo-status` | Read-only. Shows which bookings can be rescheduled right now, until when, and which have open escalations. |
| `python manage.py reset-dev-db --yes` | **Deletes** the database and rebuilds it with fresh, date-relative demo data. Stop both servers first. |

### Configuration (`.env`)

| Variable | Default | Purpose |
|---|---|---|
| `MOVELINE_API_TOKEN` | none (required, at least 32 characters) | Shared secret for the `X-Moveline-Token` header. Read only by the API process. |
| `MOVELINE_DATABASE_PATH` | `instance/moveline.db` | SQLite file shared by both services |
| `MOVELINE_TIMEZONE` | `America/New_York` | Business timezone for pickup dates and times |
| `MOVELINE_RESCHEDULE_CUTOFF_HOURS` | `24` | Minimum notice for a change |
| `MOVELINE_API_HOST` / `_PORT` | `127.0.0.1` / `5050` | API bind address |
| `MOVELINE_DASHBOARD_HOST` / `_PORT` | `127.0.0.1` / `5051` | Dashboard bind address. The launcher refuses non-loopback hosts. |

## Testing

```bash
python -m pytest            # expected: 120 passed
```

The suite covers:
- **Business rules:** the cutoff, capacity, idempotent reschedules and duplicate escalations, including a race between concurrent writers.
- **Auth and isolation:** authentication, and that neither app registers the other's routes.
- **Dashboard safety:** read-only database access, the API token never appearing in a dashboard response, and pages working under the Content Security Policy.
- **Dashboard accuracy:** figures agree with the API's own rules.

Tests use temporary databases and never touch `instance/moveline.db`.

What was tested by hand, and what wasn't, is recorded in the test log in [docs/STUDY_GUIDE.md](docs/STUDY_GUIDE.md#test-results-log). A walkthrough for a live demo is in [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).

### Dashboard figures

Every number on the dashboard is a count or sum over stored rows. Nothing counts calls, conversations or agent activity, because the database doesn't record them.

| Figure | Definition |
|---|---|
| Awaiting review | Escalations with status `open` or `in_review`. "Urgent" is the subset with priority `urgent`. |
| Upcoming pickups | Confirmed reservations whose window starts after now (business time) |
| Booked, next 7 days | Spots held by confirmed, on-hold or completed reservations, out of all published capacity for today and the next 6 days |
| Reschedules, 7 days | `reservation.rescheduled` activity rows in the last 7 days |
| Capacity chart | Per day: booked spots, bookable spots, and unbooked spots closed to changes (inside the cutoff or past) |
| Automatic rescheduling right now | The API's eligibility rule applied to every reservation |

## Production limitations

This is a working proof of concept, not a product. Before real customers used it, these would need to change:

- **Identity.** A booking ID is the only thing a caller provides. Anyone who knows `ML-1001` can view and move it. Production needs a second factor, such as a phone-number match or a one-time code.
- **Escalations are records, not handoffs.** Recording one doesn't notify anyone, transfer the call or guarantee a response. Staff can't resolve escalations in the dashboard yet.
- **The agent's words aren't guaranteed.** In testing, Alex sometimes implied staff had been notified, and one summary (ESC-00003) described the wrong pickup window. Prompt changes helped, but wording needs validation over many more calls. The dashboard shows the booking on file beside every summary for this reason.
- **Authentication is one shared token.** There's no per-client key, rotation schedule or rate limiting.
- **It runs on a laptop.** The API is reachable only while the Mac is awake and ngrok is running. SQLite has a single writer, which is fine here but not for several app instances.
- **The dashboard has no login.** It's protected only by binding to 127.0.0.1. Exposing it would need SSO and role-based access.
- **Limited visibility.** The dashboard sees stored changes only, not calls, transcripts or read-only lookups.

The full list, with the reasoning behind each design decision, is in [docs/DECISIONS.md](docs/DECISIONS.md).

## Project documents

- [PROJECT_PLAN.md](PROJECT_PLAN.md): phases and status
- [docs/STUDY_GUIDE.md](docs/STUDY_GUIDE.md): terms, restart steps, troubleshooting history and test log
- [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md): a repeatable live demo
- [docs/CREDENTIAL_ROTATION.md](docs/CREDENTIAL_ROTATION.md): how to rotate the API token safely
