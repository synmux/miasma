"""JSON from outside, read by the firmware's `json` module, less what it lets through that loses a key: a key without a
value, and a key that is not a string.

MicroPython's `json` takes commas and colons for spaces, and pairs up whatever is left. So it reads
`{"action": "restart", "device": }` as `{"action": "restart"}`, which would turn a command for one Presto into a command
for them all, it reads `{"device": , "action": "restart"}` as `{"device": "action"}`, and in
`{"action": "restart", 1 "device": "bench"}` it makes the device the value of the key `1`. Nothing in what it returns
shows that a key went missing, so `parse_json()` looks at the text as well. A trailing comma still passes, and so does a
comma or a colon out of place, where it loses nothing.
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
WORDS = (b"true", b"false", b"null")
NUMBER_CHARACTERS = b"+-.0123456789Ee"
# What ends a word or a number.
DELIMITERS = b' \t\r\n",:[]{}'


def parse_json(text: bytes) -> "Any":
    """Return what `text` holds. Raises ValueError for text that is not JSON, for a key without a value and for one that
    is not a string, and names the key. Bytes that are not UTF-8 raise UnicodeError, which is a ValueError."""
    value = json.loads(text.decode())
    _check_keys(text)
    return value


def _check_keys(text: bytes):
    """Raise ValueError if, in this text, which `json` has read, a key has no value or is not a string.

    It pairs keys with values as `json` does: in an object, whatever comes while no key waits for its value is a key,
    whether or not a comma stands before it."""
    # It reads bytes, because finding a character of a str takes longer the further in it is.
    brackets = []
    previous = 0
    # The key that waits for its value.
    key = None
    position = 0
    while position < len(text):
        start = position
        character = text[position]
        position += 1
        if character in SPACES:
            continue
        is_key = key is None and bool(brackets) and brackets[-1] == OPENING_BRACE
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
            position = _end_of_string(text, position)
            if is_key:
                key = text[start + 1 : position - 1]
        elif character in (OPENING_BRACE, OPENING_BRACKET):
            brackets.append(character)
        elif character in (CLOSING_BRACE, CLOSING_BRACKET):
            if brackets:
                brackets.pop()
        elif character not in (COMMA, COLON):
            position = _end_of_word(text, position)
            word = text[start:position]
            if is_key:
                raise ValueError(f"{word.decode()} is where a key belongs")
            # `json` reads `1true` as two values, and would take the second for a key.
            if word not in WORDS and word.strip(NUMBER_CHARACTERS):
                raise ValueError(f"{word.decode()} is not a value")
        previous = character


def _end_of_word(text: bytes, position: int) -> int:
    """Return the position after the word or number that the character before `position` begins."""
    while position < len(text) and text[position] not in DELIMITERS:
        position += 1
    return position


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
