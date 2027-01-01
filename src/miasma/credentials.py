"""The credentials in secrets.py: the Wi-Fi network's name and password, the MQTT broker's user name and password, and
where this Presto's updates are and the key that signs them.

secrets.py is gitignored. `just deploy` copies src/secrets.py to the Presto, and src/secrets.example.py is its
template. A credential counts only when both of its values are strings that are not empty, so a template copied and
never filled in reads as no credentials at all. Nothing here logs a value, and nothing else may either, because the
log reaches the serial console, the microSD card and MQTT.

The tests name a module of their own, so that they never read the real secrets.py.
"""

SECRETS_MODULE = "secrets"
# What the log, the telemetry and the engineering screen say while there are no updates.
UPDATES_OFF = "off, because secrets.py lacks the Wi-Fi network, UPDATE_KEY, or an UPDATE_URL with https"


def read_pair(first_name: str, second_name: str, module_name: str = SECRETS_MODULE) -> "tuple[str, str] | None":
    """Return the values of `first_name` and `second_name` in the module `module_name`, or None when the module is
    missing, either name is missing, or either value is not a string that is not empty."""
    try:
        module = __import__(module_name)
    except ImportError:
        return None
    first = getattr(module, first_name, "")
    second = getattr(module, second_name, "")
    if not isinstance(first, str) or not isinstance(second, str) or not first or not second:
        return None
    return first, second


def wifi_credentials(module_name: str = SECRETS_MODULE) -> "tuple[str, str] | None":
    """(WIFI_SSID, WIFI_PASSWORD), or None."""
    return read_pair("WIFI_SSID", "WIFI_PASSWORD", module_name)


def mqtt_credentials(module_name: str = SECRETS_MODULE) -> "tuple[str, str] | None":
    """(MQTT_USERNAME, MQTT_PASSWORD), or None. A broker that the config file marks with `mqtt.auth.enabled` needs
    them, and Miasma sends them to no other broker."""
    return read_pair("MQTT_USERNAME", "MQTT_PASSWORD", module_name)


def update_credentials(module_name: str = SECRETS_MODULE) -> "tuple[str, str] | None":
    """(UPDATE_URL, UPDATE_KEY), or None, also when the URL is not https. `miasma.manifest` explains the key, which is
    another one in each Presto."""
    pair = read_pair("UPDATE_URL", "UPDATE_KEY", module_name)
    return pair if pair is not None and pair[0].startswith("https://") else None
