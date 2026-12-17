"""Sensor readings built by hand, for the tests that feed miasma.conditions and what reads from it."""

from miasma.sensors import bme690, icp10125, pmsa003i


def icp10125_reading(pressure_pa: float = 101_325.0, temperature_celsius: float = 20.0) -> icp10125.Icp10125Reading:
    return icp10125.Icp10125Reading(pressure_pa, temperature_celsius)


def bme690_reading(
    temperature_celsius: float = 21.0,
    pressure_pa: float = 101_300.0,
    relative_humidity_percent: float = 45.0,
    gas_resistance_ohms: "float | None" = 50_000.0,
) -> bme690.Bme690Reading:
    return bme690.Bme690Reading(
        temperature_celsius,
        pressure_pa,
        relative_humidity_percent,
        gas_resistance_ohms,
        gas_resistance_ohms is not None,
        gas_resistance_ohms is not None,
    )


def pmsa003i_reading(pm2_5: int) -> pmsa003i.Pmsa003iReading:
    """A reading whose atmospheric PM2.5, the fifth data word, is `pm2_5`, and every other word 0."""
    return pmsa003i.Pmsa003iReading((0, 0, 0, 0, pm2_5, 0, 0, 0, 0, 0, 0, 0, 0))
