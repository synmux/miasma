"""The Presto's Qw/ST I2C bus, which every Miasma board shares.

GPIO 40 and 41 carry the Qw/ST port as I2C0. The bus runs at 100 kHz because the AS3935's datasheet allows 400 kHz only
when it is alone on the bus, and the PMSA003I is specified for standard mode.

Pimoroni's breakout drivers accept this `machine.I2C`, but only a hardware `machine.I2C`, never a `SoftI2C`.
"""

from machine import I2C, Pin
from micropython import const

QWST_I2C_ID = const(0)
QWST_SDA_PIN = const(40)
QWST_SCL_PIN = const(41)
BUS_FREQUENCY_HZ = const(100_000)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Protocol

    class I2CBus(Protocol):
        """The `machine.I2C` methods that Miasma and the drivers it wraps call. Tests pass a fake that has them too.

        Leading double underscores mark the parameters positional-only for the type checker, matching the stubs,
        without the `/` syntax that MicroPython's compiler rejects.
        """

        def scan(self) -> "list[int]": ...
        def writeto(self, __address: int, __buffer: bytes, __stop: bool = True) -> int: ...
        def readfrom(self, __address: int, __count: int, __stop: bool = True) -> bytes: ...
        def readfrom_into(self, __address: int, __buffer: bytearray, __stop: bool = True) -> None: ...
        def writeto_mem(self, __address: int, __register: int, __buffer: bytes) -> None: ...
        def readfrom_mem(self, __address: int, __register: int, __count: int) -> bytes: ...
        def readfrom_mem_into(self, __address: int, __register: int, __buffer: bytearray) -> None: ...


def open_qwst_bus() -> I2C:
    """Open I2C0 on the Qw/ST port. Open it once and share it, because every board hangs off the same two wires."""
    return I2C(QWST_I2C_ID, sda=Pin(QWST_SDA_PIN), scl=Pin(QWST_SCL_PIN), freq=BUS_FREQUENCY_HZ)
