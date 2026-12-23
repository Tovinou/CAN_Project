# Modbus TCP and RTU clients

The C++ core includes a read-only Modbus TCP server over the shared process-variable `DataModel`, a TCP client, and a serial RTU client. The clients implement function `0x04` (Read Input Registers) only; writes and vehicle-control commands are not supported. The older `ModbusRtuTransport` remains a frame-printing demo; use `ModbusRtuClient` for serial communication.

## Build and run

From the project root:

```bash
make
./CANProject --modbus-server
```

The default listener is `127.0.0.1:1502`, which is suitable for a Modbus client running on the same machine. To listen on a specific trusted LAN interface, provide its IPv4 address and an optional port:

```bash
./CANProject --modbus-server 192.168.1.157 1502
```

Stop the server with `Ctrl+C`. The C++ process currently publishes a fixed demo snapshot (95.0 °C, 120.5 km/h, 12.4 V, 75.0% fuel), not vehicle hardware telemetry. The Python API reads these registers and merges temperature, speed, battery, and fuel into its sensor response when the server is available; other sensors continue to come from the API simulator.

## Dashboard and API bridge

The API reads five input registers from `MODBUS_HOST`/`MODBUS_PORT` using unit ID `MODBUS_UNIT_ID` and a bounded `MODBUS_TIMEOUT`. Defaults are `127.0.0.1`, `1502`, `1`, and `0.5` seconds; these can be set in `.env`. No third-party Modbus Python package is required.

On the Radxa checkout at `/home/radxa/vehicle-command-center`, build the executable and enable the provided local-only systemd server:

```bash
cd ~/vehicle-command-center
make -j2
sudo install -o root -g root -m 0644 vehicle-modbus-server.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now vehicle-modbus-server
sudo systemctl status vehicle-modbus-server --no-pager
```

The service unit is specific to the Radxa user and checkout path above; edit `User`, `Group`, `WorkingDirectory`, and `ExecStart` if yours differs. Start the Sensor API service as usual, then verify the bridge:

```bash
curl -fsS http://127.0.0.1:8080/api/modbus/status
curl -fsS http://127.0.0.1:8080/api/sensors
```

The first response should report `connected: true` and list registers 0–4; the second reports `data_source: "modbus"` and marks the four mapped sensors. If the Modbus process is stopped or fails, status reports offline and sensor values fall back to the simulator. The dashboard System tab shows the connection and raw-mapped values. From another computer, open `http://<radxa-ip>:8080/`; its HTTP requests use the same host as the page and its WebSocket connects to port `8765` on that host.

The demo server binds to loopback only. Keep Modbus TCP port `1502` private; Modbus TCP has no authentication or encryption.

## Read with the TCP client

Start the server in one terminal, then use the client in another:

```bash
./CANProject --modbus-server
./CANProject --modbus-client 127.0.0.1 1502
```

The client uses IPv4, defaults to unit ID `1`, applies a one-second socket timeout, and reads all five input registers. A server exception is reported with its Modbus exception code; malformed responses or connection failures are reported as client errors.

## Read from an RTU slave

Connect a supported serial adapter and run:

```bash
./CANProject --modbus-rtu /dev/ttyUSB0 9600 1
```

On Windows, use a COM device such as `COM3`. Arguments after the device are optional: baud rate defaults to `9600` and slave ID to `1`. The serial configuration is 8 data bits, even parity, and one stop bit; supported baud rates are 1200, 2400, 4800, 9600, 19200, 38400, 57600, and 115200 where available on the platform. The client validates the slave ID, response function, byte count, and CRC-16, and uses a one-second response timeout. A physical serial adapter or RTU slave is required to exercise the I/O path; automated tests cover request/response encoding and validation without claiming hardware verification.

## Input register map

Addresses in this table are zero-based protocol addresses. Some client tools display one-based references such as `30001`; in those tools, protocol address `0` is the first input register. All multi-byte values use Modbus big-endian register ordering.

| Protocol address | Example reference | Signal | Encoding | Example raw value |
| ---: | ---: | --- | --- | ---: |
| 0 | 30001 | Engine temperature | signed 16-bit, °C × 10 | 950 |
| 1 | 30002 | Vehicle speed | unsigned 16-bit, km/h × 10 | 1205 |
| 2 | 30003 | Battery voltage | unsigned 16-bit, V × 100 | 1240 |
| 3 | 30004 | Fuel level | unsigned 16-bit, % × 10 | 750 |
| 4 | 30005 | Critical sensor flags | unsigned bitmask | 0 |

The flags register uses bit 0 for engine temperature, bit 1 for speed, bit 2 for battery voltage, and bit 3 for fuel level. A set bit means the corresponding sensor's existing `isCritical()` check is true. Values with non-`Good` quality, missing model variables, or unrepresentable/non-finite values return Modbus server-device-failure exception `0x04`; invalid ranges and quantities return exceptions `0x02` and `0x03` respectively. The server reads one consistent model snapshot per request.

## Verification

```bash
make test
# Or with CMake:
cmake -S . -B build
cmake --build build
ctest --test-dir build --output-on-failure
```

The tests cover scaling, signed temperature representation, critical flags, invalid ranges, rejected write functions, TCP client/server reads and exception propagation, and RTU request/response encoding, CRC rejection, and exception decoding.

## Network safety

Modbus TCP provides no authentication or encryption. This server is read-only and binds only to loopback by default, but an explicitly supplied LAN bind address makes the port reachable on that interface. Use it only on a trusted isolated network, restrict access with the host firewall, and do not forward/expose the port to the public internet. No vehicle-control commands are implemented.