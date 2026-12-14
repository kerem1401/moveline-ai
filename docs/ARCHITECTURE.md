# Architecture

## System overview

```mermaid
flowchart LR
    C[Customer] -->|inbound phone call or chat| A[Bland AI V2 agent: Alex]
    A -->|Search sources tool| KB[(Bland knowledge base<br/>company policies)]
    A -->|HTTPS webhook + X-Moveline-Token| N[ngrok tunnel<br/>YOUR-STATIC-DOMAIN.ngrok-free.dev]
    N -->|localhost:5050| API[Integration API<br/>Flask + waitress<br/>/api/* only]
    API --> S[Service layer<br/>reservations.py, escalations.py]
    S --> DB[(SQLite<br/>instance/moveline.db<br/>WAL mode)]
    O[Operations staff] -->|browser, localhost only| D[Dashboard app<br/>Flask + waitress<br/>127.0.0.1:5051, read-only]
    D --> S
```

Two kinds of knowledge reach Alex. **Policy** questions (what MoveLine offers, general rules) are answered from the Bland knowledge base through the Search sources tool, inside Bland. **Booking** facts and every change go through the four webhook tools to our API, which is the only authority on reservations, capacity and the cutoff. The knowledge base can describe the 24-hour rule, but the API is what enforces it.

The API and the dashboard are two separate Flask apps (two processes and two ports) that share one database and one service layer. ngrok forwards only to port 5050, so dashboard routes are unreachable from outside. `tests/test_health_auth_isolation.py` checks that the API registers nothing outside `/api/`.

## Bland tool call path

1. Alex decides to call `lookup_reservation` and fills the `booking_id` input from the conversation.
2. Bland builds `GET https://YOUR-STATIC-DOMAIN.ngrok-free.dev/api/reservations/ML-1001`. It adds `X-Moveline-Token` from the `moveline_api_token` secret.
3. ngrok's edge terminates HTTPS and forwards the request to `127.0.0.1:5050` on this Mac.
4. The API checks the token, runs the lookup, and returns JSON.
5. Bland wraps the reply: the body goes under `$.data.rest_api_get_data` and the status under `$.data.rest_api_get_status`. Only mapped output fields reach Alex.

The round trip took 450 ms in the first builder test (one measurement, not a benchmark). The other three tools follow the same path. The POST tools put our body under `$.data.rest_api_post_data`.

## Request flow: reschedule

1. Bland sends `POST /api/reservations/ML-1001/reschedule` with the token header and a JSON body.
2. A `before_request` hook opens a SQLite connection and compares the token in constant time (`hmac.compare_digest`). A failure returns 401.
3. The route parses the JSON and calls `reservations.reschedule_reservation()`.
4. The service opens `BEGIN IMMEDIATE`, which takes the write lock. It then:
   1. loads the reservation
   2. resolves the target slot
   3. returns early if the reservation is already in that slot
   4. checks eligibility and the 24-hour cutoff
   5. recounts the target slot's bookings
   6. runs the UPDATE
   7. inserts an `activity_log` row
   8. commits

   Any error rolls everything back.
5. Expected failures raise `ServiceError` and become JSON errors. Unexpected ones are logged server-side and return a generic 500.

## Dashboard data flow

1. **Server rendering.** The browser requests a page such as `/reservations?q=maya&selected=ML-1001`. `routes.py` calls `dashboard/queries.py` on a read-only connection (`PRAGMA query_only`), and Jinja renders the HTML. Eligibility and slot status come from the same `reschedule_eligibility()` and `slot_state()` functions the API enforces, so the two can't disagree.
2. **Refresh.** Every 15 seconds, `static/v3/moveline.js` refetches the current URL. It parses the HTML and replaces only the `[data-live]` regions. Elements carry `data-key` and `data-rev` (for example, a reservation's `updated_at`). Any key whose revision changed, or that is new, gets a short highlight. Open `<details>` sections (by id) and the scroll position of the schedule board survive the swap, and focus stays on the element that had it.
3. **Interaction state.** Filters and the selected reservation live in the URL, so they survive refreshes, reloads and shared links. The toolbar sits outside the swapped regions, which keeps typing and focus intact.
4. **Derived figures and charts.** Everything on the Overview and Schedule is computed from the same rows. `queries.capacity_summary()` sums the `schedule()` board into booked, bookable and closed spots per day. `queries.status_counts()`, `eligibility_counts()`, `escalation_counts()` and `activity_source_counts()` are plain `COUNT`/`GROUP BY` queries, or reuse the API's eligibility rule. `dashboard/charts.py` turns the per-day numbers into SVG geometry. The page CSP blocks inline `style` attributes, so sizes travel as SVG attributes, or as `.pct-N` width classes from the stylesheet. Nothing is estimated, and there are no call or conversation metrics, because the database has none.
5. **Before and after.** A reschedule's `activity_log.details` stores `from_slot_id` and `to_slot_id`. `list_activity()` resolves both to dates and windows, so the timeline can show the change. Escalation events show the reason and priority they were created with.
6. **What the dashboard never handles.** It never receives the API token: its factory replaces `api_token` with `None`. It never calls the API, and it never writes to the database.

```mermaid
sequenceDiagram
    participant Bland as Bland agent (or curl)
    participant API as Integration API :5050
    participant DB as SQLite (WAL)
    participant Dash as Dashboard :5051
    participant Browser as Staff browser
    Bland->>API: POST /reschedule (X-Moveline-Token)
    API->>DB: BEGIN IMMEDIATE, recheck, UPDATE, activity_log, COMMIT
    API-->>Bland: 200 changed: true
    loop every 15 s
      Browser->>Dash: GET current URL
      Dash->>DB: read-only SELECTs
      Dash-->>Browser: HTML
      Browser->>Browser: swap [data-live], highlight changed rows
    end
```

## Database relationships

```mermaid
erDiagram
    customers ||--o{ reservations : has
    pickup_slots ||--o{ reservations : "is booked by"
    reservations ||--o{ escalations : has
    reservations ||--o{ activity_log : "is referenced by"
    escalations ||--o{ activity_log : "is referenced by"

    customers {
        int id PK
        text first_name
        text last_name
        text email UK
        text phone
    }
    pickup_slots {
        int id PK
        text slot_date "local date"
        text start_time "local HH:MM"
        text end_time
        int capacity
        int is_active
    }
    reservations {
        int id PK
        text booking_id UK "ML-####"
        int customer_id FK
        int pickup_slot_id FK
        text service_type
        text status "confirmed|on_hold|completed|cancelled"
        text internal_notes
    }
    escalations {
        int id PK
        int reservation_id FK
        text reason
        text priority "low|normal|high|urgent"
        text status "open|in_review|resolved|closed"
        text summary
    }
    activity_log {
        int id PK
        text occurred_at "UTC"
        text actor
        text action
        int reservation_id FK
        int escalation_id FK
        text details "JSON"
    }
```

**Key constraints:**
- `UNIQUE(slot_date, start_time)` on slots
- `UNIQUE(booking_id)` on reservations
- `CHECK` constraints on every enum-like column
- `PRAGMA foreign_keys = ON` on every connection
- A partial unique index allowing only one open or in-review escalation per reservation and reason
