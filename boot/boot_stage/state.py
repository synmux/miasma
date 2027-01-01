"""Which release the Presto starts: the boot stage's rules, and the state file that they run on.

At each start the boot stage loads a `BootState`, tells it how the last run ended with `take_in()`, asks it for a release
with `choose()`, and saves it. Everything here is arithmetic on a few numbers, so the tests can live through any run of
crashes, power cuts and updates without a Presto.

A release is known by its sequence, the Unix time at which it was built. Sequence 0 means the factory release, whose
own sequence comes from the file that `just deploy` stamps.

An installed release starts on trial. It is confirmed once its runs have brought every proof in ALL_PROOFS, and
rejected after MAX_CRASHES crashes or hangs, or MAX_TRIAL_STARTS starts for any reason. A trial that has run for
TRIAL_LIMIT_S without proving itself is set aside instead, because the usual cause is the internet and not the release.
The old release may then ask for it again, until MAX_TRIAL_TRIES tries have failed. A confirmed release is rejected
after MAX_CRASHES crashes or hangs in a row, with no run of STEADY_RUN_S in between, and the one confirmed before it
takes over. The factory release is never rejected, because nothing sits below it. No release that was rejected goes on
trial again, because only a sequence above every one tried so far may, or the one set aside.
"""

import json

from micropython import const

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

STATE_FORMAT = const(1)

MAX_CRASHES = const(3)
MAX_TRIAL_STARTS = const(10)
MAX_TRIAL_TRIES = const(3)
# A run this long breaks a confirmed release's row of crashes. So much time in the monitor is one of the proofs that a
# release on trial owes.
STEADY_RUN_S = const(600)
# How long a release may run on trial, over all its runs, before it is set aside.
TRIAL_LIMIT_S = const(86_400)

# What a release on trial has to prove, as bits. Its own updater installed its own pack again, its monitor ran for
# STEADY_RUN_S, and its monitor checked the manifest.
PROOF_INSTALLS = const(1)
PROOF_RAN = const(2)
PROOF_CHECKS = const(4)
ALL_PROOFS = const(7)

# How a run ended.
CRASHED = "crashed"  # The boot stage caught an exception.
HUNG = "hung"  # The watchdog reset the chip.
RESTARTED = "restarted"  # The release asked for a restart.
INTERRUPTED = "interrupted"  # Ctrl-C from a computer.
POWER_LOST = "power lost"  # The power went, or someone pressed the reset button. Nothing else is known.
RUN_ENDS = (CRASHED, HUNG, RESTARTED, INTERRUPTED, POWER_LOST)

# Why a release asked for a restart.
PLAIN = const(0)
UPDATE = const(1)  # To install an update before the display starts.
TRY_RELEASE = const(2)  # To start the release whose sequence comes with it, which the updater has just installed.

# What a release is when it starts.
FACTORY = "factory"
TRIAL = "trial"
CONFIRMED = "confirmed"

_COUNTS = ("confirmed", "previous", "crashes", "highest", "update_tries")


class RunEnd:
    """How the last run ended: its kind, from RUN_ENDS, and what the note it left says.

    `sequence` is the release that ran, `seconds` how long it ran, `proofs` the proofs it brought. For RESTARTED,
    `reason` says why, and `argument` names the release to try when the reason is TRY_RELEASE.
    """

    def __init__(
        self, kind: str, sequence: int = 0, seconds: int = 0, proofs: int = 0, reason: int = PLAIN, argument: int = 0
    ):
        if kind not in RUN_ENDS:
            raise ValueError(f"a run cannot end as {kind!r}")
        self.kind = kind
        self.sequence = sequence
        self.seconds = seconds
        self.proofs = proofs
        self.reason = reason
        self.argument = argument

    @property
    def failed(self) -> bool:
        return self.kind in (CRASHED, HUNG)


class BootState:
    """What the boot stage remembers between starts."""

    def __init__(self, factory: int):
        # The factory release's sequence. A state file for another factory release counts for nothing.
        self.factory = factory
        # The release that proved itself last, and the one before it. 0 is the factory release.
        self.confirmed = 0
        self.previous = 0
        # How often the confirmed release has crashed or hung in a row.
        self.crashes = 0
        # The highest sequence that has been on trial, or the factory release's own.
        self.highest = factory
        # How many restarts for an update have brought no release since the last power cut, which the updater's waits
        # grow with.
        self.update_tries = 0
        # {"sequence", "starts", "crashes", "seconds", "proofs", "tries"} of the release on trial.
        self.trial: "dict[str, int] | None" = None
        # {"sequence", "tries"} of a release set aside unproven.
        self.waiting: "dict[str, int] | None" = None
        # {"sequence", "reason"} of the last release rejected, for the report only.
        self.rejected: "dict | None" = None

    @classmethod
    def load(cls, text: "str | None", factory: int, report: "Callable[[str], object]") -> "BootState":
        """Return the state in `text`, or a fresh one when there is none, when it makes no sense, or when it belongs to
        another factory release, which is how a fresh `just deploy` starts again from its own release."""
        state = cls(factory)
        if text is None:
            return state
        try:
            state._fill(json.loads(text))
        except (KeyError, TypeError, ValueError) as error:
            report(f"boot: starting afresh, because the state file is no use: {type(error).__name__}: {error}")
            return cls(factory)
        return state

    def _fill(self, saved):
        if not isinstance(saved, dict) or saved["format"] != STATE_FORMAT:
            raise ValueError("not this format")
        if _count(saved, "factory") != self.factory:
            raise ValueError("it belongs to another factory release")
        for name in _COUNTS:
            setattr(self, name, _count(saved, name))
        self.trial = _counts(saved["trial"], ("sequence", "starts", "crashes", "seconds", "proofs", "tries"))
        self.waiting = _counts(saved["waiting"], ("sequence", "tries"))
        rejected = saved["rejected"]
        if rejected is not None:
            self.rejected = {"sequence": _count(rejected, "sequence"), "reason": str(rejected["reason"])}

    def to_text(self) -> str:
        saved = {"format": STATE_FORMAT, "factory": self.factory}
        for name in _COUNTS:
            saved[name] = getattr(self, name)
        for name in ("trial", "waiting", "rejected"):
            saved[name] = getattr(self, name)
        return json.dumps(saved, separators=(",", ":"))

    def take_in(self, end: RunEnd, installed: "Callable[[int], bool]") -> None:
        """Bring the state up to date with how the last run ended. `installed` says whether a release is on the flash."""
        trial = self.trial
        if trial is not None and trial["sequence"] == end.sequence:
            self._take_in_trial_run(trial, end)
        elif end.sequence == self.confirmed and self.confirmed:
            self._take_in_confirmed_run(end)
        if end.kind == POWER_LOST:
            self.crashes = 0
            self.update_tries = 0
        elif end.kind == RESTARTED:
            if end.reason == UPDATE:
                self.update_tries += 1
            elif end.reason == TRY_RELEASE:
                self._begin_trial(end.argument, installed)

    def _take_in_trial_run(self, trial: "dict[str, int]", end: RunEnd) -> None:
        trial["proofs"] |= end.proofs
        trial["seconds"] += end.seconds
        # Later releases may bring proofs that this boot stage has no name for.
        if trial["proofs"] & ALL_PROOFS == ALL_PROOFS:
            self.previous = self.confirmed
            self.confirmed = trial["sequence"]
            self.crashes = 0
            self.trial = None
            self._take_in_confirmed_run(end)
            return
        if end.failed:
            trial["crashes"] += 1
            if trial["crashes"] >= MAX_CRASHES:
                self._reject_trial(trial, end.kind)
                return
        if trial["seconds"] >= TRIAL_LIMIT_S:
            tries = trial["tries"] + 1
            if tries >= MAX_TRIAL_TRIES:
                self._reject_trial(trial, f"unproven after {tries} tries of a day each")
            else:
                self.waiting = {"sequence": trial["sequence"], "tries": tries}
                self.trial = None

    def _take_in_confirmed_run(self, end: RunEnd) -> None:
        if not end.failed:
            self.crashes = 0
            return
        self.crashes = 1 if end.seconds >= STEADY_RUN_S else self.crashes + 1
        if self.crashes >= MAX_CRASHES:
            self._reject_confirmed(end.kind)

    def accepts(self, sequence: int) -> bool:
        """Whether the release `sequence` may go on trial: one above every release tried so far, or the one set
        aside."""
        return sequence > self.highest or self._tries(sequence) > 0

    def _tries(self, sequence: int) -> int:
        """Return how many tries the release `sequence` has used up, if it is the one set aside."""
        waiting = self.waiting
        return waiting["tries"] if waiting is not None and waiting["sequence"] == sequence else 0

    def _begin_trial(self, sequence: int, installed: "Callable[[int], bool]") -> None:
        if not self.accepts(sequence) or not installed(sequence):
            return
        tries = self._tries(sequence)
        self.trial = {"sequence": sequence, "starts": 0, "crashes": 0, "seconds": 0, "proofs": 0, "tries": tries}
        self.waiting = None
        self.highest = max(self.highest, sequence)
        self.update_tries = 0

    def _reject_trial(self, trial: "dict[str, int]", reason: str) -> None:
        self.rejected = {"sequence": trial["sequence"], "reason": reason}
        self.trial = None

    def _reject_confirmed(self, reason: str) -> None:
        self.rejected = {"sequence": self.confirmed, "reason": reason}
        self.confirmed = self.previous
        self.previous = 0
        self.crashes = 0

    def choose(self, installed: "Callable[[int], bool]") -> "tuple[int, str]":
        """Return the sequence of the release to start, 0 for the factory release, and whether that is FACTORY, TRIAL or
        CONFIRMED. Counts the start against a release on trial."""
        trial = self.trial
        if trial is not None:
            if not installed(trial["sequence"]):
                self._reject_trial(trial, "gone from the flash")
            elif trial["starts"] >= MAX_TRIAL_STARTS:
                self._reject_trial(trial, f"started {MAX_TRIAL_STARTS} times without proving itself")
            else:
                trial["starts"] += 1
                return trial["sequence"], TRIAL
        while self.confirmed:
            if installed(self.confirmed):
                return self.confirmed, CONFIRMED
            self._reject_confirmed("gone from the flash")
        return 0, FACTORY


def _count(saved: dict, name: str) -> int:
    """Return the whole number of 0 or more at `name`. `True` is an int to MicroPython, so check the type itself."""
    value = saved[name]
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} is {value!r}")
    return value


def _counts(saved, names: "tuple[str, ...]") -> "dict[str, int] | None":
    """Return the counts called `names` in `saved`, or None when `saved` is null."""
    if saved is None:
        return None
    return {name: _count(saved, name) for name in names}
