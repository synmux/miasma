"""A model of the BME690 for the fake `breakout_bme69x` driver: its configuration, heater, and one forced reading."""

from fake_i2c import FakeDevice

BME690_ADDRESS = 0x76
NEW_DATA = 0x80
GAS_VALID = 0x20
HEATER_STABLE = 0x10


class FakeBme690(FakeDevice):
    def __init__(self, address: int = BME690_ADDRESS, channel: "int | None" = None):
        super().__init__(address, channel)
        self.temperature_celsius = 23.5
        self.pressure_pa = 100_950.0
        self.relative_humidity_percent = 41.75
        self.gas_resistance_ohms = 152_300.0
        self.gas_valid = True
        self.heater_stable = True
        self.configuration = {}
        self.heater_requests = []
        self.readings_taken = 0

    def configure(self, filter_coefficient: int, standby_time: int, os_humidity: int, os_pressure: int, os_temp: int):
        self.configuration = {
            "filter": filter_coefficient,
            "standby_time": standby_time,
            "os_humidity": os_humidity,
            "os_pressure": os_pressure,
            "os_temp": os_temp,
        }

    def read_forced(self, heater_temperature: int, heater_duration_ms: int) -> "tuple[float, float, float, float, int]":
        self.heater_requests.append((heater_temperature, heater_duration_ms))
        self.readings_taken += 1
        status = NEW_DATA
        if self.gas_valid:
            status |= GAS_VALID
        if self.heater_stable:
            status |= HEATER_STABLE
        return (
            self.temperature_celsius,
            self.pressure_pa,
            self.relative_humidity_percent,
            self.gas_resistance_ohms,
            status,
        )
