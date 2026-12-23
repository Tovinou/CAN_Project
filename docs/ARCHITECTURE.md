# Architecture and implementation status

## Current data path

The C++ application is being evolved in layers rather than making protocol adapters call one another:

```text
VehicleApplication ──> DeviceManager
                 └──> CommandManager ──> shared process-variable DataModel
C++ sensor demo ───────────────────────> shared process-variable DataModel
                                              ├──> Modbus TCP server
                                              └──> OPC UA simulation

Python Sensor API ──> dashboard and HTTP clients (separate today)
Modbus TCP client ──> Modbus TCP server
Modbus RTU serial client ──> external RTU slave (read-only input-register reads)
J1939 / CANopen ──> current frame demonstrations (not model adapters yet)
```

`vcc::domain::ProcessVariable` carries a stable ID, display name, engineering value, type, unit, quality, access mode, and timestamp. `vcc::core::DataModel` is the shared in-process store: it validates registrations, keeps metadata stable, protects updates with a shared mutex, and returns deterministic snapshots for protocol reads. `VehicleApplication` composes the model, `DeviceManager`, and `CommandManager`; the device registry owns identity/state independently of protocols, while the command manager applies bounded, quality-checked writes to explicitly writable simulation variables subject to an interlock.

Sensors expose stable IDs and convert their current reading to a process-variable snapshot. The application assembles those values into the model. Protocol adapters depend on the model interface, not on sensor classes; Modbus TCP is read-only and refuses to publish non-`Good` quality as valid register data. OPC UA currently consumes the same model only in its logging/simulation backend—it is not a real OPC UA network endpoint.

## Boundaries and status

| Area | Current status |
| --- | --- |
| Process-variable model | Implemented: IDs, value/type/unit, quality, access, timestamp, synchronized update/read/snapshot |
| Application lifecycle | Implemented: simulation start/stop and composition of model, device registry, and command service |
| Device manager | Implemented: device identity/state registry and deterministic snapshots; not yet populated from live CAN devices |
| Command manager | Implemented simulation-only validation for writable variables, finite ranges, quality, and interlocks; no field-device control is exposed |
| Modbus TCP server | Implemented: function `0x04`, centralized mapping, read-only, loopback default, exception handling |
| Modbus TCP client | Implemented: IPv4 client, transaction/unit validation, socket timeout, function `0x04`, server exception propagation |
| Modbus RTU | Implemented read-only serial master for function `0x04`, CRC and frame validation, configurable baud/parity/stop bits; no physical RS-485 test yet |
| OPC UA | Simulation consumes shared model; no real OPC UA stack or endpoint yet |
| J1939 / CANopen | Existing demonstrations; not yet connected to the shared model or physical CAN |
| Python REST API | Existing service remains separate; no C++ data-model bridge yet |
| Commands | Implemented as an in-process simulation boundary; external command protocols and real vehicle control are not connected |

## Design constraints

- Protocol adapters consume domain snapshots and must not depend on other protocol adapters.
- A model update is distinct from an external command. All current Modbus registers remain read-only; command validation is currently exercised only in the C++ simulation core.
- Modbus TCP has no built-in authentication or encryption. Keep the listener on loopback or a trusted isolated interface and restrict it with a firewall.
- The demo process currently seeds a fixed sensor snapshot. Live sensor simulation, stale-data policy, event delivery, logging, and communication metrics are later milestones.

## Verification

Build the C++ targets and run tests:

```bash
cmake -S . -B build
cmake --build build
ctest --test-dir build --output-on-failure
```

The current tests exercise device registration/state, command range/access/quality/interlock validation, model registration/update/quality rules, Modbus mapping and range handling, TCP server/client request-response behavior, server exception propagation, RTU CRC/frame validation, and unsupported writes. Physical RTU/RS-485 behavior, CAN/model and Python REST integration, the C++ OPC UA stack, stress testing, and fault-injection remain future work.