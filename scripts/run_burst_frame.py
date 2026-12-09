"""Verify a complete SAD2 VGA map and report START-to-commit under an explicit bus model.

Requires numpy, and Pillow with --photos. Use a native Questa installation or Verilator 5.
The model is independent of the board, and neither models SDRAM pins nor claims a physical bound.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
vectors = runpy.run_path(str(ROOT/'scripts/frame_vectors.py'))
DATAPATH_SOURCES = runpy.run_path(str(ROOT/'scripts/run_tests.py'))['DATAPATH_SOURCES']

TOP = 'tb_burst_frame'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--sim', choices=['questa', 'verilator'], default='questa')
    p.add_argument('--photos', nargs=2, type=Path, metavar=('LEFT', 'RIGHT'))
    p.add_argument('--lanes', choices=[32,64], default=32, type=int)
    p.add_argument('--read-first', default=8, type=int, help='clocks from read acceptance to first beat; then one beat per clock')
    p.add_argument('--write-period', default=4, type=int, help='offer a write acceptance opportunity once per N clocks; respond three clocks after last accepted beat')
    p.add_argument('--out-dir', type=Path, default=ROOT/'build/burst-frame')
    p.add_argument('--timeout', type=int, default=3600, help='wall-clock limit per simulator invocation, seconds')
    a = p.parse_args()
    if min(a.read_first, a.write_period) < 1:
        p.error('latency and write period must be positive')
    if a.timeout < 1:
        p.error('timeout must be positive')
    out = a.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    result_path = out/'result.json'
    result_path.unlink(missing_ok=True)
    vectors['self_check']()
    left, right = vectors['photographs'](a.photos) if a.photos else vectors['frames'](640, 480, a.lanes, 'noise', 12345)
    if left.shape != (480, 640) or right.shape != left.shape:
        p.error('supply two 640 x 480 photographs; no resizing')
    records = vectors['expected'](left, right, 11, a.lanes)
    disp = np.where(records == vectors['SENTINEL'], 255,
                    (records >> vectors['sad_bits'](11)) & (a.lanes-1)).astype('u1')
    for label, image in [('left', left), ('right', right), ('map', disp)]:
        vectors['write_hex'](out/(label+'.hex'), vectors['packed'](image, 255))
    sources = [*(ROOT/'rtl'/f for f in [*DATAPATH_SOURCES, 'stereo_sad_burst.sv']), ROOT/'tests/perf'/f'{TOP}.sv']
    with tempfile.TemporaryDirectory(prefix='sad2_', ignore_cleanup_errors=True) as temp, (out/'simulation.log').open('w') as log:
        tmp = Path(temp)
        def run(cmd, cwd=tmp):
            print(' '.join(map(str, cmd)), file=log, flush=True)
            subprocess.run(cmd, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, timeout=a.timeout, check=True)
        opts = [f'+READ_FIRST={a.read_first}', f'+WRITE_PERIOD={a.write_period}']
        for f in ('left.hex','right.hex','map.hex'):
            shutil.copyfile(out/f, tmp/f)
        if a.sim == 'questa':
            run(['vlib', 'work']); run(['vlog', '-sv', *sources]);
            run(['vsim', '-c', '-onfinish', 'exit', TOP, f'-gLANES={a.lanes}', *opts, '-do', 'run -all; quit -f'])
        else:
            for f in sources:
                shutil.copyfile(f, tmp/f.name)
            run(['verilator', '--binary', '--timing', '-Wno-fatal', '-j', '2', '--top-module', TOP, f'-GLANES={a.lanes}', *[f.name for f in sources]])
            run([tmp/'obj_dir'/('V'+TOP), *opts])
    logtext = (out/'simulation.log').read_text(errors='replace')
    matches = re.findall(r'^\s*(?:#\s*)?BURST_FRAME_PASS (.+)$', logtext, re.M)
    if len(matches) != 1:
        raise RuntimeError(f'no unique PASS result; see {out/"simulation.log"}')
    metrics = {k: int(v) for k,v in [s.split('=') for s in matches[0].split()]}
    if (metrics['read_beats'],metrics['write_beats']) != (153600,76800) or metrics['concurrent_beats'] <= 0:
        raise RuntimeError(f'invalid VGA traffic: {metrics}')
    result = dict(sim=a.sim, geometry=f'640x480 K=11 LANES={a.lanes}', read_first=a.read_first,
                  write_period=a.write_period, write_response_delay=3,
                  gray_inputs_sha256=[hashlib.sha256(im.tobytes()).hexdigest() for im in (left,right)],
                  expected_map_sha256=hashlib.sha256(disp.tobytes()).hexdigest(), **metrics)
    result_path.write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
    print('PASS', result_path, json.dumps(metrics))


if __name__ == '__main__':
    main()
