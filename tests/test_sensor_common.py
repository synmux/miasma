"""Tests for miasma.sensors.common: opening a driver on a route, and turning bus failures into sensor errors."""

from assertions import expect_error
from fake_bus_lines import BoardHoldingClock, BoardStuckSending, BusLines
from fake_i2c import EIO, FakeDevice, FakeI2C, FakeMultiplexer

from miasma.bus import BusGuard
from miasma.multiplexer import Multiplexer, Route
from miasma.sensors.common import (
    DriverMissingError,
    SensorError,
    SensorNotFoundError,
    SensorReadError,
    check_settings,
    ensure_awake,
    open_on_route,
    read_register,
    run_on_route,
    write_register,
)

SENSOR_ADDRESS = 0x62
SENSOR_CHANNEL = 3


def make_route() -> "tuple[FakeI2C, Route]":
    bus = FakeI2C(FakeMultiplexer(), FakeDevice(SENSOR_ADDRESS, channel=SENSOR_CHANNEL))
    return bus, Route(bus, Multiplexer(bus), SENSOR_CHANNEL)


def raise_error(error: Exception):
    raise error


def test_open_on_route_selects_the_channel_before_building_the_driver():
    bus, route = make_route()
    driver = open_on_route(route, "SCD-41", lambda: bus.scan())
    assert SENSOR_ADDRESS in driver


def test_open_on_route_reports_a_bus_error_as_sensor_not_found():
    _, route = make_route()
    for driver_error in (OSError(5), RuntimeError("BreakoutSCD41: breakout not found when initialising")):
        try:
            open_on_route(route, "SCD-41", lambda error=driver_error: raise_error(error))
        except SensorNotFoundError as error:
            assert "SCD-41" in str(error)
            assert "multiplexer channel 3" in str(error)
            continue
        raise AssertionError(f"{driver_error!r} did not become SensorNotFoundError")


def test_open_on_route_reports_a_missing_driver_module_separately():
    _, route = make_route()
    try:
        open_on_route(route, "DS3231", lambda: raise_error(ImportError("no module named 'ds3231_gen'")))
    except DriverMissingError as error:
        assert isinstance(error, SensorNotFoundError)
        assert "ds3231_gen" in str(error)
        return
    raise AssertionError("a missing driver module did not become DriverMissingError")


def test_run_on_route_selects_the_channel_before_each_operation():
    bus, route = make_route()
    assert SENSOR_ADDRESS in run_on_route(route, "SCD-41", "reading", lambda: bus.scan())


def test_run_on_route_reports_a_bus_error_as_a_read_error():
    _, route = make_route()
    for driver_error in (OSError(5), RuntimeError("SCD41: Reading failed.")):
        try:
            run_on_route(route, "SCD-41", "reading", lambda error=driver_error: raise_error(error))
        except SensorReadError as error:
            assert isinstance(error, SensorError)
            assert "SCD-41" in str(error)
            assert "reading" in str(error)
            continue
        raise AssertionError(f"{driver_error!r} did not become SensorReadError")


def test_run_on_route_reports_a_multiplexer_failure_as_a_read_error():
    bus = FakeI2C(FakeMultiplexer())
    route = Route(bus, Multiplexer(bus), SENSOR_CHANNEL)
    bus.devices.clear()
    try:
        run_on_route(route, "SCD-41", "reading", lambda: None)
    except SensorReadError:
        return
    raise AssertionError("a vanished multiplexer did not become SensorReadError")


def test_run_on_route_lets_programming_errors_through():
    _, route = make_route()
    try:
        run_on_route(route, "SCD-41", "setting the offset", lambda: raise_error(ValueError("offset out of range")))
    except ValueError:
        return
    raise AssertionError("a ValueError was swallowed or converted")


def test_write_register_and_read_register_move_one_byte():
    device = FakeDevice(SENSOR_ADDRESS)
    bus = FakeI2C(device)
    write_register(bus, SENSOR_ADDRESS, 0x10, 0xAB)
    assert device.writes == [(0x10, b"\xab")]
    assert read_register(bus, SENSOR_ADDRESS, 0x10) == 0xAB
    device.registers[0x11] = 0x07
    assert read_register(bus, SENSOR_ADDRESS, 0x11) == 0x07


def test_ensure_awake_raises_only_while_asleep():
    _, route = make_route()
    ensure_awake(route, "LSM6DSOX", False, "a read")
    try:
        ensure_awake(route, "LSM6DSOX", True, "a read")
    except SensorReadError as error:
        assert "LSM6DSOX" in str(error)
        assert "refused a read while asleep" in str(error)
        assert "wake()" in str(error)
        return
    raise AssertionError("an asleep sensor did not raise SensorReadError")


def test_check_settings_accepts_matching_settings_and_raises_on_any_difference():
    device = FakeDevice(SENSOR_ADDRESS)
    bus = FakeI2C(device)
    device.write_registers(0x10, b"\x4a\x4c\x44")
    check_settings(bus, SENSOR_ADDRESS, 0x10, b"\x4a\x4c\x44")
    device.registers[0x12] = 0x04
    try:
        check_settings(bus, SENSOR_ADDRESS, 0x10, b"\x4a\x4c\x44")
    except RuntimeError as error:
        assert "settings" in str(error)
        return
    raise AssertionError("a changed setting did not raise RuntimeError")


class GuardedRoute:
    """A sensor behind the multiplexer on a bus with wires, a guard, and a record of what the guard reported."""

    def __init__(self):
        self.lines = BusLines()
        self.lines.connect()
        self.reports = []
        self.guard = BusGuard(report=self.reports.append)
        self.bus = FakeI2C(FakeMultiplexer(), FakeDevice(SENSOR_ADDRESS, channel=SENSOR_CHANNEL), lines=self.lines)
        self.route = Route(self.bus, Multiplexer(self.bus, guard=self.guard), SENSOR_CHANNEL)

    def last_operation(self) -> str:
        """Hold the clock, so that the guard reports, and return what the report says of the last operation."""
        self.lines.boards.append(BoardHoldingClock())
        expect_error(OSError, self.guard.ensure_idle)
        return self.reports[-1].split(" ms earlier: ")[1]


def test_a_completed_operation_is_recorded_for_the_guards_next_report():
    guarded = GuardedRoute()
    open_on_route(guarded.route, "SCD-41", lambda: None)
    assert guarded.last_operation() == "SCD-41 opening on multiplexer channel 3: completed"
    guarded = GuardedRoute()
    run_on_route(guarded.route, "SCD-41", "reading", lambda: None)
    assert guarded.last_operation() == "SCD-41 reading on multiplexer channel 3: completed"


def test_a_failed_operation_is_recorded_with_its_error():
    guarded = GuardedRoute()
    expect_error(
        SensorNotFoundError, lambda: open_on_route(guarded.route, "PMSA003I", lambda: raise_error(OSError(EIO)))
    )
    assert guarded.last_operation() == "PMSA003I opening on multiplexer channel 3: failed: [Errno 5] EIO"
    guarded = GuardedRoute()
    expect_error(
        SensorReadError,
        lambda: run_on_route(guarded.route, "BME690", "reading", lambda: raise_error(RuntimeError("failed read"))),
    )
    assert guarded.last_operation() == "BME690 reading on multiplexer channel 3: failed: failed read"


def test_an_operation_that_leaves_the_bus_stuck_is_named_in_the_report_of_the_clear():
    guarded = GuardedRoute()

    def fail_and_hold_the_data_wire():
        guarded.lines.boards.append(BoardStuckSending([0, 0, 0]))
        raise OSError(EIO)

    expect_error(SensorNotFoundError, lambda: open_on_route(guarded.route, "PMSA003I", fail_and_hold_the_data_wire))
    assert guarded.lines.idle()
    assert len(guarded.reports) == 1
    assert guarded.reports[0].startswith("bus: clear after a failed operation: was SDA low, SCL high; 3 clock pulses; ")
    assert guarded.reports[0].endswith("PMSA003I opening on multiplexer channel 3: failed: [Errno 5] EIO")


def test_no_driver_runs_on_a_stuck_bus():
    guarded = GuardedRoute()
    guarded.lines.boards.append(BoardHoldingClock())
    calls = []
    error = expect_error(SensorNotFoundError, lambda: open_on_route(guarded.route, "BME690", lambda: calls.append(1)))
    assert "SDA high, SCL low" in str(error), str(error)
    error = expect_error(
        SensorReadError, lambda: run_on_route(guarded.route, "BME690", "reading", lambda: calls.append(1))
    )
    assert "SDA high, SCL low" in str(error), str(error)
    assert calls == []


def test_an_untimed_operation_is_announced_after_the_route_is_selected_and_before_it_runs():
    guarded = GuardedRoute()
    seen_when_called = []
    run_on_route(
        guarded.route, "BME690", "reading", lambda: seen_when_called.append(list(guarded.reports)), untimed=True
    )
    assert seen_when_called == [["bus: no-timeout call: BME690 reading on multiplexer channel 3"]]
    guarded = GuardedRoute()
    open_on_route(guarded.route, "SCD-41", lambda: seen_when_called.append(list(guarded.reports)), untimed=True)
    assert seen_when_called[1] == ["bus: no-timeout call: SCD-41 opening on multiplexer channel 3"]


def test_an_operation_with_a_timeout_is_not_announced():
    guarded = GuardedRoute()
    run_on_route(guarded.route, "ICP-10125", "measuring", lambda: None)
    open_on_route(guarded.route, "ICP-10125", lambda: None)
    assert guarded.reports == []


def test_an_untimed_operation_is_neither_announced_nor_run_on_a_stuck_bus():
    guarded = GuardedRoute()
    guarded.lines.boards.append(BoardHoldingClock())
    calls = []
    expect_error(
        SensorReadError,
        lambda: run_on_route(guarded.route, "BME690", "reading", lambda: calls.append(1), untimed=True),
    )
    assert calls == []
    assert not [report for report in guarded.reports if "no-timeout call" in report], guarded.reports


def test_an_untimed_operation_needs_no_guard():
    _, route = make_route()
    assert run_on_route(route, "BME690", "reading", lambda: 7, untimed=True) == 7


def test_a_missing_driver_module_is_not_recorded_as_a_bus_operation():
    guarded = GuardedRoute()
    run_on_route(guarded.route, "SCD-41", "reading", lambda: None)
    expect_error(
        DriverMissingError,
        lambda: open_on_route(guarded.route, "DS3231", lambda: raise_error(ImportError("no module named 'x'"))),
    )
    assert guarded.last_operation() == "SCD-41 reading on multiplexer channel 3: completed"
