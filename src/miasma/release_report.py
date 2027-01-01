"""What the Presto says about its releases, because nobody can see its screen or its console from a distance.

`miasma.telemetry` sends `fields()` with every message, the engineering screen's system tab shows the same, and the log
starts with `log_lines()`. They name the release that runs and how far it is trusted, how the last run ended, what the
updater did before the display started, why updates do not come if they do not, and the last release that the boot
stage rejected, with the last line of the crash file that the boot stage leaves on the microSD card.

The card keeps that file until the next crash, and a hang leaves none. So the line counts only if it names the release
that runs or the one rejected last. Any other would look like the reason for what happened since.
"""

from micropython import const

from miasma import boot_link
from miasma.boot_link import PROOF_CHECKS, PROOF_INSTALLS, PROOF_RAN, TRIAL
from miasma.credentials import UPDATES_OFF

TYPE_CHECKING = False
if TYPE_CHECKING:
    from boot_stage.start import BootLink

    from miasma.update_check import UpdateCheck

# Where the boot stage puts the last line of a crash, behind the sequence of the release that crashed.
CRASH_PATH = "/sd/crash.txt"
MAX_CRASH_CHARACTERS = const(200)

_PROOFS = ((PROOF_INSTALLS, "installs"), (PROOF_RAN, "ran"), (PROOF_CHECKS, "checks"))


def proof_names(proofs: int) -> "list[str]":
    """Return the names of the proofs in `proofs`, a sum of `miasma.boot_link`'s PROOF_ constants."""
    return [name for proof, name in _PROOFS if proofs & proof]


def read_last_crash(card_mounted: bool, path: str = CRASH_PATH) -> "str | None":
    """Return the first line of the crash file, or None when there is no card or no file that can be read."""
    if not card_mounted:
        return None
    try:
        with open(path, "rb") as crash_file:
            line = crash_file.read(MAX_CRASH_CHARACTERS).split(b"\n")[0]
        return line.decode().strip() or None
    except (OSError, UnicodeError):
        return None


def _crash_that_still_matters(link: "BootLink | None", last_crash: "str | None") -> "str | None":
    """Return `last_crash` if the release that it names is the one that runs or the last one rejected, or else None."""
    if link is None or last_crash is None:
        return None
    sequences = [link.sequence]
    if link.rejected is not None:
        sequences.append(link.rejected["sequence"])
    return last_crash if last_crash.split(" ")[0] in [str(sequence) for sequence in sequences] else None


class ReleaseReport:
    """`link` is the boot stage's, or None under `just run`, and `update_check` is None while updates are off."""

    def __init__(self, link: "BootLink | None", last_crash: "str | None", update_check: "UpdateCheck | None"):
        self.link = link
        self.last_crash = _crash_that_still_matters(link, last_crash)
        self.update_check = update_check

    def fields(self) -> "dict | None":
        """The report as JSON takes it, or None without a boot stage. A release on trial adds `proved`, the proofs that
        it has brought so far."""
        link = self.link
        if link is None:
            return None
        check = self.update_check
        problem = UPDATES_OFF if check is None else check.last_problem or check.refusal or None
        fields = {
            "sequence": link.sequence,
            "standing": link.standing,
            "last_run": link.last_end,
            "last_install": boot_link.update_outcome or None,
            "last_crash": self.last_crash,
            "update_problem": problem,
            "waiting": link.waiting or None,
            "rejected": link.rejected,
        }
        if link.standing == TRIAL:
            fields["proved"] = proof_names(link.proofs)
        return fields

    def log_lines(self) -> "list[str]":
        """What the log says once at the start, now that the card and MQTT get a copy."""
        link = self.link
        if link is None:
            return ["release: none, because Miasma runs without its boot stage"]
        lines = [f"release: {link.sequence}, {link.standing}, boot {link.boot_count}; the last run: {link.last_end}"]
        if boot_link.update_outcome:
            lines.append(f"update: before the display: {boot_link.update_outcome}")
        if link.rejected is not None:
            lines.append(f"release: {link.rejected['sequence']} was rejected: {link.rejected['reason']}")
        if self.last_crash is not None:
            lines.append(f"release: the last crash on the card: {self.last_crash}")
        # A check that fails later logs that itself.
        if self.update_check is None:
            lines.append(f"update: {UPDATES_OFF}")
        return lines
