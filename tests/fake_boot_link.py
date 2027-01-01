"""The boot stage's side of a release's link, for tests of the release's side. tests/test_boot_stage.py tests the real
one, and test_boot_link.py checks that this fake has every name that the real one has."""

import machine
from fake_chip import switch_on

from miasma import boot_link


class FakeBootLink:
    """Records what a release proves and asks for. Its watchdog goes off when `feed()` comes late, as on the chip."""

    def __init__(
        self,
        sequence: int = 2_000,
        standing: str = "confirmed",
        last_end: str = "power lost",
        last_reason: int = 0,
        last_argument: int = 0,
        highest: "int | None" = None,
        waiting: int = 0,
        root: str = "/",
    ):
        switch_on()
        self.interface = 2
        self.sequence = sequence
        self.standing = standing
        self.releases_directory = root + "releases"
        self.directory = f"{self.releases_directory}/{sequence}"
        self.boot_count = 7
        self.last_end = last_end
        self.last_reason = last_reason
        self.last_argument = last_argument
        self.proofs = 0
        self.out_of_time = False
        self.update_tries = 0
        self.keep: "tuple[int, ...]" = (sequence,)
        self.waiting = waiting
        self.rejected: "dict | None" = None
        self.feed_count = 0
        self.monitor_starts = 0
        # (reason, argument) of each restart asked for.
        self.restarts = []
        self._highest = sequence if highest is None else highest
        self.watchdog = machine.WDT(timeout=16_000)

    def accepts(self, sequence: int) -> bool:
        return sequence > self._highest or (self.waiting != 0 and sequence == self.waiting)

    def feed(self) -> None:
        self.feed_count += 1
        if not self.out_of_time:
            self.watchdog.feed()

    def monitor_started(self) -> None:
        self.monitor_starts += 1

    def prove(self, proof: int) -> None:
        self.proofs |= proof

    def restart(self, reason: int = 0, argument: int = 0) -> None:
        self.restarts.append((reason, argument))
        machine.reset()


def while_linked(link, action):
    """Run `action()` while the release is linked to `link`, and return what it returns. The watchdog goes off if
    `action` left it unfed for too long, at the end included."""
    boot_link.connect(link)
    try:
        result = action()
        link.watchdog.feed()
        return result
    except machine.FakeWatchdogReset:  # pyright: ignore[reportAttributeAccessIssue] - the checker sees the real machine module
        raise AssertionError("nothing fed the watchdog in time") from None
    finally:
        boot_link.connect(None)
