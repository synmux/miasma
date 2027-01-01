"""Template for a Presto's credentials: Wi-Fi, MQTT and updates. Each Presto has a file of its own.

Copy this file to secrets/secrets.<name>.py and fill it in. <name> is the one that `devices` in config/config.json gives
the Presto, so the two are secrets.bench.py and secrets.mog.py. Git ignores everything in this folder but this template.

`just deploy` and `just cycle` read the identifier of the Presto that is plugged in, look its name up in
config/config.json, and copy that Presto's file to it as /secrets.py. They refuse a Presto without a name or a file, a
file that leaves any of the first six settings below empty or holds more than lines like these, and an UPDATE_URL for
another Presto, all before they write anything. `just run` copies nothing: Miasma then reads the /secrets.py that the
last deploy put on the Presto.

No release holds these values, so no update can change them. After a change here, deploy again.
"""

WIFI_SSID = ""
WIFI_PASSWORD = ""

MQTT_USERNAME = ""
MQTT_PASSWORD = ""

# Where this Presto's updates are, such as "https://updates.example/bench/manifest.json": an https address that ends in
# its name and manifest.json. Miasma's config file, config.json, comes from the same folder. The key signs the updates:
# a long random string that is different on each Presto.
UPDATE_URL = ""
UPDATE_KEY = ""

# Hours to add to UTC for local time, for example 0 for GMT or 1 for BST. Only Pimoroni's clock examples read it.
UTC_OFFSET = 0
