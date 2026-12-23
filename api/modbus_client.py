"""Small read-only Modbus TCP client for the vehicle telemetry register map."""

import copy
import socket
import struct
import threading
import time


REGISTER_DEFINITIONS = (
    (0, "engine_temp", "Engine Temperature", "°C", 10, True),
    (1, "speed", "Speed", "km/h", 10, False),
    (2, "battery_voltage", "Battery Voltage", "V", 100, False),
    (3, "fuel_level", "Fuel Level", "%", 10, False),
    (4, "critical_sensor_flags", "Critical Sensor Flags", "bitmask", 1, False),
)


class ModbusTcpError(Exception):
    """Raised when a Modbus TCP response is invalid or reports an exception."""


class ModbusTcpReader:
    """Poll a Modbus TCP server for the project's five input registers."""

    def __init__(self, host="127.0.0.1", port=1502, unit_id=1, timeout=0.5,
                 cache_seconds=1.0):
        if not host:
            raise ValueError("Modbus host must not be empty")
        if not 1 <= int(port) <= 65535:
            raise ValueError("Modbus port must be from 1 to 65535")
        if not 0 <= int(unit_id) <= 255:
            raise ValueError("Modbus unit ID must be from 0 to 255")
        if float(timeout) <= 0:
            raise ValueError("Modbus timeout must be greater than zero")

        self.host = host
        self.port = int(port)
        self.unit_id = int(unit_id)
        self.timeout = float(timeout)
        self.cache_seconds = max(0.0, float(cache_seconds))
        self._transaction_id = 0
        self._last_status = None
        self._last_poll = 0.0
        self._lock = threading.Lock()

    @property
    def configuration(self):
        return self.host, self.port, self.unit_id, self.timeout

    @staticmethod
    def _receive_exact(connection, length):
        response = bytearray()
        while len(response) < length:
            chunk = connection.recv(length - len(response))
            if not chunk:
                raise ModbusTcpError("Modbus server closed the connection early")
            response.extend(chunk)
        return bytes(response)

    def _read_input_registers(self):
        self._transaction_id = (self._transaction_id + 1) & 0xFFFF
        transaction_id = self._transaction_id
        request = struct.pack("!HHHBBHH", transaction_id, 0, 6, self.unit_id, 4, 0, 5)

        with socket.create_connection((self.host, self.port), timeout=self.timeout) as connection:
            connection.settimeout(self.timeout)
            connection.sendall(request)
            header = self._receive_exact(connection, 7)
            response_transaction, protocol_id, length, unit_id = struct.unpack("!HHHB", header)
            if response_transaction != transaction_id:
                raise ModbusTcpError("Modbus transaction ID mismatch")
            if protocol_id != 0:
                raise ModbusTcpError("Invalid Modbus protocol ID")
            if unit_id != self.unit_id:
                raise ModbusTcpError("Modbus unit ID mismatch")
            if length < 3 or length > 260:
                raise ModbusTcpError("Invalid Modbus response length")

            pdu = self._receive_exact(connection, length - 1)

        function = pdu[0]
        if function == 0x84:
            exception_code = pdu[1] if len(pdu) > 1 else 0
            raise ModbusTcpError(f"Modbus exception 0x{exception_code:02X}")
        if function != 4:
            raise ModbusTcpError(f"Unexpected Modbus function 0x{function:02X}")
        if len(pdu) != 12 or pdu[1] != 10:
            raise ModbusTcpError("Invalid Modbus input-register response size")

        return [struct.unpack_from("!H", pdu, 2 + offset * 2)[0] for offset in range(5)]

    def _status_from_registers(self, raw_values):
        registers = []
        for raw, definition in zip(raw_values, REGISTER_DEFINITIONS):
            address, sensor_id, name, unit, scale, signed = definition
            decoded_raw = raw - 0x10000 if signed and raw & 0x8000 else raw
            value = decoded_raw / scale
            registers.append({
                "address": address,
                "sensor_id": sensor_id,
                "name": name,
                "value": round(value, 2),
                "unit": unit,
                "raw": raw,
            })

        return {
            "connected": True,
            "status": "online",
            "host": self.host,
            "port": self.port,
            "unit_id": self.unit_id,
            "function_code": 4,
            "registers": registers,
            "critical_sensor_flags": raw_values[4],
        }

    def get_status(self):
        """Return the latest register values or an offline status without raising."""
        with self._lock:
            now = time.monotonic()
            if self._last_status is not None and now - self._last_poll < self.cache_seconds:
                return copy.deepcopy(self._last_status)

            try:
                self._last_status = self._status_from_registers(self._read_input_registers())
            except (OSError, ValueError, ModbusTcpError) as error:
                self._last_status = {
                    "connected": False,
                    "status": "offline",
                    "host": self.host,
                    "port": self.port,
                    "unit_id": self.unit_id,
                    "function_code": 4,
                    "registers": [],
                    "reason": str(error),
                }
            self._last_poll = time.monotonic()
            return copy.deepcopy(self._last_status)