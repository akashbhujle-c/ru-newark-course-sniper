#!/bin/bash
# Puts Course Sniper on Fly.io (24/7), copies your settings + watched sections there,
# sends a test email, then turns off the copy on this Mac so alerts aren't doubled.
# Secrets (Gmail App Password) go straight from ~/ru-sniper/.env to Fly — never shown.
HERE="$(cd "$(dirname "$0")" && pwd)"
LOG="$HERE/cloud-setup-log.txt"
APP_DIR="$HOME/ru-sniper"
exec > >(tee "$LOG") 2>&1
echo "=== Cloud setup $(date) ==="
fail() { echo "STATUS: FAIL $1"; echo; read -r -p "Press Enter to close…"; exit 1; }
[ -f "$APP_DIR/.env" ] || fail "no ~/ru-sniper/.env (run Install Course Sniper first)"
cd "$APP_DIR" || fail "no ~/ru-sniper"

# 1. Fly command-line tool
export FLYCTL_INSTALL="$HOME/.fly"; export PATH="$FLYCTL_INSTALL/bin:$PATH"
if ! command -v flyctl >/dev/null; then
  echo "Installing Fly's command-line tool…"
  curl -fsSL https://fly.io/install.sh | sh || fail "flyctl install"
fi
echo "flyctl: $(flyctl version 2>/dev/null | head -1)"

# 2. Sign in (opens your browser the first time)
if ! flyctl auth whoami >/dev/null 2>&1; then
  echo; echo ">>> Your browser will open. Sign in to Fly.io there, then come back to this window."
  flyctl auth login || fail "fly sign-in"
fi
echo "Signed in to Fly as: $(flyctl auth whoami 2>/dev/null)"

# 3. App + storage (re-uses the same app on later runs)
STATE="$APP_DIR/.cloud-app"
if [ -f "$STATE" ]; then APP="$(cat "$STATE")"; else APP="ru-sniper-$(LC_ALL=C tr -dc 'a-z0-9' </dev/urandom | head -c 6)"; fi
if ! flyctl status --app "$APP" >/dev/null 2>&1; then
  flyctl apps create "$APP" --org personal || fail "create app (is a payment card added on fly.io → Billing?)"
fi
echo "$APP" > "$STATE"
echo "App name: $APP"
if ! flyctl volumes list --app "$APP" 2>/dev/null | grep -q sniper_data; then
  flyctl volumes create sniper_data --size 1 --region iad --app "$APP" --yes || fail "create storage"
fi

# 4. Secrets: email settings from your local .env + a dashboard password
PWFILE="$APP_DIR/CLOUD-LOGIN.txt"
if [ -f "$PWFILE" ]; then DASH_PW="$(grep '^Password:' "$PWFILE" | cut -d' ' -f2)"; fi
[ -n "$DASH_PW" ] || DASH_PW="$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 16)"
{
  grep -E '^(SMTP_HOST|SMTP_PORT|SMTP_USERNAME|SMTP_PASSWORD|SMTP_FROM|SMTP_USE_SSL|EMAIL_TO)=' .env | grep -v '=$'
  echo "DASHBOARD_PASSWORD=$DASH_PW"
} | flyctl secrets import --stage --app "$APP" >/dev/null || fail "save secrets"
echo "Secrets saved on Fly (values not shown)"

# 5. Build + deploy (Fly builds it on their servers), one machine only
flyctl deploy --app "$APP" --remote-only --ha=false || fail "deploy"
URL="https://$APP.fly.dev"

# 6. Wait for it
for i in $(seq 1 60); do curl -sf "$URL/api/health" >/dev/null && break; sleep 3; done
curl -sf "$URL/api/health" >/dev/null || fail "cloud app not responding"
echo "Cloud app is up: $URL"

# 7. Copy preferences + watched sections from this Mac, then send a test email
DASH_PW="$DASH_PW" URL="$URL" "$APP_DIR/.venv/bin/python" - <<'PY' || fail "copy settings"
import base64, json, os, ssl, urllib.request
try:
    import certifi; CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:
    CTX = ssl.create_default_context()
URL, PW = os.environ["URL"], os.environ["DASH_PW"]
AUTH = "Basic " + base64.b64encode(f"sniper:{PW}".encode()).decode()
def call(base, path, method="GET", body=None, auth=True):
    req = urllib.request.Request(base + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", **({"Authorization": AUTH} if auth else {})})
    try:
        with urllib.request.urlopen(req, timeout=60, context=CTX if base.startswith("https") else None) as r: return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"null")
local = "http://127.0.0.1:8000"
try:
    _, lp = call(local, "/api/preferences", auth=False); _, lw = call(local, "/api/watches", auth=False)
except Exception as e:
    print("Local Course Sniper not reachable, using saved defaults:", e)
    lp = {"preferences": {"email_to": "", "poll_seconds": 30}}; lw = []
p = lp["preferences"]
prefs = {"channels": {"email": True, "desktop": False, "discord": False, "telegram": False, "sms": False},
         "poll_seconds": p.get("poll_seconds") or 30, "notify_if_open_on_add": p.get("notify_if_open_on_add", True)}
if p.get("email_to"): prefs["email_to"] = p["email_to"]
s, r = call(URL, "/api/preferences", "PUT", prefs); print("Preferences copied:", s)
for w in lw:
    s, r = call(URL, "/api/watches", "POST", {"year": w["year"], "term": w["term"], "index": w["section_index"]})
    if s in (200, 201): print(f"  watching {r['course_string']} sec {r['section_number']} ({w['section_index']}) — {r['status']}")
    elif s == 409: print(f"  already watching {w['section_index']}")
    else: print(f"  could not add {w['section_index']}: {s} {r}")
s, r = call(URL, "/api/notifications/test", "POST", {"channels": ["email"]})
ok = s == 200 and r["results"]["email"]["ok"]
print("Test email:", r["results"]["email"]["detail"] if s == 200 else (s, r))
_, st = call(URL, "/api/status"); print(f"Cloud monitor running={st['running']} every {st['poll_seconds']}s, {st['active_count']} section(s)")
raise SystemExit(0 if ok else 2)
PY

# 8. Save login, turn off the Mac copy (prevents duplicate emails)
printf "Course Sniper (cloud)\nAddress: %s\nUsername: anything (e.g. sniper)\nPassword: %s\n" "$URL" "$DASH_PW" > "$PWFILE"
chmod 600 "$PWFILE"
launchctl bootout gui/$(id -u) "$HOME/Library/LaunchAgents/edu.newark.coursesniper.plist" 2>/dev/null
rm -f "$HOME/Library/LaunchAgents/edu.newark.coursesniper.plist"
echo "Mac copy turned off (the cloud copy does the checking now)."
echo "Dashboard login saved in ~/ru-sniper/CLOUD-LOGIN.txt"
echo "STATUS: OK $URL"
echo "=== done $(date) ==="
open "$URL"
echo; echo "All set. You can close this window."
