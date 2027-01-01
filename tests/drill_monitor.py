"""What the releases of host/test_fire_drills.py hold in place of `miasma.app`: a monitor without sensors or a display.

It checks for updates, restarts for one and ends a trial that has run out of time through the same calls as the real
one, `miasma.network_service` and `miasma.app`, but in a loop that goes round every ten seconds.
"""

import time

from miasma import boot_link
from miasma.before_restart import restart_out_of_time
from miasma.card_log import CardLog
from miasma.console import log
from miasma.credentials import update_credentials
from miasma.manifest import running_firmware
from miasma.storage import forbid_flash_writes
from miasma.update_check import UpdateCheck


def run(boot_count: "int | None" = None):
    forbid_flash_writes()
    link = boot_link.current()
    updates = update_credentials()
    assert link is not None and updates is not None
    check = UpdateCheck(link, updates[0], updates[1], running_firmware(), wall_clock=lambda: 1_800_000_000)
    boot_link.monitor_started()
    while True:
        boot_link.feed()
        if boot_link.out_of_time():
            restart_out_of_time(CardLog(), None)
        if check.due():
            try:
                for _ in check.check_steps():
                    boot_link.feed()
            except (OSError, ValueError) as error:
                check.check_failed(str(error))
            else:
                check.check_succeeded()
        wanted = check.restart_wanted()
        if wanted is not None:
            log(f"drill: restarting {wanted[1]}")
            boot_link.restart(wanted[0], 1_800_000_000)
        time.sleep_ms(10_000)
