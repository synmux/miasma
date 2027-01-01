"""Keeps a microSD card mounted while Miasma runs: takes a card that fails off, and tries it again in the background.

`miasma.sd_card` gives a card up at its first failure, so that a bad card never holds Miasma for long. It may only have
been a bad contact, though, or a card that somebody took out to read. `Monitor.tick()` calls `CardKeeper.tick()` at
every idle call of the screen. Once the card has failed, the keeper unmounts it, waits, and starts whatever card is in
the slot, one short step to a call. A card that was missing at the start gets the same tries.

The first pause is FIRST_PAUSE_MS, and each one after it is twice as long, up to LONGEST_PAUSE_MS. An empty slot then
costs about 60 ms every 15 minutes. Only a card that has worked for STEADY_MS starts the pauses afresh, so that one that
comes and goes cannot fill the log. The serial console gets a line when a card is lost and a line when one is mounted,
and none for a try that fails: the engineering screen's system tab shows when the next one comes.

What a lost card means for the log and the history is their own business: `miasma.card_log` keeps its lines in RAM, and
`miasma.monitor` saves and loads once there is a card again.
"""

import time

from micropython import const

from miasma.console import log
from miasma.storage import (
    SD_MOUNT_POINT,
    sd_card_failure,
    sd_card_mount_steps,
    start_sd_card_job,
    unmount_sd_card,
)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator
    from typing import Callable

FIRST_PAUSE_MS = const(5_000)
LONGEST_PAUSE_MS = const(900_000)
STEADY_MS = const(600_000)


class CardKeeper:
    """Watches over the card. `mounted` is what `mount_sd_card()` returned at the start, and then says whether a card
    is mounted and works, as far as the last `tick()` knows. `losses` counts the cards that failed since then, and
    `problem` says what was wrong at the last look, or is None."""

    def __init__(self, mounted: bool, report: "Callable[[str], object]" = log):
        self.mounted = mounted
        self.losses = 0
        self.problem: "str | None" = None
        self.report = report
        self._steps: "Generator[int, None, None] | None" = None
        self._tries = 0
        self._pause_ms = FIRST_PAUSE_MS
        # Firmware without the driver cannot gain one without a restart, so there is nothing to try.
        self._has_driver = True
        self._due_ms = time.ticks_ms()
        self._mounted_at_ms = time.ticks_ms()
        if not mounted:
            self._wait_for_next_try()

    def next_try_ms(self) -> "int | None":
        """How long until the keeper goes to the slot again, or None when it has no reason to."""
        if self.mounted or not self._has_driver:
            return None
        return max(0, time.ticks_diff(self._due_ms, time.ticks_ms()))

    def tick(self) -> bool:
        """Notice a card that has failed, or take the next step towards mounting one when it is due. Returns True when
        it went to the slot, so that the caller leaves its own slow work for its next call. Whatever the caller does
        with a mounted card before the next `tick()` counts as one job, as `miasma.sd_card` explains. Never raises."""
        if self.mounted:
            self._check_card()
            start_sd_card_job()
            return False
        if not self._has_driver or time.ticks_diff(time.ticks_ms(), self._due_ms) < 0:
            return False
        if self._steps is None:
            self._tries += 1
            self._steps = sd_card_mount_steps()
        try:
            wait_ms = next(self._steps)
        except StopIteration:
            self._steps = None
            self._mounted_at_ms = time.ticks_ms()
            self.mounted = True
            self.problem = None
            self.report(f"storage: microSD card mounted at {SD_MOUNT_POINT}, at try {self._tries}")
        except ImportError as error:
            # `mount_sd_card()` reported it at the start.
            self.problem = str(error)
            self._steps = None
            self._has_driver = False
        except Exception as error:  # noqa: BLE001 - no card is worth stopping the monitor for
            # Not for the log: an empty slot would fill it.
            self.problem = f"{type(error).__name__}: {error}"
            self._steps = None
            self._wait_for_next_try()
        else:
            self._due_ms = time.ticks_add(time.ticks_ms(), wait_ms)
        return True

    def _check_card(self) -> None:
        failure = sd_card_failure()
        if failure is not None:
            unmount_sd_card()
            self.mounted = False
            self.problem = failure
            self.losses += 1
            self._tries = 0
            pause_ms = self._wait_for_next_try()
            self.report(f"storage: microSD card lost: {failure}; trying again in {pause_ms // 1000} s")
        elif time.ticks_diff(time.ticks_ms(), self._mounted_at_ms) >= STEADY_MS:
            self._pause_ms = FIRST_PAUSE_MS

    def _wait_for_next_try(self) -> int:
        """Put the next try off by the pause that is due, and return how long that is."""
        pause_ms = self._pause_ms
        self._due_ms = time.ticks_add(time.ticks_ms(), pause_ms)
        self._pause_ms = min(2 * pause_ms, LONGEST_PAUSE_MS)
        return pause_ms
