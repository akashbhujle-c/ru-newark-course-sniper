#!/bin/bash
# RU-Newark Course Sniper — one-click installer for macOS.
# Installs to ~/ru-sniper (outside iCloud), sets up Python packages, tests the live
# Rutgers connection, and starts Course Sniper in the background (it also starts at login).
HERE="$(cd "$(dirname "$0")" && pwd)"
LOG="$HERE/ru-sniper-setup-log.txt"
APP="$HOME/ru-sniper"
exec > >(tee "$LOG") 2>&1
echo "=== Course Sniper setup $(date) ==="
echo "macOS $(sw_vers -productVersion) $(uname -m)"

# 1. Find Python 3.10+
PY=""
for c in /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/3.1[0-9]/bin/python3 $(command -v python3); do
  [ -x "$c" ] || continue
  if "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' 2>/dev/null; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  echo "STATUS: NEED_PYTHON"
  echo "Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/ then double-click this installer again."
  open "https://www.python.org/downloads/macos/"
  read -r -p "Press Enter to close…"; exit 1
fi
echo "Python: $PY ($("$PY" --version))"

# 2. Copy app files (keeps your existing .env and database)
ZIP="$HERE/ru-newark-course-sniper.zip"
TMP="$(mktemp -d)"
unzip -q -o "$ZIP" -d "$TMP" || { echo "STATUS: FAIL unzip"; exit 1; }
mkdir -p "$APP"
rsync -a --exclude ".env" --exclude "backend/data" --exclude ".venv" "$TMP/ru-sniper/" "$APP/"
[ -f "$APP/.env" ] || cp "$APP/.env.example" "$APP/.env"
chmod +x "$APP/start-mac.command"
xattr -dr com.apple.quarantine "$APP" 2>/dev/null
rm -rf "$TMP"
echo "Installed to $APP"

# 3. Python packages
cd "$APP"
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/python -m pip install -q --upgrade pip
.venv/bin/python -m pip install -q -r backend/requirements.txt && echo "Packages installed" || { echo "STATUS: FAIL pip"; read -r; exit 1; }

# 4. Live Rutgers test
cd "$APP/backend"
echo "--- Live Rutgers test ---"
../.venv/bin/python -m app.cli live-test --query "computer" --index 04624 || echo "STATUS: LIVE_TEST_FAILED"

# 5. Run in background + start at login (LaunchAgent)
PLIST="$HOME/Library/LaunchAgents/edu.newark.coursesniper.plist"
mkdir -p "$HOME/Library/LaunchAgents" "$APP/logs"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>edu.newark.coursesniper</string>
  <key>ProgramArguments</key><array><string>$APP/.venv/bin/python</string><string>run.py</string><string>--no-browser</string></array>
  <key>WorkingDirectory</key><string>$APP/backend</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$APP/logs/server.log</string>
  <key>StandardErrorPath</key><string>$APP/logs/server.log</string>
</dict></plist>
PL
launchctl bootout gui/$(id -u) "$PLIST" 2>/dev/null
launchctl bootstrap gui/$(id -u) "$PLIST" && echo "Background service installed"

# 6. Wait for it to come up
for i in $(seq 1 30); do curl -sf http://127.0.0.1:8000/api/health >/dev/null && break; sleep 1; done
if curl -sf http://127.0.0.1:8000/api/health >/dev/null; then
  echo "Server: running at http://localhost:8000"
  curl -s -X POST http://127.0.0.1:8000/api/notifications/test -H 'content-type: application/json' -d '{"channels":["desktop"]}'; echo
  echo "STATUS: OK"
  open "http://localhost:8000"
else
  echo "STATUS: SERVER_NOT_RESPONDING"; tail -40 "$APP/logs/server.log"
fi
# tidy up loose copies from an earlier attempt
for f in "Install Course Sniper.command" "Stop Course Sniper.command" "ru-newark-course-sniper.zip"; do
  [ "$HERE" != "$HOME/Documents" ] && [ -f "$HOME/Documents/$f" ] && rm -f "$HOME/Documents/$f"
done
echo "=== done $(date) ==="
echo
echo "Course Sniper is running in the background. You can close this window."
