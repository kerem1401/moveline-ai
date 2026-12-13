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

## Phase 1 findings (verified)

- **Concurrency.** A test starts 4 threads with separate SQLite connections, all racing for the last spot in a capacity-1 window. It ends with exactly 1 success and 3 `slot_full` every time (5 out of 5 repeated runs). A second test confirms capacity is rechecked at update time: availability said "open", another booking took the spot, and the later reschedule was correctly refused.
- **Duplicate handling.**
  - Repeating a reschedule returns `changed: false` with no second log entry.
  - Repeating an escalation returns the existing reference with `duplicate: true`.
  - A partial unique index blocks a second open escalation even if application code were bypassed.
- **Backend authority.** The agent never decides eligibility. Lookups return `reschedule.eligible` and a `reason_code`, and writes recheck everything.
- **Authentication.**
  - The token is compared in constant time.
  - The app refuses to start without a token of 32 or more characters.
  - A live server check found zero occurrences of the token or customer data in the server log.
- **Isolated tests.** Every test builds its own temporary database and uses a frozen clock. The demo database is never touched. A real bug the suite caught during development: a test counted a cancelled booking toward capacity. The application was correct; the assertion was wrong.

## Phase 2 dashboard decisions

14. **A separate process with a read-only connection.** The dashboard runs its own Flask app on 127.0.0.1:5051. Its connections set `PRAGMA query_only = ON`, so SQLite itself rejects writes. The factory strips `api_token` from its settings. The launcher refuses non-loopback hosts because there is no login.
15. **Shared rules, not copied rules.** Eligibility and slot status in the dashboard call the same `reschedule_eligibility()` and `slot_state()` functions the API enforces. A test compares the dashboard board against `/api/availability` for the same date.
16. **Server rendering plus a fragment swap, instead of a JSON API with client templates.** One rendering path (Jinja) means one source of truth for markup. Refresh refetches the current URL and swaps `[data-live]` regions. Filters and the selection live in the URL, so they survive refreshes. Without JavaScript, the pages still work, as plain forms and links.
17. **Honest wording and status.**
   - "Open" escalations are described as "awaiting staff review". Recording one notifies no one.
   - The activity source reads "Integration API", not "Bland", because the API can't tell whether Bland or curl made the call.
   - There's no "Bland connected" indicator, because nothing verifies that.
   - A test checks that pages never claim staff were notified.
18. **Visual identity.**
   - Harbor navy chrome, a cool canvas, white surfaces.
   - Teal means confirmed or "came through the API". Signal orange is reserved for urgent.
   - The one expressive element is the **load board**: each pickup window drawn as truck bays, filled when booked, with caution-tape hatching when full and dashed when closed to changes. Status never depends on color alone (shape, text and pattern too).
   - The only motion is a short highlight on rows that changed during a refresh, and it respects reduced-motion settings.
19. **Metric definitions are shown in the interface.** Each metric has a one-line definition under it (also documented in the README), so there are no unexplained numbers.

## Phase 3 Bland integration decisions

20. **Tunnel only the API port.** ngrok forwards to 5050 only. The dashboard has no login, so it stays on loopback. A public check confirmed that dashboard paths return the API's JSON 404 even with a valid token (decision 2, verified live).
21. **A static ngrok domain.** The free static dev domain keeps the same URL across restarts. The Bland tool URLs never need re-editing.
22. **The token lives in a Bland secret, not in tool config.** The tools reference `moveline_api_token` through Bland's API Key auth preset with a custom header name. The value exists only in `.env` and in Bland's secret store.
23. **Reschedule by `date` + `start_time`, not `slot_id`.** Bland templates variables into a JSON body as text. Both fields are strings, so they survive quoting. A templated `"{{slot_id}}"` would arrive as a string, and the API expects an integer.
24. **One retry is safe for every tool.** GETs are read-only, a repeated reschedule returns `changed: false`, and a repeated escalation returns `duplicate: true`. Idempotency (decision 4) is what makes `max_retries: 1` safe.
25. **Keep the HTTP status contract for now and test before changing it.** Changing 404/409/422 to 200 + `ok: false` would weaken the API for non-Bland clients. The change is only worth making if the `ML-9999` test shows Bland hides error bodies from the agent.

## Phase 3 findings (verified 2026-12-12)

- **Public checks through ngrok:** five checks, all passed.
  - Health returned 200 with only `{"ok":true,"status":"ok"}`.
  - A missing token, a wrong token, and availability without a token all returned 401.
  - The authenticated `ML-1001` lookup returned 200.
  - All 9 dashboard paths returned JSON 404.
  - The token appeared in 0 of 19 saved response headers and bodies.
- **Bland builder:** `lookup_reservation` with `ML-1001` returned 200 in 450 ms. Response data sits under `$.data.rest_api_get_data`.
- **Troubleshooting:** the first builder test returned 500 because no test input was entered. The fix was to enter `ML-1001` as the test value.
- **A known exposure point:** ngrok's local inspector (127.0.0.1:4040) records request headers, including the token. It's local only, but don't screen-share it.

## Limitations and known gaps

- **A booking ID is not identity verification.** Anyone who knows or guesses `ML-1001` can view and reschedule it. A real system would verify a second factor (phone match, email OTP) before showing data or making changes.
- **One shared static token.** There's no per-client key, rotation or rate limiting. If the token leaks, it has to be replaced manually in `.env` and in Bland.
- **SQLite is single-writer.** That's fine for a demo. A multi-instance deployment would need Postgres or MariaDB with row-level locking.
- **Not yet verified against Bland:** whether Bland V2 webhook tools pass non-2xx response bodies (404, 409, 422) to the agent. If they don't, business rejections may need to return 200 with `ok: false`. The `ML-9999` test settles this. Path parameters are now verified: `{{booking_id}}` in the URL works.
- **A public URL while the tunnel runs.** Anyone who finds the ngrok URL can reach `/api/health`. Every other route needs the token. Stop ngrok when you're not testing.
- **Strict time format.** `start_time` must be 24-hour `HH:MM`. "1 PM" is rejected with `invalid_time`. The agent prompt will need to convert, or the parser will need extending.
- **Seed day offsets drift.** After a few days, "upcoming" demo pickups become past. Run `reset-dev-db --yes` before a demo.
- **Escalations are open-ended.** No notification is sent. Staff will see them in the Phase 2 dashboard.
- **The dashboard has no login.** It's protected only by binding to 127.0.0.1. A real deployment would need SSO and role-based access before exposing it anywhere.
- **Read-only dashboard.** Staff can't resolve or update escalations in the interface yet. Status changes need SQL or a future feature, which would write `activity_log` rows with `actor = "dashboard"`.
- **Refresh polls every 15 seconds** rather than pushing updates. That's fine for one operator. Server-sent events would be the next step at scale.
- **Reservation search filters in Python** after a single query. That's fine for hundreds of rows. A large dataset would need SQL filtering and pagination.
- **Visual verification** was done with headless Chrome screenshots at 1440px and 1024px. Screen-reader and keyboard walkthroughs still need a manual pass.
