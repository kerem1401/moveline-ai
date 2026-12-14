# Bland V2 tool configuration (Phase 3)

**Status (2026-12-13):** all four tools are configured and attached to Alex, according to your manual tests. The settings below were the starting configuration. The exact field mappings and prompt wording live in the Bland builder, not in this repository.

These are the settings for configuring MoveLine's four webhook tools by hand in the Bland builder. They're based on the implemented API (`docs/API.md`) and Bland's docs as read on 2026-12-12 ([Tools guide](https://docs.bland.ai/agents/tools), [Create Tool API](https://docs.bland.ai/api-v2/post/tools)).

Labels used below:
- **[Doc]** Stated in Bland's docs.
- **[Test]** An assumption to confirm with the builder's test button or a live chat before relying on it.

## Shared settings

| Setting | Value | Basis |
|---|---|---|
| Base URL | `https://YOUR-STATIC-DOMAIN.ngrok-free.dev` (ngrok's free static dev domain, so the URL survives restarts) | Our setup |
| Methods | GET and POST only | [Doc] "Webhook tools run GET and POST" |
| Secret | Create a **Static** secret named `moveline_api_token` (All agents > Tools > Secrets > Add Secret) and paste the value from `.env`. | [Doc] |
| Authentication | Authorization tab: **API Key**, Header name `X-Moveline-Token`, value set to the secret reference. Fallback: a Headers-tab row `X-Moveline-Token` with the secret reference. | [Doc] API Key preset has a custom Header name; [Test] that the custom name is sent |
| Variables in URL | `{{booking_id}}`, `{{date}}` (bare names, as in the Tools guide) | [Doc] for bare names; [Test] that they work in the URL path |
| Variables in body | `{{booking_id}}`. The API reference example uses `{{input.channel}}`. Try bare names first; switch to `{{input.x}}` if they arrive literally. | [Test] |
| Response prefix `P` | `$.data.rest_api_get_data` (GET) or `$.data.rest_api_post_data` (POST). Our JSON sits under this. | [Doc] wrapper field names; [Test] nested paths below it |
| HTTP status | `$.data.rest_api_get_status` / `$.data.rest_api_post_status` | [Doc] |
| Timeout | 10000 ms. Our API answers in milliseconds locally; this leaves room for ngrok. | [Doc] range 1000 to 60000 |
| Retries | `max_retries: 1`. Safe for all four tools: GETs are read-only, a repeated reschedule returns `changed: false`, and a repeated escalation returns `duplicate: true`. | [Doc] field exists; trigger conditions undocumented |
| Output fields | Check every field the agent needs. Only checked fields reach the agent, and checking one makes the tool wait for the response. | [Doc] |

## Live results, 2026-12-12 (builder tests)

| What | Result | Status |
|---|---|---|
| Static secret `moveline_api_token` | Created in Bland. The value was pasted by hand from `.env` and never shown in chat or docs. | Done |
| API Key auth with the custom header name `X-Moveline-Token` | Accepted by our API (a missing or wrong token would have returned 401). | Verified |
| `{{booking_id}}` in the URL path | Bland substituted the value correctly. | Verified |
| Response wrapper | Our JSON arrived under `$.data.rest_api_get_data`. | Verified |
| `lookup_reservation` with `ML-1001` | HTTP 200 in 450 ms, measured end to end by Bland, including the ngrok hop. Returned Maya, `confirmed`, Thursday, December 17, 10:00 AM to 12:00 PM, `reschedule.eligible: true`, `has_open_escalation: false`. | Verified |
| First test attempt, no test input | Bland showed HTTP 500. **Cause:** no `booking_id` test value had been entered. **Likely source:** Bland, not our API. An empty or unfilled ID would get a 404 or 400 from our API, and our API returns 500 only for unexpected server errors. The API terminal log would confirm this. | Explained, source unconfirmed |
| Output field mappings | Not configured on 12-12; configured on 12-13 (see below) | Done |

## Live results, 2026-12-13 (development chat and phone)

**Reported** means a manual test you ran; the repository has no transcript or recording. **Database** means the record is in `instance/moveline.db`, read by Claude through a read-only snapshot.

| Capability | Result | Evidence |
|---|---|---|
| Alex configured for MoveLine support, with an indexed knowledge base and a working Search sources tool | Working | Reported |
| `lookup_reservation`, `check_availability`, `reschedule_reservation`, `create_escalation` attached | Working | Reported |
| Authenticated HTTPS through ngrok to the local API | Working | Reported. The database writes below also needed a valid token. |
| Live lookup and invalid booking handling | Working | Reported. How the 404 reached Alex (the response body, or only a failure flag) wasn't recorded. |
| Availability leaves out fully booked windows | Working | Reported |
| Reschedule after explicit customer confirmation | Working | Reported. Database: ML-1001 rescheduled twice by `integration_api` on 2026-12-13. |
| 24-hour cutoff handling | Working | Reported |
| Urgent escalations created | Working | Database: ESC-00002 (ML-1003), ESC-00003 (ML-1001), ESC-00004 (ML-1008), all `urgent_departure` / `urgent` |
| Duplicate escalation prevention | Working | Reported. Duplicates return 200 `duplicate: true` and write nothing, so the database has no trace of an attempt. |
| Changes visible in the dashboard and activity history | Working | Reported. Database rows confirm the records exist. |
| Free inbound Bland phone number | Provisioned | Reported |
| Callback test and direct inbound phone call | Working | Reported |
| External tester calling the agent | In progress | Reported |

**Observed problems**
- **Notification wording.** Alex has sometimes implied that operations staff were notified or are aware of an escalation. Added prompt instructions improved this, but reliability still needs validating over more calls. The API's `note` field says the opposite ("No staff member has reviewed it yet"), so this is a prompt-adherence issue, not a data issue.
- **Summary accuracy.** Agent-written summaries can mix up the current and requested pickup windows. Database example: ESC-00003 (ML-1001) says the scheduled window is "Monday, December 14th from 8:00 AM to 10:00 AM", but the booking on file when it was recorded was Tuesday, December 15, 10:00 AM to 12:00 PM. It also says automated rescheduling was unavailable because of the cutoff, while that booking was still outside the 24-hour cutoff. The redesigned escalation queue shows the booking on file next to each summary so staff can catch this.

### Open question: non-2xx responses

Bland documents that a failed call returns only `ok` and `message`. Invalid booking handling works in practice (reported). The repository doesn't record whether Alex saw our `error.code` or only a generic failure. If error-specific responses (for example `slot_full` vs `slot_not_found`) ever turn out unreliable, the fallback is to return business outcomes as HTTP 200 with `ok: false`. That's an API contract change and needs approval first.

---

## 1. lookup_reservation

| Field | Value |
|---|---|
| Name | `lookup_reservation` |
| Description | Looks up a MoveLine reservation by booking ID. Use it as soon as the customer gives a booking ID, and before discussing their pickup, rescheduling, or creating an escalation. Returns the reservation status, current pickup window, and whether it can be rescheduled automatically. |
| Agent speech | One moment while I pull up that booking. |
| Method / URL | `GET https://YOUR-STATIC-DOMAIN.ngrok-free.dev/api/reservations/{{booking_id}}` |
| Body | none |
| Input `booking_id` | string, required. "The booking ID the customer gave, formatted like ML-1001 (ML plus four digits). Ask the customer; never guess or invent one." Spoken forms like "ML 1001" are accepted. |

**Output fields** (`P` = `$.data.rest_api_get_data`):

| Name | JSON path | Use |
|---|---|---|
| `http_status` | `$.data.rest_api_get_status` | 200 found, 404 not found, 400 bad format, 401 config problem |
| `first_name` | `P.reservation.customer_first_name` | Greeting only |
| `status` | `P.reservation.status` | confirmed / on_hold / completed / cancelled |
| `pickup_label` | `P.reservation.pickup.label` | Say this verbatim, e.g. "Thursday, December 17, 10:00 AM to 12:00 PM" |
| `pickup_date` | `P.reservation.pickup.date` | YYYY-MM-DD |
| `can_reschedule` | `P.reservation.reschedule.eligible` | true / false |
| `reschedule_block_code` | `P.reservation.reschedule.reason_code` | `change_window_closed` or `reservation_not_eligible` |
| `reschedule_block_reason` | `P.reservation.reschedule.reason` | Customer-safe sentence |
| `has_open_escalation` | `P.reservation.has_open_escalation` | Avoid filing a duplicate |
| `error_code` | `P.error.code` | Present on errors |
| `error_message` | `P.error.message` | Present on errors |

**Error handling (prompt rules):**
- `invalid_booking_id`: ask the customer to repeat the ID, letter by letter.
- `reservation_not_found`: read the ID back and retry once. If it still fails, say you can't find it and point them to email support. Don't create an escalation, because one needs a valid booking.
- `unauthorized` or a timeout: say the booking system is unavailable right now. Never claim a lookup succeeded.

## 2. check_availability

| Field | Value |
|---|---|
| Description | Checks open pickup windows for one date. Use it when the customer wants to move their pickup and has named a day, before proposing any new time. Only windows with status "available" can be offered. |
| Agent speech | Let me check the open pickup windows for that day. |
| Method / URL | `GET https://YOUR-STATIC-DOMAIN.ngrok-free.dev/api/availability?date={{date}}` (query is part of the URL) |
| Input `date` | string, required. "The requested pickup date in YYYY-MM-DD format, interpreted in US Eastern time." |

**Output fields** (`P` = `$.data.rest_api_get_data`):

| Name | JSON path | Use |
|---|---|---|
| `any_available` | `P.any_available` | Quick yes/no |
| `slots` | `P.slots` | Array: `start_time` (HH:MM), `label`, `status` (`available`, `full`, `too_soon` or `past`), `spots_remaining` |
| `cutoff_hours` | `P.reschedule_cutoff_hours` | 24 |
| `error_code` / `error_message` | `P.error.code` / `P.error.message` | `invalid_date` (400), `date_in_past` / `date_out_of_range` (422) |

**Rules:**
- Offer only `available` windows, read by their `label`.
- `too_soon` means inside the 24-hour cutoff. Offer an escalation instead.
- If nothing is available, suggest another date or an escalation.

## 3. reschedule_reservation

| Field | Value |
|---|---|
| Description | Moves an existing reservation to a new pickup window. Use it ONLY after lookup_reservation showed it can be rescheduled, check_availability showed the window as available, and the customer clearly said yes to that exact window after you read it back. Never use it to check availability. |
| Agent speech | I'm updating your pickup now. |
| Method / URL | `POST https://YOUR-STATIC-DOMAIN.ngrok-free.dev/api/reservations/{{booking_id}}/reschedule` |
| Body | `{"date": "{{date}}", "start_time": "{{start_time}}"}` |
| Inputs | `booking_id` (string, required); `date` (string YYYY-MM-DD, required); `start_time` (string, required: "the 24-hour HH:MM start_time of the chosen window, exactly as check_availability returned it, e.g. 15:00") |

**Why `date` + `start_time` instead of `slot_id`:** both are strings, so they template safely inside JSON quotes. `"{{slot_id}}"` would arrive as a string, and the API rejects non-integer IDs. [Test] whether Bland supports unquoted numeric variables at all.

**Output fields** (`P` = `$.data.rest_api_post_data`):

| Name | JSON path | Use |
|---|---|---|
| `http_status` | `$.data.rest_api_post_status` | 200 success |
| `changed` | `P.changed` | true means moved now; false means it was already in that window (a safe repeat) |
| `message` | `P.message` | Confirmation sentence |
| `new_pickup_label` | `P.reservation.pickup.label` | Read back to the customer |
| `error_code` / `error_message` | `P.error.code` / `P.error.message` | See below |

**Errors:**

| Code (status) | Agent says |
|---|---|
| `slot_full` (409) | That window just filled up. Offer to recheck availability. |
| `slot_too_soon` / `slot_in_past` (422) | It's too close to now. Offer a later window or an escalation. |
| `change_window_closed` / `reservation_not_eligible` (409) | It can't be changed automatically. Offer an escalation. |
| `slot_not_found` (404) | Recheck availability. The time didn't match a published window. |
| Anything else | The change did not go through. Never say it was rescheduled unless `changed` is true or the message confirms it. |

## 4. create_escalation

| Field | Value |
|---|---|
| Description | Records a request for MoveLine operations staff to review. Use it when the customer needs something you cannot do: a change inside the 24-hour cutoff, an urgent departure, damaged or missing items, billing questions, or an explicit request for a person. Confirm the booking ID first. This does not reach a person immediately. |
| Agent speech | I'm recording this for our operations team. |
| Method / URL | `POST https://YOUR-STATIC-DOMAIN.ngrok-free.dev/api/escalations` |
| Body | `{"booking_id": "{{booking_id}}", "reason": "{{reason}}", "priority": "{{priority}}", "summary": "{{summary}}"}` |
| `reason` | string, required, exactly one of: `urgent_departure`, `schedule_conflict`, `damaged_or_missing_items`, `billing_question`, `customer_requested_human`, `other` |
| `priority` | string, required, one of `low`, `normal`, `high`, `urgent`. Use urgent only when departure or pickup is within about 48 hours. |
| `summary` | string, required, 10 to 1000 characters. "One or two plain sentences describing what the customer needs. Avoid double quotes." [Test] whether Bland escapes quotes inside JSON bodies. |

**Output fields** (`P` = `$.data.rest_api_post_data`):

| Name | JSON path | Use |
|---|---|---|
| `http_status` | `$.data.rest_api_post_status` | 201 new, 200 duplicate |
| `reference` | `P.escalation.reference` | Give the customer e.g. ESC-00002 |
| `duplicate` | `P.duplicate` | true: one was already open; say so |
| `note` | `P.note` | Required wording: recorded, not yet reviewed |
| `error_code` / `error_message` | `P.error.code` / `P.error.message` | `invalid_reason`, `invalid_priority`, `invalid_summary` (400), `reservation_not_found` (404) |

**Wording rule:** "I've recorded this for our operations team, reference ESC-00002. They haven't reviewed it yet." Never "someone will call you" or "the team has been notified".

---

## Live test checklist (original plan, kept for reference)

1. In the builder, test `lookup_reservation` with `ML-1001`. This confirms URL templating, the auth header and the response prefix.
2. Test it with `ML-9999`. This answers the non-2xx question.
3. Test `check_availability` with a date 5 days out, and confirm `slots` comes through as an array.
4. Test `create_escalation` with a summary containing an apostrophe and a double quote. This tests JSON escaping.
5. Watch the API terminal for each request (`GET /api/... -> 200`) and the dashboard for the changes.
6. Rotate `MOVELINE_API_TOKEN` (in `.env` and in the Bland secret) after the demo period.
