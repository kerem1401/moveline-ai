# Credential rotation: `MOVELINE_API_TOKEN`

Rotate the shared API token that Bland sends in `X-Moveline-Token`.

**Why now:** the current token was used throughout testing. It has been visible in the ngrok inspector (which records request headers), and it entered an AI coding session's context once through an editor selection. Nothing indicates misuse, but it should be replaced before the project is shared.

**Scope:**
- **Changes:** one value in `.env` and the Bland secret `moveline_api_token`.
- **Restarts:** only the integration API. Neither the dashboard (which never uses the token), ngrok nor the database is touched.
- **Out of scope:** the ngrok authtoken. It lives in ngrok's own config, outside this repository, and wasn't exposed.

**Downtime:** from the moment Bland's secret changes (step 4) until the API restarts (step 5), Alex's tool calls get 401. Keep that gap under a minute, and don't rotate during a call.

**Rule throughout:** the token is never printed. It moves through the clipboard only.

## Before you start

- No demo or test calls in progress.
- Bland open in the browser at All agents > Tools > Secrets, with `moveline_api_token` visible.
- Two Terminal tabs in `~/Developer/moveline-ai`: the one running the API, and a free one for commands.

## Steps

1. **Free tab: back up `.env`.** The backup is ignored by Git (`.env.*`).
   ```bash
   cd ~/Developer/moveline-ai
   cp .env .env.bak-rotation
   ```
2. **Generate the new token straight into the clipboard.** Nothing is shown.
   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(32), end='')" | pbcopy
   ```
3. **Write it into `.env` from the clipboard.** Nothing is shown.
   ```bash
   python3 - <<'EOF'
   import re, subprocess, pathlib
   new = subprocess.run(["pbpaste"], capture_output=True, text=True).stdout.strip()
   assert len(new) >= 32 and re.fullmatch(r"[A-Za-z0-9_-]+", new), "clipboard does not hold a fresh token"
   p = pathlib.Path(".env")
   text, n = re.subn(r"(?m)^MOVELINE_API_TOKEN=.*$", "MOVELINE_API_TOKEN=" + new, p.read_text())
   assert n == 1, "expected exactly one MOVELINE_API_TOKEN line"
   p.write_text(text)
   print("Updated .env (token not shown).")
   EOF
   ```
   Expect `Updated .env (token not shown).`
4. **Browser, Bland:** edit the `moveline_api_token` secret, select its current value, paste with `Cmd+V`, and save. The four tools reference the secret by name, so they don't need edits.
5. **API tab:** press `Ctrl+C`, then:
   ```bash
   python run_api.py
   ```
   Expect `Serving on http://127.0.0.1:5050`. Leave ngrok running.
6. **Free tab: verify.** This prints status codes only.
   ```bash
   NEW=$(grep '^MOVELINE_API_TOKEN=' .env | cut -d= -f2-)
   OLD=$(grep '^MOVELINE_API_TOKEN=' .env.bak-rotation | cut -d= -f2-)
   U=https://YOUR-STATIC-DOMAIN.ngrok-free.dev/api/reservations/ML-1001
   echo "new token: $(curl -s -o /dev/null -w '%{http_code}' -H "X-Moveline-Token: $NEW" $U)  (expect 200)"
   echo "old token: $(curl -s -o /dev/null -w '%{http_code}' -H "X-Moveline-Token: $OLD" $U)  (expect 401)"
   echo "no token:  $(curl -s -o /dev/null -w '%{http_code}' $U)  (expect 401)"
   unset NEW OLD
   ```
7. **Browser, Bland:** run the `lookup_reservation` builder test with `ML-1001`. Expect HTTP 200 with Maya Chen's booking. Optionally, send one chat message to Alex asking about ML-1001.
8. **Clean up.**
   ```bash
   pbcopy < /dev/null        # clear the clipboard
   rm .env.bak-rotation      # only after steps 6 and 7 pass; it holds the old, now-invalid token
   ```
   Optionally restart ngrok so the inspector at 127.0.0.1:4040 drops its history of old headers.

## If something goes wrong

| Symptom | Cause | Fix |
|---|---|---|
| Step 3 says "clipboard does not hold a fresh token" | Something else was copied after step 2 | Repeat step 2, then step 3 |
| Step 6: new token gets 401 | The API wasn't restarted, or `.env` wasn't updated | Restart the API (step 5). Check that `grep -c '^MOVELINE_API_TOKEN=' .env` prints `1`. |
| Step 6: old token gets 200 | The API is still running with the old value | Restart the API |
| Step 7: Bland gets 401 but curl gets 200 | Bland's secret has a different value | Repeat step 2 (new token into the clipboard). Write it to `.env` (step 3) and to Bland (step 4), then restart the API (step 5). |
| You need to undo the rotation | | `cp .env.bak-rotation .env`, restart the API, then put the old value back in Bland: `grep '^MOVELINE_API_TOKEN=' .env \| cut -d= -f2- \| tr -d '\n' \| pbcopy` and paste it into the secret. |

## Afterwards

- Record the date in the test log in [STUDY_GUIDE.md](STUDY_GUIDE.md#test-results-log), without the value.
- The old token stays in this repository's Git history only if it was ever committed. A scan on 2026-12-13 found it in no commit.
