"""Native USB DEVICE batch client. No JTAG or simulated fallback."""
import argparse
from contextlib import contextmanager
import csv
import json
import math
from pathlib import Path
import secrets
import struct
import sys
import time
import zlib

W, H = 640, 480
N = W * H
MAGIC, VERSION = 0x31424153, 1
BEGIN, PAIR, RUN, ACK = 1, 2, 3, 4
OK, MAP, ERROR = 0x81, 0x82, 0xff
HEADER, WORD, TICKS = struct.Struct('<6I'), struct.Struct('<I'), struct.Struct('<4I')
CHUNK = 16384


def frame(kind, session, index, payload=b''):
    body = HEADER.pack(MAGIC, VERSION, kind, session, index, len(payload)) + payload
    return body + WORD.pack(zlib.crc32(body))


class Stream:
    """Adapter IO: write(bytes, timeout_ms)->count; read(max_bytes, timeout_ms)->bytes."""
    def __init__(self, io, timeout_ms):
        if not 1 <= timeout_ms <= 3600000:
            raise ValueError('timeout must be 1..3600000 ms per message')
        self.io, self.timeout_ms, self.buffer = io, timeout_ms, bytearray()

    def deadline(self):
        return time.monotonic() + self.timeout_ms / 1000

    @staticmethod
    def remaining(deadline):
        ms = math.ceil((deadline - time.monotonic()) * 1000)
        if ms <= 0:
            raise TimeoutError('bulk message deadline expired')
        return ms

    def send(self, data):
        end = self.deadline()
        pos = 0
        while pos < len(data):
            part = data[pos:pos+CHUNK]
            n = self.io.write(part, self.remaining(end))
            if not 0 < n <= len(part):
                raise ValueError('invalid bulk write count')
            pos += n

    def take(self, size, deadline):
        while len(self.buffer) < size:
            # Never request less than one endpoint packet (a packet may contain header + map).
            packet = getattr(self.io, 'packet', 1)
            want = min(CHUNK, ((size-len(self.buffer)+packet-1)//packet)*packet)
            part = self.io.read(want, self.remaining(deadline))
            if not 0 < len(part) <= want:
                raise ValueError('empty or oversized bulk read')
            self.buffer.extend(part)
        data = bytes(self.buffer[:size])
        del self.buffer[:size]
        return data

    def expect(self, kind, session, index):
        end = self.deadline()
        header = self.take(HEADER.size, end)
        magic, version, actual, sid, idx, length = HEADER.unpack(header)
        if (magic, version, sid) != (MAGIC, VERSION, session):
            raise ValueError('wrong magic, version or session')
        if actual == ERROR:
            expected = 4
        elif actual == kind and idx == index:
            expected = 0 if kind == OK else N + TICKS.size
        else:
            raise ValueError(f'unexpected response kind={actual:#x} index={idx}; wanted {kind:#x}/{index}')
        if length != expected:
            raise ValueError('wrong payload length')
        payload = self.take(length, end)
        if WORD.unpack(self.take(4, end))[0] != zlib.crc32(payload, zlib.crc32(header)):
            raise ValueError('CRC mismatch')
        if actual == ERROR:
            raise ValueError(f'device error {WORD.unpack(payload)[0]:#x} at index {idx}')
        return payload


@contextmanager
def usb_device(vid, pid, interface, serial=None):
    import usb.core
    import usb.util
    backend = None
    if sys.platform == 'win32':
        import libusb_package
        backend = libusb_package.get_libusb1_backend()
        if backend is None:
            raise RuntimeError('libusb-1.0 backend unavailable')
    devices = [d for d in usb.core.find(find_all=True, backend=backend, idVendor=vid, idProduct=pid)
               if serial is None or d.serial_number == serial]
    if len(devices) != 1:
        raise ValueError(f'expected exactly one matching USB device, found {len(devices)}')
    d = devices[0]
    claimed = False
    try:
        cfg = d.get_active_configuration()
        intf = cfg[interface, 0]
        def endpoint(direction):
            eps = [ep for ep in intf if usb.util.endpoint_type(ep.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK
                   and usb.util.endpoint_direction(ep.bEndpointAddress) == direction]
            if len(eps) != 1:
                raise ValueError('expected exactly one bulk endpoint per direction')
            return eps[0]
        rx, tx = endpoint(usb.util.ENDPOINT_IN), endpoint(usb.util.ENDPOINT_OUT)
        usb.util.claim_interface(d, interface)
        claimed = True
        class Bulk:
            packet = rx.wMaxPacketSize
            read = staticmethod(rx.read)
            write = staticmethod(tx.write)
        yield Bulk()
    finally:
        try:
            if claimed:
                usb.util.release_interface(d, interface)
        finally:
            usb.util.dispose_resources(d)


def depth_lut(cal):
    f, b, offset = (cal[k] for k in ('focal_px', 'baseline_m', 'cx_left_minus_right_px'))
    if not all(type(v) in (float, int) and math.isfinite(v) for v in (f, b, offset)) or min(f, b) <= 0:
        raise ValueError('invalid rectified calibration')
    lut = [math.nan if d < offset else math.inf if d == offset else f*b/(d-offset) for d in range(32)]
    if any(d > offset and not (math.isfinite(z) and z > 0 and struct.unpack('<f', struct.pack('<f', z))[0] > 0)
           for d, z in enumerate(lut)):
        raise ValueError('depth outside float32 range')
    return lut


def depth_bytes(disparity, lut):
    # Four byte-plane lookups, independent of host endianness.
    table = b''.join(struct.pack('<f', v) for v in lut + [math.nan]*224)
    result = bytearray(4*len(disparity))
    for i in range(4):
        result[i::4] = disparity.translate(table[i::4])
    return result


def plane(path):
    if path.suffix.lower() == '.raw':
        data = path.read_bytes()
        if len(data) != N:
            raise ValueError(f'{path}: expected exactly {N} bytes')
        return data
    from PIL import Image
    with Image.open(path) as im:
        if im.format != 'PNG' or im.mode != 'L' or im.size != (W, H):
            raise ValueError(f'{path}: expected 640x480 grayscale L PNG or headerless .raw')
        return im.tobytes()


def load(path):
    manifest = json.loads(path.read_text(encoding='utf-8'))
    pairs = manifest['pairs']
    if manifest['rectified'] is not True or not isinstance(pairs, list) or not 1 <= len(pairs) <= 100:
        raise ValueError('require rectified:true and 1..100 ordered pairs')
    lut = depth_lut(manifest['calibration'])
    return manifest, lut, [plane(path.parent/p['left']) + plane(path.parent/p['right']) for p in pairs]


def validate_map(data):
    if len(data) != N or data.translate(None, bytes(range(32)) + b'\xff'):
        raise ValueError('invalid full map size or disparity code')
    if data[:10*W] != b'\xff'*(10*W) or any(data[y*W:y*W+41] != b'\xff'*41 for y in range(10, H)):
        raise ValueError('invalid border is not masked')


def run(io, pairs, session, timeout_ms, save):
    """save(index, disparity_bytes, telemetry_dict) must succeed before ACK."""
    count = len(pairs)
    if not 1 <= session <= 0xffffffff or not 1 <= count <= 100 or any(len(p) != 2*N for p in pairs):
        raise ValueError('bad batch dimensions or session')
    s = Stream(io, timeout_ms)
    start = time.perf_counter_ns()
    s.send(frame(BEGIN, session, count)); s.expect(OK, session, count)
    for i, pair in enumerate(pairs):
        s.send(frame(PAIR, session, i, pair)); s.expect(OK, session, i)
    ready = time.perf_counter_ns()
    s.send(frame(RUN, session, count))
    for i in range(count):
        msg = s.expect(MAP, session, i)
        received = time.perf_counter_ns()
        tick, done, hz, frame_id = TICKS.unpack_from(msg)
        if frame_id != i or not hz:
            raise ValueError('bad Nios frame ID or clock')
        data = msg[TICKS.size:]
        validate_map(data)
        delta = (done-tick) & 0xffffffff
        save(i, data, dict(frame_id=i, start_tick=tick, done_observed_tick=done, clock_hz=hz,
                           elapsed_ticks=delta, nios_ms=1000*delta/hz, host_since_run_ns=received-ready))
        s.send(frame(ACK, session, i))
    s.expect(OK, session, count-1)
    return dict(session=session, frames=count, preload_ns=ready-start, run_through_final_ok_ns=time.perf_counter_ns()-ready)


def capture(manifest_path, out, vid, pid, interface, serial, timeout):
    manifest, lut, pairs = load(manifest_path)
    out.mkdir(parents=True, exist_ok=False)
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    with (out/'depth-lut.csv').open('w', newline='') as f:
        csv.writer(f).writerows([('disparity_px', 'depth_m'), *enumerate(lut)])
    with (out/'telemetry.csv').open('w', newline='') as f:
        writer = None
        def save(index, data, row):
            nonlocal writer
            (out/f'{index:03d}.disp.u8').write_bytes(data)
            (out/f'{index:03d}.depth.f32le').write_bytes(depth_bytes(data, lut))
            if writer is None:
                writer = csv.DictWriter(f, fieldnames=row.keys()); writer.writeheader()
            writer.writerow(row); f.flush()
        with usb_device(vid, pid, interface, serial) as io:
            result = run(io, pairs, secrets.randbelow(0xffffffff)+1, timeout, save)
    (out/'complete.json').write_text(json.dumps(result, indent=2), encoding='utf-8')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('manifest', type=Path); p.add_argument('out', type=Path)
    for name in ('vid', 'pid', 'interface'):
        p.add_argument('--'+name, type=lambda s: int(s, 0), required=True)
    p.add_argument('--serial'); p.add_argument('--timeout-ms', type=int, default=30000)
    a = p.parse_args()
    try:
        capture(a.manifest, a.out, a.vid, a.pid, a.interface, a.serial, a.timeout_ms)
    except Exception as exc:
        p.exit(1, f'Batch failed: {exc}\nNo automatic retry; inspect device state.\n')


if __name__ == '__main__':
    main()
