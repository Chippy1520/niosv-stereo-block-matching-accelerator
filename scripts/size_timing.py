"""Standalone size sweep. Requires Python + psutil and Quartus Lite 22.1std."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

import psutil
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fit_strip_sweep import FILES, REV, SV, template

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'build/usb-handoff/timing'
SIZES = ['320x240', '640x480', '960x540', '1280x720', '1920x1080']
BIN = Path(os.environ.get('QUARTUS_BIN', 'C:/intelFPGA_lite/22.1std/quartus/bin64'))
SHA = lambda b: hashlib.sha256(b).hexdigest()


def inputs(size):
    w, h = size.split('x')
    qsf = template().replace('ENTITY stereo_sad_accel', 'ENTITY stereo_sad_strips').replace('IMG_W 640', 'IMG_W ' + w)
    qsf += f'\nset_global_assignment -name SYSTEMVERILOG_FILE {SV}\nset_parameter -name IMG_H {h}\nset_parameter -name N 3\n'
    data = {n: (ROOT/'rtl'/n).read_bytes() for n in [*(f+'.sv' for f in FILES), SV]}
    return dict(data, **{REV+'.qsf':qsf.encode(), REV+'.qpf':f'PROJECT_REVISION = "{REV}"\n'.encode(), 'local.sdc':(ROOT/'constraints/column_sum_buffer.sdc').read_bytes()})


def same(p, data):
    return all((p/n).is_file() and (p/n).read_bytes().replace(b'\r\n', b'\n') == b.replace(b'\r\n', b'\n') for n,b in data.items())


def safe_slot(stage):
    # One worker here; include concurrent external Quartus runs in the cap.
    while True:
        active = [p for p in psutil.process_iter(['name']) if (p.info['name'] or '').lower() in {f'quartus_{s}.exe' for s in ('map','fit','sta')}]
        if not active or (len(active)==1 and psutil.virtual_memory().available >= {'map':4,'fit':6,'sta':3,'paths':3}[stage]*1024**3): return
        time.sleep(8)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('sizes', nargs='*', default=SIZES)
    ap.add_argument('--paths-only', action='store_true')
    args = ap.parse_args()
    version = subprocess.check_output([BIN/'quartus_map.exe','--version'], text=True).strip()
    if '22.1std.0 Build 915' not in version: raise ValueError(version)
    BASE.mkdir(parents=True, exist_ok=True)
    failed = []
    # Freeze the five projects before any long-running tool invocation.
    jobs = []
    for size in args.sizes:
        if size not in SIZES: raise ValueError(size)
        data = inputs(size)
        manifest = json.dumps({'version':version,'sha256':{n:SHA(b) for n,b in data.items()}}, sort_keys=True, indent=2)
        p = BASE / (size+'-'+SHA(manifest.encode())[:12]); p.mkdir(exist_ok=True)
        if (p/'inputs.json').exists():
            if (p/'inputs.json').read_text()!=manifest or not same(p,data): raise ValueError(f'Changed project: {p}')
        else:
            for n,b in data.items(): (p/n).write_bytes(b)
            (p/'inputs.json').write_text(manifest)
        jobs.append((size,p,data))
    for size,p,data in jobs:
        try:
            stages = ['map','fit','sta','paths']
            if not (p/'fit.ok').exists() and size=='640x480':
                for old in (ROOT/'build/strip-eval/fit').glob('*/n3'):
                    summary = old/'output_files'/f'{REV}.fit.summary'
                    exits = old/'exits.txt'
                    if not (same(old,data) and summary.exists() and 'Fitter Status : Successful' in summary.read_text() and '22.1std.0 Build 915' in summary.read_text() and exits.exists() and 'fit 0' in exits.read_text().splitlines()): continue
                    for n in ['db','incremental_db','output_files']: shutil.copytree(old/n,p/n,dirs_exist_ok=True)
                    for s in ['map','fit']: (p/(s+'.ok')).write_text(str(old))
                    if 'sta 0' in exits.read_text().splitlines() and (old/'output_files'/f'{REV}.sta.rpt').is_file():
                        (p/'sta.ok').write_text(str(old))
                    break
            if args.paths_only:
                if not (p/'fit.ok').exists(): raise ValueError('No verified route')
                stages = ['paths']
            for stage in stages:
                if stage != 'paths' and (p/(stage+'.ok')).exists(): continue
                safe_slot(stage)
                cmd = [BIN/f'quartus_{stage}.exe',REV] if stage!='paths' else [BIN/'quartus_sta.exe','-t',ROOT/'scripts/size_timing_paths.tcl']
                with (p/(stage+'.log')).open('wb') as log:
                    proc = subprocess.Popen(cmd,cwd=p,stdout=log,stderr=subprocess.STDOUT)
                    line = f'{time.strftime("%Y-%m-%dT%H:%M:%S")} {size} {stage} pid={proc.pid} {cmd}'
                    print(line,flush=True)
                    with (p/'jobs.log').open('a') as journal: print(line,file=journal)
                    rc = proc.wait()
                if rc: raise RuntimeError(f'{stage} exit {rc}; see {p}')
                (p/(stage+'.ok')).write_text(str(proc.pid))
        except (ValueError,RuntimeError) as e:
            failed.append(size); print(e,flush=True)
    return int(bool(failed))


if __name__=='__main__': raise SystemExit(main())
