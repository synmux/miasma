"""Tests for miasma.commands: commands from the MQTT commands topic, parsed as JSON and acted on."""

from assertions import expect_error

from miasma.commands import (
    CHECK_CONFIG,
    CHECK_UPDATE,
    MAX_COMMAND_BYTES,
    RESTART,
    CommandError,
    CommandHandler,
    parse_command,
)
from miasma.device_identity import DeviceIdentity
from miasma.mqtt import InboundMessage

TOPIC = "syn.horse/miasma/in/commands"


def message(payload: bytes, retained: bool = False) -> InboundMessage:
    return InboundMessage(TOPIC, payload, retained, 0, None)


def test_a_command_parses_whether_pretty_or_minified():
    for text in (
        b'{"action":"restart"}',
        b'{ "action": "restart" }',
        b'{\n  "action": "restart"\n}\n',
        b'\t{\r\n\t"action"\t:\t"restart"\r\n}',
    ):
        assert parse_command(text) == {"action": "restart"}, text


def test_extra_fields_stay_for_the_action_to_read():
    command = parse_command(b'{"action": "set", "brightness": 0.5, "note": "caf\\u00e9"}')
    assert command == {"action": "set", "brightness": 0.5, "note": "caf\u00e9"}


def test_a_payload_that_is_not_a_command_raises_and_says_why():
    cases = (
        (b"restart", "not JSON"),
        (b'{"action": "restart"', "not JSON"),
        (b"\xff\xfe", "UTF-8"),
        (b'["restart"]', "JSON object"),
        (b'"restart"', "JSON object"),
        (b"{}", "action"),
        (b'{"action": ""}', "action"),
        (b'{"action": 1}', "action"),
        (b'{"action": null}', "action"),
        # MicroPython's json reads this as {}.
        (b'{"action": }', '"action" has no value'),
        (b"", "not JSON"),
        (b'{"action": "restart", "device": ""}', "device"),
        (b'{"action": "restart", "device": 1}', "device"),
        (b'{"action": "restart", "device": null}', "device"),
        (b'{"action": "restart", "device": ["bench"]}', "device"),
        # MicroPython's json drops the key here, and a command meant for one Presto must never reach them all.
        (b'{"action": "restart", "device": }', '"device" has no value'),
        (b'{"action": "restart", "device"}', '"device" has no value'),
        (b'{"action": "restart", "\\u0064evice": }', '"\\u0064evice" has no value'),
        (b'{"action": "restart", "\\u0064evice": null}', "device"),
    )
    for payload, words in cases:
        error = expect_error(CommandError, lambda payload=payload: parse_command(payload))
        assert words in str(error), (payload, str(error))


def test_an_oversized_payload_is_refused_before_parsing():
    payload = b'{"action": "restart", "padding": "' + b"x" * MAX_COMMAND_BYTES + b'"}'
    error = expect_error(CommandError, lambda: parse_command(payload))
    assert "bytes" in str(error), str(error)


class Recorder:
    def __init__(self):
        self.commands = []

    def __call__(self, command: dict):
        self.commands.append(command)


def bench_presto() -> DeviceIdentity:
    """The Presto whose identifier is 0abb01, which the config file calls bench."""
    device = DeviceIdentity("4f1c2a7be90abb01", report=lambda line: None)
    device.apply_names({"0abb01": "bench", "0abb02": "mog"})
    return device


def handler_with(actions: dict, device: "DeviceIdentity | None" = None) -> "tuple[CommandHandler, list[str]]":
    messages = []
    device = bench_presto() if device is None else device
    return CommandHandler(actions, device, report=messages.append), messages


def test_a_known_action_runs_with_its_command_and_is_logged():
    restart = Recorder()
    handler, messages = handler_with({RESTART: restart})
    handler.handle(message(b'{"action": "restart", "reason": "testing"}'))
    assert restart.commands == [{"action": "restart", "reason": "testing"}]
    assert messages == ["commands: restart"], messages


def test_a_command_runs_on_the_presto_that_it_names_by_name_or_by_identifier():
    for named in (b"bench", b"0abb01"):
        restart = Recorder()
        handler, messages = handler_with({RESTART: restart})
        handler.handle(message(b'{"action": "restart", "device": "%s"}' % named))
        assert restart.commands == [{"action": "restart", "device": named.decode()}]
        assert messages == [f"commands: restart, for {named.decode()!r}"], messages
        assert (handler.handled, handler.ignored) == (1, 0)


def test_a_command_for_another_presto_is_logged_and_never_runs():
    for named in (b"mog", b"0abb02", b"Bench", b"nobody"):
        restart = Recorder()
        handler, messages = handler_with({RESTART: restart})
        handler.handle(message(b'{"action": "restart", "device": "%s"}' % named))
        assert restart.commands == [], named
        assert messages == [f"commands: ignored 'restart', which is for {named.decode()!r}, not bench (0abb01)"], (
            messages
        )
        assert (handler.handled, handler.ignored) == (0, 1)


def test_a_presto_that_the_config_file_has_not_named_yet_takes_commands_by_its_identifier_alone():
    restart = Recorder()
    handler, messages = handler_with({RESTART: restart}, DeviceIdentity("4f1c2a7be90abb01", report=lambda line: None))
    handler.handle(message(b'{"action": "restart", "device": "bench"}'))
    assert restart.commands == []
    assert messages == ["commands: ignored 'restart', which is for 'bench', not 0abb01"], messages
    handler.handle(message(b'{"action": "restart", "device": "0abb01"}'))
    assert len(restart.commands) == 1


def test_a_command_whose_device_has_no_value_reaches_no_presto():
    restart = Recorder()
    handler, messages = handler_with({RESTART: restart})
    handler.handle(message(b'{"action": "restart", "device": }'))
    assert restart.commands == []
    assert len(messages) == 1 and '"device" has no value' in messages[0], messages


def test_a_command_that_names_no_presto_is_for_every_one():
    for device in (bench_presto(), DeviceIdentity("4f1c2a7be9ffee99", report=lambda line: None)):
        restart = Recorder()
        handler, _ = handler_with({RESTART: restart}, device)
        handler.handle(message(b'{"action": "restart"}'))
        assert len(restart.commands) == 1


def test_a_retained_command_is_ignored_so_a_reconnect_never_replays_it():
    restart = Recorder()
    handler, messages = handler_with({RESTART: restart})
    handler.handle(message(b'{"action": "restart"}', retained=True))
    assert restart.commands == []
    assert len(messages) == 1 and "retained" in messages[0], messages


def test_an_unknown_action_is_logged_and_nothing_runs():
    restart = Recorder()
    handler, messages = handler_with({RESTART: restart})
    handler.handle(message(b'{"action": "explode"}'))
    assert restart.commands == []
    assert messages == ["commands: ignored the unknown action 'explode'"], messages


def test_a_message_that_is_not_a_command_is_logged_and_nothing_runs():
    restart = Recorder()
    handler, messages = handler_with({RESTART: restart})
    handler.handle(message(b"restart please"))
    assert restart.commands == []
    assert len(messages) == 1 and messages[0].startswith("commands: ignored a message that is not a command"), messages


def test_the_handler_counts_what_it_ran_and_what_it_ignored_for_the_engineering_screen():
    import time

    ran = []
    handler, _ = handler_with({RESTART: ran.append})
    assert (handler.handled, handler.ignored, handler.last_action, handler.last_action_ms) == (0, 0, None, None)
    handler.handle(message(b'{"action": "restart"}', retained=True))
    handler.handle(message(b"restart please"))
    handler.handle(message(b'{"action": "explode"}'))
    assert (handler.handled, handler.ignored) == (0, 3)
    handler.handle(message(b'{"action": "restart"}'))
    assert (handler.handled, handler.ignored) == (1, 3)
    assert handler.last_action == RESTART
    assert handler.last_action_ms == time.ticks_ms()


def test_the_action_names_are_the_words_in_the_readme():
    assert RESTART == "restart"
    assert CHECK_CONFIG == "check_config"
    assert CHECK_UPDATE == "check_update"


def test_each_check_runs_its_own_action_and_leaves_the_others_alone():
    for action in (CHECK_CONFIG, CHECK_UPDATE):
        recorders = {name: Recorder() for name in (RESTART, CHECK_CONFIG, CHECK_UPDATE)}
        handler, messages = handler_with(recorders)
        handler.handle(message(b'{ "action": "%s" }' % action.encode()))
        ran = {name: recorder.commands for name, recorder in recorders.items() if recorder.commands}
        assert ran == {action: [{"action": action}]}, ran
        assert messages == [f"commands: {action}"], messages
        assert handler.last_action == action


def test_a_retained_check_is_ignored_like_any_other_command():
    for action in (CHECK_CONFIG, CHECK_UPDATE):
        recorder = Recorder()
        handler, messages = handler_with({action: recorder})
        handler.handle(message(b'{"action": "%s"}' % action.encode(), retained=True))
        assert recorder.commands == []
        assert len(messages) == 1 and "retained" in messages[0], messages
