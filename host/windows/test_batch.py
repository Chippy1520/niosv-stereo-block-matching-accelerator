"""Wire-peer tests. No hardware, USB module, or JTAG required."""
import math
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zlib

import batch as b


class Peer:
    packet = 512

    def __init__(self, fault=None, lanes=32):
        self.commands, self.pending, self.reply = [], bytearray(), bytearray()
        self.fault = fault
        self.lanes = lanes
        self.packet = 64 if lanes == 64 else 512

    def write(self, part, timeout):
        assert 0 < len(part) <= 16384 and timeout > 0
        n = min(7001, len(part))
        self.pending.extend(part[:n])
        if len(self.pending) >= 24:
            magic, ver, cmd, sid, idx, size = struct.unpack_from('<6I', self.pending)
            if len(self.pending) >= 28+size:
                msg = self.pending
                self.pending = bytearray()
                assert (magic, ver) == (0x31424153, 1) and sid != 0
                assert len(msg) == 28+size and int.from_bytes(msg[-4:], 'little') == zlib.crc32(msg[:-4])
                assert msg[24:-4] == (bytes([idx])*307200 + bytes([idx+2])*307200 if cmd == 2 else b'')
                self.commands.append((cmd, idx))
                kind, data = 0x81, b''
                if cmd == 1:
                    self.count = idx
                if cmd == 3 or (cmd == 4 and idx+1 < self.count):
                    kind, idx = 0x82, 0 if cmd == 3 else idx+1
                    x0 = 10 + self.lanes - 1
                    value = 63 - idx if self.lanes == 64 else idx
                    d = b'\xff'*(640*10) + (b'\xff'*x0 + bytes([value])*(640-x0))*470
                    if self.fault == 'border': d = b'\x00'+d[1:]
                    if self.fault == 'code': d = d[:-1]+b'\x20'
                    data = struct.pack('<4I', 0xfffffffe, 1, 0 if self.fault=='clock' else 50000000, idx+(self.fault=='id')) + d
                    if self.fault == 'order': idx += 1
                    if self.fault == 'session': sid ^= 1
                    if self.fault == 'error': kind, data = 255, struct.pack('<I', 19)
                wire = struct.pack('<6I', magic, ver, kind, sid, idx, len(data)+(self.fault=='size' and cmd==3)) + data
                self.reply.extend(wire + struct.pack('<I', zlib.crc32(wire) ^ (self.fault=='crc' and cmd==3)))
        return n

    def read(self, n, timeout):
        assert n % self.packet == 0 and n <= 16384 and timeout > 0
        if self.fault == 'timeout': raise TimeoutError('device silent')
        part = self.reply[:min(n, 1501)]
        del self.reply[:len(part)]
        return part


class TestBatch(unittest.TestCase):
    pairs = [bytes([i])*307200 + bytes([i+2])*307200 for i in (0, 1)]

    def test_order_and_wrap(self):
        peer = Peer(); saved = []
        def save(i, d, t):
            self.assertNotIn((4, i), peer.commands)
            self.assertEqual((len(d), d[-1], t['elapsed_ticks']), (307200, i, 3))
            saved.append(i)
        result = b.run(peer, self.pairs, 42, 1000, save)
        self.assertEqual(saved, [0, 1]); self.assertGreater(result['preload_ns'], 0)
        self.assertEqual(peer.commands, [(1,2),(2,0),(2,1),(3,2),(4,0),(4,1)])

    def test_cypress_full_speed_packets_and_64_disparities(self):
        peer = Peer(lanes=64)
        saved = []
        b.run(peer, self.pairs, 42, 1000, lambda i, data, timing: saved.append(data), lanes=64)
        self.assertEqual([data[-1] for data in saved], [63, 62])
        self.assertEqual(saved[0][6400:6474], b'\xff'*73 + b'\x3f')
        with self.assertRaisesRegex(ValueError, 'disparity code'):
            b.validate_map(saved[0])

    def test_never_ack_bad_map(self):
        for fault in ('session','order','size','id','clock','border','code','crc','error','timeout'):
            with self.subTest(fault=fault):
                peer = Peer(fault)
                with self.assertRaises((ValueError, TimeoutError)):
                    b.run(peer, self.pairs, 7, 1000, lambda *_: self.fail('invalid result delivered'))
                self.assertFalse(any(cmd == 4 for cmd,_ in peer.commands))

    def test_no_ack_after_output_failure(self):
        peer = Peer()
        with self.assertRaises(OSError):
            b.run(peer, self.pairs, 1, 1000, unittest.mock.Mock(side_effect=OSError()))
        self.assertNotIn((4,0), peer.commands)

    def test_depth(self):
        for offset in (0, 1):
            lut = b.depth_lut(dict(focal_px=100, baseline_m=.1, cx_left_minus_right_px=offset))
            z = struct.unpack('<4f', b.depth_bytes(bytes([255,offset,2,0]), lut))
            self.assertEqual(len(lut), 32); self.assertTrue(math.isnan(z[0]))
            self.assertEqual(z[1:3], (math.inf,10/(2-offset)))
            self.assertTrue(math.isnan(z[3]) if offset else math.isinf(z[3]))

    def test_capture_files_and_no_overwrite(self):
        import json
        from contextlib import nullcontext
        with TemporaryDirectory() as tmp:
            root = Path(tmp); path = root/'pairs.json'; out = root/'run'
            l, r = root/'l.raw', root/'r.raw'
            l.write_bytes(self.pairs[0][:307200]); r.write_bytes(self.pairs[0][307200:])
            path.write_text(json.dumps(dict(rectified=True, calibration=dict(focal_px=100, baseline_m=.1,
                cx_left_minus_right_px=0), pairs=[dict(left=l.name, right=r.name)])))
            with patch.object(b,'usb_device', return_value=nullcontext(Peer())):
                b.capture(path,out,1,2,0,None,1000)
            self.assertEqual(json.loads((out/'complete.json').read_text())['frames'],1)
            self.assertEqual((out/'000.depth.f32le').stat().st_size, 4*307200)
            with self.assertRaises(FileExistsError): b.capture(path,out,1,2,0,None,1000)
            r.write_bytes(b'x')
            with self.assertRaises(ValueError): b.load(path)


if __name__ == '__main__': unittest.main()
