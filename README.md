# Industrial Communication & Vehicle Systems Simulation Platform

An extensible vehicle and industrial communications project with a shared C++ process-variable model, tested read-only Modbus TCP telemetry, CAN protocol demonstrations, a C++ OPC UA simulation, a Python OPC UA network server, and a **modern visual dashboard**.

**No real sensors or CAN hardware required.**

---

## Quick start

```bash
chmod +x scripts/start_dashboard.sh
./scripts/start_dashboard.sh
```

Opens the Command Center UI and starts the Sensor API on port **8080**.

Historical database storage is disabled unless `DB_PASSWORD` is configured. To run the standalone API with PostgreSQL, copy `.env.example` to `.env`, set a unique password for the `vehicle_api` database role, restrict the file (`chmod 600 .env` on Linux), and run `./scripts/start_vehicle_api.sh`. The `.env` file is ignored by Git; never put real credentials in tracked files. For systemd deployments, the service reads the environment-file path configured in its unit.

Or open directly:

```bash
python3 api/sensor_api.py          # terminal 1
# browser → web/index.html
```

---

## What's included

| Component | Path | Description |
|-----------|------|-------------|
| **Command Center UI** | `web/` | Modern instrument cluster, CAN sim, system view |
| **Sensor API** | `api/sensor_api.py` | Live JSON sensors (physics simulation) |
| **C++ core** | `src/`, `include/` | Application lifecycle, shared process-variable model, device registry, validated simulation commands, read-only Modbus TCP server/client and RTU serial client, CAN demos, OPC UA simulation |
| **CAN tools guide** | `docs/CAN_SIMULATION_TOOLS.md · docs/OBD2_PIDS.md` | vcan, can-utils, CANdevStudio, Redis notes |

### Dashboard views

The dashboard groups the vehicle simulator into nine views. The screenshots below show the major panels and the data each view presents. Sensor values and connection badges are snapshots from the capture session; they can vary with the simulator and currently running services.

1. **Dashboard** — vehicle state, bus load, active nodes, and sensor gauges.

   ![Dashboard overview with vehicle metrics and instrument gauges](docs/screenshots/dashboard.png)

2. **CAN Bus Monitor** — CAN frame log, protocol decoding, frame transmission controls, and bus statistics.

   ![CAN bus monitor with a frame log, decoded values, send controls, and bus statistics](docs/screenshots/can-bus-monitor.png)

3. **Chassis** — ABS and brake condition, wheel speeds, and steering-system readings.

   ![Chassis view showing brake status, wheel speeds, and steering data](docs/screenshots/chassis.png)

4. **Body & Climate** — door and security states, safety lights, and cabin climate controls.

   ![Body and climate view showing doors, safety lights, and climate-control values](docs/screenshots/body-climate.png)

5. **ADAS & TPMS** — collision and cruise status, lane and blind-spot indicators, and the tire-monitoring panel.

   ![ADAS and tire-pressure view with driver-assistance status and TPMS fields](docs/screenshots/adas-tpms.png)

6. **Diagnostics** — diagnostic trouble codes alongside a sensor data table and status.

   ![Diagnostics view with trouble codes and a sensor data table](docs/screenshots/diagnostics.png)

7. **Network Topology** — vehicle network nodes and their powertrain, chassis, and body CAN status.

   ![Vehicle network topology diagram and CAN node status panels](docs/screenshots/network-topology.png)

8. **System** — protocol availability, Sensor API health, and Modbus TCP status and endpoint.

   ![System view showing protocol availability, API health, and Modbus endpoint status](docs/screenshots/system.png)

9. **Charts** — time-range and sensor selectors with a telemetry chart area.

   ![Charts view with time-range and sensor selectors and an empty chart area](docs/screenshots/charts.png)

---

## Project layout

```
CAN_Project/
├── web/                    ← primary modern dashboard
├── dashboard/              ← same UI (alias)
├── api/sensor_api.py
├── docs/CAN_SIMULATION_TOOLS.md · docs/OBD2_PIDS.md
├── include/include/
│   ├── application/        ← application lifecycle
│   ├── core/               ← model, device and command services
│   ├── domain/             ← process variables and devices
│   └── protocols/          ← protocol capability interfaces
├── src/src/
│   ├── application/
│   ├── core/
│   └── modbus/
├── tests/
├── Makefile  CMakeLists.txt
└── scripts/  # project shell scripts
```

---

## CAN bus simulation (no hardware)

Linux virtual CAN:

```bash
sudo modprobe vcan
sudo ip link add dev vcan0 type vcan
sudo ip link set up vcan0
candump vcan0
cansend vcan0 18FF50E5#01F4000000000000
```

See `docs/CAN_SIMULATION_TOOLS.md · docs/OBD2_PIDS.md` for CANdevStudio, ICSim, Cangaroo, and optional **Redis Streams** for multi-client telemetry.

---

## C++ protocol demo

```bash
make && ./CANProject
```

### Modbus TCP telemetry server

Build and run the read-only server separately from the dashboard/API:

```bash
make
./CANProject --modbus-server
```

It listens on `127.0.0.1:1502` by default. The Python Sensor API polls this server; when connected, the dashboard's engine temperature, speed, battery, and fuel values come from the Modbus registers, while other sensors continue to use the simulator. The System tab and `GET /api/modbus/status` show connection state and all five registers. If the server is stopped or unavailable, the dashboard reports it offline and falls back to simulator data.

Run the API as usual in another terminal. To set a non-default Modbus target, configure `MODBUS_HOST`, `MODBUS_PORT`, `MODBUS_UNIT_ID`, and `MODBUS_TIMEOUT` in `.env` (see `.env.example`). Read the server's five registers with the C++ TCP client in another terminal:

```bash
./CANProject --modbus-client 127.0.0.1 1502
```

For serial RTU input-register reads, use `./CANProject --modbus-rtu /dev/ttyUSB0 9600 1` (replace the device and slave ID for your setup). The RTU I/O path requires a physical serial adapter and slave; the current automated tests validate its frames and CRC but do not claim hardware verification. The C++ server currently exposes a fixed demo snapshot, not vehicle hardware telemetry. To run it persistently on the Radxa checkout at `/home/radxa/vehicle-command-center`, install `vehicle-modbus-server.service` after building; see [`docs/MODBUS.md`](docs/MODBUS.md) for setup and verification. Modbus TCP is read-only and should remain restricted to trusted hosts.

### OPC UA network server

The Python `asyncua` server is a separate process; starting `sensor_api.py` alone does not start it. Install and enable `vehicle-opcua-server.service` on the Radxa 3W as described in [`docs/docs/EDGE_DEPLOYMENT.md`](docs/docs/EDGE_DEPLOYMENT.md), adjusting service paths for the checkout location, then connect an OPC UA client to `opc.tcp://<radxa-ip>:4840` and browse `Objects/VehicleSensors`. Sensor nodes are read-only. The sample server has no configured authentication or encryption, so keep port `4840` restricted to a trusted network; do not expose it to the public Internet.

Run the C++ core and Modbus tests with `make test` (or `ctest --test-dir build`).

---

## License

Educational / demonstration project.
