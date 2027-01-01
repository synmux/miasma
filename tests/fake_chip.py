"""Start and reset the fake RP2350 in tests/fakes/machine.py, which stands in for MicroPython's `machine`."""

import machine


def switch_on():
    """Start the chip as the power comes on: nothing in `mem_backup()`, and the watchdog off."""
    machine.start_chip(machine.PWRON_RESET, keep_backup=False)  # pyright: ignore[reportAttributeAccessIssue] - the checker sees the real machine module


def press_reset_button():
    """Start the chip as the RUN pin does. Nobody has checked on the Presto that `mem_backup()` survives it."""
    machine.start_chip(machine.PWRON_RESET, keep_backup=True)  # pyright: ignore[reportAttributeAccessIssue] - the checker sees the real machine module


def reset_by_watchdog():
    """Start the chip as the watchdog does, which is also what `machine.reset()` does on rp2."""
    machine.start_chip(machine.WDT_RESET, keep_backup=True)  # pyright: ignore[reportAttributeAccessIssue] - the checker sees the real machine module


def watchdog_runs() -> bool:
    return machine.watchdog_timeout_ms is not None  # pyright: ignore[reportAttributeAccessIssue] - the checker sees the real machine module


def outcome(action) -> str:
    """Run `action` and say how it ended the run: "reset", "watchdog", "interrupted", or "returned"."""
    try:
        action()
    except machine.FakeReset:  # pyright: ignore[reportAttributeAccessIssue] - the checker sees the real machine module
        return "reset"
    except machine.FakeWatchdogReset:  # pyright: ignore[reportAttributeAccessIssue] - the checker sees the real machine module
        return "watchdog"
    except KeyboardInterrupt:
        return "interrupted"
    return "returned"
