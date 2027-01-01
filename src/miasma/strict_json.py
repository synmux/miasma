"""JSON from outside, read by the firmware's `json` module, less one thing that it lets through: a key without a value.

MicroPython's `json` takes commas and colons for spaces. So it reads `{"action": "restart", "device": }` as
`{"action": "restart"}`, which would turn a command for one Presto into a command for them all, and it reads
`{"device": , "action": "restart"}` as `{"device": "action"}`. Nothing in what it returns shows that a key went missing,
so `parse_json()` looks at the text as well. A trailing comma still passes, because it loses nothing.
"""

import json

from micropython import const

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Any

SPACES = b" \t\r\n"
QUOTE = const(0x22)
COMMA = const(0x2C)
COLON = const(0x3A)
OPENING_BRACKET = const(0x5B)
CLOSING_BRACKET = const(0x5D)
OPENING_BRACE = const(0x7B)
CLOSING_BRACE = const(0x7D)


def parse_json(text: bytes) -> "Any":
    """Return what `text` holds. Raises ValueError for text that is not JSON, and for a key without a value, which it
    names. Bytes that are not UTF-8 raise UnicodeError, which is a ValueError."""
    value = json.loads(text.decode())
    _check_keys_have_values(text)
    return value


def _check_keys_have_values(text: bytes):
    """Raise ValueError if a key in this text, which `json` has read, has no value."""
    # It reads bytes, because finding a character of a str takes longer the further in it is.
    brackets = []
    previous = 0
    key = None
    position = 0
    while position < len(text):
        character = text[position]
        position += 1
        if character in SPACES:
            continue
        if key is not None:
            # A colon and then the value must follow a key.
            if previous == QUOTE:
                follows = character == COLON
            else:
                follows = character not in (COMMA, COLON, CLOSING_BRACE, CLOSING_BRACKET)
            if not follows:
                raise ValueError(f'"{key.decode()}" has no value')
            if previous != QUOTE:
                key = None
        if character == QUOTE:
            start = position
            position = _end_of_string(text, start)
            if previous != COLON and brackets and brackets[-1] == OPENING_BRACE:
                key = text[start : position - 1]
        elif character in (OPENING_BRACE, OPENING_BRACKET):
            brackets.append(character)
        elif character in (CLOSING_BRACE, CLOSING_BRACKET) and brackets:
            brackets.pop()
        previous = character


def _end_of_string(text: bytes, position: int) -> int:
    """Return the position after the closing quote of the string whose first character is at `position`."""
    while True:
        closing_quote = text.find(b'"', position)
        if closing_quote < 0:
            return len(text)
        backslash = text.find(b"\\", position, closing_quote)
        if backslash < 0:
            return closing_quote + 1
        # The character after a backslash never ends the string, even when it is a quote.
        position = backslash + 2
