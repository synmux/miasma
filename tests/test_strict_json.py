"""Tests for the JSON reader that refuses a key without a value, and a key that is not a string."""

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
        # A colon out of place is a space to json, so what follows it can still be a key.
        (b'{"action": "restart": "device": }', "device"),
        (b'{"action": "restart": "device"}', "device"),
        (b'{: "device": }', "device"),
        (b'{"mqtt": {}: "devices": }', "devices"),
        (b'{"devices": {"0abb01": "bench": "0abb02": }}', "0abb02"),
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


def test_a_key_that_is_not_a_string_raises():
    """MicroPython's json takes a number, true, false or null for a key, and the key after it for its value."""
    cases = (
        (b'{"action": "restart", 1 "device": "bench"}', "1 is where a key belongs"),
        (b'{"action": "restart", -2.5e3: "device": "bench"}', "-2.5e3 is where a key belongs"),
        (b"{null: 3}", "null is where a key belongs"),
        (b'{"mqtt": {}, true: {"devices": {}}}', "true is where a key belongs"),
        # json reads two values here, and the second is a key.
        (b'{"action": "restart", "count": true1"device": "bench"}', "true1 is not a value"),
        (b'{"action": "restart", "count": 1true"device": "bench"}', "1true is not a value"),
    )
    for text, reason in cases:
        json.loads(text)
        error = expect_error(ValueError, lambda text=text: parse_json(text))
        assert str(error) == reason, (text, str(error))


def strings_and_keys(value):
    """Return every string in a value that json returned, and those of them that are keys."""
    if isinstance(value, str):
        return [value], []
    strings, keys = [], []
    if isinstance(value, dict):
        keys = list(value)
        strings = list(value)
        value = value.values()
    elif not isinstance(value, list):
        return strings, keys
    for item in value:
        item_strings, item_keys = strings_and_keys(item)
        strings += item_strings
        keys += item_keys
    return strings, keys


def test_no_arrangement_of_an_object_loses_a_key_or_moves_a_value():
    """Every object that four pieces make, most of them not JSON: whatever passes has each of its strings in the result,
    and each of its keys has its own value."""
    pieces = ("{", "}", "[", "]", ",", ":", "1", "true", None)
    passed = 0
    for arrangement in range(2 * len(pieces) ** 4):
        # Half of them begin after a whole entry.
        text, names = ('{"z":1', ["z"]) if arrangement % 2 else ("{", [])
        arrangement //= 2
        for place in "abcd":
            piece = pieces[arrangement % len(pieces)]
            arrangement //= len(pieces)
            if piece is None:
                names.append(place)
                piece = f'"{place}"'
            text += piece
        text += "}"
        try:
            value = parse_json(text.encode())
        except ValueError:
            continue
        passed += 1
        strings, keys = strings_and_keys(value)
        assert sorted(strings) == sorted(names), (text, value)
        for key in keys:
            after_key = text.split(f'"{key}"')[1]
            assert after_key[0] == ":" and after_key[1] not in ",:}]", (text, value)
    assert passed > 0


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
