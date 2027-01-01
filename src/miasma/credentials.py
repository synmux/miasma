"""The credentials in secrets.py: the Wi-Fi network's name and password, the MQTT broker's user name and password, and
where this Presto's updates and its config file are, and the key that signs the updates.

Each Presto has its own, at the flash root. `just deploy` copies it there from secrets/secrets.<name>.py, which git
ignores, and secrets/secrets.devicename.example.py is the template. A credential counts only when both of its values are strings that are not empty, so a template copied and
never filled in reads as no credentials at all. Nothing here logs a value, and nothing else may either, because the
log reaches the serial console, the microSD card and MQTT.

The tests name a module of their own, so that they never read the real secrets.py.
"""

SECRETS_MODULE = "secrets"
# What the address of this Presto's config file ends with, in the folder that UPDATE_URL names.
CONFIG_FILE_NAME = "config.json"
# What the log, the telemetry and the engineering screen say while there are no updates.
UPDATES_OFF = "off, because secrets.py lacks the Wi-Fi network, UPDATE_KEY, or an UPDATE_URL with https"


def read_value(name: str, module_name: str = SECRETS_MODULE) -> "str | None":
    """Return the value of `name` in the module `module_name`, or None when the module or the name is missing, or the
    value is not a string that is not empty."""
    try:
        module = __import__(module_name)
    except ImportError:
        return None
    value = getattr(module, name, "")
    return value if isinstance(value, str) and value else None


def read_pair(first_name: str, second_name: str, module_name: str = SECRETS_MODULE) -> "tuple[str, str] | None":
    """Return the values of `first_name` and `second_name` in the module `module_name`, or None when `read_value()` has
    none for either."""
    first = read_value(first_name, module_name)
    second = read_value(second_name, module_name)
    return None if first is None or second is None else (first, second)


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


def config_url(module_name: str = SECRETS_MODULE) -> "str | None":
    """The address of this Presto's config file, beside the manifest that UPDATE_URL names, or None without an
    UPDATE_URL that is https. Each Presto has a folder of its own, so a new config file can reach one and not the other.
    It needs no UPDATE_KEY, because nothing signs the config file."""
    update_url = read_value("UPDATE_URL", module_name)
    if update_url is None or not update_url.startswith("https://"):
        return None
    return update_url.rpartition("/")[0] + "/" + CONFIG_FILE_NAME
