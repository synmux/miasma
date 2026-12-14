"""Tests for the fake bus itself, where it must behave as rp2's `machine.I2C` does for the drivers to be tested fairly."""

import array
import struct

from fake_i2c import FakeDevice, FakeI2C

ADDRESS = 0x6A
REGISTER = 0x22
SIGNED_VALUES = (-2, 1000, -32768)


def test_readfrom_mem_into_fills_a_typed_buffer_byte_by_byte():
    device = FakeDevice(ADDRESS)
    device.write_registers(REGISTER, struct.pack("<3h", *SIGNED_VALUES))
    bus = FakeI2C(device)
    values = array.array("h", [0, 0, 0])
    bus.readfrom_mem_into(ADDRESS, REGISTER, memoryview(values))
    assert tuple(values) == SIGNED_VALUES


def test_readfrom_into_fills_a_typed_buffer_byte_by_byte():
    device = FakeDevice(ADDRESS)
    device.write_registers(REGISTER, struct.pack("<3h", *SIGNED_VALUES))
    bus = FakeI2C(device)
    bus.writeto(ADDRESS, bytes((REGISTER,)))
    values = array.array("h", [0, 0, 0])
    bus.readfrom_into(ADDRESS, memoryview(values))
    assert tuple(values) == SIGNED_VALUES


def test_readfrom_mem_into_still_fills_a_bytearray():
    device = FakeDevice(ADDRESS)
    device.write_registers(REGISTER, b"\x01\x02")
    bus = FakeI2C(device)
    buffer = bytearray(2)
    bus.readfrom_mem_into(ADDRESS, REGISTER, buffer)
    assert buffer == bytearray(b"\x01\x02")
