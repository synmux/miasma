"""A `secrets.py` whose update address is not HTTPS."""

UPDATE_URL = "http://updates.example.org/bench/manifest.json"  # DevSkim: ignore DS137138
UPDATE_KEY = "a key that only the tests use, and no Presto"
