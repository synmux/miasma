"""Tests for miasma.mqtt: MQTT 3.1.1's packets, and a session over a connection that never blocks."""

from assertions import expect_error
from fake_clock import advance
from fake_connection import FakeConnection

from miasma.connection import run_steps
from miasma.mqtt import (
    CONNACK_TIMEOUT_MS,
    KEEPALIVE_S,
    MAX_PACKET_BYTES,
    OUTGOING_LIMIT_BYTES,
    PING_TIMEOUT_MS,
    STALL_TIMEOUT_MS,
    SUBACK_TIMEOUT_MS,
    WINDOW_BYTES,
    InboundMessage,
    MqttError,
    MqttSession,
    PacketReader,
    connect_packet,
    disconnect_packet,
    encode_remaining_length,
    parse_publish,
    pingreq_packet,
    publish_packet,
    subscribe_packet,
)

ACCEPTED = b"\x20\x02\x00\x00"
PINGRESP = b"\xd0\x00"


def test_the_remaining_length_takes_one_to_four_bytes():
    assert encode_remaining_length(0) == b"\x00"
    assert encode_remaining_length(127) == b"\x7f"
    assert encode_remaining_length(128) == b"\x80\x01"
    assert encode_remaining_length(16_383) == b"\xff\x7f"
    assert encode_remaining_length(16_384) == b"\x80\x80\x01"
    assert encode_remaining_length(268_435_455) == b"\xff\xff\xff\x7f"
    expect_error(ValueError, lambda: encode_remaining_length(268_435_456))
    expect_error(ValueError, lambda: encode_remaining_length(-1))


def test_connect_asks_for_a_clean_session_with_a_keepalive():
    # The packet that test.mosquitto.org accepted from the Presto on 2026-12-17, with this client name.
    assert connect_packet("miasma-probe", 60) == b"\x10\x18\x00\x04MQTT\x04\x02\x00\x3c\x00\x0cmiasma-probe"


def test_connect_with_credentials_carries_the_user_name_and_password_after_the_client_identifier():
    # Flags 0xc2: user name, password and a clean session. Remaining length 35: a 10-byte variable header, then the
    # client identifier, the user name and the password, each with its two-byte length.
    packet = connect_packet("miasma-probe", 60, ("mog", "tuna"))
    assert packet == b"\x10\x23\x00\x04MQTT\x04\xc2\x00\x3c\x00\x0cmiasma-probe\x00\x03mog\x00\x04tuna", packet


def test_a_session_with_credentials_sends_them_in_its_connect():
    connection = FakeConnection([ACCEPTED], closes_after=False)
    session = MqttSession(connection, "miasma-test", credentials=("mog", "tuna"))
    run_steps(session.establish_steps(), limit=10)
    assert bytes(connection.sent) == connect_packet("miasma-test", KEEPALIVE_S, ("mog", "tuna"))


def test_a_session_counts_the_bytes_it_has_sent():
    connection = FakeConnection([ACCEPTED], closes_after=False)
    session = session_over(connection)
    run_steps(session.establish_steps(), limit=10)
    assert session.bytes_sent == len(connect_packet("miasma-test", KEEPALIVE_S)), session.bytes_sent
    session.publish("a/b", b"hi")
    session.service()
    assert session.bytes_sent == len(connection.sent), (session.bytes_sent, len(connection.sent))


def test_publish_carries_the_topic_and_payload_at_qos_0():
    assert publish_packet("a/b", b"hi") == b"\x30\x07\x00\x03a/bhi"
    assert publish_packet("a/b", b"hi", retain=True)[0] == 0x31
    long_payload = b"x" * 200
    packet = publish_packet("t", long_payload)
    assert packet[:3] == b"\x30\xcb\x01", packet[:3]
    assert packet.endswith(long_payload)
    assert publish_packet("syn.horse/miasma/out/logs", "é".encode()) == publish_packet(
        "syn.horse/miasma/out/logs", b"\xc3\xa9"
    )


def test_ping_and_disconnect_are_two_bytes():
    assert pingreq_packet() == b"\xc0\x00"
    assert disconnect_packet() == b"\xe0\x00"


def test_the_reader_splits_packets_however_the_bytes_arrive():
    stream = ACCEPTED + PINGRESP + publish_packet("a/b", b"x" * 300)
    for chunk_size in (1, 2, 3, 7, len(stream)):
        reader = PacketReader()
        packets = []
        for start in range(0, len(stream), chunk_size):
            reader.feed(stream[start : start + chunk_size])
            while True:
                packet = reader.next_packet()
                if packet is None:
                    break
                packets.append(packet)
        assert [packet[0] for packet in packets] == [0x20, 0xD0, 0x30], (chunk_size, packets)
        assert packets[0][1] == b"\x00\x00"
        assert packets[1][1] == b""
        assert packets[2][1].endswith(b"x" * 300)


def test_the_reader_refuses_a_broken_length_or_an_oversized_packet():
    reader = PacketReader()
    reader.feed(b"\x30\xff\xff\xff\xff\x01")
    expect_error(MqttError, reader.next_packet)
    reader = PacketReader()
    reader.feed(b"\x30" + encode_remaining_length(MAX_PACKET_BYTES + 1))
    expect_error(MqttError, reader.next_packet)


def session_over(connection: FakeConnection, client_id: str = "miasma-test") -> MqttSession:
    return MqttSession(connection, client_id)


def test_a_session_sends_connect_and_waits_for_connack_without_blocking():
    connection = FakeConnection([None, None, ACCEPTED], closes_after=False)
    session = session_over(connection)
    run_steps(session.establish_steps(), limit=10)
    assert bytes(connection.sent) == connect_packet("miasma-test", KEEPALIVE_S)
    assert session.is_open


def test_a_connack_that_never_comes_times_out():
    connection = FakeConnection([], closes_after=False)
    steps = session_over(connection).establish_steps()
    next(steps)
    advance(CONNACK_TIMEOUT_MS)
    error = expect_error(MqttError, lambda: next(steps))
    assert "CONNACK" in str(error), str(error)


def test_a_refused_connection_names_the_reason():
    for code, words in ((1, "protocol version"), (2, "client identifier"), (3, "unavailable"), (5, "not authorised")):
        connection = FakeConnection([b"\x20\x02\x00" + bytes((code,))], closes_after=False)
        error = expect_error(
            MqttError, lambda connection=connection: run_steps(session_over(connection).establish_steps(), limit=10)
        )
        assert words in str(error), (code, str(error))


def test_a_broker_that_closes_before_connack_raises():
    connection = FakeConnection([], closes_after=True)
    expect_error(MqttError, lambda: run_steps(session_over(connection).establish_steps(), limit=10))


def established(arrivals=None, write_capacity=None) -> "tuple[MqttSession, FakeConnection]":
    connection = FakeConnection([ACCEPTED] + list(arrivals or []), closes_after=False, write_capacity=write_capacity)
    session = session_over(connection)
    run_steps(session.establish_steps(), limit=10)
    connection.sent = bytearray()
    return session, connection


def test_publish_queues_the_packet_and_service_sends_it():
    session, connection = established()
    assert session.publish("syn.horse/miasma/out/telemetry", b"{}")
    assert bytes(connection.sent) == b"", "publish never writes"
    session.service()
    assert bytes(connection.sent) == publish_packet("syn.horse/miasma/out/telemetry", b"{}")
    assert session.pending_bytes == 0


def test_a_full_socket_sends_the_rest_over_later_services():
    session, connection = established(write_capacity=5)
    session.publish("a/b", b"0123456789")
    for _ in range(10):
        session.service()
    assert bytes(connection.sent) == publish_packet("a/b", b"0123456789")


def test_a_tls_write_that_would_block_is_retried_with_the_same_bytes_while_more_queue_up():
    connection = FakeConnection([ACCEPTED], closes_after=False, tls=True)
    session = session_over(connection)
    run_steps(session.establish_steps(), limit=10)
    connection.sent = bytearray()
    connection.write_capacity = 0
    session.publish("a/b", b"first")
    session.service()
    session.publish("a/b", b"second")
    session.service()
    connection.write_capacity = None
    for _ in range(5):
        session.service()
    assert bytes(connection.sent) == publish_packet("a/b", b"first") + publish_packet("a/b", b"second")


def test_publish_refuses_once_the_outgoing_buffer_is_full():
    session, connection = established()
    connection.write_capacity = 0
    payload = b"x" * 1_000
    accepted = 0
    while session.publish("a/b", payload):
        accepted += 1
        assert accepted < 100
    assert session.pending_bytes <= OUTGOING_LIMIT_BYTES
    assert accepted == OUTGOING_LIMIT_BYTES // len(publish_packet("a/b", payload))


def test_an_idle_session_pings_and_a_silent_broker_ends_it():
    session, connection = established()
    advance(KEEPALIVE_S * 500 - 1)
    session.service()
    assert bytes(connection.sent) == b""
    advance(1)
    session.service()
    assert bytes(connection.sent) == pingreq_packet()
    connection.arrive(PINGRESP)
    session.service()
    advance(KEEPALIVE_S * 500)
    session.service()
    assert bytes(connection.sent) == pingreq_packet() * 2
    advance(PING_TIMEOUT_MS)
    error = expect_error(MqttError, session.service)
    assert "ping" in str(error), str(error)


def test_publishing_counts_as_activity_so_a_busy_session_never_pings():
    session, connection = established()
    for _ in range(10):
        advance(KEEPALIVE_S * 250)
        session.publish("a/b", b"x")
        session.service()
    assert pingreq_packet() not in bytes(connection.sent)


def test_a_link_that_takes_nothing_for_too_long_ends_the_session():
    # A dead link fills the socket, and a full buffer never makes room for a ping, so the stall itself ends it.
    session, connection = established()
    connection.write_capacity = 0
    session.publish("a/b", b"x")
    advance(STALL_TIMEOUT_MS - 1)
    session.service()
    advance(1)
    error = expect_error(MqttError, session.service)
    assert "could be sent" in str(error), str(error)


def test_the_stall_clock_starts_when_bytes_begin_to_wait_not_at_the_last_send():
    session, connection = established()
    advance(KEEPALIVE_S * 400)
    connection.write_capacity = 0
    session.publish("a/b", b"x")
    advance(STALL_TIMEOUT_MS - 1)
    session.service()
    advance(1)
    expect_error(MqttError, session.service)


def test_a_broker_that_closes_the_connection_ends_the_session():
    session, connection = established()
    connection.closes_after = True
    error = expect_error(MqttError, session.service)
    assert "closed" in str(error), str(error)


def test_close_says_goodbye_and_closes_the_connection():
    session, connection = established()
    session.close()
    assert bytes(connection.sent) == disconnect_packet()
    assert connection.closed
    assert not session.is_open
    session.close()


COMMANDS = "syn.horse/miasma/in/commands"


def suback(packet_id: int, code: int = 0) -> bytes:
    return bytes((0x90, 3)) + packet_id.to_bytes(2, "big") + bytes((code,))


def test_subscribe_asks_for_one_topic_at_qos_0():
    assert subscribe_packet(1, "a/b") == b"\x82\x08\x00\x01\x00\x03a/b\x00"


def test_an_incoming_publish_carries_its_topic_payload_and_flags():
    message = parse_publish(0x31, b"\x00\x03a/b" + b'{"action": "restart"}')
    assert message.topic == "a/b"
    assert message.payload == b'{"action": "restart"}'
    assert message.retained is True
    assert message.qos == 0
    at_least_once = parse_publish(0x32, b"\x00\x03a/b\x00\x07hi")
    assert at_least_once.qos == 1
    assert at_least_once.packet_id == 7
    assert at_least_once.payload == b"hi"
    assert at_least_once.retained is False
    expect_error(MqttError, lambda: parse_publish(0x30, b"\x00\x09a/b"))


def test_establishing_subscribes_and_waits_for_suback():
    connection = FakeConnection([ACCEPTED, None, suback(1)], closes_after=False)
    session = session_over(connection)
    run_steps(session.establish_steps([COMMANDS]), limit=20)
    assert bytes(connection.sent) == connect_packet("miasma-test", KEEPALIVE_S) + subscribe_packet(1, COMMANDS)


def test_a_refused_subscription_ends_the_session():
    connection = FakeConnection([ACCEPTED, suback(1, 0x80)], closes_after=False)
    error = expect_error(MqttError, lambda: run_steps(session_over(connection).establish_steps([COMMANDS]), limit=20))
    assert COMMANDS in str(error), str(error)


def test_a_suback_that_never_comes_times_out():
    connection = FakeConnection([ACCEPTED], closes_after=False)
    steps = session_over(connection).establish_steps([COMMANDS])
    for _ in range(3):
        next(steps)
    advance(SUBACK_TIMEOUT_MS)
    error = expect_error(MqttError, lambda: next(steps))
    assert "SUBACK" in str(error), str(error)


def test_a_message_that_arrives_before_the_suback_is_kept_for_the_first_service():
    early = publish_packet(COMMANDS, b'{"action": "restart"}', retain=True)
    connection = FakeConnection([ACCEPTED, early + suback(1)], closes_after=False)
    session = session_over(connection)
    run_steps(session.establish_steps([COMMANDS]), limit=20)
    messages = session.service()
    assert len(messages) == 1
    assert messages[0].retained is True
    assert messages[0].topic == COMMANDS


def test_service_returns_incoming_messages_and_acknowledges_qos_1():
    session, connection = established()
    qos_1 = bytes((0x32,)) + encode_remaining_length(2 + len(COMMANDS) + 2 + 2) + len(COMMANDS).to_bytes(2, "big")
    qos_1 += COMMANDS.encode() + b"\x00\x09" + b"{}"
    connection.arrive(publish_packet(COMMANDS, b'{"action":"restart"}') + qos_1)
    messages = session.service()
    assert [message.payload for message in messages] == [b'{"action":"restart"}', b"{}"]
    assert all(isinstance(message, InboundMessage) for message in messages)
    assert bytes(connection.sent).endswith(b"\x40\x02\x00\x09"), bytes(connection.sent)


def packets_in(data: bytes) -> "list[tuple[int, bytes]]":
    """Split a stream into whole packets, failing if it ends inside one."""
    reader = PacketReader()
    reader.feed(data)
    packets = []
    while True:
        packet = reader.next_packet()
        if packet is None:
            break
        packets.append(packet)
    assert sum(1 + len(encode_remaining_length(len(body))) + len(body) for _, body in packets) == len(data)
    return packets


def test_a_session_writes_no_more_than_its_window_before_a_ping_confirms_it():
    # On a weak link the broker's acknowledgements lag, and unacknowledged bytes fill lwIP's 8000 bytes of packet
    # memory, after which MicroPython waits up to 10 s inside a write even on a non-blocking socket. So the session
    # keeps at most WINDOW_BYTES unconfirmed, and a PINGRESP confirms everything sent before its PINGREQ.
    session, connection = established()
    payload = b"x" * 300
    for _ in range(20):
        assert session.publish("a/b", payload)
    session.service()
    sent = bytes(connection.sent)
    packets = packets_in(sent)
    assert packets[-1] == (0xC0, b""), "the window ends with a ping"
    publishes = len(packets) - 1
    assert (
        publishes * len(publish_packet("a/b", payload))
        <= WINDOW_BYTES
        < (publishes + 1) * len(publish_packet("a/b", payload))
    ), publishes
    for _ in range(5):
        session.service()
    assert bytes(connection.sent) == sent, "nothing more goes before the broker answers the ping"
    connection.arrive(PINGRESP)
    session.service()
    assert len(bytes(connection.sent)) > len(sent), "the answer opens the window again"
    later = packets_in(bytes(connection.sent))
    assert later[-1] == (0xC0, b"")
    assert all(first_byte in (0x30, 0xC0) for first_byte, _ in later), later


def test_pending_bytes_counts_what_waits_for_the_window_too():
    session, _ = established()
    packet_length = len(publish_packet("a/b", b"x" * 500))
    for _ in range(10):
        session.publish("a/b", b"x" * 500)
    # The ping that asks the broker to confirm the window waits in the stream too.
    assert session.pending_bytes == 10 * packet_length + len(pingreq_packet())
    session.service()
    assert 0 < session.pending_bytes < 10 * packet_length


def test_a_packet_larger_than_the_window_goes_alone_once_the_window_is_clear():
    session, connection = established()
    payload = b"y" * (WINDOW_BYTES + 500)
    session.publish("a/b", b"x")
    session.publish("a/b", payload)
    session.service()
    packets = packets_in(bytes(connection.sent))
    assert [first_byte for first_byte, _ in packets] == [0x30, 0xC0], packets
    connection.arrive(PINGRESP)
    session.service()
    packets = packets_in(bytes(connection.sent))
    assert [first_byte for first_byte, _ in packets[:3]] == [0x30, 0xC0, 0x30], packets
    assert packets[2][1].endswith(payload)


def test_only_a_pingresp_answers_a_ping():
    session, connection = established()
    for _ in range(20):
        session.publish("a/b", b"x" * 300)
    session.service()
    connection.arrive(publish_packet("syn.horse/miasma/in/commands", b"{}"))
    session.service()
    advance(PING_TIMEOUT_MS)
    error = expect_error(MqttError, session.service)
    assert "ping" in str(error), str(error)


def test_the_window_keeps_the_tls_rule_for_a_blocked_write():
    connection = FakeConnection([ACCEPTED], closes_after=False, tls=True)
    session = session_over(connection)
    run_steps(session.establish_steps(), limit=10)
    connection.write_capacity = 0
    for _ in range(20):
        session.publish("a/b", b"x" * 300)
    session.service()
    session.service()
    connection.write_capacity = None
    session.service()
    connection.arrive(PINGRESP)
    for _ in range(5):
        session.service()
    assert packets_in(bytes(connection.sent)[len(connect_packet("miasma-test", KEEPALIVE_S)) :])
