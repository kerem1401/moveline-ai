# Architecture

## System overview

```mermaid
flowchart LR
    C[Customer] -->|voice or web chat| A[Bland AI V2 agent: Alex]
    A -->|HTTPS webhook + X-Moveline-Token| N[ngrok tunnel<br/>Phase 2]
    N -->|localhost:5050| API[Integration API<br/>Flask + waitress<br/>/api/* only]
    API --> S[Service layer<br/>reservations.py, escalations.py]
    S --> DB[(SQLite<br/>instance/moveline.db<br/>WAL mode)]
    O[Operations staff] -->|browser, localhost only| D[Dashboard app<br/>Phase 2, 127.0.0.1:5051]
    D --> S
```

The API and the dashboard are two separate Flask apps (two processes and two ports) that share one database and one service layer. ngrok forwards only to port 5050, so dashboard routes are unreachable from outside. `tests/test_health_auth_isolation.py` checks that the API registers nothing outside `/api/`.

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
