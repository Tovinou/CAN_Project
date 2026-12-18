DROP TABLE IF EXISTS sensor_readings;
CREATE TABLE sensor_readings (
  time TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  sensor_id TEXT NOT NULL,
  value TEXT NOT NULL,
  unit TEXT,
  system TEXT
);
CREATE INDEX idx_sensor_readings_time ON sensor_readings (time DESC);
CREATE INDEX idx_sensor_readings_sensor ON sensor_readings (sensor_id);
