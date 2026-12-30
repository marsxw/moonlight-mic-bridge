"""Shared protocol. Frames carry up to 20 ms of 48 kHz, mono signed PCM."""
import ipaddress
import re
import ssl
import struct

RATE = 48000
MAX_FRAME = 1920
HELLO = b"MMB1"
IDLE = b"I"
PING = b"P"


def validate(pair):
    if pair["version"] != 1:
        raise ValueError("Incompatible pairing file")
    addr = ipaddress.IPv4Address(pair["host"])
    if addr.is_unspecified or addr.is_multicast:
        raise ValueError("Use a unicast address")
    if type(pair["port"]) is not int or not 1024 <= pair["port"] <= 65535:
        raise ValueError("Invalid TCP port")
    if not re.fullmatch("[a-f0-9]{64}", pair["token"]):
        raise ValueError("Invalid token")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_verify_locations(cadata=pair["certificate"])
    return ctx


def recv_exact(conn, size):
    buf = bytearray()
    while len(buf) < size:
        data = conn.recv(size - len(buf))
        if not data:
            raise EOFError("Peer disconnected")
        buf.extend(data)
    return bytes(buf)


def send_frame(conn, data):
    conn.sendall(struct.pack("!H", len(data)) + data)


def read_frame(conn):
    size, = struct.unpack("!H", recv_exact(conn, 2))
    if not 0 < size <= MAX_FRAME or (size > 1 and size % 2):
        raise ValueError("Invalid audio frame size")
    data = recv_exact(conn, size)
    if size == 1 and data not in (IDLE, PING):
        raise ValueError("Unexpected command")
    return data
