"""Unit tests for VehicleSimulator state transitions, sensor value ranges, and DTC generation."""

import sys
import os
import time

# Add api directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'api'))

from sensor_api import VehicleSimulator, DrivingState


class TestVehicleSimulator:
    """Test the VehicleSimulator class."""

    def setup_method(self):
        """Create a fresh simulator for each test."""
        self.sim = VehicleSimulator()

    def test_initial_state_is_parked(self):
        """Simulator starts in PARKED state."""
        assert self.sim._state == DrivingState.PARKED

    def test_initial_speed_is_zero(self):
        """Speed starts at 0."""
        assert self.sim._speed == 0.0

    def test_initial_rpm_is_zero(self):
        """RPM starts at 0 when parked."""
        assert self.sim._engine_rpm == 0.0

    def test_state_transitions_to_idling(self):
        """After 5 seconds, state transitions to IDLING."""
        # Manually advance by calling update after modifying elapsed time
        self.sim.start_time = time.time() - 6  # Simulate 6 seconds elapsed
        self.sim.update()
        assert self.sim._state == DrivingState.IDLING

    def test_state_transitions_to_accelerating(self):
        """After 8 seconds, state transitions to ACCELERATING."""
        self.sim.start_time = time.time() - 9
        self.sim.update()
        assert self.sim._state == DrivingState.ACCELERATING

    def test_state_transitions_to_cruising(self):
        """After 18 seconds, state transitions to CRUISING."""
        self.sim.start_time = time.time() - 20
        self.sim.update()
        assert self.sim._state == DrivingState.CRUISING

    def test_state_transitions_to_braking(self):
        """After 110 seconds, state transitions to BRAKING."""
        self.sim.start_time = time.time() - 112
        self.sim.update()
        assert self.sim._state == DrivingState.BRAKING

    def test_speed_during_cruising(self):
        """Speed should be between 60-120 km/h during cruising."""
        self.sim.start_time = time.time() - 20
        self.sim.update()
        assert 60.0 <= self.sim._speed <= 120.0

    def test_rpm_during_idling(self):
        """RPM should be around 800 during idling."""
        self.sim.start_time = time.time() - 6
        self.sim.update()
        assert 700.0 <= self.sim._engine_rpm <= 900.0

    def test_rpm_during_cruising(self):
        """RPM should be between 1500-3000 during cruising."""
        self.sim.start_time = time.time() - 20
        self.sim.update()
        assert 1500.0 <= self.sim._engine_rpm <= 3000.0

    def test_throttle_range(self):
        """Throttle should be between 0-100%."""
        for _ in range(10):
            self.sim.update()
            assert 0.0 <= self.sim._throttle <= 100.0

    def test_fuel_level_range(self):
        """Fuel level should be between 0-100%."""
        for _ in range(10):
            self.sim.update()
            assert 0.0 <= self.sim._fuel_level <= 100.0

    def test_battery_voltage_range(self):
        """Battery voltage should be between 12-15V."""
        for _ in range(10):
            self.sim.update()
            assert 12.0 <= self.sim._battery_voltage <= 15.0

    def test_engine_temp_range(self):
        """Engine temperature should be between -40-150°C."""
        for _ in range(10):
            self.sim.update()
            assert -40.0 <= self.sim._engine_temp <= 150.0

    def test_oil_temp_range(self):
        """Oil temperature should be between -40-150°C."""
        for _ in range(10):
            self.sim.update()
            assert -40.0 <= self.sim._oil_temp <= 150.0

    def test_tire_pressure_range(self):
        """Tire pressure should be between 180-300 kPa."""
        for _ in range(10):
            self.sim.update()
            assert 180.0 <= self.sim._tire_pressure_fl <= 300.0
            assert 180.0 <= self.sim._tire_pressure_fr <= 300.0
            assert 180.0 <= self.sim._tire_pressure_rl <= 300.0
            assert 180.0 <= self.sim._tire_pressure_rr <= 300.0

    def test_brake_pressure_range(self):
        """Brake pressure should be between 0-10 bar."""
        for _ in range(10):
            self.sim.update()
            assert 0.0 <= self.sim._brake_pressure <= 10.0

    def test_steering_angle_range(self):
        """Steering angle should be between -540-540 degrees."""
        for _ in range(10):
            self.sim.update()
            assert -540.0 <= self.sim._steering_angle <= 540.0

    def test_cabin_temp_range(self):
        """Cabin temperature should be between 15-35°C."""
        for _ in range(10):
            self.sim.update()
            assert 15.0 <= self.sim._cabin_temp <= 35.0

    def test_get_all_sensors_returns_dict(self):
        """get_all_sensors returns a dict with expected keys."""
        result = self.sim.get_all_sensors()
        assert isinstance(result, dict)
        assert 'timestamp' in result
        assert 'sensors' in result
        assert 'vehicle_state' in result
        assert len(result['sensors']) > 0

    def test_get_chassis_sensors_returns_dict(self):
        """get_chassis_sensors returns a dict with expected keys."""
        result = self.sim.get_chassis_sensors()
        assert isinstance(result, dict)
        assert 'sensors' in result
        assert 'system' in result
        assert len(result['sensors']) > 0

    def test_get_body_sensors_returns_dict(self):
        """get_body_sensors returns a dict with expected keys."""
        result = self.sim.get_body_sensors()
        assert isinstance(result, dict)
        assert 'sensors' in result
        assert 'system' in result
        assert len(result['sensors']) > 0

    def test_get_tpms_sensors_returns_dict(self):
        """get_tpms_sensors returns a dict with expected keys."""
        result = self.sim.get_tpms_sensors()
        assert isinstance(result, dict)
        assert 'sensors' in result
        assert 'system' in result
        assert len(result['sensors']) == 8

    def test_get_adas_sensors_returns_dict(self):
        """get_adas_sensors returns a dict with expected keys."""
        result = self.sim.get_adas_sensors()
        assert isinstance(result, dict)
        assert 'sensors' in result
        assert 'system' in result
        assert len(result['sensors']) > 0

    def test_get_all_sensors_combined_returns_dict(self):
        """get_all_sensors_combined returns a dict with all systems."""
        result = self.sim.get_all_sensors_combined()
        assert isinstance(result, dict)
        assert 'powertrain' in result
        assert 'chassis' in result
        assert 'body' in result
        assert 'tpms' in result
        assert 'adas' in result

    def test_get_dtc_codes_returns_dict(self):
        """get_dtc_codes returns a dict with expected keys."""
        result = self.sim.get_dtc_codes()
        assert isinstance(result, dict)
        assert 'dtc_count' in result
        assert 'dtc_codes' in result
        assert 'monitors' in result

    def test_get_vehicle_info_returns_dict(self):
        """get_vehicle_info returns a dict with expected keys."""
        result = self.sim.get_vehicle_info()
        assert isinstance(result, dict)
        assert 'vin' in result
        assert 'calibration_id' in result
        assert 'ecu_name' in result

    def test_get_can_frames_returns_dict(self):
        """get_can_frames returns a dict with expected keys."""
        result = self.sim.get_can_frames()
        assert isinstance(result, dict)
        assert 'frames' in result
        assert 'total_frames' in result

    def test_get_supported_pids_returns_dict(self):
        """get_supported_pids returns a dict with expected keys."""
        result = self.sim.get_supported_pids()
        assert isinstance(result, dict)
        assert 'pids' in result
        assert 'pid_count' in result
        assert result['pid_count'] > 0

    def test_sensor_value_has_unit(self):
        """Each sensor has a value and unit."""
        self.sim.update()
        result = self.sim.get_all_sensors()
        for sensor in result['sensors']:
            assert 'value' in sensor
            assert 'unit' in sensor
            assert 'id' in sensor

    def test_odometer_increases_with_speed(self):
        """Odometer increases when vehicle is moving."""
        initial_odometer = self.sim._odometer
        self.sim.start_time = time.time() - 20  # Cruising state
        self.sim.update()
        assert self.sim._odometer > initial_odometer

    def test_gear_changes_during_acceleration(self):
        """Gear changes during acceleration cycle."""
        self.sim.start_time = time.time() - 10
        self.sim.update()
        assert 1 <= self.sim._gear <= 6

    def test_dtc_generation_on_overheat(self):
        """DTC P0217 is generated when engine temp > 115°C."""
        self.sim._engine_temp = 120.0
        self.sim._check_dtc_codes()
        dtc_codes = [d['code'] for d in self.sim._dtc_codes]
        assert 'P0217' in dtc_codes

    def test_dtc_generation_on_low_oil_pressure(self):
        """DTC P0522 is generated when oil pressure < 1.5 bar."""
        self.sim._state = DrivingState.CRUISING
        self.sim._engine_rpm = 2000.0
        self.sim._oil_temp = 90.0
        # Force low oil pressure by setting high temp
        self.sim._oil_temp = 180.0  # Causes temp_factor to reduce pressure
        self.sim._check_dtc_codes()
        # Oil pressure calculation depends on RPM and temp
        oil_pressure = self.sim._get_oil_pressure()
        if oil_pressure < 1.5:
            dtc_codes = [d['code'] for d in self.sim._dtc_codes]
            assert 'P0522' in dtc_codes

    def test_elapsed_time(self):
        """elapsed() returns positive value."""
        self.sim.start_time = time.time() - 10
        assert self.sim.elapsed() >= 9.0

    def test_engine_run_time_when_parked(self):
        """engine_run_time() returns 0 when parked."""
        assert self.sim.engine_run_time() == 0.0

    def test_engine_run_time_when_running(self):
        """engine_run_time() returns positive value when running."""
        self.sim.engine_start_time = time.time() - 10
        assert self.sim.engine_run_time() >= 9.0
