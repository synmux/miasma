"""Tests for miasma.bus: opening the Presto's Qw/ST bus."""

import machine

from miasma.bus import BUS_FREQUENCY_HZ, QWST_I2C_ID, QWST_SCL_PIN, QWST_SDA_PIN, open_qwst_bus


def test_open_qwst_bus_uses_i2c0_on_gpio_40_and_41_at_100_khz():
    bus = open_qwst_bus()
    assert isinstance(bus, machine.I2C)
    construction = bus.construction  # pyright: ignore[reportAttributeAccessIssue] - the fake I2C records this
    assert construction == (QWST_I2C_ID, QWST_SDA_PIN, QWST_SCL_PIN, BUS_FREQUENCY_HZ)
    assert (QWST_I2C_ID, QWST_SDA_PIN, QWST_SCL_PIN, BUS_FREQUENCY_HZ) == (0, 40, 41, 100_000)
