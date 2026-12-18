# CAN Project – Vehicle Command Center

Full demo stack: industrial protocols, simulated sensors, OPC UA, and a **modern visual dashboard** with real gauges and CAN simulation views.

**No real sensors or CAN hardware required.**

---

## Quick start

```bash
chmod +x start_dashboard.sh
./start_dashboard.sh
```

Opens the Command Center UI and starts the Sensor API on port **8080**.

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
| **C++ core** | `src/`, `include/` | J1939, CANopen, Transport, Sensors, OPC UA |
| **CAN tools guide** | `docs/CAN_SIMULATION_TOOLS.md · docs/OBD2_PIDS.md` | vcan, can-utils, CANdevStudio, Redis notes |

### Dashboard views

The dashboard groups the live vehicle simulator into nine views. The screenshots below show the major panels and the data each view presents.

1. **Dashboard** — vehicle state, bus load, active nodes, gauges, and recent sensor trends.

   ![Dashboard overview with vehicle metrics, instrument gauges, and sensor trend lines](docs/screenshots/dashboard.png)

2. **CAN Bus Monitor** — live CAN frame log, protocol decoding, frame transmission controls, and bus statistics.

   ![CAN bus monitor with live frame log, decoded values, and bus statistics](docs/screenshots/can-bus-monitor.png)

3. **Chassis** — ABS and brake condition, wheel speeds, and steering-system readings.

   ![Chassis view showing brake status, wheel speeds, and steering data](docs/screenshots/chassis.png)

4. **Body & Climate** — door and security states, safety lights, and cabin climate controls.

   ![Body and climate view showing doors, safety lights, and climate-control values](docs/screenshots/body-climate.png)

5. **ADAS & TPMS** — collision and cruise status, lane and blind-spot indicators, and tire pressure and temperature.

   ![ADAS and tire-pressure view with driver-assistance and TPMS readings](docs/screenshots/adas-tpms.png)

6. **Diagnostics** — diagnostic trouble codes alongside a table of current sensor values and status.

   ![Diagnostics view with trouble codes and a live sensor data table](docs/screenshots/diagnostics.png)

7. **Network Topology** — vehicle network nodes and their powertrain, chassis, and body CAN status.

   ![Vehicle network topology diagram and CAN node status panels](docs/screenshots/network-topology.png)

8. **System** — protocol availability, Sensor API health, and related tool references.

   ![System view showing protocol status, API health, and tool references](docs/screenshots/system.png)

9. **Charts** — selectable time range and sensors for reviewing telemetry trends.

   ![Charts view with time-range and sensor selectors for telemetry](docs/screenshots/charts.png)

---

## Project layout

```
CAN_Project/
├── web/                    ← primary modern dashboard
├── dashboard/              ← same UI (alias)
├── api/sensor_api.py
├── docs/CAN_SIMULATION_TOOLS.md · docs/OBD2_PIDS.md
├── include/  src/
├── Makefile  CMakeLists.txt
└── start_dashboard.sh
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

---

## License

Educational / demonstration project.
