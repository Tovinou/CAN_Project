#!/bin/bash
# Setup PostgreSQL database for vehicle sensors

# Create user and database
sudo -u postgres psql -c "CREATE USER komlan WITH PASSWORD 'komlan';" 2>/dev/null || true
sudo -u postgres psql -c "CREATE DATABASE vehicle_sensors OWNER komlan;" 2>/dev/null || true
sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE vehicle_sensors TO komlan;" 2>/dev/null || true

# Connect to the database and create the table
sudo -u postgres psql -d vehicle_sensors -c "
CREATE TABLE IF NOT EXISTS sensor_readings (
  time TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  sensor_id TEXT NOT NULL,
  value DOUBLE PRECISION NOT NULL,
  unit TEXT,
  system TEXT
);
GRANT ALL ON TABLE sensor_readings TO komlan;
ALTER TABLE sensor_readings OWNER TO komlan;
"

echo "Database setup complete!"
sudo -u postgres psql -d vehicle_sensors -c "\dt"
