# MoveLine AI Integration API

Base URL (local): `http://127.0.0.1:5050`. Bland reaches it at `https://YOUR-STATIC-DOMAIN.ngrok-free.dev` while ngrok runs (see [BLAND_TOOLS.md](BLAND_TOOLS.md)).

## Conventions

- **Authentication:** every endpoint except `/api/health` requires the header `X-Moveline-Token: <MOVELINE_API_TOKEN>`.
- **Content type:** request bodies are JSON (`Content-Type: application/json`, 16 KB max). Responses are always JSON.
- **Success shape:** `{"ok": true, ...}`
- **Error shape:** `{"ok": false, "error": {"code": "<stable_code>", "message": "<customer-safe sentence>"}}`. The agent should branch on `code` and paraphrase `message`.
- **Booking IDs:** canonical form is `ML-1234`. The API also accepts `ml-1234`, `ML1234` and `ML 1234` (voice transcripts) and returns the canonical form.
- **Dates and times:** dates are `YYYY-MM-DD`. Times are 24-hour `HH:MM` (`8:00` is accepted). All slot dates and times are in the business timezone **America/New_York**. Each pickup window includes a speech-friendly `label`.
- **Rescheduling rules:**
  - Only `confirmed` reservations can be rescheduled.
  - The current pickup must be at least 24 hours away.
  - The new window must start at least 24 hours from now and have a spot left.

### Status codes

| Code | Meaning |
|---|---|
| 200 | Success, including idempotent repeats (`changed: false`, `duplicate: true`) |
| 201 | Escalation created |
| 400 | Malformed input (`invalid_booking_id`, `invalid_date`, `invalid_time`, `invalid_slot_id`, `invalid_request`, `slot_mismatch`, `invalid_json`, `invalid_reason`, `invalid_priority`, `invalid_summary`) |
| 401 | `unauthorized`: missing or wrong token |
| 404 | `reservation_not_found`, `slot_not_found`, `not_found` (unknown path) |
| 405 | `method_not_allowed` |
| 409 | Conflict with current state: `slot_full`, `reservation_not_eligible`, `change_window_closed`, `duplicate_escalation` (rare race fallback) |
| 413 | `payload_too_large` |
| 422 | Valid format but not allowed: `date_in_past`, `date_out_of_range` (over 60 days out), `slot_in_past`, `slot_too_soon` |
| 500 / 503 | `internal_error` (no details exposed) / health check could not reach the database |

The examples below are real responses captured from the local server on 2026-12-12. Dates are relative to the seed day.

---

## GET /api/health

No authentication.

```json
{"ok": true, "status": "ok"}
```

---

## Tool 1: `lookup_reservation`

`GET /api/reservations/{booking_id}`

```bash
curl -s -H "X-Moveline-Token: $MOVELINE_API_TOKEN" http://127.0.0.1:5050/api/reservations/ML-1001
```

**200**
```json
{
  "ok": true,
  "reservation": {
    "booking_id": "ML-1001",
    "customer_first_name": "Maya",
    "status": "confirmed",
    "service_type": "storage_pickup",
    "pickup": {
      "slot_id": 34, "date": "2026-12-17", "start_time": "10:00", "end_time": "12:00",
      "timezone": "America/New_York", "label": "Thursday, December 17, 10:00 AM to 12:00 PM"
    },
    "reschedule": {"eligible": true, "reason_code": null, "reason": null},
    "has_open_escalation": false
  }
}
```

An ineligible reservation (ML-1006, on hold) still returns 200. The `reschedule` object explains why it can't be changed:
```json
"reschedule": {"eligible": false, "reason_code": "reservation_not_eligible",
               "reason": "Reservations with status 'on_hold' cannot be rescheduled automatically."}
```

**404**
```json
{"ok": false, "error": {"code": "reservation_not_found", "message": "No reservation was found for booking ID ML-9999."}}
```

The lookup deliberately omits last name, email, phone, address and internal notes.

---

## Tool 2: `check_availability`

`GET /api/availability?date=YYYY-MM-DD`

**200** (one of four slots shown)
```json
{
  "ok": true,
  "date": "2026-12-17",
  "timezone": "America/New_York",
  "reschedule_cutoff_hours": 24,
  "any_available": true,
  "slots": [
    {"slot_id": 34, "date": "2026-12-17", "start_time": "10:00", "end_time": "12:00",
     "timezone": "America/New_York", "label": "Thursday, December 17, 10:00 AM to 12:00 PM",
     "status": "available", "available": true, "spots_remaining": 2}
  ]
}
```

- **Slot `status` values:**
  - `available`: bookable now.
  - `full`: no spots left.
  - `too_soon`: starts within 24 hours.
  - `past`: already started.

  Only `available` slots can be booked.
- **A date with no published windows** returns `"slots": []` and `"any_available": false`.
- **Errors:** `invalid_date` (400), `date_in_past` (422), `date_out_of_range` (422).

---

## Tool 3: `reschedule_reservation`

`POST /api/reservations/{booking_id}/reschedule`

The body identifies the new window, either by date and start time or by `slot_id`:
```json
{"date": "2026-12-18", "start_time": "15:00"}
```
```json
{"slot_id": 40}
```

If both forms are sent, they must refer to the same window. Otherwise the API returns `slot_mismatch`. Availability is re-checked inside the write transaction. An earlier `check_availability` result is never trusted.

**200: changed**
```json
{
  "ok": true,
  "changed": true,
  "message": "Reservation ML-1001 was moved to Friday, December 18, 3:00 PM to 5:00 PM.",
  "previous_pickup": {"slot_id": 34, "date": "2026-12-17", "start_time": "10:00", "end_time": "12:00",
                      "timezone": "America/New_York", "label": "Thursday, December 17, 10:00 AM to 12:00 PM"},
  "reservation": { "booking_id": "ML-1001", "...": "same shape as lookup, with the new pickup" }
}
```

**200: repeated request (already in that window, nothing changed or logged)**
```json
{"ok": true, "changed": false, "message": "Reservation ML-1001 is already scheduled for that pickup window.", "reservation": {"...": "..."}}
```

**409**
```json
{"ok": false, "error": {"code": "slot_full", "message": "That pickup window is fully booked."}}
```

Other errors:
- 409: `reservation_not_eligible`, `change_window_closed`
- 422: `slot_in_past`, `slot_too_soon`
- 404: `slot_not_found`, `reservation_not_found`
- 400: `invalid_time`, `invalid_date`, `invalid_slot_id`, `invalid_request`, `slot_mismatch`

---

## Tool 4: `create_escalation`

`POST /api/escalations`

```json
{
  "booking_id": "ML-1003",
  "reason": "urgent_departure",
  "priority": "urgent",
  "summary": "Flight departs in two days; customer needs a pickup earlier than any open window."
}
```

| Field | Rules |
|---|---|
| `booking_id` | required, existing reservation |
| `reason` | required: `urgent_departure`, `schedule_conflict`, `damaged_or_missing_items`, `billing_question`, `customer_requested_human`, `other` |
| `priority` | optional, default `normal`: `low`, `normal`, `high`, `urgent` |
| `summary` | required, 10 to 1000 characters |

**201: created**
```json
{
  "ok": true,
  "duplicate": false,
  "message": "Escalation ESC-00002 was recorded for ML-1003.",
  "note": "This request has been recorded for operations staff review. No staff member has reviewed it yet, and no outcome is guaranteed.",
  "escalation": {"reference": "ESC-00002", "booking_id": "ML-1003", "reason": "urgent_departure",
                 "priority": "urgent", "status": "open", "created_at": "2026-12-12T22:45:04+00:00"}
}
```

**200: duplicate.** An open escalation with the same reservation and reason already exists. The existing one is returned and nothing new is created:
```json
{"ok": true, "duplicate": true,
 "message": "An escalation for this reason is already open for ML-1003 (reference ESC-00002). No new request was created.",
 "note": "...", "escalation": {"reference": "ESC-00002", "...": "..."}}
```

**400**
```json
{"ok": false, "error": {"code": "invalid_reason", "message": "'reason' must be one of: urgent_departure, schedule_conflict, damaged_or_missing_items, billing_question, customer_requested_human, other."}}
```

Other errors: `invalid_priority` and `invalid_summary` (400), `invalid_booking_id` (400), `reservation_not_found` (404).

---

## Seeded demo scenarios

Day offsets are relative to the day `seed` or `reset-dev-db` ran.

| Booking | Scenario |
|---|---|
| ML-1001 | Confirmed, day +5 10:00. Happy-path reschedule |
| ML-1002 | Confirmed, today 15:00. `change_window_closed` |
| ML-1003 | Confirmed, day +2 13:00. Urgent flight; tomorrow's early windows are `too_soon`, so escalate |
| ML-1004 | Completed (day -3) |
| ML-1005 | Cancelled (its slot capacity is freed) |
| ML-1006 | On hold (storage agreement unsigned) |
| ML-1007 | Confirmed, already has an open `customer_requested_human` escalation (duplicate demo) |
| ML-1008, ML-1009 | Fill the capacity-2 window on day +3 at 08:00 (`slot_full`) |
| ML-1010 | Storage delivery, sole booking in the capacity-1 window on day +8 at 10:00 (`slot_full`) |
