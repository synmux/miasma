"""Tests for host/presto_port.py. Run on the computer with `just test-host`, never on the Presto."""

import unittest

from presto_port import AUTO_PORT, BAUD_RATE, PortNotFoundError, choose_port


class FakePort:
    def __init__(self, device: str, vid: "int | None", pid: "int | None"):
        self.device = device
        self.vid = vid
        self.pid = pid


class ChoosePortTest(unittest.TestCase):
    def test_auto_takes_the_first_usb_port(self):
        ports = [FakePort("/dev/cu.Bluetooth", None, None), FakePort("/dev/cu.usbmodem1101", 0x2E8A, 0x0005)]
        self.assertEqual(choose_port(AUTO_PORT, ports), "/dev/cu.usbmodem1101")

    def test_a_named_port_is_used_as_given(self):
        self.assertEqual(choose_port("/dev/cu.usbmodem2201", []), "/dev/cu.usbmodem2201")

    def test_auto_without_a_usb_port_raises(self):
        with self.assertRaisesRegex(PortNotFoundError, "no USB serial device"):
            choose_port(AUTO_PORT, [FakePort("/dev/cu.Bluetooth", None, None)])


class SettingsTest(unittest.TestCase):
    def test_auto_and_the_baud_rate_match_mpremote(self):
        self.assertEqual(AUTO_PORT, "auto")
        self.assertEqual(BAUD_RATE, 115200)


if __name__ == "__main__":
    unittest.main()
