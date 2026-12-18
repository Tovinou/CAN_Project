# CAN Simulation Tools

This document describes tools and methods for simulating CAN bus communication without physical hardware.

---

## Virtual CAN (Linux vcan)

The Linux kernel provides a virtual CAN interface for testing.

### Setup

```bash
# Load the vcan module
sudo modprobe vcan

# Create a virtual CAN interface
sudo ip link add dev vcan0 type vcan

# Bring it up
sudo ip link set up vcan0
```

### Using can-utils

```bash
# Monitor traffic
candump vcan0

# Send a frame
cansend vcan0 18FF50E5#01F4000000000000

# Send from a file
candump vcan0 > capture.log
candump -L capture.log vcan0
```

### Cleanup

```bash
sudo ip link delete vcan0
```

---

## CANdevStudio

CANdevStudio is a free Windows tool for CAN bus analysis and simulation.

### Features
- Real-time CAN frame monitoring
- Frame generation and playback
- J1939 decoding
- Graph visualization
- Script-based automation

### Getting Started
1. Download from https://www.can-devstudio.com/
2. Connect to a CAN interface (e.g., USB2CAN adapter)
3. Use the built-in simulator for hardware-free testing

---

## ICSim (ICS Engineering)

ICSim is a simulation environment for CAN and CANopen networks.

### Features
- Virtual CAN network simulation
- CANopen node simulation
- EDS/DCF file support
- Network analysis tools

---

## Cangaroo

Cangaroo is an open-source CAN bus analysis tool.

### Features
- CAN frame capture and analysis
- Database-driven signal decoding
- Real-time graphing
- Export to CSV/BLF

### Installation
```bash
pip install cangaroo
```

---

## Redis Streams (Optional)

For multi-client telemetry distribution, Redis Streams can be used as a message broker.

### Setup
```bash
# Start Redis
redis-server

# Publish sensor data
redis-cli XADD vehicle:sensors * speed 120 temp 95

# Subscribe to sensor data
redis-cli XREAD COUNT 10 STREAMS vehicle:sensors 0
```

### Integration
The Sensor API can optionally publish to Redis Streams, allowing multiple dashboards or analysis tools to consume the same data stream.

---

## Summary

| Tool | Platform | Hardware Required | Best For |
|------|----------|-------------------|----------|
| vcan + can-utils | Linux | No | Quick testing, scripts |
| CANdevStudio | Windows | Optional | J1939 analysis |
| ICSim | Windows | No | CANopen simulation |
| Cangaroo | Cross-platform | Optional | Signal decoding |
| Redis Streams | Cross-platform | No | Multi-client telemetry |
