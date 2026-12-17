"""The application: a splash screen, the sensor check screen, then the four pages, which run until power-off.

The pages are Home, Verdicts, History and Light, as `miasma.navigation` describes, with the engineering screen, the
raw readout of every sensor, behind three taps on a page's header. The live readout's loop reads every sensor on its
own schedule and runs the screen between reads, as `miasma.ui` describes.

Wi-Fi and the config file on syn.horse run from the loop's background hook, as `miasma.network_service` describes, and
the heartbeat gains a `network:` line. Without Wi-Fi credentials in secrets.py the network stays off, and the rest runs
as before.

TODO: MQTT reporting (the block diagram in "Design" in README.md), and network time (the TODO under "DS3231" in
README.md). The engineering screen has no room left for the network's state, so it goes to the console.
"""

import machine
from micropython import const
from pngdec import PNG
from presto import Presto

from miasma import VERSION
from miasma.bus import open_guarded_qwst_bus
from miasma.card_log import CardLog
from miasma.console import add_line_sink, log
from miasma.history import HistoryStore
from miasma.live_readout import LiveReadout, run_live_readout
from miasma.monitor import Monitor
from miasma.multiplexer import Multiplexer
from miasma.network_service import NetworkService
from miasma.readout_probes import live_readout_rows
from miasma.screen import draw_centred_png, wait_for_timeout_or_touch
from miasma.sensor_check import sensor_checks
from miasma.sensor_check_screen import show_sensor_check
from miasma.storage import forbid_flash_writes, mount_sd_card
from miasma.ui import Ui
from miasma.wifi import WifiLink, open_station, read_credentials

# Relative to the src/ root, which is the working directory under both `just run` and a deployed boot.
SPLASH_IMAGE_PATH = "images/splash.png"
SPLASH_DURATION_MS = const(10_000)


def _start_network(monitor: Monitor) -> "NetworkService | None":
    """The network service, or None when secrets.py names no Wi-Fi network."""
    credentials = read_credentials()
    if credentials is None:
        log("network: off, because secrets.py has no WIFI_SSID and WIFI_PASSWORD")
        return None
    ssid, password = credentials
    return NetworkService(WifiLink(open_station(), ssid, password), clock_ready=lambda: monitor.clock_set)


def _log_values(values: str):
    log(f"live readout: values: {values}")


def run(duration_ms: "int | None" = None):
    """Run Miasma. It runs until the power goes off, or for `duration_ms` after the sensor check when given, as for a
    timed run under `just run`."""
    # The cause is logged as the number that MicroPython gives. "Over-the-air updates" in README.md says how little
    # the rp2 port tells apart, so read it beside the boot count and the gaps in the log, never alone.
    # The card log keeps every console line from here on, and writes them to the card once it has mounted and the
    # DS3231 has set the clock. Without a card it drops them.
    card_log = CardLog()
    add_line_sink(card_log.add)
    log(f"starting Miasma {VERSION}, reset cause {machine.reset_cause()}")
    card_mounted = mount_sd_card()
    if not card_mounted:
        card_log.enabled = False
    # The display's second core runs code from the flash, so a write to the flash from here on would hang the Presto,
    # as `miasma.storage` explains. The guard turns such a write into an error.
    forbid_flash_writes()
    presto = Presto(full_res=True, ambient_light=True)
    png = PNG(presto.display)

    if draw_centred_png(presto.display, png, SPLASH_IMAGE_PATH, presto.width, presto.height):
        presto.update()
        wait_for_timeout_or_touch(presto, SPLASH_DURATION_MS)

    # The guard checks the bus's two wires before every transfer, and frees the bus if a board holds one. Without it,
    # a stuck bus hangs Pimoroni's C drivers for good, as `miasma.bus` explains.
    i2c, guard = open_guarded_qwst_bus()
    multiplexer = Multiplexer(i2c, guard=guard)
    show_sensor_check(presto, sensor_checks(i2c, multiplexer))

    monitor = Monitor(HistoryStore(enabled=card_mounted), card_log=card_log)
    if not card_mounted:
        log("history: kept in RAM only, because no microSD card is mounted")
    rows = live_readout_rows(i2c, multiplexer, conditions=monitor.conditions, on_clock_set=monitor.clock_restored)
    readout = LiveReadout(rows, guard)
    ui = Ui(presto, readout, monitor)
    network = _start_network(monitor)

    def log_heartbeat(heartbeat: str):
        log(f"live readout: {heartbeat}")
        if network is not None:
            log(f"network: {network.status_text()}")

    ui.start()
    run_live_readout(
        readout,
        ui.after_run,
        duration_ms,
        log_heartbeat,
        _log_values,
        idle=ui.idle,
        background=None if network is None else network.tick,
    )
