# Technical decisions and limitations

A running record for interview preparation. Each entry covers what was chosen and why.

## Decisions

1. **The backend owns the business rules, not the agent.** Alex can be talked into things and can misremember a policy. So eligibility, capacity and cutoffs are enforced in `moveline/reservations.py`. The API returns stable error codes (`slot_full`, `change_window_closed`) so the agent can respond accurately without knowing the rules itself.
2. **Two apps, one database.** The integration API and the dashboard are separate Flask app factories in separate processes. Tunneling the API port therefore can't expose the dashboard. This is enforced by structure, not by a route filter someone could forget to update.
3. **SQLite with `BEGIN IMMEDIATE` for atomicity.**
   - The reschedule takes the write lock before reading capacity. Concurrent requests for the last spot are serialized, and each one recounts. A test with 4 threads and a capacity-1 slot gets exactly one success.
   - WAL mode lets the dashboard read while the API writes.
4. **Idempotency by target state.**
   - Voice agents retry after timeouts. A reschedule to the slot the reservation already holds returns 200 with `changed: false` and writes no second log entry.
   - A duplicate open escalation (same reservation and reason) returns the existing one with `duplicate: true`. A partial unique index enforces this in the database too.
5. **Escalation wording is honest.** Responses say the request was *recorded for staff review* and that no one has reviewed it yet. This prevents the agent from promising a callback.
6. **Business timezone: America/New_York.**
   - Slots are stored as local date and `HH:MM`, because that's how customers and crews describe pickups.
   - Audit timestamps are stored in UTC.
   - "Now" comparisons convert the slot to an aware datetime with `zoneinfo`, which keeps them correct across DST.
   - Configurable via `MOVELINE_TIMEZONE`.
7. **24-hour change cutoff.** It applies both to the current pickup (crews are already dispatched) and to the new window. It's configurable via `MOVELINE_RESCHEDULE_CUTOFF_HOURS`. Anything inside the cutoff becomes an escalation.
8. **Status codes.**
   - 400 means malformed input.
   - 422 means well-formed but not allowed (a past or too-soon date).
   - 409 means a conflict with current state (full, ineligible).
   - Lookups of ineligible reservations still return 200, with a `reschedule.eligible` flag, so the agent can explain why.
9. **Shared-token auth.** `X-Moveline-Token` is compared with `hmac.compare_digest`. The app refuses to start if the token is missing or under 32 characters. The token lives only in `.env`, which is gitignored.
10. **Waitress instead of the Flask dev server.** It's a pure-Python production WSGI server with no interactive debugger, so the debugger can't be exposed through ngrok. It binds to 127.0.0.1.
11. **Minimal data exposure.** The lookup returns first name, status, service type and pickup window only. Logs contain method, path and status, never headers or bodies.
12. **A non-destructive seed.**
   - The seed uses `INSERT OR IGNORE` on natural keys. Rerunning it only adds missing rows.
   - `reset-dev-db --yes` is the explicit, named way to wipe the database.
   - Seed dates are relative to today, so the demo doesn't go stale.
13. **Deterministic tests.**
   - Each test gets a temporary database file and a frozen clock (today at 12:00 New York time), so time-of-day can't make tests flaky.
   - The clock is injected via `Settings.now`.

## Limitations and known gaps

- **A booking ID is not identity verification.** Anyone who knows or guesses `ML-1001` can view and reschedule it. A real system would verify a second factor (phone match, email OTP) before showing data or making changes.
- **One shared static token.** There's no per-client key, rotation or rate limiting. If the token leaks, it has to be replaced manually in `.env` and in Bland.
- **SQLite is single-writer.** That's fine for a demo. A multi-instance deployment would need Postgres or MariaDB with row-level locking.
- **Not yet verified against Bland:**
  - Whether Bland V2 webhook tools pass non-2xx response bodies to the agent. If they don't, we may need to return 200 with `ok: false` for business rejections.
  - How Bland templates path parameters (`{booking_id}`) into URLs.

  Both get checked against the Bland docs in Phase 2.
- **Strict time format.** `start_time` must be 24-hour `HH:MM`. "1 PM" is rejected with `invalid_time`. The agent prompt will need to convert, or the parser will need extending.
- **Seed day offsets drift.** After a few days, "upcoming" demo pickups become past. Run `reset-dev-db --yes` before a demo.
- **Escalations are open-ended.** No notification is sent. Staff will see them in the Phase 2 dashboard.
