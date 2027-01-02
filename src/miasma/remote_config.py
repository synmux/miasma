"""This Presto's config file: checked by its ETag, fetched when it changes, and parsed into settings.

Each Presto has a config file of its own, `config.json` in the folder of the release bucket that UPDATE_URL in
secrets.py names, as `miasma.credentials.config_url()` works out. `host/release.py` uploads it, so a new file can reach
one Presto and not the other. A Presto without that address fails every check, and the log says why. The address is a
value from secrets.py, so nothing here logs it.

The file is JSON, because the firmware parses JSON in C and has no YAML parser. The first check after start-up fetches
it with a GET. After that, every CHECK_INTERVAL_MS a HEAD asks for its ETag, and only a new ETag brings another GET. The
ETag kept is the GET's, the one that belongs to the settings in use, because Cloudflare's edge may answer the HEAD and
the GET from different copies. Each request asks for a fresh copy, and the file's own `cache-control: no-cache` tells
the edge to check with the bucket. A check that fails keeps the settings in use and tries again after RETRY_DELAYS_MS,
each delay longer than the last.

A release can meet a file that is newer or older than itself, because the file changes without one. So an older file
lacks the newest keys, which are all optional, and a newer file holds keys that an older release ignores.

MicroPython's `json` is looser than the standard: it reads `{"host": }` as `{}` and accepts a trailing comma. So the
file goes through `miasma.strict_json`, which refuses a key without a value, and `parse_config()` checks every setting
it uses, and names the first bad one by its path, such as `mqtt.ports.tcp.tls`. It ignores keys it does not know. The
`ws` ports in the file are unused, because Miasma's MQTT client speaks plain TCP.

Either TCP port may be `null`, for a broker that takes only TLS or only plaintext, but each key must be there, so that
one that somebody forgot is not taken for `null`. `mqtt.auth.enabled`, when true, says the broker wants the user name
and password in secrets.py, which `miasma.credentials` reads. Miasma sends them only over TLS, so a broker with auth
enabled must have a TLS port.

Until a config file loads, the MQTT link uses DEFAULT_MQTT_SETTINGS: test.mosquitto.org, which takes anyone over TLS
or plaintext, with the topics of the file that syn published on 2026-12-17. It keeps those settings while every check
fails, so the telemetry and the log reach a broker even when the config file cannot be reached.

Every setting so far applies without a restart. New MQTT settings make the network service drop its MQTT session and
connect again with them, as `miasma.network_service` describes. The other settings, which `RemoteConfig` holds beside
`mqtt`, apply without touching the session.

The other settings are optional, and each default is what Miasma did before the file had the key.
`mqtt.logs.enabled`, false, stops the copy of the console that goes to the logs topic. `mqtt.telemetry.interval_s`
sets the seconds between telemetry messages, from MIN_TELEMETRY_INTERVAL_S to MAX_TELEMETRY_INTERVAL_S, and without it
the telemetry keeps its own default. A malformed optional key fails the whole file like any other bad setting.

`allow_commands`, at the top level beside `mqtt`, must be `true` for commands to reach Miasma from a broker that took
no credentials, such as test.mosquitto.org. syn asked for it on 2026-12-19. Unlike the other optional keys, its
default changed what Miasma did: without it, or with `false`, commands from such a broker are refused, so a Presto
with no file loaded, on the built-in broker, takes none. A broker that took the credentials in secrets.py gets every
command whatever the key says, so that the private broker never depends on the file, as `miasma.network_service`
describes.

`devices`, beside `mqtt`, gives each Presto a name by its identifier, the last six digits of its unique ID, as syn asked
on 2027-01-01. Every Presto's file names them all, and `miasma.device_identity` picks its own name out of it. No two may
share a name, and no name may have the form of an identifier, because a command names the Presto that it is for. An
identifier that no Presto can have, such as one in capitals, fails the file, because it would leave a Presto unnamed.

`verdicts`, beside `mqtt`, sets the boundaries between the five levels of the readings that the Verdicts page judges.
Each reading in it, `co2_ppm`, `pm2_5_ug_per_m3`, `gas_kohm`, `light_kelvin`, `humidity_percent` and `pressure_hpa`, is
optional, and holds all four of `fresh`, `fair`, `stale` and `poor`. Its `higher_is_better`, true or false, says which
way the reading goes, as syn asked on 2026-12-31. When it is false, the four are the highest value of each level and
must rise strictly from `fresh` to `poor`. When it is true, they are the lowest value of each level and must fall
strictly. A reading without the key goes the way that HIGHER_IS_BETTER gives. `humidity_percent` takes no such key,
because air can be too dry and too damp. It gives each level its lowest and highest value, as `[40, 60]`, and each
level's range must hold the better one's and reach past it on one side at least.

Each reading's `verdict`, true or false, says whether its level may decide the overall verdict, as syn asked on
2027-01-02. It is optional, and `miasma.verdicts` says what a reading without it does. A reading that may not decide
keeps its boundaries and its own level, so it still has to give all four. A release from before the key ignores it.

A reading that the file leaves out keeps the limits that `miasma.verdicts` holds in code. The gas resistance, the
humidity and the pressure have none, so without their keys they have no level. `RemoteConfig.verdict_limits` keeps what
the file says, and `miasma.verdicts.bands_from_config()` turns it into what the judging uses. The light has limits in
code for its blue share alone, so `light_kelvin` also decides that the light is judged on its colour temperature
instead.
"""

import time

from micropython import const

from miasma.console import log
from miasma.device_identity import IDENTIFIER_DIGITS, is_identifier
from miasma.http_client import get_if_changed, http_request, parse_url
from miasma.strict_json import parse_json

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator
    from typing import Callable

    from miasma.http_client import HttpResponse

CHECK_INTERVAL_MS = const(600_000)
RETRY_DELAYS_MS = (30_000, 60_000, 120_000, 300_000, 600_000)
MAX_CONFIG_BYTES = const(16_384)
# The seconds between telemetry messages that `mqtt.telemetry.interval_s` may name. Both limits are Miasma's own
# choice. Nothing in the telemetry changes faster than the SCD-41's 5 s, and nobody has timed a telemetry build on the
# Presto, so the floor keeps twice that. The ceiling is an hour, which rejects a value typed in milliseconds.
MIN_TELEMETRY_INTERVAL_S = const(10)
MAX_TELEMETRY_INTERVAL_S = const(3_600)
# A Presto's name goes into every line of the log and onto the engineering screen, so a slip in the file must not make
# each message long.
MAX_DEVICE_NAME_CHARACTERS = const(32)

# The levels whose boundaries `verdicts` gives, in order. A reading above its last boundary is foul. Keep them the same
# as the first four of `miasma.verdicts.LEVELS`, which this module must not import, and which a test checks.
BOUNDARY_LEVELS = ("fresh", "fair", "stale", "poor")
# Which way each reading of `verdicts` with one boundary a level goes when the file does not say. A lower gas resistance
# means more VOCs. syn said on 2026-12-31 that a higher pressure is worse.
HIGHER_IS_BETTER = {
    "co2_ppm": False,
    "pm2_5_ug_per_m3": False,
    "gas_kohm": True,
    "light_kelvin": False,
    "pressure_hpa": False,
}
# Every reading that `verdicts` may hold.
VERDICT_READINGS = ("co2_ppm", "pm2_5_ug_per_m3", "gas_kohm", "light_kelvin", "humidity_percent", "pressure_hpa")
INFINITY = float("inf")

# Characters that a topic Miasma publishes to must not hold: MQTT's wildcards, and the NUL that ends a C string.
TOPIC_FORBIDDEN = ("+", "#", "\x00")


class ConfigError(ValueError):
    """A config file that does not parse, or that holds a setting Miasma cannot use."""


class MqttSettings:
    """Where the MQTT broker is, and the full topic of each subtopic. Either port is None when the broker does not
    offer it. `ca_url` is None when the broker's certificate comes from a public authority, so `miasma.trust` verifies
    it. `auth_required` says the broker wants the user name and password in secrets.py."""

    def __init__(
        self,
        host: str,
        plaintext_port: "int | None",
        tls_port: "int | None",
        ca_url: "str | None",
        telemetry_topic: str,
        logs_topic: str,
        commands_topic: str,
        auth_required: bool = False,
    ):
        self.host = host
        self.plaintext_port = plaintext_port
        self.tls_port = tls_port
        self.ca_url = ca_url
        self.telemetry_topic = telemetry_topic
        self.logs_topic = logs_topic
        self.commands_topic = commands_topic
        self.auth_required = auth_required

    def _fields(self) -> tuple:
        return (
            self.host,
            self.plaintext_port,
            self.tls_port,
            self.ca_url,
            self.telemetry_topic,
            self.logs_topic,
            self.commands_topic,
            self.auth_required,
        )

    def __eq__(self, other: object) -> bool:
        return isinstance(other, MqttSettings) and self._fields() == other._fields()

    def __ne__(self, other: object) -> bool:
        return not self == other


class VerdictLimits:
    """The boundaries between the five levels that the config file's `verdicts` gives, for each reading. A reading is
    None when the file does not give it, and then `miasma.verdicts` keeps its own limits for it. Otherwise it is four
    boundaries, in the order fresh, fair, stale, poor. They rise when a lower reading is better, and hold the highest
    value of each level. They fall when a higher one is better, and hold the lowest. `parse_config()` accepts them only
    in the order that the file's `higher_is_better` asks for, so their order carries it. `humidity_percent` holds each
    level's (lowest, highest) pair instead, and the pairs widen. Every number is in the unit that the key names, which
    is the unit the screen shows, so the gas resistance is in kohm, as `miasma.conditions` and `miasma.history` keep
    it. `decides` has the `verdict` of each reading that gives one, by the reading's key: whether its level may decide
    the overall verdict. `miasma.verdicts` has the default for the others."""

    def __init__(
        self,
        co2_ppm: "tuple | None" = None,
        pm2_5_ug_per_m3: "tuple | None" = None,
        gas_kohm: "tuple | None" = None,
        light_kelvin: "tuple | None" = None,
        humidity_percent: "tuple | None" = None,
        pressure_hpa: "tuple | None" = None,
        decides: "dict[str, bool] | None" = None,
    ):
        self.co2_ppm = co2_ppm
        self.pm2_5_ug_per_m3 = pm2_5_ug_per_m3
        self.gas_kohm = gas_kohm
        self.light_kelvin = light_kelvin
        self.humidity_percent = humidity_percent
        self.pressure_hpa = pressure_hpa
        self.decides = {} if decides is None else decides

    def _fields(self) -> tuple:
        return (
            self.co2_ppm,
            self.pm2_5_ug_per_m3,
            self.gas_kohm,
            self.light_kelvin,
            self.humidity_percent,
            self.pressure_hpa,
            self.decides,
        )

    def __eq__(self, other: object) -> bool:
        return isinstance(other, VerdictLimits) and self._fields() == other._fields()

    def __ne__(self, other: object) -> bool:
        return not self == other


class RemoteConfig:
    """Every setting in the config file that Miasma uses. `mqtt` says where the broker is and what to publish to.

    The other settings are optional, and each default is what Miasma did before the file had the key. `relay_logs` is
    False when `mqtt.logs.enabled` is false, which stops the console's lines going to the logs topic.
    `telemetry_interval_s` is None, which leaves the telemetry on its own default, until `mqtt.telemetry.interval_s`
    names the seconds between messages. `verdict_limits` is a `VerdictLimits` whose every reading is None, which leaves
    the verdicts on their limits and defaults in code, until `verdicts` gives some. `allow_commands` is False, which
    refuses commands from a broker that took no credentials, until the top-level `allow_commands` is true.
    `device_names` is empty, which leaves every Presto on its identifier, until `devices` names some. They sit here and
    not in `MqttSettings` because a change to one must not end the MQTT session, which any change to `MqttSettings`
    does. `__eq__` compares every setting, because `ConfigPoller.check_steps()` drops a config that equals the one in
    use, so a setting left out would never apply when it alone changed."""

    def __init__(
        self,
        mqtt: MqttSettings,
        relay_logs: bool = True,
        telemetry_interval_s: "int | None" = None,
        verdict_limits: "VerdictLimits | None" = None,
        allow_commands: bool = False,
        device_names: "dict[str, str] | None" = None,
    ):
        self.mqtt = mqtt
        self.relay_logs = relay_logs
        self.telemetry_interval_s = telemetry_interval_s
        self.verdict_limits = VerdictLimits() if verdict_limits is None else verdict_limits
        self.allow_commands = allow_commands
        self.device_names = {} if device_names is None else device_names

    def _fields(self) -> tuple:
        return (
            self.mqtt,
            self.relay_logs,
            self.telemetry_interval_s,
            self.verdict_limits,
            self.allow_commands,
            self.device_names,
        )

    def __eq__(self, other: object) -> bool:
        return isinstance(other, RemoteConfig) and self._fields() == other._fields()

    def __ne__(self, other: object) -> bool:
        return not self == other


def parse_config(text: "str | bytes") -> RemoteConfig:
    """Parse the config file's text, pretty or minified. Raises ConfigError, naming the setting, for anything that is
    not a JSON object holding every setting Miasma uses."""
    try:
        document = parse_json(text if isinstance(text, bytes) else text.encode())
    except ValueError as error:
        raise ConfigError(f"the config file is not JSON: {error}") from None
    _require_object(document, "the config file")
    mqtt = _child_object(document, "mqtt", "mqtt")
    ports = _child_object(_child_object(mqtt, "ports", "mqtt.ports"), "tcp", "mqtt.ports.tcp")
    plaintext_port = _port(ports, "plaintext", "mqtt.ports.tcp.plaintext")
    tls_port = _port(ports, "tls", "mqtt.ports.tcp.tls")
    if plaintext_port is None and tls_port is None:
        raise ConfigError("mqtt.ports.tcp needs a plaintext port, a tls port, or both")
    auth_required = False
    if "auth" in mqtt:
        auth_required = _enabled(_child_object(mqtt, "auth", "mqtt.auth"), "mqtt.auth")
        if auth_required and tls_port is None:
            raise ConfigError(
                "mqtt.auth.enabled needs mqtt.ports.tcp.tls, because Miasma sends credentials only over TLS"
            )
    relay_logs = True
    if "logs" in mqtt:
        relay_logs = _enabled(_child_object(mqtt, "logs", "mqtt.logs"), "mqtt.logs")
    telemetry_interval_s = None
    if "telemetry" in mqtt:
        telemetry = _child_object(mqtt, "telemetry", "mqtt.telemetry")
        telemetry_interval_s = _telemetry_interval(telemetry, "mqtt.telemetry.interval_s")
    verdict_limits = VerdictLimits()
    if "verdicts" in document:
        verdict_limits = _verdict_limits(_child_object(document, "verdicts", "verdicts"))
    allow_commands = False
    if "allow_commands" in document:
        allow_commands = document["allow_commands"]
        if not isinstance(allow_commands, bool):
            raise ConfigError("allow_commands must be true or false")
    device_names = {}
    if "devices" in document:
        device_names = _device_names(_child_object(document, "devices", "devices"))
    topic = _child_object(mqtt, "topic", "mqtt.topic")
    subtopics = _child_object(topic, "subtopics", "mqtt.topic.subtopics")
    outbound = _child_object(subtopics, "out", "mqtt.topic.subtopics.out")
    inbound = _child_object(subtopics, "in", "mqtt.topic.subtopics.in")
    root = _topic_part(topic, "toplevel", "mqtt.topic.toplevel")
    ca_url = None
    if "ca" in mqtt:
        ca_url = mqtt["ca"]
        if not isinstance(ca_url, str) or not ca_url:
            raise ConfigError("mqtt.ca must be an https URL")
        try:
            scheme = parse_url(ca_url)[0]
        except ValueError:
            raise ConfigError(f"mqtt.ca must be an https URL, not {ca_url!r}") from None
        if scheme != "https":
            raise ConfigError(f"mqtt.ca must be an https URL, not {ca_url!r}")
    return RemoteConfig(
        MqttSettings(
            host=_host(mqtt, "host", "mqtt.host"),
            plaintext_port=plaintext_port,
            tls_port=tls_port,
            ca_url=ca_url,
            telemetry_topic=f"{root}/out/{_topic_part(outbound, 'telemetry', 'mqtt.topic.subtopics.out.telemetry')}",
            logs_topic=f"{root}/out/{_topic_part(outbound, 'logs', 'mqtt.topic.subtopics.out.logs')}",
            commands_topic=f"{root}/in/{_topic_part(inbound, 'commands', 'mqtt.topic.subtopics.in.commands')}",
            auth_required=auth_required,
        ),
        relay_logs=relay_logs,
        telemetry_interval_s=telemetry_interval_s,
        verdict_limits=verdict_limits,
        allow_commands=allow_commands,
        device_names=device_names,
    )


def _require_object(value, path: str):
    if not isinstance(value, dict):
        raise ConfigError(f"{path} must be a JSON object")


def _child_object(parent: dict, key: str, path: str) -> dict:
    if key not in parent:
        raise ConfigError(f"{path} is missing")
    child = parent[key]
    _require_object(child, path)
    return child


def _enabled(section: dict, path: str) -> bool:
    """A section's `enabled` flag, which must be there, and be true or false. JSON's true and false arrive as bool."""
    if "enabled" not in section:
        raise ConfigError(f"{path}.enabled is missing")
    enabled = section["enabled"]
    if not isinstance(enabled, bool):
        raise ConfigError(f"{path}.enabled must be true or false")
    return enabled


def _device_names(devices: dict) -> "dict[str, str]":
    """The `devices` object: a name for each Presto's identifier, each name its own."""
    names = {}
    for identifier in devices:
        path = f"devices.{identifier}"
        if not is_identifier(identifier):
            raise ConfigError(
                f"{path} must have the last {IDENTIFIER_DIGITS} digits of a Presto's unique ID as its key, in lower case"
            )
        name = _string(devices, identifier, path)
        if is_identifier(name):
            raise ConfigError(f"{path} must not have the form of an identifier")
        if len(name) > MAX_DEVICE_NAME_CHARACTERS:
            raise ConfigError(f"{path} must have at most {MAX_DEVICE_NAME_CHARACTERS} characters")
        if name in names.values():
            raise ConfigError(f"devices gives two Prestos the name {name!r}")
        names[identifier] = name
    return names


def _telemetry_interval(telemetry: dict, path: str) -> int:
    """The seconds between telemetry messages, which must be there, and be a whole number from MIN_TELEMETRY_INTERVAL_S
    to MAX_TELEMETRY_INTERVAL_S. JSON's true and false arrive as bool, which Python counts as int, and a number with a
    fraction arrives as a float, so neither passes."""
    if "interval_s" not in telemetry:
        raise ConfigError(f"{path} is missing")
    seconds = telemetry["interval_s"]
    if (
        isinstance(seconds, bool)
        or not isinstance(seconds, int)
        or not MIN_TELEMETRY_INTERVAL_S <= seconds <= MAX_TELEMETRY_INTERVAL_S
    ):
        raise ConfigError(
            f"{path} must be a whole number from {MIN_TELEMETRY_INTERVAL_S} to {MAX_TELEMETRY_INTERVAL_S}"
        )
    return seconds


def _verdict_limits(verdicts: dict) -> VerdictLimits:
    """The `verdicts` object: each reading in it is optional, and one that is there must hold every boundary."""
    return VerdictLimits(
        co2_ppm=_boundaries(verdicts, "co2_ppm", "verdicts.co2_ppm"),
        pm2_5_ug_per_m3=_boundaries(verdicts, "pm2_5_ug_per_m3", "verdicts.pm2_5_ug_per_m3"),
        gas_kohm=_boundaries(verdicts, "gas_kohm", "verdicts.gas_kohm"),
        light_kelvin=_boundaries(verdicts, "light_kelvin", "verdicts.light_kelvin"),
        humidity_percent=_percent_ranges(verdicts, "humidity_percent", "verdicts.humidity_percent"),
        pressure_hpa=_boundaries(verdicts, "pressure_hpa", "verdicts.pressure_hpa"),
        decides=_deciding(verdicts),
    )


def _deciding(verdicts: dict) -> "dict[str, bool]":
    """The `verdict` of each reading that gives one, by the reading's key. `_verdict_limits()` has already checked that
    every reading there is an object with its boundaries."""
    decides = {}
    for key in VERDICT_READINGS:
        if key in verdicts and "verdict" in verdicts[key]:
            decides[key] = verdicts[key]["verdict"]
            if not isinstance(decides[key], bool):
                raise ConfigError(f"verdicts.{key}.verdict must be true or false")
    return decides


def _boundaries(verdicts: dict, key: str, path: str) -> "tuple | None":
    """One reading's four boundaries in level order, or None when the file leaves the reading out. Each is a number
    above 0 that is not infinite, so a number too large for a float, which arrives as inf, does not pass. The boundaries
    must fall strictly from fresh to poor when the reading's `higher_is_better` is true, and rise strictly when it is
    false."""
    if key not in verdicts:
        return None
    section = _child_object(verdicts, key, path)
    higher_is_better = section.get("higher_is_better", HIGHER_IS_BETTER[key])
    if not isinstance(higher_is_better, bool):
        raise ConfigError(f"{path}.higher_is_better must be true or false")
    boundaries = tuple(_boundary(section, level, path) for level in BOUNDARY_LEVELS)
    for index in range(len(boundaries) - 1):
        better, worse = boundaries[index], boundaries[index + 1]
        if not (better > worse if higher_is_better else better < worse):
            direction, word = ("fall", "true") if higher_is_better else ("rise", "false")
            raise ConfigError(
                f"{path} must {direction} from {BOUNDARY_LEVELS[0]} to {BOUNDARY_LEVELS[-1]}"
                f" while higher_is_better is {word}"
            )
    return boundaries


def _is_number(value: object) -> bool:
    """Whether `value` is a JSON number. JSON's true and false arrive as bool, which Python counts as int."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _boundary(section: dict, level: str, path: str) -> "int | float":
    if level not in section:
        raise ConfigError(f"{path}.{level} is missing")
    value = section[level]
    if not _is_number(value) or not 0 < value < INFINITY:
        raise ConfigError(f"{path}.{level} must be a number above 0")
    return value


def _percent_ranges(verdicts: dict, key: str, path: str) -> "tuple | None":
    """One reading's four (lowest, highest) pairs of percentages in level order, or None when the file leaves the
    reading out. Each level's range must hold the better level's and reach past it on one side at least, so a file that
    judges one side alone can leave the other at 0 or 100."""
    if key not in verdicts:
        return None
    section = _child_object(verdicts, key, path)
    if "higher_is_better" in section:
        raise ConfigError(f"{path} takes no higher_is_better, because each level has a lowest and a highest value")
    ranges = tuple(_percent_range(section, level, path) for level in BOUNDARY_LEVELS)
    for index in range(len(ranges) - 1):
        better, worse = ranges[index], ranges[index + 1]
        if worse == better or worse[0] > better[0] or worse[1] < better[1]:
            raise ConfigError(f"{path} must widen from {BOUNDARY_LEVELS[0]} to {BOUNDARY_LEVELS[-1]}")
    return ranges


def _percent_range(section: dict, level: str, path: str) -> tuple:
    if level not in section:
        raise ConfigError(f"{path}.{level} is missing")
    ends = section[level]
    if (
        not isinstance(ends, list)
        or len(ends) != 2
        or not all(_is_number(end) for end in ends)
        or not 0 <= ends[0] < ends[1] <= 100
    ):
        raise ConfigError(f"{path}.{level} must be the lowest and the highest percentage, from 0 to 100")
    return tuple(ends)


def _string(parent: dict, key: str, path: str) -> str:
    if key not in parent:
        raise ConfigError(f"{path} is missing")
    value = parent[key]
    if not isinstance(value, str) or not value:
        raise ConfigError(f"{path} must be a string that is not empty")
    return value


def _host(parent: dict, key: str, path: str) -> str:
    host = _string(parent, key, path)
    for character in " /:@":
        if character in host:
            raise ConfigError(f"{path} must be a host name alone, not {host!r}")
    return host


def _port(parent: dict, key: str, path: str) -> "int | None":
    """A port from 1 to 65535, or None for JSON's null, which says the broker does not offer it."""
    if key not in parent:
        raise ConfigError(f"{path} is missing")
    port = parent[key]
    if port is None:
        return None
    # JSON's true and false arrive as bool, which Python counts as int.
    if isinstance(port, bool) or not isinstance(port, int) or not 0 < port < 65_536:
        raise ConfigError(f"{path} must be a whole number from 1 to 65535, or null")
    return port


def _topic_part(parent: dict, key: str, path: str) -> str:
    part = _string(parent, key, path)
    if part.startswith("/") or part.endswith("/"):
        raise ConfigError(f"{path} must not start or end with /")
    for character in TOPIC_FORBIDDEN:
        if character in part:
            raise ConfigError(f"{path} must not hold the MQTT wildcards + and #")
    return part


# The broker that the MQTT link uses until a config file loads: test.mosquitto.org, which takes anyone, as the file
# that syn published on 2026-12-17 named it.
DEFAULT_MQTT_SETTINGS = MqttSettings(
    host="test.mosquitto.org",
    plaintext_port=1883,
    tls_port=8883,
    ca_url="https://test.mosquitto.org/ssl/mosquitto.org.crt",
    telemetry_topic="syn.horse/miasma/out/telemetry",
    logs_topic="syn.horse/miasma/out/logs",
    commands_topic="syn.horse/miasma/in/commands",
)


class ConfigPoller:
    """The config file's state: the settings in use, their ETag, and when the next check is due. `url` is where the file
    is, or None when secrets.py does not say. `check_steps()` is the check itself, stepped. The network service runs it
    when `due()`, and calls `check_succeeded()` or `check_failed()` after."""

    def __init__(self, url: "str | None", report: "Callable[[str], object]" = log):
        self.url = url
        self.report = report
        self.config: "RemoteConfig | None" = None
        self.etag: "str | None" = None
        self.checks = 0
        self.failures = 0
        self._failures_in_a_row = 0
        self._next_check_ms = None

    def due(self) -> bool:
        return self._next_check_ms is None or time.ticks_diff(time.ticks_ms(), self._next_check_ms) >= 0

    def check_now(self):
        """Make the next check due at once, as the `check_config` command asks, instead of at the end of the
        interval. A check that is already running answers the request, because its end schedules the next check as
        usual. The failures in a row stay as they were, so a file that cannot be fetched still backs off."""
        self._next_check_ms = None

    def check_succeeded(self):
        self.checks += 1
        self._failures_in_a_row = 0
        self._next_check_ms = time.ticks_add(time.ticks_ms(), CHECK_INTERVAL_MS)

    def check_failed(self) -> int:
        """Count a failed check, and return how long until the next, in milliseconds."""
        self.failures += 1
        delay_ms = RETRY_DELAYS_MS[min(self._failures_in_a_row, len(RETRY_DELAYS_MS) - 1)]
        self._failures_in_a_row += 1
        self._next_check_ms = time.ticks_add(time.ticks_ms(), delay_ms)
        return delay_ms

    def check_steps(
        self, request: "Callable[..., Generator[None, None, HttpResponse]]" = http_request
    ) -> "Generator[None, None, RemoteConfig | None]":
        """Check the file, and return its settings when they differ from those in use, or None when they do not.
        Raises ConfigError for a file that does not parse, or when there is no address to ask, and HttpError for a
        status other than 200, or OSError or ValueError, as `miasma.http_client.http_request()` does, when the request
        fails. A failure leaves the settings and the ETag as they were."""
        if self.url is None:
            raise ConfigError("secrets.py has no UPDATE_URL with https, which says where the config file is")
        known_etag = self.etag if self.config is not None else None
        response = yield from get_if_changed(self.url, known_etag, MAX_CONFIG_BYTES, request)
        if response is None:
            return None
        config = parse_config(response.body)
        etag = response.header("etag")
        previous_etag = self.etag
        self.etag = etag
        if config == self.config:
            if etag != previous_etag:
                self.report(f"config: the file has a new ETag, {etag}, but the same settings")
            return None
        first = self.config is None
        self.config = config
        self.report(f"config: {'loaded' if first else 'new settings'}, ETag {etag}")
        return config
