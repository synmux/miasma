"""Tests for miasma.sd_card: the firmware's microSD driver, against a card that answers byte for byte, and with a limit
on everything that the card can keep it waiting for."""

import fake_clock
import machine
from assertions import expect_error
from fake_flash import CARD_BLOCK_BYTES, RamBlockDevice
from fake_sd_card import HIGH_CAPACITY_UNIT_BLOCKS, FakeSdCard, checksum
from machine import SPI, Pin

from miasma.sd_card import (
    _CHECKSUM_STEPS,
    READY_LIMIT_MS,
    READY_POLL_MS,
    WAIT_LIMIT_MS,
    GuardedSDCard,
    block_checksum,
    checksum_in_bytecode,
)
from miasma.storage import SD_CHIP_SELECT_PIN, SD_MISO_PIN, SD_MOSI_PIN, SD_SCK_PIN, SD_SPI_ID

# What every other transfer of a test may take on top of the wait that it is about.
TRANSFERS_MS = 30


def driver_for(card: "FakeSdCard | None") -> GuardedSDCard:
    machine.sd_card_slot = card  # pyright: ignore[reportAttributeAccessIssue] - the fake module has this
    bus = SPI(
        SD_SPI_ID,
        sck=Pin(SD_SCK_PIN, Pin.OUT),
        mosi=Pin(SD_MOSI_PIN, Pin.OUT),
        miso=Pin(SD_MISO_PIN, Pin.OUT),
    )
    return GuardedSDCard(bus, Pin(SD_CHIP_SELECT_PIN))


def start(driver: GuardedSDCard) -> "tuple[int, int]":
    """Start the card to the end. Return how many steps it took, and the longest that one of them took, in ms."""
    steps = 0
    longest_ms = 0
    began_ms = fake_clock.now_ms()
    for wait_ms in driver.start():
        steps += 1
        longest_ms = max(longest_ms, fake_clock.now_ms() - began_ms)
        fake_clock.advance(wait_ms)
        began_ms = fake_clock.now_ms()
    return steps, max(longest_ms, fake_clock.now_ms() - began_ms)


def started(card: FakeSdCard) -> GuardedSDCard:
    driver = driver_for(card)
    start(driver)
    return driver


def sent_commands(driver: GuardedSDCard) -> "list[int]":
    """A list that gets the number of each command that `driver` sends from now on, whether the card hears it or not."""
    sent = []
    send = driver.cmd

    def send_and_note(number, *arguments, **options):
        sent.append(number)
        return send(number, *arguments, **options)

    driver.cmd = send_and_note  # pyright: ignore[reportAttributeAccessIssue] - only this one driver
    return sent


def numbers_in(text: str) -> "list[int]":
    return [int(digits) for digits in "".join(letter if letter in "0123456789" else " " for letter in text).split()]


def small_card(**behaviour) -> FakeSdCard:
    return FakeSdCard(RamBlockDevice(CARD_BLOCK_BYTES, 16), **behaviour)


def block_of(value: int) -> bytearray:
    return bytearray(bytes((value,)) * CARD_BLOCK_BYTES)


def test_a_standard_card_and_a_high_capacity_one_both_start_and_say_their_size():
    for block_count in (256, HIGH_CAPACITY_UNIT_BLOCKS):
        driver = started(FakeSdCard(RamBlockDevice(CARD_BLOCK_BYTES, block_count)))
        assert driver.ioctl(4, 0) == block_count
        assert driver.ioctl(5, 0) == CARD_BLOCK_BYTES
        assert driver.failure is None


def test_blocks_come_back_as_they_were_written():
    for block_count in (256, HIGH_CAPACITY_UNIT_BLOCKS):
        driver = started(FakeSdCard(RamBlockDevice(CARD_BLOCK_BYTES, block_count), write_busy_ms=3))
        driver.writeblocks(5, block_of(1))
        driver.writeblocks(6, block_of(2) + block_of(3))
        together = bytearray(3 * CARD_BLOCK_BYTES)
        driver.readblocks(5, together)
        assert together == block_of(1) + block_of(2) + block_of(3)
        alone = bytearray(CARD_BLOCK_BYTES)
        driver.readblocks(6, alone)
        assert alone == block_of(2)


def test_the_checksum_is_the_specifications():
    # Section 4.5's example is a block of ones. The other value is the one that lists of CRCs give for XMODEM's.
    assert block_checksum(block_of(0xFF)) == 0x7FA1
    assert block_checksum(b"123456789") == 0x31C3


def test_bytecode_and_machine_code_work_out_the_same_checksum():
    """`block_checksum()` uses whichever this MicroPython has, and the driver gives it slices of larger buffers."""
    several_blocks = memoryview(bytes(range(256)) * 6)
    for first_byte in (0, 3, CARD_BLOCK_BYTES):
        block = several_blocks[first_byte : first_byte + CARD_BLOCK_BYTES]
        in_bytecode = checksum_in_bytecode(block, CARD_BLOCK_BYTES, _CHECKSUM_STEPS)
        assert block_checksum(block) == in_bytecode == int.from_bytes(checksum(block), "big"), in_bytecode
    for block in (block_of(0xFF), block_of(0x5A), bytes(range(256)) * 2):
        assert block_checksum(block).to_bytes(2, "big") == checksum(block)


def test_a_block_that_a_reset_cut_short_leaves_the_old_one():
    """The card waits for the rest of the block and takes the next start's commands for it. Without a checksum it would
    write that down."""
    card = small_card()
    driver = started(card)
    for blocks in (block_of(2), block_of(2) + block_of(3)):
        driver.writeblocks(5, block_of(1) + block_of(1))
        card.lose_contact_at = 200
        expect_error(OSError, lambda blocks=blocks, driver=driver: driver.writeblocks(5, blocks))
        card.touch_again()
        driver = None
        for _ in range(5):
            try:
                driver = started(card)
                break
            except OSError:
                pass
        assert driver is not None
        found = bytearray(2 * CARD_BLOCK_BYTES)
        driver.readblocks(5, found)
        assert found == block_of(1) + block_of(1), bytes(found[190:220])


def test_a_block_that_arrives_damaged_is_an_error():
    for length in (CARD_BLOCK_BYTES, 2 * CARD_BLOCK_BYTES):
        card = small_card()
        driver = started(card)
        card.damage_reads = True
        error = expect_error(OSError, lambda length=length, driver=driver: driver.readblocks(1, bytearray(length)))
        assert "damaged" in str(error), error
        assert driver.failure == str(error)


def test_a_card_left_in_the_middle_of_a_read_starts_at_the_first_try():
    """A reset can strike there, and so can the limit on waits. Such a card takes no command before it has sent the rest
    of its block, and the firmware's driver took five to ten starts to get that out of the second Presto's card."""
    one_block, several_blocks = 17, 18
    for command in (one_block, several_blocks):
        for bytes_read in (0, 1, 100, 400, 514):
            card = small_card()
            driver = started(card)
            assert driver.cmd(command, 3 * CARD_BLOCK_BYTES, release=False) == 0
            driver.spi.read(bytes_read, 0xFF)
            driver = driver_for(card)
            sent = sent_commands(driver)
            start(driver)
            assert sent.count(0) == 1, (command, bytes_read, sent)


def test_a_start_that_misses_an_answer_fails_so_that_the_card_is_tried_again():
    """An unheard answer to command 58 once counted as one from a high-capacity card, whose commands count in blocks, so
    a standard card would have been written at the wrong places. One to command 59 left the checksums off."""
    describe_voltages, look_at_checksums = 58, 59
    for command in (describe_voltages, look_at_checksums):
        card = small_card()
        card.misses_command = command
        error = expect_error(OSError, lambda card=card: started(card))
        assert f"to command {command}" in str(error), error
        card.misses_command = None
        driver = started(card)
        driver.writeblocks(5, block_of(9))
        found = bytearray(CARD_BLOCK_BYTES)
        card.blocks.readblocks(5, found)
        assert found == block_of(9)


def test_a_card_that_knows_no_checksums_works_without_them():
    card = small_card()
    card.unknown_command = 59
    driver = started(card)
    card.damage_reads = True
    found = bytearray(CARD_BLOCK_BYTES)
    driver.readblocks(5, found)
    assert found != bytearray(CARD_BLOCK_BYTES)


def test_a_card_may_take_all_of_the_100_ms_that_it_has_to_find_a_block():
    card = small_card()
    driver = started(card)
    card.read_delay_ms = 100
    fake_clock.with_sleep_ms_returning_early(lambda: driver.readblocks(1, bytearray(CARD_BLOCK_BYTES)))
    assert driver.failure is None


def test_a_card_that_never_sends_a_block_is_given_up_after_little_more():
    card = small_card()
    driver = started(card)
    card.read_delay_ms = 1_000_000
    began_ms = fake_clock.now_ms()
    error = expect_error(OSError, lambda: driver.readblocks(1, bytearray(CARD_BLOCK_BYTES)))
    assert "did not send" in str(error), error
    assert 100 <= fake_clock.now_ms() - began_ms < 100 + TRANSFERS_MS


def test_the_start_leaves_the_first_job_all_of_its_patience():
    """Mounting is that job. A card that took long to describe itself would otherwise have less time for it."""
    card = small_card(write_busy_ms=WAIT_LIMIT_MS - 50)
    card.read_delay_ms = 90
    driver = started(card)
    driver.writeblocks(0, block_of(7))
    assert driver.failure is None


def test_an_empty_slot_is_found_out_in_one_short_step():
    driver = driver_for(None)
    began_ms = fake_clock.now_ms()
    error = expect_error(OSError, lambda: start(driver))
    assert str(error) == "no SD card"
    assert fake_clock.now_ms() - began_ms < 100


def test_a_card_that_takes_long_to_start_never_holds_up_one_step():
    """The live readout's loop takes the steps between its other work, and may not wait 350 ms for any of them."""
    polls = READY_LIMIT_MS // READY_POLL_MS - 2
    steps, longest_ms = start(driver_for(small_card(ready_after_polls=polls)))
    assert steps >= polls
    assert longest_ms < 50, longest_ms


def test_a_card_that_never_finishes_starting_is_given_up():
    driver = driver_for(small_card(ready_after_polls=1_000_000))
    began_ms = fake_clock.now_ms()
    error = expect_error(OSError, lambda: start(driver))
    assert "starting" in str(error), error
    assert READY_LIMIT_MS <= fake_clock.now_ms() - began_ms < READY_LIMIT_MS + 200


def test_a_write_waits_for_a_slow_card():
    """The specification lets one block take 250 ms, or 500 ms on some cards, and recommends more patience than that."""
    driver = started(small_card(write_busy_ms=WAIT_LIMIT_MS - 50))
    for block_number in range(3):
        driver.start_job()
        driver.writeblocks(block_number, block_of(7))
    assert driver.failure is None


def test_the_waits_of_one_job_add_up():
    """A card that is slow but never stuck could otherwise hold the loop for seconds, one block after the other."""

    def write_one_by_one(driver):
        for block_number in range(8):
            driver.writeblocks(block_number, block_of(7))

    def write_together(driver):
        driver.writeblocks(0, bytearray(8 * CARD_BLOCK_BYTES))

    def read_one_by_one(driver):
        for block_number in range(8):
            driver.readblocks(block_number, bytearray(CARD_BLOCK_BYTES))

    def read_together(driver):
        driver.readblocks(0, bytearray(8 * CARD_BLOCK_BYTES))

    for job in (write_one_by_one, write_together, read_one_by_one, read_together):
        card = small_card(write_busy_ms=200)
        # A card has 100 ms for each block that it is asked for.
        card.read_delay_ms = 90
        driver = started(card)
        driver.start_job()
        began_ms = fake_clock.now_ms()
        error = expect_error(OSError, lambda job=job, driver=driver: job(driver))
        assert "still busy" in str(error), error
        took_ms = fake_clock.now_ms() - began_ms
        # The first 10 ms at each of the eight blocks don't count.
        assert WAIT_LIMIT_MS <= took_ms < WAIT_LIMIT_MS + 2 * TRANSFERS_MS + 80, took_ms
        assert driver.failure == str(error)
        # The card has to be fit for its next start.
        fake_clock.advance(card.write_busy_ms)
        start(driver_for(card))


def test_the_short_waits_of_a_healthy_card_do_not_add_up():
    """A working card takes a few milliseconds to find each block. A job that reads a whole day's log would otherwise
    lose a card that has nothing wrong with it, as a test on the second Presto did."""
    card = small_card()
    card.read_delay_ms = 7
    driver = started(card)
    driver.start_job()
    for _ in range(2 * WAIT_LIMIT_MS // card.read_delay_ms):
        driver.readblocks(1, bytearray(CARD_BLOCK_BYTES))
    assert driver.failure is None


def test_the_error_tells_one_long_wait_from_many():
    """Whether the card stuck at one block or was slow at all of them is what whoever reads the log needs to know."""
    card = small_card(write_busy_ms=WAIT_LIMIT_MS + 50)
    error = expect_error(OSError, lambda: started(card).writeblocks(0, block_of(7)))
    assert str(error).startswith("the microSD card was still busy after 60"), error
    present_ms, earlier_count, earlier_ms = numbers_in(str(error))
    assert (earlier_count, earlier_ms) == (0, 0), error
    assert abs(present_ms - WAIT_LIMIT_MS - 1) <= 1, error
    card = small_card(write_busy_ms=400)
    driver = started(card)
    driver.start_job()
    driver.writeblocks(0, block_of(7))
    error = expect_error(OSError, lambda: driver.writeblocks(0, block_of(7)))
    present_ms, earlier_count, earlier_ms = numbers_in(str(error))
    assert earlier_count == 1, error
    # The card's clock and the driver's can be a millisecond apart.
    assert abs(earlier_ms - 390) <= 1 and abs(present_ms - 211) <= 1, error


def test_a_card_that_stays_busy_after_a_write_is_given_up():
    """The firmware's driver waits for it for ever, so that only the watchdog ends the wait."""
    for blocks in (block_of(1), block_of(1) + block_of(2)):
        driver = started(small_card(write_busy_ms=3_600_000))
        began_ms = fake_clock.now_ms()
        error = expect_error(OSError, lambda blocks=blocks, driver=driver: driver.writeblocks(1, blocks))
        assert "busy" in str(error), error
        assert WAIT_LIMIT_MS <= fake_clock.now_ms() - began_ms < WAIT_LIMIT_MS + TRANSFERS_MS
        assert driver.failure == str(error)


def test_a_block_that_the_card_refuses_is_an_error():
    """The firmware's driver drops such a block without a word, which leaves a hole in the file system."""
    for blocks in (block_of(1), block_of(1) + block_of(2)):
        card = small_card()
        driver = started(card)
        card.refuse_writes = True
        error = expect_error(OSError, lambda blocks=blocks, driver=driver: driver.writeblocks(1, blocks))
        assert "refused" in str(error), error
        assert driver.failure == str(error)


def test_a_card_that_leaves_the_slot_is_an_error_to_read_and_to_write():
    for use in (
        lambda driver: driver.readblocks(1, bytearray(CARD_BLOCK_BYTES)),
        lambda driver: driver.readblocks(1, bytearray(2 * CARD_BLOCK_BYTES)),
        lambda driver: driver.writeblocks(1, block_of(1)),
    ):
        card = small_card()
        driver = started(card)
        card.pull_out()
        expect_error(OSError, lambda use=use, driver=driver: use(driver))
        assert driver.failure


def test_after_one_failure_the_driver_leaves_the_card_alone():
    """Closing a file after a failed write makes the file system write again, and so does collecting the file. Each
    would wait as long as the first."""
    card = small_card(write_busy_ms=3_600_000)
    driver = started(card)
    first = expect_error(OSError, lambda: driver.writeblocks(1, block_of(1)))
    commands = len(card.commands)
    began_ms = fake_clock.now_ms()
    for use in (
        lambda: driver.writeblocks(2, block_of(2)),
        lambda: driver.readblocks(2, bytearray(CARD_BLOCK_BYTES)),
    ):
        again = expect_error(OSError, use)
        assert str(first) in str(again), again
    assert fake_clock.now_ms() == began_ms
    assert len(card.commands) == commands
    assert driver.failure == str(first)
