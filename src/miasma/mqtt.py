"""MQTT 3.1.1: the packets Miasma sends and reads, and a session over a connection that never blocks.

The firmware's `umqtt.simple` would do the job on a computer, but not inside the loop. Its `connect()` does the whole
TLS handshake in one call, which took 2.2 s on the Presto on 2026-12-17. After every `check_msg()` it puts the socket
back into blocking mode with no timeout, so a later publish on a dead link could hold the loop for good, and nothing
would ever reset the Presto. Its callback also never sees a message's retain flag. MQTT's few packets are simple, so
`MqttSession` sends and reads them itself, over `miasma.connection`'s non-blocking connections.

A session publishes at QoS 0, which MQTT delivers at most once with no reply, and subscribes at QoS 0 too. `publish()` only adds the packet to an
outgoing buffer of OUTGOING_LIMIT_BYTES, and `service()`, which the network service calls on every tick, sends what
the socket takes, reads what has arrived, and keeps the connection alive. MQTT's keepalive asks the client to send a
packet at least every KEEPALIVE_S, so the session sends a PINGREQ once it has sent nothing for half that, and ends the
session when no answer comes within PING_TIMEOUT_MS. A dead link can also fill the socket, which leaves no room for a
ping, so the session also ends when queued bytes wait STALL_TIMEOUT_MS with none of them sent.

A session also keeps at most WINDOW_BYTES on their way to the broker unconfirmed. lwIP on the Presto has 8000 bytes of
packet memory for every connection's unacknowledged data, and one connection may queue 6400. When it runs out,
MicroPython's `send()` retries every 50 ms for up to 10 s, even on a non-blocking socket, so the loop stops. On
2026-12-18, at -84 dBm with the log pouring out over MQTT, that held the loop twice for about 5.7 s. So packets wait
in the session until the window has room. When it is full, the session sends a PINGREQ, and the PINGRESP, which TCP
delivers after everything sent before the PINGREQ, confirms all of it and opens the window again. Only a PINGRESP
answers a ping. Packets go into the stream whole, so a ping never lands inside one.

`establish_steps(subscriptions)` subscribes after CONNACK and waits for each SUBACK. `service()` returns the messages
that arrived on the subscribed topics, each with its retain flag, which the broker sets on a message it kept from
before the session. A message that arrives before the SUBACK waits for the first `service()`. A broker may still
send at QoS 1, which the session acknowledges with PUBACK. QoS 2 needs a four-packet exchange that Miasma never asks
for, so a message at QoS 2 ends the session.
"""

import time

from micropython import const

from miasma.connection import NetworkError, send_all

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator

    from miasma.connection import ByteConnection

KEEPALIVE_S = const(60)
CONNACK_TIMEOUT_MS = const(15_000)
SUBACK_TIMEOUT_MS = const(15_000)
# How long a ping may wait for its answer. Pings go out at every WINDOW_BYTES, so on a weak link this limit, not the
# keepalive, decides when the session counts as dead. On 2026-12-18, at -88 dBm, a 20 s limit ended a session that TCP
# would likely have carried on, so it matches STALL_TIMEOUT_MS below.
PING_TIMEOUT_MS = const(60_000)
# How long queued bytes may wait with none of them sent before the session counts as dead. On 2026-12-17, at about
# -85 dBm, a session to test.mosquitto.org sent nothing for over 30 s and then would likely have recovered: TCP waits
# about 2, 6, 14, 30 and 62 s after a loss before it sends again, so 60 s lets the 30 s retry land. The broker gives up
# after 90 s, one and a half times KEEPALIVE_S, so 60 s still notices a dead link first.
STALL_TIMEOUT_MS = const(60_000)
OUTGOING_LIMIT_BYTES = const(16_384)
# The most bytes on their way to the broker before a PINGRESP confirms them, as the module's docstring explains.
WINDOW_BYTES = const(2_048)
MAX_PACKET_BYTES = const(16_384)
# The most bytes that one write offers the socket, at most one TLS record of the firmware's 4096.
WRITE_CHUNK_BYTES = const(1_024)
# The most reads that one `service()` makes, so that a flood of messages cannot hold the loop.
MAX_READS_PER_SERVICE = const(8)

CONNECT = const(0x10)
CONNACK = const(0x20)
PUBLISH = const(0x30)
PUBACK = const(0x40)
SUBSCRIBE = const(0x82)
SUBACK = const(0x90)
SUBACK_FAILURE = const(0x80)
PINGREQ = const(0xC0)
PINGRESP = const(0xD0)
DISCONNECT = const(0xE0)

# CONNECT's flags.
CLEAN_SESSION = const(0x02)
HAS_PASSWORD = const(0x40)
HAS_USER_NAME = const(0x80)

CONNACK_REFUSALS = {
    1: "the broker does not speak this protocol version",
    2: "the broker refused the client identifier",
    3: "the broker is unavailable",
    4: "the broker refused the user name or password",
    5: "the client is not authorised",
}


class MqttError(NetworkError):
    """A broker that refused the session, broke the protocol, or stopped answering."""


def encode_remaining_length(length: int) -> bytes:
    """MQTT's variable-length encoding of a packet's remaining length: seven bits a byte, low bits first."""
    if not 0 <= length <= 268_435_455:
        raise ValueError(f"an MQTT packet cannot be {length} bytes long")
    encoded = bytearray()
    while True:
        digit = length & 0x7F
        length >>= 7
        if length:
            encoded.append(digit | 0x80)
        else:
            encoded.append(digit)
            return bytes(encoded)


def _string(text: str) -> bytes:
    data = text.encode()
    return len(data).to_bytes(2, "big") + data


def _packet(first_byte: int, body: bytes) -> bytes:
    return bytes((first_byte,)) + encode_remaining_length(len(body)) + body


def connect_packet(client_id: str, keepalive_s: int, credentials: "tuple[str, str] | None" = None) -> bytes:
    """CONNECT for a clean session with no will. With `credentials`, (user name, password), it carries both, which
    MQTT 3.1.1 puts after the client identifier and marks with bits 7 and 6 of the connect flags."""
    flags = CLEAN_SESSION
    payload = _string(client_id)
    if credentials is not None:
        user_name, password = credentials
        flags |= HAS_USER_NAME | HAS_PASSWORD
        payload += _string(user_name) + _string(password)
    variable_header = _string("MQTT") + bytes((4, flags)) + keepalive_s.to_bytes(2, "big")
    return _packet(CONNECT, variable_header + payload)


def publish_packet(topic: str, payload: bytes, retain: bool = False) -> bytes:
    """PUBLISH at QoS 0, which carries no packet identifier."""
    return _packet(PUBLISH | (1 if retain else 0), _string(topic) + payload)


def subscribe_packet(packet_id: int, topic: str, qos: int = 0) -> bytes:
    """SUBSCRIBE to one topic, asking for messages at `qos`."""
    return _packet(SUBSCRIBE, packet_id.to_bytes(2, "big") + _string(topic) + bytes((qos,)))


def puback_packet(packet_id: int) -> bytes:
    return bytes((PUBACK, 2)) + packet_id.to_bytes(2, "big")


class InboundMessage:
    """A message from the broker: its topic, its payload, whether the broker kept it from before the session, its
    QoS, and its packet identifier, which only QoS 1 and 2 carry."""

    def __init__(self, topic: str, payload: bytes, retained: bool, qos: int, packet_id: "int | None"):
        self.topic = topic
        self.payload = payload
        self.retained = retained
        self.qos = qos
        self.packet_id = packet_id


def parse_publish(first_byte: int, body: bytes) -> InboundMessage:
    """The message in an incoming PUBLISH. Raises MqttError for one that breaks the format."""
    qos = (first_byte >> 1) & 0x03
    if len(body) < 2:
        raise MqttError("a PUBLISH is too short for its topic")
    topic_length = int.from_bytes(body[:2], "big")
    offset = 2 + topic_length
    if offset > len(body):
        raise MqttError("a PUBLISH's topic runs past its end")
    try:
        topic = bytes(body[2:offset]).decode()
    except UnicodeError:
        raise MqttError("a PUBLISH's topic is not UTF-8") from None
    packet_id = None
    if qos:
        if offset + 2 > len(body):
            raise MqttError("a PUBLISH is too short for its packet identifier")
        packet_id = int.from_bytes(body[offset : offset + 2], "big")
        offset += 2
    return InboundMessage(topic, bytes(body[offset:]), bool(first_byte & 0x01), qos, packet_id)


def pingreq_packet() -> bytes:
    return bytes((PINGREQ, 0))


def disconnect_packet() -> bytes:
    return bytes((DISCONNECT, 0))


class PacketReader:
    """Collects bytes as they arrive and hands out whole packets, each as (first byte, body)."""

    def __init__(self):
        self._buffer = bytearray()

    def feed(self, data: bytes):
        self._buffer.extend(data)

    def next_packet(self) -> "tuple[int, bytes] | None":
        """The next whole packet, or None until one has arrived. Raises MqttError for a length that MQTT does not
        allow or that runs past MAX_PACKET_BYTES."""
        buffer = self._buffer
        if len(buffer) < 2:
            return None
        length = 0
        shift = 0
        index = 1
        while True:
            if index >= len(buffer):
                return None
            if index > 4:
                raise MqttError("a packet's length runs past four bytes")
            digit = buffer[index]
            length |= (digit & 0x7F) << shift
            shift += 7
            index += 1
            if not digit & 0x80:
                break
        if length > MAX_PACKET_BYTES:
            raise MqttError(f"a packet of {length} bytes is over {MAX_PACKET_BYTES}")
        end = index + length
        if len(buffer) < end:
            return None
        packet = (buffer[0], bytes(buffer[index:end]))
        self._buffer = buffer[end:]
        return packet


class MqttSession:
    """One session with the broker over an open connection. `establish_steps()` sends CONNECT and waits for CONNACK.
    After that, `publish()` queues messages and `service()` does the rest. Any MqttError or OSError ends the
    session, and the caller closes it and connects again."""

    def __init__(
        self,
        connection: "ByteConnection",
        client_id: str,
        keepalive_s: int = KEEPALIVE_S,
        credentials: "tuple[str, str] | None" = None,
    ):
        self.connection = connection
        self.client_id = client_id
        self.keepalive_s = keepalive_s
        # The user name and password for CONNECT, or None. They go nowhere else: never into a message or the log.
        self._credentials = credentials
        self.published = 0
        self.bytes_sent = 0
        self.received = 0
        self._next_packet_id = 1
        # Packets that arrived while the session waited for a SUBACK, for the first `service()`.
        self._early_packets = []
        self._reader = PacketReader()
        # Whole packets that wait for room in the window, and the bytes in the stream that the socket has yet to take.
        self._pending_packets: "list[bytes]" = []
        self._pending_length = 0
        self._outgoing = bytearray()
        # Bytes put into the stream since the session began, how many of them the broker has confirmed, and how many a
        # ping that is out will confirm when its answer comes.
        self._streamed_bytes = 0
        self._confirmed_bytes = 0
        self._ping_covers_bytes = 0
        self._last_sent_ms = time.ticks_ms()
        # When the bytes now queued began to wait, or when some of them were last sent: the stall's clock.
        self._waiting_since_ms = self._last_sent_ms
        self._ping_sent_ms = None
        # The length of a write that would have blocked, which must go again with the same bytes, or 0.
        self._blocked_length = 0

    @property
    def is_open(self) -> bool:
        return self.connection.is_open

    @property
    def pending_bytes(self) -> int:
        """Bytes queued and not yet taken by the socket, whether they wait for the window or for the socket."""
        return len(self._outgoing) + self._pending_length

    def establish_steps(self, subscriptions: "list[str] | tuple[str, ...]" = ()) -> "Generator[None, None, None]":
        """Send CONNECT, and wait up to CONNACK_TIMEOUT_MS for the broker to accept it, then subscribe to each topic in
        `subscriptions` and wait up to SUBACK_TIMEOUT_MS for each SUBACK. Raises MqttError when the broker refuses,
        closes, or does not answer."""
        packet = connect_packet(self.client_id, self.keepalive_s, self._credentials)
        yield from send_all(self.connection, packet)
        self.bytes_sent += len(packet)
        self._last_sent_ms = time.ticks_ms()
        started_ms = time.ticks_ms()
        while True:
            packet = self._read_packet()
            if packet is not None:
                first_byte, body = packet
                if first_byte != CONNACK or len(body) != 2:
                    raise MqttError(f"the broker sent packet type 0x{first_byte:02x} before CONNACK")
                if body[1] != 0:
                    reason = CONNACK_REFUSALS.get(body[1], f"the broker refused the session with code {body[1]}")
                    raise MqttError(reason)
                break
            if time.ticks_diff(time.ticks_ms(), started_ms) >= CONNACK_TIMEOUT_MS:
                raise MqttError(f"no CONNACK within {CONNACK_TIMEOUT_MS // 1000} s")
            yield
        for topic in subscriptions:
            yield from self._subscribe_steps(topic)

    def _subscribe_steps(self, topic: str) -> "Generator[None, None, None]":
        packet_id = self._next_packet_id
        self._next_packet_id = packet_id % 65_535 + 1
        packet = subscribe_packet(packet_id, topic)
        yield from send_all(self.connection, packet)
        self.bytes_sent += len(packet)
        self._last_sent_ms = time.ticks_ms()
        started_ms = time.ticks_ms()
        while True:
            packet = self._read_packet()
            if packet is not None:
                first_byte, body = packet
                if first_byte == SUBACK and len(body) == 3 and int.from_bytes(body[:2], "big") == packet_id:
                    if body[2] == SUBACK_FAILURE:
                        raise MqttError(f"the broker refused the subscription to {topic}")
                    return
                self._early_packets.append(packet)
                continue
            if time.ticks_diff(time.ticks_ms(), started_ms) >= SUBACK_TIMEOUT_MS:
                raise MqttError(f"no SUBACK for {topic} within {SUBACK_TIMEOUT_MS // 1000} s")
            yield

    def publish(self, topic: str, payload: bytes, retain: bool = False) -> bool:
        """Queue a message at QoS 0, and return True, or False when the outgoing buffer has no room for it."""
        packet = publish_packet(topic, payload, retain)
        if self.pending_bytes + len(packet) > OUTGOING_LIMIT_BYTES:
            return False
        self._queue(packet)
        self.published += 1
        return True

    def service(self) -> "list[InboundMessage]":
        """Send what the socket takes, read what has arrived, and keep the session alive. Returns the messages that
        arrived on the subscribed topics. Raises MqttError, or OSError from the connection, when the session has
        ended."""
        now_ms = time.ticks_ms()
        self._flush(now_ms)
        messages = []
        packets = self._early_packets
        self._early_packets = []
        for _ in range(MAX_READS_PER_SERVICE):
            packet = self._read_packet()
            if packet is None:
                break
            packets.append(packet)
        for first_byte, body in packets:
            if first_byte == PINGRESP:
                self._confirmed_bytes = self._ping_covers_bytes
                self._ping_sent_ms = None
                continue
            if first_byte & 0xF0 != PUBLISH:
                continue
            message = parse_publish(first_byte, body)
            if message.qos == 2:
                raise MqttError(f"the broker sent a message on {message.topic} at QoS 2, which Miasma never asks for")
            if message.qos == 1 and message.packet_id is not None:
                self._queue(puback_packet(message.packet_id))
            self.received += 1
            messages.append(message)
        self._admit(now_ms)
        self._flush(now_ms)
        if self._outgoing and time.ticks_diff(now_ms, self._waiting_since_ms) >= STALL_TIMEOUT_MS:
            raise MqttError(f"nothing could be sent for {STALL_TIMEOUT_MS // 1000} s")
        if self._ping_sent_ms is not None:
            if time.ticks_diff(now_ms, self._ping_sent_ms) >= PING_TIMEOUT_MS:
                raise MqttError(f"no answer to a ping within {PING_TIMEOUT_MS // 1000} s")
        elif not self.pending_bytes and time.ticks_diff(now_ms, self._last_sent_ms) >= self.keepalive_s * 500:
            self._stream_ping(now_ms)
            self._flush(now_ms)
        return messages

    def close(self):
        """Say goodbye if the socket will take it, and close the connection. Closing again does nothing."""
        if not self.connection.is_open:
            return
        try:
            self.connection.write_some(disconnect_packet())
        except (OSError, ValueError):
            pass
        self.connection.close()

    def _queue(self, packet: bytes):
        self._pending_packets.append(packet)
        self._pending_length += len(packet)
        self._admit(time.ticks_ms())

    def _admit(self, now_ms):
        """Move whole packets into the stream while the window has room. A packet that would overfill it waits, unless
        nothing is unconfirmed, so that one larger than the window still goes. When packets wait, ask the broker to
        confirm what has gone with a ping, unless one is already out."""
        while self._pending_packets:
            unconfirmed = self._streamed_bytes - self._confirmed_bytes
            packet = self._pending_packets[0]
            if unconfirmed and unconfirmed + len(packet) > WINDOW_BYTES:
                break
            self._pending_packets.pop(0)
            self._pending_length -= len(packet)
            self._stream(packet, now_ms)
        if self._pending_packets and self._ping_sent_ms is None:
            self._stream_ping(now_ms)

    def _stream(self, packet: bytes, now_ms):
        if not self._outgoing:
            self._waiting_since_ms = now_ms
        self._outgoing.extend(packet)
        self._streamed_bytes += len(packet)

    def _stream_ping(self, now_ms):
        """Put a PINGREQ into the stream, outside the window. Its answer confirms every byte before it."""
        self._stream(pingreq_packet(), now_ms)
        self._ping_sent_ms = now_ms
        self._ping_covers_bytes = self._streamed_bytes

    def _flush(self, now_ms):
        while self._outgoing:
            # After a TLS write that would block, mbedtls has already built the record, and the next write must pass
            # the same bytes, as `miasma.connection` explains. More may have queued since, so offer exactly those.
            length = self._blocked_length or min(len(self._outgoing), WRITE_CHUNK_BYTES)
            written = self.connection.write_some(bytes(self._outgoing[:length]))
            if not written:
                self._blocked_length = length
                return
            self._blocked_length = 0
            self.bytes_sent += written
            self._outgoing = self._outgoing[written:]
            self._last_sent_ms = now_ms
            self._waiting_since_ms = now_ms

    def _read_packet(self) -> "tuple[int, bytes] | None":
        packet = self._reader.next_packet()
        if packet is not None:
            return packet
        chunk = self.connection.read_some()
        if chunk is None:
            return None
        if not chunk:
            raise MqttError("the broker closed the connection")
        self._reader.feed(chunk)
        return self._reader.next_packet()
