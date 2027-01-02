"""Tests for miasma.remote_config: the config file beside the releases, checked by ETag and parsed into settings."""

import json

from assertions import expect_error
from fake_clock import advance
from fake_http_server import FakeHttpServer
from fake_http_server import response as fake_response
from sample_config import (
    CONFIG_URL,
    PUBLISHED,
    PUBLISHED_WITH_AUTH,
    WITH_COMMANDS_ALLOWED,
    WITH_DEVICE_NAMES,
    WITH_HIGH_PRESSURE_BETTER,
    WITH_LOGS_OFF,
    WITH_TELEMETRY_EVERY_MINUTE,
    WITH_VERDICT_LIMITS,
    WITH_VERDICT_SWITCHES,
)

from miasma.connection import NetworkError, run_steps
from miasma.http_client import HttpError
from miasma.remote_config import (
    CHECK_INTERVAL_MS,
    DEFAULT_MQTT_SETTINGS,
    MAX_CONFIG_BYTES,
    MAX_TELEMETRY_INTERVAL_S,
    MIN_TELEMETRY_INTERVAL_S,
    RETRY_DELAYS_MS,
    ConfigError,
    ConfigPoller,
    MqttSettings,
    RemoteConfig,
    VerdictLimits,
    parse_config,
)


def published() -> dict:
    return json.loads(PUBLISHED)


def config_text(document: dict) -> str:
    return json.dumps(document)


def test_the_published_file_parses_into_mqtt_settings():
    settings = parse_config(PUBLISHED).mqtt
    assert settings.host == "test.mosquitto.org"
    assert settings.plaintext_port == 1883
    assert settings.tls_port == 8883
    assert settings.ca_url == "https://test.mosquitto.org/ssl/mosquitto.org.crt"
    assert settings.telemetry_topic == "syn.horse/miasma/out/telemetry"
    assert settings.logs_topic == "syn.horse/miasma/out/logs"
    assert settings.commands_topic == "syn.horse/miasma/in/commands"


def test_the_file_of_2026_12_18_names_a_broker_that_takes_tls_alone_and_wants_credentials():
    settings = parse_config(PUBLISHED_WITH_AUTH).mqtt
    assert settings.host == "i38ea2a1.aka.eu-central-1.emqxsl.com"
    assert settings.plaintext_port is None
    assert settings.tls_port == 8883
    assert settings.auth_required is True
    assert settings.ca_url == "https://assets.emqx.com/data/emqxsl-ca.crt"
    assert settings.commands_topic == "syn.horse/miasma/in/commands"


def test_without_an_auth_stanza_or_with_it_disabled_the_broker_needs_no_credentials():
    assert parse_config(PUBLISHED).mqtt.auth_required is False
    document = published()
    document["mqtt"]["auth"] = {"enabled": False}
    assert parse_config(config_text(document)).mqtt.auth_required is False


def test_without_a_logs_stanza_the_log_relay_stays_on():
    assert parse_config(PUBLISHED).relay_logs is True
    assert parse_config(PUBLISHED_WITH_AUTH).relay_logs is True
    assert RemoteConfig(parse_config(PUBLISHED).mqtt).relay_logs is True


def test_mqtt_logs_enabled_switches_the_log_relay_on_or_off():
    assert parse_config(WITH_LOGS_OFF).relay_logs is False
    assert parse_config(WITH_LOGS_OFF).mqtt.auth_required is True
    document = published()
    document["mqtt"]["logs"] = {"enabled": True}
    assert parse_config(config_text(document)).relay_logs is True
    document["mqtt"]["logs"] = {"enabled": False, "future": "ignored"}
    assert parse_config(config_text(document)).relay_logs is False


def test_without_an_allow_commands_key_commands_are_not_allowed():
    assert parse_config(PUBLISHED).allow_commands is False
    assert parse_config(PUBLISHED_WITH_AUTH).allow_commands is False
    assert RemoteConfig(parse_config(PUBLISHED).mqtt).allow_commands is False


def test_allow_commands_says_whether_commands_may_reach_miasma_on_any_broker():
    assert parse_config(WITH_COMMANDS_ALLOWED).allow_commands is True
    assert parse_config(WITH_COMMANDS_ALLOWED).mqtt == parse_config(PUBLISHED).mqtt
    document = published()
    document["allow_commands"] = False
    assert parse_config(config_text(document)).allow_commands is False


def test_allow_commands_must_be_true_or_false_or_the_file_fails():
    for bad_value in ("true", 1, 0, None, {}, [True], "yes"):
        document = published()
        document["allow_commands"] = bad_value
        error = expect_error(ConfigError, lambda document=document: parse_config(config_text(document)))
        assert str(error) == "allow_commands must be true or false", str(error)


def test_the_example_config_file_shows_allow_commands_at_its_default():
    # The tests run from the repository root, as `just test` does.
    with open("config/config.example.json") as example_file:
        example_text = example_file.read()
    assert json.loads(example_text)["allow_commands"] is False
    assert parse_config(example_text).allow_commands is False


def test_allow_commands_inside_mqtt_is_an_unknown_key_and_allows_nothing():
    document = published()
    document["mqtt"]["allow_commands"] = True
    assert parse_config(config_text(document)).allow_commands is False


def test_without_a_devices_key_no_presto_has_a_name():
    assert parse_config(PUBLISHED).device_names == {}
    assert parse_config(PUBLISHED_WITH_AUTH).device_names == {}
    assert RemoteConfig(parse_config(PUBLISHED).mqtt).device_names == {}


def test_devices_gives_each_presto_a_name():
    config = parse_config(WITH_DEVICE_NAMES)
    assert config.device_names == {"0abb01": "bench", "0abb02": "mog"}
    assert config.mqtt == parse_config(PUBLISHED_WITH_AUTH).mqtt
    document = published()
    document["devices"] = {}
    assert parse_config(config_text(document)).device_names == {}

    document["devices"] = {"0abb01": "b" * 32}
    assert parse_config(config_text(document)).device_names == {"0abb01": "b" * 32}


def test_a_bad_devices_key_fails_the_file_and_is_named_by_its_path():
    wrong_identifier = "must have the last 6 digits of a Presto's unique ID as its key, in lower case"
    cases = (
        ("bench", "devices must be a JSON object"),
        (None, "devices must be a JSON object"),
        (["0abb01"], "devices must be a JSON object"),
        ({"0abb01": ""}, "devices.0abb01 must be a string that is not empty"),
        ({"0abb01": None}, "devices.0abb01 must be a string that is not empty"),
        ({"0abb01": 7}, "devices.0abb01 must be a string that is not empty"),
        # An identifier that no Presto can have would otherwise leave its Presto without a name, and say nothing.
        ({"0ABB01": "bench"}, f"devices.0ABB01 {wrong_identifier}"),
        ({"4f1c2a7be90abb01": "bench"}, f"devices.4f1c2a7be90abb01 {wrong_identifier}"),
        ({"bench": "0abb01"}, f"devices.bench {wrong_identifier}"),
        # A command for that name would reach both.
        ({"0abb01": "bench", "0abb02": "bench"}, "devices gives two Prestos the name 'bench'"),
        ({"0abb01": "0abb02"}, "devices.0abb01 must not have the form of an identifier"),
        ({"0abb01": "b" * 33}, "devices.0abb01 must have at most 32 characters"),
    )
    for value, words in cases:
        document = published()
        document["devices"] = value
        error = expect_error(ConfigError, lambda document=document: parse_config(config_text(document)))
        assert str(error) == words, (value, str(error))


def test_the_example_config_file_names_two_prestos():
    with open("config/config.example.json") as example_file:
        names = parse_config(example_file.read()).device_names
    assert sorted(names.values()) == ["bench", "mog"], names


def test_without_a_telemetry_stanza_the_interval_is_left_to_the_default():
    assert parse_config(PUBLISHED).telemetry_interval_s is None
    assert parse_config(PUBLISHED_WITH_AUTH).telemetry_interval_s is None
    assert RemoteConfig(parse_config(PUBLISHED).mqtt).telemetry_interval_s is None


def test_mqtt_telemetry_interval_s_sets_the_seconds_between_messages():
    config = parse_config(WITH_TELEMETRY_EVERY_MINUTE)
    assert config.telemetry_interval_s == 60
    assert config.relay_logs is True
    assert config.mqtt.auth_required is True
    for seconds in (MIN_TELEMETRY_INTERVAL_S, 30, 3_599, MAX_TELEMETRY_INTERVAL_S):
        document = published()
        document["mqtt"]["telemetry"] = {"interval_s": seconds, "future": "ignored"}
        assert parse_config(config_text(document)).telemetry_interval_s == seconds


def test_the_telemetry_interval_runs_from_10_s_to_an_hour():
    assert (MIN_TELEMETRY_INTERVAL_S, MAX_TELEMETRY_INTERVAL_S) == (10, 3_600)


def test_either_port_may_be_null_but_not_both():
    document = published()
    document["mqtt"]["ports"]["tcp"]["tls"] = None
    settings = parse_config(config_text(document)).mqtt
    assert settings.tls_port is None
    assert settings.plaintext_port == 1883
    document["mqtt"]["ports"]["tcp"]["plaintext"] = None
    error = expect_error(ConfigError, lambda: parse_config(config_text(document)))
    assert "mqtt.ports.tcp" in str(error), str(error)


def test_credentials_need_a_tls_port_because_miasma_never_sends_them_without_tls():
    document = json.loads(PUBLISHED_WITH_AUTH)
    document["mqtt"]["ports"]["tcp"] = {"plaintext": 1883, "tls": None}
    error = expect_error(ConfigError, lambda: parse_config(config_text(document)))
    assert "mqtt.auth.enabled" in str(error), str(error)


def test_the_built_in_settings_are_the_file_of_2026_12_17_for_test_mosquitto_org():
    assert parse_config(PUBLISHED).mqtt == DEFAULT_MQTT_SETTINGS
    assert DEFAULT_MQTT_SETTINGS.host == "test.mosquitto.org"
    assert DEFAULT_MQTT_SETTINGS.auth_required is False


def test_minified_and_pretty_text_and_bytes_parse_the_same():
    minified = config_text(published())
    assert "\n" not in minified
    assert parse_config(minified) == parse_config(PUBLISHED)
    assert parse_config(PUBLISHED.encode()) == parse_config(PUBLISHED)
    assert parse_config(PUBLISHED.replace("  ", "\t").replace("\n", "\r\n")) == parse_config(PUBLISHED)


def test_the_websocket_ports_and_unknown_keys_are_not_needed():
    document = published()
    del document["mqtt"]["ports"]["ws"]
    document["mqtt"]["future"] = {"anything": [1, 2, 3]}
    document["display"] = {"brightness": 0.5}
    assert parse_config(config_text(document)) == parse_config(PUBLISHED)


def test_a_file_newer_or_older_than_the_release_still_applies():
    """The config file changes without a release, so each release meets files from before it and after it."""
    with open("config/config.example.json") as example_file:
        example = json.load(example_file)
    config = parse_config(config_text(example))
    newer = json.loads(config_text(example))
    mqtt = newer["mqtt"]
    topic = mqtt["topic"]
    sections = [newer, mqtt, mqtt["ports"]["tcp"], topic["subtopics"], newer["verdicts"]]
    sections.extend(mqtt[key] for key in ("auth", "logs", "ports", "telemetry", "topic"))
    sections.extend(topic["subtopics"].values())
    sections.extend(newer["verdicts"].values())
    for section in sections:
        section["from_a_later_release"] = {"anything": [1, 2, 3]}
    assert parse_config(config_text(newer)) == config
    older = json.loads(config_text(example))
    for key in ("allow_commands", "devices", "verdicts"):
        del older[key]
    for key in ("auth", "ca", "logs", "telemetry"):
        del older["mqtt"][key]
    assert parse_config(config_text(older)).mqtt.host == config.mqtt.host


def test_without_a_ca_url_the_broker_is_verified_against_the_web_roots():
    document = published()
    del document["mqtt"]["ca"]
    assert parse_config(config_text(document)).mqtt.ca_url is None


def check_rejected(change, expected_path: str):
    document = published()
    change(document)
    error = expect_error(ConfigError, lambda: parse_config(config_text(document)))
    assert expected_path in str(error), (expected_path, str(error))


def test_every_setting_is_checked_and_a_bad_one_is_named_by_its_path():
    mqtt = "mqtt"
    check_rejected(lambda document: document.pop(mqtt), "mqtt")
    check_rejected(lambda document: document[mqtt].pop("host"), "mqtt.host")
    check_rejected(lambda document: document[mqtt].update(host=""), "mqtt.host")
    check_rejected(lambda document: document[mqtt].update(host="mqtt://test.mosquitto.org"), "mqtt.host")
    check_rejected(lambda document: document[mqtt].update(host=42), "mqtt.host")
    check_rejected(lambda document: document[mqtt]["ports"]["tcp"].pop("tls"), "mqtt.ports.tcp.tls")
    check_rejected(lambda document: document[mqtt]["ports"]["tcp"].update(tls="8883"), "mqtt.ports.tcp.tls")
    check_rejected(lambda document: document[mqtt]["ports"]["tcp"].update(tls=True), "mqtt.ports.tcp.tls")
    check_rejected(lambda document: document[mqtt]["ports"]["tcp"].update(tls=8883.5), "mqtt.ports.tcp.tls")
    check_rejected(lambda document: document[mqtt]["ports"]["tcp"].update(plaintext=0), "mqtt.ports.tcp.plaintext")
    check_rejected(lambda document: document[mqtt]["ports"]["tcp"].update(plaintext=65_536), "mqtt.ports.tcp.plaintext")
    check_rejected(lambda document: document[mqtt]["ports"].pop("tcp"), "mqtt.ports.tcp")
    check_rejected(lambda document: document[mqtt]["ports"]["tcp"].pop("plaintext"), "mqtt.ports.tcp.plaintext")
    check_rejected(lambda document: document[mqtt].update(auth=True), "mqtt.auth")
    check_rejected(lambda document: document[mqtt].update(auth={}), "mqtt.auth.enabled")
    check_rejected(lambda document: document[mqtt].update(auth={"enabled": 1}), "mqtt.auth.enabled")
    check_rejected(lambda document: document[mqtt].update(auth={"enabled": "true"}), "mqtt.auth.enabled")
    check_rejected(lambda document: document[mqtt].update(auth={"enabled": None}), "mqtt.auth.enabled")
    check_rejected(lambda document: document[mqtt].update(logs=True), "mqtt.logs must be a JSON object")
    check_rejected(lambda document: document[mqtt].update(logs=None), "mqtt.logs must be a JSON object")
    check_rejected(lambda document: document[mqtt].update(logs=["enabled"]), "mqtt.logs must be a JSON object")
    check_rejected(lambda document: document[mqtt].update(logs={}), "mqtt.logs.enabled is missing")
    check_rejected(
        lambda document: document[mqtt].update(logs={"enabled": 1}), "mqtt.logs.enabled must be true or false"
    )
    check_rejected(
        lambda document: document[mqtt].update(logs={"enabled": 0}), "mqtt.logs.enabled must be true or false"
    )
    check_rejected(
        lambda document: document[mqtt].update(logs={"enabled": "false"}), "mqtt.logs.enabled must be true or false"
    )
    check_rejected(
        lambda document: document[mqtt].update(logs={"enabled": None}), "mqtt.logs.enabled must be true or false"
    )
    interval_path = "mqtt.telemetry.interval_s"
    interval_words = "mqtt.telemetry.interval_s must be a whole number from 10 to 3600"
    check_rejected(lambda document: document[mqtt].update(telemetry=True), "mqtt.telemetry must be a JSON object")
    check_rejected(lambda document: document[mqtt].update(telemetry=None), "mqtt.telemetry must be a JSON object")
    check_rejected(lambda document: document[mqtt].update(telemetry=[30]), "mqtt.telemetry must be a JSON object")
    check_rejected(lambda document: document[mqtt].update(telemetry={}), interval_path + " is missing")
    check_rejected(lambda document: document[mqtt].update(telemetry={"seconds": 30}), interval_path + " is missing")
    for bad_interval in (9, 3_601, 0, -30, 30_000, True, False, 30.5, 30.0, "30", None, [30], {"s": 30}):
        check_rejected(
            lambda document, bad_interval=bad_interval: document[mqtt].update(telemetry={"interval_s": bad_interval}),
            interval_words,
        )
    check_rejected(lambda document: document[mqtt].update(ca="http://example.org/ca.crt"), "mqtt.ca")
    check_rejected(lambda document: document[mqtt].update(ca=7), "mqtt.ca")
    check_rejected(lambda document: document[mqtt]["topic"].update(toplevel="syn.horse/#"), "mqtt.topic.toplevel")
    check_rejected(lambda document: document[mqtt]["topic"].update(toplevel="/syn.horse/"), "mqtt.topic.toplevel")
    check_rejected(lambda document: document[mqtt]["topic"].update(toplevel=""), "mqtt.topic.toplevel")
    subtopics = "subtopics"
    check_rejected(
        lambda document: document[mqtt]["topic"][subtopics]["out"].update(telemetry="a+b"),
        "mqtt.topic.subtopics.out.telemetry",
    )
    check_rejected(
        lambda document: document[mqtt]["topic"][subtopics]["out"].pop("logs"), "mqtt.topic.subtopics.out.logs"
    )
    check_rejected(
        lambda document: document[mqtt]["topic"][subtopics]["in"].update(commands=["commands"]),
        "mqtt.topic.subtopics.in.commands",
    )


def test_text_that_is_not_a_json_object_raises_config_error():
    for text in ("", "mqtt: {}", "[1, 2, 3]", '"text"', '{"mqtt": ', b"\xff\xfe"):
        expect_error(ConfigError, lambda text=text: parse_config(text))


def test_a_key_left_without_a_value_fails_the_file():
    """MicroPython's json drops the key instead of raising, and a file that lost a Presto's name that way, or its
    verdicts, would apply without them."""
    text = config_text(published())
    assert text.endswith("}}"), text[-10:]
    for ending, key in (
        (', "host": }}', "host"),
        ('}, "devices": }', "devices"),
        ('}, "devices": {"0abb01": "bench", "0abb02": }}', "0abb02"),
        ('}, "verdicts": }', "verdicts"),
        ('}, "allow_commands"}', "allow_commands"),
    ):
        error = expect_error(ConfigError, lambda ending=ending: parse_config(text[:-2] + ending))
        assert f'"{key}" has no value' in str(error), str(error)


def test_settings_compare_by_value():
    first = parse_config(PUBLISHED).mqtt
    second = parse_config(PUBLISHED).mqtt
    assert first == second
    # MicroPython does not derive != from ==, so MqttSettings defines both.
    assert (first != second) is False
    document = published()
    document["mqtt"]["ports"]["tcp"]["tls"] = 8884
    assert parse_config(config_text(document)).mqtt != first
    document = published()
    document["mqtt"]["auth"] = {"enabled": True}
    assert parse_config(config_text(document)).mqtt != first
    assert first != "not settings"
    assert isinstance(first, MqttSettings)


def test_configs_that_differ_only_in_the_relay_setting_are_not_equal():
    # ConfigPoller.check_steps() drops a config that equals the one in use, so a setting left out of __eq__ would
    # never apply when it alone changed.
    on = parse_config(PUBLISHED)
    off = RemoteConfig(on.mqtt, relay_logs=False)
    assert on.mqtt == off.mqtt
    assert on != off and off != on
    assert (on == off) is False
    assert on == parse_config(PUBLISHED)
    assert (on != parse_config(PUBLISHED)) is False
    assert parse_config(WITH_LOGS_OFF) != parse_config(PUBLISHED_WITH_AUTH)
    assert on != "not a config"


def test_configs_that_differ_only_in_allow_commands_are_not_equal():
    refused = parse_config(PUBLISHED)
    allowed = parse_config(WITH_COMMANDS_ALLOWED)
    assert refused.mqtt == allowed.mqtt
    assert refused != allowed and allowed != refused
    assert (refused == allowed) is False
    assert allowed == RemoteConfig(refused.mqtt, allow_commands=True)


def test_configs_that_differ_only_in_the_device_names_are_not_equal():
    unnamed = parse_config(PUBLISHED_WITH_AUTH)
    named = parse_config(WITH_DEVICE_NAMES)
    assert unnamed.mqtt == named.mqtt
    assert unnamed != named and named != unnamed
    assert named == RemoteConfig(unnamed.mqtt, device_names={"0abb02": "mog", "0abb01": "bench"})
    assert named != RemoteConfig(unnamed.mqtt, device_names={"0abb02": "mog", "0abb01": "testbed"})


def test_configs_that_differ_only_in_the_telemetry_interval_are_not_equal():
    default = parse_config(PUBLISHED)
    minute = RemoteConfig(default.mqtt, telemetry_interval_s=60)
    assert default.mqtt == minute.mqtt
    assert default != minute and minute != default
    assert (default == minute) is False
    assert minute == RemoteConfig(default.mqtt, telemetry_interval_s=60)
    assert minute != RemoteConfig(default.mqtt, telemetry_interval_s=120)
    assert minute != RemoteConfig(default.mqtt, relay_logs=False, telemetry_interval_s=60)
    assert parse_config(WITH_TELEMETRY_EVERY_MINUTE) != parse_config(PUBLISHED_WITH_AUTH)


VERDICT_READINGS = ("co2_ppm", "pm2_5_ug_per_m3", "gas_kohm", "light_kelvin", "humidity_percent", "pressure_hpa")
SAMPLE_HUMIDITY = ((40, 60), (30, 65), (25, 75), (20, 85))


def test_without_a_verdicts_stanza_every_limit_is_left_to_the_defaults():
    for text in (PUBLISHED, PUBLISHED_WITH_AUTH, WITH_LOGS_OFF, WITH_TELEMETRY_EVERY_MINUTE):
        limits = parse_config(text).verdict_limits
        assert limits == VerdictLimits()
        assert all(getattr(limits, reading) is None for reading in VERDICT_READINGS)
    assert RemoteConfig(parse_config(PUBLISHED).mqtt).verdict_limits == VerdictLimits()


def test_verdicts_gives_the_boundaries_between_the_levels_in_level_order():
    config = parse_config(WITH_VERDICT_LIMITS)
    assert config.verdict_limits.co2_ppm == (700, 900, 1200, 1800)
    assert config.verdict_limits.pm2_5_ug_per_m3 == (10, 20, 40, 60)
    assert config.verdict_limits.light_kelvin == (2700, 3500, 4500, 5500)
    assert config.verdict_limits.gas_kohm == (50, 30, 15, 8)
    assert config.verdict_limits.humidity_percent == SAMPLE_HUMIDITY
    assert config.verdict_limits.pressure_hpa == (1000, 1010, 1020, 1030)
    assert config.relay_logs is True and config.telemetry_interval_s is None
    assert config.mqtt.auth_required is True


def test_each_reading_may_be_left_out_alone():
    for left_out in VERDICT_READINGS:
        document = json.loads(WITH_VERDICT_LIMITS)
        del document["verdicts"][left_out]
        limits = parse_config(config_text(document)).verdict_limits
        assert getattr(limits, left_out) is None, left_out
        for kept in VERDICT_READINGS:
            if kept != left_out:
                assert getattr(limits, kept) is not None, (left_out, kept)
    document = json.loads(WITH_VERDICT_LIMITS)
    document["verdicts"] = {"gas_kohm": document["verdicts"]["gas_kohm"]}
    limits = parse_config(config_text(document)).verdict_limits
    assert limits == VerdictLimits(gas_kohm=(50, 30, 15, 8))
    document["verdicts"] = {}
    assert parse_config(config_text(document)).verdict_limits == VerdictLimits()


def test_boundaries_may_have_a_fraction_and_unknown_keys_are_ignored():
    document = published()
    document["verdicts"] = {
        "co2_ppm": {"fresh": 799.5, "fair": 1000, "stale": 1500.25, "poor": 2000, "future": "ignored"},
        "future": {"anything": [1, 2, 3]},
    }
    limits = parse_config(config_text(document)).verdict_limits
    assert limits.co2_ppm == (799.5, 1000, 1500.25, 2000)
    document["verdicts"] = {"gas_kohm": {"fresh": 50.5, "fair": 30, "stale": 15, "poor": 7.5}}
    assert parse_config(config_text(document)).verdict_limits.gas_kohm == (50.5, 30, 15, 7.5)


def test_the_boundaries_are_read_whatever_order_the_file_lists_the_levels_in():
    document = published()
    document["verdicts"] = {"co2_ppm": {"poor": 4, "stale": 3, "fair": 2, "fresh": 1}}
    assert parse_config(config_text(document)).verdict_limits.co2_ppm == (1, 2, 3, 4)


def check_verdicts_rejected(change, expected_words: str):
    document = json.loads(WITH_VERDICT_LIMITS)
    change(document["verdicts"])
    error = expect_error(ConfigError, lambda: parse_config(config_text(document)))
    assert expected_words in str(error), (expected_words, str(error))


def test_every_verdicts_setting_is_checked_and_a_bad_one_is_named_by_its_path():
    for bad_stanza in (True, False, None, 7, "co2_ppm", [1, 2, 3, 4]):
        document = published()
        document["verdicts"] = bad_stanza
        error = expect_error(ConfigError, lambda document=document: parse_config(config_text(document)))
        assert "verdicts must be a JSON object" in str(error), str(error)
    for key in VERDICT_READINGS:
        path = "verdicts." + key
        for bad_reading in (True, None, 7, "800", [800, 1000, 1500, 2000]):
            check_verdicts_rejected(
                lambda verdicts, key=key, bad_reading=bad_reading: verdicts.update({key: bad_reading}),
                path + " must be a JSON object",
            )
        check_verdicts_rejected(lambda verdicts, key=key: verdicts.update({key: {}}), path + ".fresh is missing")
        for level in ("fresh", "fair", "stale", "poor"):
            check_verdicts_rejected(
                lambda verdicts, key=key, level=level: verdicts[key].pop(level), f"{path}.{level} is missing"
            )
            if key == "humidity_percent":  # whose boundaries are ranges, checked in the next test
                continue
            for bad_boundary in (True, False, None, 0, -1, -0.5, "1000", [1000], {"ppm": 1000}):
                check_verdicts_rejected(
                    lambda verdicts, key=key, level=level, bad_boundary=bad_boundary: verdicts[key].update(
                        {level: bad_boundary}
                    ),
                    f"{path}.{level} must be a number above 0",
                )


def test_every_humidity_range_is_checked_and_a_bad_one_is_named_by_its_path():
    bad_ranges = (True, None, 0, 60, "40-60", [], [40], [40, 50, 60], {"low": 40, "high": 60})
    bad_ends = ([-1, 60], [40, 100.5], [None, 60], [40, True], ["40", 60], [60, 40], [50, 50])
    for level in ("fresh", "fair", "stale", "poor"):
        for bad_range in bad_ranges + bad_ends:
            check_verdicts_rejected(
                lambda verdicts, level=level, bad_range=bad_range: verdicts["humidity_percent"].update(
                    {level: bad_range}
                ),
                f"verdicts.humidity_percent.{level} must be the lowest and the highest percentage, from 0 to 100",
            )


def humidity_stanza(ranges: "tuple[list[int], ...]") -> dict:
    return {"humidity_percent": dict(zip(("fresh", "fair", "stale", "poor"), ranges))}


def test_each_humidity_range_must_reach_past_the_better_one():
    for ranges in (
        ([40, 60], [40, 60], [25, 75], [20, 85]),
        ([40, 60], [45, 65], [25, 75], [20, 85]),
        ([40, 60], [30, 55], [25, 75], [20, 85]),
        ([40, 60], [30, 65], [25, 75], [25, 75]),
        ([20, 85], [25, 75], [30, 65], [40, 60]),
    ):
        check_verdicts_rejected(
            lambda verdicts, ranges=ranges: verdicts.update(humidity_stanza(ranges)),
            "verdicts.humidity_percent must widen from fresh to poor",
        )


def test_a_humidity_range_may_widen_on_one_side_alone():
    # A file that judges only damp air leaves the dry side open at 0, and one that judges only dry air stops at 100.
    document = published()
    for ranges in (([0, 60], [0, 65], [0, 75], [0, 85.5]), ([40, 100], [30, 100], [25, 100], [20, 100])):
        document["verdicts"] = humidity_stanza(ranges)
        limits = parse_config(config_text(document)).verdict_limits
        assert limits.humidity_percent == tuple(tuple(ends) for ends in ranges)


def test_a_boundary_of_the_wrong_name_leaves_the_right_one_missing():
    check_verdicts_rejected(lambda verdicts: verdicts["co2_ppm"].update(foul=3000, poor=None), "verdicts.co2_ppm.poor")
    document = json.loads(WITH_VERDICT_LIMITS)
    document["verdicts"]["co2_ppm"]["Fair"] = document["verdicts"]["co2_ppm"].pop("fair")
    error = expect_error(ConfigError, lambda: parse_config(config_text(document)))
    assert "verdicts.co2_ppm.fair is missing" in str(error), str(error)


def test_a_boundary_that_is_not_a_finite_number_is_rejected():
    # json.dumps() writes infinity as `inf`, which is not JSON, so the text carries the literal that a file could.
    text = config_text(json.loads(WITH_VERDICT_LIMITS))
    assert '"poor": 1800' in text
    for literal in ("1e999", "-1e999", "1E999"):
        error = expect_error(
            ConfigError, lambda literal=literal: parse_config(text.replace('"poor": 1800', f'"poor": {literal}', 1))
        )
        assert "verdicts.co2_ppm.poor must be a number above 0" in str(error), str(error)
    for literal in ("NaN", "Infinity", "inf"):
        expect_error(ConfigError, lambda literal=literal: parse_config(text.replace("1800", literal, 1)))


def test_the_boundaries_of_a_rising_reading_must_rise_from_fresh_to_poor():
    for key in ("co2_ppm", "pm2_5_ug_per_m3", "light_kelvin", "pressure_hpa"):
        for fresh, fair, stale, poor in (
            (5, 5, 7, 9),
            (5, 6, 6, 9),
            (5, 6, 7, 7),
            (9, 7, 6, 5),
            (5, 7, 6, 9),
            (1, 9, 7, 8),
        ):
            check_verdicts_rejected(
                lambda verdicts, key=key, boundaries=(fresh, fair, stale, poor): verdicts.update(
                    {key: dict(zip(("fresh", "fair", "stale", "poor"), boundaries))}
                ),
                f"verdicts.{key} must rise from fresh to poor",
            )
    document = published()
    document["verdicts"] = {"co2_ppm": {"fresh": 1, "fair": 2, "stale": 3, "poor": 3.5}}
    assert parse_config(config_text(document)).verdict_limits.co2_ppm == (1, 2, 3, 3.5)


def test_the_boundaries_of_the_gas_resistance_must_fall_from_fresh_to_poor():
    for boundaries in (
        (50, 50, 15, 8),
        (50, 30, 30, 8),
        (50, 30, 15, 15),
        (8, 15, 30, 50),
        (50, 15, 30, 8),
        (1, 9, 7, 8),
    ):
        check_verdicts_rejected(
            lambda verdicts, boundaries=boundaries: verdicts.update({"gas_kohm": section(boundaries)}),
            "verdicts.gas_kohm must fall from fresh to poor while higher_is_better is true",
        )
    document = published()
    document["verdicts"] = {"gas_kohm": section((50, 30, 15, 7.5))}
    assert parse_config(config_text(document)).verdict_limits.gas_kohm == (50, 30, 15, 7.5)
    document["verdicts"] = {"gas_kohm": section((1, 2, 3, 4))}
    error = expect_error(ConfigError, lambda: parse_config(config_text(document)))
    assert "verdicts.gas_kohm must fall from fresh to poor" in str(error), str(error)


ONE_WAY_READINGS = ("co2_ppm", "pm2_5_ug_per_m3", "gas_kohm", "light_kelvin", "pressure_hpa")


def section(boundaries: tuple, higher_is_better: "bool | None" = None) -> dict:
    """One reading's object in `verdicts`, with `higher_is_better` unless it is None."""
    levels: dict = dict(zip(("fresh", "fair", "stale", "poor"), boundaries))
    if higher_is_better is not None:
        levels["higher_is_better"] = higher_is_better
    return levels


def test_higher_is_better_turns_any_reading_with_one_boundary_a_level_either_way():
    for key in ONE_WAY_READINGS:
        for higher_is_better, right, wrong, direction, word in (
            (True, (40, 30, 20, 10), (10, 20, 30, 40), "fall", "true"),
            (False, (10, 20, 30, 40), (40, 30, 20, 10), "rise", "false"),
        ):
            document = published()
            document["verdicts"] = {key: section(right, higher_is_better)}
            assert getattr(parse_config(config_text(document)).verdict_limits, key) == right, (key, higher_is_better)
            check_verdicts_rejected(
                lambda verdicts, key=key, wrong=wrong, higher_is_better=higher_is_better: verdicts.update(
                    {key: section(wrong, higher_is_better)}
                ),
                f"verdicts.{key} must {direction} from fresh to poor while higher_is_better is {word}",
            )


def test_a_file_can_turn_the_pressure_round_alone():
    usual, turned = parse_config(WITH_VERDICT_LIMITS), parse_config(WITH_HIGH_PRESSURE_BETTER)
    assert turned.verdict_limits.pressure_hpa == (1020, 1010, 1000, 990)
    assert usual != turned and usual.mqtt == turned.mqtt
    for reading in VERDICT_READINGS:
        if reading != "pressure_hpa":
            assert getattr(usual.verdict_limits, reading) == getattr(turned.verdict_limits, reading), reading


def test_without_higher_is_better_only_the_gas_resistance_is_better_when_higher():
    for key in ONE_WAY_READINGS:
        document = published()
        falling, rising = (40, 30, 20, 10), (10, 20, 30, 40)
        right, wrong = (falling, rising) if key == "gas_kohm" else (rising, falling)
        document["verdicts"] = {key: section(right)}
        assert getattr(parse_config(config_text(document)).verdict_limits, key) == right, key
        document["verdicts"] = {key: section(wrong)}
        expect_error(ConfigError, lambda document=document: parse_config(config_text(document)))


def test_higher_is_better_must_be_true_or_false():
    for bad in (1, 0, "true", None, [], {}):
        check_verdicts_rejected(
            lambda verdicts, bad=bad: verdicts["pressure_hpa"].update({"higher_is_better": bad}),
            "verdicts.pressure_hpa.higher_is_better must be true or false",
        )


def test_the_humidity_takes_no_higher_is_better():
    for value in (True, False):
        check_verdicts_rejected(
            lambda verdicts, value=value: verdicts["humidity_percent"].update({"higher_is_better": value}),
            "verdicts.humidity_percent takes no higher_is_better, because each level has a lowest and a highest value",
        )


def test_verdict_says_whether_each_reading_may_decide_and_is_kept_only_where_the_file_gives_it():
    assert parse_config(PUBLISHED).verdict_limits.decides == {}
    assert parse_config(WITH_VERDICT_LIMITS).verdict_limits.decides == {}
    switched = parse_config(WITH_VERDICT_SWITCHES).verdict_limits
    assert switched.decides == {"co2_ppm": True, "gas_kohm": False, "pressure_hpa": True}
    assert switched.gas_kohm == (50, 30, 15, 8), "a reading that is switched off keeps its boundaries"
    for key in VERDICT_READINGS:
        for value in (True, False):
            document = json.loads(WITH_VERDICT_LIMITS)
            document["verdicts"][key]["verdict"] = value
            assert parse_config(config_text(document)).verdict_limits.decides == {key: value}, (key, value)


def test_verdict_must_be_true_or_false():
    for key in VERDICT_READINGS:
        for bad in (1, 0, "false", None, [], {}):
            check_verdicts_rejected(
                lambda verdicts, key=key, bad=bad: verdicts[key].update({"verdict": bad}),
                f"verdicts.{key}.verdict must be true or false",
            )


def test_a_reading_with_a_verdict_still_needs_its_boundaries():
    # An older release refuses a whole file with a reading that lacks them, so no release may take one.
    for key in VERDICT_READINGS:
        check_verdicts_rejected(
            lambda verdicts, key=key: verdicts.update({key: {"verdict": False}}), f"verdicts.{key}.fresh is missing"
        )


def test_configs_that_differ_only_in_what_may_decide_are_not_equal():
    usual, switched = parse_config(WITH_VERDICT_LIMITS), parse_config(WITH_VERDICT_SWITCHES)
    assert usual != switched and switched != usual and usual.mqtt == switched.mqtt
    assert switched == parse_config(WITH_VERDICT_SWITCHES)
    assert VerdictLimits(decides={"gas_kohm": False}) != VerdictLimits(decides={"gas_kohm": True})


def test_a_boundary_so_large_that_it_overflows_a_float_still_leaves_the_file_parsing():
    # MicroPython's integers have no limit, and a float converts to inf. Whatever a file holds, the pages must still
    # draw, so reading_verdicts() is checked on it in tests/test_verdicts.py. Here the file parses or raises
    # ConfigError, and nothing else.
    document = published()
    huge = "9" * 400
    text = (
        config_text(document)[:-1]
        + ', "verdicts": {"co2_ppm": {"fresh": 1, "fair": 2, "stale": 3, "poor": '
        + huge
        + "}}}"
    )
    try:
        config = parse_config(text)
    except ConfigError:
        return
    assert config.verdict_limits.co2_ppm is not None


def test_configs_that_differ_only_in_the_verdict_limits_are_not_equal():
    default = parse_config(PUBLISHED)
    stricter = RemoteConfig(default.mqtt, verdict_limits=VerdictLimits(co2_ppm=(700, 900, 1200, 1800)))
    assert default.mqtt == stricter.mqtt
    assert default != stricter and stricter != default
    assert (default == stricter) is False
    assert stricter == RemoteConfig(default.mqtt, verdict_limits=VerdictLimits(co2_ppm=(700, 900, 1200, 1800)))
    assert stricter != RemoteConfig(default.mqtt, verdict_limits=VerdictLimits(co2_ppm=(700, 900, 1200, 1801)))
    assert stricter != RemoteConfig(default.mqtt, verdict_limits=VerdictLimits(pm2_5_ug_per_m3=(700, 900, 1200, 1800)))
    assert stricter != RemoteConfig(default.mqtt, verdict_limits=VerdictLimits(light_kelvin=(700, 900, 1200, 1800)))
    assert stricter != RemoteConfig(default.mqtt, verdict_limits=VerdictLimits(gas_kohm=(1800, 1200, 900, 700)))
    gassy = RemoteConfig(default.mqtt, verdict_limits=VerdictLimits(gas_kohm=(50, 30, 15, 8)))
    assert default != gassy and gassy != default and (default == gassy) is False
    assert gassy != RemoteConfig(default.mqtt, verdict_limits=VerdictLimits(gas_kohm=(50, 30, 15, 7.5)))
    for limits in (VerdictLimits(humidity_percent=SAMPLE_HUMIDITY), VerdictLimits(pressure_hpa=(4, 3, 2, 1))):
        assert RemoteConfig(default.mqtt, verdict_limits=limits) != default
    assert parse_config(WITH_VERDICT_LIMITS) != parse_config(PUBLISHED_WITH_AUTH)
    assert parse_config(WITH_VERDICT_LIMITS) == parse_config(WITH_VERDICT_LIMITS)
    assert (parse_config(WITH_VERDICT_LIMITS) != parse_config(WITH_VERDICT_LIMITS)) is False


def test_verdict_limits_compare_by_value():
    first = VerdictLimits(co2_ppm=(1, 2, 3, 4))
    assert first == VerdictLimits(co2_ppm=(1, 2, 3, 4))
    assert (first != VerdictLimits(co2_ppm=(1, 2, 3, 4))) is False
    assert first != VerdictLimits() and VerdictLimits() != first
    assert first != "not limits"


def response(status: int = 200, etag: "str | None" = '"one"', body: "str | bytes" = PUBLISHED):
    return fake_response(status, etag, body)


def quiet(line: str):
    pass


def check(poller: ConfigPoller, server: FakeHttpServer):
    return run_steps(poller.check_steps(server), limit=100)


def changed_document_text() -> str:
    document = published()
    document["mqtt"]["host"] = "broker.example.org"
    return config_text(document)


def test_the_first_check_gets_the_file_without_a_head():
    poller = ConfigPoller(CONFIG_URL, report=quiet)
    server = FakeHttpServer(("GET", response()))
    config = check(poller, server)
    assert config is not None
    assert config.mqtt.host == "test.mosquitto.org"
    assert poller.config is config
    assert poller.etag == '"one"'
    assert server.requests == [("GET", CONFIG_URL, MAX_CONFIG_BYTES)]


def test_a_head_with_the_same_etag_ends_the_check():
    poller = ConfigPoller(CONFIG_URL, report=quiet)
    check(poller, FakeHttpServer(("GET", response())))
    server = FakeHttpServer(("HEAD", response(body=b"")))
    assert check(poller, server) is None
    assert [request[0] for request in server.requests] == ["HEAD"]


def test_a_new_etag_fetches_the_file_and_returns_the_new_settings():
    poller = ConfigPoller(CONFIG_URL, report=quiet)
    check(poller, FakeHttpServer(("GET", response())))
    server = FakeHttpServer(
        ("HEAD", response(etag='"two"', body=b"")), ("GET", response(etag='"two"', body=changed_document_text()))
    )
    config = check(poller, server)
    assert config is not None and config.mqtt.host == "broker.example.org"
    assert poller.etag == '"two"'


def test_a_new_etag_with_the_same_settings_changes_nothing_but_the_etag():
    poller = ConfigPoller(CONFIG_URL, report=quiet)
    first = check(poller, FakeHttpServer(("GET", response())))
    reformatted = config_text(published())
    server = FakeHttpServer(
        ("HEAD", response(etag='"two"', body=b"")), ("GET", response(etag='"two"', body=reformatted))
    )
    assert check(poller, server) is None
    assert poller.config is first
    assert poller.etag == '"two"'


def test_a_check_that_changes_only_the_relay_setting_returns_the_new_config():
    poller = ConfigPoller(CONFIG_URL, report=quiet)
    first = check(poller, FakeHttpServer(("GET", response())))
    assert first is not None and first.relay_logs is True
    document = published()
    document["mqtt"]["logs"] = {"enabled": False}
    server = FakeHttpServer(
        ("HEAD", response(etag='"two"', body=b"")), ("GET", response(etag='"two"', body=config_text(document)))
    )
    config = check(poller, server)
    assert config is not None and config.relay_logs is False
    assert config.mqtt == first.mqtt
    assert poller.config is config


def test_a_check_that_changes_only_allow_commands_returns_the_new_config():
    poller = ConfigPoller(CONFIG_URL, report=quiet)
    first = check(poller, FakeHttpServer(("GET", response())))
    assert first is not None and first.allow_commands is False
    server = FakeHttpServer(
        ("HEAD", response(etag='"two"', body=b"")),
        ("GET", response(etag='"two"', body=WITH_COMMANDS_ALLOWED)),
    )
    config = check(poller, server)
    assert config is not None and config.allow_commands is True
    assert config.mqtt == first.mqtt
    assert poller.config is config


def test_a_check_that_changes_only_the_device_names_returns_the_new_config():
    poller = ConfigPoller(CONFIG_URL, report=quiet)
    first = check(poller, FakeHttpServer(("GET", response(body=PUBLISHED_WITH_AUTH))))
    assert first is not None and first.device_names == {}
    server = FakeHttpServer(
        ("HEAD", response(etag='"two"', body=b"")),
        ("GET", response(etag='"two"', body=WITH_DEVICE_NAMES)),
    )
    advance(CHECK_INTERVAL_MS)
    config = check(poller, server)
    assert config is not None and config.device_names == {"0abb01": "bench", "0abb02": "mog"}
    assert poller.config is config


def test_a_check_that_changes_only_the_telemetry_interval_returns_the_new_config():
    poller = ConfigPoller(CONFIG_URL, report=quiet)
    first = check(poller, FakeHttpServer(("GET", response())))
    assert first is not None and first.telemetry_interval_s is None
    document = published()
    document["mqtt"]["telemetry"] = {"interval_s": 120}
    server = FakeHttpServer(
        ("HEAD", response(etag='"two"', body=b"")), ("GET", response(etag='"two"', body=config_text(document)))
    )
    config = check(poller, server)
    assert config is not None and config.telemetry_interval_s == 120
    assert config.mqtt == first.mqtt and config.relay_logs is True
    assert poller.config is config


def test_a_check_that_changes_only_the_verdict_limits_returns_the_new_config():
    poller = ConfigPoller(CONFIG_URL, report=quiet)
    first = check(poller, FakeHttpServer(("GET", response())))
    assert first is not None and first.verdict_limits == VerdictLimits()
    server = FakeHttpServer(
        ("HEAD", response(etag='"two"', body=b"")), ("GET", response(etag='"two"', body=WITH_VERDICT_LIMITS))
    )
    config = check(poller, server)
    assert config is not None and config.verdict_limits.co2_ppm == (700, 900, 1200, 1800)
    assert poller.config is config
    # The same limits under a new ETag change nothing, and a change to one boundary applies.
    document = json.loads(WITH_VERDICT_LIMITS)
    server = FakeHttpServer(
        ("HEAD", response(etag='"three"', body=b"")), ("GET", response(etag='"three"', body=config_text(document)))
    )
    assert check(poller, server) is None
    document["verdicts"]["co2_ppm"]["poor"] = 1900
    server = FakeHttpServer(
        ("HEAD", response(etag='"four"', body=b"")), ("GET", response(etag='"four"', body=config_text(document)))
    )
    changed = check(poller, server)
    assert changed is not None and changed.verdict_limits.co2_ppm == (700, 900, 1200, 1900)
    # A change to the gas boundaries alone applies too.
    document["verdicts"]["gas_kohm"]["poor"] = 7.5
    server = FakeHttpServer(
        ("HEAD", response(etag='"five"', body=b"")), ("GET", response(etag='"five"', body=config_text(document)))
    )
    gassier = check(poller, server)
    assert gassier is not None and gassier.verdict_limits.gas_kohm == (50, 30, 15, 7.5)


def test_the_etag_kept_is_the_one_on_the_body_that_was_read():
    # The edge may answer the HEAD and the GET from different copies, so the GET's ETag is the one that matches the
    # settings in use.
    poller = ConfigPoller(CONFIG_URL, report=quiet)
    check(poller, FakeHttpServer(("GET", response())))
    server = FakeHttpServer(
        ("HEAD", response(etag='"two"', body=b"")), ("GET", response(etag='"three"', body=changed_document_text()))
    )
    check(poller, server)
    assert poller.etag == '"three"'


def test_without_an_etag_every_check_fetches_the_file():
    poller = ConfigPoller(CONFIG_URL, report=quiet)
    check(poller, FakeHttpServer(("GET", response(etag=None))))
    server = FakeHttpServer(("GET", response(etag=None)))
    assert check(poller, server) is None
    assert [request[0] for request in server.requests] == ["GET"]


def test_a_head_that_loses_its_etag_fetches_the_file():
    poller = ConfigPoller(CONFIG_URL, report=quiet)
    check(poller, FakeHttpServer(("GET", response())))
    server = FakeHttpServer(("HEAD", response(etag=None, body=b"")), ("GET", response(etag=None)))
    assert check(poller, server) is None
    assert [request[0] for request in server.requests] == ["HEAD", "GET"]
    assert poller.etag is None


def test_a_failed_check_keeps_the_settings_in_use():
    poller = ConfigPoller(CONFIG_URL, report=quiet)
    first = check(poller, FakeHttpServer(("GET", response())))
    failures = (
        FakeHttpServer(("HEAD", response(status=404, body=b""))),
        FakeHttpServer(("HEAD", response(etag='"two"', body=b"")), ("GET", response(status=500, etag='"two"'))),
        FakeHttpServer(
            ("HEAD", response(etag='"two"', body=b"")), ("GET", response(etag='"two"', body='{"mqtt": {}}'))
        ),
        FakeHttpServer(("HEAD", NetworkError("timed out connecting to updates.example.org:443"))),
    )
    for server in failures:
        error = None
        try:
            check(poller, server)
        except (OSError, ValueError) as raised:
            error = raised
        assert error is not None
        assert poller.config is first
        assert poller.etag == '"one"'


def test_a_presto_without_an_update_address_fails_every_check_and_says_why():
    """Nothing else says where its config file is, and a silent Presto would look like one that reads a file."""
    poller = ConfigPoller(None, report=quiet)
    server = FakeHttpServer()
    error = expect_error(ConfigError, lambda: check(poller, server))
    assert "secrets.py has no UPDATE_URL" in str(error), str(error)
    assert server.requests == []
    assert poller.config is None


def test_the_log_leaves_the_address_out():
    """It comes from UPDATE_URL in secrets.py, and the log reaches a public broker until the config file loads."""
    lines = []
    poller = ConfigPoller(CONFIG_URL, report=lines.append)
    check(poller, FakeHttpServer(("GET", response())))
    for etag, body in (('"two"', config_text(published())), ('"three"', changed_document_text())):
        check(poller, FakeHttpServer(("HEAD", response(etag=etag, body=b"")), ("GET", response(etag=etag, body=body))))
    assert lines == [
        'config: loaded, ETag "one"',
        'config: the file has a new ETag, "two", but the same settings',
        'config: new settings, ETag "three"',
    ], lines


def test_a_not_found_status_names_the_status():
    poller = ConfigPoller(CONFIG_URL, report=quiet)
    error = expect_error(HttpError, lambda: check(poller, FakeHttpServer(("GET", response(status=404, body="{}")))))
    assert "404" in str(error), str(error)


def test_a_check_is_due_at_once_then_every_interval_and_sooner_after_failures():
    poller = ConfigPoller(CONFIG_URL, report=quiet)
    assert poller.due()
    poller.check_succeeded()
    assert not poller.due()
    advance(CHECK_INTERVAL_MS - 1)
    assert not poller.due()
    advance(1)
    assert poller.due()
    for delay_ms in RETRY_DELAYS_MS + (RETRY_DELAYS_MS[-1],):
        poller.check_failed()
        advance(delay_ms - 1)
        assert not poller.due(), delay_ms
        advance(1)
        assert poller.due(), delay_ms
    poller.check_succeeded()
    advance(CHECK_INTERVAL_MS)
    poller.check_failed()
    advance(RETRY_DELAYS_MS[0])
    assert poller.due(), "a success resets the retry delays"


def test_a_check_asked_for_now_is_due_at_once_whatever_the_interval_or_the_retry_delay():
    poller = ConfigPoller(CONFIG_URL, report=quiet)
    poller.check_succeeded()
    assert not poller.due()
    poller.check_now()
    assert poller.due()
    poller.check_succeeded()
    assert not poller.due(), "the check that answers the request schedules the next one as any check does"
    advance(CHECK_INTERVAL_MS - 1)
    assert not poller.due()
    poller.check_failed()
    assert not poller.due()
    poller.check_now()
    assert poller.due()
    delay_ms = poller.check_failed()
    assert delay_ms == RETRY_DELAYS_MS[1], "asking for a check does not reset the failures in a row"
    assert not poller.due()
