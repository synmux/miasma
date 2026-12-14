"""Self-test for the type-checking environment. `just typecheck` checks this file; nothing runs it.

Every line marked `pyright: ignore[...]` MUST raise that diagnostic. pyproject.toml makes
reportUnnecessaryTypeIgnoreComment an error, so if one of those lines starts passing (for example
because CPython's stdlib or a host package leaks back into resolution) the type check fails.
Every unmarked line must resolve cleanly.
"""

# MicroPython stdlib and the rp2 port, from the PyPI stubs in ./typings
import asyncio
import time

import machine
import network
import rp2
from micropython import const

# Pimoroni C modules: the audited 2024 stubs in stubs/pimoroni
from breakout_icp10125 import BreakoutICP10125

# Pimoroni C modules: the generated stubs in stubs/device
from breakout_as7343 import BreakoutAS7343
from breakout_bme69x import BreakoutBME69X
from breakout_scd41 import BreakoutSCD41
from picographics import DISPLAY_PRESTO, PicoGraphics
from picovector import PicoVector
from pimoroni_i2c import PimoroniI2C
from ulab import numpy

# Frozen Python modules: Pimoroni's and micropython-lib's real source in stubs/frozen
import datetime
import sdcard
from presto import Presto
from qwstpad import QwSTPad
from umqtt.simple import MQTTClient
from urllib import urequest

# Third-party sensor drivers that `just mip` installs: their real source in stubs/drivers
from ds3231_gen import DS3231
from DFRobot_AS3935_Lib import DFRobot_AS3935
from lsm6dsox import LSM6DSOX
from micropython_lis3mdl.lis3mdl import LIS3MDL

time.ticks_ms()
time.sleep_ms(1)
machine.Pin(0)
SAMPLE_INTERVAL_MS = const(1000)

# A real machine.I2C satisfies miasma.bus.I2CBus, the protocol that the sensor routes accept.
from miasma.bus import open_qwst_bus
from miasma.multiplexer import Route

Route(open_qwst_bus())

# Anything without the machine.I2C methods does not.
Route(SAMPLE_INTERVAL_MS)  # pyright: ignore[reportArgumentType]

# CPython-only stdlib modules do not exist on the Presto.
import pathlib  # pyright: ignore[reportMissingImports]
import subprocess  # pyright: ignore[reportMissingImports]

# Host-side packages from .venv do not exist on the Presto either.
import serial  # pyright: ignore[reportMissingImports]

# MicroPython's time module has no perf_counter.
time.perf_counter()  # pyright: ignore[reportAttributeAccessIssue]

# The 2024 stubs' function-style SCD41 API is gone; the firmware exposes the BreakoutSCD41 class.
from breakout_scd41 import init  # pyright: ignore[reportAttributeAccessIssue]
