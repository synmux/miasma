"""Tests for miasma.device_identity: what one Presto is called, so that several can share the MQTT topics."""

import json

from miasma.device_identity import DeviceIdentity, is_identifier

UNIQUE_ID = "4f1c2a7be90abb01"
NAMES = {"0abb01": "bench", "0abb02": "mog"}


def device_with(unique_id: str = UNIQUE_ID) -> "tuple[DeviceIdentity, list[str]]":
    messages = []
    return DeviceIdentity(unique_id, report=messages.append), messages


def test_a_presto_goes_by_the_end_of_its_unique_id_until_the_config_file_names_it():
    device, messages = device_with()
    assert device.identifier == "0abb01"
    assert device.name == "0abb01"
    assert device.label() == "0abb01"
    device.apply_names(NAMES)
    assert device.name == "bench"
    assert device.identifier == "0abb01"
    assert device.label() == "bench (0abb01)"
    assert messages == ["config: this Presto, 0abb01, is now called 'bench'"], messages


def test_a_new_name_replaces_the_old_one_and_the_same_one_is_not_reported_again():
    device, messages = device_with()
    device.apply_names(NAMES)
    device.apply_names(dict(NAMES))
    assert len(messages) == 1, messages
    device.apply_names({"0abb01": "testbed"})
    assert device.name == "testbed"
    assert messages[1:] == ["config: this Presto, 0abb01, is now called 'testbed'"], messages


def test_a_presto_that_the_file_names_no_longer_goes_by_its_identifier_again():
    device, messages = device_with()
    device.apply_names(NAMES)
    device.apply_names({})
    assert device.name == "0abb01"
    assert len(messages) == 2 and "goes by its identifier, 0abb01" in messages[1], messages


def test_a_file_that_names_only_other_prestos_says_so_because_a_mistyped_identifier_looks_the_same():
    device, messages = device_with("4f1c2a7be9ffee99")
    device.apply_names(NAMES)
    assert device.name == "ffee99"
    assert len(messages) == 1 and "goes by its identifier, ffee99" in messages[0], messages


def test_a_file_without_names_says_nothing():
    device, messages = device_with()
    device.apply_names({})
    assert device.name == "0abb01"
    assert messages == []


def test_it_answers_to_its_name_and_its_identifier_and_to_nothing_else():
    device, _ = device_with()
    assert device.answers_to("0abb01")
    assert not device.answers_to("bench"), "the config file has not named it yet"
    device.apply_names(NAMES)
    assert device.answers_to("bench") and device.answers_to("0abb01")
    for other in ("mog", "0abb02", "Bench", "bench ", "abb01", ""):
        assert not device.answers_to(other), other


def test_a_console_line_goes_out_with_the_name_beside_it():
    device, _ = device_with()
    line = 'Miasma [      4.189] config: a "quoted" line with caf\u00e9'
    assert json.loads(device.tagged_line(line)) == {"device": "0abb01", "line": line}
    device.apply_names(NAMES)
    payload = device.tagged_line(line)
    assert isinstance(payload, bytes)
    assert json.loads(payload) == {"device": "bench", "line": line}


def test_an_identifier_is_six_hexadecimal_digits_in_lower_case():
    assert is_identifier("0abb01") and is_identifier("123456") and is_identifier("facade")
    for other in ("0ABB01", "abb01", "0abb011", UNIQUE_ID, "bench", "0abb0g", "0x1234", ""):
        assert not is_identifier(other), other
