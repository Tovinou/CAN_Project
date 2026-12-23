#!/usr/bin/env bash
# Start the Sensor API for local development using credentials from .env.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}/.."

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
else
  echo "WARNING: .env not found; copy .env.example to .env and configure it." >&2
fi

: "${DB_HOST:=localhost}"
: "${DB_PORT:=5432}"
: "${DB_NAME:=vehicle_sensors}"
: "${DB_USER:=vehicle_api}"
: "${MQTT_HOST:=localhost}"
: "${MQTT_PORT:=1883}"
: "${API_HOST:=0.0.0.0}"
: "${API_PORT:=8080}"
: "${WS_PORT:=8765}"

if [[ -z "${DB_PASSWORD:-}" || "${DB_PASSWORD}" == "CHANGE_ME" ]]; then
  echo "ERROR: Set a unique DB_PASSWORD in .env (see .env.example)." >&2
  exit 1
fi

export DB_HOST DB_PORT DB_NAME DB_USER DB_PASSWORD
export MQTT_HOST MQTT_PORT API_HOST API_PORT WS_PORT

echo "Starting Vehicle Command Center Sensor API..."
echo "  HTTP API:    http://localhost:${API_PORT} (bind address: ${API_HOST})"
echo "  WebSocket:   ws://localhost:${WS_PORT}"
echo "  MQTT Broker: ${MQTT_HOST}:${MQTT_PORT}"
echo "  Database:    ${DB_NAME} on ${DB_HOST}:${DB_PORT} as ${DB_USER}"
echo ""

exec python3 api/sensor_api.py
