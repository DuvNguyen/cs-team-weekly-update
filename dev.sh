#!/bin/bash
# Weekly update tool — dev mode with auto-reload (macOS / Linux).
# Python API on 8000 restarts when .py files change; Next.js UI on 3000 hot-reloads in the open tab.
# Stops any servers started by launch-app.sh first. Ctrl+C stops both.
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR" || exit 1

API_PORT=8000
WEB_PORT=3000            # fixed: the Google OAuth redirect URI is registered for localhost:3000
STATE_DIR="$PROJECT_DIR/.run"

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

# --- stop production servers from launch-app.sh -------------------------------------------------
for f in api web; do
  [ -f "$STATE_DIR/$f.pid" ] && kill "$(cat "$STATE_DIR/$f.pid")" 2>/dev/null && rm -f "$STATE_DIR/$f.pid"
done
sleep 1
for p in "$API_PORT" "$WEB_PORT"; do
  if lsof -iTCP:"$p" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "ERROR: port $p is used by another program. Close it and try again." >&2
    exit 1
  fi
done

[ -x .venv/bin/uvicorn ] || { echo "Run ./launch-app.sh once first to set up .venv." >&2; exit 1; }
[ -d web/node_modules ] || { echo "Run ./launch-app.sh once first to install the UI libraries." >&2; exit 1; }

cleanup() { kill 0 2>/dev/null; }
trap cleanup EXIT INT TERM

echo "API: http://127.0.0.1:$API_PORT/docs    UI: http://localhost:$WEB_PORT    (Ctrl+C to stop)"

.venv/bin/uvicorn server:app --reload --reload-dir "$PROJECT_DIR" --host 127.0.0.1 --port "$API_PORT" 2>&1 | sed -u 's/^/[api] /' &
(cd web && npm run dev -- -p "$WEB_PORT" 2>&1 | sed -u 's/^/[web] /') &

wait
