"""The history of Miasma's readings, which the History page charts and Home's trend arrows read.

Six quantities (`QUANTITIES`) each keep two rings of means. The minute ring holds the last hour, 60 one-minute means,
and the quarter ring holds the last day, 96 quarter-hour means. Both end on the current bucket, whose mean is still
running. Buckets line up with the wall clock, so a minute bucket is `now_s // MINUTE_S` and a quarter bucket is
`now_s // QUARTER_S`. A minute with no reading is a missing sample, which the caller sees as None.

This module never reads a clock. The caller passes `now_s`, whole seconds. It is UTC epoch seconds once the clock is
set. Before then it is seconds since boot, and nothing should save or load, because a file saved on one time base
means nothing on another. When the clock is set after boot, the time base changes, and the caller must `clear()`.

A quarter bucket's mean is the mean of every reading in that quarter, not the mean of its minute means, so a busy
minute weighs more than a quiet one. Each quantity therefore keeps a running sum and count for each ring, and a ring
holds a bucket's mean only once the bucket has closed.

Saving. `to_text()` and `load_text()` turn the whole History into JSON and back. The caller saves every quarter hour,
when `take_quarter_closed()` says that a quarter has closed, so that a reboot or a power cut loses at most that long.
`HistoryStore` is the one place that touches a file, and `HISTORY_PATH` the one place that names it: a file on the
microSD card. Nothing may write to the flash while the display runs, because on 2026-12-17 the first save to the flash
hung the Presto, as `miasma.storage` explains. Without a card the store stays disabled and the history lives in RAM.

The rings hold single-precision floats in `array("f")`, with NaN for a missing sample, so that a sample costs 4 bytes
and no float object. The callers get Python lists, with None for a missing sample, and never see NaN. The running sums
are ordinary floats.
"""

import json
import math
from array import array

from micropython import const

from miasma.storage import TEMPORARY_SUFFIX, read_saved_text, replace_file_text_steps

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator

QUANTITIES = ("pressure", "temperature", "humidity", "co2", "particles", "gas")

MINUTE_S = const(60)
QUARTER_S = const(900)
MINUTE_SLOTS = const(60)
QUARTER_SLOTS = const(96)
# One quarter hour holds this many minutes. A saved quarter number must equal its minute number divided by this.
MINUTES_PER_QUARTER = const(15)

# Where the history lives: on the microSD card, never on the flash, because a write there hangs the Presto while the
# display runs, as `miasma.storage` explains.
HISTORY_PATH = "/sd/miasma-history.json"
# More than twice what a full history takes.
MOST_SAVED_CHARACTERS = const(16_384)
SAVE_FORMAT = const(1)
# How many decimals each quantity keeps in the saved file, which is also the precision that a reload restores.
SAVE_DECIMALS = {
    "pressure": 2,
    "temperature": 2,
    "humidity": 1,
    "co2": 0,
    "particles": 1,
    "gas": 2,
}

_MISSING = float("nan")


def _is_missing(stored_value: float) -> bool:
    """Return whether a ring holds no sample in this slot, which it marks with NaN, or one too big to be a sample."""
    return math.isnan(stored_value) or math.isinf(stored_value)


def _mean_or_none(total: float, count: int) -> "float | None":
    """Return the mean of `count` readings that add up to `total`, or None when there are none."""
    if count == 0:
        return None
    return total / count


def _roll_ring(ring, slots: int, old_bucket: int, new_bucket: int, total: float, count: int):
    """Close bucket `old_bucket` in `ring`, then open `new_bucket`, with every bucket between them empty.

    `ring` holds the means of the closed buckets, by bucket number modulo `slots`. `total` and `count` are the running
    sum and count of the bucket that closes. Only the last `slots` buckets can matter, so a gap of any length costs at
    most `slots` writes.
    """
    mean = _mean_or_none(total, count)
    ring[old_bucket % slots] = _MISSING if mean is None else mean
    first_emptied = max(old_bucket + 1, new_bucket - slots + 1)
    for emptied_bucket in range(first_emptied, new_bucket + 1):
        ring[emptied_bucket % slots] = _MISSING


def _ring_samples(ring, slots: int, current_bucket: int, total: float, count: int) -> "list[float | None]":
    """Return the `slots` means that end on the current bucket, oldest first, with None for a missing one."""
    samples = []
    for buckets_ago in range(slots - 1, 0, -1):
        stored_value = ring[(current_bucket - buckets_ago) % slots]
        samples.append(None if _is_missing(stored_value) else stored_value)
    samples.append(_mean_or_none(total, count))
    return samples


def _ring_mean(ring, slots: int, current_bucket: int, total: float, count: int, buckets_ago: int) -> "float | None":
    """Return the mean of the bucket `buckets_ago` before the current one, or None if it is missing or too old."""
    if buckets_ago < 0:
        raise ValueError(f"cannot look {buckets_ago} buckets ago, because that is the future")
    if buckets_ago == 0:
        return _mean_or_none(total, count)
    if buckets_ago >= slots:
        return None
    stored_value = ring[(current_bucket - buckets_ago) % slots]
    return None if _is_missing(stored_value) else stored_value


def _rounded(value: "float | None", decimals: int) -> "int | float | None":
    """Return `value` rounded to `decimals`, as a whole number when `decimals` is 0, or None for a missing value."""
    if value is None or _is_missing(value):
        return None
    if decimals == 0:
        return round(value)
    return round(value, decimals)


def _closed_means_text(ring, slots: int, current_bucket: int, decimals: int) -> "list[int | float | None]":
    """Return the closed buckets of `ring`, oldest first, rounded for saving, with None for a missing one."""
    return [_rounded(ring[(current_bucket - buckets_ago) % slots], decimals) for buckets_ago in range(slots - 1, 0, -1)]


def _running_pair(total: float, count: int, decimals: int) -> "list[int | float | None]":
    """Return the running bucket as `[mean, count]` for saving, or `[None, 0]` when it holds no reading."""
    mean = _rounded(_mean_or_none(total, count), decimals)
    if mean is None:
        return [None, 0]
    return [mean, count]


def _whole_number(value, description: str) -> int:
    """Return `value` if it is an int, which a bool is not, and raise ValueError otherwise."""
    if type(value) is not int:
        raise ValueError(f"{description} is {value!r}, not a whole number")
    return value


def _number_or_none(value, description: str, position: "int | None" = None) -> "float | None":
    """Return `value` if it is a finite number, or None if it is None, and raise ValueError otherwise.

    The error names the value as `description`, then `[position]` when `position` is given. That name is built only for
    the error, because a load checks 924 samples, and building a name for each took about 190 ms on the Presto.
    """
    if value is None:
        return None
    if type(value) is not int and type(value) is not float:
        raise ValueError(f"{_value_name(description, position)} is {value!r}, not a number or null")
    if math.isnan(value) or math.isinf(value):
        raise ValueError(f"{_value_name(description, position)} is {value!r}, which is not finite")
    return value


def _value_name(description: str, position: "int | None") -> str:
    """Return `description`, with `[position]` after it when a position is given."""
    return description if position is None else f"{description}[{position}]"


class QuantitySeries:
    """One quantity's two rings of closed means, and the running sum and count of the bucket that is open in each."""

    def __init__(self):
        self.minute_means = array("f", [_MISSING] * MINUTE_SLOTS)
        self.quarter_means = array("f", [_MISSING] * QUARTER_SLOTS)
        self.minute_total = 0.0
        self.minute_count = 0
        self.quarter_total = 0.0
        self.quarter_count = 0

    def roll_minutes(self, old_bucket: int, new_bucket: int):
        """Close the open minute bucket and open `new_bucket`."""
        _roll_ring(self.minute_means, MINUTE_SLOTS, old_bucket, new_bucket, self.minute_total, self.minute_count)
        self.minute_total = 0.0
        self.minute_count = 0

    def roll_quarters(self, old_bucket: int, new_bucket: int):
        """Close the open quarter bucket and open `new_bucket`."""
        _roll_ring(self.quarter_means, QUARTER_SLOTS, old_bucket, new_bucket, self.quarter_total, self.quarter_count)
        self.quarter_total = 0.0
        self.quarter_count = 0

    def add(self, value: float):
        """Count `value` in both open buckets."""
        self.minute_total += value
        self.minute_count += 1
        self.quarter_total += value
        self.quarter_count += 1

    def fill_gaps_from(self, older: "QuantitySeries"):
        """Take the closed means that this series lacks, and count the readings of the open buckets, from `older`, whose
        open buckets are the same."""
        _fill_gaps(self.minute_means, older.minute_means)
        _fill_gaps(self.quarter_means, older.quarter_means)
        self.minute_total += older.minute_total
        self.minute_count += older.minute_count
        self.quarter_total += older.quarter_total
        self.quarter_count += older.quarter_count


def _fill_gaps(ring, older_ring):
    """Copy what `ring` lacks from `older_ring`, which ends on the same bucket."""
    for slot, stored_value in enumerate(ring):
        if _is_missing(stored_value):
            ring[slot] = older_ring[slot]


class History:
    """The last hour and the last day of every quantity, in minute and quarter-hour means. See the module docstring."""

    def __init__(self, quantities: "tuple[str, ...]" = QUANTITIES):
        if len(quantities) == 0:
            raise ValueError("a history needs at least one quantity")
        for quantity in quantities:
            if quantity not in SAVE_DECIMALS:
                raise ValueError(f"cannot track {quantity!r}, because SAVE_DECIMALS has no entry for it")
        if len(set(quantities)) != len(quantities):
            raise ValueError(f"the quantities {quantities!r} repeat one")
        self.quantities = tuple(quantities)
        self._series = {quantity: QuantitySeries() for quantity in self.quantities}
        self._started = False
        self._minute_bucket = 0
        self._quarter_bucket = 0
        self._quarter_closed = False

    def clear(self):
        """Forget everything, including the time base, and any quarter close that nobody has taken."""
        self._series = {quantity: QuantitySeries() for quantity in self.quantities}
        self._started = False
        self._minute_bucket = 0
        self._quarter_bucket = 0
        self._quarter_closed = False

    @property
    def started(self) -> bool:
        """Whether this History has met the time yet."""
        return self._started

    def fill_gaps_from(self, older: "History", now_s: int):
        """Take from `older` every mean that this History lacks. Both move on to `now_s` first, or to the newest minute
        that either has reached when the clock went back meanwhile. Where both have a mean for a closed bucket, this one's stays.
        The readings of the bucket that is still open add up, because after a restart each History has its own part of
        it. Both must track the same quantities, on UTC, and `older` is of no use afterwards."""
        now_s = max(now_s, self._minute_bucket * MINUTE_S, older._minute_bucket * MINUTE_S)
        self.advance(now_s)
        older.advance(now_s)
        for quantity in self.quantities:
            self._series[quantity].fill_gaps_from(older._series_for(quantity))

    def _series_for(self, quantity: str) -> QuantitySeries:
        series = self._series.get(quantity)
        if series is None:
            raise ValueError(f"unknown quantity {quantity!r}; this history tracks {self.quantities!r}")
        return series

    def advance(self, now_s: int):
        """Roll every quantity forward to `now_s`, with no data, so that the time without readings becomes missing
        samples. Does nothing when `now_s` is not later than the newest bucket, which can happen when the clock steps
        back a little. A gap of any length costs at most one ring's length of work.
        """
        minute_bucket = now_s // MINUTE_S
        quarter_bucket = now_s // QUARTER_S
        if not self._started:
            self._started = True
            self._minute_bucket = minute_bucket
            self._quarter_bucket = quarter_bucket
            return
        if minute_bucket > self._minute_bucket:
            for series in self._series.values():
                series.roll_minutes(self._minute_bucket, minute_bucket)
            self._minute_bucket = minute_bucket
        if quarter_bucket > self._quarter_bucket:
            for series in self._series.values():
                series.roll_quarters(self._quarter_bucket, quarter_bucket)
            self._quarter_bucket = quarter_bucket
            self._quarter_closed = True

    def add(self, quantity: str, value: float, now_s: int):
        """Count a reading, in the display unit of `quantity`, in the minute and the quarter that `now_s` falls in.

        A reading from an earlier minute than the newest one, which means that the clock stepped back, is ignored.
        Raises ValueError for an unknown quantity, and for a value that is not a finite number.
        """
        series = self._series_for(quantity)
        if math.isnan(value) or math.isinf(value):
            raise ValueError(f"cannot record {value!r} as a reading of {quantity}, because it is not finite")
        self.advance(now_s)
        if now_s // MINUTE_S < self._minute_bucket:
            return
        series.add(value)

    def hour_samples(self, quantity: str, now_s: int) -> "list[float | None]":
        """Return the last 60 minute means of `quantity`, oldest first, with None for a minute with no reading.

        The last one is the current minute's mean so far, or None if it has no reading yet. It only rolls forward.
        """
        series = self._series_for(quantity)
        self.advance(now_s)
        return _ring_samples(
            series.minute_means, MINUTE_SLOTS, self._minute_bucket, series.minute_total, series.minute_count
        )

    def day_samples(self, quantity: str, now_s: int) -> "list[float | None]":
        """Return the last 96 quarter-hour means of `quantity`, oldest first, in the same way as `hour_samples()`."""
        series = self._series_for(quantity)
        self.advance(now_s)
        return _ring_samples(
            series.quarter_means, QUARTER_SLOTS, self._quarter_bucket, series.quarter_total, series.quarter_count
        )

    def minute_mean(self, quantity: str, minutes_ago: int, now_s: int) -> "float | None":
        """Return the mean of the minute `minutes_ago` before the current one, where 0 is the current minute's mean so
        far. None when that minute has no reading, or is older than the 60 minutes that the ring holds.

        Raises ValueError for an unknown quantity or a negative `minutes_ago`.
        """
        series = self._series_for(quantity)
        self.advance(now_s)
        return _ring_mean(
            series.minute_means,
            MINUTE_SLOTS,
            self._minute_bucket,
            series.minute_total,
            series.minute_count,
            minutes_ago,
        )

    def quarter_mean(self, quantity: str, quarters_ago: int, now_s: int) -> "float | None":
        """Return the mean of the quarter hour `quarters_ago` before the current one, in the same way as
        `minute_mean()`, from the 96 quarter hours that the ring holds.
        """
        series = self._series_for(quantity)
        self.advance(now_s)
        return _ring_mean(
            series.quarter_means,
            QUARTER_SLOTS,
            self._quarter_bucket,
            series.quarter_total,
            series.quarter_count,
            quarters_ago,
        )

    def take_quarter_closed(self) -> bool:
        """Return True once after any roll that closed a quarter bucket, then False until the next one.

        The app saves the history when this says True. The first reading or advance of a new History closes nothing,
        and neither do `clear()` and `load_text()`, so a reboot does not by itself cause a write.
        """
        was_closed = self._quarter_closed
        self._quarter_closed = False
        return was_closed

    def to_text(self) -> str:
        """Return the whole history as JSON, 6.9 KB with every slot of every quantity full, and 6.2 KB when empty,
        because a missing sample is written as `null`. That was measured with all six quantities on the Unix port.

        Each quantity holds its 59 closed minutes and 95 closed quarters, oldest first, and the running mean and count
        of the open minute and quarter, with null for a missing sample. Values are rounded to `SAVE_DECIMALS`.

        Raises ValueError when the History has never been given a time, because it has nothing to say about it.
        """
        if not self._started:
            raise ValueError("this history has not met the time yet, so there is nothing to save")
        saved_series = {}
        for quantity in self.quantities:
            series = self._series[quantity]
            decimals = SAVE_DECIMALS[quantity]
            saved_series[quantity] = {
                "minutes": _closed_means_text(series.minute_means, MINUTE_SLOTS, self._minute_bucket, decimals),
                "quarters": _closed_means_text(series.quarter_means, QUARTER_SLOTS, self._quarter_bucket, decimals),
                "minute_now": _running_pair(series.minute_total, series.minute_count, decimals),
                "quarter_now": _running_pair(series.quarter_total, series.quarter_count, decimals),
            }
        return json.dumps(
            {
                "format": SAVE_FORMAT,
                "minute": self._minute_bucket,
                "quarter": self._quarter_bucket,
                "series": saved_series,
            }
        )

    def _series_from_saved(self, saved_series: dict, minute_bucket: int, quarter_bucket: int) -> dict:
        """Check one saved `series` object against this History's quantities, and return a `QuantitySeries` for each.

        Raises ValueError, or KeyError, TypeError or AttributeError for a wrong shape, and leaves this History alone.
        """
        for quantity in saved_series:
            if quantity not in self._series:
                raise ValueError(f"the saved history holds {quantity!r}, which this history does not track")
        loaded = {}
        for quantity in self.quantities:
            if quantity not in saved_series:
                raise ValueError(f"the saved history lacks {quantity!r}")
            saved = saved_series[quantity]
            series = QuantitySeries()
            self._fill_ring(series.minute_means, MINUTE_SLOTS, minute_bucket, saved["minutes"], f"{quantity} minutes")
            self._fill_ring(
                series.quarter_means, QUARTER_SLOTS, quarter_bucket, saved["quarters"], f"{quantity} quarters"
            )
            series.minute_total, series.minute_count = self._running_from_saved(
                saved["minute_now"], f"{quantity} minute_now"
            )
            series.quarter_total, series.quarter_count = self._running_from_saved(
                saved["quarter_now"], f"{quantity} quarter_now"
            )
            loaded[quantity] = series
        return loaded

    @staticmethod
    def _fill_ring(ring, slots: int, current_bucket: int, saved_means: list, description: str):
        """Put the saved closed means, oldest first, in `ring` for the buckets that end before `current_bucket`."""
        if type(saved_means) is not list:
            raise ValueError(f"{description} is {saved_means!r}, not a list")
        if len(saved_means) != slots - 1:
            raise ValueError(f"{description} holds {len(saved_means)} values, not {slots - 1}")
        for position, saved_mean in enumerate(saved_means):
            mean = _number_or_none(saved_mean, description, position)
            buckets_ago = slots - 1 - position
            ring[(current_bucket - buckets_ago) % slots] = _MISSING if mean is None else mean

    @staticmethod
    def _running_from_saved(saved_pair: list, description: str) -> "tuple[float, int]":
        """Return the sum and count of a running bucket from its saved `[mean, count]`."""
        if type(saved_pair) is not list or len(saved_pair) != 2:
            raise ValueError(f"{description} is {saved_pair!r}, not [mean, count]")
        mean = _number_or_none(saved_pair[0], f"{description} mean")
        count = _whole_number(saved_pair[1], f"{description} count")
        if count < 0:
            raise ValueError(f"{description} count is {count}, which is negative")
        if count == 0:
            if mean is not None:
                raise ValueError(f"{description} has a mean of {mean!r} but no readings")
            return 0.0, 0
        if mean is None:
            raise ValueError(f"{description} has {count} readings but no mean")
        return mean * count, count

    def load_text(self, text: str, now_s: int):
        """Replace the contents with the history in `text`, as `to_text()` wrote it, then roll forward to `now_s`, so
        that what happened between the save and now becomes missing samples and data older than the rings drops out.

        Raises ValueError, and leaves the History empty, never half-loaded, when `text` is not valid JSON, has another
        format, lacks or adds a quantity, has rings of the wrong length, holds anything but numbers and nulls where
        they belong, or was saved at a time later than `now_s`, which means that the clock went backwards.
        """
        self.clear()
        try:
            saved = json.loads(text)
        except (ValueError, TypeError) as error:
            raise ValueError(f"the saved history is not valid JSON: {type(error).__name__}: {error}") from None
        try:
            if type(saved) is not dict:
                raise ValueError("the saved history is not a JSON object")
            saved_format = _whole_number(saved.get("format"), "format")
            if saved_format != SAVE_FORMAT:
                raise ValueError(f"the saved history has format {saved_format}, not {SAVE_FORMAT}")
            minute_bucket = _whole_number(saved.get("minute"), "minute")
            quarter_bucket = _whole_number(saved.get("quarter"), "quarter")
            if minute_bucket < 0 or quarter_bucket < 0:
                raise ValueError(f"the saved buckets {minute_bucket} and {quarter_bucket} cannot be negative")
            if quarter_bucket != minute_bucket // MINUTES_PER_QUARTER:
                raise ValueError(f"the saved minute {minute_bucket} and quarter {quarter_bucket} disagree")
            if minute_bucket > now_s // MINUTE_S:
                raise ValueError(
                    f"the saved history reaches minute {minute_bucket}, but the clock says minute {now_s // MINUTE_S}"
                )
            saved_series = saved["series"]
            if type(saved_series) is not dict:
                raise ValueError("the saved history's series is not a JSON object")
            loaded = self._series_from_saved(saved_series, minute_bucket, quarter_bucket)
        except (KeyError, TypeError, AttributeError, IndexError) as error:
            raise ValueError(f"the saved history has the wrong shape: {type(error).__name__}: {error}") from None
        self._series = loaded
        self._started = True
        self._minute_bucket = minute_bucket
        self._quarter_bucket = quarter_bucket
        self.advance(now_s)
        self._quarter_closed = False


class HistoryStore:
    """The file that keeps a History across a reboot or a power cut: the one place that reads and writes it.

    `path` is the file, `HISTORY_PATH` on the microSD card by default, because nothing may write to the flash while the
    display runs, as `miasma.storage` explains. A store is disabled unless the caller enables it, which the application
    does once the card has mounted. A disabled store saves nothing and loads nothing. Failures go up to the caller, who
    logs them, and are never swallowed here.
    """

    def __init__(self, path: str = HISTORY_PATH, enabled: bool = False):
        self.path = path
        self.enabled = enabled

    def save(self, history: History):
        """Write `history` to the file, if the store is enabled, by way of a temporary file that is then renamed, so
        that a power cut leaves the old file or the new, never part of either.

        Raises ValueError if the History has never met the time, and OSError if the file system fails.
        """
        for _ in self.save_steps(history):
            pass

    def save_steps(self, history: History) -> "Generator[bool, None, None]":
        """Do what `save()` does as a generator of three steps: work out the text, write the temporary file, and rename
        it. Together they take longer than an idle call of the screen has. What the History gets after the first step
        waits for the next save. It yields whether the card holds this History yet, which `load()` may find from then
        on, even if the save never ends."""
        if not self.enabled:
            return
        text = history.to_text()
        yield False
        for _ in replace_file_text_steps(self.path, text):
            yield True

    def load(self, history: History, now_s: int) -> bool:
        """Load the file into `history`, rolled forward to `now_s`. Returns True when it did.

        Returns False, and leaves `history` alone, when the store is disabled or there is no file. Reads the temporary
        file when the file itself is missing, which a power cut between a save's delete and its rename leaves behind.
        Raises ValueError, with `history` left empty, for a file that is not a saved history, and OSError if the file
        system fails.
        """
        if not self.enabled:
            return False
        try:
            saved_text = self._read_text()
        except ValueError:
            history.clear()
            raise
        if saved_text is None:
            return False
        history.load_text(saved_text, now_s)
        return True

    def _read_text(self) -> "str | None":
        saved_text = read_saved_text(self.path, MOST_SAVED_CHARACTERS)
        if saved_text is None:
            # On the card's FAT file system, MicroPython's rename deletes the old file before it renames the new one,
            # so a power cut between the two leaves only the new file, complete, under its temporary name.
            saved_text = read_saved_text(self.path + TEMPORARY_SUFFIX, MOST_SAVED_CHARACTERS)
        return saved_text
