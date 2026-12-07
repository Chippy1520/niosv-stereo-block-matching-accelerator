"""Host-only protocol checks; no board, no C implementation simulated here."""
import io
import sys
import unittest
from pathlib import Path
import struct

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'host/windows'))
import batch
sys.path.insert(0, str(Path(__file__).resolve().parent))
import wire as w


class Transcript:
    packet = 512

    def __init__(self, reply):
        self.source = io.BytesIO(reply)
        self.sent = bytearray()

    def read(self, n, timeout):
        return self.source.read(min(137, n))

    def write(self, data, timeout):
        n = min(1049, len(data)); self.sent.extend(data[:n]); return n


class HostWire(unittest.TestCase):
    def test_crc_wire(self):
        from zlib import crc32
        self.assertEqual(crc32(b'123456789'), 0xcbf43926)
        for kind, idx, payload in [(w.BEGIN, 100, b''), (w.PAIR, 99, bytes(range(256)))]:
            self.assertEqual(batch.frame(kind, w.SESSION, idx, payload), w.packet(kind, idx, payload))

    def test_corrupt_and_foreign_responses(self):
        ok = w.packet(w.OK, 1) + w.packet(w.OK, 0)
        data = b'\xff'*w.SIZE
        msg = struct.pack('<4I', 0xfffffffe, 5, 10000, 0) + data
        saved = []
        pair = bytes(2*w.SIZE)
        for invalid in [w.packet(w.MAP, 0, msg, session=5), w.packet(w.MAP, 1, msg),
                        w.packet(w.MAP, 0, msg)[:-4] + b'\0'*4, w.packet(w.MAP, 0, msg[:8]),
                        w.packet(w.MAP, 0, msg[:16] + b'\1' + data[1:]),
                        w.packet(w.ERROR, 0, struct.pack('<I', 1))]:
            with self.subTest(message=invalid[:24]):
                io_dev = Transcript(ok + invalid)
                with self.assertRaises(ValueError):
                    batch.run(io_dev, [pair], w.SESSION, 30000, lambda *v: saved.append(v))
                self.assertEqual(saved, [])
                self.assertEqual(io_dev.sent, w.packet(w.BEGIN, 1) + w.packet(w.PAIR, 0, pair) + w.packet(w.RUN, 1))


if __name__ == '__main__':
    unittest.main()
