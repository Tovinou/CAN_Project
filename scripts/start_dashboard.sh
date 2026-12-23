#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

echo "=========================================="
echo "  CAN Project – Vehicle Command Center"
echo "=========================================="

echo "[1/3] Building C++ core..."
make -j"$(nproc 2>/dev/null || echo 2)"

API_PID=""
api_is_healthy() {
  python3 -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8080/api/health", timeout=1)' >/dev/null 2>&1
}

cleanup() {
  if [ -n "$API_PID" ]; then
    kill "$API_PID" 2>/dev/null || true
    wait "$API_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if api_is_healthy; then
  echo "[2/3] Reusing healthy Sensor API on :8080"
else
  echo "[2/3] Starting Sensor API on :8080 ..."
  python3 api/sensor_api.py &
  API_PID=$!

  for _ in $(seq 1 20); do
    if api_is_healthy; then
      break
    fi
    if ! kill -0 "$API_PID" 2>/dev/null; then
      wait "$API_PID" || true
      API_PID=""
      echo "Sensor API exited before becoming healthy. Check whether port 8080 is occupied." >&2
      exit 1
    fi
    sleep 0.5
  done

  if ! api_is_healthy; then
    echo "Sensor API did not become healthy on port 8080." >&2
    exit 1
  fi
fi

DASH="$ROOT/web/index.html"
echo "[3/3] Dashboard: $DASH"
if command -v xdg-open >/dev/null 2>&1; then xdg-open "$DASH" 2>/dev/null || true
elif command -v open >/dev/null 2>&1; then open "$DASH" 2>/dev/null || true
else echo "Open in browser: $DASH"; fi

echo ""
echo "  Sensor API  → http://127.0.0.1:8080/api/sensors"
echo "  Dashboard   → web/index.html"
echo "  C++ demo    → ./CANProject"
echo "  Docs        → docs/CAN_SIMULATION_TOOLS.md"
if [ -n "$API_PID" ]; then
  echo "Ctrl+C stops the API started by this script"
else
  echo "Existing API is left running"
fi
echo "=========================================="

if [ -n "$API_PID" ]; then
  wait "$API_PID"
fi
