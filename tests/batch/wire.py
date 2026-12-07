"""Independent byte-level ABI oracle. No imports from host or firmware."""
import struct
import zlib

HEADER = struct.Struct('<6I')
MAGIC = 0x31424153
SIZE = 640 * 480
BEGIN, PAIR, RUN, ACK = range(1, 5)
OK, MAP, ERROR = 0x81, 0x82, 0xff
SESSION = 0x91827364


def packet(kind, index, payload=b'', session=SESSION):
    body = HEADER.pack(MAGIC, 1, kind, session, index, len(payload)) + payload
    return body + struct.pack('<I', zlib.crc32(body))


def exact(stream, n):
    result = bytearray()
    while len(result) < n:
        part = stream.read(n - len(result))
        if not part:
            raise EOFError(f'wanted {n} bytes, received {len(result)}')
        result.extend(part)
    return bytes(result)


def receive(stream):
    hdr = exact(stream, HEADER.size)
    magic, version, kind, session, index, size = HEADER.unpack(hdr)
    assert (magic, version) == (MAGIC, 1)
    assert size <= SIZE + 16, ('unbounded reply', size)
    data = exact(stream, size)
    assert exact(stream, 4) == struct.pack('<I', zlib.crc32(data, zlib.crc32(hdr)))
    return kind, session, index, data


def planes(i):
    # Distinct planes, x/y variation, and non-identical frames. Fast full-size input.
    row = bytes((x * 17 + i * 5) % 256 for x in range(640))
    other = bytes((x * 11 + i * 3 + 7) % 256 for x in range(640))
    return tuple(b''.join(r[y % 17:] + r[:y % 17] for y in range(480)) for r in (row, other))


def oracle(left, right):
    # Test accelerator's documented synthetic function, NOT a SAD implementation.
    out = bytearray(b'\xff' * SIZE)
    for y in range(10, 480):
        s = 640*y + 41
        end = 640*(y+1)
        out[s:end] = bytes((a ^ (b >> 1)) & 31 for a, b in zip(left[s:end], right[s:end]))
    out[::113] = bytes([255]) * len(out[::113])
    return bytes(out)
