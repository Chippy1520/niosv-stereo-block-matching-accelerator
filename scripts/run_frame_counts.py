"""Check complete stereo frames against an independent oracle; count external bus events."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TOP = 'tb_frame_counts'
# width, height, window size, number of disparities, pattern, RNG seed
CASES = {'mini': (19, 15, 3, 5, 'shifted', 12345),
         'vga-shift': (640, 480, 11, 32, 'shifted', 12345),
         'odd-noise': (641, 481, 11, 32, 'noise', 67890)}


def run_case(name, sim, out, photos=None):
    out.mkdir(parents=True, exist_ok=True)
    result = out / f'{sim}.json'
    result.unlink(missing_ok=True)  # Never reuse an old pass after a failed rerun.
    if photos:
        import numpy as np
        from PIL import Image
        from frame_vectors import expected, packed, self_check, write_hex

        self_check()
        images = []
        for path in photos:
            with Image.open(path) as im:
                images.append(np.array(im.convert('L')))
        left, right = images
        if left.shape != right.shape:
            raise ValueError('The stereo pair must have the same dimensions; no rectification or resizing is applied.')
        h, w = left.shape
        k, lanes = 11, 32
        write_hex(out/'left.hex', packed(left, 0))
        write_hex(out/'right.hex', packed(right, 0xa5))
        write_hex(out/'expected.hex', expected(left, right, k, lanes))
        inputs = {'input_sha256': [hashlib.sha256(p.read_bytes()).hexdigest() for p in photos]}
    else:
        w, h, k, lanes, pattern, seed = CASES[name]
        subprocess.run([sys.executable, ROOT/'scripts/frame_vectors.py', '--width', str(w),
                        '--height', str(h), '--k', str(k), '--lanes', str(lanes), '--pattern', pattern,
                        '--seed', str(seed), '--out-dir', out], check=True)
        inputs = {'pattern': pattern, 'seed': seed}
    params = [f'{key}={n}' for key, n in zip(('IMG_W', 'IMG_H', 'K', 'LANES'), (w, h, k, lanes))]
    sources = [*sorted((ROOT/'rtl').glob('*.sv')), ROOT/f'tests/perf/{TOP}.sv']
    rows = []
    with tempfile.TemporaryDirectory(prefix='sad_frames_') as tmp, (out/f'{sim}.log').open('w') as log:
        def call(args, cwd):
            subprocess.run(args, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, check=True)
            log.flush()
        tmp = Path(tmp)
        if sim == 'verilator':
            # Keep paths with spaces out of generated makefiles.
            for src in sources:
                shutil.copyfile(src, tmp/src.name)
            call(['verilator', '--binary', '--timing', '-j', '2', '-Wno-fatal',
                  '--top-module', TOP, *['-G'+p for p in params], *[s.name for s in sources]], tmp)
            cmd = [tmp/'obj_dir'/f'V{TOP}']
        elif sim == 'questa':
            call(['vlib', 'work'], tmp)
            call(['vlog', '-sv', *sources], tmp)
            cmd = ['vsim', '-c', '-onfinish', 'exit', '-do', 'run -all; quit -f', TOP, *['-g'+p for p in params]]
        else:
            call(['iverilog', '-g2012', '-s', TOP, *[f'-P{TOP}.{p}' for p in params], '-o', 'bench.vvp', *sources], tmp)
            cmd = ['vvp', tmp/'bench.vvp']
        for key in ('left', 'right', 'expected'):
            shutil.copyfile(out/f'{key}.hex', tmp/f'{key}.hex')
        for profile in (0, 1):
            offset = log.tell()
            dump = ['+DUMP=observed.hex'] if photos and profile == 0 else []
            call([*cmd, '+LEFT=left.hex', '+RIGHT=right.hex', '+EXPECTED=expected.hex', f'+PROFILE={profile}', *dump], tmp)
            with (out/f'{sim}.log').open('rb') as recorded:
                recorded.seek(offset)
                matches = re.findall(rb'^\s*(?:#\s*)?FRAME_COUNTS ([^\r\n]+)', recorded.read(), re.M)
            if len(matches) != 1:
                raise RuntimeError(f'{name}/profile {profile}: missing or duplicate pass record; see {log.name}')
            row = {key: int(value) for key, value in (field.split('=') for field in matches[0].decode().split())}
            if (row['img_w'], row['img_h'], row['k'], row['lanes'], row['profile']) != (w,h,k,lanes,profile):
                raise RuntimeError(f'{name}: simulator did not use the requested parameters')
            print(name, matches[0].decode(), flush=True)
            rows.append(row)
            if dump:
                shutil.copyfile(tmp/'observed.hex', out/'observed.hex')
    a, b = rows
    wait = lambda row: sum(row[k] for k in ('read_stalls', 'write_stalls', 'response_waits'))
    if wait(a) != 0 or b['cycles'] - a['cycles'] != wait(b):
        raise RuntimeError(f'{name}: additional clocks not accounted for by the bus model')
    result.write_text(json.dumps({'case':name, **inputs, 'simulator':sim,
                                  'clock_ns':20, 'profiles':rows}, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sim', choices=('questa','verilator','iverilog'), default='questa')
    parser.add_argument('--case', choices=CASES, action='append', help='may repeat; default: both full frames')
    parser.add_argument('--photos', type=Path, nargs=2, metavar=('LEFT', 'RIGHT'),
                        help='check this rectified pair at native resolution instead (requires Pillow)')
    parser.add_argument('--out-dir', type=Path, default=ROOT/'build/frame-counts')
    args = parser.parse_args()
    if args.photos and args.case:
        parser.error('use either --case or --photos')
    for case in (['photos'] if args.photos else args.case or ('vga-shift', 'odd-noise')):
        run_case(case, args.sim, args.out_dir.resolve()/case, args.photos)
