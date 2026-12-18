# OBD-II PIDs Reference

This document lists common OBD-II (On-Board Diagnostics) Parameter IDs used in vehicle diagnostics over CAN bus.

---

## Mode 01 – Show Current Data

| PID | Parameter | Formula | Unit |
|-----|-----------|---------|------|
| 01 | Monitor status since DT clear | Bit field | – |
| 05 | Engine Coolant Temperature | A – 40 | °C |
| 0B | Vehicle Speed | A | km/h |
| 0C | Throttle Position | A × 100 / 255 | % |
| 0D | Engine RPM | (A×256 + B) / 4 | rpm |
| 0F | Intake Manifold Pressure | A | kPa |
| 10 | Timing Advance | A – 128 | ° |
| 11 | Intake Air Temp | A – 40 | °C |
| 13 | Air Flow Rate (MAF) | (A×256 + B) / 100 | g/s |
| 14 | Throttle Position B | A × 100 / 255 | % |
| 16 | Fuel Level | A × 100 / 255 | % |
| 19 | Fuel Pressure | A × 3 | kPa |
| 2C | Barometric Pressure | A | kPa |
| 2F | Control Module Voltage | (A×256 + B) / 1000 | V |
| 42 | Engine Load | A × 100 / 255 | % |
| 46 | Distance since DT clear | A×256 + B | km |

### Request Format

```
7DF [Mode] [PID]
```

Example – Request Vehicle Speed:
```
7DF 01 0B
```

Response:
```
7E8 41 0B 5A    → Speed = 0x5A = 90 km/h
```

---

## Mode 09 – Vehicle Information

| PID | Parameter | Description |
|-----|-----------|-------------|
| 02 | VIN Message Count | Number of VIN messages |
| 04 | VIN | Vehicle Identification Number (ASCII) |

---

## J1939 Common PGNs

J1939 uses Parameter Group Numbers (PGNs) instead of OBD-II PIDs.

| PGN | Name | Description |
|-----|------|-------------|
| 0x00EC (236) | Engine RPM | Engine speed |
| 0x00CF (207) | Engine Coolant Temp | Coolant temperature |
| 0x00CC (204) | Engine Oil Pressure | Oil pressure |
| 0x00CD (205) | Engine Oil Temp | Oil temperature |
| 0x00CE (206) | Engine Fuel Rate | Fuel consumption rate |
| 0x00CF (207) | Engine Coolant Temp | Coolant temperature |
| 0x00D0 (208) | Engine Fuel Level | Fuel level |
| 0x00D1 (209) | Engine Hours | Total engine hours |
| 0x00D2 (210) | Engine Torque | Engine torque |
| 0x00D3 (211) | Engine Power | Engine power |
| 0x00D4 (212) | Engine Speed | Engine speed (alternate) |
| 0xFECD (65229) | Vehicle Speed | Vehicle speed |
| 0xFECE (65230) | Vehicle Distance | Distance traveled |

### J1939 Frame Format

```
SA (Source Address) → DA (Destination Address)
PGN = Priority (3 bits) + DP (8 bits) + PF (8 bits)
```

Example – Engine Coolant Temperature:
```
ID: 18FEF600 (SA=0x00, PGN=0xFE00, DA=0xFE)
Data: 59 00 00 00 00 00 00 00  → Temp = 0x59 = 89°C
```

---

## CANopen Standard Objects

| Index | Subindex | Name | Description |
|-------|----------|------|-------------|
| 0x1000 | 0x00 | Supported Objects | Number of supported entries |
| 0x1001 | 0x00 | Module Type | Device type code |
| 0x1008 | 0x00 | Module Name | Device name string |
| 0x1018 | 0x00 | Module Info | Module information |
| 0x1400 | 0x00 | SDO Client | SDO client parameters |
| 0x1600 | 0x00 | TPDO 1 | Transmitted PDO 1 |
| 0x1800 | 0x00 | RPDO 1 | Received PDO 1 |

---

## Quick Reference

### Common J1939 IDs

| ID (hex) | PGN | Source | Description |
|-----------|-----|--------|-------------|
| 18FEF600 | 0xFE00 | ECU | Engine Coolant Temp |
| 18FF50E5 | 0xFF00 | Speed | Vehicle Speed |
| 18EFEC10 | 0xFE00 | ECU | Engine RPM |
| 18CF00FF | 0xCF00 | ECU | Engine Oil Pressure |

### OBD-II Mode 01 Quick Lookup

| PID | Parameter | Typical Range |
|-----|-----------|---------------|
| 05 | Coolant Temp | -40 to 215 °C |
| 0B | Speed | 0 to 255 km/h |
| 0D | RPM | 0 to 65535 rpm |
| 16 | Fuel Level | 0 to 100% |
| 2F | CM Voltage | 8 to 18 V |
