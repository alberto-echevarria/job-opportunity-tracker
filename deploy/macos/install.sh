#!/bin/sh
# Installs the two macOS launchd agents for this checkout:
#   com.jobtracker.run  - scan at 07:40 and 17:40 (and once at login)
#   com.jobtracker.web  - web app always on at http://127.0.0.1:8088
# Usage: sh deploy/macos/install.sh            (from the project folder)
#        sh deploy/macos/install.sh uninstall
set -e
DIR="$(cd "$(dirname "$0")/../.." && pwd)"
PY="$DIR/.venv/bin/python"
LA="$HOME/Library/LaunchAgents"
UIDN="$(id -u)"

if [ "$1" = "uninstall" ]; then
  for L in com.jobtracker.run com.jobtracker.web; do
    launchctl bootout "gui/$UIDN/$L" 2>/dev/null || true
    rm -f "$LA/$L.plist"
  done
  echo "Removed both agents."
  exit 0
fi

[ -x "$PY" ] || { echo "No virtualenv at $DIR/.venv - run: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"; exit 1; }
mkdir -p "$LA" "$DIR/logs"

cat > "$LA/com.jobtracker.run.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.jobtracker.run</string>
  <key>ProgramArguments</key><array>
    <string>$PY</string><string>-m</string><string>jobtracker</string><string>run</string></array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>StartCalendarInterval</key><array>
    <dict><key>Hour</key><integer>7</integer><key>Minute</key><integer>40</integer></dict>
    <dict><key>Hour</key><integer>17</integer><key>Minute</key><integer>40</integer></dict></array>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$DIR/logs/run.log</string>
  <key>StandardErrorPath</key><string>$DIR/logs/run.log</string>
</dict></plist>
PLIST

cat > "$LA/com.jobtracker.web.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.jobtracker.web</string>
  <key>ProgramArguments</key><array>
    <string>$PY</string><string>-m</string><string>jobtracker</string><string>serve</string>
    <string>--port</string><string>8088</string></array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$DIR/logs/web.log</string>
  <key>StandardErrorPath</key><string>$DIR/logs/web.log</string>
</dict></plist>
PLIST

for L in com.jobtracker.run com.jobtracker.web; do
  launchctl bootout "gui/$UIDN/$L" 2>/dev/null || true
  launchctl bootstrap "gui/$UIDN" "$LA/$L.plist"
done
echo "Installed. Scans: 07:40, 17:40 and at login. Web app: http://127.0.0.1:8088"
echo "Project folder: $DIR"
