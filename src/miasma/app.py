"""The application: a splash screen, the sensor check screen, then the four pages, which run until power-off.

The pages are Home, Verdicts, History and Light, as `miasma.navigation` describes, with the engineering screen, the
raw readout of every sensor, behind three taps on a page's header. The live readout's loop reads every sensor on its
own schedule and runs the screen between reads, as `miasma.ui` describes.

Wi-Fi, the config file on syn.horse and MQTT run from the loop's background hook, as `miasma.network_service`
describes, and the heartbeat gains a `network:` line. MQTT carries the telemetry, every 30 s unless the config file
says otherwise, and a copy of every console line, unless the config file switches that off. Commands arrive on the MQTT
commands topic, as `miasma.commands` describes: `restart` restarts the Presto, and `check_config` checks the config
file at once. Without Wi-Fi credentials in secrets.py the network stays off, and the rest runs as before.

Once Wi-Fi is up, network time sets the Presto's clock and the DS3231's row copies it into the DS3231, so HTTPS works
without a DS3231, and the DS3231 keeps good time for the next start-up. The engineering screen's tabs show the
network, MQTT, the system and the console's latest lines, from the EngineeringSources that `run()` builds.
"""

import binascii

import machine
from micropython import const
from pngdec import PNG
from presto import Presto

from miasma import VERSION
from miasma.bus import open_guarded_qwst_bus
from miasma.card_log import CardLog
from miasma.commands import CHECK_CONFIG, RESTART, CommandHandler
from miasma.console import add_line_sink, drain, log, running_ms
from miasma.credentials import mqtt_credentials, wifi_credentials
from miasma.dns import name_server
from miasma.engineering_views import EngineeringSources
from miasma.heap import CollectionSchedule
from miasma.history import HistoryStore
from miasma.light_matrix import load_light_matrix
from miasma.live_readout import LiveReadout, run_live_readout
from miasma.log_relay import LogRelay
from miasma.log_tail import LogTail
from miasma.monitor import Monitor
from miasma.mqtt_link import MqttLink
from miasma.multiplexer import Multiplexer
from miasma.network_service import NetworkService
from miasma.network_time import NetworkTime, set_system_clock
from miasma.readout_probes import ClockSave, live_readout_rows
from miasma.screen import draw_centred_png, wait_for_timeout_or_touch
from miasma.screenshot import remember as remember_for_screenshot
from miasma.sensor_check import sensor_checks
from miasma.sensor_check_screen import show_sensor_check
from miasma.storage import forbid_flash_writes, mount_sd_card
from miasma.telemetry import telemetry_payload
from miasma.trust_bundle import TrustBundle
from miasma.ui import Ui
from miasma.wifi import WifiLink, open_station
from miasma.wifi_events import RadioTrace
from miasma.wifi_test import WifiTest

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

# Relative to the src/ root, which is the working directory under both `just run` and a deployed boot.
SPLASH_IMAGE_PATH = "images/splash.png"
SPLASH_DURATION_MS = const(10_000)


def _client_id() -> str:
    """The MQTT client identifier: miasma- and the RP2350's unique ID, so that no two Prestos share one on a broker."""
    return "miasma-" + binascii.hexlify(machine.unique_id()).decode()


def _start_network(
    credentials: "tuple[str, str] | None",
    monitor: Monitor,
    log_relay: "LogRelay | None",
    on_network_time: "Callable[[int], object]",
) -> "tuple[NetworkService, WifiTest] | None":
    """The network service and the Wi-Fi test that it reaches its link through, or None when secrets.py names no
    Wi-Fi network."""
    if credentials is None:
        log("network: off, because secrets.py has no WIFI_SSID and WIFI_PASSWORD")
        return None
    ssid, password = credentials
    wifi = WifiLink(open_station(), ssid, password)
    wifi_test = WifiTest(wifi, RadioTrace(wifi.wlan))

    def telemetry() -> bytes:
        epoch_s = monitor.now_s() if monitor.clock_set else None
        return telemetry_payload(monitor.conditions, running_ms() // 1000, epoch_s)

    network = NetworkService(
        wifi_test,
        clock_ready=lambda: monitor.clock_set,
        mqtt=MqttLink(_client_id(), credentials=mqtt_credentials()),
        telemetry=telemetry,
        log_relay=log_relay,
        network_time=NetworkTime(),
        on_network_time=on_network_time,
        trust_bundle=TrustBundle(),
        on_config=lambda config: monitor.apply_verdict_limits(config.verdict_limits),
    )
    return network, wifi_test


def _log_values(values: str):
    log(f"live readout: values: {values}")


def run(duration_ms: "int | None" = None, boot_count: "int | None" = None):
    """Run Miasma. It runs until the power goes off, or for `duration_ms` after the sensor check when given, as for a
    timed run under `just run`. `boot_count` is what `miasma.restarts.count_boot()` returned, for the engineering
    screen."""
    # The cause is logged as the number that MicroPython gives. docs/Over-the-air-updates.md says how little
    # the rp2 port tells apart, so read it beside the boot count and the gaps in the log, never alone.
    # The card log keeps every console line from here on, and writes them to the card once it has mounted and the
    # DS3231 has set the clock. Without a card it drops them.
    card_log = CardLog()
    add_line_sink(card_log.add)
    # The engineering screen's log tab shows the latest lines, from the first.
    log_tail = LogTail()
    add_line_sink(log_tail.add)
    # The log relay keeps the console's lines for MQTT from the start, so that the start-up reaches the broker too.
    credentials = wifi_credentials()
    log_relay = None
    if credentials is not None:
        log_relay = LogRelay()
        add_line_sink(log_relay.add)
    reset_cause = machine.reset_cause()
    log(f"starting Miasma {VERSION}, reset cause {reset_cause}")
    card_mounted = mount_sd_card()
    if not card_mounted:
        card_log.enabled = False
    # The display's second core runs code from the flash, so a write to the flash from here on would hang the Presto,
    # as `miasma.storage` explains. The guard turns such a write into an error.
    forbid_flash_writes()
    presto = Presto(full_res=True, ambient_light=True)
    # `just screenshot` finds the display here after it stops Miasma, as `miasma.screenshot` explains.
    remember_for_screenshot(presto)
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
    monitor.conditions.light_matrix, light_matrix_problems = load_light_matrix()
    if not card_mounted:
        log("history: kept in RAM only, because no microSD card is mounted")

    def clock_restored():
        monitor.clock_restored()
        if log_relay is not None:
            log_relay.clock_set = True

    clock_save = ClockSave()
    rows = live_readout_rows(
        i2c, multiplexer, conditions=monitor.conditions, on_clock_set=clock_restored, clock_save=clock_save
    )
    readout = LiveReadout(rows, guard, collection=CollectionSchedule())
    sources = EngineeringSources(
        readout=readout,
        log_tail=log_tail,
        guard=guard,
        monitor=monitor,
        card_mounted=card_mounted,
        boot_count=boot_count,
        reset_cause=reset_cause,
        name_server=name_server,
        light_matrix_problems=light_matrix_problems,
    )
    ui = Ui(presto, readout, monitor, sources=sources)

    def network_time_set(epoch_s: int):
        """Network time: set the Presto's clock, start the history's UTC if the DS3231 has not, and have the DS3231's
        row save the time."""
        set_system_clock(epoch_s)
        clock_restored()
        clock_save.request()

    started = _start_network(credentials, monitor, log_relay, network_time_set)
    network = None
    if started is not None:
        network, wifi_test = started
        started_network = network
        sources.network = network
        sources.wifi = wifi_test.link
        sources.wifi_test = wifi_test

        def restart(command: dict):
            """The `restart` command: send what the log holds, say goodbye to the broker, save the card log, and
            reset the RP2350, which boots from flash, counting the boot in /RESTARTS.txt."""
            log("commands: restarting the Presto, as the commands topic asked")
            started_network.prepare_for_restart()
            card_log.flush()
            drain()
            machine.reset()

        def check_config(command: dict):
            """The `check_config` command: have the network service check the config file at its next free tick,
            without waiting out the interval. It only asks. The check runs from the network ticks, as the routine one
            does, and logs how it ended."""
            started_network.request_config_check()

        commands = CommandHandler({RESTART: restart, CHECK_CONFIG: check_config})
        sources.commands = commands
        network.on_message = commands.handle

    def log_heartbeat(heartbeat: str):
        log(f"live readout: {heartbeat}")
        if network is not None:
            log(f"network: {network.status_text()}")

    ui.start()
    try:
        run_live_readout(
            readout,
            ui.after_run,
            duration_ms,
            log_heartbeat,
            _log_values,
            idle=ui.idle,
            background=None if network is None else network.tick,
        )
    finally:
        # A Wi-Fi test that is running holds a second console, which would feed the radio's lines to the REPL that
        # `just screenshot` and mpremote talk to.
        if sources.wifi_test is not None:
            sources.wifi_test.trace.stop()
