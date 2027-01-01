"""Template for src/secrets.py, which holds Wi-Fi and other credentials and is gitignored.

Copy this file to src/secrets.py and fill it in. The firmware's ezwifi module reads WIFI_SSID and
WIFI_PASSWORD when the Presto connects. Pimoroni's clock examples read UTC_OFFSET.

`just run` mounts src/, so the Presto imports your local src/secrets.py. `just deploy` copies
src/secrets.py to flash if it exists, and never copies this template. For a second Presto, keep a
file such as src/secrets.bench.py, and deploy with PRESTO_SECRETS=src/secrets.bench.py.

No update can change these values, because no release holds them.
"""

WIFI_SSID = ""
WIFI_PASSWORD = ""

MQTT_USERNAME = ""
MQTT_PASSWORD = ""

UPDATE_KEY = ""

# Where this Presto's updates are, such as "https://updates.example/bench/manifest.json", and the key that signs
# them: a long random string that is different on each Presto. Updates are off while either is empty.
UPDATE_URL = ""
UPDATE_KEY = ""

# Hours to add to UTC for local time, for example 0 for GMT or 1 for BST.
UTC_OFFSET = 0
