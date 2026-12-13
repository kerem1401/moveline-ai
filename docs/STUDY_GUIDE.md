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
| CSP | Content Security Policy. The dashboard allows scripts and styles only from its own `/static/`. |

## Troubleshooting log

| Date | Symptom | Cause | Fix | Lesson |
|---|---|---|---|---|
| 2026-12-12 | A test failed on capacity for the d+6 13:00 slot | The assertion counted a cancelled booking (ML-1005) | Filtered the assertion by booking ID. The app was correct. | Tests can be wrong too. Check the rule before changing code. |
| 2026-12-12 | Template edits didn't appear in the dashboard | Templates are cached when debug mode is off | Restart the dashboard after template edits | No debug mode is a deliberate security choice, and it has this cost |
| 2026-12-12 | Close button and detail panel misplaced at 1024px | The layout reflowed the panel below the fold | Positioned `.detail` relative and moved it first in the narrow layout | Check screenshots at more than one width |
| 2026-12-12 | ngrok authtoken check reported "missing" | The space in "Application Support" broke the unquoted path | Quoted the path. The token was present, with 600 permissions. | Quote paths on macOS |
| 2026-12-12 | Verification script was flagged | It used `rm -f` on a temp folder | Rewrote it to use a fresh `mktemp -d` folder and delete nothing | Read-only checks shouldn't include deletion |
| 2026-12-12 | Bland builder test returned HTTP 500 | No test value for `booking_id` was entered | Entered `ML-1001`, which returned 200 | Likely a Bland-side error. Our API returns 404 or 400 for a bad ID, and 500 only on an unexpected exception. Check the API terminal to see whether a request arrived. |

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
| Pending | Bland builder: `lookup_reservation` ML-9999 | Not yet run | |

**Not verified yet:** API log lines for the Bland calls (they're visible only in the user's terminal), non-2xx handling in Bland, the other three tools, and any end-to-end conversation with Alex.

## Explaining a feature (template)

For each tool, be able to cover five points. `lookup_reservation` is filled in as the model:

- **User problem:** a customer wants to know when their pickup is, or whether it can move.
- **Data flow:** Alex, then a Bland webhook, then ngrok, then `GET /api/reservations/<id>`, then `reservations.lookup_reservation()`, then SQLite. The response returns through Bland's wrapper to the mapped fields.
- **Key design decision:** the backend computes `reschedule.eligible`, so the agent never applies the cutoff rule itself.
- **Failure handling:** 400 for a malformed ID, 404 for an unknown one, 401 for a bad token. Each comes with a stable `error.code`.
- **Limitation:** a booking ID alone is not identity verification.
