"""Check complete images on the shared port. START is edge zero; cycles end at DONE."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

import frame_vectors as fv

ROOT = Path(__file__).resolve().parents[1]
TOP = 'tb_strip_counts'
CASES = {'vga': (640, 480, 11, 32, 'shifted', 12345),
         'odd-mini': (19, 15, 3, 5, 'noise', 67890)}
PARAMS = ('IMG_W', 'IMG_H', 'K', 'LANES', 'N')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked_counts(output, params, profile):
    """Reject stale elaborations and independently check closed-form bus totals."""
    line, = [s for s in output.splitlines() if s.startswith('STRIP_COUNTS ')]
    row = {a: int(b) for a, b in (t.split('=') for t in line.split()[1:])}
    w, h, k, lanes, n = (params[p] for p in PARAMS)
    vh, vw = max(0, h-k+1), max(0, w-k-lanes+2)
    e = min(n, vh) if vw else 0
    reads = 2*((w+3)//4)*(vh+e*(k-1)) if e else 0
    writes = vw*vh
    want = {**{p.lower(): v for p, v in params.items()}, 'profile': profile,
            'effective_n': e, 'reads': reads, 'responses': reads, 'writes': writes}
    valid_times = (0 < row['first_write'] <= row['last_write'] <= row['cycles']
                   if writes else row['first_write'] == row['last_write'] == -1)
    if not valid_times or any(row[key] != val for key, val in want.items()):
        raise ValueError(f'Invalid receipt: {row}; expected {want}')
    return dict(**row, transactions=reads+writes)


def run(args):
    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    result = out/'strip_counts.csv'
    result.unlink(missing_ok=True)  # A failed rerun must not leave a stale PASS.
    sources = sorted((ROOT/'rtl').glob('*.sv')) + [ROOT/f'tests/perf/{TOP}.sv']
    version = subprocess.check_output(['verilator', '--version'], text=True).strip()
    fv.self_check()
    rows = []
    with tempfile.TemporaryDirectory(prefix='sad_strips_') as work:
        tmp = Path(work)
        for src in sources:
            shutil.copyfile(src, tmp/src.name)
        hashes = {s.name: sha(tmp/s.name) for s in sources}
        source_id = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
        (out/'sources.json').write_text(json.dumps(dict(source_sha256=source_id, files=hashes,
            verilator=version, runner=sha(Path(__file__)), oracle=sha(Path(fv.__file__))), indent=2)+'\n')
        for case in args.case:
            if case == 'photos':
                left, right = fv.photographs(args.photos)
                h, w = left.shape
                k, lanes, pattern, seed = 11, 32, 'photographs', ''
                (out/'input_sha256.json').write_text(json.dumps([sha(p) for p in args.photos])+'\n')
            else:
                w, h, k, lanes, pattern, seed = CASES[case]
                left, right = fv.frames(w, h, lanes, pattern, seed)
            for name, data in [('left', fv.packed(left, 0)), ('right', fv.packed(right, 0xa5)),
                               ('expected', fv.expected(left, right, k, lanes))]:
                fv.write_hex(tmp/f'{name}.hex', data)
            for n in args.n:
                params = dict(zip(PARAMS, (w, h, k, lanes, n)))
                cmd = ['verilator', '--binary', '--timing', '-j', str(args.jobs), '-Wno-fatal',
                       '--top-module', TOP, *[f'-G{p}={v}' for p,v in params.items()], *hashes]
                # Fresh obj_dir per elaboration, including when re-running a subset.
                shutil.rmtree(tmp/'obj_dir', ignore_errors=True)
                log_path = out/f'{case}-n{n}.log'
                print(f'Building {case} N={n}; {log_path}', flush=True)
                with log_path.open('w') as log:
                    print(version, ' '.join(cmd), sep='\n', file=log, flush=True)
                    subprocess.run(cmd, cwd=tmp, stdout=log, stderr=subprocess.STDOUT, check=True)
                    for profile in args.profile:
                        proc = subprocess.run([tmp/'obj_dir'/f'V{TOP}', f'+PROFILE={profile}'],
                            cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                        print(proc.stdout, file=log, flush=True)
                        proc.check_returncode()
                        row = checked_counts(proc.stdout, params, profile)
                        rows.append(dict(case=case, pattern=pattern, seed=seed, **row, source_sha256=source_id))
                        print(f"{case} N={n} P{profile}: cycles={row['cycles']} checked writes={row['writes']}", flush=True)
    with result.with_suffix('.tmp').open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=rows[0]); writer.writeheader(); writer.writerows(rows)
    result.with_suffix('.tmp').replace(result)
    print(result)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group()
    group.add_argument('--case', nargs='+', choices=CASES)
    group.add_argument('--photos', type=Path, nargs=2, metavar=('LEFT','RIGHT'), help='native-resolution rectified pair (requires Pillow)')
    p.add_argument('--n', nargs='+', type=int, default=[1,2,3,4])
    p.add_argument('--profile', nargs='+', choices=(0,1), type=int, default=[0,1])
    p.add_argument('--jobs', type=int, default=2, help='parallel compile jobs')
    p.add_argument('--out-dir', type=Path, default=ROOT/'build/strip-eval/perf')
    a = p.parse_args()
    a.case = ['photos'] if a.photos else a.case or list(CASES)
    if min(*a.n, a.jobs)<1 or any(len(set(seq))!=len(seq) for seq in (a.case,a.n,a.profile)):
        p.error('N and jobs must be positive; duplicate settings not allowed')
    run(a)
