"""Unit tests for OBD2PID encode/decode roundtrip for all PIDs."""

import sys
import os

# Add api directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'api'))

from sensor_api import OBD2PID


class TestOBD2PIDRoundtrip:
    """Test that encode/decode roundtrip preserves values within tolerance."""

    def _roundtrip(self, pid, value, tolerance=1.0):
        """Helper: encode a value, decode it, and check it matches."""
        encoded = OBD2PID.encode(pid, value)
        decoded = OBD2PID.decode(pid, encoded)
        assert abs(decoded - value) <= tolerance, \
            f"PID 0x{pid:02X}: encoded {value}, decoded {decoded}, diff {abs(decoded - value):.2f}"

    def test_engine_load_roundtrip(self):
        """PID 0x04: Engine Load 0-100%."""
        self._roundtrip(0x04, 0.0, tolerance=0.5)
        self._roundtrip(0x04, 50.0, tolerance=0.5)
        self._roundtrip(0x04, 100.0, tolerance=0.5)

    def test_coolant_temp_roundtrip(self):
        """PID 0x05: Coolant Temperature -40 to 215°C."""
        self._roundtrip(0x05, -40.0, tolerance=0.5)
        self._roundtrip(0x05, 20.0, tolerance=0.5)
        self._roundtrip(0x05, 90.0, tolerance=0.5)
        self._roundtrip(0x05, 120.0, tolerance=0.5)

    def test_short_term_fuel_trim_roundtrip(self):
        """PID 0x06: Short Term Fuel Trim."""
        self._roundtrip(0x06, -100.0, tolerance=1.0)
        self._roundtrip(0x06, 0.0, tolerance=1.0)
        self._roundtrip(0x06, 50.0, tolerance=1.0)

    def test_long_term_fuel_trim_roundtrip(self):
        """PID 0x07: Long Term Fuel Trim."""
        self._roundtrip(0x07, -25.0, tolerance=1.0)
        self._roundtrip(0x07, 0.0, tolerance=1.0)
        self._roundtrip(0x07, 25.0, tolerance=1.0)

    def test_intake_manifold_pressure_roundtrip(self):
        """PID 0x0A: Intake Manifold Pressure 0-255 kPa."""
        self._roundtrip(0x0A, 0.0, tolerance=1.0)
        self._roundtrip(0x0A, 50.0, tolerance=1.0)
        self._roundtrip(0x0A, 101.3, tolerance=1.0)

    def test_engine_rpm_roundtrip(self):
        """PID 0x0C: Engine RPM 0-65535/4."""
        self._roundtrip(0x0C, 0.0, tolerance=0.25)
        self._roundtrip(0x0C, 800.0, tolerance=0.25)
        self._roundtrip(0x0C, 3000.0, tolerance=0.25)
        self._roundtrip(0x0C, 6000.0, tolerance=0.25)

    def test_vehicle_speed_roundtrip(self):
        """PID 0x0D: Vehicle Speed 0-255 km/h."""
        self._roundtrip(0x0D, 0.0, tolerance=1.0)
        self._roundtrip(0x0D, 50.0, tolerance=1.0)
        self._roundtrip(0x0D, 120.0, tolerance=1.0)
        self._roundtrip(0x0D, 200.0, tolerance=1.0)

    def test_timing_advance_roundtrip(self):
        """PID 0x0E: Timing Advance -64 to 63.5°."""
        self._roundtrip(0x0E, -64.0, tolerance=0.5)
        self._roundtrip(0x0E, 0.0, tolerance=0.5)
        self._roundtrip(0x0E, 10.0, tolerance=0.5)
        self._roundtrip(0x0E, 35.0, tolerance=0.5)

    def test_intake_air_temp_roundtrip(self):
        """PID 0x0F: Intake Air Temperature -40 to 215°C."""
        self._roundtrip(0x0F, -40.0, tolerance=0.5)
        self._roundtrip(0x0F, 22.0, tolerance=0.5)
        self._roundtrip(0x0F, 50.0, tolerance=0.5)

    def test_maf_roundtrip(self):
        """PID 0x10: MAF Air Flow 0-655.35 g/s."""
        self._roundtrip(0x10, 0.0, tolerance=0.01)
        self._roundtrip(0x10, 50.0, tolerance=0.01)
        self._roundtrip(0x10, 150.0, tolerance=0.01)
        self._roundtrip(0x10, 300.0, tolerance=0.01)

    def test_throttle_position_roundtrip(self):
        """PID 0x11: Throttle Position 0-100%."""
        self._roundtrip(0x11, 0.0, tolerance=0.5)
        self._roundtrip(0x11, 50.0, tolerance=0.5)
        self._roundtrip(0x11, 100.0, tolerance=0.5)

    def test_ambient_air_temp_roundtrip(self):
        """PID 0x13: Ambient Air Temperature -40 to 215°C."""
        self._roundtrip(0x13, -40.0, tolerance=0.5)
        self._roundtrip(0x13, 22.0, tolerance=0.5)
        self._roundtrip(0x13, 40.0, tolerance=0.5)

    def test_run_time_roundtrip(self):
        """PID 0x1F: Run Time Since Engine Start 0-65535 s."""
        self._roundtrip(0x1F, 0.0, tolerance=1.0)
        self._roundtrip(0x1F, 60.0, tolerance=1.0)
        self._roundtrip(0x1F, 3600.0, tolerance=1.0)

    def test_fuel_tank_level_roundtrip(self):
        """PID 0x2F: Fuel Tank Level 0-100%."""
        self._roundtrip(0x2F, 0.0, tolerance=0.5)
        self._roundtrip(0x2F, 50.0, tolerance=0.5)
        self._roundtrip(0x2F, 100.0, tolerance=0.5)

    def test_control_module_voltage_roundtrip(self):
        """PID 0x42: Control Module Voltage 0-65.535 V."""
        self._roundtrip(0x42, 12.0, tolerance=0.001)
        self._roundtrip(0x42, 13.8, tolerance=0.001)
        self._roundtrip(0x42, 14.4, tolerance=0.001)

    def test_ambient_temp_pid46_roundtrip(self):
        """PID 0x46: Ambient Air Temperature (alternate)."""
        self._roundtrip(0x46, -40.0, tolerance=0.5)
        self._roundtrip(0x46, 22.0, tolerance=0.5)

    def test_oil_temp_roundtrip(self):
        """PID 0x5C: Engine Oil Temperature -40 to 215°C."""
        self._roundtrip(0x5C, -40.0, tolerance=0.5)
        self._roundtrip(0x5C, 90.0, tolerance=0.5)
        self._roundtrip(0x5C, 120.0, tolerance=0.5)

    def test_fuel_rate_roundtrip(self):
        """PID 0x5E: Engine Fuel Rate 0-3276.75 L/h."""
        self._roundtrip(0x5E, 0.0, tolerance=0.05)
        self._roundtrip(0x5E, 5.0, tolerance=0.05)
        self._roundtrip(0x5E, 20.0, tolerance=0.05)
        self._roundtrip(0x5E, 50.0, tolerance=0.05)

    def test_all_pids_defined(self):
        """All PIDs in PIDS dict have encode/decode methods."""
        for pid in OBD2PID.PIDS:
            name = OBD2PID.PIDS[pid][0]
            # Test with a representative value
            if pid in (0x0C, 0x10, 0x1F, 0x42, 0x5E):
                value = 100.0  # 2-byte PIDs
            else:
                value = 50.0  # 1-byte PIDs
            try:
                encoded = OBD2PID.encode(pid, value)
                decoded = OBD2PID.decode(pid, encoded)
                # Just check it doesn't raise
                assert isinstance(decoded, (int, float))
            except Exception as e:
                assert False, f"PID 0x{pid:02X} ({name}) failed: {e}"

    def test_unknown_pid_raises(self):
        """Unknown PID raises ValueError."""
        import pytest
        with pytest.raises(ValueError):
            OBD2PID.decode(0xFF, bytes([0]))
        with pytest.raises(ValueError):
            OBD2PID.encode(0xFF, 0.0)
