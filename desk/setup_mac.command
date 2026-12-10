#!/bin/bash
# Neck Lab desk helper for macOS: installs into ~/Library/Application Support/NeckLabDesk and starts at login.
set -e
DEST="$HOME/Library/Application Support/NeckLabDesk"
HERE="$(cd "$(dirname "$0")" && pwd)"
command -v python3 >/dev/null || { echo "Install Python from https://www.python.org/downloads/ first."; exit 1; }
mkdir -p "$DEST"; cp "$HERE"/*.py "$HERE"/requirements.txt "$DEST"/
python3 -m venv "$DEST/venv"
"$DEST/venv/bin/pip" install --quiet --upgrade pip
"$DEST/venv/bin/pip" install --quiet -r "$DEST/requirements.txt"
PL="$HOME/Library/LaunchAgents/com.necklab.desk.plist"
cat > "$PL" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.necklab.desk</string>
<key>ProgramArguments</key><array><string>$DEST/venv/bin/python</string><string>$DEST/neck_lab_desk.py</string></array>
<key>RunAtLoad</key><true/><key>KeepAlive</key><true/>
</dict></plist>
PLIST
launchctl unload "$PL" 2>/dev/null || true
launchctl load "$PL"
echo "Done. The helper runs now and at every login. macOS will ask for camera access if you turn on webcam tracking."
