#!/usr/bin/env bash
# Initialize the PostgreSQL role, database, and sensor table from .env.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}/.."

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
else
  echo "ERROR: .env not found; copy .env.example to .env and configure it." >&2
  exit 1
fi

: "${DB_NAME:=vehicle_sensors}"
: "${DB_USER:=vehicle_api}"

if [[ -z "${DB_PASSWORD:-}" || "${DB_PASSWORD}" == "CHANGE_ME" ]]; then
  echo "ERROR: Set a unique DB_PASSWORD in .env before database setup." >&2
  exit 1
fi

for identifier in "$DB_NAME" "$DB_USER"; do
  if [[ ! "$identifier" =~ ^[A-Za-z_][A-Za-z0-9_]{0,62}$ ]]; then
    echo "ERROR: DB_NAME and DB_USER must be simple PostgreSQL identifiers." >&2
    exit 1
  fi
done

role_exists="$(sudo -u postgres psql --no-psqlrc --tuples-only --no-align \
  --set=ON_ERROR_STOP=1 --set=db_user="$DB_USER" \
  --command="SELECT 1 FROM pg_roles WHERE rolname = :'db_user';")"

if [[ "$role_exists" == "1" ]]; then
  sudo -u postgres psql --no-psqlrc --set=ON_ERROR_STOP=1 \
    --set=db_user="$DB_USER" --set=db_password="$DB_PASSWORD" <<'SQL'
ALTER ROLE :"db_user" WITH LOGIN PASSWORD :'db_password';
SQL
else
  sudo -u postgres psql --no-psqlrc --set=ON_ERROR_STOP=1 \
    --set=db_user="$DB_USER" --set=db_password="$DB_PASSWORD" <<'SQL'
CREATE ROLE :"db_user" LOGIN PASSWORD :'db_password';
SQL
fi

database_exists="$(sudo -u postgres psql --no-psqlrc --tuples-only --no-align \
  --set=ON_ERROR_STOP=1 --set=db_name="$DB_NAME" \
  --command="SELECT 1 FROM pg_database WHERE datname = :'db_name';")"
if [[ "$database_exists" != "1" ]]; then
  sudo -u postgres createdb --owner="$DB_USER" "$DB_NAME"
fi

sudo -u postgres psql --no-psqlrc --dbname="$DB_NAME" \
  --set=ON_ERROR_STOP=1 --set=db_user="$DB_USER" <<'SQL'
CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE TABLE IF NOT EXISTS sensor_readings (
  time TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  sensor_id TEXT NOT NULL,
  value TEXT NOT NULL,
  unit TEXT,
  system TEXT
);
GRANT ALL ON TABLE sensor_readings TO :"db_user";
ALTER TABLE sensor_readings OWNER TO :"db_user";
SQL

echo "Database setup complete for ${DB_NAME} and role ${DB_USER}."
sudo -u postgres psql --dbname="$DB_NAME" --command="\\dt"
