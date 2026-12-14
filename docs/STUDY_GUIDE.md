# Technical study guide

A running record of terminology, troubleshooting and actual test results, kept alongside [DECISIONS.md](DECISIONS.md) (the why) and [ARCHITECTURE.md](ARCHITECTURE.md) (the how). Everything here describes this fictional demo only.

## Restarting a session

Working directory for every terminal: `~/Developer/moveline-ai`. Use separate VS Code terminals (Terminal > New Terminal).

| Terminal | Commands | Expected |
|---|---|---|
| 1: API | `source .venv/bin/activate` then `python run_api.py` | `Serving on http://127.0.0.1:5050` |
| 2: Dashboard | `source .venv/bin/activate` then `python run_dashboard.py` | `Serving on http://127.0.0.1:5051` |
| 3: Tunnel | `ngrok http --url=https://YOUR-STATIC-DOMAIN.ngrok-free.dev 5050` | `Forwarding https://YOUR-STATIC-DOMAIN.ngrok-free.dev -> http://localhost:5050` |

Start the API before ngrok. The port in the ngrok command must be **5050**, never 5051.

**Quick checks (Terminal 4):**

```bash
curl -s https://YOUR-STATIC-DOMAIN.ngrok-free.dev/api/health
# expected: {"ok":true,"status":"ok"}

curl -s -o /dev/null -w "%{http_code}\n" https://YOUR-STATIC-DOMAIN.ngrok-free.dev/api/reservations/ML-1001
# expected: 401 (no token)

curl -s -o /dev/null -w "%{http_code}\n" https://YOUR-STATIC-DOMAIN.ngrok-free.dev/
# expected: 404 (dashboard not reachable)
```

Then open http://127.0.0.1:5051 in the browser. That's the dashboard, local only.

**Recovery:**
- **"address already in use":** `lsof -i :5050` (or `:5051`) shows the process ID. If it's an old copy of this app, stop it with `kill <PID>`.
- **ngrok says the endpoint is already online:** another ngrok session is running. Close it, or find it with `pgrep -l ngrok`.
- **Health returns a ngrok error page (ERR_NGROK_8012):** the tunnel is up but nothing is listening on 5050. Start Terminal 1.

**When stopping:** press `Ctrl+C` in the ngrok terminal first. That closes the public URL. Then stop the API and the dashboard. Run `python manage.py reset-dev-db --yes` only after both servers are stopped, and only when you want fresh demo data.

## Dashboard versions and assets

**Final state (2026-12-13):** v3 is live on port 5051. Kerem reviewed it, approved it as the final design and activated it by restarting the dashboard. Assets are served from `static/v3/` (`moveline.css`, `moveline.js`, `favicon.svg`), selected by `ASSET_VERSION` in `moveline/dashboard/__init__.py`. The v1 and v2 asset files were retired from the repository after activation. Nothing referenced them, and the live dashboard kept serving v3 afterwards.

**Why the version folder exists:** with debug off, a running dashboard holds its compiled templates in memory but reads static files from disk on every request. Shipping a visual change under a new folder means a process still on old templates keeps getting matching old assets until it's restarted. For a future visual release:
1. Load every page of the running dashboard once (its cache then holds every template).
2. Put the new assets in `static/v4/` and set `ASSET_VERSION = "v4"`.
3. Test on a separate port against a snapshot copy of the database.
4. Restart the dashboard to activate.

**Rolling back:** v1 is in commit `3909a23` ("Implement MoveLine operations dashboard"). v2 was never committed on its own: v2 and v3 landed together in `b898b90` ("Complete MoveLine dashboard and project documentation"), so the only earlier dashboard Git can restore is v1. To go back to it on a branch, run `git switch -c dashboard-v1` and then `git checkout 3909a23 -- moveline/dashboard tests/test_dashboard.py`. Then delete `moveline/dashboard/static/v3/` and `moveline/dashboard/charts.py`, which v1 doesn't have and `checkout` leaves behind. Run the tests, then restart the dashboard.

## Terminology

| Term | Meaning in this project |
|---|---|
| Webhook tool | A Bland agent tool that makes an HTTP request to our server mid-conversation and gives the agent selected fields from the reply |
| Integration API | The Flask app on port 5050 that Bland calls. Registers `/api/*` only. |
| App factory | A function (`create_api_app`, `create_dashboard_app`) that builds a configured Flask app. Two factories mean two independent apps. |
| WSGI / waitress | WSGI is Python's web server interface. Waitress is a production WSGI server, used instead of Flask's dev server so no debugger can be exposed. |
| Tunnel (ngrok) | A process that opens an outbound connection to ngrok's edge and forwards public HTTPS traffic to a local port. No router or firewall changes are needed. |
| Static domain | A fixed ngrok hostname (`YOUR-STATIC-DOMAIN.ngrok-free.dev`) that stays the same across restarts |
| ngrok inspector | A local web UI at 127.0.0.1:4040 that records tunneled requests, including headers. Useful for debugging, but it shows the token. |
| Shared-secret auth | Every request carries `X-Moveline-Token`. The server compares it in constant time (`hmac.compare_digest`) to avoid timing leaks. |
| Bland secret | A value stored in Bland and referenced by name (`moveline_api_token`), so tool configs never contain the raw token |
| Response wrapper | Bland's envelope around our reply: `$.data.rest_api_get_data` (body) and `$.data.rest_api_get_status` (HTTP status) |
| JSONPath | The path syntax (`$.data.rest_api_get_data.reservation.status`) used to pick fields out of the response |
| Output mapping | Choosing which response fields reach the agent. Unmapped fields are invisible to Alex. |
| Agent-generated input | A tool parameter the model fills from the conversation (here, `booking_id`) |
| Idempotent | Repeating the request produces the same end state. It's what makes retries safe. |
| `BEGIN IMMEDIATE` | A SQLite transaction that takes the write lock up front, so concurrent writers queue instead of interleaving |
| WAL mode | SQLite write-ahead logging, so readers (the dashboard) don't block the writer (the API) |
| Partial unique index | A uniqueness rule that applies only to some rows (here, open escalations). It blocks duplicates at the database level. |
| Business timezone | America/New_York. Slots are local wall-clock times; audit timestamps are UTC. |
| Reschedule cutoff | 24 hours. A pickup inside it can't be changed automatically and becomes an escalation. |
| CSP | Content Security Policy. The dashboard allows scripts and styles only from its own `/static/`. It also blocks inline `style="..."` attributes, which is why chart sizes are SVG attributes or `.pct-N` classes. |
| Knowledge base / Search sources | Documents indexed inside Bland. Alex queries them with the built-in Search sources tool for policy questions. Booking facts never come from there. |
| Inbound number / callback test | A Bland phone number that answers calls with Alex. A callback test has Bland call you; an inbound test is you dialing the number. |
| Template cache | With debug off, Jinja compiles each template once per process and keeps it. Edits take effect only after a restart. Static files are read from disk on every request. |
| Asset fingerprinting (here: new filenames) | Shipping changed CSS/JS under new names, so pages still on the old markup keep loading the old assets |
| Derived metric | A number computed from stored rows (a count, a sum or a percentage), with its definition shown in the interface |
| Asset version folder | `static/v3/` plus `ASSET_VERSION`. Each visual release gets its own folder, so a process still running old templates keeps loading old assets. |
| Provenance labeling | Showing where a piece of text came from. Here, AI-generated summaries (indigo, dashed, labeled) are visually distinct from the booking record (white, solid, "Booking on file"). |
| Sticky in a scroll container | `position: sticky` sticks relative to the nearest scrolling ancestor. The schedule board scrolls inside its card, so its header row and date column stick there. |
| Roving tabindex | One element in a group has `tabindex="0"` and the rest `-1`. Tab enters the group once, and the arrow keys move within it. Used for chart days. |
| Dense grid packing | `grid-auto-flow: dense` lets a later, smaller card fill a gap left earlier in the grid. Used to pair cards at laptop widths. |
| Unsafe port | A port browsers refuse to load (5060 and 5061 are SIP). Chrome shows `ERR_UNSAFE_PORT`. |

## Troubleshooting log

| Date | Symptom | Cause | Fix | Lesson |
|---|---|---|---|---|
| 2026-12-12 | A test failed on capacity for the d+6 13:00 slot | The assertion counted a cancelled booking (ML-1005) | Filtered the assertion by booking ID. The app was correct. | Tests can be wrong too. Check the rule before changing code. |
| 2026-12-12 | Template edits didn't appear in the dashboard | Templates are cached when debug mode is off | Restart the dashboard after template edits | No debug mode is a deliberate security choice, and it has this cost |
| 2026-12-12 | Close button and detail panel misplaced at 1024px | The layout reflowed the panel below the fold | Positioned `.detail` relative and moved it first in the narrow layout | Check screenshots at more than one width |
| 2026-12-12 | ngrok authtoken check reported "missing" | The space in "Application Support" broke the unquoted path | Quoted the path. The token was present, with 600 permissions. | Quote paths on macOS |
| 2026-12-12 | Verification script was flagged | It used `rm -f` on a temp folder | Rewrote it to use a fresh `mktemp -d` folder and delete nothing | Read-only checks shouldn't include deletion |
| 2026-12-12 | Bland builder test returned HTTP 500 | No test value for `booking_id` was entered | Entered `ML-1001`, which returned 200 | Likely a Bland-side error. Our API returns 404 or 400 for a bad ID, and 500 only on an unexpected exception. Check the API terminal to see whether a request arrived. |
| 2026-12-13 | Alex implied staff were notified about an escalation | The prompt didn't constrain wording enough; the API `note` says the opposite | Added prompt instructions (reported improvement) | Backend wording can't control what the model says; validate over many calls |
| 2026-12-13 | An escalation summary misstated the current pickup (ESC-00003) | The model mixed up the current and requested windows | Dashboard now shows the booking on file beside the summary | Treat model-written text as untrusted; show the source of truth next to it |
| 2026-12-13 | Headless screenshots failed on port 5061 | Chrome blocks 5061 (SIP) as an unsafe port | Ran the test dashboard on 5071 | Choose test ports outside browsers' blocked list |
| 2026-12-13 | 390px screenshots looked clipped | Headless Chrome on macOS lays out at least 500px wide | Verified at 500px; narrower is unverified | Know your tool's limits before trusting a screenshot |
| 2026-12-13 | Activity page returned 500 in tests | A dict key named `items` collided with `dict.items` in Jinja | Renamed the key to `events` | Avoid dict keys that shadow methods in templates |
| 2026-12-13 | Overview titles split booking IDs across lines ("ML-" then "1008") | Chrome allows a line break after a hyphen, and the relative time squeezed the title | Moved the time to its own line | Give IDs room, or keep them out of tight flex rows |
| 2026-12-13 | Mobile nav bar grew to about 470px on short pages | A one-column grid with `min-height: 100vh` stretched both rows | `grid-template-rows: auto 1fr` | When a grid has a min height, say which row takes the extra space |
| 2026-12-13 | The Escalation column clipped with the detail panel open | Six columns didn't fit next to a 420px panel | Status and rescheduling now share one stacked cell | Test tables at their narrowest real width, not the full page |
| 2026-12-13 | `manage.py demo-status` printed "Mon 02:49 AM" on Sunday evening | `settings.now()` returns UTC, and the new command formatted it without converting | `.astimezone(settings.tz)`, plus a test that the header shows business time | Aware datetimes compare correctly in any zone, but display needs an explicit conversion |
| 2026-12-13 | The demo script assumed any second escalation for ML-1008 would be a duplicate | Duplicates are matched on booking **and reason** | Reworded scenario E so Alex picks `urgent_departure`, and noted the risk | Read the rule in code before scripting a demo around it |

## Test results log

| Date | Test | Result | Kind |
|---|---|---|---|
| 2026-12-12 | `python -m pytest` | 87 passed (48 backend, 39 dashboard) | Automated, temporary databases |
| 2026-12-12 | Concurrency: 4 threads racing for one spot | 1 success, 3 `slot_full`, in 5 of 5 runs | Automated |
| 2026-12-12 | Two-service smoke test: API reschedule and escalation shown in the dashboard | Passed. Auto-refresh was confirmed in headless Chrome. | Manual, local |
| 2026-12-12 | Token absent from dashboard pages and assets | 0 of 7 contained it | Manual, local |
| 2026-12-12 | Public health via ngrok | 200 `{"ok":true,"status":"ok"}` | Live |
| 2026-12-12 | Public requests without a token, with a wrong token, and availability without a token | 401 for all three | Live |
| 2026-12-12 | Public authenticated lookup ML-1001 | 200, Maya, confirmed, Dec 17 10 AM to 12 PM, eligible, no open escalation | Live |
| 2026-12-12 | 9 dashboard paths through the tunnel, with a token | 404 JSON for all | Live |
| 2026-12-12 | Token in public responses | 0 of 19 files | Live |
| 2026-12-12 | Bland builder: `lookup_reservation` with no input | HTTP 500 | Live, Bland |
| 2026-12-12 | Bland builder: `lookup_reservation` ML-1001 | 200 in 450 ms, data under `$.data.rest_api_get_data` | Live, Bland |
| 2026-12-13 | All four tools in Bland development chat (lookup, invalid booking, availability, reschedule after confirmation, cutoff, urgent escalation, duplicate) | Working | Reported, manual |
| 2026-12-13 | Callback test and direct inbound call to the free Bland number | Working | Reported, manual |
| 2026-12-13 | Database records from those tests | 2 reschedules (ML-1001), 3 urgent escalations (ESC-00002 to 00004), each with an `activity_log` row | Verified, read-only snapshot |
| 2026-12-13 | `python -m pytest` after the dashboard redesign | 106 passed (87 existing + 19 new) | Automated, temporary databases |
| 2026-12-13 | Redesign screenshots of every page at 1440, 1024 and 500px against a snapshot copy, on a separate port | Layout issues found and fixed (segmented control padding, compact change layout, card balance) | Manual review of automated screenshots |
| 2026-12-13 | Redesign in headless Chrome for 20 s | Auto-refresh ran ("Updated" with seconds), tooltip node present, no CSP or script errors logged | Automated |
| 2026-12-13 | `python -m pytest` after the v3 refinement | 119 passed (106 existing + 13 new; one v2 copy assertion updated) | Automated, temporary databases |
| 2026-12-13 | v3 screenshots of every page at 1440, 1100 and 500px, plus the standalone reservation page, not-found, empty queue, 404, next week, and hash-scrolled detail and ticket, against a snapshot copy on port 5071 | Issues found and fixed: wrapped IDs, clipped column, stretched mobile nav, comma spacing, duplicate status, card balance at 1100px | Manual review of automated screenshots |
| 2026-12-13 | v3 in headless Chrome for 20 s on five pages | Auto-refresh ran on all five, no CSP or script errors logged | Automated |
| 2026-12-13 | Text contrast of v3 color pairs (14 pairs) | All at least 4.6:1 (WCAG AA) | Computed |
| 2026-12-13 | Running v2 dashboard during v3 work | Kept serving v2 assets throughout; not restarted | Verified, read-only GET |
| 2026-12-13 | External tester calling the agent | Concluded | Reported |
| 2026-12-13 | v3 activated on 5051 (by Kerem); read-only checks of all five pages and both v3 assets | All 200; pages link `static/v3/` | Verified, read-only GET |
| 2026-12-13 | API and tunnel after activation: local health, lookup with and without token, public health, public lookup with and without token, public dashboard path | ok / 200 / 401 / ok / 200 / 401 / 404 | Verified, read-only |
| 2026-12-13 | `python -m pytest` at project completion | 120 passed (adds `demo-status` read-only test) | Automated, temporary databases |
| 2026-12-13 | Secret scan: live API token and ngrok authtoken in 63 working-tree files, the staging area and all 3 commits; generic key patterns; sensitive file types in history | 0 hits. One generic match was the `.env.example` placeholder. No `.env`, database or key file was ever committed. | Automated |
| 2026-12-13 | `.gitignore` checked with `git check-ignore` against 23 representative paths | Credentials, databases, venvs, caches, logs, backups and local settings ignored; added logs and backups | Automated |

**Not verified by Claude:** conversation content, call audio and Bland-side logs (none are in the repository), and whether Alex receives our `error.code` on 4xx responses. The reported results above are yours; the database rows corroborate the writes.

## Explaining a feature (template)

For each tool, be able to cover five points. `lookup_reservation` is filled in as the model:

- **User problem:** a customer wants to know when their pickup is, or whether it can move.
- **Data flow:** Alex, then a Bland webhook, then ngrok, then `GET /api/reservations/<id>`, then `reservations.lookup_reservation()`, then SQLite. The response returns through Bland's wrapper to the mapped fields.
- **Key design decision:** the backend computes `reschedule.eligible`, so the agent never applies the cutoff rule itself.
- **Failure handling:** 400 for a malformed ID, 404 for an unknown one, 401 for a bad token. Each comes with a stable `error.code`.
- **Limitation:** a booking ID alone is not identity verification.
