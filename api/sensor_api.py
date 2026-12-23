#!/usr/bin/env python3
"""
CAN Project – Full Vehicle Sensor API
Simulates a complete vehicle sensor suite including:
- OBD-II/ELM327 powertrain sensors (19 sensors)
- Chassis CAN: ABS/brakes, steering (10 sensors)
- Body CAN: doors, seatbelts, lights, climate (14 sensors)
- TPMS RF system: tire pressure and temperature (8 sensors)
- ADAS high-speed CAN: driver assistance (6 sensors)

Total: 57 sensors with realistic physics and CAN frame generation.

Endpoints:
    GET /api/sensors          – All OBD-II powertrain sensors
    GET /api/sensors/<id>     – Single sensor with raw CAN frame
    GET /api/chassis/sensors  – ABS/brakes, steering sensors
    GET /api/body/sensors     – Doors, seatbelts, lights, climate
    GET /api/adas/sensors     – Driver assistance sensors
    GET /api/tpms/sensors     – Tire pressure monitoring
    GET /api/all/sensors      – ALL sensors from all systems
    GET /api/can/frames       – Live CAN bus frame stream
    GET /api/obd2/pids        – Supported PID list
    GET /api/dtc              – Diagnostic Trouble Codes
    GET /api/vehicle/info     – Vehicle identification
    GET /api/health           – API health check
    GET /api/modbus/status    – Modbus TCP connection and input registers
"""

import json
import logging
import math
import os
import socket
import time
import random
import struct
from http.server import HTTPServer, BaseHTTPRequestHandler
from enum import Enum
from typing import Dict, List, Optional, Tuple

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s"
)
logger = logging.getLogger(__name__)

try:
    from .modbus_client import ModbusTcpReader
except ImportError:
    from modbus_client import ModbusTcpReader

# ---------------------------------------------------------------------------
# OBD-II PID Definitions
# ---------------------------------------------------------------------------

class OBD2PID:
    """Standard OBD-II Mode 01 PIDs with byte format and conversion formulas."""
    
    # PID -> (name, bytes_needed, unit, formula_description)
    PIDS = {
        0x04: ("Calculated Engine Load", 1, "%", "A × 100/255"),
        0x05: ("Engine Coolant Temperature", 1, "°C", "A − 40"),
        0x06: ("Short Term Fuel Trim Bank 1", 1, "%", "(A − 128) × 100/128"),
        0x07: ("Long Term Fuel Trim Bank 1", 1, "%", "(A − 128) × 100/128"),
        0x0A: ("Intake Manifold Pressure", 1, "kPa", "A"),
        0x0C: ("Engine RPM", 2, "rpm", "((A × 256) + B) / 4"),
        0x0D: ("Vehicle Speed", 1, "km/h", "A"),
        0x0E: ("Timing Advance", 1, "°", "A/2 − 64"),
        0x0F: ("Intake Air Temperature", 1, "°C", "A − 40"),
        0x10: ("Air Flow Rate (MAF)", 2, "g/s", "((A × 256) + B) / 100"),
        0x11: ("Throttle Position", 1, "%", "A × 100/255"),
        0x13: ("Ambient Air Temperature", 1, "°C", "A − 40"),
        0x1F: ("Run Time Since Engine Start", 2, "s", "(A × 256) + B"),
        0x2F: ("Fuel Tank Level Input", 1, "%", "A × 100/255"),
        0x42: ("Control Module Voltage", 2, "V", "((A × 256) + B) / 1000"),
        0x46: ("Ambient Air Temperature", 1, "°C", "A − 40"),
        0x5C: ("Engine Oil Temperature", 1, "°C", "A − 40"),
        0x5E: ("Engine Fuel Rate", 2, "L/h", "((A × 256) + B) / 20"),
    }

    @classmethod
    def decode(cls, pid: int, raw_bytes: bytes) -> float:
        """Decode raw OBD-II response bytes to engineering value."""
        if pid == 0x04:  # Engine Load
            return raw_bytes[0] * 100.0 / 255.0
        elif pid == 0x05:  # Coolant Temp
            return raw_bytes[0] - 40.0
        elif pid == 0x06:  # Short Term Fuel Trim
            return (raw_bytes[0] - 128) * 100.0 / 128.0
        elif pid == 0x07:  # Long Term Fuel Trim
            return (raw_bytes[0] - 128) * 100.0 / 128.0
        elif pid == 0x0A:  # Intake Manifold Pressure
            return float(raw_bytes[0])
        elif pid == 0x0C:  # Engine RPM
            return ((raw_bytes[0] * 256) + raw_bytes[1]) / 4.0
        elif pid == 0x0D:  # Vehicle Speed
            return float(raw_bytes[0])
        elif pid == 0x0E:  # Timing Advance
            return raw_bytes[0] / 2.0 - 64.0
        elif pid == 0x0F:  # Intake Air Temp
            return raw_bytes[0] - 40.0
        elif pid == 0x10:  # MAF
            return ((raw_bytes[0] * 256) + raw_bytes[1]) / 100.0
        elif pid == 0x11:  # Throttle Position
            return raw_bytes[0] * 100.0 / 255.0
        elif pid == 0x13:  # Ambient Air Temp
            return raw_bytes[0] - 40.0
        elif pid == 0x1F:  # Run Time
            return (raw_bytes[0] * 256) + raw_bytes[1]
        elif pid == 0x2F:  # Fuel Tank Level
            return raw_bytes[0] * 100.0 / 255.0
        elif pid == 0x42:  # Control Module Voltage
            return ((raw_bytes[0] * 256) + raw_bytes[1]) / 1000.0
        elif pid == 0x46:  # Ambient Air Temp
            return raw_bytes[0] - 40.0
        elif pid == 0x5C:  # Engine Oil Temp
            return raw_bytes[0] - 40.0
        elif pid == 0x5E:  # Engine Fuel Rate
            return ((raw_bytes[0] * 256) + raw_bytes[1]) / 20.0
        else:
            raise ValueError(f"Unknown PID: 0x{pid:02X}")

    @classmethod
    def encode(cls, pid: int, value: float) -> bytes:
        """Encode engineering value to raw OBD-II response bytes."""
        if pid == 0x04:  # Engine Load
            a = int(value * 255.0 / 100.0)
            return bytes([max(0, min(255, a))])
        elif pid == 0x05:  # Coolant Temp
            a = int(value + 40.0)
            return bytes([max(0, min(255, a))])
        elif pid == 0x06:  # Short Term Fuel Trim
            a = int(value * 128.0 / 100.0) + 128
            return bytes([max(0, min(255, a))])
        elif pid == 0x07:  # Long Term Fuel Trim
            a = int(value * 128.0 / 100.0) + 128
            return bytes([max(0, min(255, a))])
        elif pid == 0x0A:  # Intake Manifold Pressure
            a = int(value)
            return bytes([max(0, min(255, a))])
        elif pid == 0x0C:  # Engine RPM
            raw = int(value * 4.0)
            return bytes([(raw >> 8) & 0xFF, raw & 0xFF])
        elif pid == 0x0D:  # Vehicle Speed
            a = int(value)
            return bytes([max(0, min(255, a))])
        elif pid == 0x0E:  # Timing Advance
            a = int((value + 64.0) * 2.0)
            return bytes([max(0, min(255, a))])
        elif pid == 0x0F:  # Intake Air Temp
            a = int(value + 40.0)
            return bytes([max(0, min(255, a))])
        elif pid == 0x10:  # MAF
            raw = int(value * 100.0)
            return bytes([(raw >> 8) & 0xFF, raw & 0xFF])
        elif pid == 0x11:  # Throttle Position
            a = int(value * 255.0 / 100.0)
            return bytes([max(0, min(255, a))])
        elif pid == 0x13:  # Ambient Air Temp
            a = int(value + 40.0)
            return bytes([max(0, min(255, a))])
        elif pid == 0x1F:  # Run Time
            raw = int(value)
            return bytes([(raw >> 8) & 0xFF, raw & 0xFF])
        elif pid == 0x2F:  # Fuel Tank Level
            a = int(value * 255.0 / 100.0)
            return bytes([max(0, min(255, a))])
        elif pid == 0x42:  # Control Module Voltage
            raw = int(value * 1000.0)
            return bytes([(raw >> 8) & 0xFF, raw & 0xFF])
        elif pid == 0x46:  # Ambient Air Temp
            a = int(value + 40.0)
            return bytes([max(0, min(255, a))])
        elif pid == 0x5C:  # Engine Oil Temp
            a = int(value + 40.0)
            return bytes([max(0, min(255, a))])
        elif pid == 0x5E:  # Engine Fuel Rate
            raw = int(value * 20.0)
            return bytes([(raw >> 8) & 0xFF, raw & 0xFF])
        else:
            raise ValueError(f"Unknown PID: 0x{pid:02X}")


# ---------------------------------------------------------------------------
# CAN Frame Builder
# ---------------------------------------------------------------------------

class CANFrameBuilder:
    """Builds raw CAN frames for OBD-II request/response simulation."""
    
    @staticmethod
    def obd2_request(pid: int) -> dict:
        """Build OBD-II request CAN frame (Mode 01)."""
        # Request: 7DF (broadcast diagnostic ID)
        # Data: [length, mode, pid, 0x00 x 5]
        length = 2  # mode + pid
        data = bytes([length, 0x01, pid] + [0x00] * 5)
        return {
            "id": "7DF",
            "direction": "TX",
            "data": " ".join(f"{b:02X}" for b in data),
            "description": f"Mode 01 PID 0x{pid:02X} Request"
        }
    
    @staticmethod
    def obd2_response(pid: int, raw_bytes: bytes) -> dict:
        """Build OBD-II response CAN frame (Mode 01)."""
        # Response: 7E8 (ECU response ID)
        # Data: [length, 0x41, pid, data_bytes...]
        length = 2 + len(raw_bytes)  # 0x41 + pid + data
        data = bytes([length, 0x41, pid] + list(raw_bytes) + [0x00] * (7 - length))
        return {
            "id": "7E8",
            "direction": "RX",
            "data": " ".join(f"{b:02X}" for b in data),
            "description": f"Mode 01 PID 0x{pid:02X} Response"
        }


# ---------------------------------------------------------------------------
# Vehicle State Machine
# ---------------------------------------------------------------------------

class DrivingState(Enum):
    """Realistic driving states for simulation."""
    PARKED = "parked"
    IDLING = "idling"
    ACCELERATING = "accelerating"
    CRUISING = "cruising"
    DECELERATING = "decelerating"
    BRAKING = "braking"
    STOPPED = "stopped"


class VehicleSimulator:
    """
    Simulates a real vehicle's sensor data as if read from OBD-II PIDs.
    
    Uses a state machine to model realistic driving behavior including
    engine warm-up, acceleration patterns, fuel consumption, and
    temperature dynamics. Values are encoded as proper OBD-II PID responses
    with raw CAN frame data.
    """
    
    def __init__(self):
        self.start_time = time.time()
        self.engine_start_time = None
        self._state = DrivingState.PARKED
        self._speed = 0.0
        self._throttle = 0.0
        self._gear = 1  # Current gear (1-6 + R)
        self._odometer = 45230.5  # Starting odometer (km)
        self._fuel_level = 75.0  # Starting fuel level (%)
        self._engine_temp = 20.0  # Starting engine temp (ambient)
        self._oil_temp = 20.0  # Starting oil temp
        self._intake_air_temp = 22.0  # Intake air temp
        self._ambient_temp = 22.0  # Ambient temperature
        self._battery_voltage = 12.6  # Battery voltage
        self._engine_rpm = 0.0  # Engine RPM
        self._maf = 0.0  # Mass Air Flow
        self._map_pressure = 101.3  # Manifold Absolute Pressure (kPa)
        self._timing_advance = 10.0  # Timing advance degrees
        self._fuel_trim_st = 0.0  # Short term fuel trim
        self._fuel_trim_lt = 0.0  # Long term fuel trim
        self._fuel_rate = 0.0  # Fuel consumption rate L/h
        self._dtc_codes = []  # Active DTC codes
        self._can_frames = []  # Recent CAN frames for /api/can/frames
        self._frame_count = 0
        self._warmup_phase = True  # Engine warmup tracking
        
        # Driving cycle parameters
        self._cycle_time = 0.0
        self._next_state_change = 5.0  # First state change at 5 seconds
        
        # Vehicle info (simulated VIN)
        self._vin = "1HGBH41JXMN109186"
        self._calibration_id = "CAL-2024-001"
        self._ecu_name = "Powertrain Control Module"
        
        # ---- CHASSIS CAN: ABS/Brakes ----
        self._brake_pressure = 0.0  # bar
        self._wheel_speed_fl = 0.0  # km/h front left
        self._wheel_speed_fr = 0.0  # km/h front right
        self._wheel_speed_rl = 0.0  # km/h rear left
        self._wheel_speed_rr = 0.0  # km/h rear right
        self._abs_active = False
        self._brake_pad_wear_front = 72.0  # % remaining
        self._brake_pad_wear_rear = 68.0   # % remaining
        self._brake_fluid_level = 95.0     # %
        
        # ---- CHASSIS CAN: Steering ----
        self._steering_angle = 0.0    # degrees (-540 to +540)
        self._steering_rate = 0.0     # degrees/sec
        self._steering_torque = 0.0   # Nm
        self._eps_status = "normal"   # normal, warning, fault
        
        # ---- BODY CAN: Doors & Security ----
        self._door_fl = False   # front left driver
        self._door_fr = False   # front right passenger
        self._door_rl = False   # rear left
        self._door_rr = False   # rear right
        self._hood = False
        self._trunk = False
        self._seatbelt_driver = True   # buckled
        self._seatbelt_passenger = True
        self._vehicle_locked = False
        self._hazard_lights = False
        self._headlights = "off"  # off, parking, low, high
        self._wipers = "off"      # off, intermittent, low, high
        
        # ---- BODY CAN: Climate Control ----
        self._cabin_temp = 22.0       # °C
        self._target_temp = 21.0      # °C
        self._ac_compressor = False
        self._ac_pressure = 0.0       # bar
        self._fan_speed = 0           # 0-7
        self._defrost = False
        self._recirculation = False
        self._vent_mode = "auto"      # auto, feet, face, defrost, mix
        
        # ---- TPMS: Tire Pressure Monitoring System ----
        self._tire_pressure_fl = 230.0  # kPa front left
        self._tire_pressure_fr = 230.0  # kPa front right
        self._tire_pressure_rl = 230.0  # kPa rear left
        self._tire_pressure_rr = 230.0  # kPa rear right
        self._tire_temp_fl = 25.0       # °C
        self._tire_temp_fr = 25.0       # °C
        self._tire_temp_rl = 25.0       # °C
        self._tire_temp_rr = 25.0       # °C
        
        # ---- ADAS: Advanced Driver Assistance Systems ----
        self._distance_to_vehicle = 50.0   # meters (0 if no vehicle detected)
        self._vehicle_ahead_detected = False
        self._lane_departure_warning = False
        self._lane_position = 0.0          # -1.0 (left edge) to +1.0 (right edge), 0 = center
        self._forward_collision_warning = False
        self._collision_time = 0.0         # seconds to collision (0 if none)
        self._blind_spot_left = False
        self._blind_spot_right = False
        self._adaptive_cruise_active = False
        self._adaptive_cruise_set_speed = 0.0  # km/h
        self._adas_status = "normal"       # normal, warning, fault, degraded
    
    def elapsed(self) -> float:
        """Seconds since API start."""
        return time.time() - self.start_time
    
    def engine_run_time(self) -> float:
        """Seconds since engine start."""
        if self.engine_start_time is None:
            return 0.0
        return time.time() - self.engine_start_time
    
    def _update_driving_state(self):
        """Update vehicle driving state based on time-based driving cycle."""
        t = self.elapsed()
        self._cycle_time = t
        
        # Simulate a realistic driving cycle
        # Pattern: Park -> Start -> Drive -> Stop -> Drive -> Park (repeating)
        cycle_duration = 120.0  # 2-minute full cycle
        cycle_pos = t % cycle_duration
        
        if cycle_pos < 5.0:
            self._state = DrivingState.PARKED
            self._speed = 0.0
            self._throttle = 0.0
            self._engine_rpm = 0.0
            self.engine_start_time = None
        elif cycle_pos < 8.0:
            self._state = DrivingState.IDLING
            if self.engine_start_time is None:
                self.engine_start_time = time.time()
            self._speed = 0.0
            self._throttle = 0.0
            self._engine_rpm = 800.0 + random.uniform(-20, 20)
        elif cycle_pos < 18.0:
            self._state = DrivingState.ACCELERATING
            progress = (cycle_pos - 8.0) / 10.0
            self._throttle = min(80.0, progress * 100.0) + random.uniform(-3, 3)
            self._speed = min(120.0, progress * 130.0) + random.uniform(-2, 2)
            self._engine_rpm = 2000.0 + progress * 3000.0 + random.uniform(-100, 100)
            self._gear = min(6, int(progress * 5) + 1)
        elif cycle_pos < 50.0:
            self._state = DrivingState.CRUISING
            cruise_speed = 90.0 + 20.0 * math.sin((cycle_pos - 18.0) / 32.0)
            self._speed = cruise_speed + random.uniform(-1.5, 1.5)
            self._throttle = 25.0 + (cruise_speed / 120.0) * 20.0 + random.uniform(-2, 2)
            self._engine_rpm = 1800.0 + (cruise_speed / 120.0) * 1200.0 + random.uniform(-50, 50)
            self._gear = 5 if cruise_speed > 80 else 4
        elif cycle_pos < 60.0:
            self._state = DrivingState.DECELERATING
            progress = (cycle_pos - 50.0) / 10.0
            self._throttle = max(0.0, (1.0 - progress) * 30.0)
            self._speed = max(0.0, 90.0 * (1.0 - progress)) + random.uniform(-1, 1)
            self._engine_rpm = max(800.0, 1800.0 * (1.0 - progress * 0.5))
            self._gear = max(1, 5 - int(progress * 3))
        elif cycle_pos < 65.0:
            self._state = DrivingState.STOPPED
            self._speed = 0.0
            self._throttle = 0.0
            self._engine_rpm = 800.0 + random.uniform(-20, 20)
            self._gear = 1
        elif cycle_pos < 75.0:
            self._state = DrivingState.ACCELERATING
            progress = (cycle_pos - 65.0) / 10.0
            self._throttle = min(70.0, progress * 80.0) + random.uniform(-3, 3)
            self._speed = min(80.0, progress * 90.0) + random.uniform(-2, 2)
            self._engine_rpm = 1500.0 + progress * 2500.0 + random.uniform(-100, 100)
            self._gear = min(4, int(progress * 3) + 1)
        elif cycle_pos < 110.0:
            self._state = DrivingState.CRUISING
            self._speed = 60.0 + 15.0 * math.sin((cycle_pos - 75.0) / 35.0) + random.uniform(-1, 1)
            self._throttle = 20.0 + (self._speed / 80.0) * 15.0 + random.uniform(-2, 2)
            self._engine_rpm = 1500.0 + (self._speed / 80.0) * 1000.0 + random.uniform(-50, 50)
            self._gear = 4 if self._speed > 50 else 3
        elif cycle_pos < 115.0:
            self._state = DrivingState.BRAKING
            progress = (cycle_pos - 110.0) / 5.0
            self._throttle = 0.0
            self._speed = max(0.0, 60.0 * (1.0 - progress))
            self._engine_rpm = max(800.0, 1500.0 * (1.0 - progress * 0.6))
            self._gear = max(1, 4 - int(progress * 3))
        else:
            self._state = DrivingState.PARKED
            self._speed = 0.0
            self._throttle = 0.0
            self._engine_rpm = 0.0
            self.engine_start_time = None
        
        # Clamp values
        self._speed = max(0.0, self._speed)
        self._throttle = max(0.0, min(100.0, self._throttle))
        self._engine_rpm = max(0.0, self._engine_rpm)
    
    def _update_thermal_systems(self):
        """Update engine and oil temperature based on driving state."""
        run_time = self.engine_run_time()
        
        if self._state == DrivingState.PARKED and self.engine_start_time is None:
            # Engine off, cool down to ambient
            self._engine_temp += (self._ambient_temp - self._engine_temp) * 0.01
            self._oil_temp += (self._ambient_temp - self._oil_temp) * 0.005
        else:
            # Engine running - warm up or maintain temperature
            if self._warmup_phase and run_time < 300.0:  # 5-minute warmup
                warmup_rate = 0.3  # degrees per second during warmup
                target_temp = 90.0
                self._engine_temp += (target_temp - self._engine_temp) * 0.02
                self._oil_temp += (target_temp - 5.0 - self._oil_temp) * 0.01
                if self._engine_temp > 85.0:
                    self._warmup_phase = False
            else:
                # Normal operating temperature with load-dependent variation
                load_factor = self._speed / 120.0
                target_engine = 88.0 + load_factor * 8.0
                target_oil = 95.0 + load_factor * 10.0
                self._engine_temp += (target_engine - self._engine_temp) * 0.05
                self._oil_temp += (target_oil - self._oil_temp) * 0.03
            
            # Add small random fluctuations
            self._engine_temp += random.uniform(-0.3, 0.3)
            self._oil_temp += random.uniform(-0.2, 0.2)
        
        # Intake air temp follows ambient with slight variation
        self._intake_air_temp = self._ambient_temp + random.uniform(-1, 1)
    
    def _update_fuel_system(self):
        """Update fuel level and related parameters."""
        if self._state != DrivingState.PARKED or self.engine_start_time:
            # Fuel consumption based on speed and throttle
            base_consumption = 0.0005  # % per second at idle
            speed_factor = 1.0 + (self._speed / 120.0) * 2.0
            throttle_factor = 1.0 + (self._throttle / 100.0) * 1.5
            consumption = base_consumption * speed_factor * throttle_factor
            self._fuel_level = max(0.0, self._fuel_level - consumption)
            
            # Fuel rate in L/h (simulated)
            self._fuel_rate = 5.0 + (self._speed / 120.0) * 10.0 + (self._throttle / 100.0) * 5.0
        else:
            self._fuel_rate = 0.0
        
        # Fuel trims - simulate gradual learning
        self._fuel_trim_st = random.uniform(-5.0, 5.0)
        self._fuel_trim_lt = self._fuel_trim_lt * 0.99 + random.uniform(-0.5, 0.5)
        self._fuel_trim_lt = max(-25.0, min(25.0, self._fuel_trim_lt))
    
    def _update_air_intake(self):
        """Update MAF, MAP, and timing advance."""
        if self._state != DrivingState.PARKED or self.engine_start_time:
            # MAF: Mass Air Flow (g/s) - correlates with RPM and throttle
            self._maf = (self._engine_rpm / 1000.0) * (self._throttle / 100.0) * 150.0
            self._maf += random.uniform(-2, 2)
            self._maf = max(2.0, self._maf)  # Minimum idle airflow
            
            # MAP: Manifold Absolute Pressure (kPa)
            if self._throttle > 10:
                self._map_pressure = 30.0 + (self._throttle / 100.0) * 70.0
            else:
                self._map_pressure = 25.0 + random.uniform(-2, 2)
            self._map_pressure += random.uniform(-1, 1)
            self._map_pressure = max(20.0, min(101.3, self._map_pressure))
            
            # Timing advance: correlates with RPM
            self._timing_advance = 10.0 + (self._engine_rpm / 6000.0) * 25.0
            self._timing_advance += random.uniform(-1, 1)
        else:
            self._maf = 0.0
            self._map_pressure = 101.3  # Atmospheric pressure when engine off
            self._timing_advance = 0.0
    
    def _update_electrical(self):
        """Update battery voltage."""
        if self._state != DrivingState.PARKED or self.engine_start_time:
            # Alternator charging: ~14V when running
            self._battery_voltage = 13.8 + (self._engine_rpm / 6000.0) * 0.6
            self._battery_voltage += random.uniform(-0.1, 0.1)
        else:
            # Battery discharging slowly when off
            self._battery_voltage = max(12.0, self._battery_voltage - 0.001)
            self._battery_voltage += random.uniform(-0.02, 0.02)
    
    def _update_odometer(self):
        """Update odometer based on speed."""
        dt = 1.0  # Assume 1-second interval
        distance_km = (self._speed / 3600.0) * dt
        self._odometer += distance_km
    
    def _update_chassis_brakes(self):
        """Update ABS/brake system based on driving state."""
        # Brake pressure based on braking state
        if self._state == DrivingState.BRAKING:
            self._brake_pressure = 3.0 + random.uniform(0.5, 2.0)
        elif self._state == DrivingState.DECELERATING:
            self._brake_pressure = 1.0 + random.uniform(0, 0.5)
        else:
            self._brake_pressure = max(0.0, self._brake_pressure - 0.5)
        
        # ABS activates during hard braking at speed
        if self._brake_pressure > 4.0 and self._speed > 40.0:
            self._abs_active = random.random() < 0.3
        else:
            self._abs_active = False
        
        # Wheel speeds - slight variation from vehicle speed
        speed_variation = random.uniform(-2, 2)
        self._wheel_speed_fl = max(0.0, self._speed + speed_variation)
        self._wheel_speed_fr = max(0.0, self._speed + random.uniform(-2, 2))
        self._wheel_speed_rl = max(0.0, self._speed + random.uniform(-2, 2))
        self._wheel_speed_rr = max(0.0, self._speed + random.uniform(-2, 2))
        
        # During ABS, wheel speeds vary more
        if self._abs_active:
            self._wheel_speed_fl += random.uniform(-5, 5)
            self._wheel_speed_fr += random.uniform(-5, 5)
            self._wheel_speed_rl += random.uniform(-5, 5)
            self._wheel_speed_rr += random.uniform(-5, 5)
        
        # Brake pad wear slowly decreases with braking
        if self._brake_pressure > 2.0:
            self._brake_pad_wear_front = max(10.0, self._brake_pad_wear_front - 0.001)
            self._brake_pad_wear_rear = max(10.0, self._brake_pad_wear_rear - 0.0008)
        
        # Brake fluid level slowly decreases
        self._brake_fluid_level = max(80.0, self._brake_fluid_level - 0.0001)
    
    def _update_steering(self):
        """Update steering system based on driving state."""
        # Steering angle varies during driving
        if self._state in (DrivingState.CRUISING, DrivingState.ACCELERATING):
            # Small corrections while driving
            target_angle = 5.0 * math.sin(self.elapsed() / 3.0)
            self._steering_angle += (target_angle - self._steering_angle) * 0.1
            self._steering_rate = random.uniform(-10, 10)
        elif self._state == DrivingState.BRAKING:
            # Straighten during braking
            self._steering_angle *= 0.8
            self._steering_rate = random.uniform(-5, 5)
        else:
            self._steering_angle *= 0.9
            self._steering_rate = 0.0
        
        # Steering torque correlates with speed and angle
        if self._speed > 0:
            self._steering_torque = abs(self._steering_angle) * 0.05 * (1.0 + self._speed / 100.0)
            self._steering_torque += random.uniform(-0.1, 0.1)
        else:
            self._steering_torque = abs(self._steering_angle) * 0.1 + random.uniform(-0.05, 0.05)
        
        # EPS status - rare faults
        if random.random() < 0.0001:
            self._eps_status = "warning"
        elif random.random() < 0.01 and self._eps_status == "warning":
            self._eps_status = "normal"
    
    def _update_body_systems(self):
        """Update body CAN systems (doors, seatbelts, lights)."""
        # Doors - open when parked, close when driving
        if self._state == DrivingState.PARKED:
            # Random door events when parked
            if random.random() < 0.02:
                self._door_fl = not self._door_fl
            if random.random() < 0.005:
                self._trunk = not self._trunk
        else:
            # All doors closed while driving
            self._door_fl = False
            self._door_fr = False
            self._door_rl = False
            self._door_rr = False
            self._hood = False
            self._trunk = False
        
        # Seatbelt - driver buckled when driving
        if self._state != DrivingState.PARKED:
            self._seatbelt_driver = True
            self._seatbelt_passenger = random.random() < 0.9  # 90% chance passenger buckled
        else:
            if random.random() < 0.02:
                self._seatbelt_driver = not self._seatbelt_driver
                self._seatbelt_passenger = not self._seatbelt_passenger
        
        # Vehicle locked when parked and doors closed
        if self._state == DrivingState.PARKED and not any([self._door_fl, self._door_fr, self._door_rl, self._door_rr]):
            self._vehicle_locked = random.random() < 0.7
        else:
            self._vehicle_locked = False
        
        # Hazard lights - random activation
        if random.random() < 0.005:
            self._hazard_lights = not self._hazard_lights
        
        # Headlights - based on time of day simulation
        t = self.elapsed()
        if t % 3600 < 1200:  # Simulated "night" period
            self._headlights = "low" if random.random() < 0.8 else "high"
        else:
            self._headlights = "off" if random.random() < 0.7 else "parking"
        
        # Wipers - random activation
        if random.random() < 0.01:
            wiper_states = ["off", "off", "off", "intermittent", "low", "high"]
            self._wipers = random.choice(wiper_states)
    
    def _update_climate_control(self):
        """Update climate control system."""
        # Cabin temp changes based on AC/heating
        if self._ac_compressor:
            self._cabin_temp += (self._target_temp - self._cabin_temp) * 0.05
        elif self._cabin_temp < self._target_temp:
            self._cabin_temp += (self._target_temp - self._cabin_temp) * 0.02
        else:
            self._cabin_temp += (self._ambient_temp - self._cabin_temp) * 0.01
        
        self._cabin_temp += random.uniform(-0.2, 0.2)
        
        # AC compressor on when needed
        if self._state != DrivingState.PARKED or self.engine_start_time:
            if self._cabin_temp > self._target_temp + 1.0:
                self._ac_compressor = True
                self._ac_pressure = 6.0 + random.uniform(-0.5, 0.5)
            elif self._cabin_temp < self._target_temp - 1.0:
                self._ac_compressor = False
                self._ac_pressure = 0.0
            else:
                self._ac_pressure = max(0.0, self._ac_pressure - 0.1)
                if self._ac_pressure < 0.5:
                    self._ac_compressor = False
        else:
            self._ac_compressor = False
            self._ac_pressure = 0.0
        
        # Fan speed based on temp difference
        temp_diff = abs(self._cabin_temp - self._target_temp)
        if temp_diff > 3.0:
            self._fan_speed = min(7, int(temp_diff))
        elif temp_diff > 1.0:
            self._fan_speed = random.choice([2, 3, 4])
        elif self._ac_compressor:
            self._fan_speed = random.choice([1, 2])
        else:
            self._fan_speed = 0
        
        # Defrost when cold
        self._defrost = self._ambient_temp < 5.0 and random.random() < 0.3
        
        # Recirculation when AC on
        self._recirculation = self._ac_compressor and random.random() < 0.6
    
    def _update_tpms(self):
        """Update Tire Pressure Monitoring System."""
        # Base tire pressure ~230 kPa, increases slightly with speed (friction heat)
        # Target pressure = base + speed_effect + temp_effect
        base_pressure = 230.0  # kPa cold tire pressure
        speed_effect = (self._speed / 120.0) * 15.0  # up to +15 kPa at 120 km/h
        temp_effect = max(0, self._ambient_temp - 20.0) * 0.5  # +0.5 kPa per °C above 20°C
        target_pressure = base_pressure + speed_effect + temp_effect
        
        # Smoothly approach target pressure
        self._tire_pressure_fl += (target_pressure - self._tire_pressure_fl) * 0.02
        self._tire_pressure_fr += (target_pressure - self._tire_pressure_fr) * 0.02
        self._tire_pressure_rl += (target_pressure - self._tire_pressure_rl) * 0.02
        self._tire_pressure_rr += (target_pressure - self._tire_pressure_rr) * 0.02
        
        # Slow pressure loss over time (simulated slow leak)
        self._tire_pressure_fl = max(180.0, self._tire_pressure_fl - 0.005)
        self._tire_pressure_fr = max(180.0, self._tire_pressure_fr - 0.005)
        self._tire_pressure_rl = max(180.0, self._tire_pressure_rl - 0.005)
        self._tire_pressure_rr = max(180.0, self._tire_pressure_rr - 0.005)
        
        # Add small random variation
        self._tire_pressure_fl += random.uniform(-0.3, 0.3)
        self._tire_pressure_fr += random.uniform(-0.3, 0.3)
        self._tire_pressure_rl += random.uniform(-0.3, 0.3)
        self._tire_pressure_rr += random.uniform(-0.3, 0.3)
        
        # Tire temperature based on speed and ambient
        if self._speed > 0:
            target_tire_temp = self._ambient_temp + (self._speed / 120.0) * 20.0
            self._tire_temp_fl += (target_tire_temp - self._tire_temp_fl) * 0.02
            self._tire_temp_fr += (target_tire_temp - self._tire_temp_fr) * 0.02
            self._tire_temp_rl += (target_tire_temp - self._tire_temp_rl) * 0.02
            self._tire_temp_rr += (target_tire_temp - self._tire_temp_rr) * 0.02
        else:
            self._tire_temp_fl += (self._ambient_temp - self._tire_temp_fl) * 0.01
            self._tire_temp_fr += (self._ambient_temp - self._tire_temp_fr) * 0.01
            self._tire_temp_rl += (self._ambient_temp - self._tire_temp_rl) * 0.01
            self._tire_temp_rr += (self._ambient_temp - self._tire_temp_rr) * 0.01
        
        self._tire_temp_fl += random.uniform(-0.3, 0.3)
        self._tire_temp_fr += random.uniform(-0.3, 0.3)
        self._tire_temp_rl += random.uniform(-0.3, 0.3)
        self._tire_temp_rr += random.uniform(-0.3, 0.3)
    
    def _update_adas(self):
        """Update Advanced Driver Assistance Systems."""
        # Vehicle ahead detection based on driving state
        if self._state in (DrivingState.CRUISING, DrivingState.ACCELERATING):
            # Simulate vehicle ahead during cruising
            if random.random() < 0.7:
                self._vehicle_ahead_detected = True
                self._distance_to_vehicle = max(10.0, 50.0 + random.uniform(-20, 30))
                
                # Collision warning if too close
                if self._distance_to_vehicle < 25.0 and self._speed > 60.0:
                    self._forward_collision_warning = True
                    self._collision_time = max(1.0, self._distance_to_vehicle / (self._speed / 3.6))
                else:
                    self._forward_collision_warning = False
                    self._collision_time = 0.0
            else:
                self._vehicle_ahead_detected = False
                self._distance_to_vehicle = 0.0
                self._forward_collision_warning = False
                self._collision_time = 0.0
        else:
            self._vehicle_ahead_detected = False
            self._distance_to_vehicle = 0.0
            self._forward_collision_warning = False
            self._collision_time = 0.0
        
        # Lane position - slight drift with corrections
        self._lane_position = 0.0 + 0.3 * math.sin(self.elapsed() / 5.0)
        self._lane_position += random.uniform(-0.05, 0.05)
        self._lane_position = max(-0.9, min(0.9, self._lane_position))
        
        # Lane departure warning when near edge
        self._lane_departure_warning = abs(self._lane_position) > 0.7
        
        # Blind spot detection
        if self._state in (DrivingState.CRUISING, DrivingState.ACCELERATING):
            self._blind_spot_left = random.random() < 0.15
            self._blind_spot_right = random.random() < 0.15
        else:
            self._blind_spot_left = False
            self._blind_spot_right = False
        
        # Adaptive cruise control
        if self._state == DrivingState.CRUISING and self._vehicle_ahead_detected:
            if not self._adaptive_cruise_active and random.random() < 0.1:
                self._adaptive_cruise_active = True
                self._adaptive_cruise_set_speed = self._speed
            if self._adaptive_cruise_active:
                self._adaptive_cruise_set_speed = self._speed + random.uniform(-2, 2)
        elif self._state == DrivingState.PARKED:
            self._adaptive_cruise_active = False
            self._adaptive_cruise_set_speed = 0.0
        
        # ADAS status
        warning_count = sum([
            self._lane_departure_warning,
            self._forward_collision_warning,
            self._blind_spot_left,
            self._blind_spot_right
        ])
        if warning_count >= 2:
            self._adas_status = "warning"
        elif random.random() < 0.0001:
            self._adas_status = "degraded"
        else:
            self._adas_status = "normal"
    
    def _check_dtc_codes(self):
        """Check for diagnostic trouble codes based on sensor thresholds."""
        new_dtc = []
        
        # P0217: Engine Coolant Temperature Too High
        if self._engine_temp > 115.0:
            new_dtc.append({"code": "P0217", "description": "Engine Coolant Over Temperature",
                          "status": "active", "severity": "high"})
        
        # P0522: Engine Oil Pressure Low
        oil_pressure = self._get_oil_pressure()
        if oil_pressure < 1.5 and self._state != DrivingState.PARKED:
            new_dtc.append({"code": "P0522", "description": "Engine Oil Pressure Low",
                          "status": "active", "severity": "high"})
        
        # P0171: System Too Lean (Bank 1)
        if self._fuel_trim_st > 10.0:
            new_dtc.append({"code": "P0171", "description": "System Too Lean Bank 1",
                          "status": "pending", "severity": "medium"})
        
        # P0300: Random/Multiple Cylinder Misfire
        if self._engine_rpm > 0 and abs(self._fuel_trim_st) > 15.0:
            new_dtc.append({"code": "P0300", "description": "Random Multiple Cylinder Misfire",
                          "status": "pending", "severity": "high"})
        
        # P0128: Coolant Thermostat (Coolant Temp Below Regulating Temp)
        if self._warmup_phase and self.engine_run_time() > 300.0:
            new_dtc.append({"code": "P0128", "description": "Coolant Thermostat Below Regulating Temp",
                          "status": "pending", "severity": "low"})
        
        # P0420: Catalyst System Efficiency Below Threshold (simulated after long run)
        if self.engine_run_time() > 3600.0:  # After 1 hour
            new_dtc.append({"code": "P0420", "description": "Catalyst System Efficiency Below Threshold",
                          "status": "history", "severity": "medium"})
        
        # U0100: Lost Communication with ECM/PCM
        if random.random() < 0.001:  # Rare communication error
            new_dtc.append({"code": "U0100", "description": "Lost Communication with ECM/PCM",
                          "status": "pending", "severity": "medium"})
        
        self._dtc_codes = new_dtc
    
    def _generate_can_frames(self):
        """Generate simulated CAN bus frames for current sensor readings."""
        frames = []
        
        if self._state == DrivingState.PARKED and self.engine_start_time is None:
            return frames
        
        # Generate OBD-II request/response pairs for active PIDs
        active_pids = [0x0C, 0x0D, 0x05, 0x11, 0x2F, 0x42, 0x10, 0x0A]
        
        for pid in active_pids:
            # Get the raw bytes for this PID
            value = self._get_pid_value(pid)
            raw_bytes = OBD2PID.encode(pid, value)
            
            # Build request frame
            req_frame = CANFrameBuilder.obd2_request(pid)
            req_frame["timestamp"] = time.time()
            frames.append(req_frame)
            
            # Build response frame
            resp_frame = CANFrameBuilder.obd2_response(pid, raw_bytes)
            resp_frame["timestamp"] = time.time() + 0.001  # 1ms response delay
            frames.append(resp_frame)
            
            self._frame_count += 2
        
        # Add J1939 frames (truck/bus protocol)
        if self._speed > 0:
            # J1939 PGN 0xFC31 (Engine Speed and Vehicle Speed)
            j1939_id = "0x18FEF100"  # PGN 0xFC31, SA 0x00
            speed_bytes = struct.pack('<H', int(self._speed))
            rpm_bytes = struct.pack('<H', int(self._engine_rpm))
            j1939_data = " ".join(f"{b:02X}" for b in rpm_bytes + speed_bytes)
            frames.append({
                "id": j1939_id,
                "direction": "RX",
                "data": j1939_data,
                "description": "J1939 PGN 0xFC31 Engine Speed & Vehicle Speed",
                "timestamp": time.time()
            })
            self._frame_count += 1
        
        # Store recent frames
        self._can_frames.extend(frames)
        if len(self._can_frames) > 100:
            self._can_frames = self._can_frames[-100:]
        
        return frames
    
    def _get_pid_value(self, pid: int) -> float:
        """Get the current value for a given OBD-II PID."""
        if pid == 0x04:  # Engine Load
            return self._throttle * 0.8 + random.uniform(-2, 2)
        elif pid == 0x05:  # Coolant Temp
            return self._engine_temp
        elif pid == 0x06:  # Short Term Fuel Trim
            return self._fuel_trim_st
        elif pid == 0x07:  # Long Term Fuel Trim
            return self._fuel_trim_lt
        elif pid == 0x0A:  # Intake Manifold Pressure
            return self._map_pressure
        elif pid == 0x0C:  # Engine RPM
            return self._engine_rpm
        elif pid == 0x0D:  # Vehicle Speed
            return self._speed
        elif pid == 0x0E:  # Timing Advance
            return self._timing_advance
        elif pid == 0x0F:  # Intake Air Temp
            return self._intake_air_temp
        elif pid == 0x10:  # MAF
            return self._maf
        elif pid == 0x11:  # Throttle Position
            return self._throttle
        elif pid == 0x13:  # Ambient Air Temp
            return self._ambient_temp
        elif pid == 0x1F:  # Run Time
            return self.engine_run_time()
        elif pid == 0x2F:  # Fuel Tank Level
            return self._fuel_level
        elif pid == 0x42:  # Control Module Voltage
            return self._battery_voltage
        elif pid == 0x46:  # Ambient Air Temp
            return self._ambient_temp
        elif pid == 0x5C:  # Engine Oil Temp
            return self._oil_temp
        elif pid == 0x5E:  # Engine Fuel Rate
            return self._fuel_rate
        else:
            return 0.0
    
    def _get_oil_pressure(self) -> float:
        """Calculate oil pressure based on RPM and temperature."""
        if self._state == DrivingState.PARKED and self.engine_start_time is None:
            return 0.0
        base_pressure = 1.5
        rpm_factor = (self._engine_rpm / 6000.0) * 4.0
        temp_factor = 1.0 - max(0, (self._oil_temp - 90.0)) / 100.0
        pressure = (base_pressure + rpm_factor) * temp_factor
        pressure += random.uniform(-0.1, 0.1)
        return max(0.0, pressure)
    
    def update(self):
        """Update all vehicle systems - call once per second."""
        self._update_driving_state()
        self._update_thermal_systems()
        self._update_fuel_system()
        self._update_air_intake()
        self._update_electrical()
        self._update_odometer()
        self._update_chassis_brakes()
        self._update_steering()
        self._update_body_systems()
        self._update_climate_control()
        self._update_tpms()
        self._update_adas()
        self._check_dtc_codes()
        self._generate_can_frames()
    
    def get_sensor(self, sensor_id: str) -> Optional[dict]:
        """Get a single sensor reading with OBD-II PID info."""
        sensor_map = {
            "speed": (0x0D, "Vehicle Speed", "km/h"),
            "engine_temp": (0x05, "Engine Coolant Temperature", "°C"),
            "rpm": (0x0C, "Engine RPM", "rpm"),
            "fuel_level": (0x2F, "Fuel Tank Level", "%"),
            "battery_voltage": (0x42, "Control Module Voltage", "V"),
            "throttle": (0x11, "Throttle Position", "%"),
            "oil_pressure": (None, "Engine Oil Pressure", "bar"),
            "oil_temp": (0x5C, "Engine Oil Temperature", "°C"),
            "maf": (0x10, "Mass Air Flow", "g/s"),
            "map": (0x0A, "Intake Manifold Pressure", "kPa"),
            "intake_air_temp": (0x0F, "Intake Air Temperature", "°C"),
            "ambient_temp": (0x13, "Ambient Air Temperature", "°C"),
            "timing_advance": (0x0E, "Timing Advance", "°"),
            "fuel_trim_st": (0x06, "Short Term Fuel Trim", "%"),
            "fuel_trim_lt": (0x07, "Long Term Fuel Trim", "%"),
            "fuel_rate": (0x5E, "Engine Fuel Rate", "L/h"),
            "engine_load": (0x04, "Calculated Engine Load", "%"),
            "run_time": (0x1F, "Run Time Since Engine Start", "s"),
            "odometer": (None, "Odometer", "km"),
        }
        
        if sensor_id not in sensor_map:
            return None
        
        pid, name, unit = sensor_map[sensor_id]
        
        if sensor_id == "oil_pressure":
            value = self._get_oil_pressure()
        elif sensor_id == "odometer":
            value = self._odometer
        else:
            value = self._get_pid_value(pid)
        
        result = {
            "id": sensor_id,
            "name": name,
            "value": round(value, 2),
            "unit": unit,
            "timestamp": time.time()
        }
        
        if pid is not None:
            raw_bytes = OBD2PID.encode(pid, value)
            result["pid"] = f"0x{pid:02X}"
            result["raw_bytes"] = " ".join(f"{b:02X}" for b in raw_bytes)
            result["can_frame"] = CANFrameBuilder.obd2_response(pid, raw_bytes)
        
        return result
    
    def get_all_sensors(self) -> dict:
        """Get all sensor readings with OBD-II PID information."""
        sensors = []
        
        for sensor_id in ["speed", "rpm", "engine_temp", "oil_temp", "throttle",
                         "fuel_level", "battery_voltage", "maf", "map",
                         "intake_air_temp", "ambient_temp", "timing_advance",
                         "fuel_trim_st", "fuel_trim_lt", "fuel_rate",
                         "engine_load", "oil_pressure", "run_time", "odometer"]:
            sensor = self.get_sensor(sensor_id)
            if sensor:
                sensors.append(sensor)
        
        return {
            "timestamp": time.time(),
            "uptime": round(self.elapsed(), 1),
            "engine_run_time": round(self.engine_run_time(), 1),
            "vehicle_state": self._state.value,
            "gear": self._gear,
            "sensors": sensors,
            "dtc_count": len(self._dtc_codes),
            "can_frame_count": self._frame_count
        }
    
    def get_dtc_codes(self) -> dict:
        """Get current Diagnostic Trouble Codes."""
        return {
            "timestamp": time.time(),
            "dtc_count": len(self._dtc_codes),
            "dtc_codes": self._dtc_codes,
            "monitors": {
                "misfire": "completed",
                "fuel_system": "completed",
                "components": "completed",
                "catalyst": "completed" if self.engine_run_time() < 3600 else "not_ready",
                "heated_catalyst": "completed",
                "evap_system": "completed",
                "secondary_air": "not_applicable",
                "ac_refrigerant": "not_applicable",
                "oxygen_sensor": "completed",
                "oxygen_sensor_heater": "completed",
                "egr_system": "completed"
            }
        }
    
    def get_vehicle_info(self) -> dict:
        """Get vehicle identification information."""
        return {
            "vin": self._vin,
            "calibration_id": self._calibration_id,
            "ecu_name": self._ecu_name,
            "protocol": "ISO 15765-4 (CAN 11b/500k)",
            "obd2_standard": "EOBD/EOBD",
            "pids_supported": len(OBD2PID.PIDS),
            "timestamp": time.time()
        }
    
    def get_can_frames(self, limit: int = 50) -> dict:
        """Get recent CAN bus frames."""
        frames = self._can_frames[-limit:]
        return {
            "timestamp": time.time(),
            "total_frames": self._frame_count,
            "frame_count": len(frames),
            "frames": frames
        }
    
    def get_supported_pids(self) -> dict:
        """Get list of supported OBD-II PIDs."""
        pids = []
        for pid, (name, bytes_needed, unit, formula) in OBD2PID.PIDS.items():
            pids.append({
                "pid": f"0x{pid:02X}",
                "name": name,
                "bytes": bytes_needed,
                "unit": unit,
                "formula": formula
            })
        return {
            "timestamp": time.time(),
            "pid_count": len(pids),
            "pids": pids
        }
    
    # -----------------------------------------------------------------------
    # Chassis CAN sensors
    # -----------------------------------------------------------------------
    
    def get_chassis_sensors(self) -> dict:
        """Get all chassis CAN sensors (ABS/brakes + steering)."""
        sensors = [
            # ABS/Brakes
            {"id": "brake_pressure", "name": "Brake Pressure", "value": round(self._brake_pressure, 2), "unit": "bar",
             "can_id": "0x120", "description": "Hydraulic brake line pressure"},
            {"id": "wheel_speed_fl", "name": "Wheel Speed Front Left", "value": round(self._wheel_speed_fl, 1), "unit": "km/h",
             "can_id": "0x121", "description": "Front left wheel rotational speed"},
            {"id": "wheel_speed_fr", "name": "Wheel Speed Front Right", "value": round(self._wheel_speed_fr, 1), "unit": "km/h",
             "can_id": "0x122", "description": "Front right wheel rotational speed"},
            {"id": "wheel_speed_rl", "name": "Wheel Speed Rear Left", "value": round(self._wheel_speed_rl, 1), "unit": "km/h",
             "can_id": "0x123", "description": "Rear left wheel rotational speed"},
            {"id": "wheel_speed_rr", "name": "Wheel Speed Rear Right", "value": round(self._wheel_speed_rr, 1), "unit": "km/h",
             "can_id": "0x124", "description": "Rear right wheel rotational speed"},
            {"id": "abs_active", "name": "ABS Active", "value": int(self._abs_active), "unit": "bool",
             "can_id": "0x125", "description": "ABS system currently active"},
            {"id": "brake_pad_wear_front", "name": "Brake Pad Wear Front", "value": round(self._brake_pad_wear_front, 1), "unit": "%",
             "can_id": "0x126", "description": "Front brake pad remaining life"},
            {"id": "brake_pad_wear_rear", "name": "Brake Pad Wear Rear", "value": round(self._brake_pad_wear_rear, 1), "unit": "%",
             "can_id": "0x127", "description": "Rear brake pad remaining life"},
            {"id": "brake_fluid_level", "name": "Brake Fluid Level", "value": round(self._brake_fluid_level, 1), "unit": "%",
             "can_id": "0x128", "description": "Brake fluid reservoir level"},
            # Steering
            {"id": "steering_angle", "name": "Steering Angle", "value": round(self._steering_angle, 1), "unit": "degrees",
             "can_id": "0x130", "description": "Steering wheel angle from center"},
            {"id": "steering_rate", "name": "Steering Rate", "value": round(self._steering_rate, 1), "unit": "deg/s",
             "can_id": "0x131", "description": "Steering wheel rotation rate"},
            {"id": "steering_torque", "name": "Steering Torque", "value": round(self._steering_torque, 2), "unit": "Nm",
             "can_id": "0x132", "description": "Torque applied to steering wheel"},
            {"id": "eps_status", "name": "EPS Status", "value": self._eps_status, "unit": "status",
             "can_id": "0x133", "description": "Electric Power Steering status"},
        ]
        return {
            "timestamp": time.time(),
            "system": "chassis_can",
            "bus": "Chassis CAN 29b/500k",
            "sensor_count": len(sensors),
            "sensors": sensors
        }
    
    # -----------------------------------------------------------------------
    # Body CAN sensors
    # -----------------------------------------------------------------------
    
    def get_body_sensors(self) -> dict:
        """Get all body CAN sensors (doors, seatbelts, lights, climate)."""
        sensors = [
            # Doors & Security
            {"id": "door_fl", "name": "Door Front Left", "value": self._door_fl, "unit": "bool",
             "can_id": "0x200", "description": "Driver door open/closed"},
            {"id": "door_fr", "name": "Door Front Right", "value": self._door_fr, "unit": "bool",
             "can_id": "0x201", "description": "Passenger door open/closed"},
            {"id": "door_rl", "name": "Door Rear Left", "value": self._door_rl, "unit": "bool",
             "can_id": "0x202", "description": "Rear left door open/closed"},
            {"id": "door_rr", "name": "Door Rear Right", "value": self._door_rr, "unit": "bool",
             "can_id": "0x203", "description": "Rear right door open/closed"},
            {"id": "hood", "name": "Hood", "value": self._hood, "unit": "bool",
             "can_id": "0x204", "description": "Engine hood open/closed"},
            {"id": "trunk", "name": "Trunk", "value": self._trunk, "unit": "bool",
             "can_id": "0x205", "description": "Trunk open/closed"},
            {"id": "seatbelt_driver", "name": "Seatbelt Driver", "value": self._seatbelt_driver, "unit": "bool",
             "can_id": "0x210", "description": "Driver seatbelt buckled"},
            {"id": "seatbelt_passenger", "name": "Seatbelt Passenger", "value": self._seatbelt_passenger, "unit": "bool",
             "can_id": "0x211", "description": "Passenger seatbelt buckled"},
            {"id": "vehicle_locked", "name": "Vehicle Locked", "value": self._vehicle_locked, "unit": "bool",
             "can_id": "0x212", "description": "Central locking status"},
            {"id": "hazard_lights", "name": "Hazard Lights", "value": self._hazard_lights, "unit": "bool",
             "can_id": "0x220", "description": "Hazard warning lights active"},
            {"id": "headlights", "name": "Headlights", "value": self._headlights, "unit": "status",
             "can_id": "0x221", "description": "Headlight mode (off/parking/low/high)"},
            {"id": "wipers", "name": "Wipers", "value": self._wipers, "unit": "status",
             "can_id": "0x222", "description": "Wiper mode (off/intermittent/low/high)"},
            # Climate Control
            {"id": "cabin_temp", "name": "Cabin Temperature", "value": round(self._cabin_temp, 1), "unit": "°C",
             "can_id": "0x230", "description": "Interior cabin temperature"},
            {"id": "target_temp", "name": "Target Temperature", "value": round(self._target_temp, 1), "unit": "°C",
             "can_id": "0x231", "description": "Climate control set temperature"},
            {"id": "ac_compressor", "name": "AC Compressor", "value": self._ac_compressor, "unit": "bool",
             "can_id": "0x232", "description": "AC compressor running"},
            {"id": "ac_pressure", "name": "AC Pressure", "value": round(self._ac_pressure, 2), "unit": "bar",
             "can_id": "0x233", "description": "AC refrigerant pressure"},
            {"id": "fan_speed", "name": "Fan Speed", "value": self._fan_speed, "unit": "level",
             "can_id": "0x234", "description": "Blower fan speed (0-7)"},
            {"id": "defrost", "name": "Defrost", "value": self._defrost, "unit": "bool",
             "can_id": "0x235", "description": "Defrost mode active"},
            {"id": "recirculation", "name": "Recirculation", "value": self._recirculation, "unit": "bool",
             "can_id": "0x236", "description": "Air recirculation mode"},
            {"id": "vent_mode", "name": "Vent Mode", "value": self._vent_mode, "unit": "status",
             "can_id": "0x237", "description": "Ventilation mode (auto/feet/face/defrost/mix)"},
        ]
        return {
            "timestamp": time.time(),
            "system": "body_can",
            "bus": "Body CAN 11b/125k",
            "sensor_count": len(sensors),
            "sensors": sensors
        }
    
    # -----------------------------------------------------------------------
    # TPMS sensors
    # -----------------------------------------------------------------------
    
    def get_tpms_sensors(self) -> dict:
        """Get Tire Pressure Monitoring System sensors."""
        sensors = [
            {"id": "tire_pressure_fl", "name": "Tire Pressure Front Left", "value": round(self._tire_pressure_fl, 1), "unit": "kPa",
             "rf_id": "TPMS-FL", "description": "Front left tire pressure"},
            {"id": "tire_pressure_fr", "name": "Tire Pressure Front Right", "value": round(self._tire_pressure_fr, 1), "unit": "kPa",
             "rf_id": "TPMS-FR", "description": "Front right tire pressure"},
            {"id": "tire_pressure_rl", "name": "Tire Pressure Rear Left", "value": round(self._tire_pressure_rl, 1), "unit": "kPa",
             "rf_id": "TPMS-RL", "description": "Rear left tire pressure"},
            {"id": "tire_pressure_rr", "name": "Tire Pressure Rear Right", "value": round(self._tire_pressure_rr, 1), "unit": "kPa",
             "rf_id": "TPMS-RR", "description": "Rear right tire pressure"},
            {"id": "tire_temp_fl", "name": "Tire Temperature Front Left", "value": round(self._tire_temp_fl, 1), "unit": "°C",
             "rf_id": "TPMS-FL", "description": "Front left tire temperature"},
            {"id": "tire_temp_fr", "name": "Tire Temperature Front Right", "value": round(self._tire_temp_fr, 1), "unit": "°C",
             "rf_id": "TPMS-FR", "description": "Front right tire temperature"},
            {"id": "tire_temp_rl", "name": "Tire Temperature Rear Left", "value": round(self._tire_temp_rl, 1), "unit": "°C",
             "rf_id": "TPMS-RL", "description": "Rear left tire temperature"},
            {"id": "tire_temp_rr", "name": "Tire Temperature Rear Right", "value": round(self._tire_temp_rr, 1), "unit": "°C",
             "rf_id": "TPMS-RR", "description": "Rear right tire temperature"},
        ]
        return {
            "timestamp": time.time(),
            "system": "tpms",
            "bus": "TPMS RF 433 MHz",
            "sensor_count": len(sensors),
            "sensors": sensors
        }
    
    # -----------------------------------------------------------------------
    # ADAS sensors
    # -----------------------------------------------------------------------
    
    def get_adas_sensors(self) -> dict:
        """Get Advanced Driver Assistance Systems sensors."""
        sensors = [
            {"id": "distance_to_vehicle", "name": "Distance to Vehicle Ahead", "value": round(self._distance_to_vehicle, 1), "unit": "m",
             "can_id": "0x300", "description": "Radar-measured distance to vehicle ahead"},
            {"id": "vehicle_ahead_detected", "name": "Vehicle Ahead Detected", "value": self._vehicle_ahead_detected, "unit": "bool",
             "can_id": "0x301", "description": "Radar detection of vehicle in front"},
            {"id": "lane_departure_warning", "name": "Lane Departure Warning", "value": self._lane_departure_warning, "unit": "bool",
             "can_id": "0x310", "description": "Lane departure warning active"},
            {"id": "lane_position", "name": "Lane Position", "value": round(self._lane_position, 3), "unit": "normalized",
             "can_id": "0x311", "description": "Vehicle position in lane (-1=left edge, 0=center, +1=right edge)"},
            {"id": "forward_collision_warning", "name": "Forward Collision Warning", "value": self._forward_collision_warning, "unit": "bool",
             "can_id": "0x320", "description": "Forward collision warning active"},
            {"id": "collision_time", "name": "Time to Collision", "value": round(self._collision_time, 2), "unit": "s",
             "can_id": "0x321", "description": "Estimated time to collision with vehicle ahead"},
            {"id": "blind_spot_left", "name": "Blind Spot Left", "value": self._blind_spot_left, "unit": "bool",
             "can_id": "0x330", "description": "Vehicle detected in left blind spot"},
            {"id": "blind_spot_right", "name": "Blind Spot Right", "value": self._blind_spot_right, "unit": "bool",
             "can_id": "0x331", "description": "Vehicle detected in right blind spot"},
            {"id": "adaptive_cruise_active", "name": "Adaptive Cruise Active", "value": self._adaptive_cruise_active, "unit": "bool",
             "can_id": "0x340", "description": "Adaptive cruise control engaged"},
            {"id": "adaptive_cruise_set_speed", "name": "Adaptive Cruise Set Speed", "value": round(self._adaptive_cruise_set_speed, 1), "unit": "km/h",
             "can_id": "0x341", "description": "Adaptive cruise target speed"},
            {"id": "adas_status", "name": "ADAS Status", "value": self._adas_status, "unit": "status",
             "can_id": "0x350", "description": "Overall ADAS system status"},
        ]
        return {
            "timestamp": time.time(),
            "system": "adas",
            "bus": "ADAS High-Speed CAN 29b/1M",
            "sensor_count": len(sensors),
            "sensors": sensors
        }
    
    # -----------------------------------------------------------------------
    # All sensors combined
    # -----------------------------------------------------------------------
    
    def get_all_sensors_combined(self) -> dict:
        """Get ALL sensors from all systems combined."""
        return {
            "timestamp": time.time(),
            "uptime": round(self.elapsed(), 1),
            "engine_run_time": round(self.engine_run_time(), 1),
            "vehicle_state": self._state.value,
            "gear": self._gear,
            "powertrain": self.get_all_sensors(),
            "chassis": self.get_chassis_sensors(),
            "body": self.get_body_sensors(),
            "tpms": self.get_tpms_sensors(),
            "adas": self.get_adas_sensors(),
            "dtc_count": len(self._dtc_codes),
            "can_frame_count": self._frame_count
        }


# ---------------------------------------------------------------------------
# Background Services (WebSocket, MQTT, TimescaleDB)
# ---------------------------------------------------------------------------

simulator = VehicleSimulator()
last_update = 0.0

# Lazy-imported background services
_ws_broadcaster = None
_mqtt_bridge = None
_ts_store = None
_modbus_reader = None


def _read_modbus_status() -> dict:
    """Read the local Modbus TCP register map, reusing a bounded poll cache."""
    global _modbus_reader
    try:
        configuration = (
            os.environ.get("MODBUS_HOST", "127.0.0.1"),
            int(os.environ.get("MODBUS_PORT", "1502")),
            int(os.environ.get("MODBUS_UNIT_ID", "1")),
            float(os.environ.get("MODBUS_TIMEOUT", "0.5")),
        )
        if _modbus_reader is None or _modbus_reader.configuration != configuration:
            _modbus_reader = ModbusTcpReader(*configuration)
    except (TypeError, ValueError) as error:
        return {
            "connected": False,
            "status": "offline",
            "host": os.environ.get("MODBUS_HOST", "127.0.0.1"),
            "port": os.environ.get("MODBUS_PORT", "1502"),
            "unit_id": os.environ.get("MODBUS_UNIT_ID", "1"),
            "function_code": 4,
            "registers": [],
            "reason": f"Invalid Modbus configuration: {error}",
        }
    return _modbus_reader.get_status()


def _with_modbus_sensor_data(sensor_data: dict, modbus_status: Optional[dict] = None) -> dict:
    """Apply connected Modbus readings while keeping other simulated sensors."""
    result = dict(sensor_data)
    status = modbus_status if modbus_status is not None else _read_modbus_status()
    register_values = {
        register["sensor_id"]: register
        for register in status.get("registers", [])
    } if status.get("connected") else {}

    sensors = []
    for sensor in result.get("sensors", []):
        updated_sensor = dict(sensor)
        register = register_values.get(sensor.get("id"))
        if register:
            updated_sensor["value"] = register["value"]
            updated_sensor["source"] = "modbus"
        else:
            updated_sensor["source"] = "simulator"
        sensors.append(updated_sensor)

    result["sensors"] = sensors
    result["data_source"] = "modbus" if register_values else "simulator"
    return result


def _get_all_sensors_with_modbus() -> dict:
    return _with_modbus_sensor_data(simulator.get_all_sensors())


def _get_all_sensors_combined_with_modbus() -> dict:
    result = simulator.get_all_sensors_combined()
    result["powertrain"] = _with_modbus_sensor_data(result["powertrain"])
    result["data_source"] = result["powertrain"]["data_source"]
    return result


def _init_background_services() -> None:
    """Initialize and start background services (WebSocket, MQTT, TimescaleDB)."""
    global _ws_broadcaster, _mqtt_bridge, _ts_store

    # --- WebSocket Broadcaster ---
    try:
        from websocket_server import WebSocketBroadcaster
        _ws_broadcaster = WebSocketBroadcaster(
            data_provider=_get_all_sensors_combined_with_modbus,
            host="0.0.0.0",
            port=8765,
            interval=1.0,
        )
        _ws_broadcaster.start()
        logger.info("WebSocket broadcaster started on port 8765")
    except ImportError:
        logger.warning(
            "WebSocket not available (pip install websockets). "
            "Dashboard will fall back to HTTP polling."
        )
    except Exception as e:
        logger.warning("WebSocket broadcaster failed to start: %s", e)

    # --- MQTT Bridge ---
    def _mqtt_command_handler(command: str, param_name: str, param_value: str) -> None:
        """Handle MQTT commands by modifying the simulator state."""
        if command == "set_headlights":
            valid = ["off", "parking", "low", "high"]
            if param_value in valid:
                simulator._headlights = param_value
                logger.info("MQTT command: headlights set to %s", param_value)
            else:
                logger.warning("Invalid headlight mode: %s", param_value)

        elif command == "set_target_temp":
            try:
                temp = float(param_value)
                temp = max(16.0, min(30.0, temp))
                simulator._target_temp = temp
                logger.info("MQTT command: target temp set to %.1f°C", temp)
            except ValueError:
                logger.warning("Invalid temperature value: %s", param_value)

        elif command == "set_wipers":
            valid = ["off", "intermittent", "low", "high"]
            if param_value in valid:
                simulator._wipers = param_value
                logger.info("MQTT command: wipers set to %s", param_value)
            else:
                logger.warning("Invalid wiper mode: %s", param_value)

        elif command == "toggle_hazard":
            simulator._hazard_lights = not simulator._hazard_lights
            logger.info("MQTT command: hazard lights toggled to %s", simulator._hazard_lights)

        elif command == "toggle_ac":
            simulator._ac_compressor = not simulator._ac_compressor
            logger.info("MQTT command: AC compressor toggled to %s", simulator._ac_compressor)

        else:
            logger.warning("Unknown MQTT command: %s", command)

    try:
        from mqtt_bridge import MQTTBridge
        _mqtt_bridge = MQTTBridge(
            data_provider=_get_all_sensors_combined_with_modbus,
            command_handler=_mqtt_command_handler,
            broker_host=os.environ.get("MQTT_HOST", "localhost"),
            broker_port=int(os.environ.get("MQTT_PORT", "1883")),
        )
        _mqtt_bridge.start()
        logger.info("MQTT bridge started")
    except ImportError:
        logger.warning(
            "MQTT not available (pip install paho-mqtt). "
            "Remote commands will not work."
        )
    except Exception as e:
        logger.warning("MQTT bridge failed to start: %s", e)

    # --- TimescaleDB Store ---
    db_password = os.environ.get("DB_PASSWORD", "")
    if not db_password or db_password == "CHANGE_ME":
        logger.warning(
            "TimescaleDB disabled: configure DB_PASSWORD to enable historical storage."
        )
    else:
        try:
            from timescale_store import TimescaleStore
            _ts_store = TimescaleStore(
                host=os.environ.get("DB_HOST", "localhost"),
                port=int(os.environ.get("DB_PORT", "5432")),
                database=os.environ.get("DB_NAME", "vehicle_sensors"),
                user=os.environ.get("DB_USER", "vehicle_api"),
                password=db_password,
            )
            _ts_store.start()
            logger.info("TimescaleDB store started")
        except ImportError:
            logger.warning(
                "TimescaleDB not available (pip install psycopg2-binary). "
                "Historical data will not be stored."
            )
        except Exception as e:
            logger.warning("TimescaleDB store failed to start: %s", e)


def _store_sensor_readings() -> None:
    """Store all current sensor readings in the TimescaleDB queue."""
    if _ts_store is None:
        return
    try:
        data = _get_all_sensors_combined_with_modbus()
        # Powertrain sensors
        if "powertrain" in data and "sensors" in data["powertrain"]:
            for s in data["powertrain"]["sensors"]:
                _ts_store.add_reading(
                    s["id"], s["value"], s.get("unit", ""), "powertrain"
                )
        # Chassis sensors
        if "chassis" in data and "sensors" in data["chassis"]:
            for s in data["chassis"]["sensors"]:
                _ts_store.add_reading(
                    s["id"], s["value"], s.get("unit", ""), "chassis"
                )
        # Body sensors
        if "body" in data and "sensors" in data["body"]:
            for s in data["body"]["sensors"]:
                _ts_store.add_reading(
                    s["id"], s["value"], s.get("unit", ""), "body"
                )
        # TPMS sensors
        if "tpms" in data and "sensors" in data["tpms"]:
            for s in data["tpms"]["sensors"]:
                _ts_store.add_reading(
                    s["id"], s["value"], s.get("unit", ""), "tpms"
                )
        # ADAS sensors
        if "adas" in data and "sensors" in data["adas"]:
            for s in data["adas"]["sensors"]:
                _ts_store.add_reading(
                    s["id"], s["value"], s.get("unit", ""), "adas"
                )
    except Exception as e:
        logger.error("Error storing sensor readings: %s", e)


def _shutdown_background_services() -> None:
    """Stop all background services gracefully."""
    global _ws_broadcaster, _mqtt_bridge, _ts_store
    if _ws_broadcaster is not None:
        _ws_broadcaster.stop()
    if _mqtt_bridge is not None:
        _mqtt_bridge.stop()
    if _ts_store is not None:
        _ts_store.stop()
    logger.info("All background services stopped")


# ---------------------------------------------------------------------------
# HTTP Handler
# ---------------------------------------------------------------------------


class SensorHandler(BaseHTTPRequestHandler):
    """Handle vehicle sensor API requests."""
    
    def do_GET(self):
        global last_update

        # Update simulation every second
        now = time.time()
        if now - last_update >= 1.0:
            simulator.update()
            last_update = now

            # Store sensor readings in TimescaleDB
            _store_sensor_readings()
        
        if self.path == "/api/health":
            self._json_response({
                "status": "ok",
                "uptime": round(simulator.elapsed(), 1),
                "engine_run_time": round(simulator.engine_run_time(), 1),
                "vehicle_state": simulator._state.value,
                "protocol": "OBD-II ISO 15765-4 (CAN 11b/500k)",
                "simulator": "Vehicle OBD-II PID Simulator"
            })
        
        elif self.path == "/api/sensors":
            self._json_response(_get_all_sensors_with_modbus())
        
        elif self.path.startswith("/api/sensors/"):
            sensor_id = self.path.split("/")[-1]
            sensor_data = _get_all_sensors_with_modbus()
            sensor = next(
                (item for item in sensor_data["sensors"] if item["id"] == sensor_id),
                None,
            )
            if sensor:
                self._json_response(sensor)
            else:
                self._json_response({"error": f"Unknown sensor: {sensor_id}"}, 404)
        
        elif self.path == "/api/can/frames":
            limit = 50
            if "?limit=" in self.path:
                try:
                    limit = int(self.path.split("?limit=")[1])
                except ValueError:
                    pass
            self._json_response(simulator.get_can_frames(limit))
        
        elif self.path == "/api/obd2/pids":
            self._json_response(simulator.get_supported_pids())
        
        elif self.path == "/api/dtc":
            self._json_response(simulator.get_dtc_codes())
        
        elif self.path == "/api/vehicle/info":
            self._json_response(simulator.get_vehicle_info())
        
        elif self.path == "/api/chassis/sensors":
            self._json_response(simulator.get_chassis_sensors())
        
        elif self.path == "/api/body/sensors":
            self._json_response(simulator.get_body_sensors())
        
        elif self.path == "/api/adas/sensors":
            self._json_response(simulator.get_adas_sensors())
        
        elif self.path == "/api/tpms/sensors":
            self._json_response(simulator.get_tpms_sensors())
        
        elif self.path == "/api/all/sensors":
            self._json_response(_get_all_sensors_combined_with_modbus())

        elif self.path == "/api/modbus/status":
            self._json_response(_read_modbus_status())

        elif self.path == "/api/db/status":
            # Database health check
            if _ts_store is not None:
                self._json_response({
                    "available": True,
                    **_ts_store.get_status(),
                })
            else:
                self._json_response({
                    "available": False,
                    "reason": "TimescaleDB store not initialized",
                })

        elif self.path == "/api/commands":
            # List available MQTT commands
            from mqtt_bridge import AVAILABLE_COMMANDS
            self._json_response({
                "mqtt_connected": _mqtt_bridge is not None and _mqtt_bridge.is_connected,
                "commands": AVAILABLE_COMMANDS,
            })

        elif self.path == "/api/ws/status":
            # WebSocket server status
            if _ws_broadcaster is not None:
                self._json_response({
                    "available": True,
                    "port": 8765,
                    "connected_clients": _ws_broadcaster.connected_count,
                })
            else:
                self._json_response({
                    "available": False,
                    "reason": "WebSocket server not initialized",
                })

        elif self.path == "/api/opcua/status":
            # Check whether the standalone OPC UA server is listening locally.
            opcua_host = os.environ.get("OPC_UA_HOST", "0.0.0.0")
            opcua_port = int(os.environ.get("OPC_UA_PORT", "4840"))
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(2)
            try:
                sock.connect(("127.0.0.1", opcua_port))
                is_running = True
            except (ConnectionRefusedError, OSError, socket.timeout):
                is_running = False
            finally:
                sock.close()
            self._json_response({
                "running": is_running,
                "endpoint": f"opc.tcp://{opcua_host}:{opcua_port}",
                "status": "active" if is_running else "stopped",
                "backend": "asyncua (real OPC UA server)" if is_running else "not running"
            })

        elif self.path == "/" or self.path == "/index.html":
            # Serve the dashboard HTML file
            web_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
            html_path = os.path.join(web_dir, "index.html")
            if os.path.isfile(html_path):
                with open(html_path, "rb") as f:
                    body = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(body)
            else:
                self._json_response({"error": "Dashboard not found at " + html_path}, 404)

        else:
            self._json_response({"error": "Not found", "available_endpoints": [
                "/api/sensors",
                "/api/sensors/<id>",
                "/api/chassis/sensors",
                "/api/body/sensors",
                "/api/adas/sensors",
                "/api/tpms/sensors",
                "/api/all/sensors",
                "/api/can/frames",
                "/api/obd2/pids",
                "/api/dtc",
                "/api/vehicle/info",
                "/api/health",
                "/api/db/status",
                "/api/commands",
                "/api/ws/status",
                "/api/modbus/status",
            ]}, 404)
    
    def _json_response(self, data, status=200):
        body = json.dumps(data, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)
    
    def log_message(self, format, *args):
        """Suppress default logging for cleaner output."""
        pass


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    port = 8080

    # Initialize background services before starting HTTP server
    _init_background_services()

    server = HTTPServer(("0.0.0.0", port), SensorHandler)
    print("=" * 60)
    print("  CAN Project – Full Vehicle Sensor API")
    print("  57 sensors across 5 vehicle systems")
    print("=" * 60)
    print(f"HTTP Server:  http://0.0.0.0:{port}")
    print(f"WebSocket:    ws://0.0.0.0:8765")
    print()
    print("Powertrain (OBD-II):")
    print("  GET /api/sensors        – All 19 powertrain sensors")
    print("  GET /api/sensors/<id>   – Single sensor with raw CAN frame")
    print("  GET /api/obd2/pids      – Supported PID list")
    print()
    print("Chassis CAN:")
    print("  GET /api/chassis/sensors – ABS/brakes + steering (13 sensors)")
    print()
    print("Body CAN:")
    print("  GET /api/body/sensors    – Doors, lights, climate (20 sensors)")
    print()
    print("TPMS RF:")
    print("  GET /api/tpms/sensors    – Tire pressure & temp (8 sensors)")
    print()
    print("ADAS:")
    print("  GET /api/adas/sensors    – Driver assistance (11 sensors)")
    print()
    print("Combined:")
    print("  GET /api/all/sensors     – ALL 57 sensors from all systems")
    print()
    print("Diagnostics:")
    print("  GET /api/can/frames      – Live CAN bus frame stream")
    print("  GET /api/dtc             – Diagnostic Trouble Codes")
    print("  GET /api/vehicle/info    – Vehicle identification")
    print("  GET /api/health          – API health check")
    print()
    print("New Endpoints:")
    print("  GET /api/db/status       – TimescaleDB health check")
    print("  GET /api/commands        – Available MQTT commands")
    print("  GET /api/ws/status       – WebSocket server status")
    print()
    print("Protocols: OBD-II ISO 15765-4, J1939, CANopen")
    print("Simulation: Realistic driving cycle with warmup patterns")
    print("Press Ctrl+C to stop\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        _shutdown_background_services()
        server.shutdown()


if __name__ == "__main__":
    main()
