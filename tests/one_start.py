"""One start of a simulated Presto, from the boot stage to the end of the run, in a process of its own.

host/test_fire_drills.py runs this on the MicroPython Unix port, once for each start, so that nothing but the flash and
the chip's scratch registers carries over, as on the Presto. The flash is a folder, and the release that starts is the
code in it. The chip, the clock, the radio and the web server are fakes, and the boot stage is the real one.

It reads a JSON object from its input, because the Unix port stops at an argument of more than 255 bytes:

- `root` is the folder that stands for the flash, and `served` the one that the web server serves.
- `registers` holds what `machine.mem_backup()` kept, or null after a power cut.
- `firmware` is what the firmware's `version` module says it was built from.
- `online` says whether the Presto can reach its network.
- `power_cut_ms` and `power_cut_feeds` end the run after that long, or after that many feeds of the watchdog.

The last line that it prints is a JSON object again: how the run ended, as `fake_chip.outcome()` says it or "power cut",
and the registers. A reset, the watchdog and a power cut then kill the process with SIGKILL, because nothing on a real
Presto gets to tidy up either: an exception would run every `finally` on its way out, and the updater's deletes its
marker file.
"""

import binascii
import hashlib
import json
import os
import sys

settings = json.loads(sys.stdin.read())
here = os.getcwd()
sys.path[:] = [here + "/tests/fakes", here + "/boot", here + "/tests"]

import time

import fake_chip
import machine
from boot_stage import start
from boot_stage.note import note_registers

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Any

# A time after all of the fire drills' releases were built.
NOW_S = 1_800_000_000


class Firmware:
    """The firmware's `version` module."""

    PIMORONI_PICO_SHA = settings["firmware"]


def say_how_it_ended(end: str):
    print(json.dumps({"end": end, "registers": list(note_registers())}))


def end_at_once(end: str):
    say_how_it_ended(end)
    os.system("kill -9 $PPID")


def end_every_run_at_once():
    """Have the chip's two resets end the process where they strike. The watchdog also strikes in `time.sleep_ms()`, when
    a release sleeps for too long without feeding it."""
    chip: "Any" = machine
    watchdog_is_late = chip.check_watchdog
    real_sleep_ms = time.sleep_ms

    def check_watchdog():
        try:
            watchdog_is_late()
        except chip.FakeWatchdogReset:
            end_at_once("watchdog")

    def sleep_ms(duration_ms: int):
        real_sleep_ms(duration_ms)
        check_watchdog()

    chip.check_watchdog = check_watchdog
    chip.reset = lambda: end_at_once("reset")
    time.sleep_ms = sleep_ms


def serve(method: str, url: str, tls_context=None, max_body_bytes: int = 0, timeout_ms: int = 0):
    """Answer as `miasma.http_client.http_request()` does."""
    from miasma.connection import NetworkError
    from miasma.http_client import HttpResponse

    yield
    if not settings["online"]:
        raise NetworkError("no answer")
    try:
        with open(f"{settings['served']}/{url.split('/', 3)[3]}", "rb") as served_file:
            body = served_file.read()
    except OSError:
        return HttpResponse(404, "", {}, b"")
    etag = binascii.hexlify(hashlib.sha256(body).digest()).decode()
    return HttpResponse(200, "", {"etag": etag}, body if method == "GET" else b"")


def tell_time(host: str, addresses):
    yield
    return NOW_S * 1000


def launch(link):
    """Start the release as `boot_stage.start.launch()` does, on the fakes in place of the radio and the network."""
    root = settings["root"] + "/"
    os.chdir(link.directory)
    sys.path[:] = [link.directory, link.directory + "/lib", here + "/tests", root]
    real_feed = link.feed
    feeds = 0

    def feed():
        nonlocal feeds
        real_feed()
        feeds += 1
        if time.ticks_ms() >= settings["power_cut_ms"] or feeds == settings["power_cut_feeds"]:
            end_at_once("power cut")

    link.feed = feed
    sys.modules["version"] = Firmware  # pyright: ignore[reportArgumentType] - MicroPython takes any object

    import fake_wlan

    import miasma.http_client
    import miasma.network_time
    import miasma.wifi

    def open_station():
        wlan = fake_wlan.FakeWlan()
        for _ in range(20):
            status = fake_wlan.STAT_GOT_IP if settings["online"] else fake_wlan.STAT_NO_AP_FOUND
            wlan.script_join((1_000, status))
        return wlan

    real_network_time = miasma.network_time.NetworkTime
    # The updater takes these three from their modules, which it has not done yet.
    miasma.http_client.http_request = serve
    miasma.network_time.NetworkTime = lambda report: real_network_time(
        addresses=object(), query=tell_time, report=report
    )
    miasma.wifi.open_station = open_station
    from miasma.start import start

    start(link)


registers = settings["registers"]
if registers is None:
    fake_chip.switch_on()
else:
    fake_chip.reset_by_watchdog()
    for index, word in enumerate(registers):
        note_registers()[index] = word
end_every_run_at_once()
say_how_it_ended(fake_chip.outcome(lambda: start.boot(settings["root"] + "/", launch)))
