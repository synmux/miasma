"""MQTT 3.1.1: the packets Miasma sends and reads, and a session over a connection that never blocks.

The firmware's `umqtt.simple` would do the job on a computer, but not inside the loop. Its `connect()` does the whole
TLS handshake in one call, which took 2.2 s on the Presto on 2026-12-17. After every `check_msg()` it puts the socket
back into blocking mode with no timeout, so a later publish on a dead link could hold the loop for good, and nothing
would ever reset the Presto. Its callback also never sees a message's retain flag. MQTT's few packets are simple, so
`MqttSession` sends and reads them itself, over `miasma.connection`'s non-blocking connections.

A session publishes at QoS 0, which MQTT delivers at most once with no reply. `publish()` only adds the packet to an
outgoing buffer of OUTGOING_LIMIT_BYTES, and `service()`, which the network service calls on every tick, sends what
the socket takes, reads what has arrived, and keeps the connection alive. MQTT's keepalive asks the client to send a
packet at least every KEEPALIVE_S, so the session sends a PINGREQ once it has sent nothing for half that, and ends the
session when no answer comes within PING_TIMEOUT_MS. A dead link can also fill the socket, which leaves no room for a
ping, so the session also ends when queued bytes wait STALL_TIMEOUT_MS with none of them sent.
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
PING_TIMEOUT_MS = const(20_000)
# How long queued bytes may wait with none of them sent before the session counts as dead. On 2026-12-17, at about
# -85 dBm, a session to test.mosquitto.org sent nothing for over 30 s and then would likely have recovered: TCP waits
# about 2, 6, 14, 30 and 62 s after a loss before it sends again, so 60 s lets the 30 s retry land. The broker gives up
# after 90 s, one and a half times KEEPALIVE_S, so 60 s still notices a dead link first.
STALL_TIMEOUT_MS = const(60_000)
OUTGOING_LIMIT_BYTES = const(16_384)
MAX_PACKET_BYTES = const(16_384)
# The most bytes that one write offers the socket, at most one TLS record of the firmware's 4096.
WRITE_CHUNK_BYTES = const(1_024)
# The most reads that one `service()` makes, so that a flood of messages cannot hold the loop.
MAX_READS_PER_SERVICE = const(8)

CONNECT = const(0x10)
CONNACK = const(0x20)
PUBLISH = const(0x30)
PINGREQ = const(0xC0)
PINGRESP = const(0xD0)
DISCONNECT = const(0xE0)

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


def connect_packet(client_id: str, keepalive_s: int) -> bytes:
    """CONNECT for a clean session with no will, user name or password."""
    variable_header = _string("MQTT") + bytes((4, 0x02)) + keepalive_s.to_bytes(2, "big")
    return _packet(CONNECT, variable_header + _string(client_id))


def publish_packet(topic: str, payload: bytes, retain: bool = False) -> bytes:
    """PUBLISH at QoS 0, which carries no packet identifier."""
    return _packet(PUBLISH | (1 if retain else 0), _string(topic) + payload)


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

    def __init__(self, connection: "ByteConnection", client_id: str, keepalive_s: int = KEEPALIVE_S):
        self.connection = connection
        self.client_id = client_id
        self.keepalive_s = keepalive_s
        self.published = 0
        self._reader = PacketReader()
        self._outgoing = bytearray()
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
        return len(self._outgoing)

    def establish_steps(self) -> "Generator[None, None, None]":
        """Send CONNECT, and wait up to CONNACK_TIMEOUT_MS for the broker to accept it. Raises MqttError when it
        refuses, closes, or does not answer."""
        yield from send_all(self.connection, connect_packet(self.client_id, self.keepalive_s))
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
                return
            if time.ticks_diff(time.ticks_ms(), started_ms) >= CONNACK_TIMEOUT_MS:
                raise MqttError(f"no CONNACK within {CONNACK_TIMEOUT_MS // 1000} s")
            yield

    def publish(self, topic: str, payload: bytes, retain: bool = False) -> bool:
        """Queue a message at QoS 0, and return True, or False when the outgoing buffer has no room for it."""
        packet = publish_packet(topic, payload, retain)
        if len(self._outgoing) + len(packet) > OUTGOING_LIMIT_BYTES:
            return False
        self._queue(packet)
        self.published += 1
        return True

    def service(self) -> "list[tuple[int, bytes]]":
        """Send what the socket takes, read what has arrived, and keep the session alive. Returns the packets that
        arrived, as (first byte, body), apart from the ones the session handles itself. Raises MqttError, or
        OSError from the connection, when the session has ended."""
        now_ms = time.ticks_ms()
        self._flush(now_ms)
        packets = []
        for _ in range(MAX_READS_PER_SERVICE):
            packet = self._read_packet()
            if packet is None:
                break
            self._ping_sent_ms = None
            if packet[0] != PINGRESP:
                packets.append(packet)
        if self._outgoing and time.ticks_diff(now_ms, self._waiting_since_ms) >= STALL_TIMEOUT_MS:
            raise MqttError(f"nothing could be sent for {STALL_TIMEOUT_MS // 1000} s")
        if self._ping_sent_ms is not None:
            if time.ticks_diff(now_ms, self._ping_sent_ms) >= PING_TIMEOUT_MS:
                raise MqttError(f"no answer to a ping within {PING_TIMEOUT_MS // 1000} s")
        elif not self._outgoing and time.ticks_diff(now_ms, self._last_sent_ms) >= self.keepalive_s * 500:
            self._queue(pingreq_packet())
            self._ping_sent_ms = now_ms
            self._flush(now_ms)
        return packets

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
        if not self._outgoing:
            self._waiting_since_ms = time.ticks_ms()
        self._outgoing.extend(packet)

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
