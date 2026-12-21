#!/bin/sh
# End-to-end: real brain (fake provider) + terminal-velocity-client in background mode + FixtureApp.
# Types "Jev" into FixtureApp's search field and presses Search through the
# brain's command path, then reads the result back over AX. Injects input
# only into FixtureApp; never moves the real pointer.
#
#   PYTHON=/path/to/venv/python app/scripts/e2e_background.sh
#
# Needs: Python with the brain's deps (websockets, pillow), a debug build
# (swift build --product terminal-velocity-client) and build/FixtureApp.app (scripts/bundle.sh).
set -eu
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
APP="$ROOT/app"
PY="${PYTHON:-python3}"
TERMINAL_VELOCITY_CLIENT="$APP/.build/debug/terminal-velocity-client"
LOG="${E2E_LOG:-$ROOT/.scratch/e2e}"
mkdir -p "$LOG"
cleanup() {
  [ -n "${CLIENTPID:-}" ] && kill "$CLIENTPID" 2>/dev/null || true
  [ -n "${BRAINPID:-}" ] && kill "$BRAINPID" 2>/dev/null || true
  pkill -x FixtureApp 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "== brain: terminal-velocity serve --provider fake:scripted --decider local"
PYTHONPATH="$ROOT/src" "$PY" -c 'import sys; from terminal_velocity.cli import main; sys.exit(main())' \
  serve --port 8865 --provider fake:scripted --decider local >"$LOG/brain.log" 2>&1 &
BRAINPID=$!
sleep 2

echo "== FixtureApp (opened in the background, never activated)"
pkill -x FixtureApp 2>/dev/null || true
open -g -n "$APP/build/FixtureApp.app"
sleep 2
FIELD="$("$TERMINAL_VELOCITY_CLIENT" locate --app FixtureApp --id search-field --in-app-frame)"
BUTTON="$("$TERMINAL_VELOCITY_CLIENT" locate --app FixtureApp --id search-button --in-app-frame)"
echo "   search-field at frame px $FIELD, search-button at $BUTTON"
FRONT_BEFORE="$(osascript -e 'tell application "System Events" to get name of first process whose frontmost is true')"

echo "== terminal-velocity-client connect --mode background --target-app FixtureApp --capture app (Private mode)"
"$TERMINAL_VELOCITY_CLIENT" connect --brain ws://127.0.0.1:8865 --mode background --target-app FixtureApp --capture app --confirm yes --once 40 \
  >"$LOG/terminal-velocity-client.log" 2>&1 &
CLIENTPID=$!
sleep 4

echo "== frame guard: frames must show only FixtureApp"
SEND="$("$TERMINAL_VELOCITY_CLIENT" locate --app FixtureApp --id send-button)"
PYTHONPATH="$ROOT/src" "$PY" "$APP/scripts/frame_guard.py" "$FIELD" "$BUTTON" "$SEND"

echo "== brain act (through the safety gate and computer.commands)"
"$PY" "$APP/scripts/brain_ctl.py" act "click $FIELD" 'type "Jev"' "click $BUTTON" | tee "$LOG/act.json"
sleep 1

FRONT_AFTER="$(osascript -e 'tell application "System Events" to get name of first process whose frontmost is true')"
VALUE="$("$TERMINAL_VELOCITY_CLIENT" read --app FixtureApp --id search-field)"
RESULT="$("$TERMINAL_VELOCITY_CLIENT" read --app FixtureApp --id result-label)"
echo "== client log"
grep -E "session.created|cmd |nack|error|safety" "$LOG/terminal-velocity-client.log" || true
echo "== AX read-back: field=[$VALUE] result=[$RESULT]"
echo "== frontmost before=[$FRONT_BEFORE] after=[$FRONT_AFTER]"
if [ "$RESULT" = "Results for Jev" ] && [ "$FRONT_AFTER" != "FixtureApp" ]; then
  echo "PASS"
else
  echo "FAIL"
  exit 1
fi
