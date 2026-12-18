"""Template for src/secrets.py, which holds Wi-Fi credentials and is gitignored.

Copy this file to src/secrets.py and fill it in. The firmware's ezwifi module reads WIFI_SSID and
WIFI_PASSWORD when the Presto connects. Pimoroni's clock examples read UTC_OFFSET.

`just run` mounts src/, so the Presto imports your local src/secrets.py. `just deploy` copies
src/secrets.py to flash if it exists, and never copies this template.
"""

WIFI_SSID = ""
WIFI_PASSWORD = ""

MQTT_USERNAME = ""
MQTT_PASSWORD = ""

# Hours to add to UTC for local time, for example 0 for GMT or 1 for BST.
UTC_OFFSET = 0
