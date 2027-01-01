"""Installs an update before the display starts, when a start calls for one.

Nothing may write to the flash once the display runs, as `miasma.storage` explains, and the monitor cannot spare a
minute. So the monitor only notices an update, in `miasma.update_check`, and restarts for it. `miasma.start` then calls
`update_if_needed()` before it imports the application. Most starts need nothing, and go on at once. Three kinds do:

- one that the monitor asked for;
- a start after a crash or a hang, so that a release which fails at start-up can still fetch the one that mends it;
- a start of a release on trial that has not installed its own pack again yet. It does so here, into a directory that
  it then deletes, because a release that cannot install the next one must never be confirmed.

Whatever goes wrong here is logged, and the application starts. An update that fails is tried again later: the monitor
waits longer after each try. A hang is worse, because a factory release whose updater hung at every start after a hang
would never show a reading again. So a file marks an update in progress. A start that finds it, after a run that failed,
skips the update, and the one after that tries again.

docs/Over-the-air-updates.md describes the design.
"""

import gc
import time

from micropython import const

from miasma import boot_link
from miasma.boot_link import FAILED_ENDS, PROOF_INSTALLS, TRIAL, TRY_RELEASE, UPDATE, feed
from miasma.connection import NetworkError, describe_error
from miasma.console import log
from miasma.credentials import update_credentials, wifi_credentials
from miasma.http_client import RESPONSE_TIMEOUT_MS, HttpError, http_request
from miasma.installer import clean_up, install, is_whole, rehearse, require_room
from miasma.manifest import MAX_MANIFEST_BYTES, Manifest, manifest_steps, pack_url, running_firmware
from miasma.network_time import NetworkTime, set_system_clock
from miasma.storage import make_directory, remove_file, replace_file_text
from miasma.wifi import WifiLink, open_station

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator
    from typing import Callable, TypeVar

    from boot_stage.start import BootLink

    from miasma.http_client import HttpResponse

    Result = TypeVar("Result")

# Time for five or six joins, of which about 3 in 10 failed in syn's own room on 2026-12-31.
JOIN_LIMIT_MS = const(90_000)
# 300 KB in this time is 1 KB/s, which is slower than any Wi-Fi link that joins at all.
PACK_TIMEOUT_MS = const(300_000)
_POLL_PAUSE_MS = const(50)
_STEP_PAUSE_MS = const(1)
# Beside the releases, where nothing else has this name.
_MARKER_SUFFIX = ".updating"


def update_if_needed(
    link: "BootLink",
    wifi: "tuple[str, str] | None" = None,
    updates: "tuple[str, str] | None" = None,
    open_wifi: "Callable[[], object]" = open_station,
    request: "Callable[..., Generator[None, None, HttpResponse]]" = http_request,
    network_time: "NetworkTime | None" = None,
    firmware: str = "",
    report: "Callable[[str], object]" = log,
) -> None:
    """Install, or rehearse, if this start calls for it. Restarts the Presto into a release that it has installed, and
    returns in every other case. Never raises an Exception. `wifi` is the network's name and password, and `updates`
    the manifest's address and the key. Both come from secrets.py unless the tests give them."""
    boot_link.update_outcome = ""
    marker_path = link.releases_directory + _MARKER_SUFFIX
    died_in_an_update = _take_away(marker_path)
    if not _needed(link):
        return
    if died_in_an_update and link.last_end in FAILED_ENDS:
        boot_link.update_outcome = "skipped, because the last run ended in the middle of an update"
        report(f"update: {boot_link.update_outcome}")
        return
    if wifi is None or updates is None:
        report("update: off, because secrets.py lacks the Wi-Fi network, UPDATE_KEY, or an UPDATE_URL with https")
        return
    to_try = 0
    updater = None
    try:
        replace_file_text(marker_path, "")
        updater = Updater(link, wifi, updates, open_wifi(), request, network_time, firmware, report)
        to_try, boot_link.update_outcome = updater.run()
        report(f"update: {boot_link.update_outcome}")
    except Exception as error:  # noqa: BLE001 - the application must start, whatever happened here
        # The address is a value from secrets.py, and the report sends the outcome over MQTT.
        boot_link.update_outcome = f"failed: {describe_error(error).replace(updates[0], 'the manifest')}"
        report(f"update: {boot_link.update_outcome}")
    finally:
        if updater is not None:
            updater.leave_wifi()
        _take_away(marker_path)
    report(f"update: the longest time without feeding the watchdog was {boot_link.longest_gap_ms()} ms")
    if to_try:
        link.restart(TRY_RELEASE, to_try)


def update_from_secrets(link: "BootLink") -> None:
    """`update_if_needed()` as the Presto runs it."""
    update_if_needed(link, wifi_credentials(), update_credentials(), firmware=running_firmware())


def _needed(link: "BootLink") -> bool:
    return (
        link.last_reason == UPDATE
        or link.last_end in FAILED_ENDS
        or (link.standing == TRIAL and not link.proofs & PROOF_INSTALLS)
    )


def _take_away(path: str) -> bool:
    """Delete the file `path`, and say whether it was there."""
    try:
        remove_file(path)
    except OSError:
        return False
    return True


class Updater:
    """One try at an update, from joining Wi-Fi to the release on the flash. Everything here waits, and feeds the
    watchdog while it does."""

    def __init__(self, link: "BootLink", wifi, updates, wlan, request, network_time, firmware, report):
        self.link = link
        self.manifest_url, self._key = updates
        self.wlan = wlan
        self.wifi = WifiLink(wlan, wifi[0], wifi[1], report)
        self.request = request
        self.network_time = NetworkTime(report=report) if network_time is None else network_time
        self.firmware = firmware
        self.report = report

    def run(self) -> "tuple[int, str]":
        """Return the sequence of the release to put on trial, or 0, and what happened, in words."""
        self._join()
        manifest = self._fetch_manifest(self._set_clock())
        link = self.link
        if link.accepts(manifest.sequence):
            self._install(manifest)
            return manifest.sequence, f"installed release {manifest.sequence}"
        if link.standing == TRIAL and not link.proofs & PROOF_INSTALLS:
            if manifest.sequence != link.sequence:
                return 0, f"cannot rehearse, because the manifest names release {manifest.sequence}"
            self._rehearse(manifest)
            return 0, f"release {manifest.sequence} installed itself again"
        return 0, f"nothing newer than release {manifest.sequence}"

    def leave_wifi(self) -> None:
        """Leave the network, so that the application's own Wi-Fi link starts as it does after any other start."""
        try:
            self.wlan.disconnect()
        except OSError as error:
            self.report(f"update: could not leave the network: {describe_error(error)}")

    def _join(self) -> None:
        started_ms = time.ticks_ms()
        while True:
            self.wifi.poll(time.ticks_ms())
            if self.wifi.connected:
                return
            if time.ticks_diff(time.ticks_ms(), started_ms) >= JOIN_LIMIT_MS:
                raise NetworkError(f"no Wi-Fi after {JOIN_LIMIT_MS // 1000} s")
            feed()
            time.sleep_ms(_POLL_PAUSE_MS)

    def _set_clock(self) -> int:
        """Set the chip's clock, which a reset puts back to 2021, and return the time. A server tells it. If none
        answers, the monitor's time from just before the restart will do for the certificates' dates, and failing that,
        the time at which this release was built."""
        network_time = self.network_time
        for _ in network_time.servers:
            try:
                _, time_ms = self._online(network_time.sync_steps())
            except (OSError, ValueError) as error:
                network_time.failed()
                self.report(f"update: no network time: {describe_error(error)}")
                continue
            now_s = time_ms // 1000
            break
        else:
            sent_s = self.link.last_argument if self.link.last_reason == UPDATE else 0
            now_s = max(sent_s, self.link.sequence)
            self.report(f"update: going by {now_s}, the latest time known")
        set_system_clock(now_s)
        return now_s

    def _fetch_manifest(self, now_s: int) -> Manifest:
        content = self._fetch("the manifest", self.manifest_url, MAX_MANIFEST_BYTES, RESPONSE_TIMEOUT_MS)
        manifest = self._through(manifest_steps(content, self._key))
        manifest.check(self.firmware, now_s)
        return manifest

    def _fetch_pack(self, manifest: Manifest) -> bytes:
        started_ms = time.ticks_ms()
        pack = manifest.pack
        content = self._fetch("the pack", pack_url(self.manifest_url, pack), pack.size, PACK_TIMEOUT_MS)
        self.report(f"update: fetched {len(content)} bytes in {time.ticks_diff(time.ticks_ms(), started_ms)} ms")
        return content

    def _fetch(self, name: str, url: str, max_bytes: int, timeout_ms: int) -> bytes:
        """Return what is at `url`, which an error calls `name`."""
        # Room in one piece for the body, which the client copies once.
        gc.collect()
        response = self._online(self.request("GET", url, max_body_bytes=max_bytes, timeout_ms=timeout_ms))
        if response.status != 200:
            raise HttpError(f"{name} answered {response.status}")
        return response.body

    def _install(self, manifest: Manifest) -> None:
        link = self.link
        releases_directory = link.releases_directory
        sequence = manifest.sequence
        self.report(f"update: installing release {sequence}, version {manifest.version}")
        self._through(clean_up(releases_directory, link.keep + (sequence,)))
        if self._through(is_whole(manifest.pack, f"{releases_directory}/{sequence}")):
            self.report("update: it is on the flash already, and whole")
            return
        self._through(clean_up(releases_directory, [each for each in link.keep if each != sequence]))
        self._make_room(manifest)
        content = self._fetch_pack(manifest)
        started_ms = time.ticks_ms()
        self._through(install(content, manifest.pack, releases_directory, sequence))
        self.report(f"update: unpacked and checked it in {time.ticks_diff(time.ticks_ms(), started_ms)} ms")

    def _rehearse(self, manifest: Manifest) -> None:
        # A power cut in the last rehearsal leaves its files behind.
        self._through(clean_up(self.link.releases_directory, self.link.keep))
        self._make_room(manifest)
        content = self._fetch_pack(manifest)
        self._through(rehearse(content, manifest.pack, self.link.releases_directory, manifest.sequence))
        self.link.prove(PROOF_INSTALLS)

    def _make_room(self, manifest: Manifest) -> None:
        make_directory(self.link.releases_directory)
        require_room(manifest.pack, self.link.releases_directory)

    def _online(self, steps: "Generator[None, None, Result]") -> "Result":
        """Run `steps` to their end, and give up as soon as the Wi-Fi link goes."""
        try:
            while True:
                self.wifi.poll(time.ticks_ms())
                if not self.wifi.connected:
                    raise NetworkError("lost the Wi-Fi link")
                next(steps)
                feed()
                time.sleep_ms(_STEP_PAUSE_MS)
        except StopIteration as stop:
            return stop.value
        finally:
            steps.close()

    def _through(self, steps: "Generator[None, None, Result]") -> "Result":
        """Run `steps`, which need no network, to their end."""
        while True:
            try:
                next(steps)
            except StopIteration as stop:
                return stop.value
            feed()
