#!/usr/bin/env python3
"""
TimescaleDB storage backend for historical sensor data persistence.

Writes sensor readings to a PostgreSQL hypertable with automatic time-based
partitioning. Uses batched inserts for efficiency and configurable retention
policies.

Uses the `psycopg2` library with a background writer thread for non-blocking
operation. Gracefully handles database unavailability with retry logic.

Usage:
    import os

    from timescale_store import TimescaleStore

    store = TimescaleStore(
        host="localhost",
        database="vehicle_sensors",
        user="vehicle_api",
        password=os.environ["DB_PASSWORD"]
    )
    store.start()  # runs in a background thread
    store.add_reading("speed", 90.5, "km/h", "powertrain")
    store.stop()   # flushes remaining data and shuts down
"""

import json
import logging
import queue
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

try:
    import psycopg2
    import psycopg2.extras
    import psycopg2.pool
except ImportError:
    psycopg2 = None


# SQL statements for schema creation
CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS sensor_readings (
    time TIMESTAMPTZ NOT NULL,
    sensor_id TEXT NOT NULL,
    value TEXT NOT NULL,
    unit TEXT,
    system TEXT
);
"""

CREATE_HYPERTABLE_SQL = """
SELECT create_hypertable('sensor_readings', 'time',
    if_not_exists => TRUE,
    chunk_time_interval => INTERVAL '1 day'
);
"""

CREATE_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_sensor_readings_sensor_time
    ON sensor_readings (sensor_id, time DESC);
CREATE INDEX IF NOT EXISTS idx_sensor_readings_system_time
    ON sensor_readings (system, time DESC);
"""

ADD_RETENTION_POLICY_SQL = """
SELECT add_retention_policy('sensor_readings', INTERVAL '%s days',
    if_not_exists => TRUE);
"""

INSERT_SQL = """
INSERT INTO sensor_readings (time, sensor_id, value, unit, system)
VALUES (%s, %s, %s, %s, %s);
"""

INSERT_BATCH_SQL = """
INSERT INTO sensor_readings (time, sensor_id, value, unit, system)
VALUES %s;
"""

QUERY_BY_TIME_SQL = """
SELECT time, sensor_id, value, unit, system
FROM sensor_readings
WHERE time >= %s AND time <= %s
ORDER BY time DESC
LIMIT %s;
"""

QUERY_BY_SENSOR_SQL = """
SELECT time, sensor_id, value, unit, system
FROM sensor_readings
WHERE sensor_id = %s AND time >= %s AND time <= %s
ORDER BY time DESC
LIMIT %s;
"""


class TimescaleStore:
    """
    TimescaleDB storage backend for sensor data persistence.

    Uses a queue-based architecture: callers add readings to a thread-safe queue,
    and a background writer thread batches and inserts them into the database.

    Thread-safe: add_reading/start/stop can be called from any thread.
    """

    def __init__(
        self,
        host: str = "localhost",
        port: int = 5432,
        database: str = "vehicle_sensors",
        user: str = "vehicle_api",
        password: str = "",
        batch_size: int = 100,
        flush_interval: float = 5.0,
        retention_days: int = 30,
        queue_maxsize: int = 10000,
    ):
        """
        Initialize the TimescaleDB store.

        Args:
            host: PostgreSQL host (default localhost).
            port: PostgreSQL port (default 5432).
            database: Database name (default vehicle_sensors).
            user: Database role (default vehicle_api).
            password: Database password; configure it outside source control.
            batch_size: Number of rows per batch insert (default 100).
            flush_interval: Seconds between forced flushes (default 5.0).
            retention_days: Data retention period in days (default 30).
            queue_maxsize: Maximum queue size before dropping readings.
        """
        if psycopg2 is None:
            raise ImportError(
                "The 'psycopg2-binary' package is required. "
                "Install it with: pip install psycopg2-binary"
            )

        self._host = host
        self._port = port
        self._database = database
        self._user = user
        self._password = password
        self._batch_size = batch_size
        self._flush_interval = flush_interval
        self._retention_days = retention_days

        self._queue: queue.Queue = queue.Queue(maxsize=queue_maxsize)
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._connected = False
        self._total_inserted = 0
        self._total_dropped = 0
        self._reconnect_delay = 5.0

    @property
    def is_connected(self) -> bool:
        """Whether the store is currently connected to the database."""
        return self._connected

    @property
    def total_inserted(self) -> int:
        """Total number of sensor readings inserted into the database."""
        return self._total_inserted

    @property
    def total_dropped(self) -> int:
        """Total number of readings dropped due to queue overflow."""
        return self._total_dropped

    def start(self) -> None:
        """Start the background writer thread."""
        if self._thread is not None and self._thread.is_alive():
            logger.warning("TimescaleDB store is already running")
            return

        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="ts-writer")
        self._thread.start()
        logger.info("TimescaleDB store started (db: %s@%s:%d)", self._user, self._host, self._port)

    def stop(self) -> None:
        """Stop the store, flushing remaining data first."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=10.0)
            self._thread = None
        logger.info("TimescaleDB store stopped (inserted: %d, dropped: %d)",
                     self._total_inserted, self._total_dropped)

    def add_reading(
        self,
        sensor_id: str,
        value: float,
        unit: str = "",
        system: str = "",
        timestamp: Optional[float] = None,
    ) -> bool:
        """
        Add a sensor reading to the write queue.

        Args:
            sensor_id: Sensor identifier (e.g., 'speed', 'rpm').
            value: Sensor value.
            unit: Unit string (e.g., 'km/h', '°C').
            system: System name (e.g., 'powertrain', 'chassis').
            timestamp: Optional Unix timestamp (defaults to now).

        Returns:
            True if the reading was queued, False if dropped.
        """
        if timestamp is None:
            timestamp = time.time()

        try:
            self._queue.put_nowait((timestamp, sensor_id, value, unit, system))
            return True
        except queue.Full:
            self._total_dropped += 1
            logger.warning("Dropped sensor reading: queue full (%d total dropped)", self._total_dropped)
            return False

    def add_readings_batch(self, readings: List[Tuple[str, float, str, str]]) -> int:
        """
        Add multiple sensor readings at once.

        Args:
            readings: List of (sensor_id, value, unit, system) tuples.

        Returns:
            Number of readings successfully queued.
        """
        now = time.time()
        queued = 0
        for sensor_id, value, unit, system in readings:
            if self.add_reading(sensor_id, value, unit, system, now):
                queued += 1
        return queued

    def query_by_time(
        self,
        start_time: float,
        end_time: float,
        limit: int = 1000,
    ) -> List[Dict[str, Any]]:
        """
        Query sensor readings by time range.

        Args:
            start_time: Start Unix timestamp.
            end_time: End Unix timestamp.
            limit: Maximum number of rows to return.

        Returns:
            List of reading dicts with time, sensor_id, value, unit, system.
        """
        conn = self._get_connection()
        if conn is None:
            return []

        try:
            cur = conn.cursor()
            cur.execute(
                QUERY_BY_TIME_SQL,
                (
                    datetime.fromtimestamp(start_time, tz=timezone.utc),
                    datetime.fromtimestamp(end_time, tz=timezone.utc),
                    limit,
                ),
            )
            rows = cur.fetchall()
            cur.close()
            return [
                {
                    "time": row[0].isoformat(),
                    "sensor_id": row[1],
                    "value": row[2],
                    "unit": row[3],
                    "system": row[4],
                }
                for row in rows
            ]
        except Exception as e:
            logger.error("Query error: %s", e)
            return []
        finally:
            self._close_connection(conn)

    def query_by_sensor(
        self,
        sensor_id: str,
        start_time: float,
        end_time: float,
        limit: int = 1000,
    ) -> List[Dict[str, Any]]:
        """
        Query readings for a specific sensor by time range.

        Args:
            sensor_id: Sensor identifier.
            start_time: Start Unix timestamp.
            end_time: End Unix timestamp.
            limit: Maximum number of rows.

        Returns:
            List of reading dicts.
        """
        conn = self._get_connection()
        if conn is None:
            return []

        try:
            cur = conn.cursor()
            cur.execute(
                QUERY_BY_SENSOR_SQL,
                (
                    sensor_id,
                    datetime.fromtimestamp(start_time, tz=timezone.utc),
                    datetime.fromtimestamp(end_time, tz=timezone.utc),
                    limit,
                ),
            )
            rows = cur.fetchall()
            cur.close()
            return [
                {
                    "time": row[0].isoformat(),
                    "sensor_id": row[1],
                    "value": row[2],
                    "unit": row[3],
                    "system": row[4],
                }
                for row in rows
            ]
        except Exception as e:
            logger.error("Query error for %s: %s", sensor_id, e)
            return []
        finally:
            self._close_connection(conn)

    def get_status(self) -> Dict[str, Any]:
        """Get the current status of the TimescaleDB store."""
        return {
            "connected": self._connected,
            "host": self._host,
            "port": self._port,
            "database": self._database,
            "total_inserted": self._total_inserted,
            "total_dropped": self._total_dropped,
            "queue_size": self._queue.qsize(),
            "retention_days": self._retention_days,
        }

    def _get_connection(self) -> Optional[Any]:
        """Get a database connection, creating one if needed."""
        try:
            conn = psycopg2.connect(
                host=self._host,
                port=self._port,
                database=self._database,
                user=self._user,
                password=self._password,
                connect_timeout=5,
            )
            self._connected = True
            return conn
        except Exception as e:
            self._connected = False
            logger.error("Database connection failed: %s", e)
            return None

    def _close_connection(self, conn: Any) -> None:
        """Close a database connection."""
        try:
            if conn and not conn.closed:
                conn.close()
        except Exception:
            pass

    def _ensure_schema(self, conn: Any) -> None:
        """Create the hypertable and indexes if they don't exist."""
        try:
            cur = conn.cursor()
            cur.execute(CREATE_TABLE_SQL)
            cur.execute(CREATE_HYPERTABLE_SQL)
            cur.execute(CREATE_INDEX_SQL)
            cur.execute(ADD_RETENTION_POLICY_SQL % self._retention_days)
            conn.commit()
            cur.close()
            logger.info("TimescaleDB schema ensured (retention: %d days)", self._retention_days)
        except Exception as e:
            logger.error("Schema creation error: %s", e)
            conn.rollback()

    def _run(self) -> None:
        """Background writer thread: drain queue and batch insert."""
        conn = None
        last_flush = time.time()

        while not self._stop_event.is_set():
            # Try to connect if not connected
            if conn is None or conn.closed:
                conn = self._get_connection()
                if conn is not None:
                    self._ensure_schema(conn)
                else:
                    self._stop_event.wait(self._reconnect_delay)
                    continue

            # Collect readings from the queue
            batch = []
            while len(batch) < self._batch_size and not self._queue.empty():
                try:
                    batch.append(self._queue.get_nowait())
                except queue.Empty:
                    break

            # If we have readings, insert them
            if batch:
                try:
                    self._insert_batch(conn, batch)
                    self._total_inserted += len(batch)
                except Exception as e:
                    logger.error("Batch insert error: %s", e)
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                    # Connection may be broken — reconnect
                    self._close_connection(conn)
                    conn = None
                    continue

            # Force flush at the configured interval
            now = time.time()
            if now - last_flush >= self._flush_interval:
                last_flush = now
                # Drain remaining items
                while not self._queue.empty():
                    try:
                        batch.append(self._queue.get_nowait())
                    except queue.Empty:
                        break
                if batch and conn and not conn.closed:
                    try:
                        self._insert_batch(conn, batch)
                        self._total_inserted += len(batch)
                    except Exception as e:
                        logger.error("Flush error: %s", e)
                        self._close_connection(conn)
                        conn = None

            # Sleep briefly to avoid busy-waiting
            self._stop_event.wait(0.5)

        # Final flush on shutdown
        if conn and not conn.closed:
            batch = []
            while not self._queue.empty():
                try:
                    batch.append(self._queue.get_nowait())
                except queue.Empty:
                    break
            if batch:
                try:
                    self._insert_batch(conn, batch)
                    self._total_inserted += len(batch)
                except Exception as e:
                    logger.error("Final flush error: %s", e)
            self._close_connection(conn)

    def _insert_batch(self, conn: Any, batch: List[Tuple]) -> None:
        """Insert a batch of readings into the database."""
        if not batch:
            return

        cur = conn.cursor()
        values = []
        placeholders = []
        for ts, sensor_id, value, unit, system in batch:
            dt = datetime.fromtimestamp(ts, tz=timezone.utc)
            values.append((dt, sensor_id, value, unit, system))
            placeholders.append("(%s, %s, %s, %s, %s)")

        placeholder_str = ", ".join(placeholders)
        sql = f"INSERT INTO sensor_readings (time, sensor_id, value, unit, system) VALUES {placeholder_str}"

        flat_values = []
        for v in values:
            flat_values.extend(v)

        cur.execute(sql, flat_values)
        conn.commit()
        cur.close()
