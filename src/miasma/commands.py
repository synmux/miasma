"""Commands from the MQTT commands topic: JSON objects that name an action, acted on from the loop.

A command is a JSON object with an `action` string, and any other fields that the action reads, pretty or minified:

    {"action": "restart"}

Every Presto hears every command, because they share the topic. `device` says which one a command is for, by its name in
the config file or by its identifier, as `miasma.device_identity` describes, and the others log it and do nothing:

    {"action": "restart", "device": "bench"}

A command without `device` is for every Presto, as all commands were before syn had two.

CommandHandler runs the action that the command names. `restart` restarts the Presto. `check_config` has the network
service check the config file at its next tick, instead of at the end of its interval, and `check_update` does the same
for the manifest of the newest release. Neither takes a setting or a release from the command itself.

The firmware's `json` module parses a command, in C. MicroPython's `json` is looser than the standard, and reads
`{"action": }` as `{}`, so `parse_command()` checks the action itself, and refuses anything that is not a JSON object
with a non-empty `action` string, a payload over MAX_COMMAND_BYTES, and bytes that are not UTF-8. `json` also reads
`{"action": "restart", "device": }` as a command without `device`, which would send one meant for a single Presto to
them all. So a command whose text mentions "device" must have a non-empty `device` string once it is parsed. A command
names an action that `CommandHandler` knows, or it is logged and ignored.

The handler ignores a retained command, which the broker keeps and sends again to every new session. A retained
`restart` would otherwise restart the Presto at every connection, for good. Every other command runs as it arrives.
syn chose on 2026-12-17 not to limit commands further, because the broker will become a private one.
"""

import json
import time

from micropython import const

from miasma.console import log

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

    from miasma.device_identity import DeviceIdentity
    from miasma.mqtt import InboundMessage

MAX_COMMAND_BYTES = const(4_096)
RESTART = "restart"
CHECK_CONFIG = "check_config"
CHECK_UPDATE = "check_update"


class CommandError(ValueError):
    """A message on the commands topic that is not a command."""


def parse_command(payload: bytes) -> dict:
    """The command in `payload`, as a dictionary with a non-empty `action` string, and a non-empty `device` string if it
    is for one Presto alone. Raises CommandError, saying why, for anything else."""
    if len(payload) > MAX_COMMAND_BYTES:
        raise CommandError(f"it is {len(payload)} bytes, over {MAX_COMMAND_BYTES}")
    try:
        text = payload.decode()
    except UnicodeError:
        raise CommandError("it is not UTF-8") from None
    try:
        command = json.loads(text)
    except ValueError as error:
        raise CommandError(f"it is not JSON: {error}") from None
    if not isinstance(command, dict):
        raise CommandError("it is not a JSON object")
    action = command.get("action")
    if not isinstance(action, str) or not action:
        raise CommandError("its action is missing, or not a string")
    if "device" in command or '"device"' in text:
        device = command.get("device")
        if not isinstance(device, str) or not device:
            raise CommandError("its device is empty, or not a string")
    return command


class CommandHandler:
    """Runs the action of each command that is for `device`, this Presto. `actions` maps each action's name to a
    function that takes the whole command."""

    def __init__(
        self,
        actions: "dict[str, Callable[[dict], object]]",
        device: "DeviceIdentity",
        report: "Callable[[str], object]" = log,
    ):
        self.actions = actions
        self.device = device
        self.report = report
        # For the engineering screen: how many commands ran and how many were ignored, and the last that ran, with
        # its `time.ticks_ms()` value.
        self.handled = 0
        self.ignored = 0
        self.last_action: "str | None" = None
        self.last_action_ms = None

    def handle(self, message: "InboundMessage"):
        """Act on one message from the commands topic, or log why not."""
        if message.retained:
            self.ignored += 1
            self.report(f"commands: ignored a retained command on {message.topic}, because the broker replays it")
            return
        try:
            command = parse_command(message.payload)
        except CommandError as error:
            self.ignored += 1
            self.report(f"commands: ignored a message that is not a command, because {error}")
            return
        name = command["action"]
        wanted = command.get("device")
        if wanted is not None and not self.device.answers_to(wanted):
            self.ignored += 1
            self.report(f"commands: ignored {name!r}, which is for {wanted!r}, not {self.device.label()}")
            return
        action = self.actions.get(name)
        if action is None:
            self.ignored += 1
            self.report(f"commands: ignored the unknown action {name!r}")
            return
        self.handled += 1
        self.last_action = name
        self.last_action_ms = time.ticks_ms()
        self.report(f"commands: {name}" if wanted is None else f"commands: {name}, for {wanted!r}")
        action(command)
