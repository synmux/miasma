"""Tests for miasma.update_check: when the monitor looks for an update, and when it restarts for one."""

from fake_boot_link import FakeBootLink
from fake_clock import advance
from fake_http_server import FakeHttpServer, response
from sample_release import FIRMWARE, KEY, SEQUENCE, manifest_fields, signed

from miasma.boot_link import PLAIN, PROOF_CHECKS, PROOF_INSTALLS, PROOF_RAN, UPDATE
from miasma.connection import NetworkError, run_steps
from miasma.trust import built_in_tls_context, use_web_context, web_tls_context
from miasma.update_check import (
    CHECK_INTERVAL_MS,
    INSTALL_WAITS_MS,
    REHEARSE_AGAIN_MS,
    RETRY_DELAYS_MS,
    STALE_AFTER_MS,
    UpdateCheck,
)

URL = "https://updates.example.org/bench/manifest.json"
OLD = SEQUENCE - 1_000
NOW_S = SEQUENCE + 60


def manifest_answer(etag: str = '"one"', **changes):
    return ("GET", response(etag=etag, body=signed(manifest_fields(**changes))))


def same_answer(etag: str = '"one"'):
    return ("HEAD", response(etag=etag))


class Presto:
    """A running monitor's update check, with the network that answers it."""

    def __init__(self, *answers, update_tries: int = 0, proofs: int = 0, **link_settings):
        link_settings.setdefault("sequence", OLD)
        self.link = FakeBootLink(**link_settings)
        self.link.update_tries = update_tries
        self.link.proofs = proofs
        self.messages = []
        self.now_s = NOW_S
        self.server = FakeHttpServer(*answers)
        self.check = UpdateCheck(self.link, URL, KEY, FIRMWARE, lambda: self.now_s, self.messages.append)  # pyright: ignore[reportArgumentType] - a stand-in for the BootLink

    def run_check(self):
        """One check, as the network service runs it."""
        assert self.check.due()
        try:
            result = run_steps(self.check.check_steps(self.server), limit=50)
        except (OSError, ValueError) as error:
            self.check.check_failed(str(error))
        else:
            self.check.check_succeeded(result)

    def said(self, text: str) -> bool:
        return any(text in message for message in self.messages)


def test_the_first_check_is_due_at_once_and_the_next_after_six_hours():
    presto = Presto(manifest_answer(), highest=SEQUENCE)
    presto.run_check()
    assert not presto.check.due()
    advance(CHECK_INTERVAL_MS - 1)
    assert not presto.check.due()
    advance(1)
    assert presto.check.due()
    assert CHECK_INTERVAL_MS == 6 * 3_600_000


def test_a_newer_release_is_a_reason_to_restart():
    presto = Presto(manifest_answer())
    assert presto.check.restart_wanted() is None
    presto.run_check()
    wanted = presto.check.restart_wanted()
    assert wanted is not None and wanted[0] == UPDATE, wanted
    assert str(SEQUENCE) in wanted[1] and "0.2.0" in wanted[1], wanted


def test_nothing_newer_is_none_and_a_routine_check_says_nothing():
    presto = Presto(manifest_answer(), same_answer(), highest=SEQUENCE)
    presto.run_check()
    advance(CHECK_INTERVAL_MS)
    presto.run_check()
    assert presto.check.restart_wanted() is None
    assert presto.messages == []
    assert [request[0] for request in presto.server.requests] == ["GET", "HEAD"]


def test_a_good_check_is_a_proof_for_a_release_on_trial():
    presto = Presto(manifest_answer(), sequence=SEQUENCE, standing="trial")
    presto.run_check()
    assert presto.link.proofs == PROOF_CHECKS


def test_a_failed_check_proves_nothing_and_is_tried_again_sooner():
    presto = Presto(*(("GET", NetworkError("no route")) for _ in range(6)))
    for delay_ms in RETRY_DELAYS_MS + RETRY_DELAYS_MS[-1:]:
        presto.run_check()
        assert presto.link.proofs == 0
        advance(delay_ms - 1)
        assert not presto.check.due()
        advance(1)
        assert presto.check.due()
    assert presto.said("no route")
    assert presto.check.last_problem == "no route"


def test_a_manifest_with_a_bad_signature_is_a_failed_check():
    presto = Presto(("GET", response(body=signed(manifest_fields(), key="another"))))
    presto.run_check()
    assert presto.link.proofs == 0
    assert presto.check.failures == 1
    assert presto.said("signature")


def test_a_release_for_another_firmware_is_refused_and_still_counts_as_a_good_check():
    """The host answered, so a daily restart would mend nothing. The refusal goes into the report."""
    presto = Presto(manifest_answer(firmware="another"))
    presto.run_check()
    assert presto.link.proofs == PROOF_CHECKS
    assert presto.check.restart_wanted() is None
    assert "firmware" in presto.check.refusal
    assert presto.said("firmware")


def test_after_installs_that_failed_a_found_release_waits_longer_each_time():
    """Otherwise a release that cannot be installed would restart the Presto every few minutes for good."""
    for tries, wait_ms in enumerate(INSTALL_WAITS_MS + INSTALL_WAITS_MS[-1:], 1):
        presto = Presto(manifest_answer(), update_tries=tries)
        presto.run_check()
        assert presto.check.restart_wanted() is None, tries
        advance(wait_ms - 1)
        assert presto.check.restart_wanted() is None, tries
        advance(1)
        assert presto.check.restart_wanted() is not None, tries


def test_the_log_says_how_long_a_found_release_waits_and_why():
    presto = Presto(manifest_answer(), update_tries=2)
    presto.run_check()
    assert presto.messages == [f"update: release {SEQUENCE} waits 60 min; installs that failed so far: 2"]
    presto = Presto(manifest_answer())
    presto.run_check()
    assert presto.messages == []
    presto = Presto(manifest_answer(), update_tries=2)
    presto.check.request_check()
    presto.run_check()
    assert presto.messages == []


def test_a_command_checks_at_once_says_how_it_went_and_skips_the_wait():
    presto = Presto(manifest_answer(), same_answer(), update_tries=3)
    presto.run_check()
    assert presto.check.restart_wanted() is None
    presto.check.request_check()
    presto.run_check()
    assert presto.check.restart_wanted() is not None
    presto = Presto(manifest_answer(), same_answer(), highest=SEQUENCE)
    presto.run_check()
    presto.check.request_check()
    assert presto.check.due()
    presto.run_check()
    assert presto.said(f"nothing newer than release {SEQUENCE}"), presto.messages
    assert not presto.check.due()


def test_a_release_that_was_set_aside_gets_another_try_once_the_host_answers():
    presto = Presto(manifest_answer(), highest=SEQUENCE, waiting=SEQUENCE)
    presto.run_check()
    assert presto.check.restart_wanted() is not None


def test_a_manifest_that_no_longer_names_a_newer_release_ends_the_wait():
    presto = Presto(manifest_answer(), same_answer('"two"'), manifest_answer('"two"', sequence=OLD), update_tries=4)
    presto.run_check()
    advance(CHECK_INTERVAL_MS - 1_000)
    presto.check.request_check()
    presto.run_check()
    assert presto.check.restart_wanted() is None


def test_a_release_refused_for_its_date_is_taken_once_the_clock_is_right():
    """A Presto whose clock chip runs days behind sees today's release before it has the network's time. The manifest
    has not changed by the next check, and the answer has."""
    presto = Presto(manifest_answer(), manifest_answer())
    presto.now_s = SEQUENCE - 3 * 86_400
    presto.run_check()
    assert presto.said("refused"), presto.messages
    assert presto.check.refusal and presto.check.restart_wanted() is None
    presto.now_s = NOW_S
    advance(CHECK_INTERVAL_MS)
    presto.run_check()
    assert not presto.check.refusal
    assert presto.check.restart_wanted() is not None


def test_a_check_trusts_only_what_the_updater_will():
    """The updater runs before the trust bundle is there. A check that needed a root from the bundle would find a
    release, and restart for it again and again, without the updater ever reaching the host."""
    contexts = []
    bundle_context = object()

    def request(method, url, tls_context=None, **settings):
        contexts.append(tls_context)
        return (yield from presto.server(method, url, **settings))

    presto = Presto(manifest_answer(), same_answer())
    built_in = built_in_tls_context()
    context_before = web_tls_context()
    use_web_context(bundle_context)  # pyright: ignore[reportArgumentType] - only its identity matters
    try:
        for _ in range(2):
            run_steps(presto.check.check_steps(request), limit=50)
        assert web_tls_context() is bundle_context
    finally:
        use_web_context(context_before)
    assert len(contexts) == 2
    assert all(context is built_in for context in contexts), contexts


def test_the_log_and_the_report_leave_the_address_out():
    """UPDATE_URL is in secrets.py, and the log reaches a public broker until the config file loads."""
    presto = Presto(("GET", response(status=404)))
    presto.run_check()
    assert presto.said("the manifest answered 404"), presto.messages
    assert not presto.said(URL)
    assert URL not in presto.check.last_problem and URL not in presto.check.status_text()


def test_a_day_without_a_good_check_is_a_reason_to_restart():
    presto = Presto(manifest_answer(), highest=SEQUENCE)
    presto.run_check()
    advance(STALE_AFTER_MS - 1)
    assert presto.check.restart_wanted() is None
    advance(1)
    wanted = presto.check.restart_wanted()
    assert wanted is not None and wanted[0] == UPDATE and "24 h" in wanted[1], wanted


def test_an_address_with_nothing_published_yet_keeps_that_restart_away():
    """A 404 over verified TLS shows that the network works, and no restart publishes a release. A Presto that waits
    for its first one would otherwise restart every day."""
    presto = Presto(*(("GET", response(status=404)) for _ in range(30)))
    for _ in range(30):
        presto.run_check()
        assert presto.said("answered 404")
        advance(3_600_000)
        assert presto.check.restart_wanted() is None
    assert presto.check.failures == 30
    assert "404" in presto.check.status_text()
    assert presto.link.proofs == 0


def test_a_manifest_taken_away_keeps_it_away_too():
    presto = Presto(manifest_answer(), ("HEAD", response(status=404)), highest=SEQUENCE)
    presto.run_check()
    advance(STALE_AFTER_MS - 1)
    presto.run_check()
    advance(STALE_AFTER_MS - 1)
    assert presto.check.restart_wanted() is None
    advance(1)
    assert presto.check.restart_wanted() is not None


def test_any_other_answer_and_a_manifest_that_makes_no_sense_do_not():
    for answer in (("GET", response(status=500)), ("GET", response(status=403)), ("GET", response(body="{}"))):
        presto = Presto(answer, highest=SEQUENCE)
        advance(STALE_AFTER_MS - 1)
        presto.run_check()
        assert presto.check.failures == 1
        advance(1)
        assert presto.check.restart_wanted() is not None, answer


def test_good_checks_keep_that_restart_away_for_weeks():
    presto = Presto(manifest_answer(), *(same_answer() for _ in range(120)), highest=SEQUENCE)
    presto.run_check()
    for _ in range(120):
        advance(CHECK_INTERVAL_MS)
        assert presto.check.restart_wanted() is None
        presto.run_check()


def test_a_release_on_trial_that_could_not_install_itself_restarts_to_try_again():
    presto = Presto(manifest_answer(), sequence=SEQUENCE, standing="trial")
    presto.run_check()
    advance(REHEARSE_AGAIN_MS - 1)
    assert presto.check.restart_wanted() is None
    advance(1)
    assert presto.check.restart_wanted() is not None
    assert 3 * REHEARSE_AGAIN_MS < STALE_AFTER_MS


def test_a_release_on_trial_leaves_that_while_a_newer_one_waits_for_its_turn():
    """The updater would install the newer one at that start, however lately its last install failed, and the screen would
    go dark for it more often than INSTALL_WAITS_MS allows."""
    presto = Presto(manifest_answer(sequence=SEQUENCE + 9), sequence=SEQUENCE, standing="trial", update_tries=4)
    presto.run_check()
    assert presto.check.found is not None
    advance(REHEARSE_AGAIN_MS + 1)
    assert presto.check.restart_wanted() is None
    advance(INSTALL_WAITS_MS[3] - REHEARSE_AGAIN_MS)
    wanted = presto.check.restart_wanted()
    assert wanted is not None and str(SEQUENCE + 9) in wanted[1], wanted


def test_a_release_on_trial_that_has_installed_itself_does_not():
    presto = Presto(manifest_answer(), sequence=SEQUENCE, standing="trial", proofs=1)
    presto.run_check()
    advance(REHEARSE_AGAIN_MS + 1)
    assert presto.check.restart_wanted() is None


def test_a_release_that_has_proved_itself_restarts_once_to_be_confirmed():
    """Only the boot stage can write that down, at a start, and a power cut before then would lose the proofs. A Presto
    that somebody switches off every night would run out of starts with a release that works."""
    presto = Presto(manifest_answer(), sequence=SEQUENCE, standing="trial", proofs=PROOF_INSTALLS)
    presto.run_check()
    assert presto.check.restart_wanted() is None
    presto.link.proofs |= PROOF_RAN
    wanted = presto.check.restart_wanted()
    assert wanted is not None and wanted[0] == PLAIN and "confirm" in wanted[1], wanted
    presto = Presto(
        manifest_answer(), sequence=SEQUENCE, standing="confirmed", proofs=PROOF_INSTALLS | PROOF_RAN | PROOF_CHECKS
    )
    presto.run_check()
    assert presto.check.restart_wanted() is None


def test_a_proved_release_that_finds_a_newer_one_restarts_for_that():
    """The note of that restart carries the proofs as well, so one restart does for both."""
    presto = Presto(manifest_answer(), sequence=OLD, standing="trial", proofs=PROOF_INSTALLS | PROOF_RAN)
    presto.run_check()
    wanted = presto.check.restart_wanted()
    assert wanted is not None and wanted[0] == UPDATE, wanted
