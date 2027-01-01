"""Where a release starts. The boot stage calls `start()` with its link, and `src/main.py` without one.

The updater goes first, because it writes to the flash, which nothing may do once the application has started the
display. The application is imported only after it. So a release whose application cannot even be imported can still
fetch the release that mends it, and an updater that cannot be imported still leaves the readings on the screen.

The application mounts the microSD card first thing, for its log. One that cannot be imported never gets that far, so
the card is mounted here then, and the boot stage can leave its crash file there for the next release to report.
"""

from miasma.boot_link import connect, feed
from miasma.console import log

TYPE_CHECKING = False
if TYPE_CHECKING:
    from boot_stage.start import BootLink

# The Presto compiles the application from its source, which takes about ten seconds, and nothing can feed the watchdog
# inside one import. So the application loads in these parts, with a feed after each. host/test_start_up.py weighs them.
APPLICATION_PARTS = (
    "miasma.sensor_check",
    "miasma.monitor",
    "miasma.network_service",
    "miasma.engineering_views",
    "miasma.ui",
)


def _mount_card_for_crash_file() -> None:
    """Mount the microSD card, if there is one. Nothing may hide the error that the boot stage is about to get."""
    feed()
    try:
        from miasma.storage import mount_sd_card

        mount_sd_card()
    except Exception as error:  # noqa: BLE001 - see the docstring
        log(f"storage: no card for the crash file: {type(error).__name__}: {error}")


def start(link: "BootLink | None" = None) -> None:
    """Run Miasma, until the power goes or something fails."""
    connect(link)
    feed()
    if link is not None:
        try:
            from miasma.updater import update_from_secrets

            update_from_secrets(link)
        except Exception as error:  # noqa: BLE001 - the application must start, whatever is wrong with the updater
            log(f"update: the updater failed: {type(error).__name__}: {error}")
        feed()
    try:
        for name in APPLICATION_PARTS:
            __import__(name)
            feed()
        from miasma.app import run
    except Exception:
        _mount_card_for_crash_file()
        raise
    feed()
    run(boot_count=None if link is None else link.boot_count)
