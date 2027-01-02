"""The config file as syn published it at https://syn.horse/miasma/config.json, for the tests, and a made-up address for
it."""

# Beside the releases of `UPDATE_URL` in tests/fake_secrets.py.
CONFIG_URL = "https://updates.example.org/bench/config.json"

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
# relay off, as the tests for it need. `config/config.example.json` shows the key at its default.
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
# telemetry every minute instead of every 30 seconds, as the tests for it need. `config/config.example.json` shows the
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

# A file that is not one syn published: the file of 2026-12-18 with the optional key `verdicts`, which sets the
# boundaries between the five levels of CO2, PM2.5, the gas resistance, the light, the humidity and the pressure, as the
# tests for it need. The CO2 and PM2.5 numbers differ from Miasma's own defaults, and the other four readings have none.
# The gas resistance's, in kohm, fall from fresh to poor because a lower resistance means more VOCs, and the file says so
# with `higher_is_better`. The pressure's, in hPa, rise, and `higher_is_better` is false. The other three that rise
# leave the key out. The humidity's are the lowest and highest percentage of each level. `config/config.example.json`
# shows every one of the keys, with other numbers.
WITH_VERDICT_LIMITS = """{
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
  },
  "verdicts": {
    "co2_ppm": {
      "fair": 900,
      "fresh": 700,
      "poor": 1800,
      "stale": 1200
    },
    "gas_kohm": {
      "fair": 30,
      "fresh": 50,
      "higher_is_better": true,
      "poor": 8,
      "stale": 15
    },
    "humidity_percent": {
      "fair": [30, 65],
      "fresh": [40, 60],
      "poor": [20, 85],
      "stale": [25, 75]
    },
    "light_kelvin": {
      "fair": 3500,
      "fresh": 2700,
      "poor": 5500,
      "stale": 4500
    },
    "pm2_5_ug_per_m3": {
      "fair": 20,
      "fresh": 10,
      "poor": 60,
      "stale": 40
    },
    "pressure_hpa": {
      "fair": 1010,
      "fresh": 1000,
      "higher_is_better": false,
      "poor": 1030,
      "stale": 1020
    }
  }
}
"""

# The same file with the pressure turned round, so that a higher one is better and its boundaries fall.
WITH_HIGH_PRESSURE_BETTER = WITH_VERDICT_LIMITS.replace(
    """      "fair": 1010,
      "fresh": 1000,
      "higher_is_better": false,
      "poor": 1030,
      "stale": 1020
""",
    """      "fair": 1010,
      "fresh": 1020,
      "higher_is_better": true,
      "poor": 990,
      "stale": 1000
""",
)

# The same file with the optional key `verdict`, which says whether a reading may decide the overall verdict, on three
# readings: the gas resistance may not, and the pressure may, each the other way round from its default. CO2 may, which
# is its default. The others leave the key out.
WITH_VERDICT_SWITCHES = (
    WITH_VERDICT_LIMITS.replace('    "gas_kohm": {\n', '    "gas_kohm": {\n      "verdict": false,\n')
    .replace('    "pressure_hpa": {\n', '    "pressure_hpa": {\n      "verdict": true,\n')
    .replace('    "co2_ppm": {\n', '    "co2_ppm": {\n      "verdict": true,\n')
)
assert WITH_VERDICT_SWITCHES.count('"verdict": ') == 3

# A file that is not one syn published: the file of 2026-12-17, for test.mosquitto.org, which takes anyone and so no
# credentials, with the optional top-level key `allow_commands` set to true, which lets commands reach Miasma there, as
# the tests for it need. `config/config.example.json` shows the key at its default, false.
WITH_COMMANDS_ALLOWED = PUBLISHED.replace('{\n  "mqtt": {', '{\n  "allow_commands": true,\n  "mqtt": {', 1)
assert WITH_COMMANDS_ALLOWED != PUBLISHED

# A file that is not one syn published: the file of 2026-12-18 with the optional top-level key `devices`, which names
# each Presto by its identifier, as the tests for it need. The identifiers are made up.
WITH_DEVICE_NAMES = PUBLISHED_WITH_AUTH.replace(
    '{\n  "mqtt": {', '{\n  "devices": {\n    "0abb01": "bench",\n    "0abb02": "mog"\n  },\n  "mqtt": {', 1
)
assert WITH_DEVICE_NAMES != PUBLISHED_WITH_AUTH
