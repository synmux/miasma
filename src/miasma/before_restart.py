"""What Miasma saves before the Presto restarts, so that the log on the microSD card says why it did.

The card log writes every few seconds, so a restart that does not wait for it loses the lines since the last write,
and those are the ones that matter. That can happen in three ways that leave Miasma time to act. It restarts itself, for
a command or an update. A release on trial runs out of time, and the boot stage leaves it up to 16 s to finish, as
`miasma.boot_link.out_of_time()` explains. Or Miasma crashes, and the boot stage resets the Presto after that. A hang
leaves no time, and its last lines are lost.

Nothing here may stop or hold up the restart itself. A card that is missing, full or broken fails within the limits of
`miasma.sd_card`, and the watchdog ends whatever lasts too long.
"""

import gc

from miasma import boot_link
from miasma.console import drain, log
from miasma.release_report import proof_names

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

    from miasma.card_log import CardLog


def _attempt(what: str, job: "Callable[[], object]") -> None:
    """Run `job`, and log that Miasma could not do `what` if it fails. Never raises, because what comes next matters
    more, and a full heap can fail the log line too."""
    try:
        job()
    except Exception as error:  # noqa: BLE001 - see the docstring
        try:
            log(f"before the restart: could not {what}: {type(error).__name__}: {error}")
        except Exception:  # noqa: BLE001, S110 - see the docstring
            pass


def finish_before_restart(card_log: "CardLog", say_goodbye: "Callable[[], object] | None") -> None:
    """Save the card log, then send what the log relay holds and end the MQTT session with `say_goodbye`, or skip that
    when it is None because the network is off. A failure is logged and stops nothing, so the restart always follows.

    The card goes first. A broker that takes nothing can hold up one `send()` for 10 s, and when a trial has run out the
    watchdog is counting. It goes again afterwards, for the lines that the goodbye logged."""
    drain()
    _attempt("save the log", card_log.flush_everything)
    if say_goodbye is not None:
        _attempt("end the MQTT session", say_goodbye)
        _attempt("save the log", card_log.flush_everything)
    drain()


def _log_end_of_trial() -> None:
    link = boot_link.current()
    if link is None:
        return
    unproven = ", ".join(proof_names(boot_link.ALL_PROOFS & ~link.proofs))
    if unproven:
        log(f"update: release {link.sequence} has used up its time on trial, so it goes; unproven: {unproven}")
    else:
        log(f"update: release {link.sequence} has proved itself just in time; restarting to confirm it")


def restart_out_of_time(card_log: "CardLog", say_goodbye: "Callable[[], object] | None") -> None:
    """Restart because this release has used up its time on trial, after saving the log and what it still had to prove.
    Never returns. The boot stage has already written down that the trial is over, so nothing here can change that."""
    _attempt("log why", _log_end_of_trial)
    finish_before_restart(card_log, say_goodbye)
    boot_link.restart()


def save_log_after_crash(card_log: "CardLog", error: Exception) -> None:
    """Save the lines that led to a crash, and the crash itself. Never raises, because the boot stage needs `error`. It
    writes that down by itself, in /sd/crash.txt, but only its last line."""

    def log_crash():
        log(f"crashed: {type(error).__name__}: {error}")

    boot_link.stop_feeding()
    # The crash may have been a full heap.
    gc.collect()
    _attempt("log the crash", log_crash)
    drain()
    _attempt("save the log", card_log.flush_everything)
