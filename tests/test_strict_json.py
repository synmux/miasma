"""Tests for the JSON reader that refuses a key without a value."""

import json

from assertions import expect_error

from miasma.strict_json import parse_json


def test_a_key_without_a_value_raises_and_names_the_key():
    """MicroPython's json drops such a key when it comes last, and takes the next key for its value otherwise."""
    cases = (
        (b'{"action": "restart", "device": }', "device"),
        (b'{"action": "restart", "device"}', "device"),
        (b'{"action": "restart", "device",}', "device"),
        (b'{"device": , "action": "restart"}', "device"),
        (b'{"device", "action": "restart"}', "device"),
        (b'{"device":: "bench"}', "device"),
        (b'{"mqtt": {}, "devices": {"0abb01": "bench", "0abb02":}}', "0abb02"),
        (b'{"first": [1, {"second": }]}', "second"),
        # json needs no comma either.
        (b'{"action": "restart" "device": }', "device"),
        (b'{"count": 1 "device": }', "device"),
        # An escape in the key, or a brace in a string, hides nothing.
        (b'{"action": "restart", "\\u0064evice": }', "\\u0064evice"),
        (b'{"note": "}", "a \\" and a \\\\": }', 'a \\" and a \\\\'),
        ('{"température": }'.encode(), "température"),
    )
    for text, key in cases:
        # Each one is text that the firmware's json accepts, or the check would prove nothing.
        json.loads(text)
        error = expect_error(ValueError, lambda text=text: parse_json(text))
        assert f'"{key}" has no value' in str(error), (text, str(error))


def test_whole_json_comes_back_as_json_reads_it():
    for text in (
        b'{"action": "restart", "device": "bench"}',
        b'{"a": null, "b": [], "c": {}, "d": "", "e": -1.5e3, "f": [true, false]}',
        b'{"a": ["b", "c"], "d": [["e", {"f": "g"}], "h", {}], "i": {"j": {"k": 1}}, "l": "m"}',
        b'{"a": "b: }", "c": "\\"d\\": }", "e\\\\": "\\\\", "f": "{["}',
        b'\r\n{\r\n\t"a" : 1 ,\r\n\t"b"\n:\n"c"\r\n}\r\n',
        '{"note": "18 °C"}'.encode(),
        b"{}",
        b"[1, 2, 3]",
        b'"text"',
        b"7",
    ):
        assert parse_json(text) == json.loads(text), text


def test_text_that_json_refuses_raises_as_before():
    for text in (b"", b"mqtt: {}", b'{"mqtt": ', b"\xff\xfe"):
        expect_error(ValueError, lambda text=text: parse_json(text))
