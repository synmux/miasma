"""What each tab of the engineering screen shows, worked out without a display, so the tests can check it.

The screen's tabs are in `miasma.navigation`: the sensors, the network, the Wi-Fi test, MQTT, the system, and the log.
The sensors tab draws the live readout's rows, as it always has. This module works out the others. `tab_lines()`
returns the lines of the network, MQTT or system tab, each a (label, value, tone) tuple: a heading has the tone HEADING
and an empty value, and a line with an empty label runs the whole width, for a host name or a topic. The tone picks the
value's colour. `wifi_test_view()` gives the Wi-Fi tab's parts. `log_rows()` lays a log's lines out in rows that fit
the screen, newest at the bottom.

Everything here reads state that the network service, the link objects and the bus guard keep, and changes none of
it. In particular it never calls `NetworkService.status_text()`, which resets the heartbeat's slowest tick. The screen
runs from the loop's idle hook, outside the network service's fault shield, so `tab_lines()` turns any exception into
a line that names it rather than let it stop the monitor.

syn asked on 2026-12-18 for the network joined, its signal strength and the address, at least. The network's name
comes from secrets.py, so it goes on the glass and nowhere else: never into a log line, the telemetry or MQTT.
"""

import time

from micropython import const

from miasma import VERSION
from miasma.boot_link import FAILED_ENDS, TRIAL
from miasma.bus import line_levels_text
from miasma.console import running_ms
from miasma.live_readout import FAILED, LIVE
from miasma.local_time import utc_stamp
from miasma.navigation import MQTT_TAB, NETWORK_TAB, SYSTEM_TAB
from miasma.trust_bundle import BUILT_IN_COUNT
from miasma.wifi import JOINING, UP

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

    from miasma.bus import BusGuard
    from miasma.card_keeper import CardKeeper
    from miasma.commands import CommandHandler
    from miasma.live_readout import LiveReadout
    from miasma.log_tail import LogTail
    from miasma.monitor import Monitor
    from miasma.network_service import NetworkService
    from miasma.release_report import ReleaseReport
    from miasma.wifi import WifiLink
    from miasma.wifi_test import WifiTest

    Line = tuple[str, str, str]

# A line's tone, which picks the colour of its value.
HEADING = "heading"
NORMAL = "normal"
GOOD = "good"
WARN = "warn"
BAD = "bad"
FAINT = "faint"
TONES = (HEADING, NORMAL, GOOD, WARN, BAD, FAINT)

# Signal strengths for the colour of the signal's value: good from -67 dBm, weak below -80 dBm.
GOOD_SIGNAL_DBM = const(-67)
WEAK_SIGNAL_DBM = const(-80)

UNKNOWN = "--"
# How much of the config file's ETag the network tab shows: enough to compare by eye, and no wrapping.
ETAG_CHARACTERS = const(16)


class EngineeringSources:
    """Everything the engineering screen's tabs read. Any of them may be None, as when secrets.py names no Wi-Fi
    network, and the tabs then say so."""

    def __init__(
        self,
        readout: "LiveReadout | None" = None,
        network: "NetworkService | None" = None,
        wifi: "WifiLink | None" = None,
        commands: "CommandHandler | None" = None,
        log_tail: "LogTail | None" = None,
        guard: "BusGuard | None" = None,
        monitor: "Monitor | None" = None,
        card: "CardKeeper | None" = None,
        boot_count: "int | None" = None,
        reset_cause: "int | None" = None,
        name_server: "Callable[[], str] | None" = None,
        light_matrix_problems: "list[str] | None" = None,
        wifi_test: "WifiTest | None" = None,
        release: "ReleaseReport | None" = None,
    ):
        self.readout = readout
        self.network = network
        self.wifi = wifi
        self.commands = commands
        self.log_tail = log_tail
        self.guard = guard
        self.monitor = monitor
        self.card = card
        self.boot_count = boot_count
        self.reset_cause = reset_cause
        self.name_server = name_server
        # A line for each matrix file that `miasma.light_matrix` passed over.
        self.light_matrix_problems = light_matrix_problems or []
        self.wifi_test = wifi_test
        self.release = release


def duration_text(duration_ms: int) -> str:
    """A duration in the largest units that keep it short: 45 s, 12 min, 3 h 5 min, or 2 d 4 h."""
    seconds = max(0, duration_ms) // 1000
    if seconds < 60:
        return f"{seconds} s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} h {minutes % 60} min"
    return f"{hours // 24} d {hours % 24} h"


def ago_text(then_ms, now_ms) -> str:
    return f"{duration_text(time.ticks_diff(now_ms, then_ms))} ago"


def bytes_text(count: int) -> str:
    """A byte count in bytes, KB or MB."""
    if count < 1024:
        return f"{count} bytes"
    if count < 1024 * 1024:
        return f"{count / 1024:.1f} KB"
    return f"{count / (1024 * 1024):.1f} MB"


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def prefix_length(netmask: str) -> int:
    """The number of leading one bits in a dotted IPv4 netmask, as 24 for 255.255.255.0."""
    return sum(bin(int(part)).count("1") for part in netmask.split("."))


def signal_tone(dbm: int) -> str:
    if dbm >= GOOD_SIGNAL_DBM:
        return GOOD
    if dbm >= WEAK_SIGNAL_DBM:
        return NORMAL
    return WARN


def tab_lines(tab: int, sources: EngineeringSources, now_ms) -> "list[Line]":
    """The lines of the network, MQTT or system tab, or an empty list for any other tab. Never raises: a fault
    becomes a line that names it. Every label and value is a string, whatever the interface answered, because the
    screen measures them and PicoGraphics raises TypeError for anything else."""
    try:
        if tab == NETWORK_TAB:
            lines = network_lines(sources, now_ms)
        elif tab == MQTT_TAB:
            lines = mqtt_lines(sources, now_ms)
        elif tab == SYSTEM_TAB:
            lines = system_lines(sources, now_ms)
        else:
            return []
        return [(_text(label), _text(value), tone) for label, value, tone in lines]
    except Exception as error:  # noqa: BLE001 - the screen must never stop the monitor
        return [("Fault", "", HEADING), ("", f"{type(error).__name__}: {error}", BAD)]


def _text(value: object) -> str:
    """`value` as text: bytes decoded as UTF-8 where they can be, and anything else through str()."""
    if isinstance(value, str):
        return value
    if isinstance(value, (bytes, bytearray)):
        try:
            return bytes(value).decode()
        except UnicodeError:
            return str(value)
    return str(value)


def network_lines(sources: EngineeringSources, now_ms) -> "list[Line]":
    """Wi-Fi, the clock, the config file and the trust bundle."""
    network = sources.network
    wifi = sources.wifi
    if network is None or wifi is None:
        return [("Wi-Fi", "", HEADING), ("state", "off: secrets.py has no network", BAD)]
    lines: "list[Line]" = [("Wi-Fi", "", HEADING)]
    if wifi.state == UP:
        up_for_ms = wifi.up_for_ms()
        lines.append(("state", f"up {duration_text(up_for_ms or 0)}", GOOD))
        lines.append(("network", wifi.network_name() or UNKNOWN, NORMAL))
        signal = wifi.signal_dbm()
        lines.append(
            (
                "signal",
                UNKNOWN if signal is None else f"{signal} dBm",
                NORMAL if signal is None else signal_tone(signal),
            )
        )
        channel = wifi.channel()
        lines.append(("channel", UNKNOWN if channel is None else str(channel), NORMAL))
        address = wifi.address_and_mask()
        lines.append(("address", UNKNOWN if address is None else f"{address[0]}/{prefix_length(address[1])}", NORMAL))
        lines.append(("gateway", wifi.gateway() or UNKNOWN, NORMAL))
        name_server = _ask(sources.name_server) if sources.name_server is not None else None
        lines.append(("dns", name_server or UNKNOWN, NORMAL))
    elif wifi.state == JOINING:
        lines.append(("state", "joining", FAINT))
    else:
        wait_s = wifi.next_join_in_s()
        lines.append(("state", "down" if wait_s is None else f"down, next join in {wait_s} s", BAD))
    lines.append(("mac", wifi.mac_address() or UNKNOWN, NORMAL))
    lines.append(("joins", f"{plural(wifi.joins, 'join')}, {plural(wifi.drops, 'drop')}", NORMAL))
    if wifi.last_failure:
        lines.append(("failed", wifi.last_failure, BAD))

    lines.append(("Time", "", HEADING))
    monitor = sources.monitor
    if monitor is not None and monitor.clock_set:
        stamp = utc_stamp(int(time.time()))
        lines.append(("clock", stamp.replace("T", " ").rstrip("Z") + " UTC", GOOD))
    else:
        lines.append(("clock", "not set", BAD))
    network_time = network.network_time
    if network_time is not None:
        if network_time.synced_ms is None:
            lines.append(("ntp", "not synced yet", FAINT))
        else:
            lines.append(("ntp", f"synced {ago_text(network_time.synced_ms, now_ms)}", NORMAL))
        if network.time_server:
            lines.append(("server", network.time_server, NORMAL))
        if network_time.failures:
            lines.append(("failures", str(network_time.failures), WARN))

    lines.append(("Config", "", HEADING))
    poller = network.poller
    if poller.config is None:
        lines.append(("file", "not loaded yet", FAINT))
    elif network.config_checked_ms is not None:
        lines.append(("file", f"checked {ago_text(network.config_checked_ms, now_ms)}", GOOD))
    if poller.etag:
        lines.append(("etag", poller.etag.replace("W/", "").strip('"')[:ETAG_CHARACTERS], NORMAL))
    lines.append(("checks", f"{poller.checks} ok, {poller.failures} failed", NORMAL))
    if network.config_problem:
        lines.append(("failed", network.config_problem, BAD))

    bundle = network.trust_bundle
    lines.append(("Trust", "", HEADING))
    if bundle is None or not bundle.certificate_count:
        lines.append(("roots", f"{BUILT_IN_COUNT} built in only", FAINT))
    else:
        lines.append(("roots", f"{BUILT_IN_COUNT} built in, {bundle.certificate_count} from curl.se", GOOD))
        if bundle.loaded_ms is not None:
            lines.append(("loaded", ago_text(bundle.loaded_ms, now_ms), NORMAL))
    if bundle is not None and bundle.last_problem:
        lines.append(("failed", bundle.last_problem, BAD))
    return lines


class WifiTestView:
    """The Wi-Fi tab: the button's words, or none where there is no network to test, whether the test runs, the signal
    in dBm and its tone, the link's state and its tone, the network's name in quotation marks, so that a stray space
    shows, the access points heard as lines, and the test's log."""

    def __init__(self, button: str, running: bool, state: "tuple[str, str]"):
        self.button = button
        self.running = running
        self.signal = UNKNOWN
        self.signal_tone = FAINT
        self.state = state
        self.network = ""
        self.heard: "list[Line]" = []
        self.log: "list[str]" = []


def wifi_test_view(sources: EngineeringSources, now_ms) -> WifiTestView:
    """What the Wi-Fi tab shows. Never raises: a fault becomes the state."""
    test = sources.wifi_test
    if test is None:
        return WifiTestView("", False, ("off: secrets.py has no network", BAD))
    try:
        return _wifi_test_view(test, now_ms)
    except Exception as error:  # noqa: BLE001 - the screen must never stop the monitor
        return WifiTestView("", test.running, (f"{type(error).__name__}: {error}", BAD))


def _wifi_test_view(test: "WifiTest", now_ms) -> WifiTestView:
    link = test.link
    view = WifiTestView("Stop the test" if test.running else "Start the test", test.running, ("", NORMAL))
    signal = test.signal_dbm()
    if signal is not None:
        view.signal = str(signal)
        view.signal_tone = signal_tone(signal)
    view.network = f'"{link.ssid}"'
    trying = f"try {test.tries}" if test.running else ""
    if link.state == UP:
        address = link.address_and_mask()
        view.state = ("joined" if address is None else f"joined, {address[0]}", GOOD)
    elif link.state == JOINING:
        joining = f"joining for {link.join_ms // 1000} s"
        view.state = (f"{trying}, {joining}" if trying else joining, NORMAL)
    else:
        wait_s = link.next_join_in_s()
        if not test.running:
            view.state = ("down" if wait_s is None else f"down, next join in {wait_s} s", BAD)
        elif test.tries:
            view.state = (f"not joined, try {test.tries + 1} in {wait_s or 0} s", BAD)
        else:
            view.state = ("scanning", NORMAL)
    if test.running and test.scans:
        in_scans = f"in {test.scans_heard} of {test.scans} scans"
        view.heard.append((f"Heard {len(test.heard) or 'none'} now, {in_scans}", "", HEADING))
        for point in test.heard:
            details = f"{point.dbm} dBm  {point.security}  ends {point.tail}"
            view.heard.append((f"ch {point.channel}", details, signal_tone(point.dbm)))
    view.log = list(test.lines)
    return view


def mqtt_lines(sources: EngineeringSources, now_ms) -> "list[Line]":
    """The broker, the session, what has gone out and come in, and the topics."""
    network = sources.network
    link = None if network is None else network.mqtt
    if network is None or link is None:
        return [("Broker", "", HEADING), ("state", "off: secrets.py has no network", BAD)]
    settings = link.settings
    lines: "list[Line]" = [("Broker", "", HEADING), ("", settings.host, NORMAL)]
    lines.append(("from", "config file" if link.from_config else "built in, until the config loads", NORMAL))
    if settings.auth_required:
        if link.has_credentials:
            lines.append(("auth", "user name and password", NORMAL))
        else:
            lines.append(("auth", "missing from secrets.py", BAD))
    else:
        lines.append(("auth", "none", NORMAL))
    lines.append(("device", network.device.label(), NORMAL))

    lines.append(("Session", "", HEADING))
    session = link.session
    if session is not None:
        lines.append(("state", f"up {duration_text(time.ticks_diff(now_ms, link.connected_ms))}", GOOD))
        lines.append(("port", f"{link.port} over {link.transport}", NORMAL))
        lines.append(("sent", f"{plural(session.published, 'message')}, {bytes_text(session.bytes_sent)}", NORMAL))
        lines.append(("queued", bytes_text(session.pending_bytes), NORMAL))
        lines.append(("received", plural(session.received, "message"), NORMAL))
    elif link.missing_credentials:
        lines.append(("state", "down: no credentials", BAD))
    elif link.next_attempt_ms is None:
        lines.append(("state", "connecting", FAINT))
    else:
        lines.append(("state", f"down, next try in {link.next_try_in_s()} s", BAD))
    lines.append(("connects", f"{plural(link.connects, 'connect')}, {plural(link.drops, 'drop')}", NORMAL))
    if session is None and link.last_problem:
        lines.append(("failed", link.last_problem, BAD))

    lines.append(("Traffic", "", HEADING))
    lines.append(("telemetry", f"{network.telemetry_sent} sent, {network.telemetry_skipped} skipped", NORMAL))
    relay = network.log_relay
    # While the config file has the relay off, the lines kept only pile up to the relay's limit, so "off" says more.
    waiting = "off" if not network.relay_logs else f"{0 if relay is None else relay.waiting} waiting"
    lines.append(("logs", f"{network.log_lines_sent} sent, {waiting}", NORMAL))
    commands = sources.commands
    if commands is not None:
        refused = network.commands_refused
        lines.append(("commands", f"{commands.handled} run, {commands.ignored} ignored, {refused} refused", NORMAL))
        if commands.last_action is not None and commands.last_action_ms is not None:
            lines.append(("last", f"{commands.last_action} {ago_text(commands.last_action_ms, now_ms)}", NORMAL))

    lines.append(("Topics", "", HEADING))
    for topic in (settings.telemetry_topic, settings.logs_topic, settings.commands_topic):
        lines.append(("", topic, NORMAL))
    return lines


def card_lines(card: "CardKeeper | None") -> "list[Line]":
    """Whether a microSD card is mounted, how often one failed since the start, and what is wrong while there is none."""
    if card is None:
        return [("card", "none", WARN)]
    lost = "lost once" if card.losses == 1 else f"lost {card.losses} times"
    if card.mounted:
        if card.losses == 0:
            return [("card", "mounted", GOOD)]
        return [("card", f"mounted, {lost}", WARN)]
    state = lost if card.losses else "none"
    next_try_ms = card.next_try_ms()
    if next_try_ms is not None:
        state += f", next try in {duration_text(next_try_ms)}"
    lines: "list[Line]" = [("card", state, WARN)]
    if card.problem is not None:
        lines.append(("card fault", card.problem, WARN))
    return lines


def release_lines(report: "ReleaseReport") -> "list[Line]":
    """The release that runs, how far the boot stage trusts it, and what went wrong with it or with updates."""
    fields = report.fields()
    if fields is None:
        return [("release", "none, no boot stage", NORMAL)]
    standing = fields["standing"]
    lines: "list[Line]" = [
        ("release", f"{fields['sequence']}, {standing}", WARN if standing == TRIAL else GOOD),
        ("last run", fields["last_run"], BAD if fields["last_run"] in FAILED_ENDS else NORMAL),
    ]
    if "proved" in fields:
        lines.append(("proved", ", ".join(fields["proved"]) or "nothing yet", NORMAL))
    problem = fields["update_problem"]
    if problem is not None:
        lines.append(("updates", problem, BAD))
    elif report.update_check is not None:
        lines.append(("updates", report.update_check.status_text(), NORMAL))
    if fields["last_install"] is not None:
        lines.append(("install", fields["last_install"], NORMAL))
    if fields["waiting"] is not None:
        lines.append(("waiting", str(fields["waiting"]), WARN))
    rejected = fields["rejected"]
    if rejected is not None:
        lines.append(("rejected", f"{rejected['sequence']}, {rejected['reason']}", BAD))
    if fields["last_crash"] is not None:
        lines.append(("crash", fields["last_crash"], BAD))
    return lines


def system_lines(sources: EngineeringSources, now_ms) -> "list[Line]":
    """Miasma itself, the sensors and the bus, storage, the network service's own state, and the release."""
    lines: "list[Line]" = [("Miasma", "", HEADING), ("version", VERSION, NORMAL)]
    lines.append(("uptime", duration_text(running_ms()), NORMAL))
    if sources.reset_cause is not None:
        lines.append(("reset", f"cause {sources.reset_cause}", NORMAL))
    if sources.boot_count is not None:
        lines.append(("boots", str(sources.boot_count), NORMAL))
    # The collection schedule's reading soon after its last collection: gc.mem_free() walks the whole heap, about 145 ms
    # on the Presto on 2026-12-19, too long to call once a second.
    free_bytes = None if sources.readout is None else sources.readout.free_bytes
    lines.append(("memory", "--" if free_bytes is None else f"{bytes_text(free_bytes)} free after gc", NORMAL))

    lines.append(("Sensors", "", HEADING))
    readout = sources.readout
    if readout is not None:
        live = sum(1 for row in readout.rows if row.status == LIVE)
        failed = sum(1 for row in readout.rows if row.status == FAILED)
        others = len(readout.rows) - live - failed
        tone = BAD if failed else GOOD
        lines.append(("rows", f"{live} live, {failed} failed, {others} starting", tone))
    guard = sources.guard
    if guard is not None:
        sda_level, scl_level = guard.lines()
        idle = sda_level and scl_level
        lines.append(("bus", line_levels_text(sda_level, scl_level), GOOD if idle else BAD))
        lines.append(
            ("clears", f"freed {guard.freed_count}, stuck {guard.stuck_count}", WARN if guard.stuck_count else NORMAL)
        )

    monitor = sources.monitor
    if monitor is not None:
        matrix = monitor.conditions.light_matrix
        lines.append(
            ("light", "no XYZ matrix", WARN) if matrix is None else ("light", f"{matrix['name']} XYZ matrix", NORMAL)
        )
    for problem in sources.light_matrix_problems:
        lines.append(("skipped", problem, BAD))

    lines.append(("Storage", "", HEADING))
    lines.extend(card_lines(sources.card))
    if monitor is not None:
        lines.append(("history", "saved to the card" if monitor.store.enabled else "RAM only", NORMAL))

    network = sources.network
    if network is not None:
        lines.append(("Network", "", HEADING))
        operation = network.operation_name
        lines.append(("running", operation or "nothing", NORMAL))
        if network.faults:
            lines.append(("faults", str(network.faults), BAD))
        if network.paused:
            lines.append(("state", "resting after a fault", BAD))

    # Last, because its long lines may leave no room on the screen for what follows them.
    if sources.release is not None:
        lines.append(("Release", "", HEADING))
        lines.extend(release_lines(sources.release))
    return lines


def wrap_text(text: str, width: int, measure: "Callable[[str], int]") -> "list[str]":
    """`text` broken into rows no wider than `width`, at spaces where it can be and inside a word where it must."""
    # Most values fit, and one measurement settles that, which matters once a second on the Presto.
    if measure(text) <= width:
        return [text]
    rows: "list[str]" = []
    current = ""
    for word in text.split(" "):
        candidate = word if not current else f"{current} {word}"
        if measure(candidate) <= width:
            current = candidate
            continue
        if current:
            rows.append(current)
            current = ""
        while measure(word) > width:
            cut = len(word)
            while cut > 1 and measure(word[:cut]) > width:
                cut -= 1
            rows.append(word[:cut])
            word = word[cut:]
        current = word
    if current or not rows:
        rows.append(current)
    return rows


def log_rows(lines: "list[str]", row_count: int, width: int, measure: "Callable[[str], int]") -> "list[str]":
    """The last `row_count` rows of the log, newest at the bottom, each line wrapped to `width`. A line too long to
    fit whole loses its first rows, so the newest text always shows."""
    rows: "list[str]" = []
    for line in reversed(lines):
        wrapped = wrap_text(line, width, measure)
        rows[0:0] = wrapped
        if len(rows) >= row_count:
            break
    return rows[-row_count:] if row_count else []


def _ask(question: "Callable[[], str]") -> "str | None":
    try:
        return question()
    except Exception:  # noqa: BLE001 - a detail that cannot be read shows as unknown
        return None
