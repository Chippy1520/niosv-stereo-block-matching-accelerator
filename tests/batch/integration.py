"""Run from any cwd: python tests/batch/integration.py [--full]."""
import argparse
import contextlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'host/windows'))
import batch
sys.path.insert(0, str(HERE))
import wire as w


class BulkPipe:
    """Deliberately fragmented byte stream, not PyUSB or an ISP controller."""
    packet = 64

    def __init__(self, proc):
        self.proc = proc
        self.paused = False

    def read(self, n, timeout):
        if n > 512 and not self.paused:
            self.paused = True
            time.sleep(.075)  # allow bounded stdout pipe to fill mid-MAP
        return self.proc.stdout.read(min(n, 3953))

    def write(self, data, timeout):
        return self.proc.stdin.write(data[:4051])


@contextlib.contextmanager
def service(exe, work, **env):
    # A broken flush/deadlock must fail rather than hang CI on a blocking pipe.
    with tempfile.TemporaryFile('w+b', dir=work) as trace:
        proc = subprocess.Popen([str(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=trace, env={**os.environ, **env}, bufsize=0)
        alarm = threading.Timer(90, proc.kill)
        alarm.start()
        try:
            yield proc, trace
        finally:
            alarm.cancel()
            proc.kill(); proc.wait(timeout=5)
            proc.stdin.close(); proc.stdout.close()
            trace.seek(0)
            if sys.exc_info()[0]:
                print(trace.read().decode(errors='replace')[-3000:], file=sys.stderr)


def happy(exe, work, count):
    pairs = [b''.join(w.planes(i)) for i in range(count)]
    seen = []
    with service(exe, work) as (p, trace):
        def save(i, data, row):
            assert i == len(seen)
            pair = pairs[i]
            assert data == w.oracle(pair[:w.SIZE], pair[w.SIZE:]), f'packed plane mismatch: {i}'
            assert row['frame_id'] == i and row['elapsed_ticks'] > 0
            assert row['elapsed_ticks'] == ((row['done_observed_tick'] - row['start_tick']) & 0xffffffff)
            seen.append(row)
            if i == 0:
                time.sleep(.05)  # host retains map before ACK; no next-frame ACK permitted
        result = batch.run(BulkPipe(p), pairs, w.SESSION, 30000, save)
        assert result['frames'] == len(seen) == count
        assert any(r['done_observed_tick'] < r['start_tick'] for r in seen), 'no physical tick wrap observed'
        assert all(r['clock_hz'] == 50000000 for r in seen)
        p.stdin.close(); assert p.wait(timeout=5) == 0
        trace.seek(0)
        assert f'latched 5 starts {count} overlaps {count-1}'.encode() in trace.read()
    print(f'PASS {count} full frames, all bytes, observed tick wrap, final OK', flush=True)


def fault(exe, work, name, prefix, bad, code, starts=0, **env):
    with service(exe, work, **env) as (p, trace):
        def send(data):
            # FileIO.write can be short even on blocking pipes.
            view = memoryview(data)
            while view:
                view = view[p.stdin.write(view):]
        for kind, idx, payload in prefix:
            send(w.packet(kind, idx, payload))
            reply = w.receive(p.stdout)
            assert reply == (w.OK, w.SESSION, idx, b''), (name, reply[:3])
        send(bad)
        kind, sid, idx, data = w.receive(p.stdout)
        assert kind == w.ERROR and sid == w.HEADER.unpack_from(bad)[3] and data == struct.pack('<I', code), (name, kind, data)
        assert p.wait(timeout=5) == 0
        trace.seek(0)
        assert f'latched {code} starts {starts} '.encode() in trace.read()
        print('PASS rejected', name, 'code', struct.unpack('<I', data)[0])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--full', action='store_true', help='include 100 full-size frames')
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError('run without -O: integration assertions must be enabled')
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp); exe = work / ('service.exe' if os.name == 'nt' else 'service')
        fw = ROOT/'software/batch'
        cc = shutil.which(os.environ.get('CC', 'gcc'))
        if not cc:
            raise SystemExit('No native GCC; not run')
        subprocess.run([cc, '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-I', str(fw),
                        str(HERE/'backend.c'), str(fw/'batch.c'), '-o', str(exe)], check=True)
        for n in ([1, 5, 100] if args.full else [1, 5]):
            happy(exe, work, n)
        begin = [(w.BEGIN, 1, b'')]
        msg = bytearray(w.packet(w.BEGIN, 1)); msg[-1] ^= 1
        fault(exe, work, 'bad CRC', [], msg, 4)
        fault(exe, work, 'zero frames', [], w.packet(w.BEGIN, 0), 3)
        fault(exe, work, 'too many frames', [], w.packet(w.BEGIN, 101), 3)
        fault(exe, work, 'foreign session', begin, w.packet(w.RUN, 1, session=w.SESSION+1), 2)
        fault(exe, work, 'early RUN', begin, w.packet(w.RUN, 1), 3)
        fault(exe, work, 'early ACK', begin, w.packet(w.ACK, 0), 3)
        # Header alone suffices: invalid id must be rejected before reading payload.
        fault(exe, work, 'out-of-order PAIR', begin, w.HEADER.pack(w.MAGIC,1,w.PAIR,w.SESSION,1,2*w.SIZE), 3)
        fault(exe, work, 'wrong payload size', begin, w.HEADER.pack(w.MAGIC,1,w.PAIR,w.SESSION,0,1), 1)
        pair = bytes(2*w.SIZE)
        corrupt = bytearray(w.packet(w.PAIR, 0, pair)); corrupt[1000] ^= 1
        fault(exe, work, 'corrupt PAIR', begin, corrupt, 4)
        fault(exe, work, 'stalled accelerator', begin+[(w.PAIR,0,pair)], w.packet(w.RUN,1), 9, 1, EMU_STUCK='1')


if __name__ == '__main__':
    main()
