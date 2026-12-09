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
LIVE_HTML = """<!doctype html>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Interiors 100 disparity maps</title>
<style>
body {font: 16px system-ui; background: #172026; color: #f0f4f5; margin: 2rem auto; max-width: 44rem; padding: 0 1rem}
img {width: 100%; image-rendering: pixelated}
</style>
<h1>Interiors 100 disparity maps</h1>
<p id="status">Waiting for the first map</p>
<img id="map" hidden alt="Most recent disparity map">
<script>
const current = document.querySelector('#map');
const status = document.querySelector('#status');
function refresh() {
    const incoming = new Image();
    incoming.onload = () => {
        current.src = incoming.src;
        current.hidden = false;
        status.textContent = 'Most recent map. Lighter pixels indicate greater disparity';
    };
    incoming.src = 'latest.png?' + Date.now();
}
refresh();
setInterval(refresh, 1000);
</script>
"""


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
def usb_device(vid, pid, interface, serial=None, endpoints=None):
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
            if endpoints is not None:
                eps = [ep for ep in eps if ep.bEndpointAddress in endpoints]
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


def depth_lut(cal, lanes=32):
    f, b, offset = (cal[k] for k in ('focal_px', 'baseline_m', 'cx_left_minus_right_px'))
    if not all(type(v) in (float, int) and math.isfinite(v) for v in (f, b, offset)) or min(f, b) <= 0:
        raise ValueError('invalid rectified calibration')
    lut = [math.nan if d < offset else math.inf if d == offset else f*b/(d-offset) for d in range(lanes)]
    if any(d > offset and not (math.isfinite(z) and z > 0 and struct.unpack('<f', struct.pack('<f', z))[0] > 0)
           for d, z in enumerate(lut)):
        raise ValueError('depth outside float32 range')
    return lut


def depth_bytes(disparity, lut):
    # Four byte-plane lookups, independent of host endianness.
    table = b''.join(struct.pack('<f', v) for v in lut + [math.nan]*(256-len(lut)))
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


def load(path, lanes=32, limit=None):
    manifest = json.loads(path.read_text(encoding='utf-8'))
    pairs = manifest['pairs']
    if manifest['rectified'] is not True or not isinstance(pairs, list) or not 1 <= len(pairs) <= 100:
        raise ValueError('require rectified:true and 1..100 ordered pairs')
    lut = depth_lut(manifest['calibration'], lanes)
    if limit is not None:
        if not 1 <= limit <= len(pairs):
            raise ValueError('requested pair count is outside the manifest')
        manifest['pairs'] = pairs = pairs[:limit]
    return manifest, lut, [plane(path.parent/p['left']) + plane(path.parent/p['right']) for p in pairs]


def validate_map(data, lanes=32):
    x0 = 10 + lanes - 1
    if len(data) != N or data.translate(None, bytes(range(lanes)) + b'\xff'):
        raise ValueError('invalid full map size or disparity code')
    if data[:10*W] != b'\xff'*(10*W) or any(data[y*W:y*W+x0] != b'\xff'*x0 for y in range(10, H)):
        raise ValueError('invalid border is not masked')


def run(io, pairs, session, timeout_ms, save, *, lanes=32, progress=None):
    """save(index, disparity_bytes, telemetry_dict) must succeed before ACK."""
    count = len(pairs)
    if not 1 <= session <= 0xffffffff or not 1 <= count <= 100 or any(len(p) != 2*N for p in pairs):
        raise ValueError('bad batch dimensions or session')
    s = Stream(io, timeout_ms)
    start = time.perf_counter_ns()
    s.send(frame(BEGIN, session, count)); s.expect(OK, session, count)
    for i, pair in enumerate(pairs):
        s.send(frame(PAIR, session, i, pair)); s.expect(OK, session, i)
        if progress:
            progress(f"Uploaded pair {i+1}/{count}")
    ready = time.perf_counter_ns()
    s.send(frame(RUN, session, count))
    if progress:
        progress(f"Accelerator started. Waiting for {count} maps.")
    for i in range(count):
        msg = s.expect(MAP, session, i)
        received = time.perf_counter_ns()
        tick, done, hz, frame_id = TICKS.unpack_from(msg)
        if frame_id != i or not hz:
            raise ValueError('bad Nios frame ID or clock')
        data = msg[TICKS.size:]
        validate_map(data, lanes)
        delta = (done-tick) & 0xffffffff
        save(i, data, dict(frame_id=i, start_tick=tick, done_observed_tick=done, clock_hz=hz,
                           elapsed_ticks=delta, nios_ms=1000*delta/hz, host_since_run_ns=received-ready))
        s.send(frame(ACK, session, i))
    s.expect(OK, session, count-1)
    return dict(session=session, frames=count, preload_ns=ready-start, run_through_final_ok_ns=time.perf_counter_ns()-ready)


def capture(manifest_path, out, vid, pid, interface, serial, timeout, *, cypress=False, limit=None, reference=None):
    lanes = 64 if cypress else 32
    endpoints = (0x02, 0x81) if cypress else None
    manifest, lut, pairs = load(manifest_path, lanes, limit)
    if reference is not None:
        for idx in range(len(pairs)):
            expected = reference / f'{idx:03d}.disp.u8'
            if not expected.is_file() or expected.stat().st_size != N:
                raise ValueError(f'missing or invalid reference map {expected}')
    if cypress:
        from PIL import Image
        preview_lut = bytes(round(i * 255 / (lanes - 1)) if i < lanes else 0 for i in range(256))
    out.mkdir(parents=True, exist_ok=False)
    if cypress:
        (out/'live.html').write_text(LIVE_HTML, encoding='utf-8')
        print(f'Live preview: {out.resolve() / "live.html"}', flush=True)
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    with (out/'depth-lut.csv').open('w', newline='') as f:
        csv.writer(f).writerows([('disparity_px', 'depth_m'), *enumerate(lut)])
    with (out/'telemetry.csv').open('w', newline='') as f:
        writer = None
        def save(index, data, row):
            nonlocal writer
            if reference is not None:
                expected = reference / f'{index:03d}.disp.u8'
                if data != expected.read_bytes():
                    raise ValueError(f'pair {index:03d} differs from {expected}')
            (out/f'{index:03d}.disp.u8').write_bytes(data)
            if cypress:
                image = Image.frombytes('L', (W, H), data.translate(preview_lut))
                image.save(out / f'{index:03d}.disp.png')
                latest = out / '.latest.tmp'
                image.save(latest, format='PNG')
                latest.replace(out / 'latest.png')
                print(f'Received map {index+1}/{len(pairs)} ({row["nios_ms"]:.1f} ms SAD)', flush=True)
            (out/f'{index:03d}.depth.f32le').write_bytes(depth_bytes(data, lut))
            if writer is None:
                writer = csv.DictWriter(f, fieldnames=row.keys()); writer.writeheader()
            writer.writerow(row); f.flush()
        with usb_device(vid, pid, interface, serial, endpoints) as io:
            progress = (lambda message: print(message, flush=True)) if cypress else None
            result = run(io, pairs, secrets.randbelow(0xffffffff)+1, timeout, save,
                         lanes=lanes, progress=progress)
    if cypress:
        result.update(controller='CY7C67200', lanes=lanes, reference_checked=reference is not None)
        print(f'Completed {result["frames"]} maps. Upload {result["preload_ns"]/1e9:.2f} s, '
              f'compute and return {result["run_through_final_ok_ns"]/1e9:.2f} s.', flush=True)
    (out/'complete.json').write_text(json.dumps(result, indent=2), encoding='utf-8')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('manifest', type=Path); p.add_argument('out', type=Path)
    for name in ('vid', 'pid', 'interface'):
        p.add_argument('--'+name, type=lambda s: int(s, 0))
    p.add_argument('--serial'); p.add_argument('--timeout-ms', type=int, default=30000)
    p.add_argument('--cypress', action='store_true', help='Cypress DE2-115 lab profile, 64 disparities')
    p.add_argument('--limit', type=int, help='test the first N pairs')
    p.add_argument('--reference', type=Path, help='verify returned maps against a directory of raw maps')
    a = p.parse_args()
    if a.cypress:
        a.vid = 0x09fb if a.vid is None else a.vid
        a.pid = 0x0de2 if a.pid is None else a.pid
        a.interface = 0 if a.interface is None else a.interface
    elif None in (a.vid, a.pid, a.interface):
        p.error('--vid, --pid and --interface are required outside the Cypress lab profile')
    try:
        capture(a.manifest, a.out, a.vid, a.pid, a.interface, a.serial, a.timeout_ms,
                cypress=a.cypress, limit=a.limit, reference=a.reference)
    except Exception as exc:
        p.exit(1, f'Batch failed: {exc}\nNo automatic retry; inspect device state.\n')


if __name__ == '__main__':
    main()
