#!/usr/bin/env python3
"""
MQTT bridge for bidirectional sensor data publishing and remote command control.

Publishes sensor data to `vehicle/{system}/{sensor_id}` topics and subscribes
to `vehicle/commands/#` for remote commands that modify the VehicleSimulator state.

Uses the `paho-mqtt` library with automatic reconnection and graceful shutdown.

Usage:
    from mqtt_bridge import MQTTBridge

    bridge = MQTTBridge(simulator_instance, broker_host="localhost", broker_port=1883)
    bridge.start()  # runs in a background thread
    bridge.stop()   # graceful shutdown
"""

import json
import logging
import threading
import time
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None


# Available MQTT commands and their parameter types
AVAILABLE_COMMANDS = {
    "set_headlights": {
        "description": "Set headlight mode",
        "param": "mode",
        "valid_values": ["off", "parking", "low", "high"],
    },
    "set_target_temp": {
        "description": "Set climate control target temperature",
        "param": "temperature",
        "valid_range": [16.0, 30.0],
        "unit": "°C",
    },
    "set_wipers": {
        "description": "Set wiper mode",
        "param": "mode",
        "valid_values": ["off", "intermittent", "low", "high"],
    },
    "toggle_hazard": {
        "description": "Toggle hazard warning lights",
        "param": None,
    },
    "toggle_ac": {
        "description": "Toggle AC compressor on/off",
        "param": None,
    },
}


class MQTTBridge:
    """
    MQTT bridge for publishing sensor data and receiving remote commands.

    Publishes all sensor data at 1Hz to `vehicle/{system}/{sensor_id}` topics.
    Subscribes to `vehicle/commands/#` for remote control commands.

    Thread-safe: start/stop can be called from any thread.
    """

    def __init__(
        self,
        data_provider: Callable[[], dict],
        command_handler: Optional[Callable[[str, str, str], None]] = None,
        broker_host: str = "localhost",
        broker_port: int = 1883,
        client_id: str = "vehicle-sensor-api",
        publish_interval: float = 1.0,
    ):
        """
        Initialize the MQTT bridge.

        Args:
            data_provider: Callable that returns a dict of all sensor data.
            command_handler: Optional callback for MQTT commands.
                Signature: handler(command_name, param_name, param_value)
            broker_host: MQTT broker hostname (default localhost).
            broker_port: MQTT broker port (default 1883).
            client_id: MQTT client identifier.
            publish_interval: Sensor publish interval in seconds.
        """
        if mqtt is None:
            raise ImportError(
                "The 'paho-mqtt' package is required. "
                "Install it with: pip install paho-mqtt"
            )

        self._data_provider = data_provider
        self._command_handler = command_handler
        self._broker_host = broker_host
        self._broker_port = broker_port
        self._client_id = client_id
        self._publish_interval = publish_interval

        self._client: Optional[Any] = None
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._connected = False
        self._reconnect_delay = 5.0  # seconds between reconnect attempts

    @property
    def is_connected(self) -> bool:
        """Whether the MQTT client is currently connected to the broker."""
        return self._connected

    @property
    def available_commands(self) -> Dict[str, Any]:
        """Return the list of available MQTT commands."""
        return AVAILABLE_COMMANDS.copy()

    def start(self) -> None:
        """Start the MQTT bridge in a background thread."""
        if self._thread is not None and self._thread.is_alive():
            logger.warning("MQTT bridge is already running")
            return

        self._stop_event.clear()
        self._setup_client()
        self._thread = threading.Thread(target=self._run, daemon=True, name="mqtt-bridge")
        self._thread.start()
        logger.info("MQTT bridge started (broker: %s:%d)", self._broker_host, self._broker_port)

    def stop(self) -> None:
        """Stop the MQTT bridge gracefully."""
        self._stop_event.set()
        if self._client is not None:
            try:
                self._client.disconnect()
            except Exception:
                pass
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None
        logger.info("MQTT bridge stopped")

    def publish_sensor(self, system: str, sensor_id: str, value: Any, unit: str = "") -> None:
        """
        Publish a single sensor reading to MQTT.

        Args:
            system: System name (e.g., 'powertrain', 'chassis', 'body').
            sensor_id: Sensor identifier (e.g., 'speed', 'rpm').
            value: Sensor value.
            unit: Unit string (e.g., 'km/h', '°C').
        """
        if not self._connected or self._client is None:
            return

        topic = f"vehicle/{system}/{sensor_id}"
        payload = json.dumps({
            "value": value,
            "unit": unit,
            "timestamp": time.time(),
        })
        try:
            self._client.publish(topic, payload, qos=0)
        except Exception as e:
            logger.error("MQTT publish error for %s: %s", topic, e)

    def _setup_client(self) -> None:
        """Configure the MQTT client with callbacks."""
        self._client = mqtt.Client(client_id=self._client_id, clean_session=True)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message
        self._client.on_log = self._on_log

    def _on_connect(self, client: Any, userdata: Any, flags: Dict, rc: int) -> None:
        """Called when the broker responds to our connection."""
        if rc == 0:
            self._connected = True
            logger.info("MQTT connected to broker %s:%d", self._broker_host, self._broker_port)
            # Subscribe to command topics
            client.subscribe("vehicle/commands/#", qos=1)
            logger.info("Subscribed to vehicle/commands/#")
        else:
            self._connected = False
            logger.error("MQTT connection failed with code %d", rc)

    def _on_disconnect(self, client: Any, userdata: Any, rc: int) -> None:
        """Called when disconnected from the broker."""
        self._connected = False
        if rc != 0:
            logger.warning("MQTT disconnected unexpectedly (code %d)", rc)
        else:
            logger.info("MQTT disconnected")

    def _on_message(self, client: Any, userdata: Any, msg: Any) -> None:
        """Handle incoming MQTT messages (commands)."""
        topic = msg.topic
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            logger.error("Invalid MQTT message on %s: %s", topic, e)
            return

        # Parse command from topic: vehicle/commands/{command}
        parts = topic.split("/")
        if len(parts) < 3:
            logger.warning("Invalid command topic: %s", topic)
            return

        command = parts[2]

        # Extract parameter value
        param_value = None
        if "param" in payload:
            param_value = str(payload["param"])
        elif "value" in payload:
            param_value = str(payload["value"])

        logger.info("MQTT command received: %s = %s", command, param_value)

        # Execute the command
        self._execute_command(command, param_value)

    def _execute_command(self, command: str, param_value: Optional[str]) -> None:
        """
        Execute an MQTT command by calling the command handler.

        Args:
            command: Command name (e.g., 'set_headlights').
            param_value: Parameter value or None.
        """
        if self._command_handler is not None:
            try:
                self._command_handler(command, "", param_value or "")
            except Exception as e:
                logger.error("Command handler error for %s: %s", command, e)
        else:
            logger.warning("No command handler registered for: %s", command)

    def _on_log(self, client: Any, userdata: Any, level: int, buf: str) -> None:
        """Handle MQTT client log messages."""
        if level <= mqtt.LOG_DEBUG:
            logger.debug("MQTT: %s", buf)

    def _run(self) -> None:
        """Main loop: connect to broker and publish sensor data."""
        while not self._stop_event.is_set():
            # Try to connect with retry
            connected = False
            while not self._stop_event.is_set() and not connected:
                try:
                    if self._client is not None:
                        self._client.connect(self._broker_host, self._broker_port, keepalive=60)
                        self._client.loop_start()  # Start network loop in background thread
                        connected = True
                except Exception as e:
                    logger.warning("MQTT connection failed, retrying in %ds: %s", self._reconnect_delay, e)
                    self._stop_event.wait(self._reconnect_delay)

            if self._stop_event.is_set():
                break

            # Publish sensor data at the configured interval
            while not self._stop_event.is_set() and self._connected:
                try:
                    self._publish_all_sensors()
                except Exception as e:
                    logger.error("MQTT publish error: %s", e)

                # Sleep in small increments for responsive shutdown
                for _ in range(int(self._publish_interval * 10)):
                    if self._stop_event.is_set():
                        break
                    time.sleep(0.1)

            # If we get here, we disconnected — restart the network loop
            if self._client is not None:
                try:
                    self._client.loop_stop()
                except Exception:
                    pass
            if not self._stop_event.is_set():
                logger.info("MQTT reconnecting in %ds...", self._reconnect_delay)
                self._stop_event.wait(self._reconnect_delay)

        # Cleanup
        if self._client is not None:
            try:
                self._client.loop_stop()
            except Exception:
                pass

    def _publish_all_sensors(self) -> None:
        """Fetch and publish all sensor data to MQTT topics."""
        if not self._connected or self._client is None:
            return

        try:
            data = self._data_provider()
        except Exception as e:
            logger.error("Error fetching sensor data for MQTT: %s", e)
            return

        # Publish powertrain sensors
        if "powertrain" in data and "sensors" in data["powertrain"]:
            for sensor in data["powertrain"]["sensors"]:
                self.publish_sensor(
                    "powertrain",
                    sensor.get("id", "unknown"),
                    sensor.get("value"),
                    sensor.get("unit", ""),
                )

        # Publish chassis sensors
        if "chassis" in data and "sensors" in data["chassis"]:
            for sensor in data["chassis"]["sensors"]:
                self.publish_sensor(
                    "chassis",
                    sensor.get("id", "unknown"),
                    sensor.get("value"),
                    sensor.get("unit", ""),
                )

        # Publish body sensors
        if "body" in data and "sensors" in data["body"]:
            for sensor in data["body"]["sensors"]:
                self.publish_sensor(
                    "body",
                    sensor.get("id", "unknown"),
                    sensor.get("value"),
                    sensor.get("unit", ""),
                )

        # Publish TPMS sensors
        if "tpms" in data and "sensors" in data["tpms"]:
            for sensor in data["tpms"]["sensors"]:
                self.publish_sensor(
                    "tpms",
                    sensor.get("id", "unknown"),
                    sensor.get("value"),
                    sensor.get("unit", ""),
                )

        # Publish ADAS sensors
        if "adas" in data and "sensors" in data["adas"]:
            for sensor in data["adas"]["sensors"]:
                self.publish_sensor(
                    "adas",
                    sensor.get("id", "unknown"),
                    sensor.get("value"),
                    sensor.get("unit", ""),
                )
