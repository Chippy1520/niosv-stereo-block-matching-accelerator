"""Capture hardware-quantized depth from a SAD2 Cypress native USB device."""
import argparse
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import json
from pathlib import Path
import secrets
import struct
import zlib
import sys

# Embedded Windows Python may omit the script directory from sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from batch import Stream, frame, usb_device

FIELDS = ('width', 'height', 'window', 'lanes', 'cores', 'max_pairs')
CAMERA = ('focal_px', 'baseline_m', 'cx_left_minus_right_px')


def number(value):
    if type(value) not in (Decimal, float, int):
        raise ValueError('calibration and scale must be numbers')
    v = Decimal(str(value))
    if not v.is_finite():
        raise ValueError('calibration and scale must be finite')
    return Fraction(v)


def depth_lut(calibration, lanes, metres_per_code):
    if type(lanes) is not int or not 1 <= lanes <= 255:
        raise ValueError('invalid lane count')
    f, b, offset = (number(calibration[k]) for k in CAMERA)
    scale = number(metres_per_code)
    if min(f, b, scale) <= 0:
        raise ValueError('focal length, baseline and scale must be positive')
    # Exact decimal rationals: ties round up even when binary floats would drift.
    return bytes(255 if d <= offset else min(254, int(f*b/((d-offset)*scale) + Fraction(1, 2)))
                 for d in range(lanes))


def expect(s, sid, kind, index, size):
    end = s.deadline()
    header = s.take(24, end)
    magic, version, actual, session, idx, length = struct.unpack('<6I', header)
    if (magic, version, session) != (0x31424153, 1, sid):
        raise ValueError('bad response header/session')
    if actual == 0xff and length == 4:
        pass
    elif (actual, idx, length) != (kind, index, size):
        raise ValueError(f'unexpected response kind/index/length: {actual:#x}/{idx}/{length}')
    payload = s.take(length, end)
    if struct.unpack('<I', s.take(4, end))[0] != zlib.crc32(payload, zlib.crc32(header)):
        raise ValueError('response CRC mismatch')
    if actual == 0xff:
        raise ValueError(f'device error {int.from_bytes(payload, "little"):#x} at {idx}')
    return payload


def plane(path, w, h):
    if path.suffix.lower() == '.raw':
        data = path.read_bytes()
        if len(data) != w*h:
            raise ValueError(f'{path}: incorrect raw length')
        return data
    from PIL import Image
    with Image.open(path) as im:
        if (im.format, im.mode, im.size) != ('PNG', 'L', (w, h)):
            raise ValueError(f'{path}: expected {w}x{h} 8-bit grayscale PNG')
        return im.tobytes()


def capture(io, manifest, out, metres_per_code=Decimal('0.10'), timeout_ms=30000):
    m = json.loads(manifest.read_text(encoding='utf-8'), parse_float=Decimal)
    if m['rectified'] is not True or not isinstance(m['pairs'], list) or not m['pairs']:
        raise ValueError('require rectified:true and a nonempty ordered pair list')
    s, sid = Stream(io, timeout_ms), secrets.randbelow(0xffffffff)+1
    s.send(frame(5, sid, 0))
    identity, *values = struct.unpack('<7I', expect(s, sid, 0x83, 0, 28))
    profile = dict(zip(FIELDS, values))
    w, h, window, lanes, cores, capacity = values
    x0, y0 = window+lanes-2, window-1
    if (identity != 0x53414432 or not 1 <= lanes <= 255 or not 0 <= x0 < w
            or not 0 <= y0 < h or not cores or not capacity or 2*w*h > 0xffffffff):
        raise ValueError('invalid live SAD2 geometry')
    for k in FIELDS:
        if k in ('width', 'height') or k in m:
            if type(m.get(k)) is not int or m[k] != profile[k]:
                raise ValueError(f'manifest {k} disagrees with live geometry')
    n = len(m['pairs'])
    if n > capacity:
        raise ValueError('batch exceeds live capacity')
    lut = depth_lut(m['calibration'], lanes, metres_per_code)
    pairs = [b''.join(plane(manifest.parent / pair[k], w, h) for k in ('left', 'right')) for pair in m['pairs']]
    out.mkdir(parents=True, exist_ok=False)
    meta = dict(session=sid, accelerator_id=identity, profile=profile, pairs=m['pairs'],
                manifest=str(manifest.resolve()), calibration={k:str(m['calibration'][k]) for k in CAMERA},
                metres_per_code=str(metres_per_code), invalid=255, saturation=254, lut=list(lut))
    (out/'metadata.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')

    def upload(kind, idx, data=b''):
        s.send(frame(kind, sid, idx, data))
        expect(s, sid, 0x81, idx, 0)

    upload(1, n)
    upload(6, 0, lut)
    for i, pair in enumerate(pairs):
        upload(2, i, pair)
    s.send(frame(3, sid, n))
    telemetry = []
    for i in range(n):
        msg = expect(s, sid, 0x84, i, 16+w*h)
        start, done, hz, idx = struct.unpack_from('<4I', msg)
        if idx != i or not hz:
            raise ValueError('invalid frame telemetry')
        data = msg[16:]
        if data[:w*y0].count(255) != w*y0 or any(data[y*w:y*w+x0].count(255) != x0 for y in range(y0,h)):
            raise ValueError('unmasked depth border')
        pgm = f'P5\n{w} {h}\n255\n'.encode('ascii') + data
        path = out/f'{i:03}.depth.u8.pgm'
        path.write_bytes(pgm)
        if path.read_bytes() != pgm:
            raise IOError(f'{path}: PGM readback mismatch')
        telemetry.append(dict(frame_id=i, start_tick=start, done_tick=done, clock_hz=hz,
                              elapsed_ticks=(done-start) & 0xffffffff))
        s.send(frame(4, sid, i))
    expect(s, sid, 0x81, n-1, 0)
    (out/'complete.json').write_text(json.dumps(dict(session=sid, telemetry=telemetry), indent=2), encoding='utf-8')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('manifest', type=Path)
    p.add_argument('out', type=Path)
    p.add_argument('--metres-per-code', default='0.10')
    p.add_argument('--timeout-ms', type=int, default=30000)
    p.add_argument('--vid', type=lambda x:int(x,0), default=0x09fb)
    p.add_argument('--pid', type=lambda x:int(x,0), default=0x0de2)
    p.add_argument('--interface', type=int, default=0)
    p.add_argument('--serial')
    args = p.parse_args()
    try:
        scale = Decimal(args.metres_per_code)
        with usb_device(args.vid, args.pid, args.interface, args.serial, (0x02, 0x81)) as io:
            capture(io, args.manifest, args.out, scale, args.timeout_ms)
    except Exception as exc:
        p.exit(1, f'Depth capture failed: {exc}. No automatic retry.\n')


if __name__ == '__main__':
    main()
