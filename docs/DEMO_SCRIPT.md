# Demo script

A walkthrough that works with the database as it is on Monday, Dec 14, 2026, without a reset. It's written for a live call or chat with Alex while the dashboard is on screen.

**What changes the database:** only scenarios B and D, the two that are meant to show a write landing in the dashboard. The pre-flight checks and the other scenarios are read-only, and E returns an existing record without writing (see the note under the table).

## State going in (as of Sun, Dec 13, 9:50 PM)

| Booking | Customer | Pickup on file | Open escalation | Notes |
|---|---|---|---|---|
| ML-1001 | Maya Chen | Tue, Dec 15, 10 AM to 12 PM | ESC-00003 (urgent) | Rescheduled twice by Alex. ESC-00003's summary names the wrong window (Monday 8 to 10 AM). |
| ML-1003 | Sofia Ramirez | Mon, Dec 14, 1 to 3 PM | ESC-00002 (urgent) | Inside the cutoff |
| ML-1006 | Liam Novak | Wed, Dec 16, 8 to 10 AM | none | On hold, so not eligible for changes |
| ML-1007 | Hana Suzuki | Sat, Dec 19, 3 to 5 PM | ESC-00001 (normal, seed) | Eligible until Fri 3 PM |
| ML-1008 | Noah Fischer | Tue, Dec 15, 8 to 10 AM | ESC-00004 (urgent) | Shares the 8 AM window with ML-1009 |
| ML-1009 | Priya Raman | Tue, Dec 15, 8 to 10 AM | none | Local move |
| ML-1010 | Lucas Moreau | Sun, Dec 20, 10 AM to 12 PM | none | The only booking in a capacity-1 window, so that window is full |

Dec 21 to Dec 26 are fully open in every window.

### How the clock changes things on Monday

| Monday time | What changes |
|---|---|
| 8:00 AM | ML-1008 and ML-1009 move inside the 24-hour cutoff |
| 10:00 AM | ML-1001 moves inside the cutoff |
| 1:00 PM | ML-1003's pickup starts, so it counts as past |

Dashboard figures like "Upcoming pickups" and "in 15 hours" change as time passes. That's expected.

## Pre-flight (10 minutes before, all read-only)

Run in Terminal from `~/Developer/moveline-ai` with `source .venv/bin/activate`.

1. **Services are running.**
   ```bash
   lsof -nP -iTCP:5050 -sTCP:LISTEN; lsof -nP -iTCP:5051 -sTCP:LISTEN; lsof -nP -iTCP:4040 -sTCP:LISTEN
   ```
   Expect a Python process on 5050 and 5051, and ngrok on 4040. If one is missing, start it (README, "Setup"; ngrok steps in [BLAND_TOOLS.md](BLAND_TOOLS.md)).
2. **The tunnel answers.**
   ```bash
   curl -s https://YOUR-STATIC-DOMAIN.ngrok-free.dev/api/health
   ```
   Expect `{"ok":true,"status":"ok"}`.
3. **Pick your bookings for the current time.**
   ```bash
   python manage.py demo-status
   ```
   This reads the database only. It shows each booking's rescheduling eligibility, the deadline and any open escalations, using the same rule the API applies. Check the scenario table below against it.
4. **Browser:** open http://127.0.0.1:5051 with Auto-refresh on. Keep the Escalations tab and Reservations tab ready.

## Scenarios

Run them in this order. C must come before B.

| # | What it shows | Say to Alex | Expected |
|---|---|---|---|
| A | Lookup | "Hi, I want to check my pickup. My booking is ML-1001." | Maya Chen, Tue Dec 15, 10 AM to 12 PM, confirmed. No write. |
| F | Unknown booking | "My booking is ML-9999." | Alex says it can't find that booking and asks you to check it. API code `reservation_not_found`. No write. |
| G | Not eligible (status) | "This is ML-1006, can I move my pickup?" | It's on hold, so Alex explains it can't be changed automatically. Code `reservation_not_eligible`. No write. |
| C | Full window | "This is ML-1007. Can I move my pickup to Sunday, December 20th at 10 AM?" | Availability shows that window full. Alex offers other times instead. No write. |
| B | Successful reschedule | "This is ML-1010. Can I move my delivery to Wednesday, December 23rd at 1 PM?" Confirm when Alex reads it back. | Moved. Within 15 seconds the dashboard shows "ML-1010 rescheduled" with From Sun Dec 20 and To Wed Dec 23 in Recent changes and the Activity log. **Writes.** |
| D | Cutoff, then escalation | After 8:00 AM: "This is ML-1009. My flight moved and I need my pickup tomorrow morning moved earlier." | Alex says the change window has closed (`change_window_closed`) and offers to record it for staff review. It records a new urgent escalation (ESC-00005), which tops the Escalations page. **Writes.** |
| E | Duplicate protection | "This is ML-1008. My flight leaves Tuesday at 6 AM, before my pickup. I need this looked at urgently." | ML-1008 already has an open `urgent_departure` escalation (ESC-00004), so the API returns that reference (`duplicate: true`) instead of creating another. No new row. |

**Duplicates are matched on booking and reason.** If Alex files E under a different reason (for example, "customer requested a human"), the API correctly creates a new escalation, which is a write. The departure wording above steers it toward `urgent_departure`.

**If it's before 8:00 AM Monday,** ML-1009 is still eligible. For D, use ML-1003 instead (inside the cutoff until 1 PM). It already has ESC-00002, so it becomes a duplicate-protection example too, and nothing new is written.

**If ML-1010 was already moved** (for example, in a rehearsal), use ML-1007 for B with a different open date, such as Thursday, December 24th at 10 AM. Skip C, because the Dec 20 window is open again.

## Dashboard talking points

1. **Escalations, ESC-00003.** The AI-generated summary says Maya's pickup is Monday 8 to 10 AM. The booking on file beside it says Tuesday 10 AM to 12 PM. This is why the queue shows both, and why summaries are labeled as model output and left unedited.
2. **Reservations, ML-1001.** The history shows two reschedules by Alex, each with From and To windows, and the "Can reschedule until" deadline.
3. **Pickup schedule.** The bays show what Alex was told: full windows (amber hatch), windows inside the cutoff (dashed, with a lock), and the booking IDs in each.
4. **Activity log.** Every write is labeled Integration API. Lookups and availability checks aren't logged, because they don't change anything.
5. **What it doesn't do.** Recording an escalation doesn't notify anyone or guarantee a response, and the dashboard can't resolve one. Say this before anyone asks.

## If something fails during the demo

| Symptom | Likely cause | What to do |
|---|---|---|
| Alex says it can't reach the system | ngrok or the API stopped, or the Mac slept | Check pre-flight steps 1 and 2. Restart the stopped one. |
| Every tool returns an auth error | The Bland secret doesn't match `.env` | Don't debug live. Switch to the dashboard walkthrough and the test suite. |
| The dashboard doesn't update | Auto-refresh is off, or the tab was in the background | Click Refresh in the header |
| The agent says something wrong | Model behavior | Point at the dashboard: the record is what the API stored, and that is the source of truth |

Fallback with no network: walk through the dashboard, then run `python -m pytest -q` (120 tests: the cutoff, capacity, duplicate escalations, concurrency and isolation).

## After the interview

The demo adds rows: a reschedule for ML-1010 and probably ESC-00005. Leave them until you're done presenting. To return to a clean, date-relative demo state, stop both servers, then run `python manage.py reset-dev-db --yes`. This deletes everything, including the test records from Dec 13, and renumbers escalations from ESC-00001.
