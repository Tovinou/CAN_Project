#!/usr/bin/env bash
# Stop this user's Sensor API process and report whether its ports are free.
set -uo pipefail

HTTP_PORT="${API_PORT:-8080}"
WS_PORT="${WS_PORT:-8765}"
PATTERN='[s]ensor_api.py'

echo "Stopping Sensor API processes owned by the current user..."
pkill -TERM -f "$PATTERN" || true
sleep 2

echo "Remaining Sensor API processes:"
pgrep -af "$PATTERN" || echo "  (none)"

port_in_use() {
  local port="$1"
  if command -v ss >/dev/null 2>&1; then
    ss -H -ltn | awk -v suffix=":${port}" '$4 ~ (suffix "$") { found = 1 } END { exit !found }'
  elif command -v lsof >/dev/null 2>&1; then
    lsof -nP -iTCP:"$port" -sTCP:LISTEN -t >/dev/null 2>&1
  else
    (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null
  fi
}

echo "Port check:"
for port in "$HTTP_PORT" "$WS_PORT"; do
  if port_in_use "$port"; then
    echo "  Port $port: STILL IN USE (not killing unrelated processes)"
  else
    echo "  Port $port: free"
  fi
done
