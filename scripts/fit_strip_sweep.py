"""Clean serial Quartus runs. Publish the wrapper's git blob ID (git hash-object
rtl/stereo_sad_strips.sv) or byte SHA-256 in build/strip-eval/rtl-ready first.
Run: python scripts/fit_strip_sweep.py --wait --n 4 3 2 1 5
Each run retains all sources, assignments, stage exits, logs and reports.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'build/strip-eval'
REF = ROOT / 'build/streaming-synth/stream'
TOP = 'stereo_sad_strips'
SV = TOP + '.sv'
REV = 'row_memory'
STAGES = ('map', 'fit', 'sta')
FILES = '''row_word_bank packed_circular_row_buffer left_column_delay right_column_shift
stereo_frontend column_sad column_sum_buffer sad_engine comparator_tree sad_search_backend
stereo_sad_datapath stereo_sad_accel'''.split()


def template():
    return '\n'.join(['set_global_assignment -name FAMILY "Cyclone IV E"',
        'set_global_assignment -name DEVICE EP4CE115F29C7',
        'set_global_assignment -name TOP_LEVEL_ENTITY stereo_sad_accel',
        'set_global_assignment -name NUM_PARALLEL_PROCESSORS 1',
        'set_global_assignment -name PROJECT_OUTPUT_DIRECTORY output_files',
        *['set_global_assignment -name SYSTEMVERILOG_FILE ' + f + '.sv' for f in FILES],
        'set_global_assignment -name SDC_FILE local.sdc', 'set_parameter -name K 11',
        'set_parameter -name IMG_W 640', 'set_parameter -name LANES 32'])


def summary(directory):
    out = directory / 'output_files'
    def text(stage, ext):
        p = out / f'{REV}.{stage}.{ext}'
        return p.read_text(errors='replace') if p.is_file() else ''
    def number(expr, body):
        m = re.search(expr, body, re.M | re.I)
        return int(m[1].replace(',', '')) if m else None
    result = {s + '_LE': number(r'^Total logic elements\s*:\s*([\d,]+)', text(s, 'summary')) for s in ('map', 'fit')}
    result['fit_memory_bits'] = number(r'^Total memory bits\s*:\s*([\d,]+)', text('fit', 'summary'))
    result['M9Ks'] = number(r'^; M9Ks\s*;\s*([\d,]+)', text('fit', 'rpt'))
    sta = text('sta', 'summary')
    for kind in ('Setup', 'Hold'):
        matches = re.findall(r'Type\s*:\s*([^\n]*\b' + kind + r" 'clk')\nSlack\s*:\s*([-+.\d]+)", sta)
        result[kind + '_worst_ns'] = min((float(s) for _, s in matches), default=None)
    freq = re.search(r'^; Slow 1200mV 85C Model Fmax Summary[^\n]*\n(?:[^\n]*\n){3};\s*([\d.]+) MHz\s*;[^\n]*;\s*clk\s*;', text('sta', 'rpt'), re.M)
    result['slow_85C_clk_Fmax_MHz'] = float(freq[1]) if freq else None
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--n', nargs='+', type=int, choices=range(1, 6), default=[4, 3, 2, 1, 5])
    ap.add_argument('--wait', action='store_true', help='wait up to 12 h for rtl-ready')
    ap.add_argument('--bin', type=Path, default=Path(os.getenv('QUARTUS_BIN', 'C:/intelFPGA_lite/22.1std/quartus/bin64')))
    args = ap.parse_args()
    commands = {s: (args.bin / ('quartus_' + s + ('.exe' if os.name == 'nt' else ''))).resolve() for s in STAGES}
    for exe in commands.values():
        if not exe.is_file(): raise SystemExit(f'Missing {exe}')
    qsf = template()
    sdc = (ROOT / 'constraints/column_sum_buffer.sdc').read_bytes()
    if REF.is_dir():
        if (REF / (REV + '.qsf')).read_text().strip() != qsf or (REF / 'local.sdc').read_text() != sdc.decode().replace('\r\n', '\n'):
            raise SystemExit('Reference QSF or SDC differs from expected stream settings; inspect before running')
    parent = BASE / 'fit'
    parent.mkdir(parents=True, exist_ok=True)
    ready = BASE / 'rtl-ready'
    print(f'Waiting for {ready}', flush=True)
    deadline = time.monotonic() + 12 * 3600
    while not ready.is_file():
        if not args.wait or time.monotonic() >= deadline: raise SystemExit('Missing rtl-ready')
        time.sleep(3)
    marker = ready.read_text().strip().split()[0].lower()
    names = [f + '.sv' for f in FILES] + [SV]
    sources = {name: (ROOT / 'rtl' / name).read_bytes() for name in names}
    sha = lambda b: hashlib.sha256(b).hexdigest()
    blob = subprocess.check_output(['git', 'hash-object', '--path=rtl/' + SV, '--stdin'], input=sources[SV], cwd=ROOT).decode().strip()
    if marker not in (sha(sources[SV]), blob): raise SystemExit(f'rtl-ready {marker} differs from wrapper {blob}, {sha(sources[SV])}')
    run = Path(tempfile.mkdtemp(prefix=marker[:8] + '-', dir=parent))
    print(f'Run: {run}', flush=True)
    (run / 'inputs.json').write_text(json.dumps({'rtl-ready': marker, 'rtl_sha256': {k:sha(v) for k,v in sources.items()}, 'sdc_sha256': sha(sdc)}, indent=2))
    results = {}
    for n in dict.fromkeys(args.n):
        dest = run / f'n{n}'
        dest.mkdir()
        for f, data in sources.items(): (dest / f).write_bytes(data)
        (dest / 'local.sdc').write_bytes(sdc)
        (dest / (REV + '.qpf')).write_text(f'PROJECT_REVISION = "{REV}"\n')
        (dest / (REV + '.qsf')).write_text(qsf.replace('TOP_LEVEL_ENTITY stereo_sad_accel', 'TOP_LEVEL_ENTITY ' + TOP) + f'\nset_global_assignment -name SYSTEMVERILOG_FILE {SV}\nset_parameter -name IMG_H 480\nset_parameter -name N {n}\n')
        exits = {}
        for stage, exe in commands.items():
            print(f'N={n} {stage}', flush=True)
            with (dest / (stage + '.log')).open('wb') as log:
                rc = subprocess.run([exe, REV], cwd=dest, stdout=log, stderr=subprocess.STDOUT).returncode
            exits[stage] = rc
            with (dest / 'exits.txt').open('a') as f: print(stage, rc, file=f)
            if rc: break
        results[n] = dict(exits=exits, **summary(dest))
        (run / 'results.json').write_text(json.dumps(results, indent=2))
        print(results[n], flush=True)
    return int(any(row['exits'] != dict.fromkeys(STAGES, 0) for row in results.values()))


if __name__ == '__main__':
    raise SystemExit(main())
