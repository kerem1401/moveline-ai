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

## Phase 3 findings, 2026-12-13

Reported results come from manual tests. Database results were read from a read-only snapshot of `instance/moveline.db`.

- **End to end works** (reported): Alex used all four tools through ngrok in development chat, over a callback, and on a direct inbound call to a free Bland number.
- **Writes are in the database** (verified): two `integration_api` reschedules of ML-1001 and three urgent escalations (ESC-00002 to ESC-00004). Each has its matching `activity_log` row.
- **Backend rules held** (reported): full windows weren't offered, the 24-hour cutoff blocked late changes, and duplicate escalations were caught. These are API rules, so they held whatever the prompt said.
- **Prompt-level gaps** (reported and visible in the data):
  - Alex has sometimes implied that staff were notified.
  - ESC-00003's summary misstates ML-1001's current window and its eligibility.
  - Both are agent-output problems the API can't prevent. The fixes are prompt wording, plus making staff check summaries against the booking on file.

## Phase 4 dashboard redesign decisions

26. **Ship the redesign alongside the running version, not over it.**
   - Waitress serves Jinja templates from an in-memory cache once loaded (debug is off), but reads static files from disk on every request.
   - Editing `dashboard.css` in place would have restyled the running dashboard mid-test with mismatched markup.
   - So the redesign uses new asset names (`moveline.css`, `moveline.js`). Before any template was edited, every page of the running dashboard was viewed once, so its cache held the old templates.
   - Restarting the dashboard is the activation step.
27. **Server-rendered SVG charts, no chart library.**
   - The CSP forbids inline styles, and the project forbids CDNs and build tools.
   - `charts.py` computes geometry in Python, and Jinja writes it as SVG attributes, which the CSP allows.
   - Each chart has a "View as table" fallback. Tooltips are added by JavaScript with `textContent`, and they repeat values that are also in the table.
28. **Only figures the database can back.**
   - Every metric is a count or sum over existing rows, defined in the interface (README, "Metric definitions").
   - There's no call volume, conversation count, AI activity or performance figure, because nothing records them.
   - Read-only tool calls (lookups, availability) aren't logged, and the dashboard says so on the Activity page.
29. **Show the booking on file beside each escalation summary.**
   - Agent-written summaries can be wrong (finding above).
   - The queue therefore shows the reservation's current window and status, read live, next to the recorded summary, with a note to check one against the other.
30. **Historical wording in the log.** Escalation events read "Recorded for staff review", not "Awaiting staff review", because a log row describes the moment it was written, and the escalation may have been resolved since.
31. **Reuse the API's eligibility rule for counts.**
   - "Automatic rescheduling right now" counts come from `reschedule_eligibility()`, through `list_reservations()`.
   - The cutoff deadline shown in the detail panel is display-only arithmetic on the configured cutoff.
32. **Keep the refresh contract.**
   - New live counts (status tabs, escalation tabs, source tabs) are `data-live` elements with stable ids, so the existing swap logic updates them.
   - URL parameters and the routes are unchanged.
33. **Light theme only.** A dark theme would double the visual QA for a local operations tool. It's listed as a possible extension, not implemented.

## Phase 4 refinement (v3) decisions, 2026-12-13

34. **A versioned asset folder instead of renamed files.**
   - v2 proved the approach (new filenames, restart to activate). v3 makes it a convention: assets live in `static/v3/`, and `ASSET_VERSION` in `moveline/dashboard/__init__.py` builds the URLs.
   - The running v2 process still links to `static/moveline.css`, which is untouched, so it can't end up with v3 styles on v2 markup.
   - Cost: old folders pile up until someone deletes them. They're deleted after activation, with approval.
35. **Provenance is a visual channel.**
   - Model-written text and stored records look different everywhere they appear. Summaries are a "claim": a muted indigo tint, a dashed edge, a sparkle icon and the label "AI-generated summary". The reservation is a "record": white, a solid edge, a navy "Booking on file" label and a "live" tag.
   - Indigo is the one new hue. It's used for nothing else, so it reads as "this came from the agent", not as a status.
   - Seed summaries are labeled "Summary from demo seed", not "AI-generated", because the seed wrote them.
36. **No automatic mismatch detection.** It's tempting to flag ESC-00003 because its summary names a different window from the booking. But that means parsing free model text, which is the unreliable part to begin with. A false "matches" would be worse than no flag. The interface puts the two side by side and leaves the judgment to staff. ESC-00003 is kept exactly as recorded.
37. **Rescheduling eligibility on each escalation comes from the shared rule.** `list_escalations()` calls `reschedule_eligibility()` with the reservation's current status and slot, so the queue can't disagree with what the API would allow. A test checks this for every escalation.
38. **Overview is ordered for an ops manager's first minute.** The review queue and recent changes come first, then capacity and the status mix, then the next pickups. Each queue item is three lines: priority, reference and reason; the booking on file with eligibility; a two-line clamp of the summary.
39. **A shorter chart that's readable without hovering.** Height 250 to 196. A "Booked" value row under the day labels gives the one number people look for (a direct label for the main series, not a number on every segment). The chart is one tab stop, and the arrow keys, Home and End move between days (a roving tabindex).
40. **The schedule board scrolls inside its card.** `position: sticky` sticks to the nearest scrolling ancestor. Because the board needs horizontal scroll on small screens, its wrapper is a scroll container anyway. So the wrapper gets a max height, and both the window header row and the date column stick within it.
   - The four slot states differ by more than color: open (white, teal count), full (amber hatch), inside cutoff (dashed edge and a lock icon), past (flat gray, no edge).
41. **Real changes stand out in the log.** Reschedules get a teal left rule and escalations an orange one. Runs of three or more consecutive seed rows fold into one expandable row ("10 demo reservations created"), and every booking ID stays inside it. API writes keep their teal source tag; seed rows have an outlined one.
42. **A navy sidebar and a bay logo.** The mark is three bays, two filled, which is the same element the schedule draws. The navy sidebar gives the workspace an identity without new colors.
43. **Copy states limits plainly.** The Escalations header says "Recording one does not alert anyone or guarantee an outcome." Open items show a single "Awaiting review" state, not both "Open" and "Awaiting review".

## Limitations and known gaps

**Agent behavior**
- **Escalation wording isn't fully reliable.** Alex has sometimes implied that operations staff were notified or are aware of an escalation. Prompt changes improved this, but it still needs validating over more calls.
- **Agent-written summaries can be inaccurate.** For example, they can mix up the current and requested pickup windows (ESC-00003). Staff should check them against the booking on file, which the escalation queue now shows beside each summary.

**What escalations are**
- **Recorded for staff review, nothing more.** There's no notification, no human transfer, no guaranteed response and no guaranteed scheduling exception.
- **The dashboard is read-only.** Staff can't resolve or update escalations in the interface. Status changes would need SQL or a future feature, which would log `actor = "dashboard"`.

**What the dashboard can see**
- **Only persisted changes.** It shows reservations, escalations and logged writes (reschedules, escalations). It doesn't see Bland conversations, calls, transcripts, or read-only tool calls like lookups and availability checks.
- **Relative times are approximate.** "In 36 hours" and "1 hour ago" are whole units, rounded down, computed when the page renders and refreshed every 15 seconds.
- **Its source label is "Integration API".** The API can't tell whether Bland or another authenticated client made a call.

**Security and deployment**
- **A booking ID isn't identity verification.** Anyone who knows or guesses `ML-1001` can view and reschedule it. A production system would verify a second factor (phone match, email OTP) first.
- **One shared static token.** There's no per-client key, scheduled rotation or rate limiting. Rotating the token after testing is a required task: change `.env` and the Bland secret together.
- **Local backend.** The API runs on this Mac and is reachable only while ngrok runs. If the laptop sleeps, or ngrok or the API stops, Alex's tools fail. While the tunnel is up, anyone with the URL can reach `/api/health`. Every other route needs the token.
- **The dashboard is local only, with no login.** It's protected only by binding to 127.0.0.1. Exposing it anywhere would need SSO and role-based access first.
- **SQLite is single-writer.** That's fine for a demo. A multi-instance deployment would need Postgres or MariaDB.

**Contract and data**
- **Non-2xx behavior in Bland isn't fully documented here.** Invalid booking handling works (reported), but whether Alex sees our `error.code` on 4xx responses wasn't recorded. If it doesn't, the fallback is 200 + `ok: false`, which is a contract change needing approval.
- **Strict time format.** `start_time` must be 24-hour `HH:MM`. "1 PM" is rejected with `invalid_time`.
- **Seed day offsets drift, and test records stay.** Run `reset-dev-db --yes`, with both servers stopped, before a demo.

**Dashboard implementation**
- **Polling, not push.** Refresh polls every 15 seconds. That's fine for one operator; server-sent events would be the next step.
- **Search filters in Python** after one query. That's fine for hundreds of rows; it would need SQL filtering and pagination at scale.
- **Visual checks were automated screenshots only.** They were taken in headless Chrome at 1440, 1024 and 500px. Headless Chrome on macOS won't lay out narrower than 500px, and the CSP blocks iframes, so phone widths below that are unverified. Screen-reader and full keyboard walkthroughs still need a manual pass.
