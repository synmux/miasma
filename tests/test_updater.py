"""Tests for miasma.updater: fetching, installing and rehearsing a release before the display starts."""

import os

import machine
from fake_boot_link import FakeBootLink, while_linked
from fake_chip import outcome
from fake_clock import advance, now_ms
from fake_http_server import FakeHttpServer, response
from fake_wlan import STAT_GOT_IP, STAT_NO_AP_FOUND, FakeWlan
from power_cut_flash import PowerCutFlash
from sample_release import FILES, FIRMWARE, KEY, SEQUENCE, manifest_fields, pack_of, signed

from miasma.boot_link import PROOF_INSTALLS, TRY_RELEASE, UPDATE
from miasma.connection import NetworkError
from miasma.http_client import RESPONSE_TIMEOUT_MS, http_request
from miasma.local_time import civil_from_epoch
from miasma.manifest import MAX_MANIFEST_BYTES
from miasma.network_time import NetworkTime
from miasma.updater import JOIN_LIMIT_MS, PACK_TIMEOUT_MS, update_if_needed

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

MANIFEST_URL = "https://updates.example.org/bench/manifest.json"
PACK_URL = f"https://updates.example.org/packs/{SEQUENCE}.gz"
OLD = SEQUENCE - 1_000
NOW_S = SEQUENCE + 3_600


def good_manifest():
    return ("GET", response(body=signed(manifest_fields())))


def good_pack():
    return ("GET", response(body=pack_of()))


class Bench:
    """A Presto with release OLD running, joined to a network whose server gives the scripted answers."""

    def __init__(self, *answers, flash: "PowerCutFlash | None" = None, **link_settings):
        self.flash = PowerCutFlash() if flash is None else flash
        self.root = self.flash.mount() + "/"
        link_settings.setdefault("sequence", OLD)
        link_settings.setdefault("last_end", "restarted")
        link_settings.setdefault("last_reason", UPDATE)
        self.link = FakeBootLink(root=self.root, **link_settings)
        # Anything that answers as `http_request()` does.
        self.server: "Callable" = FakeHttpServer(*answers, steps_per_request=3)
        self.wlan = FakeWlan()
        self.wlan.script_join((1_000, STAT_GOT_IP))
        self.messages = []
        self.time_answers = [NOW_S * 1000]
        self.credentials: "dict[str, tuple[str, str] | None]" = {
            "wifi": ("network", "password"),
            "updates": (MANIFEST_URL, KEY),
        }

    def ask_time(self, host: str, addresses):
        yield
        answer = self.time_answers.pop(0) if self.time_answers else NetworkError(f"no answer from {host}")
        if isinstance(answer, Exception):
            raise answer
        return answer

    @property
    def requests(self) -> list:
        return self.server.requests  # pyright: ignore[reportFunctionMemberAccess] - asked for only when it is the fake

    def start(self) -> str:
        """Run the updater as one start of the Presto does, and say how it ended: "returned" or "reset"."""
        return while_linked(
            self.link,
            lambda: outcome(
                lambda: update_if_needed(
                    self.link,  # pyright: ignore[reportArgumentType] - a stand-in for the BootLink
                    wifi=self.credentials["wifi"],
                    updates=self.credentials["updates"],
                    open_wifi=lambda: self.wlan,
                    request=self.server,
                    network_time=NetworkTime(addresses=object(), query=self.ask_time),
                    firmware=FIRMWARE,
                    report=self.messages.append,
                )
            ),
        )

    def release_names(self) -> list:
        try:
            return sorted(os.listdir(self.root + "releases"))
        except OSError:
            return []

    def file_content(self, path: str) -> bytes:
        with open(f"{self.root}releases/{SEQUENCE}/{path}", "rb") as release_file:
            return release_file.read()

    def said(self, text: str) -> bool:
        return any(text in message for message in self.messages)


def test_a_newer_release_is_installed_and_put_on_trial():
    bench = Bench(good_manifest(), good_pack())
    assert bench.start() == "reset"
    assert bench.link.restarts == [(TRY_RELEASE, SEQUENCE)]
    assert bench.release_names() == [str(SEQUENCE)]
    for path, content in FILES:
        assert bench.file_content(path) == content, path
    assert [request[:2] for request in bench.requests] == [("GET", MANIFEST_URL), ("GET", PACK_URL)]
    assert bench.requests[0][2] == MAX_MANIFEST_BYTES
    assert bench.requests[1][2] == len(pack_of())


def test_the_pack_gets_longer_than_other_downloads():
    bench = Bench(good_manifest(), good_pack())
    bench.start()
    assert bench.server.timeouts_ms == [RESPONSE_TIMEOUT_MS, PACK_TIMEOUT_MS]  # pyright: ignore[reportFunctionMemberAccess] - it is the fake
    assert PACK_TIMEOUT_MS >= 180_000


def test_the_clock_is_set_before_the_first_request():
    """mbedtls checks each certificate's dates, and the chip's clock says 2021 after a reset."""
    bench = Bench(good_manifest(), good_pack())
    bench.start()
    year, month, day = civil_from_epoch(NOW_S)[:3]
    assert machine.RTC().datetime()[:3] == (year, month, day)


def test_without_network_time_the_clock_takes_the_time_that_the_monitor_sent():
    """A router that lets no NTP through must not stop updates. The monitor had the time from the DS3231."""
    bench = Bench(good_manifest(), good_pack(), last_argument=NOW_S)
    bench.time_answers = []
    assert bench.start() == "reset"
    assert bench.link.restarts == [(TRY_RELEASE, SEQUENCE)]
    assert machine.RTC().datetime()[:3] == civil_from_epoch(NOW_S)[:3]


def test_without_any_time_the_clock_takes_the_releases_own_which_cannot_be_later():
    bench = Bench(good_manifest(), sequence=SEQUENCE, last_end="crashed", last_reason=0)
    bench.time_answers = []
    assert bench.start() == "returned"
    assert machine.RTC().datetime()[:3] == civil_from_epoch(SEQUENCE)[:3]


def test_an_ordinary_start_does_not_touch_the_network():
    for settings in (
        {"last_end": "power lost", "last_reason": 0},
        {"last_end": "restarted", "last_reason": 0},
        {"last_end": "interrupted", "last_reason": 0},
        {"last_end": "power lost", "last_reason": 0, "standing": "factory"},
    ):
        bench = Bench(**settings)
        assert bench.start() == "returned"
        assert bench.wlan.connect_calls == [], settings
        assert bench.messages == []


def test_a_start_after_a_crash_or_a_hang_checks_first():
    for last_end in ("crashed", "hung"):
        bench = Bench(good_manifest(), good_pack(), last_end=last_end, last_reason=0)
        assert bench.start() == "reset"
        assert bench.link.restarts == [(TRY_RELEASE, SEQUENCE)]


def test_a_release_on_trial_installs_itself_again_and_proves_that_it_can():
    bench = Bench(good_manifest(), good_pack(), sequence=SEQUENCE, standing="trial", last_reason=TRY_RELEASE)
    os.mkdir(bench.root + "releases")
    os.mkdir(f"{bench.root}releases/{SEQUENCE}")
    assert bench.start() == "returned"
    assert bench.link.proofs == PROOF_INSTALLS
    assert bench.release_names() == [str(SEQUENCE)]


def test_a_release_on_trial_that_has_proved_it_starts_at_once():
    bench = Bench(sequence=SEQUENCE, standing="trial", last_end="power lost", last_reason=0)
    bench.link.proofs = PROOF_INSTALLS
    assert bench.start() == "returned"
    assert bench.wlan.connect_calls == []


def test_a_release_on_trial_whose_pack_does_not_install_proves_nothing():
    bench = Bench(
        good_manifest(),
        ("GET", response(body=pack_of()[:-1] + b"x")),
        sequence=SEQUENCE,
        standing="trial",
        last_reason=TRY_RELEASE,
    )
    assert bench.start() == "returned"
    assert bench.link.proofs == 0
    assert bench.said("failed")


def test_what_a_power_cut_left_of_a_rehearsal_takes_no_room_from_the_next():
    """Otherwise a flash with room for one release on top would fail every rehearsal from then on."""
    bench = Bench(good_manifest(), good_pack(), sequence=SEQUENCE, standing="trial")
    partial = f"{bench.root}releases/{SEQUENCE}.partial"
    os.mkdir(bench.root + "releases")
    os.mkdir(partial)
    block_bytes, _, _, free_blocks = os.statvfs(bench.root)[:4]
    with open(partial + "/half.bin", "wb") as half_file:
        for _ in range(free_blocks - 8):
            half_file.write(bytes(block_bytes))
    bench.start()
    assert bench.link.proofs == PROOF_INSTALLS, bench.messages
    assert bench.release_names() == []


def test_a_release_on_trial_makes_way_for_a_newer_one():
    bench = Bench(good_manifest(), good_pack(), standing="trial", last_reason=TRY_RELEASE)
    assert bench.start() == "reset"
    assert bench.link.restarts == [(TRY_RELEASE, SEQUENCE)]


def test_nothing_newer_means_nothing_to_do():
    bench = Bench(good_manifest(), highest=SEQUENCE)
    assert bench.start() == "returned"
    assert len(bench.requests) == 1
    assert bench.release_names() == []


def test_a_release_set_aside_that_is_still_whole_needs_no_second_download():
    bench = Bench(good_manifest(), good_pack())
    bench.start()
    again = Bench(good_manifest(), flash=bench.flash, highest=SEQUENCE, waiting=SEQUENCE)
    again.link.keep = (OLD, SEQUENCE)
    assert again.start() == "reset"
    assert again.link.restarts == [(TRY_RELEASE, SEQUENCE)]
    assert len(again.requests) == 1


def test_a_finished_release_that_reads_back_wrong_is_installed_afresh():
    bench = Bench(good_manifest(), good_pack())
    os.mkdir(bench.root + "releases")
    os.mkdir(f"{bench.root}releases/{SEQUENCE}")
    with open(f"{bench.root}releases/{SEQUENCE}/LICENSE", "wb") as damaged:
        damaged.write(b"gnawed")
    assert bench.start() == "reset"
    assert bench.file_content("LICENSE") == FILES[0][1]


def test_an_install_first_deletes_every_release_that_the_boot_stage_no_longer_needs():
    bench = Bench(good_manifest(), good_pack())
    os.mkdir(bench.root + "releases")
    for name in (str(OLD), str(OLD - 500), f"{SEQUENCE}.partial"):
        os.mkdir(f"{bench.root}releases/{name}")
    assert bench.start() == "reset"
    assert bench.release_names() == [str(OLD), str(SEQUENCE)]


def refusal(*answers) -> Bench:
    bench = Bench(*answers)
    assert bench.start() == "returned"
    assert bench.link.restarts == []
    assert bench.release_names() == [], bench.release_names()
    return bench


def test_a_manifest_that_the_presto_refuses_installs_nothing():
    for body, reason in (
        (signed(manifest_fields(), key="another key"), "signature"),
        (signed(manifest_fields(firmware="another")), "firmware"),
        (signed(manifest_fields(sequence=NOW_S + 90_000)), "a day ahead"),
    ):
        assert refusal(("GET", response(body=body))).said(reason)


def test_a_pack_that_is_not_the_manifests_installs_nothing():
    assert refusal(good_manifest(), ("GET", response(body=pack_of()[:100]))).said("bytes")
    missing_pack = refusal(good_manifest(), ("GET", response(status=404)))
    assert missing_pack.said("the pack answered 404")
    assert not missing_pack.said("://")
    no_manifest = refusal(("GET", response(status=404)))
    assert no_manifest.said("the manifest answered 404")
    assert not no_manifest.said("://")
    assert refusal(("GET", response(status=503))).said("503")
    assert refusal(good_manifest(), ("GET", NetworkError("the connection closed half-way"))).said("half-way")


def test_without_wifi_the_monitor_starts_after_a_while():
    bench = Bench(good_manifest())
    bench.wlan = FakeWlan()
    started = now_ms()
    assert bench.start() == "returned"
    assert JOIN_LIMIT_MS <= now_ms() - started <= JOIN_LIMIT_MS + 5_000
    assert bench.said("no Wi-Fi")


def test_a_join_that_fails_is_tried_again():
    bench = Bench(good_manifest(), good_pack())
    bench.wlan = FakeWlan()
    bench.wlan.script_join((700, STAT_NO_AP_FOUND))
    bench.wlan.script_join((1_000, STAT_GOT_IP))
    assert bench.start() == "reset"
    assert len(bench.wlan.connect_calls) == 2


def test_a_link_lost_during_the_download_ends_the_try():
    bench = Bench(good_manifest())
    server = bench.server

    def losing_request(*arguments, **settings):
        bench.wlan.drop_link()
        while True:
            yield

    bench.server = lambda *arguments, **settings: (
        server(*arguments, **settings) if arguments[1] == MANIFEST_URL else losing_request()
    )
    assert bench.start() == "returned"
    assert bench.said("lost")


def test_the_updater_leaves_no_wifi_connection_behind():
    """The application joins by itself, and its Wi-Fi link starts from a station that is not joined."""
    bench = Bench(good_manifest(), highest=SEQUENCE)
    bench.start()
    assert bench.wlan.disconnect_count == 1


def test_updates_are_off_without_their_credentials():
    for name in ("wifi", "updates"):
        bench = Bench()
        bench.credentials[name] = None
        assert bench.start() == "returned"
        assert bench.wlan.connect_calls == []
        assert bench.said("off")


def test_an_address_that_makes_no_sense_stays_out_of_the_log():
    """It comes from secrets.py, and the outcome goes out over MQTT."""
    for address in ("https://updates.example.org:port/m.json", "https:///m.json"):
        bench = Bench()
        bench.server = http_request
        bench.credentials["updates"] = (address, KEY)
        assert bench.start() == "returned"
        assert bench.said("URL: 'the manifest'"), bench.messages
        assert not bench.said(address), bench.messages


def test_nothing_that_goes_wrong_reaches_the_boot_stage():
    bench = Bench(("GET", MemoryError("memory allocation failed")))
    assert bench.start() == "returned"
    assert bench.said("MemoryError")


def hung_in_the_updater() -> Bench:
    """A Presto whose updater has just hung, as it would if a handshake never came back."""
    bench = Bench()
    names_at_the_hang = []

    def hangs(method, url, **settings):
        names_at_the_hang.extend(os.listdir(bench.root))
        advance(60_000)
        yield

    bench.server = hangs
    try:
        bench.start()
    except AssertionError as error:
        assert "watchdog" in str(error)
    else:
        raise AssertionError("the watchdog did not go off")
    # The chip's reset runs no `finally`, and the fake's does. So put back the files that it took away.
    for name in names_at_the_hang:
        if name not in os.listdir(bench.root):
            with open(bench.root + name, "w"):
                pass
    bench.link.last_end = "hung"
    bench.link.last_reason = 0
    return bench


def test_after_a_hang_in_the_updater_the_monitor_gets_a_start_of_its_own():
    """Otherwise a factory release whose updater hangs would never show a single reading again."""
    bench = hung_in_the_updater()
    calls_before = len(bench.wlan.connect_calls)
    bench.link.watchdog = machine.WDT(timeout=16_000)
    assert bench.start() == "returned"
    assert len(bench.wlan.connect_calls) == calls_before
    assert bench.said("skipped")


def test_the_start_after_that_checks_again():
    bench = hung_in_the_updater()
    bench.link.watchdog = machine.WDT(timeout=16_000)
    bench.start()
    bench.server = FakeHttpServer(good_manifest(), good_pack())
    bench.wlan.script_join((1_000, STAT_GOT_IP))
    bench.time_answers = [NOW_S * 1000]
    assert bench.start() == "reset"
    assert bench.link.restarts == [(TRY_RELEASE, SEQUENCE)]


def test_a_restart_for_an_update_runs_it_even_after_a_hang():
    """The monitor asked, so it has had its start."""
    bench = hung_in_the_updater()
    bench.link.watchdog = machine.WDT(timeout=16_000)
    bench.link.last_end, bench.link.last_reason = "restarted", UPDATE
    bench.server = FakeHttpServer(good_manifest(), good_pack())
    bench.wlan.script_join((1_000, STAT_GOT_IP))
    bench.time_answers = [NOW_S * 1000]
    assert bench.start() == "reset"


def test_the_outcome_is_kept_for_the_report():
    from miasma import boot_link

    bench = Bench(good_manifest(), highest=SEQUENCE)
    bench.start()
    assert str(SEQUENCE) in boot_link.update_outcome, boot_link.update_outcome
    bench = Bench(("GET", response(status=503)))
    bench.start()
    assert "503" in boot_link.update_outcome
    bench = Bench(last_reason=0)
    bench.start()
    assert boot_link.update_outcome == ""
