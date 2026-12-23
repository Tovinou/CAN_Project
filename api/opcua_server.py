"""
Real OPC UA Server for CAN Project — Vehicle Command Center

Exposes all 71 vehicle sensors as OPC UA nodes organized by system:
- Powertrain (19 sensors)
- Chassis (13 sensors)
- Body & Climate (20 sensors)
- TPMS (8 sensors)
- ADAS (11 sensors)

Connects to the Sensor API at http://127.0.0.1:8080 and polls /api/all/sensors
every second to keep OPC UA nodes up to date.

Usage:
    python api/opcua_server.py          # Standalone on opc.tcp://0.0.0.0:4840
    # Or use vehicle-opcua-server.service on the Raspberry Pi
"""

import asyncio
import logging
import os
import time
from datetime import datetime, timezone

from asyncua import Server, ua
import aiohttp

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [OPC UA] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("opcua_server")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
OPC_UA_HOST = os.environ.get("OPC_UA_HOST", "0.0.0.0")
OPC_UA_PORT = int(os.environ.get("OPC_UA_PORT", "4840"))
SENSOR_API_URL = "http://127.0.0.1:8080/api/all/sensors"
POLL_INTERVAL = 1.0  # seconds

# Sensor definitions: (display_name, unit, data_type)
# Organized by system for the OPC UA address space
SENSOR_DEFINITIONS = {
    "powertrain": [
        ("speed", "km/h", ua.VariantType.Double),
        ("rpm", "rpm", ua.VariantType.Double),
        ("engine_temp", "°C", ua.VariantType.Double),
        ("battery_voltage", "V", ua.VariantType.Double),
        ("fuel_level", "%", ua.VariantType.Double),
        ("throttle_position", "%", ua.VariantType.Double),
        ("engine_load", "%", ua.VariantType.Double),
        ("timing_advance", "degrees", ua.VariantType.Double),
        ("intake_air_temp", "°C", ua.VariantType.Double),
        ("ambient_temp", "°C", ua.VariantType.Double),
        ("maf", "g/s", ua.VariantType.Double),
        ("map", "kPa", ua.VariantType.Double),
        ("fuel_rate", "L/h", ua.VariantType.Double),
        ("short_fuel_trim", "%", ua.VariantType.Double),
        ("long_fuel_trim", "%", ua.VariantType.Double),
        ("oil_pressure", "bar", ua.VariantType.Double),
        ("oil_temp", "°C", ua.VariantType.Double),
        ("odometer", "km", ua.VariantType.Double),
        ("run_time", "s", ua.VariantType.Double),
    ],
    "chassis": [
        ("brake_pressure", "bar", ua.VariantType.Double),
        ("wheel_speed_fl", "km/h", ua.VariantType.Double),
        ("wheel_speed_fr", "km/h", ua.VariantType.Double),
        ("wheel_speed_rl", "km/h", ua.VariantType.Double),
        ("wheel_speed_rr", "km/h", ua.VariantType.Double),
        ("abs_active", "bool", ua.VariantType.Boolean),
        ("brake_pad_wear_front", "%", ua.VariantType.Double),
        ("brake_pad_wear_rear", "%", ua.VariantType.Double),
        ("brake_fluid_level", "%", ua.VariantType.Double),
        ("steering_angle", "deg", ua.VariantType.Double),
        ("steering_rate", "deg/s", ua.VariantType.Double),
        ("steering_torque", "Nm", ua.VariantType.Double),
        ("eps_status", "status", ua.VariantType.String),
    ],
    "body": [
        ("door_fl", "open", ua.VariantType.Boolean),
        ("door_fr", "open", ua.VariantType.Boolean),
        ("door_rl", "open", ua.VariantType.Boolean),
        ("door_rr", "open", ua.VariantType.Boolean),
        ("hood", "open", ua.VariantType.Boolean),
        ("trunk", "open", ua.VariantType.Boolean),
        ("seatbelt_driver", "fastened", ua.VariantType.Boolean),
        ("seatbelt_passenger", "fastened", ua.VariantType.Boolean),
        ("vehicle_locked", "locked", ua.VariantType.Boolean),
        ("hazard_lights", "on", ua.VariantType.Boolean),
        ("headlights", "mode", ua.VariantType.String),
        ("wipers", "mode", ua.VariantType.String),
        ("cabin_temp", "°C", ua.VariantType.Double),
        ("target_temp", "°C", ua.VariantType.Double),
        ("ac_compressor", "on", ua.VariantType.Boolean),
        ("ac_pressure", "bar", ua.VariantType.Double),
        ("fan_speed", "level", ua.VariantType.Int64),
        ("defrost", "on", ua.VariantType.Boolean),
        ("recirculation", "on", ua.VariantType.Boolean),
        ("vent_mode", "mode", ua.VariantType.String),
    ],
    "tpms": [
        ("tire_pressure_fl", "kPa", ua.VariantType.Double),
        ("tire_pressure_fr", "kPa", ua.VariantType.Double),
        ("tire_pressure_rl", "kPa", ua.VariantType.Double),
        ("tire_pressure_rr", "kPa", ua.VariantType.Double),
        ("tire_temp_fl", "°C", ua.VariantType.Double),
        ("tire_temp_fr", "°C", ua.VariantType.Double),
        ("tire_temp_rl", "°C", ua.VariantType.Double),
        ("tire_temp_rr", "°C", ua.VariantType.Double),
    ],
    "adas": [
        ("distance_to_vehicle", "m", ua.VariantType.Double),
        ("vehicle_ahead_detected", "detected", ua.VariantType.Boolean),
        ("lane_position", "m", ua.VariantType.Double),
        ("lane_departure_warning", "warning", ua.VariantType.Boolean),
        ("forward_collision_warning", "warning", ua.VariantType.Boolean),
        ("collision_time", "s", ua.VariantType.Double),
        ("blind_spot_left", "vehicle", ua.VariantType.Boolean),
        ("blind_spot_right", "vehicle", ua.VariantType.Boolean),
        ("adaptive_cruise_active", "active", ua.VariantType.Boolean),
        ("adaptive_cruise_set_speed", "km/h", ua.VariantType.Double),
        ("adas_status", "status", ua.VariantType.String),
    ],
}


class OpcUaSensorServer:
    """OPC UA server that mirrors the Sensor API data."""

    def __init__(self, host=OPC_UA_HOST, port=OPC_UA_PORT):
        self.server = Server()
        self.uri = f"opc.tcp://{host}:{port}"
        self._nodes = {}  # sensor_id -> node
        self._bool_sensors = set()  # sensor_ids that expect boolean values
        self._running = False
        self._last_update = None

    async def init(self):
        """Initialize the OPC UA server and build the address space."""
        await self.server.init()
        self.server.set_endpoint(self.uri)
        self.server.set_server_name("CAN Project — Vehicle Command Center")

        # Set up namespace
        ns_idx = await self.server.register_namespace(
            "urn:canproject:vehicle:commandcenter"
        )
        logger.info(f"Registered namespace index: {ns_idx}")

        # Create root folder for all vehicle sensors under Objects
        vehicle_ns = await self.server.nodes.objects.add_folder(ns_idx, "VehicleSensors")
        logger.info(f"Created VehicleSensors folder: {vehicle_ns}")

        # Create system folders and sensor nodes
        for system, sensors in SENSOR_DEFINITIONS.items():
            folder_name = system.replace("_", " ").title()
            folder = await vehicle_ns.add_folder(ns_idx, folder_name)
            logger.info(f"Created folder: {folder_name}")

            for sensor_id, unit, data_type in sensors:
                display_name = sensor_id.replace("_", " ").title()
                default = self._default_value(data_type)
                node = await folder.add_variable(
                    ns_idx,
                    sensor_id,
                    default,
                    varianttype=data_type,
                )
                await node.set_read_only()

                self._nodes[sensor_id] = node
                if data_type == ua.VariantType.Boolean:
                    self._bool_sensors.add(sensor_id)

        # Add server status node
        self._status_node = await vehicle_ns.add_variable(
            ns_idx, "server_status", "starting", ua.VariantType.String
        )

        # Add last update timestamp
        self._timestamp_node = await vehicle_ns.add_variable(
            ns_idx, "last_update", datetime.now(timezone.utc), ua.VariantType.DateTime
        )

        logger.info(
            f"Created address space with {len(self._nodes)} sensor nodes "
            f"across {len(SENSOR_DEFINITIONS)} systems"
        )

    def _default_value(self, data_type):
        """Return a default value for the given OPC UA data type."""
        if data_type == ua.VariantType.Boolean:
            return False
        elif data_type == ua.VariantType.Int32:
            return 0
        elif data_type == ua.VariantType.Double:
            return 0.0
        elif data_type == ua.VariantType.String:
            return "unknown"
        else:
            return 0.0

    async def start(self):
        """Start the OPC UA server."""
        self._running = True
        await self.server.start()
        await self._status_node.set_value("running")
        logger.info(f"Server started on {self.uri}")
        logger.info("Connect with any OPC UA client (UaExpert, Prosys, asyncua)")

        # Start the data update loop
        asyncio.create_task(self._update_loop())

    async def stop(self):
        """Stop the OPC UA server."""
        self._running = False
        await self._status_node.set_value("stopped")
        await self.server.stop()
        logger.info("Server stopped")

    async def _update_loop(self):
        """Periodically fetch sensor data from the API and update OPC UA nodes."""
        async with aiohttp.ClientSession() as session:
            while self._running:
                try:
                    async with session.get(
                        SENSOR_API_URL, timeout=aiohttp.ClientTimeout(total=5)
                    ) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            await self._update_nodes(data)
                            self._last_update = datetime.now(timezone.utc)
                            await self._timestamp_node.set_value(self._last_update)
                except Exception as e:
                    logger.debug(f"Update error: {e}")

                await asyncio.sleep(POLL_INTERVAL)

    async def _update_nodes(self, data):
        """Update OPC UA nodes with the latest sensor data."""
        system_keys = ("powertrain", "chassis", "body", "tpms", "adas")

        for system_key in system_keys:
            if system_key not in data:
                continue

            system_data = data[system_key]
            sensors = system_data.get("sensors", [])

            for sensor in sensors:
                sensor_id = sensor.get("id")
                if sensor_id in self._nodes:
                    node = self._nodes[sensor_id]
                    value = sensor.get("value")
                    # Convert int to bool for Boolean-typed nodes (API returns 0/1)
                    if sensor_id in self._bool_sensors and isinstance(value, int):
                        value = bool(value)
                    await node.set_value(value)


async def main():
    """Main entry point for standalone OPC UA server."""
    server = OpcUaSensorServer()
    await server.init()

    try:
        await server.start()
        # Keep running until interrupted
        while True:
            await asyncio.sleep(1)
    except KeyboardInterrupt:
        logger.info("Shutting down...")
    finally:
        await server.stop()


if __name__ == "__main__":
    asyncio.run(main())
