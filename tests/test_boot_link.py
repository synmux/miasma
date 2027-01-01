"""Tests for miasma.boot_link and miasma.start: the release's side of its link with the boot stage."""

import sys

import fake_clock
from boot_stage import state
from boot_stage.note import last_run_end
from boot_stage.start import BootLink
from fake_boot_link import FakeBootLink, while_linked
from fake_chip import outcome, switch_on
from fake_flash import call_on_presto_file_systems, formatted_card

import miasma.start
from miasma import boot_link
from miasma.start import APPLICATION_PARTS, start
from miasma.storage import sd_card_mounted


def real_link() -> BootLink:
    import machine

    switch_on()
    watchdog = machine.WDT(timeout=16_000)
    return BootLink("/", state.BootState(1_000), (0, state.FACTORY), last_run_end(), 1, watchdog)


def test_the_fake_link_has_every_public_name_of_the_real_one():
    fake = FakeBootLink()
    for name in dir(real_link()):
        if not name.startswith("_") and name != "note":
            assert hasattr(fake, name), name


def test_the_releases_numbers_mean_to_the_boot_stage_what_they_mean_here():
    """A release must run without the boot stage under `just run`, so it has copies of these."""
    assert (boot_link.PLAIN, boot_link.UPDATE, boot_link.TRY_RELEASE) == (state.PLAIN, state.UPDATE, state.TRY_RELEASE)
    proofs = (boot_link.PROOF_INSTALLS, boot_link.PROOF_RAN, boot_link.PROOF_CHECKS)
    assert proofs == (state.PROOF_INSTALLS, state.PROOF_RAN, state.PROOF_CHECKS)
    assert boot_link.TRIAL == state.TRIAL
    assert boot_link.FAILED_ENDS == (state.CRASHED, state.HUNG)


def test_without_a_boot_stage_feeding_does_nothing_and_a_restart_resets_the_chip():
    boot_link.connect(None)
    boot_link.feed()
    boot_link.monitor_started()
    assert boot_link.current() is None
    assert outcome(boot_link.restart) == "reset"


def test_a_release_runs_out_of_time_only_when_the_boot_stage_says_so():
    link = FakeBootLink(standing="trial")
    assert not boot_link.out_of_time()
    assert not while_linked(link, boot_link.out_of_time)
    link.out_of_time = True
    assert while_linked(link, boot_link.out_of_time)


def test_a_boot_stage_from_before_the_name_existed_never_says_so():
    """INTERFACE 1 restarted by itself. A release on it must not fail for want of the name."""
    link = FakeBootLink(standing="trial")
    link.interface = 1
    del link.out_of_time
    assert not while_linked(link, boot_link.out_of_time)


def test_nothing_feeds_the_boot_stage_once_the_release_has_crashed():
    """A feed counts as the monitor's running, so one after a crash could bring the proof of ten minutes."""
    link = FakeBootLink(standing="trial")

    def crash():
        boot_link.feed()
        boot_link.stop_feeding()
        boot_link.feed()

    while_linked(link, crash)
    assert link.feed_count == 1
    while_linked(link, boot_link.feed)
    assert link.feed_count == 2


def test_with_a_boot_stage_both_go_through_it():
    link = FakeBootLink()

    def feed_then_restart():
        boot_link.feed()
        boot_link.restart(boot_link.UPDATE)

    assert while_linked(link, lambda: outcome(feed_then_restart)) == "reset"
    assert link.feed_count == 1
    assert link.restarts == [(boot_link.UPDATE, 0)]


class FakeApplication:
    """Stands in for miasma.app, which needs the Presto's display."""

    def __init__(self):
        self.boot_counts = []

    def run(self, boot_count: "int | None" = None):
        self.boot_counts.append(boot_count)


class FakeUpdater:
    """Stands in for miasma.updater, whose own tests are in test_updater.py."""

    def __init__(self, application: FakeApplication, error: "Exception | None" = None):
        self.links = []
        self._application = application
        self._error = error

    def update_from_secrets(self, link):
        assert not self._application.boot_counts, "the display was running already"
        self.links.append(link)
        if self._error is not None:
            raise self._error


def started_with(link, error: "Exception | None" = None) -> "tuple[FakeApplication, FakeUpdater]":
    application = FakeApplication()
    updater = FakeUpdater(application, error)
    stand_ins = {"miasma.app": application, "miasma.updater": updater}
    real = {name: sys.modules.pop(name, None) for name in stand_ins}
    sys.modules.update(stand_ins)
    try:
        start(link)
    finally:
        for name, module in real.items():
            del sys.modules[name]
            if module is not None:
                sys.modules[name] = module
        boot_link.connect(None)
    return application, updater


def test_just_run_starts_the_application_without_a_boot_count():
    application, _ = started_with(None)
    assert application.boot_counts == [None]


def test_the_boot_stage_starts_the_application_with_its_boot_count():
    link = FakeBootLink()
    application, _ = started_with(link)
    assert application.boot_counts == [7]
    assert link.feed_count >= 1


def test_the_updater_gets_its_turn_before_the_display_and_never_under_just_run():
    link = FakeBootLink()
    assert started_with(link)[1].links == [link]
    assert started_with(None)[1].links == []


def test_an_updater_that_fails_does_not_stop_the_application():
    application, updater = started_with(FakeBootLink(), ImportError("no module named 'miasma.installer'"))
    assert len(updater.links) == 1
    assert application.boot_counts == [7]


def start_a_broken_application(card, driver=None) -> "tuple[Exception | None, bool]":
    """Start a release whose application cannot be imported, and return what reaches the boot stage and whether the card
    was mounted by then. No module can be imported here, because the computer's file system is away."""
    from miasma import sd_card

    def operation(flash):
        try:
            started_with(FakeBootLink())
        except Exception as error:  # noqa: BLE001 - the test looks at whatever arrives
            return error, sd_card_mounted()
        return None, sd_card_mounted()

    real_parts, real_driver = miasma.start.APPLICATION_PARTS, sd_card.GuardedSDCard
    miasma.start.APPLICATION_PARTS = ("miasma.broken",)
    if driver is not None:
        sd_card.GuardedSDCard = driver
    try:
        return call_on_presto_file_systems(operation, card)
    finally:
        miasma.start.APPLICATION_PARTS, sd_card.GuardedSDCard = real_parts, real_driver


def test_an_application_that_cannot_be_imported_leaves_the_card_mounted_for_the_crash_file():
    """The boot stage writes the crash file, and only the release can mount the card."""
    error, card_mounted = start_a_broken_application(formatted_card())
    assert isinstance(error, ImportError) and "miasma.broken" in str(error), error
    assert card_mounted


def test_without_a_card_to_mount_the_boot_stage_still_gets_the_applications_own_error():
    def driver_without_memory(spi, cs):
        raise MemoryError("no room for the card")

    for driver in (None, driver_without_memory):
        error, card_mounted = start_a_broken_application(None, driver)
        assert isinstance(error, ImportError) and "miasma.broken" in str(error), error
        assert not card_mounted


def test_the_watchdog_is_fed_after_each_part_of_the_application_loads():
    """Compiling the whole application takes the Presto about ten seconds. host/test_start_up.py weighs the parts."""

    class LoadingLink(FakeBootLink):
        def __init__(self):
            super().__init__()
            self.loaded_at_feed = []

        def feed(self):
            super().feed()
            self.loaded_at_feed.append([name for name in APPLICATION_PARTS if name in sys.modules])

    for name in APPLICATION_PARTS:
        sys.modules.pop(name, None)
    link = LoadingLink()
    started_with(link)
    for count in range(1, len(APPLICATION_PARTS) + 1):
        assert list(APPLICATION_PARTS[:count]) in link.loaded_at_feed, count


def test_the_longest_time_between_two_feeds_is_kept_until_somebody_asks():
    def feed_at_intervals():
        for wait_ms in (100, 7_000, 300):
            fake_clock.advance(wait_ms)
            boot_link.feed()
        return boot_link.longest_gap_ms(), boot_link.longest_gap_ms()

    assert while_linked(FakeBootLink(), feed_at_intervals) == (7_000, 0)
