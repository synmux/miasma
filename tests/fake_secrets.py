"""A `secrets.py` for the tests, so that they never import the real one in src/."""

WIFI_SSID = "Mog's network"
WIFI_PASSWORD = "correct horse battery staple"

MQTT_USERNAME = "mog"
MQTT_PASSWORD = "tuna and biscuits"

UPDATE_URL = "https://updates.example.org/bench/manifest.json"
UPDATE_KEY = "a key that only the tests use, and no Presto"
