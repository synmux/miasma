"""The config file as syn published it at https://syn.horse/miasma/config.json, for the tests."""

# The file as syn published it on 2026-12-17.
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

# The file as syn published it on 2026-12-18, for a broker that takes TLS alone and wants a user name and password.
PUBLISHED_WITH_AUTH = """{
  "mqtt": {
    "auth": {
      "enabled": true
    },
    "ca": "https://assets.emqx.com/data/emqxsl-ca.crt",
    "host": "i38ea2a1.aka.eu-central-1.emqxsl.com",
    "ports": {
      "tcp": {
        "plaintext": null,
        "tls": 8883
      },
      "ws": {
        "plaintext": null,
        "tls": 8084
      }
    },
    "topic": {
      "subtopics": {
        "in": {
          "commands": "commands"
        },
        "out": {
          "logs": "logs",
          "telemetry": "telemetry"
        }
      },
      "toplevel": "syn.horse/miasma"
    }
  }
}
"""

# A file that is not one syn published: the file of 2026-12-18 with the optional key `mqtt.logs`, which switches the log
# relay off, as the tests for it need. `remote/config.example.json` shows the key at its default.
WITH_LOGS_OFF = """{
  "mqtt": {
    "auth": {
      "enabled": true
    },
    "ca": "https://assets.emqx.com/data/emqxsl-ca.crt",
    "host": "i38ea2a1.aka.eu-central-1.emqxsl.com",
    "logs": {
      "enabled": false
    },
    "ports": {
      "tcp": {
        "plaintext": null,
        "tls": 8883
      },
      "ws": {
        "plaintext": null,
        "tls": 8084
      }
    },
    "topic": {
      "subtopics": {
        "in": {
          "commands": "commands"
        },
        "out": {
          "logs": "logs",
          "telemetry": "telemetry"
        }
      },
      "toplevel": "syn.horse/miasma"
    }
  }
}
"""

# A file that is not one syn published: the file of 2026-12-18 with the optional key `mqtt.telemetry`, which sends the
# telemetry every minute instead of every 30 seconds, as the tests for it need. `remote/config.example.json` shows the
# key at its default.
WITH_TELEMETRY_EVERY_MINUTE = """{
  "mqtt": {
    "auth": {
      "enabled": true
    },
    "ca": "https://assets.emqx.com/data/emqxsl-ca.crt",
    "host": "i38ea2a1.aka.eu-central-1.emqxsl.com",
    "ports": {
      "tcp": {
        "plaintext": null,
        "tls": 8883
      },
      "ws": {
        "plaintext": null,
        "tls": 8084
      }
    },
    "telemetry": {
      "interval_s": 60
    },
    "topic": {
      "subtopics": {
        "in": {
          "commands": "commands"
        },
        "out": {
          "logs": "logs",
          "telemetry": "telemetry"
        }
      },
      "toplevel": "syn.horse/miasma"
    }
  }
}
"""
