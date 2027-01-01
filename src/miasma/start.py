"""Where a release starts. The boot stage calls `start()` with its link, and `src/main.py` without one.

The updater goes first, because it writes to the flash, which nothing may do once the application has started the
display. The application is imported only after it. So a release whose application cannot even be imported can still
fetch the release that mends it, and an updater that cannot be imported still leaves the readings on the screen.
"""

from miasma.boot_link import connect, feed
from miasma.console import log

TYPE_CHECKING = False
if TYPE_CHECKING:
    from boot_stage.start import BootLink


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
    from miasma.app import run

    feed()
    run(boot_count=None if link is None else link.boot_count)
