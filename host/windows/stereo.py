"""Windows USB-Blaster host. No writes unless run is explicitly requested."""
import argparse
import hashlib
import os
from pathlib import Path
import queue
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time

from PIL import Image

HERE = Path(__file__).resolve().parent


def console_path(explicit):
    candidates = [explicit] if explicit else [os.environ.get('SYSTEM_CONSOLE'), shutil.which('system-console'),
        *sorted(Path('C:/intelFPGA_lite').glob('*/quartus/sopc_builder/bin/system-console.exe'), reverse=True)]
    for path in candidates:
        if path and Path(path).is_file():
            return str(Path(path).resolve())
    raise ValueError('System Console not found; specify --console with its executable path')


def invoke(cmd, env, directory, timeout, log):
    deadline = time.monotonic() + timeout
    # System Console starts shutting down when its CLI sees EOF, even while --script is still running.
    p = subprocess.Popen(cmd, env=env, cwd=directory, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, errors='replace', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    lines = queue.Queue()
    def pump():
        with p.stdout:
            for line in p.stdout:
                lines.put(line.rstrip())
        lines.put(None)
    threading.Thread(target=pump, daemon=True).start()
    success = False
    diagnostic = 'no response'
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise queue.Empty
            line = lines.get(timeout=remaining)
            if line is None:
                break
            if line.startswith('% '):
                line = line[2:]
            if line.startswith('SADHOST '):
                msg = line[8:]; log(msg)
                if msg.startswith('ERROR '):
                    raise RuntimeError(msg[6:])
                success = msg == 'OK'
                if success:
                    p.stdin.close()
            elif line.strip():
                diagnostic = line[-500:]
        if p.wait(timeout=max(0, deadline-time.monotonic())) or not success:
            raise RuntimeError('System Console did not confirm success: ' + diagnostic)
    except (queue.Empty, subprocess.TimeoutExpired):
        raise RuntimeError('System Console deadline expired; inspect status before retrying') from None
    finally:
        p.stdin.close()
        if p.poll() is None:
            if os.name == 'nt':
                subprocess.run(['taskkill', '/PID', str(p.pid), '/T', '/F'], capture_output=True, timeout=10)
            p.kill(); p.wait(timeout=5)


def pack(path, dest, expected=None):
    with Image.open(path) as im:
        w, h = im.size
        if not (42 <= w <= 4096 and 11 <= h <= 4096 and 12*w*h <= 128*1024**2):
            raise ValueError(f'unsupported image dimensions {im.size}')
        if expected and im.size != expected:
            raise ValueError('left/right size mismatch')
        if im.mode != 'L':
            raise ValueError(f'{path}: expected 8-bit grayscale, not {im.mode}')
        # Little-endian packed bytes; each row starts on a 32-bit word.
        frame = im.tobytes(); pad = bytes((-w) % 4)
        with dest.open('wb') as f:
            for start in range(0, len(frame), w):
                f.write(frame[start:start+w]); f.write(pad)
        return w, h


def crop_origin(lanes):
    if lanes not in (32, 64):
        raise ValueError(f'unsupported disparity lane count: {lanes}')
    return 11 + lanes - 2, 10


def decode(path, w, h, lanes=32):
    x0, y0 = crop_origin(lanes)
    if w <= x0 or h <= y0:
        raise ValueError('empty result region')
    if path.stat().st_size != 4*w*h:
        raise ValueError('incorrect result plane size')
    roi = bytearray()
    with path.open('rb') as f:
        f.seek(y0*w*4)
        for y in range(y0, h):
            row = f.read(4*w)[4*x0:]
            for (word,) in struct.iter_unpack('<I', row):
                if not word & 0x80000000:
                    raise ValueError(f'invalid result in valid ROI at row {y}')
                roi.append((word >> 15) & (lanes - 1))
    return Image.frombytes('L', (w-x0, h-y0), bytes(roi))


def execute(mode='status', left=None, right=None, output=None, master='', console=None, chunk=65536,
            timeout=120, log=print, fixture=False, expected_lanes=None):
    if not 1 <= timeout <= 3600 or not 4 <= chunk <= 1048576 or chunk % 4:
        raise ValueError('timeout must be 1..3600 seconds, chunk 4..1048576 bytes and word aligned')
    start = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix='sad-jtag-') as root:
        d = Path(root); w = h = 0
        if mode == 'run':
            if not all([left, right, output]):
                raise ValueError('run requires left, right and new output PNG paths')
            out = Path(output)
            if out.suffix.lower() != '.png' or out.exists() or not out.parent.is_dir():
                raise ValueError('choose a NEW .png file in an existing directory')
            w, h = pack(left, d/'left.bin'); pack(right, d/'right.bin', (w, h))
        fixture_lanes = 64 if fixture and expected_lanes == 64 else 32
        fixture_w = 79 if fixture_lanes == 64 else 47
        env = dict(os.environ, SAD_MODE=mode, SAD_MASTER=master, SAD_DIR=str(d), SAD_W=str(w),
                   SAD_H=str(h), SAD_EXPECT_W=str(fixture_w if fixture else 640), SAD_EXPECT_H='14' if fixture else '480',
                   SAD_EXPECT_LANES=str(expected_lanes) if expected_lanes is not None else '',
                   SAD_FIXTURE_LANES=str(fixture_lanes),
                   SAD_CHUNK=str(chunk), SAD_TIMEOUT=str(timeout), SAD_BRIDGE=str(HERE/'bridge.tcl'))
        script = HERE/('mock.tcl' if fixture else 'bridge.tcl')
        if fixture and not console:
            if getattr(sys, 'frozen', False):
                cmd = [sys.executable, '--offline-tcl-worker']
            else:
                cmd = [sys.executable, '-c', 'import tkinter,sys; tkinter.Tcl().call("source",sys.argv[1])', str(script)]
        else:
            cmd = [console_path(console), '-cli', '--script='+str(script)]
        lanes = None

        def capture_log(message):
            nonlocal lanes
            if message.startswith('lanes '):
                lanes = int(message.split()[1])
            log(message)

        if mode == 'run' and os.name == 'nt' and not fixture:
            # Independent System Console processes may not share service claims.
            # The OS releases this byte-range lock even after abnormal exit.
            import msvcrt
            with (Path(tempfile.gettempdir())/'stereo-sad-v1.writer.lock').open('a+b') as lock:
                lock.seek(0)
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError as exc:
                    raise RuntimeError('another local host transaction is active') from exc
                invoke(cmd, env, root, timeout, capture_log)
        else:
            invoke(cmd, env, root, timeout, capture_log)
        if mode == 'run':
            if lanes is None:
                raise RuntimeError('System Console did not report the mailbox lane count')
            img = decode(d/'result.bin', w, h, lanes)
            with out.open('xb') as f:
                img.save(f, 'PNG')
            log(f'ROI {img.width}x{img.height} pixel_sha256={hashlib.sha256(img.tobytes()).hexdigest()}')
        log(f'elapsed_s {time.perf_counter()-start:.3f}')


def self_test(console=None, log=print):
    log('OFFLINE Tcl master mock, NOT a board test')
    for lanes, w, shift in ((32, 47, 5), (64, 79, 47)):
        h = 14
        x0, y0 = crop_origin(lanes)
        rng = random.Random(1925); pixels = rng.randbytes(w*h)
        right = b''.join(pixels[y*w+shift:(y+1)*w]+bytes(shift) for y in range(h))
        with tempfile.TemporaryDirectory() as root:
            d = Path(root); left_path, right_path, out = (d/n for n in ('left.png','right.png','roi.png'))
            for path, data in [(left_path, pixels), (right_path, right)]:
                Image.frombytes('L', (w,h), data).save(path)
            execute('run', left_path, right_path, out, chunk=128, console=console,
                    log=log, fixture=True, expected_lanes=lanes)
            with Image.open(out) as img:
                if img.size != (w-x0,h-y0) or img.tobytes() != bytes([shift])*((w-x0)*(h-y0)):
                    raise RuntimeError('shifted pattern did not match reference')
        log(f'PASS: every cropped disparity matches shift {shift}')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode', choices=['status','list','run'], nargs='?', default='status')
    p.add_argument('--self-test', action='store_true', help='offline only; --console optionally hosts the Tcl mock')
    for key in ('left','right','output','console'):
        p.add_argument('--'+key)
    p.add_argument('--master', default='', help='exact path printed by list')
    p.add_argument('--timeout', type=float, default=120); p.add_argument('--chunk', type=int, default=65536)
    args = vars(p.parse_args()); test = args.pop('self_test')
    try:
        if test: self_test(args['console'])
        else: execute(**args)
    except Exception as exc:
        p.exit(1, f'Error: {exc}\n')

if __name__ == '__main__':
    main()
