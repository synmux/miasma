"""The config file as syn published it at https://syn.horse/miasma/config.json on 2026-12-17, for the tests."""

PUBLISHED = """{
  "mqtt": {
    "topic": {
      "toplevel": "syn.horse/miasma",
      "subtopics": {
        "out": {
          "telemetry": "telemetry",
          "logs": "logs"
        },
        "in": {
          "commands": "commands"
        }
      }
    },
    "host": "test.mosquitto.org",
    "ca": "https://test.mosquitto.org/ssl/mosquitto.org.crt",
    "ports": {
      "tcp": {
        "plaintext": 1883,
        "tls": 8883
      },
      "ws": {
        "plaintext": 8080,
        "tls": 8081
      }
    }
  }
}
"""
