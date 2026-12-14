"""A model of the SCD-41's command interface, with the mode rules from Sensirion's SCD4x datasheet.

The fake `breakout_scd41` driver in tests/fakes calls the methods below, and the wrapper's raw commands arrive through
`handle_write`. A command the real chip would refuse raises OSError(EIO), as a NACK does on rp2's `machine.I2C`.

The datasheet gives measure_single_shot an execution time of 5000 ms, and Sensirion's own driver waits that long before
the next command. This model takes the strictest reading and refuses every command until the measurement finishes.
Set `enforces_modes` to False for a chip that accepts commands at any time, to prove that the wrapper keeps the
rules itself.
"""

import time

from fake_i2c import EIO, FakeDevice

SCD41_ADDRESS = 0x62
POWER_DOWN = 0x36E0
WAKE_UP = 0x36F6
MEASURE_SINGLE_SHOT = 0x219D

SINGLE_SHOT_DURATION_MS = 5000
PERIODIC_INTERVAL_MS = {"normal": 5000, "low power": 30_000}


class FakeScd41(FakeDevice):
    def __init__(self, channel: "int | None" = None):
        super().__init__(SCD41_ADDRESS, channel)
        self.asleep = False
        self.enforces_modes = True
        self.periodic_mode = None
        self.next_periodic_data_ms = 0
        self.single_shot_finishes_ms = None
        self.data_ready = False
        self.measurement = (612.0, 21.5, 45.25)
        self.measurement_queue = []
        self.measurements_read = 0
        self.temperature_offset = 4.0
        self.altitude = 0
        self.ambient_pressure_hpa = 1013
        self.automatic_self_calibration = True
        self.forced_recalibration_correction = -12
        self.raw_commands = []

    def reject_forced_recalibration(self):
        """Make the next forced recalibration fail, as the sensor reports with 0xFFFF."""
        self.forced_recalibration_correction = None

    def nack(self):
        raise OSError(EIO)

    def settle(self):
        """Finish any measurement whose time has come."""
        now_ms = time.ticks_ms()
        if self.single_shot_finishes_ms is not None and time.ticks_diff(now_ms, self.single_shot_finishes_ms) >= 0:
            self.single_shot_finishes_ms = None
            self.data_ready = True
        if self.periodic_mode is not None and time.ticks_diff(now_ms, self.next_periodic_data_ms) >= 0:
            self.data_ready = True
            self.next_periodic_data_ms = time.ticks_add(now_ms, PERIODIC_INTERVAL_MS[self.periodic_mode])

    def require_awake(self):
        if self.asleep:
            self.nack()
        self.settle()
        if self.enforces_modes and self.single_shot_finishes_ms is not None:
            self.nack()

    def require_idle(self):
        self.require_awake()
        if self.enforces_modes and self.periodic_mode is not None:
            self.nack()

    def handle_write(self, data: bytes):
        command = (data[0] << 8) | data[1]
        self.raw_commands.append(command)
        if command == WAKE_UP:
            self.asleep = False
            self.nack()  # The SCD4x never acknowledges wake_up.
        elif command == POWER_DOWN:
            self.require_idle()
            self.asleep = True
            self.data_ready = False
        elif command == MEASURE_SINGLE_SHOT:
            self.require_idle()
            self.single_shot_finishes_ms = time.ticks_add(time.ticks_ms(), SINGLE_SHOT_DURATION_MS)
        else:
            raise AssertionError(f"the wrapper sent unexpected raw command 0x{command:04x}")

    def count_raw(self, command: int) -> int:
        return len([sent for sent in self.raw_commands if sent == command])

    def stop_periodic(self):
        self.require_awake()
        self.periodic_mode = None

    def reinit(self):
        self.require_idle()

    def start_periodic(self, periodic_mode: str):
        self.require_idle()
        self.periodic_mode = periodic_mode
        self.next_periodic_data_ms = time.ticks_add(time.ticks_ms(), PERIODIC_INTERVAL_MS[periodic_mode])

    def get_data_ready(self) -> bool:
        self.require_awake()
        return self.data_ready

    def read_measurement(self) -> "tuple[float, float, float]":
        self.require_awake()
        if not self.data_ready:
            self.nack()
        self.data_ready = False
        self.measurements_read += 1
        if self.measurement_queue:
            return self.measurement_queue.pop(0)
        return self.measurement

    def set_temperature_offset(self, offset_celsius: float):
        self.require_idle()
        self.temperature_offset = offset_celsius

    def get_temperature_offset(self) -> float:
        self.require_idle()
        return self.temperature_offset

    def set_altitude(self, altitude_metres: int):
        self.require_idle()
        self.altitude = altitude_metres

    def set_ambient_pressure(self, pressure_hpa: int):
        self.require_awake()
        self.ambient_pressure_hpa = pressure_hpa

    def set_automatic_self_calibration(self, enabled: bool):
        self.require_idle()
        self.automatic_self_calibration = enabled

    def get_automatic_self_calibration(self) -> bool:
        self.require_idle()
        return self.automatic_self_calibration

    def perform_forced_recalibration(self, target_ppm: int) -> "int | None":
        self.require_idle()
        return self.forced_recalibration_correction
