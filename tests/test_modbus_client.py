import socketserver
import struct
import threading

from api.modbus_client import ModbusTcpReader


class _ModbusHandler(socketserver.BaseRequestHandler):
    def handle(self):
        request = bytearray()
        while len(request) < 12:
            chunk = self.request.recv(12 - len(request))
            if not chunk:
                return
            request.extend(chunk)
        request = bytes(request)
        self.server.last_request = request
        transaction_id, protocol_id, _, unit_id, function, start, quantity = struct.unpack(
            "!HHHBBHH", request
        )
        assert protocol_id == 0
        assert function == 4
        assert start == 0
        assert quantity == 5

        if self.server.exception_code is not None:
            pdu = bytes((0x84, self.server.exception_code))
        else:
            data = b"".join(struct.pack("!H", value) for value in self.server.register_values)
            pdu = bytes((4, len(data))) + data

        response = struct.pack("!HHHB", transaction_id, 0, len(pdu) + 1, unit_id) + pdu
        self.request.sendall(response)


class _ModbusServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, register_values=None, exception_code=None):
        super().__init__(("127.0.0.1", 0), _ModbusHandler)
        self.register_values = register_values or [950, 1205, 1240, 750, 9]
        self.exception_code = exception_code
        self.last_request = None


def _start_server(server):
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    return thread


def test_reader_decodes_register_map_and_uses_read_input_registers():
    server = _ModbusServer()
    thread = _start_server(server)
    try:
        status = ModbusTcpReader("127.0.0.1", server.server_address[1], timeout=0.5).get_status()

        assert status["connected"] is True
        assert status["status"] == "online"
        assert [register["value"] for register in status["registers"]] == [95.0, 120.5, 12.4, 75.0, 9]
        assert status["critical_sensor_flags"] == 9
        assert server.last_request[7] == 4
        assert struct.unpack("!HH", server.last_request[8:12]) == (0, 5)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_reader_reports_modbus_exception_as_offline():
    server = _ModbusServer(exception_code=2)
    thread = _start_server(server)
    try:
        status = ModbusTcpReader("127.0.0.1", server.server_address[1], timeout=0.5).get_status()

        assert status["connected"] is False
        assert status["status"] == "offline"
        assert "0x02" in status["reason"]
        assert status["registers"] == []
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_reader_decodes_signed_temperature_register():
    server = _ModbusServer(register_values=[0xFFF6, 1205, 1240, 750, 0])
    thread = _start_server(server)
    try:
        status = ModbusTcpReader("127.0.0.1", server.server_address[1], timeout=0.5).get_status()

        assert status["registers"][0]["value"] == -1.0
    finally:
        server.shutdown()
        server.server_close()
        thread.join()