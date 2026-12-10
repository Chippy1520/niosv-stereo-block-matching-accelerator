"""Independent SAB1 peer: no host framing, quantizer or image helpers used."""
from decimal import Decimal
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

import depth8

CAL = dict(focal_px=10, baseline_m=1, cx_left_minus_right_px=0)


class Peer:
    packet = 8

    def __init__(self, lanes, fault=None):
        self.lanes, self.fault = lanes, fault
        self.w, self.h = lanes+3, 3
        self.buf, self.reply = bytearray(), bytearray()
        self.events = []
        self.sid = None

    def write(self, part, timeout):
        n = min(len(part), 13)
        self.buf.extend(part[:n])
        if len(self.buf) >= 24:
            magic, ver, kind, sid, idx, size = struct.unpack_from('<6I', self.buf)
            if len(self.buf) == size+28:
                assert (magic, ver) == (0x31424153, 1) and sid
                assert self.sid in (None, sid)
                self.sid = sid
                assert int.from_bytes(self.buf[-4:], 'little') == zlib.crc32(self.buf[:-4])
                payload = bytes(self.buf[24:-4]); self.buf.clear()
                expected = [(5,0),(1,2),(6,0),(2,0),(2,1),(3,2),(4,0),(4,1)]
                assert (kind,idx) == expected[len(self.events)]
                self.events.append((kind,idx))
                if kind == 2:
                    assert payload == bytes([10+idx])*(self.w*self.h)+bytes([20+idx])*(self.w*self.h)
                elif kind == 6:
                    # f*b/scale = 100, independently rounded with integer division.
                    assert payload == bytes([255]+[(200+d)//(2*d) for d in range(1,self.lanes)])
                else:
                    assert not payload
                if kind == 5:
                    self.send(0x83,0,struct.pack('<7I',0x53414432,self.w,self.h,2,self.lanes,1,2))
                elif kind == 3 or (kind,idx) == (4,0):
                    i = int(kind == 4)
                    pixels = self.image(i)
                    if self.fault == 'border': pixels = b'\0'+pixels[1:]
                    msg = struct.pack('<4I',0xffffffff,1,50000000,i)+pixels
                    self.send(0x82 if self.fault == 'raw' else 0x84,i,msg)
                else:
                    self.send(0x81,idx,b'')
        return n

    def image(self, i):
        return b'\xff'*self.w + (b'\xff'*self.lanes + bytes([254, 0, 12+i]))*2

    def send(self, kind, idx, payload):
        length = len(payload)+(kind == 0x84 and self.fault == 'long')
        body = struct.pack('<6I',0x31424153,1,kind,self.sid,idx,length)+payload
        crc = zlib.crc32(body) ^ int(kind == 0x84 and self.fault == 'crc')
        self.reply.extend(body+struct.pack('<I',crc))
        if kind == 0x84 and self.fault == 'short': del self.reply[-5:]

    def read(self, size, timeout):
        n = min(7,size)
        data = bytes(self.reply[:n]); del self.reply[:n]
        return data


class DepthTests(unittest.TestCase):
    def test_calibration(self):
        lut = depth8.depth_lut
        self.assertEqual(lut(dict(CAL, focal_px=Decimal('0.15'), cx_left_minus_right_px=1), 5, Decimal('.1')), bytes([255,255,2,1,1]))
        self.assertEqual(lut(dict(CAL, focal_px=300,cx_left_minus_right_px=-1), 2, 1), bytes([254,150]))
        self.assertEqual(lut(CAL, 2, 100), b'\xff\x00')
        for k in CAL:
            for bad in (False, '1', None, float('nan'), float('inf')):
                with self.subTest(k=k,bad=bad), self.assertRaises(ValueError): lut(dict(CAL, **{k:bad}), 32, 1)
        for bad in (0,-1,float('inf'),float('nan')):
            with self.assertRaises(ValueError): lut(CAL,32,bad)

    def exercise(self, root, lanes, fault=None):
        peer = Peer(lanes,fault)
        pairs=[]
        for i in range(2):
            pair={}
            for eye, value in [('left',10+i),('right',20+i)]:
                path = root/f'{eye}{i}.raw'; path.write_bytes(bytes([value])*(peer.w*peer.h)); pair[eye]=path.name
            pairs.append(pair)
        manifest=root/'manifest.json'; out=root/'capture'
        manifest.write_text(json.dumps(dict(rectified=True,width=peer.w,height=peer.h,calibration=CAL,pairs=pairs)))
        if fault:
            with self.assertRaises((ValueError, IOError)): depth8.capture(peer,manifest,out)
            self.assertNotIn((4,0),peer.events)
            self.assertFalse((out/'complete.json').exists())
        else:
            depth8.capture(peer,manifest,out)
            self.assertEqual(len(peer.events),8)
            meta=json.loads((out/'metadata.json').read_bytes()); self.assertEqual(meta['profile']['lanes'],lanes)
            self.assertEqual(meta['lut'][0:4],[255,100,50,33]); self.assertEqual(Decimal(meta['metres_per_code']),Decimal('.10'))
            for i in range(2):
                magic, dims, maximum, pixels = (out/f'{i:03}.depth.u8.pgm').read_bytes().split(b'\n',3)
                self.assertEqual((magic,dims,maximum,pixels),(b'P5',f'{peer.w} 3'.encode(),b'255',peer.image(i)))
            self.assertEqual(json.loads((out/'complete.json').read_bytes())['telemetry'][1]['elapsed_ticks'],2)

    def test_wire(self):
        for lanes in (32,64):
            with self.subTest(lanes=lanes), tempfile.TemporaryDirectory() as tmp: self.exercise(Path(tmp),lanes)

    def test_wire_errors(self):
        for fault in ('crc','short','long','raw','border'):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as tmp: self.exercise(Path(tmp),32,fault)

    def test_failed_readback(self):
        original=Path.read_bytes
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path,'read_bytes',lambda p:b'bad' if p.suffix=='.pgm' else original(p)):
            self.exercise(Path(tmp),32,'readback')


if __name__ == '__main__':
    unittest.main()
