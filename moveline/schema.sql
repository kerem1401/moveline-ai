-- MoveLine AI schema. Every statement is idempotent (IF NOT EXISTS), so
-- running init-db against an existing database never drops data.
--
-- Conventions:
--   * Timestamps (created_at, occurred_at, ...) are UTC ISO-8601 strings.
--   * pickup_slots.slot_date / start_time / end_time are LOCAL business
--     time (see MOVELINE_TIMEZONE), because that is how customers and crews
--     talk about pickups.

CREATE TABLE IF NOT EXISTS customers (
    id          INTEGER PRIMARY KEY,
    first_name  TEXT NOT NULL CHECK (length(first_name) BETWEEN 1 AND 100),
    last_name   TEXT NOT NULL CHECK (length(last_name) BETWEEN 1 AND 100),
    email       TEXT NOT NULL UNIQUE,
    phone       TEXT NOT NULL,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pickup_slots (
    id          INTEGER PRIMARY KEY,
    slot_date   TEXT NOT NULL CHECK (date(slot_date) = slot_date),
    start_time  TEXT NOT NULL CHECK (start_time GLOB '[0-2][0-9]:[0-5][0-9]'),
    end_time    TEXT NOT NULL CHECK (end_time GLOB '[0-2][0-9]:[0-5][0-9]'),
    capacity    INTEGER NOT NULL CHECK (capacity >= 0),
    is_active   INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    UNIQUE (slot_date, start_time),
    CHECK (start_time < end_time)
);

CREATE TABLE IF NOT EXISTS reservations (
    id              INTEGER PRIMARY KEY,
    booking_id      TEXT NOT NULL UNIQUE
                    CHECK (booking_id GLOB 'ML-[0-9][0-9][0-9][0-9]'),
    customer_id     INTEGER NOT NULL REFERENCES customers (id),
    pickup_slot_id  INTEGER NOT NULL REFERENCES pickup_slots (id),
    service_type    TEXT NOT NULL
                    CHECK (service_type IN ('storage_pickup', 'storage_delivery', 'local_move')),
    status          TEXT NOT NULL
                    CHECK (status IN ('confirmed', 'on_hold', 'completed', 'cancelled')),
    item_count      INTEGER NOT NULL DEFAULT 0 CHECK (item_count >= 0),
    pickup_address  TEXT,
    internal_notes  TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_reservations_slot_status
    ON reservations (pickup_slot_id, status);
CREATE INDEX IF NOT EXISTS ix_reservations_customer
    ON reservations (customer_id);

CREATE TABLE IF NOT EXISTS escalations (
    id              INTEGER PRIMARY KEY,
    reservation_id  INTEGER NOT NULL REFERENCES reservations (id),
    reason          TEXT NOT NULL
                    CHECK (reason IN ('urgent_departure', 'schedule_conflict',
                                      'damaged_or_missing_items', 'billing_question',
                                      'customer_requested_human', 'other')),
    priority        TEXT NOT NULL CHECK (priority IN ('low', 'normal', 'high', 'urgent')),
    status          TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'in_review', 'resolved', 'closed')),
    summary         TEXT NOT NULL CHECK (length(summary) BETWEEN 10 AND 1000),
    source          TEXT NOT NULL DEFAULT 'ai_agent',
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

-- At most one unresolved escalation per reservation and reason. This is the
-- database-level guarantee behind duplicate-escalation handling.
CREATE UNIQUE INDEX IF NOT EXISTS ux_escalations_one_open_per_reason
    ON escalations (reservation_id, reason)
    WHERE status IN ('open', 'in_review');
CREATE INDEX IF NOT EXISTS ix_escalations_status_priority
    ON escalations (status, priority, created_at);

CREATE TABLE IF NOT EXISTS activity_log (
    id              INTEGER PRIMARY KEY,
    occurred_at     TEXT NOT NULL,
    actor           TEXT NOT NULL,         -- e.g. integration_api, seed, dashboard
    action          TEXT NOT NULL,         -- e.g. reservation.rescheduled
    reservation_id  INTEGER REFERENCES reservations (id),
    escalation_id   INTEGER REFERENCES escalations (id),
    details         TEXT                   -- JSON object
);

CREATE INDEX IF NOT EXISTS ix_activity_log_occurred
    ON activity_log (occurred_at);
CREATE INDEX IF NOT EXISTS ix_activity_log_reservation
    ON activity_log (reservation_id);
