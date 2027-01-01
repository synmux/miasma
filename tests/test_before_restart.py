"""Tests for miasma.before_restart: what reaches the microSD card before a restart, and that nothing stops the restart.

The card is the one of tests/fake_sd_card.py behind the firmware's own driver, on a flash that counts its writes. The
watchdog is the boot stage's: after a trial's time has run out, nothing feeds it any more.
"""

import fake_clock
from fake_boot_link import FakeBootLink
from fake_chip import outcome
from fake_flash import call_on_presto_file_systems, formatted_card
from fake_sd_card import FOR_EVER_MS, FakeSdCard

from miasma import boot_link
from miasma.before_restart import finish_before_restart, restart_out_of_time, save_log_after_crash
from miasma.boot_link import ALL_PROOFS, PROOF_INSTALLS
from miasma.card_log import CardLog
from miasma.console import add_line_sink, log, remove_line_sink
from miasma.local_time import epoch_from_civil
from miasma.storage import allow_flash_writes, append_file_text, forbid_flash_writes, mount_sd_card

NOW_S = epoch_from_civil(2027, 1, 1, 12, 0, 1)
WATCHDOG_MS = 16_000
LOG_PATH = "/sd/logs/20270101.txt"


class FakeNetwork:
    """Logs its goodbye, as `NetworkService.prepare_for_restart()` does. `card_log_at_goodbye` is how many lines still
    waited for the card when its turn came."""

    def __init__(self, card_log: CardLog, takes_ms: int = 0, error: "Exception | None" = None):
        self._card_log = card_log
        self._takes_ms = takes_ms
        self._error = error
        self.waiting_at_goodbye: "int | None" = None

    def prepare_for_restart(self):
        self.waiting_at_goodbye = self._card_log.waiting
        fake_clock.advance(self._takes_ms)
        if self._error is not None:
            raise self._error
        log("mqtt: session ended")


class Run:
    """A release whose trial has run out, with its log on `card`, or with none. `operation(run)` is what happens then."""

    def __init__(self, card: "FakeSdCard | None", operation, clock_set: bool = True):
        self.link = FakeBootLink(sequence=2_000, standing="trial")
        self.link.proofs = PROOF_INSTALLS
        self.link.out_of_time = True
        self.ended = ""
        self.lasted_ms = 0
        self.card_text = ""
        self.operation = operation
        self.clock_set = clock_set
        try:
            call_on_presto_file_systems(self._run, card)
        finally:
            allow_flash_writes()
            boot_link.connect(None)

    def _run(self, flash):
        self.card_log = CardLog(wall_clock=lambda: NOW_S)
        self.card_log.enabled = mount_sd_card(lambda line: None)
        self.card_log.clock_set = self.clock_set
        forbid_flash_writes()
        boot_link.connect(self.link)  # pyright: ignore[reportArgumentType] - a stand-in for the boot stage's link
        add_line_sink(self.card_log.add)
        flash_changes = flash.changes
        # The feed that found the time up.
        self.link.watchdog.feed()
        started_ms = fake_clock.now_ms()
        try:
            self.ended = outcome(lambda: self.operation(self))
        finally:
            remove_line_sink(self.card_log.add)
        self.lasted_ms = fake_clock.now_ms() - started_ms
        assert flash.changes == flash_changes, "a write to the flash"
        try:
            with open(LOG_PATH) as log_file:
                self.card_text = log_file.read()
        except OSError:
            pass


def good_card() -> FakeSdCard:
    return FakeSdCard(formatted_card())


def test_the_last_lines_and_the_reason_reach_the_card_when_a_trial_runs_out():
    def operation(run):
        log("update: check failed: the signature does not match")
        restart_out_of_time(run.card_log, FakeNetwork(run.card_log).prepare_for_restart)

    run = Run(good_card(), operation)
    assert run.ended == "reset"
    assert run.link.restarts == [(boot_link.PLAIN, 0)]
    lines = run.card_text.split("\n")
    assert "the signature does not match" in lines[0], lines
    assert "release 2000" in lines[1] and lines[1].endswith("ran, checks"), lines
    assert "mqtt: session ended" in lines[2], lines


def test_the_card_gets_its_lines_before_the_network_has_a_chance_to_wait():
    """A broker that takes nothing can hold up one `send()` for 10 s, and the watchdog is counting."""
    networks = []

    def operation(run):
        networks.append(FakeNetwork(run.card_log, takes_ms=10_000))
        restart_out_of_time(run.card_log, networks[0].prepare_for_restart)

    run = Run(good_card(), operation)
    assert networks[0].waiting_at_goodbye == 0
    assert run.ended == "reset"
    assert run.lasted_ms < WATCHDOG_MS, run.lasted_ms


def test_a_network_that_fails_does_not_stop_the_restart():
    def operation(run):
        network = FakeNetwork(run.card_log, error=MemoryError("no room"))
        restart_out_of_time(run.card_log, network.prepare_for_restart)

    run = Run(good_card(), operation)
    assert run.ended == "reset"
    assert "release 2000" in run.card_text
    assert "MemoryError: no room" in run.card_text


def test_a_release_without_wifi_restarts_too():
    run = Run(good_card(), lambda run: restart_out_of_time(run.card_log, None))
    assert run.ended == "reset"
    assert "release 2000" in run.card_text


def test_a_release_that_proved_itself_at_the_last_moment_does_not_say_that_it_goes():
    """The last proof can come in the same turn of the loop that the time ran out in, and the boot stage takes it."""

    def operation(run):
        run.link.proofs = ALL_PROOFS
        restart_out_of_time(run.card_log, None)

    run = Run(good_card(), operation)
    assert run.ended == "reset"
    assert "release 2000 has proved itself just in time" in run.card_text, run.card_text


def fill(card_path: str):
    try:
        while True:
            append_file_text(card_path, "x" * 4096)
    except OSError:
        pass


def test_no_card_however_broken_stops_or_delays_the_restart():
    """Each of these has to end in the restart, and in time for the watchdog."""

    def misbehaving(**behaviour) -> "tuple[FakeSdCard, object]":
        card = good_card()

        def misbehave():
            for name, value in behaviour.items():
                setattr(card, name, value)

        return card, misbehave

    stuck, pulled = good_card(), good_card()
    cases = {
        "no card": (None, lambda: None),
        "stuck": (stuck, lambda: stuck.stay_busy(FOR_EVER_MS)),
        "stuck after the next block": misbehaving(write_busy_ms=FOR_EVER_MS),
        "refuses every block": misbehaving(refuse_writes=True),
        "sends damaged blocks": misbehaving(damage_reads=True),
        "slow, but within its limits": misbehaving(write_busy_ms=100),
        "out of its slot": (pulled, pulled.pull_out),
        "full": (good_card(), lambda: fill("/sd/filler")),
    }
    for name, (card, misbehave) in cases.items():

        def operation(run, misbehave=misbehave):
            misbehave()
            for number in range(200):
                run.card_log.add(f"line {number} of a log that waited for a long time for its turn on the card")
            restart_out_of_time(run.card_log, FakeNetwork(run.card_log).prepare_for_restart)

        run = Run(card, operation)
        assert run.ended == "reset", name
        assert run.link.restarts == [(boot_link.PLAIN, 0)], name
        assert run.lasted_ms < WATCHDOG_MS, (name, run.lasted_ms)


def test_a_planned_restart_writes_what_waits_and_what_the_goodbye_logs():
    def operation(run):
        log("commands: restarting the Presto, as the commands topic asked")
        finish_before_restart(run.card_log, FakeNetwork(run.card_log).prepare_for_restart)

    run = Run(good_card(), operation)
    assert run.ended == "returned"
    lines = run.card_text.split("\n")
    assert "commands: restarting" in lines[0] and "mqtt: session ended" in lines[1], lines


def test_a_planned_restart_goes_ahead_when_the_goodbye_fails():
    """The exception would end up in the network service, which logs it and carries on, and nothing would restart."""

    def operation(run):
        network = FakeNetwork(run.card_log, error=MemoryError("no room"))
        finish_before_restart(run.card_log, network.prepare_for_restart)

    run = Run(good_card(), operation)
    assert run.ended == "returned"
    assert "MemoryError: no room" in run.card_text


def test_a_crash_writes_the_lines_that_led_to_it_and_its_own():
    def operation(run):
        log("live readout: values: BME690 live")
        save_log_after_crash(run.card_log, OSError("the sensor fell off"))

    run = Run(good_card(), operation)
    assert run.ended == "returned"
    assert run.link.feed_count == 0, "writing to the card counted as the monitor's running"
    lines = run.card_text.split("\n")
    assert "values: BME690 live" in lines[0], lines
    assert lines[1].endswith("crashed: OSError: the sensor fell off"), lines


def test_a_crash_is_never_hidden_by_a_log_that_cannot_be_saved():
    """The boot stage needs the release's own exception, for the crash file."""

    class BrokenLog:
        def flush_everything(self):
            raise MemoryError("no room to write the log")

    def no_room_for_a_line(line: str):
        raise MemoryError("no room to log anything")

    add_line_sink(no_room_for_a_line)
    try:
        save_log_after_crash(BrokenLog(), ValueError("no such cat"))  # pyright: ignore[reportArgumentType] - a stand-in
    finally:
        remove_line_sink(no_room_for_a_line)
