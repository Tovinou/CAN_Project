import json
import socket
import threading
from http.server import HTTPServer
from urllib.request import urlopen

from api import sensor_api


def _free_tcp_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def test_opcua_status_endpoint_returns_server_status(monkeypatch):
    opcua_port = _free_tcp_port()
    monkeypatch.setenv("OPC_UA_HOST", "127.0.0.1")
    monkeypatch.setenv("OPC_UA_PORT", str(opcua_port))
    monkeypatch.setattr(sensor_api, "last_update", float("inf"))

    server = HTTPServer(("127.0.0.1", 0), sensor_api.SensorHandler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        with urlopen(f"http://127.0.0.1:{server.server_port}/api/opcua/status") as response:
            payload = json.load(response)

        assert payload == {
            "running": False,
            "endpoint": f"opc.tcp://127.0.0.1:{opcua_port}",
            "status": "stopped",
            "backend": "not running",
        }
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_modbus_endpoint_and_sensor_payload_use_live_registers(monkeypatch):
    modbus_status = {
        "connected": True,
        "status": "online",
        "host": "127.0.0.1",
        "port": 1502,
        "unit_id": 1,
        "function_code": 4,
        "registers": [
            {"address": 0, "sensor_id": "engine_temp", "name": "Engine Temperature", "value": 95.0, "unit": "°C", "raw": 950},
            {"address": 1, "sensor_id": "speed", "name": "Speed", "value": 120.5, "unit": "km/h", "raw": 1205},
            {"address": 2, "sensor_id": "battery_voltage", "name": "Battery Voltage", "value": 12.4, "unit": "V", "raw": 1240},
            {"address": 3, "sensor_id": "fuel_level", "name": "Fuel Level", "value": 75.0, "unit": "%", "raw": 750},
            {"address": 4, "sensor_id": "critical_sensor_flags", "name": "Critical Sensor Flags", "value": 9, "unit": "bitmask", "raw": 9},
        ],
    }
    monkeypatch.setattr(sensor_api, "_read_modbus_status", lambda: modbus_status)
    monkeypatch.setattr(sensor_api, "last_update", float("inf"))

    server = HTTPServer(("127.0.0.1", 0), sensor_api.SensorHandler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        with urlopen(f"http://127.0.0.1:{server.server_port}/api/modbus/status") as response:
            assert json.load(response) == modbus_status

        with urlopen(f"http://127.0.0.1:{server.server_port}/api/sensors") as response:
            payload = json.load(response)

        assert payload["data_source"] == "modbus"
        sensors = {sensor["id"]: sensor for sensor in payload["sensors"]}
        assert sensors["engine_temp"]["value"] == 95.0
        assert sensors["speed"]["value"] == 120.5
        assert sensors["battery_voltage"]["value"] == 12.4
        assert sensors["fuel_level"]["value"] == 75.0
        assert sensors["rpm"]["source"] == "simulator"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_sensor_payload_falls_back_to_simulator_when_modbus_is_offline():
    offline_status = {
        "connected": False,
        "status": "offline",
        "registers": [],
        "reason": "connection refused",
    }

    payload = sensor_api._with_modbus_sensor_data(
        sensor_api.simulator.get_all_sensors(), offline_status
    )

    assert payload["data_source"] == "simulator"
    assert all(sensor["source"] == "simulator" for sensor in payload["sensors"])