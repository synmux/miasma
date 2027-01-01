"""When the monitor looks for an update, and when it restarts for one.

`miasma.network_service` runs a check from the loop, like the config file's: at once after a start, every
CHECK_INTERVAL_MS after that, and when the `check_update` command asks. A check fetches the manifest when its ETag has
changed, and makes every check that `miasma.manifest` has. It installs nothing. `restart_wanted()` then says whether
the Presto should restart, because only `miasma.updater` installs, before the next start's display. There are four
reasons:

- The manifest names a release that the boot stage would take. After installs that failed, the restart waits for
  INSTALL_WAITS_MS, longer after each, so that a release that cannot be installed never keeps the screen dark. The
  command skips that wait.
- No check has gone well for STALE_AFTER_MS. A restart clears a Wi-Fi chip that has stopped answering, and the updater
  then checks with nothing of the application in its way. It does no harm when the internet is down. A 404 puts it off
  as a good check does, or a Presto that waits for its first release would restart every day: the network works, and no
  restart publishes a release.
- This release is on trial, and the updater could not install its pack again at the start, which it has to prove. A
  newer release puts that off, because the updater would install the newer one at that start, whatever its wait.
- This release is on trial and has proved itself. Only the boot stage can write that down, at a start, and a power cut
  before then loses the proofs. Without this restart, a Presto that somebody switches off every night would run out of
  starts with a release that works.

A good check is one of the proofs that a release on trial owes. It means that the host answered and the signature was
right. A manifest that this Presto refuses for its firmware or its date still counts, because no restart mends that.

A check trusts the built-in roots alone, as the updater has to. Otherwise a host that only the trust bundle vouches for
would pass every check here, and the Presto would restart for a release that the updater can never fetch.

docs/Over-the-air-updates.md describes the design.
"""

import time

from micropython import const

from miasma.boot_link import ALL_PROOFS, PLAIN, PROOF_CHECKS, PROOF_INSTALLS, TRIAL, UPDATE
from miasma.console import log, running_ms
from miasma.http_client import NotFoundError, get_if_changed, http_request
from miasma.manifest import MAX_MANIFEST_BYTES, Manifest, ManifestError, manifest_steps
from miasma.trust import built_in_tls_context

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator
    from typing import Callable

    from boot_stage.start import BootLink

    from miasma.http_client import HttpResponse

CHECK_INTERVAL_MS = const(21_600_000)
RETRY_DELAYS_MS = (60_000, 300_000, 1_800_000, 3_600_000)
# How long after the start to restart for a release again, after one failed install, two, and so on.
INSTALL_WAITS_MS = (1_800_000, 3_600_000, 10_800_000, 21_600_000)
STALE_AFTER_MS = const(86_400_000)
REHEARSE_AGAIN_MS = const(10_800_000)


class UpdateCheck:
    """The checks of one run. `link` is the boot stage's, `key` signs the manifest at `manifest_url`, `firmware` is the
    Presto's own, and `wall_clock()` gives the time in seconds since 1970."""

    def __init__(
        self,
        link: "BootLink",
        manifest_url: str,
        key: str,
        firmware: str,
        wall_clock: "Callable[[], int] | None" = None,
        report: "Callable[[str], object]" = log,
    ):
        self.link = link
        self.manifest_url = manifest_url
        self.firmware = firmware
        self.wall_clock = time.time if wall_clock is None else wall_clock
        self.report = report
        self.failures = 0
        # Why the last check failed, and why the manifest's release is refused, or "".
        self.last_problem = ""
        self.refusal = ""
        # When the last good check was, in `running_ms()`, or None.
        self.checked_ms: "int | None" = None
        # The newer release that the manifest names, or None.
        self.found: "Manifest | None" = None
        self._key = key
        self._etag: "str | None" = None
        self._newest = 0
        self._asked = False
        self._failures_in_a_row = 0
        # Times here are `running_ms()` values, which never wrap, as a `ticks_ms()` value does after 12 days.
        self._started_ms = running_ms()
        self._next_check_ms = self._started_ms
        # When the network last showed that it works: the last good check or 404, or else the start.
        self._network_worked_ms = self._started_ms
        tries = link.update_tries
        wait_ms = INSTALL_WAITS_MS[min(tries, len(INSTALL_WAITS_MS)) - 1] if tries else 0
        self._install_from_ms = self._started_ms + wait_ms

    def due(self) -> bool:
        return self._asked or running_ms() >= self._next_check_ms

    def request_check(self) -> None:
        """Make a check due now, which then says how it went, and install what it finds without waiting."""
        self._asked = True

    def check_steps(
        self, request: "Callable[..., Generator[None, None, HttpResponse]]" = http_request
    ) -> "Generator[None, None, None]":
        """Fetch the manifest if it changed, and see what it names. Raises ManifestError, a ValueError, for one that is
        not signed with the key or makes no sense, and whatever `get_if_changed()` raises."""

        def built_in_request(method: str, url: str, **settings):
            return request(method, url, tls_context=built_in_tls_context(), **settings)

        try:
            response = yield from get_if_changed(self.manifest_url, self._etag, MAX_MANIFEST_BYTES, built_in_request)
        except NotFoundError:
            self._network_worked_ms = running_ms()
            raise
        if response is None:
            return
        yield
        manifest = yield from manifest_steps(response.body, self._key)
        self._newest = manifest.sequence
        self.found = None
        self.refusal = ""
        try:
            manifest.check(self.firmware, int(self.wall_clock()))
        except ManifestError as error:
            self.refusal = str(error)
            self.report(f"update: refused: {error}")
            # Forget the ETag, because the same manifest may pass once the clock is right.
            self._etag = None
            return
        self._etag = response.header("etag")
        if not self.link.accepts(manifest.sequence):
            return
        self.found = manifest
        wait_ms = self._install_from_ms - running_ms()
        if wait_ms > 0 and not self._asked:
            # The ETag keeps the next check from getting here again, so this says it once.
            self.report(
                f"update: release {manifest.sequence} waits {(wait_ms + 59_999) // 60_000} min; "
                f"installs that failed so far: {self.link.update_tries}"
            )

    def check_succeeded(self, result: object = None) -> None:
        """Take in a check that reached its end."""
        self.checked_ms = self._network_worked_ms = running_ms()
        self._next_check_ms = self.checked_ms + CHECK_INTERVAL_MS
        self._failures_in_a_row = 0
        self.last_problem = ""
        self.link.prove(PROOF_CHECKS)
        if self._asked:
            self._asked = False
            self._install_from_ms = self.checked_ms
            if self.found is None and not self.refusal:
                self.report(f"update: nothing newer than release {self._newest}; this is {self.link.sequence}")

    def check_failed(self, problem: str) -> None:
        """Take in a check that failed, and put the next one off for longer each time. The log and the report get
        `problem` without the address, which is a value from secrets.py."""
        problem = problem.replace(self.manifest_url, "the manifest")
        self._asked = False
        self.failures += 1
        self.last_problem = problem
        delay_ms = RETRY_DELAYS_MS[min(self._failures_in_a_row, len(RETRY_DELAYS_MS) - 1)]
        self._failures_in_a_row += 1
        self._next_check_ms = running_ms() + delay_ms
        self.report(f"update: the check failed, next in {delay_ms // 1000} s: {problem}")

    def restart_wanted(self) -> "tuple[int, str] | None":
        """Return why the Presto should restart now, or None: the reason for the boot stage, UPDATE if the updater has
        work to do at the next start and PLAIN if not, and the words for the log."""
        now_ms = running_ms()
        found = self.found
        if found is not None and now_ms >= self._install_from_ms:
            return UPDATE, f"to install release {found.sequence}, version {found.version}"
        link = self.link
        if link.standing == TRIAL and link.proofs & ALL_PROOFS == ALL_PROOFS:
            return PLAIN, "to confirm this release, which has proved itself"
        if (
            link.standing == TRIAL
            and not link.proofs & PROOF_INSTALLS
            and found is None
            and now_ms - self._started_ms >= REHEARSE_AGAIN_MS
        ):
            return UPDATE, "to try again whether this release can install an update"
        if now_ms - self._network_worked_ms >= STALE_AFTER_MS:
            return UPDATE, f"because no check for an update has gone well for {STALE_AFTER_MS // 3_600_000} h"
        return None

    def status_text(self) -> str:
        """One phrase for the heartbeat."""
        if self.last_problem:
            return f"last update check failed: {self.last_problem}"
        if self.checked_ms is None:
            return "update not checked yet"
        return f"update checked {(running_ms() - self.checked_ms) // 60_000} min ago"
