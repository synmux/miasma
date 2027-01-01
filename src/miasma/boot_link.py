"""The release's side of its link with the boot stage, which starts it, watches it, and decides what starts next.

The boot stage hands `miasma.start.start()` a `boot_stage.start.BootLink`, and `connect()` keeps it here for everything
that has to reach it. Under `just run` there is no boot stage and no watchdog: then `current()` is None, `feed()` does
nothing, and `restart()` only resets the chip. docs/Over-the-air-updates.md describes the design.

The boot stage on a Presto that has left never changes, so a later release meets the one from its first day. The
numbers and words below are that boot stage's, copied, because nothing but the boot stage may import its package.
"""

import time

import machine
from micropython import const

TYPE_CHECKING = False
if TYPE_CHECKING:
    from boot_stage.start import BootLink

# Why a release asks for a restart.
PLAIN = const(0)
UPDATE = const(1)  # To install an update before the display starts.
TRY_RELEASE = const(2)  # To start the release that has just been installed, on trial.

# What a release on trial proves, as bits. The boot stage times PROOF_RAN, ten minutes of the monitor, by itself, from
# `monitor_started()` on.
PROOF_INSTALLS = const(1)
PROOF_RAN = const(2)
PROOF_CHECKS = const(4)
ALL_PROOFS = const(7)

# The first `BootLink.interface` that has `out_of_time`. The boot stage before it restarted the Presto by itself.
_OUT_OF_TIME_INTERFACE = const(2)

TRIAL = "trial"
# The `last_end` of a run that crashed or hung.
FAILED_ENDS = ("crashed", "hung")

# How the updater's last try ended, in words, or "" when this start called for none. For the report.
update_outcome = ""

_link: "BootLink | None" = None
_feeding = True
_fed_at_ms = 0
_longest_gap_ms = 0


def connect(link: "BootLink | None") -> None:
    """Keep the boot stage's link, or None when there is no boot stage."""
    global _link, _feeding, _fed_at_ms, _longest_gap_ms
    _link = link
    _feeding = True
    _fed_at_ms = time.ticks_ms()
    _longest_gap_ms = 0


def current() -> "BootLink | None":
    return _link


def feed() -> None:
    """Restart the watchdog's count. Every loop that can last for more than a few seconds calls this."""
    global _fed_at_ms, _longest_gap_ms
    if _link is None or not _feeding:
        return
    _link.feed()
    now_ms = time.ticks_ms()
    _longest_gap_ms = max(_longest_gap_ms, time.ticks_diff(now_ms, _fed_at_ms))
    _fed_at_ms = now_ms


def stop_feeding() -> None:
    """Have `feed()` do nothing from now on, for what the release still does after a crash. The boot stage takes a feed
    for the monitor's running, so one after the crash could bring the proof of ten minutes. The watchdog's 16 s must do
    until the boot stage takes over."""
    global _feeding
    _feeding = False


def monitor_started() -> None:
    """Tell the boot stage that the monitor's loop has started, which begins the ten minutes that a release on trial
    has to run for."""
    if _link is not None:
        _link.monitor_started()


def out_of_time() -> bool:
    """True once this release's time on trial is over and it has not proved itself. `feed()` does nothing from then on,
    so the watchdog resets the Presto within 16 s. Until then the release can save its log and restart."""
    return _link is not None and _link.interface >= _OUT_OF_TIME_INTERFACE and _link.out_of_time


def longest_gap_ms() -> int:
    """Return the longest time between two feeds since the last call, or since the start. The watchdog allows 16 s."""
    global _longest_gap_ms
    gap_ms = _longest_gap_ms
    _longest_gap_ms = 0
    return gap_ms


def restart(reason: int = PLAIN, argument: int = 0) -> None:
    """Reset the chip, after telling the boot stage why, so that it does not take the reset for a hang. Never returns.
    `argument` is the sequence to try, for TRY_RELEASE, and the time in seconds since 1970, for UPDATE."""
    if _link is not None:
        _link.restart(reason, argument)
    machine.reset()
