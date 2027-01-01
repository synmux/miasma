"""Tests for host/presto_reports.py. Run on the computer with `just test-host`, never on the Presto.

A thread plays the broker on the other end of a real pair of sockets, with the packets that MQTT 3.1.1 describes.
"""

import json
import socket
import subprocess
import threading
import unittest
from pathlib import Path

from presto_reports import (
    MAX_REPORT_INTERVAL_SECONDS,
    MIN_REPORT_INTERVAL_SECONDS,
    Broker,
    ReportError,
    SharedNameError,
    device_names,
    identifier_of,
    read_broker,
    wait_for_confirmation,
)

SEQUENCE = 1_798_761_600
TOPIC = "syn.horse/miasma/out/telemetry"
BENCH_IDENTIFIER = "0abb01"
REPOSITORY = Path(__file__).parent.parent
EXAMPLE_CONFIG = REPOSITORY / "config/config.example.json"
# Runs on the Unix port, from the repository root: prints where a Presto with this config file reports, how often, and
# the least and the most seconds that it takes there.
PRESTO_SCRIPT = """
import sys
sys.path[:] = ["tests/fakes", "src"]
from miasma.remote_config import MAX_TELEMETRY_INTERVAL_S, MIN_TELEMETRY_INTERVAL_S, parse_config
config = parse_config(open(sys.argv[1]).read())
print(config.mqtt.host, config.mqtt.tls_port, config.mqtt.telemetry_topic, config.telemetry_interval_s)
print(MIN_TELEMETRY_INTERVAL_S, MAX_TELEMETRY_INTERVAL_S)
for identifier, name in sorted(config.device_names.items()):
    print(identifier, name)
"""
ACCEPTED = b"\x20\x02\x00\x00"
REFUSED = b"\x20\x02\x00\x05"
SUBSCRIBED = b"\x90\x03\x00\x01\x00"


def telemetry(sequence: int, standing: str, device: "str | None" = BENCH_IDENTIFIER, **more) -> bytes:
    """A PUBLISH packet with a report as the Presto sends it. Its length takes two bytes, as a real one's does."""
    document = {
        "device": "bench",
        "id": device,
        "release": {"sequence": sequence, "standing": standing},
        "padding": "x" * 200,
        **more,
    }
    return publish(json.dumps(document).encode())


def publish(payload: bytes) -> bytes:
    content = len(TOPIC).to_bytes(2, "big") + TOPIC.encode() + payload
    return bytes([0x30, len(content) % 128 | 0x80, len(content) // 128]) + content


class FakeBroker:
    """Answers the two packets of a listener with `answers`, then sends `messages` and keeps the connection open."""

    def __init__(self, answers: "list[bytes]", messages: "list[bytes]", hang_up: bool = False):
        self.client, self.server = socket.socketpair()
        self.answers = answers
        self.messages = messages
        self.hang_up = hang_up
        self.received: "list[bytes]" = []
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        for each in self.answers:
            self.received.append(self.server.recv(4096))
            self.server.sendall(each)
        # In small pieces, because a packet rarely arrives whole.
        for each in self.messages:
            for start in range(0, len(each), 50):
                self.server.sendall(each[start : start + 50])
        if self.hang_up:
            self.server.close()

    def close(self):
        self.thread.join(2)
        self.client.close()
        self.server.close()


class WaitForConfirmation(unittest.TestCase):
    def listen(self, answers, messages, **settings):
        broker = FakeBroker(answers, messages, **settings)
        self.addCleanup(broker.close)
        self.broker = broker
        wait_for_confirmation(broker.client, TOPIC, "a user", "a password", SEQUENCE, BENCH_IDENTIFIER, 0.5)

    def test_a_confirmed_release_ends_the_wait(self):
        self.listen([ACCEPTED, SUBSCRIBED], [telemetry(SEQUENCE, "trial"), telemetry(SEQUENCE, "confirmed")])
        connect, subscribe = self.broker.received
        self.assertEqual(connect[0], 0x10)
        self.assertIn(b"\x00\x04MQTT\x04\xc2", connect)
        self.assertIn(b"\x00\x06a user\x00\x0aa password", connect)
        # A keepalive of 61 s: half a second of listening, rounded up, and a minute.
        self.assertIn(b"\x04\xc2\x00\x3d", connect)
        self.assertEqual(subscribe[0], 0x82)
        self.assertTrue(subscribe.endswith(TOPIC.encode() + b"\x00"))

    def test_a_release_still_on_trial_is_not_enough(self):
        with self.assertRaisesRegex(
            ReportError, f"Presto 0abb01 has not reported {SEQUENCE} as confirmed.*0abb01: .*trial"
        ):
            self.listen([ACCEPTED, SUBSCRIBED], [telemetry(SEQUENCE, "trial")])

    def test_another_release_is_not_enough(self):
        with self.assertRaisesRegex(ReportError, "0abb01: 5, confirmed; ffee99: 6, factory"):
            self.listen([ACCEPTED, SUBSCRIBED], [telemetry(5, "confirmed"), telemetry(6, "factory", device="ffee99")])

    def test_another_prestos_word_is_not_enough(self):
        """Mog's Presto must never get a release because it, or a third one, runs it already."""
        for other in ("0abb02", None):
            with self.subTest(other), self.assertRaisesRegex(ReportError, f"{other}: {SEQUENCE}, confirmed"):
                self.listen([ACCEPTED, SUBSCRIBED], [telemetry(SEQUENCE, "confirmed", device=other)])

    def test_silence_says_that_nothing_reported(self):
        with self.assertRaisesRegex(ReportError, "nothing reported"):
            self.listen([ACCEPTED, SUBSCRIBED], [])

    def test_messages_that_are_no_reports_are_passed_over(self):
        odd = [publish(b"not JSON"), publish(b"[1]"), publish(b'{"release": null}'), publish(b'{"release": 7}')]
        self.listen([ACCEPTED, SUBSCRIBED], [*odd, telemetry(SEQUENCE, "confirmed")])

    def test_a_refused_login_raises_without_the_password(self):
        with self.assertRaisesRegex(ReportError, "the broker refused the connection: 5") as caught:
            self.listen([REFUSED], [])
        self.assertNotIn("a password", str(caught.exception))

    def test_a_refused_subscription_raises(self):
        with self.assertRaisesRegex(ReportError, "the broker refused the subscription"):
            self.listen([ACCEPTED, b"\x90\x03\x00\x01\x80"], [])

    def test_a_broker_that_hangs_up_raises(self):
        with self.assertRaisesRegex(ReportError, "closed the connection"):
            self.listen([ACCEPTED, SUBSCRIBED], [], hang_up=True)


class ReadBroker(unittest.TestCase):
    def test_it_finds_the_telemetry_in_the_config_file(self):
        text = EXAMPLE_CONFIG.read_text(encoding="utf-8")
        mqtt = json.loads(text)["mqtt"]
        expected = Broker(mqtt["host"], mqtt["ports"]["tcp"]["tls"], TOPIC, mqtt["ca"], report_interval_seconds=30)
        self.assertEqual(read_broker(text), expected)

    def test_it_listens_where_the_presto_reports(self):
        """Miasma's own parser reads the same file here, because nothing else would notice two different topics."""
        completed = subprocess.run(
            ["micropython", "-c", PRESTO_SCRIPT, EXAMPLE_CONFIG],
            cwd=REPOSITORY,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        broker = read_broker(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
        self.assertEqual(
            completed.stdout.split(),
            [
                broker.host,
                str(broker.port),
                broker.topic,
                str(broker.report_interval_seconds),
                str(MIN_REPORT_INTERVAL_SECONDS),
                str(MAX_REPORT_INTERVAL_SECONDS),
                *(word for entry in sorted(device_names(EXAMPLE_CONFIG.read_bytes()).items()) for word in entry),
            ],
        )

    def test_the_wait_outlasts_two_reports_however_rare_they_are(self):
        document = json.loads(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
        for interval, expected in ((10, 180), (30, 180), (300, 660), (3_600, 7_260)):
            document["mqtt"]["telemetry"]["interval_s"] = interval
            with self.subTest(interval):
                self.assertEqual(read_broker(json.dumps(document)).report_timeout_seconds, expected)
        for interval in (MIN_REPORT_INTERVAL_SECONDS - 1, MAX_REPORT_INTERVAL_SECONDS + 1, 100_000):
            document["mqtt"]["telemetry"]["interval_s"] = interval
            with self.subTest(interval), self.assertRaisesRegex(ReportError, f"every {interval} s.*take 10 to 3600"):
                read_broker(json.dumps(document))
        del document["mqtt"]["telemetry"]
        self.assertEqual(read_broker(json.dumps(document)).report_timeout_seconds, 180)

    def test_a_broker_that_asks_for_no_login_raises(self):
        """Anybody could report a release as confirmed there, and the login would go to a broker that never asked."""
        mqtt = json.loads(EXAMPLE_CONFIG.read_text(encoding="utf-8"))["mqtt"]
        without = {name: value for name, value in mqtt.items() if name != "auth"}
        for changed in (without, {**mqtt, "auth": {"enabled": False}}, {**mqtt, "auth": {}}, {**mqtt, "auth": "yes"}):
            with self.subTest(changed.get("auth")), self.assertRaisesRegex(ReportError, "asks for no login"):
                read_broker(json.dumps({"mqtt": changed}))

    def test_a_file_without_a_broker_raises(self):
        for text in ("nope", "[]", "{}", '{"mqtt": {"host": "a", "ports": {"tcp": {"tls": null}}}}'):
            with self.subTest(text), self.assertRaisesRegex(ReportError, "the config file names no broker"):
                read_broker(text)


class DeviceNames(unittest.TestCase):
    def test_it_finds_the_name_of_each_presto(self):
        self.assertEqual(device_names(EXAMPLE_CONFIG.read_bytes()), {"0abb01": "bench", "0abb02": "mog"})

    def test_a_file_without_names_names_nobody(self):
        self.assertEqual(device_names('{"mqtt": {}}'), {})

    def test_a_file_that_holds_something_else_there_raises(self):
        for text in (
            "nope",
            "[]",
            '{"devices": ["0abb01"]}',
            '{"devices": {"0abb01": 7}}',
            # The Prestos refuse a key that no identifier can be, and a promotion would wait in vain for its report.
            '{"devices": {"0ABB01": "bench"}}',
        ):
            with self.subTest(text), self.assertRaisesRegex(ReportError, "devices"):
                device_names(text)

    def test_two_prestos_with_one_name_raise(self):
        """The Prestos refuse such a file, and keep the names that they had."""
        for find_out in (device_names, lambda text: identifier_of("bench", text)):
            with self.assertRaisesRegex(SharedNameError, "0abb01 and 0abb02.*bench"):
                find_out('{"devices": {"0abb01": "bench", "0abb02": "bench"}}')


if __name__ == "__main__":
    unittest.main()
