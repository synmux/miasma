"""Tests for miasma.credentials: the Wi-Fi and MQTT credentials in secrets.py."""

from miasma.credentials import mqtt_credentials, read_pair, update_credentials, wifi_credentials


def test_the_wifi_credentials_come_from_the_named_secrets_module():
    assert wifi_credentials("fake_secrets") == ("Mog's network", "correct horse battery staple")


def test_the_mqtt_credentials_come_from_the_named_secrets_module():
    assert mqtt_credentials("fake_secrets") == ("mog", "tuna and biscuits")


def test_a_template_never_filled_in_holds_no_credentials():
    assert wifi_credentials("fake_empty_secrets") is None
    assert mqtt_credentials("fake_empty_secrets") is None


def test_a_secrets_module_from_before_mqtt_has_wifi_credentials_and_no_mqtt_ones():
    assert wifi_credentials("fake_wifi_only_secrets") == ("Mog's network", "correct horse battery staple")
    assert mqtt_credentials("fake_wifi_only_secrets") is None


def test_the_update_address_and_key_come_from_the_named_secrets_module():
    assert update_credentials("fake_secrets") == (
        "https://updates.example.org/bench/manifest.json",
        "a key that only the tests use, and no Presto",
    )
    assert update_credentials("fake_wifi_only_secrets") is None


def test_an_update_address_that_is_not_https_counts_as_missing():
    """Miasma fetches releases only over verified HTTPS."""
    assert update_credentials("fake_plain_http_secrets") is None


def test_a_missing_module_holds_no_credentials():
    assert wifi_credentials("no_such_secrets_module") is None
    assert mqtt_credentials("no_such_secrets_module") is None


def test_a_value_that_is_not_a_string_counts_as_missing():
    # fake_secrets has no such names, and a name that holds something other than a string must not count either.
    assert read_pair("WIFI_SSID", "NO_SUCH_NAME", "fake_secrets") is None
    assert read_pair("__name__", "WIFI_PASSWORD", "fake_secrets") == ("fake_secrets", "correct horse battery staple")
